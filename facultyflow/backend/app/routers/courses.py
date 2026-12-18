import secrets
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from ..auth import get_course_for_user, hash_password, require_role
from ..database import get_db
from ..models import (
    AbsenceExplanation,
    Advisory,
    Attendance,
    AttendanceAuditLog,
    AttendanceCorrectionRequest,
    CorrectionRequest,
    Course,
    CourseOffering,
    GuardianLink,
    Intervention,
    Mark,
    MarkRecord,
    MarksAuditLog,
    Student,
    StudentCredential,
    StudentCredentialFolder,
    User,
    WhatsAppMessage,
)
from ..schemas import CourseCreate, StudentCreate
from ..seed import (
    BITM_SUBJECTS,
    DEPARTMENT,
    SECTION,
    TERM,
    sync_bitm_students_from_anchor,
)
from ..services import uploads
from ..services.analytics import course_summary, detect_deficits, strip_internal
from ..services.parent_notifications import (
    AttendanceAlertState,
    ParentDelivery,
    ParentRequestReceipt,
)

router = APIRouter(tags=["courses"])
STAFF = ("faculty", "admin")


def course_dict(c: Course, db: Session, student_count: int | None = None) -> dict[str, Any]:
    count = (
        student_count
        if student_count is not None
        else db.query(Student).filter(Student.course_id == c.course_id).count()
    )
    return {
        "course_id": c.course_id,
        "course_name": c.course_name,
        "course_code": c.course_code,
        "semester": c.semester,
        "faculty_id": c.faculty_id,
        "faculty_name": c.faculty.name if c.faculty else "",
        "faculty_label": c.faculty_label if c.faculty_label is not None else (c.faculty.name if c.faculty else ""),
        "category": c.category,
        "student_count": count,
    }


@router.get("/courses")
def list_courses(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> list[dict[str, Any]]:
    q = db.query(Course).options(joinedload(Course.faculty))
    if user.role == "faculty":
        q = q.filter(Course.faculty_id == user.user_id)
    courses = q.order_by(Course.course_code).all()
    counts = dict(
        db.query(Student.course_id, func.count(Student.student_id))
        .group_by(Student.course_id)
        .all()
    )
    return [course_dict(c, db, student_count=int(counts.get(c.course_id, 0))) for c in courses]


@router.post("/courses", status_code=201)
def create_course(
    body: CourseCreate,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(require_role("admin"))],
) -> dict[str, Any]:
    teacher = db.get(User, body.faculty_id)
    if not teacher or teacher.role not in ("faculty", "admin", "hod"):
        raise HTTPException(400, "Choose a valid faculty member")
    if db.query(Course).filter(Course.course_code == body.course_code.strip()).first():
        raise HTTPException(409, "Course code already exists")
    c = Course(
        course_name=body.course_name.strip(),
        course_code=body.course_code.strip(),
        semester=body.semester,
        faculty_id=body.faculty_id,
        faculty_label=teacher.name,
        category="Theory",
    )
    db.add(c)
    db.flush()
    db.add(CourseOffering(
        course_id=c.course_id,
        department=DEPARTMENT,
        term=TERM,
        section=SECTION,
        faculty_id=c.faculty_id,
        policy_version="v1.0",
        lab_attendance_rule="single_session",
    ))
    db.commit()
    db.refresh(c)
    return course_dict(c, db, student_count=0)


