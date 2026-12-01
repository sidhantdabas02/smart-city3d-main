"""Authentication endpoints."""
from fastapi import APIRouter, Depends, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.core.security import ACCESS_TOKEN_EXPIRE_MINUTES
from app.database import get_db
from app.models import User
from app.schemas.user import Token, UserCreate, UserResponse
from app.services.auth import AuthService, get_current_active_user, require_role

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user",
    description="Creates an account with the 'user' role. Roles cannot be self-assigned.",
)
def register(payload: UserCreate, db: Session = Depends(get_db)):
    return AuthService(db).register(payload)


@router.post(
    "/login",
    response_model=Token,
    summary="Log in and receive a JWT",
    description=(
        "OAuth2 password flow. Send form fields `username` (your email) and "
        "`password`; returns a bearer access token."
    ),
)
def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    service = AuthService(db)
    # OAuth2PasswordRequestForm always calls the identifier "username";
    # this project uses the email address as that identifier.
    user = service.authenticate(form_data.username, form_data.password)
    return Token(
        access_token=service.issue_token(user),
        token_type="bearer",
        expires_in_minutes=ACCESS_TOKEN_EXPIRE_MINUTES,
    )


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Current user",
    description="Returns the account identified by the bearer token.",
)
def read_current_user(current_user: User = Depends(get_current_active_user)):
    return current_user


@router.get(
    "/users",
    response_model=list[UserResponse],
    summary="List users (admin only)",
    description="Demonstrates role-based access control: non-admins receive 403.",
)
def list_users(
    _: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
    skip: int = 0,
    limit: int = 100,
):
    from sqlalchemy import select

    return db.scalars(select(User).order_by(User.id).offset(skip).limit(min(limit, 500))).all()
