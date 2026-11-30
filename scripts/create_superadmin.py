"""Create the first super admin.

Usage: python -m scripts.create_superadmin EMAIL [PASSWORD]
If PASSWORD is omitted you are prompted (so it stays out of shell history).
"""
import getpass
import sys

from sqlalchemy import select

from app.db import SessionLocal
from app.models import User
from app.security import hash_password


def create_superadmin(email: str, password: str) -> User:
    email = email.lower()
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == email)):
            raise SystemExit(f"User {email} already exists")
        user = User(email=email, password_hash=hash_password(password), is_superadmin=True)
        db.add(user)
        db.commit()
        return user


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    pw = sys.argv[2] if len(sys.argv) > 2 else getpass.getpass("Password: ")
    created = create_superadmin(sys.argv[1], pw)
    print(f"Created super admin {created.email} (id {created.id})")