@router.get("/courses/{course_id}")
def get_course(
    course_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    c = get_course_for_user(db, user, course_id)
    return course_dict(c, db)


@router.get("/courses/{course_id}/students")
def list_students(
    course_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> list[dict[str, Any]]:
    get_course_for_user(db, user, course_id)
    rows = db.query(Student).filter(Student.course_id == course_id).order_by(Student.usn).all()
    return [
        {"student_id": s.student_id, "usn": s.usn, "name": s.name, "email": s.email}
        for s in rows
    ]


DEMO_STUDENTS = [
    ("3BR25AI001", "Aarav Sharma"),
    ("3BR25AI002", "Bhavana Rao"),
    ("3BR25AI003", "Chetan Gowda"),
    ("3BR25AI004", "Divya Nair"),
    ("3BR25AI005", "Eshan Verma"),
    ("3BR25AI006", "Farah Khan"),
    ("3BR25AI007", "Girish Hegde"),
    ("3BR25AI008", "Harshitha B"),
    ("3BR25AI009", "Ibrahim Syed"),
    ("3BR25AI010", "Jhanvi Reddy"),
    ("3BR25AI011", "Karthik Menon"),
    ("3BR25AI012", "Lavanya Shetty"),
    ("3BR25AI013", "Manoj Kulkarni"),
    ("3BR25AI014", "Nandini Joshi"),
    ("3BR25AI015", "Pranav Patil"),
]


def _enroll_student_with_user(
    db: Session,
    course_id: int,
    usn: str,
    name: str,
    email: str | None = None,
) -> tuple[Student, str]:
    """Create course enrollment and matching Student Portal user account with random temp credential if absent."""
    clean_usn = usn.strip().upper()
    clean_name = name.strip()
    stu_email = (email or f"{clean_usn.lower()}@student.college.edu").strip().lower()
    s = Student(usn=clean_usn, name=clean_name, email=stu_email, course_id=course_id)
    db.add(s)
    if not db.query(User).filter(func.lower(User.email) == stu_email).first():
        temp_pw = secrets.token_urlsafe(12)
        db.add(User(
            name=clean_name,
            email=stu_email,
            password_hash=hash_password(temp_pw),
            role="student",
            is_active=True,
            token_version=1,
        ))
    return s, stu_email


@router.post("/courses/{course_id}/students", status_code=201)
def add_student(
    course_id: int,
    body: StudentCreate,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    course = get_course_for_user(db, user, course_id)
    usn = body.usn.strip().upper()
    if db.query(Student).filter(Student.usn == usn, Student.course_id == course_id).first():
        raise HTTPException(409, f"USN {usn} already exists")
    s, stu_email = _enroll_student_with_user(db, course_id, usn, body.name, body.email)
    db.flush()

    synced_courses = 1
    if body.sync_all_subjects:
        bitm_codes = {m["course_code"] for m in BITM_SUBJECTS}
        if course.course_code in bitm_codes:
            q = db.query(Course).filter(Course.course_code.in_(bitm_codes))
            if user.role == "faculty":
                q = q.filter(Course.faculty_id == user.user_id)
            for other in q.all():
                if other.course_id == course_id:
                    continue
                exists = db.query(Student).filter(Student.usn == usn, Student.course_id == other.course_id).first()
                if not exists:
                    db.add(Student(usn=usn, name=s.name, email=stu_email, course_id=other.course_id))
                    synced_courses += 1

    db.commit()
    return {
        "student_id": s.student_id,
        "usn": s.usn,
        "name": s.name,
        "login_email": stu_email,
        "activation_mode": "generated_temp_password",
        "synced_courses": synced_courses,
    }


@router.post("/courses/sync-from-anchor")
def sync_cohort_from_anchor(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, int]:
    """Enroll all students from 1BAI305 (DSA) into all accessible BITM subjects."""
    allowed_cids: set[int] | None = None
    if user.role == "faculty":
        allowed_cids = {
            cid for (cid,) in db.query(Course.course_id).filter(Course.faculty_id == user.user_id).all()
        }
    res = sync_bitm_students_from_anchor(db, allowed_course_ids=allowed_cids)
    db.commit()
    return res


@router.post("/courses/{course_id}/students/demo", status_code=201)
def seed_demo_students_for_course(
    course_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    """Idempotently enroll the synthetic 15-student demo cohort into a course."""
    get_course_for_user(db, user, course_id)
    existing = {u.upper() for (u,) in db.query(Student.usn).filter(Student.course_id == course_id).all()}
    added = 0
    for usn, name in DEMO_STUDENTS:
        if usn.upper() in existing:
            continue
        _enroll_student_with_user(db, course_id, usn, name)
        existing.add(usn.upper())
        added += 1
    db.commit()
    total = db.query(Student).filter(Student.course_id == course_id).count()
    return {
        "added": added,
        "total_enrolled": total,
        "activation_mode": "generated_temp_password",
        "generated_password_set": True,
    }


@router.delete("/courses/{course_id}/students/{student_id}")
def delete_student(
    course_id: int,
    student_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, int]:
    get_course_for_user(db, user, course_id)
    s = db.get(Student, student_id)
    if not s or s.course_id != course_id:
        raise HTTPException(404, "Student not found in this course")
    for model in (
        AttendanceAuditLog,
        MarksAuditLog,
        CorrectionRequest,
        AttendanceCorrectionRequest,
        AbsenceExplanation,
        Intervention,
        WhatsAppMessage,
        GuardianLink,
        MarkRecord,
        Attendance,
        Mark,
        Advisory,
        ParentDelivery,
        ParentRequestReceipt,
        AttendanceAlertState,
    ):
        db.query(model).filter(model.student_id == student_id).delete(synchronize_session=False)

    for cred_model in (StudentCredential, StudentCredentialFolder):
        db.query(cred_model).filter(cred_model.student_id == student_id).update(
            {"student_id": None}, synchronize_session=False
        )

    db.delete(s)
    db.commit()
    return {"deleted": student_id}


@router.put("/courses/{course_id}/students/{student_id}")
def update_student(
    course_id: int,
    student_id: int,
    body: StudentCreate,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    get_course_for_user(db, user, course_id)
    s = db.get(Student, student_id)
    if not s or s.course_id != course_id:
        raise HTTPException(404, "Student not found in this course")
    usn = body.usn.strip().upper()
    existing = db.query(Student).filter(
        Student.usn == usn,
        Student.course_id == course_id,
        Student.student_id != student_id,
    ).first()
    if existing:
        raise HTTPException(409, f"USN {usn} already exists")
    s.usn = usn
    s.name = body.name.strip()
    s.email = body.email.strip().lower() if body.email else None
    db.commit()
    db.refresh(s)
    return {"student_id": s.student_id, "usn": s.usn, "name": s.name, "email": s.email}


@router.post("/courses/{course_id}/students/upload")
def upload_students(
    course_id: int,
    file: Annotated[UploadFile, File(...)],
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    course = get_course_for_user(db, user, course_id)
    df = uploads.read_table(file.file.read(), file.filename or "")
    return uploads.import_students(db, course, df)


@router.get("/courses/{course_id}/summary")
def summary(
    course_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> list[dict[str, Any]]:
    get_course_for_user(db, user, course_id)
    return strip_internal(course_summary(db, course_id))


@router.get("/courses/{course_id}/deficits")
def deficits(
    course_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> list[dict[str, Any]]:
    get_course_for_user(db, user, course_id)
    return detect_deficits(db, course_id)


@router.get("/deficits")
def deficits_query(
    course_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> list[dict[str, Any]]:
    get_course_for_user(db, user, course_id)
    return detect_deficits(db, course_id)


@router.get("/dashboard")
def dashboard(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
    course_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 200,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any] | list[dict[str, Any]]:
    if course_id is not None:
        get_course_for_user(db, user, course_id)
        rows = strip_internal(course_summary(db, course_id))
        att_vals = [r["attendance_pct"] for r in rows if r["attendance_pct"] is not None]
        cie_vals = [r["cie_pct"] for r in rows if r["cie_pct"] is not None]
        return {
            "kpis": {
                "total_students": len(rows),
                "safe": sum(r["attendance_status"] == "Safe" for r in rows),
                "advisory": sum(r["attendance_status"] == "Advisory" for r in rows),
                "critical": sum(r["attendance_status"] == "Critical" for r in rows),
                "avg_attendance": round(sum(att_vals) / len(att_vals), 1) if att_vals else 0.0,
                "avg_cie": round(sum(cie_vals) / len(cie_vals), 1) if cie_vals else 0.0,
            },
            "students": rows,
        }
    q = db.query(Course).options(joinedload(Course.faculty))
    if user.role == "faculty":
        q = q.filter(Course.faculty_id == user.user_id)
    courses = q.order_by(Course.course_code).offset(offset).limit(limit).all()
    counts = dict(
        db.query(Student.course_id, func.count(Student.student_id))
        .group_by(Student.course_id)
        .all()
    )
    out = []
    for c in courses:
        rows = course_summary(db, c.course_id)
        critical_count = sum(r["attendance_status"] == "Critical" for r in rows)
        advisory_count = sum(r["attendance_status"] == "Advisory" for r in rows)
        safe_count = sum(r["attendance_status"] == "Safe" for r in rows)
        low_cie_count = sum(any("CIE" in x and "cutoff" in x for x in r["reasons"]) for r in rows)
        out.append({
            **course_dict(c, db, student_count=int(counts.get(c.course_id, 0))),
            # Legacy names
            "critical": critical_count,
            "advisory": advisory_count,
            "safe": safe_count,
            "low_cie": low_cie_count,
            "flagged": sum(bool(r["reasons"]) for r in rows),
            "total_students": len(rows),
            # React-expected names
            "critical_count": critical_count,
            "advisory_count": advisory_count,
            "low_cie_count": low_cie_count,
        })
    return out


TEMPLATES = {
    "students": (
        "usn,name,email\n"
        "3BR25AI001,Aarav Sharma,3br25ai001@student.college.edu\n"
        "3BR25AI002,Bhavana Rao,3br25ai002@student.college.edu\n"
        "3BR25AI003,Chetan Gowda,3br25ai003@student.college.edu\n"
        "3BR25AI004,Divya Nair,3br25ai004@student.college.edu\n"
        "3BR25AI005,Eshan Verma,3br25ai005@student.college.edu\n"
    ),
    "attendance": "usn,date,status,reason\n3BR25AI001,2026-09-07,Present,\n3BR25AI002,2026-09-07,Absent,Medical leave\n",
    "marks": "usn,assessment,max_marks,marks\n3BR25AI001,Test 1,25,22.5\n3BR25AI002,Test 1,25,AB\n",
}


@router.get("/templates/{kind}")
def template(kind: str) -> Response:
    if kind not in TEMPLATES:
        raise HTTPException(404, "Unknown template")
    return Response(
        TEMPLATES[kind],
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={kind}_template.csv"},
    )
