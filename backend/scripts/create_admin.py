"""Create or promote an admin user.

Registration deliberately never grants the admin role, so the first admin has
to be created out-of-band. This is an operations task, not an API.

    python -m scripts.create_admin --email admin@example.com --password '...'
    python -m scripts.create_admin --email existing@example.com --promote
"""
from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path
from typing import Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.core.security import hash_password
from app.database import SessionLocal
from app.models import ROLE_ADMIN, User


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Create or promote an admin user.")
    parser.add_argument("--email", required=True)
    parser.add_argument(
        "--password",
        help="Omit to be prompted (avoids the password landing in shell history).",
    )
    parser.add_argument(
        "--promote",
        action="store_true",
        help="Promote an existing account instead of creating a new one.",
    )
    args = parser.parse_args(argv)

    session = SessionLocal()
    try:
        existing = session.scalar(select(User).where(User.email == args.email))

        if args.promote:
            if existing is None:
                print(f"No user with email {args.email}.")
                return 1
            existing.role = ROLE_ADMIN
            session.commit()
            print(f"Promoted {args.email} to admin (id={existing.id}).")
            return 0

        if existing is not None:
            print(f"User {args.email} already exists (id={existing.id}, role={existing.role}).")
            print("Use --promote to grant admin.")
            return 1

        password = args.password or getpass.getpass("Password: ")
        if len(password) < 8:
            print("Password must be at least 8 characters.")
            return 1

        user = User(
            email=args.email,
            hashed_password=hash_password(password),
            role=ROLE_ADMIN,
        )
        session.add(user)
        session.commit()
        session.refresh(user)
        print(f"Created admin {user.email} (id={user.id}).")
        return 0
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
