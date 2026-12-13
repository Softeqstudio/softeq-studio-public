"""Create an administrator, or reset an existing administrator's password.

Usage (from the project root):
    python scripts/create_admin.py
"""
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import func, select  # noqa: E402

from app.database import SessionLocal, init_db  # noqa: E402
from app.models import AdminUser  # noqa: E402
from app.security import hash_password, password_problems  # noqa: E402


def main() -> None:
    init_db()
    username = input("Username: ").strip()
    if not username:
        sys.exit("A username is required.")
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Repeat password: "):
        sys.exit("The passwords do not match.")
    problems = password_problems(password)
    if problems:
        sys.exit("Password rejected: " + " ".join(problems))

    with SessionLocal() as db:
        admin = db.scalar(select(AdminUser).where(func.lower(AdminUser.username) == username.lower()))
        if admin:
            admin.password_hash = hash_password(password)
            admin.must_change_password = False
            admin.is_active = True
            print(f"Password reset for '{admin.username}'.")
        else:
            db.add(AdminUser(username=username, display_name=username,
                             password_hash=hash_password(password)))
            print(f"Administrator '{username}' created.")
        db.commit()


if __name__ == "__main__":
    main()
