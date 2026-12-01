"""Authentication service and the reusable FastAPI auth dependencies.

Follows the existing service convention: constructed with a Session, returns
Pydantic schemas or ORM objects, raises HTTPException for API-visible failures.
It does not subclass BaseService because registration/login are not CRUD.
"""
from __future__ import annotations

from typing import Sequence

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.database import get_db
from app.models import ROLE_USER, User
from app.schemas.user import UserCreate

# tokenUrl is what Swagger's "Authorize" button posts to.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")

# 401 must advertise the scheme per RFC 6750.
CREDENTIALS_EXCEPTION = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Could not validate credentials",
    headers={"WWW-Authenticate": "Bearer"},
)


class AuthService:
    def __init__(self, db: Session):
        self.db = db

    def get_by_email(self, email: str) -> User | None:
        return self.db.scalar(select(User).where(User.email == email))

    def register(self, data: UserCreate) -> User:
        """Create a plain user. The password is hashed before it is stored;
        the plaintext is never written anywhere, including logs."""
        if self.get_by_email(data.email) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with this email already exists.",
            )

        user = User(
            email=data.email,
            hashed_password=hash_password(data.password),
            role=ROLE_USER,  # never taken from client input
        )
        self.db.add(user)
        try:
            self.db.commit()
        except IntegrityError as exc:
            # Two concurrent registrations: the unique index is the real
            # guard, the check above is only a nicer error for the common case.
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with this email already exists.",
            ) from exc
        self.db.refresh(user)
        return user

    def authenticate(self, email: str, password: str) -> User:
        """Verify credentials.

        A wrong password and an unknown email return the SAME error, so the
        endpoint cannot be used to discover which emails are registered.
        """
        user = self.get_by_email(email)
        if user is None or not verify_password(password, user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect email or password",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This account is disabled.",
            )
        return user

    def issue_token(self, user: User) -> str:
        return create_access_token(user_id=user.id, email=user.email, role=user.role)


# --------------------------------------------------------------------------
# Dependencies
# --------------------------------------------------------------------------
def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Decode the bearer token and load the user it names.

    The user is re-read from the database on every request rather than trusted
    from the token body, so a deleted or demoted account stops working
    immediately instead of when its token happens to expire.
    """
    try:
        claims = decode_access_token(token)
    except jwt.PyJWTError:
        # Covers bad signature, malformed token and expiry alike -> 401.
        raise CREDENTIALS_EXCEPTION

    subject = claims.get("sub")
    if subject is None:
        raise CREDENTIALS_EXCEPTION
    try:
        user_id = int(subject)
    except (TypeError, ValueError):
        raise CREDENTIALS_EXCEPTION

    user = db.get(User, user_id)
    if user is None:
        raise CREDENTIALS_EXCEPTION
    return user


def get_current_active_user(current_user: User = Depends(get_current_user)) -> User:
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is disabled.",
        )
    return current_user


def require_role(*allowed_roles: str):
    """Dependency factory for role-based access control.

    Usage: Depends(require_role("admin"))
    Authenticated but wrong role -> 403 (not 401: the caller IS identified,
    they are simply not permitted).
    """

    def role_checker(current_user: User = Depends(get_current_active_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of these roles: {', '.join(allowed_roles)}",
            )
        return current_user

    return role_checker
