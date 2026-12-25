import datetime as dt
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..auth import (
    create_token,
    get_current_user,
    hash_password,
    require_role,
    verify_password,
)
from ..config import SETTINGS
from ..database import get_db
from ..models import Course, PasswordResetRequest, PolicySetting, Student, User
from ..sanitize import validate_password_strength
from ..schemas import (
    LoginIn,
    PasswordResetRequestIn,
    PasswordResetResolveIn,
    ProfileUpdateIn,
    SettingsIn,
    StudentRegisterIn,
    UserCreate,
    UserUpdate,
)
from ..seed import ANCHOR_COURSE_CODE, DEPARTMENT

router = APIRouter(tags=["auth"])


def user_dict(u: User) -> dict[str, object]:
    return {"user_id": u.user_id, "name": u.name, "email": u.email, "role": u.role}


def settings_dict() -> dict[str, float]:
    return {
        "attendance_critical": SETTINGS["critical_below"],
        "attendance_advisory": SETTINGS["advisory_upto"],
        "cie_low": SETTINGS["cie_cutoff"],
        "cie_drop": SETTINGS["drop_points"],
    }


@router.post("/auth/login")
def login(body: LoginIn, db: Annotated[Session, Depends(get_db)]) -> dict[str, object]:
    clean_email = body.email.strip().lower()
    if not clean_email or not body.password:
        raise HTTPException(401, "Incorrect email or password")
    user = db.query(User).filter(func.lower(func.trim(User.email)) == clean_email).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Incorrect email or password")
    if not user.is_active:
        raise HTTPException(401, "Account is inactive")
    return {"token": create_token(user), "user": user_dict(user)}


@router.post("/auth/register", status_code=201)
def register_student(body: StudentRegisterIn, db: Annotated[Session, Depends(get_db)]) -> dict[str, object]:
    if db.query(User).filter(func.lower(User.email) == body.email.lower()).first():
        raise HTTPException(409, "A user with this email already exists")

    if body.course_id is not None:
        target_course = db.get(Course, body.course_id)
        if not target_course:
            raise HTTPException(404, "Course not found")
    else:
        target_course = (
            db.query(Course).filter(Course.course_code == ANCHOR_COURSE_CODE).first()
            or db.query(Course).order_by(Course.course_id.asc()).first()
        )
        if not target_course:
            raise HTTPException(400, "No active course available for registration")

    existing_by_usn = db.query(Student).filter(func.upper(Student.usn) == body.usn).all()
    for st_row in existing_by_usn:
        if st_row.email and st_row.email.strip().lower() != body.email.lower():
            raise HTTPException(409, f"USN {body.usn} is already registered to another email")

    existing_by_email = db.query(Student).filter(func.lower(Student.email) == body.email.lower()).all()
    for st_row in existing_by_email:
        if st_row.usn.strip().upper() != body.usn:
            raise HTTPException(409, "Email is already linked to a different USN")

    matched_in_target = False
    for st_row in existing_by_usn:
        st_row.email = body.email
        st_row.name = body.name
        if st_row.course_id == target_course.course_id:
            matched_in_target = True

    if not matched_in_target:
        db.add(Student(
            usn=body.usn,
            name=body.name,
            email=body.email,
            course_id=target_course.course_id,
        ))

    user = User(
        name=body.name,
        email=body.email,
        password_hash=hash_password(body.password),
        role="student",
        is_active=True,
        token_version=1,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"token": create_token(user), "user": user_dict(user)}


@router.get("/auth/me")
def me(user: Annotated[User, Depends(get_current_user)]) -> dict[str, object]:
    return user_dict(user)


@router.get("/users")
def list_users(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_role("admin"))],
    role: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 500,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict[str, object]]:
    q = db.query(User)
    if role:
        q = q.filter(User.role == role)
    return [user_dict(u) for u in q.order_by(User.name).offset(offset).limit(limit)]


@router.post("/users", status_code=201)
def create_user(
    body: UserCreate,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_role("admin"))],
) -> dict[str, object]:
    if db.query(User).filter(func.lower(User.email) == body.email.lower()).first():
        raise HTTPException(409, "A user with this email already exists")
    u = User(
        name=body.name.strip(),
        email=body.email,
        role=body.role,
        password_hash=hash_password(body.password),
        is_active=True,
        token_version=1,
    )
    db.add(u)
    db.commit()
    return user_dict(u)


@router.put("/users/{user_id}")
def update_user(
    user_id: int,
    body: UserUpdate,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_role("admin"))],
) -> dict[str, object]:
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    if body.name is not None:
        u.name = body.name.strip()
    if body.email is not None:
        email = body.email.strip().lower()
        if db.query(User).filter(func.lower(User.email) == email, User.user_id != user_id).first():
            raise HTTPException(409, "A user with this email already exists")
        u.email = email
    if body.password is not None:
        try:
            validate_password_strength(body.password, u.email)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        u.password_hash = hash_password(body.password)
        u.token_version = int(u.token_version or 1) + 1
        u.password_changed_at = datetime.now(UTC)
    if body.role is not None:
        u.role = body.role
    db.commit()
    db.refresh(u)
    return user_dict(u)


