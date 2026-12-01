"""Password hashing and JWT creation/verification.

Library choices:

* bcrypt directly, not passlib. passlib 1.7.4 is unmaintained and crashes
  against bcrypt >= 4.1/5.x (it reads bcrypt.__about__, which was removed).
  The bcrypt package's own API is small enough that the wrapper bought nothing.
* PyJWT, not python-jose. Both are lightweight; PyJWT is actively maintained
  and is what FastAPI's own docs use.

Nothing secret is hardcoded here: every value is read from the environment.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import bcrypt
import jwt
from dotenv import load_dotenv

load_dotenv()

SECRET_KEY = os.getenv("JWT_SECRET_KEY")
if not SECRET_KEY:
    # Fail fast at import time rather than issuing unsigned/forgeable tokens.
    raise RuntimeError(
        "JWT_SECRET_KEY is not set in the environment (.env). "
        "Generate one with: python -c \"import secrets; print(secrets.token_urlsafe(64))\""
    )

ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "30"))

# bcrypt hashes at most 72 bytes and raises on longer input, so the limit is
# enforced here and mirrored by max_length on the Pydantic schema.
MAX_PASSWORD_BYTES = 72


def hash_password(password: str) -> str:
    """bcrypt with a per-password random salt (generated inside gensalt()).

    Two users with the same password therefore get different hashes, so a
    leaked table cannot be attacked by grouping identical hashes.
    """
    encoded = password.encode("utf-8")
    if len(encoded) > MAX_PASSWORD_BYTES:
        raise ValueError(f"Password must be at most {MAX_PASSWORD_BYTES} bytes.")
    return bcrypt.hashpw(encoded, bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Constant-time comparison via bcrypt.checkpw; never raises on bad input."""
    try:
        encoded = plain_password.encode("utf-8")
        if len(encoded) > MAX_PASSWORD_BYTES:
            return False
        return bcrypt.checkpw(encoded, hashed_password.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def create_access_token(
    *,
    user_id: int,
    email: str,
    role: str,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """Sign a JWT carrying just enough to identify the caller and their role.

    `sub` is the user id as a string (the JWT spec requires a string subject).
    No password or hash ever enters the token: the payload is only base64
    encoded, not encrypted, so anyone holding the token can read it.
    """
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    payload: Dict[str, Any] = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "iat": now,
        "exp": expire,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> Dict[str, Any]:
    """Verify signature and expiry, returning the claims.

    Raises jwt.PyJWTError (InvalidSignatureError, ExpiredSignatureError, ...)
    which the auth dependency turns into a 401.
    """
    return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
