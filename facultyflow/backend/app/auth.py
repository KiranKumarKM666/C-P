import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated

import bcrypt
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import ALGORITHM, SECRET_KEY, TOKEN_MINUTES
from .database import get_db
from .models import Course, User

bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    if not password or not hashed:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


def create_token(user: User) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user.user_id),
        "role": user.role,
        "tv": int(getattr(user, "token_version", 1) or 1),
        "iat": int(now.timestamp()),
        "jti": uuid.uuid4().hex,
        "exp": now + timedelta(minutes=TOKEN_MINUTES),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    if creds is None:
        raise HTTPException(401, "Not logged in")
    try:
        data = jwt.decode(creds.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        sub = data.get("sub")
        if not isinstance(sub, str) or not sub.isdigit():
            raise HTTPException(401, "Session expired. Log in again.")
        user = db.get(User, int(sub))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(401, "Session expired. Log in again.") from None
    if user is None:
        raise HTTPException(401, "User no longer exists")
    if not user.is_active:
        raise HTTPException(401, "Account is inactive")
    token_tv = data.get("tv")
    if token_tv is None or int(token_tv) != int(user.token_version or 1):
        raise HTTPException(401, "Session expired. Log in again.")
    return user


def require_role(*roles: str) -> Callable[..., User]:
    """Dependency: the role is checked on the server for every request."""
    allowed = set(roles)
    if "admin" in allowed:
        allowed.add("hod")

    def checker(user: Annotated[User, Depends(get_current_user)]) -> User:
        if user.role not in allowed:
            raise HTTPException(403, "Access denied")
        return user
    return checker


def get_course_for_user(db: Session, user: User, course_id: int) -> Course:
    """Ownership check: faculty may only touch their own courses."""
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(404, "Course not found")
    if user.role in ("admin", "hod"):
        return course
    if user.role == "faculty" and course.faculty_id == user.user_id:
        return course
    raise HTTPException(403, "Access denied")
