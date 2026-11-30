"""User and token schemas.

UserResponse has no hashed_password field, so the hash cannot leak through an
API response even by accident: Pydantic serialises only the fields declared
here, so adding a column to the model never silently exposes it.
"""
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, EmailStr, Field

from .common import ORMBase

Role = Literal["admin", "user"]

# bcrypt truncates/rejects beyond 72 bytes, so the ceiling is enforced at the
# edge rather than surfacing as a 500 from the hashing call.
PASSWORD_MIN = 8
PASSWORD_MAX = 72


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)
    # NOTE: `role` is intentionally NOT accepted here. If registration took a
    # role, anyone could POST {"role": "admin"} and grant themselves admin.
    # Self-registration always yields a plain user; admins are created by
    # scripts/create_admin.py or by an existing admin.


class UserResponse(ORMBase):
    id: int
    email: EmailStr
    role: Role
    is_active: bool
    created_at: datetime


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int


class TokenPayload(BaseModel):
    """Decoded JWT claims, validated rather than trusted as a raw dict."""

    sub: str
    email: Optional[EmailStr] = None
    role: Optional[Role] = None
