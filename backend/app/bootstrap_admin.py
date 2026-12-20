"""Create the first administrator interactively."""
import getpass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .auth import passwords
from .database import engine
from .models import User
from .schemas import Credentials


def main():
    email = input("Administrator email: ").strip()
    password = getpass.getpass("Password (at least 12 characters): ")
    confirm = getpass.getpass("Confirm password: ")
    if password != confirm:
        raise SystemExit("Passwords do not match")
    data = Credentials(email=email, password=password)
    with Session(engine) as db:
        if db.scalar(select(func.count(User.id))) != 0:
            raise SystemExit("Bootstrap requires an empty user table. Existing administrators can create users.")
        db.add(User(email=data.email.lower(), role="Admin", password_hash=passwords.hash(password)))
        db.commit()
    print("Administrator created")


if __name__ == "__main__":
    main()
