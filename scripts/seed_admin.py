import sys
from pathlib import Path

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import func

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.config import settings
from backend.app.database import Base, SessionLocal, engine
from backend.app.models import User
from backend.app.security import hash_password


def main():
    email = (settings.admin_email or "").strip().lower()
    password = settings.admin_password or ""
    if not email or not password:
        raise SystemExit("Set ADMIN_EMAIL and ADMIN_PASSWORD in the environment")
    try:
        email = str(TypeAdapter(EmailStr).validate_python(email)).lower()
    except ValidationError as exc:
        raise SystemExit("ADMIN_EMAIL must be a valid email address") from exc
    if len(password) < 12:
        raise SystemExit("ADMIN_PASSWORD must contain at least 12 characters")
    if len(password.encode("utf-8")) > 72:
        raise SystemExit("ADMIN_PASSWORD must be at most 72 UTF-8 bytes")
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        user = db.query(User).filter(func.lower(User.email) == email).first()
        if user:
            user.role = "admin"
            user.is_active = True
            user.hashed_password = hash_password(password)
        else:
            user = User(email=email, full_name="Administrator", hashed_password=hash_password(password), role="admin")
            db.add(user)
        db.commit()
        print(f"Administrator account configured for {email}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