@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_role("admin"))],
) -> dict[str, int]:
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    if u.role in ("admin", "hod") and db.query(User).filter(User.role.in_(("admin", "hod"))).count() <= 1:
        raise HTTPException(400, "Cannot delete the final admin account")
    db.delete(u)
    db.commit()
    return {"deleted": user_id}


@router.put("/auth/me")
def update_profile(
    body: ProfileUpdateIn,
    db: Annotated[Session, Depends(get_db)],
    current: Annotated[User, Depends(get_current_user)],
) -> dict[str, object]:
    old_email = current.email
    eff_new_pw = body.new_password if (body.new_password is not None and body.new_password != "") else (
        body.password if (body.password is not None and body.password != "") else None
    )
    email_changed = body.email is not None and body.email.lower() != current.email.lower()
    pw_changed = eff_new_pw is not None

    if (email_changed or pw_changed) and (
        not body.current_password or not verify_password(body.current_password, current.password_hash)
    ):
        raise HTTPException(400, "Current password is required and must be valid")

    target_email = body.email if body.email is not None else current.email
    if email_changed and db.query(User).filter(func.lower(User.email) == target_email.lower(), User.user_id != current.user_id).first():
        raise HTTPException(409, "A user with this email already exists")
    if email_changed:
        current.email = target_email

    if pw_changed and eff_new_pw is not None:
        try:
            validate_password_strength(eff_new_pw, target_email)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        current.password_hash = hash_password(eff_new_pw)

    if body.name is not None:
        current.name = body.name.strip()

    if email_changed or pw_changed:
        current.token_version = int(current.token_version or 1) + 1
        current.password_changed_at = datetime.now(UTC)

    # Keep linked Student records synchronized with updated name/email
    linked_students = db.query(Student).filter(func.lower(Student.email) == old_email.lower()).all()
    for st_row in linked_students:
        if body.name is not None:
            st_row.name = current.name
        if email_changed:
            st_row.email = current.email

    db.commit()
    db.refresh(current)
    return {"token": create_token(current), "user": user_dict(current)}


@router.post("/auth/forgot-password", status_code=202)
def forgot_password(
    body: PasswordResetRequestIn,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, object]:
    email = body.email.strip().lower()
    request = PasswordResetRequest(
        email=email,
        reason=(body.reason or "").strip() or None,
        status="Pending",
    )
    db.add(request)
    db.commit()
    return {"submitted": True, "message": "Your request was sent to the HOD/Admin."}


@router.get("/auth/password-requests")
def password_requests(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_role("admin"))],
) -> list[dict[str, object]]:
    rows = db.query(PasswordResetRequest).order_by(PasswordResetRequest.created_at.desc()).all()
    return [
        {
            "request_id": r.request_id,
            "email": r.email,
            "reason": r.reason,
            "status": r.status,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.post("/auth/password-requests/{request_id}/resolve")
def resolve_password_request(
    request_id: int,
    body: PasswordResetResolveIn,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_role("admin"))],
) -> dict[str, object]:
    request = db.get(PasswordResetRequest, request_id)
    if not request:
        raise HTTPException(404, "Request not found")
    if len(body.new_password.encode("utf-8")) > 72:
        raise HTTPException(422, "Password cannot exceed 72 bytes")
    clean_email = (request.email or "").strip().lower()
    user = db.query(User).filter(func.lower(func.trim(User.email)) == clean_email).first()
    if not user:
        request.status = "Account not found"
        db.commit()
        return {"resolved": False, "status": request.status}
    user.password_hash = hash_password(body.new_password)
    user.token_version = int(user.token_version or 1) + 1
    user.password_changed_at = datetime.now(UTC)
    request.status = "Resolved"
    db.commit()
    return {"resolved": True, "status": "Resolved"}


@router.get("/settings")
def get_settings(_: Annotated[User, Depends(get_current_user)]) -> dict[str, float]:
    return settings_dict()


@router.put("/settings")
def update_settings(
    body: SettingsIn,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_role("admin"))],
) -> dict[str, float]:
    SETTINGS.update(body.model_dump())
    policy = (
        db.query(PolicySetting)
        .filter(PolicySetting.department == DEPARTMENT, PolicySetting.status == "Effective")
        .order_by(PolicySetting.policy_id.desc())
        .first()
    ) or (
        db.query(PolicySetting)
        .filter(PolicySetting.status == "Effective")
        .order_by(PolicySetting.policy_id.desc())
        .first()
    )
    if policy:
        policy.min_attendance_pct = float(body.critical_below)
        policy.advisory_upto = float(body.advisory_upto)
        policy.cie_cutoff_pct = float(body.cie_cutoff)
        policy.drop_points = float(body.drop_points)
    else:
        db.add(PolicySetting(
            department=DEPARTMENT,
            version="v1.0",
            source_doc="BITM AI & ML Academic Ordinance",
            effective_date=dt.date(2026, 9, 7),
            min_attendance_pct=float(body.critical_below),
            advisory_upto=float(body.advisory_upto),
            cie_cutoff_pct=float(body.cie_cutoff),
            drop_points=float(body.drop_points),
            late_weight=1.0,
            on_duty_counts=True,
            excused_in_denominator=False,
            same_day_lock_hour=23,
            status="Effective",
        ))
    db.commit()
    return settings_dict()
