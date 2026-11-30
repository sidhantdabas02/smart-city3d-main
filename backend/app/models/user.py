from datetime import datetime

from sqlalchemy import Boolean, String
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.database import Base

# Deliberately just two roles. Anything richer (permissions, groups, scopes)
# would be speculation until there is a requirement for it.
ROLE_ADMIN = "admin"
ROLE_USER = "user"
ROLES = (ROLE_ADMIN, ROLE_USER)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)

    # Login identifier. Unique + indexed: the uniqueness is enforced by the
    # database, not just by an application check, so two concurrent
    # registrations cannot both succeed.
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)

    # bcrypt output, never the password itself. Never exposed by any schema.
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)

    role: Mapped[str] = mapped_column(String(20), default=ROLE_USER, nullable=False, index=True)

    # Lets an account be disabled without deleting it (and without
    # invalidating audit history that references the user).
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
