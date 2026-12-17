"""Phase 3: Assessments, Marks Import Preview/Commit (blank != 0), Student Summaries & Private Course Resources."""
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..auth import get_course_for_user, get_current_user, require_role
from ..database import get_db
from ..models import (
    Assessment,
    Course,
    CourseOffering,
    CourseResource,
    Mark,
    MarkRecord,
    MarksImport,
    Student,
    User,
)
from ..sanitize import sanitize_text
from ..seed import DEPARTMENT, SECTION, TERM
from ..services import import_pipeline, policy_calc
from .phase1_academic import write_audit
from .phase2_schedule import _authorize_offering_actor, _ensure_tz

router = APIRouter(tags=["phase3-marks-resources"])
STAFF = ("faculty", "admin")
PRIVATE_RES_DIR = Path(__file__).resolve().parents[2] / "private_uploads" / "resources"
ALLOWED_RES_EXTS = {
    ".pdf", ".txt", ".md", ".csv",
    ".doc", ".docx", ".ppt", ".pptx", ".xlsx",
    ".png", ".jpg", ".jpeg", ".webp",
}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


class AssessmentIn(BaseModel):
    offering_id: int
    title: str = Field(min_length=2)
    date: date
    assessment_type: str = "CIE"
    max_marks: float = Field(gt=0)
    weight: float = Field(default=1.0, gt=0)


class MarksCommitIn(BaseModel):
    idempotency_key: str = Field(min_length=6)
    resolutions: dict[str, int] = Field(default_factory=dict)


@router.get("/assessments")
def list_assessments(
    offering_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
) -> list[dict[str, Any]]:
    off = db.get(CourseOffering, offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    if user.role == "student":
        st = db.query(Student).filter(
            Student.course_id == off.course_id,
            func.lower(Student.email) == user.email.lower(),
        ).first()
        if not st:
            raise HTTPException(403, "Forbidden: not enrolled in this offering")
        rows = db.query(Assessment).filter(
            Assessment.offering_id == offering_id,
            Assessment.is_published.is_(True),
        ).order_by(Assessment.date.asc()).all()
    else:
        _authorize_offering_actor(db, user, off, datetime.now(UTC).date())
        rows = db.query(Assessment).filter(
            Assessment.offering_id == offering_id
        ).order_by(Assessment.date.asc()).all()
    return [
        {
            "assessment_id": a.assessment_id,
            "offering_id": a.offering_id,
            "title": a.title,
            "date": a.date.isoformat(),
            "assessment_type": a.assessment_type,
            "max_marks": a.max_marks,
            "weight": a.weight,
            "is_published": bool(a.is_published),
        }
        for a in rows
    ]


@router.post("/assessments", status_code=201)
def create_assessment(
    body: AssessmentIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    off = db.get(CourseOffering, body.offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    _authorize_offering_actor(db, user, off, body.date)
    clean_title = sanitize_text(body.title, max_len=80)
    a = Assessment(
        offering_id=body.offering_id,
        title=clean_title,
        date=body.date,
        assessment_type=body.assessment_type,
        max_marks=body.max_marks,
        weight=body.weight,
        is_published=False,
    )
    db.add(a)
    db.flush()
    write_audit(db, user, "assessment.create", "Assessment", a.assessment_id, None, f"{a.title} max={a.max_marks}")
    db.commit()
    return {
        "assessment_id": a.assessment_id,
        "title": a.title,
        "max_marks": a.max_marks,
        "is_published": a.is_published,
    }


def _sync_published_assessment_to_matrix(db: Session, off: CourseOffering, assessment: Assessment) -> None:
    """Propagate committed scored/absent rows into the Course Marks Matrix once published."""
    if not assessment.is_published:
        return
    records = db.query(MarkRecord).filter(MarkRecord.assessment_id == assessment.assessment_id).all()
    for r in records:
        if r.status not in ("Scored", "Zero", "Absent"):
            continue
        is_ab = r.status == "Absent"
        score_val = None if is_ab else r.score
        existing = db.query(Mark).filter(
            Mark.course_id == off.course_id,
            Mark.student_id == r.student_id,
            Mark.assessment_name == assessment.title,
        ).first()
        if existing:
            if not existing.is_locked:
                existing.max_marks = assessment.max_marks
                existing.marks_obtained = score_val
                existing.is_absent = is_ab
        else:
            db.add(Mark(
                student_id=r.student_id,
                course_id=off.course_id,
                assessment_name=assessment.title,
                max_marks=assessment.max_marks,
                marks_obtained=score_val,
                is_absent=is_ab,
            ))


@router.post("/assessments/{assessment_id}/publish")
def publish_assessment(
    assessment_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    a = db.get(Assessment, assessment_id)
    if not a:
        raise HTTPException(404, "Assessment not found")
    off = db.get(CourseOffering, a.offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    _authorize_offering_actor(db, user, off, a.date)
    old = a.is_published
    a.is_published = True
    _sync_published_assessment_to_matrix(db, off, a)
    write_audit(db, user, "assessment.publish", "Assessment", assessment_id, str(old), "True")
    db.commit()
    return {"assessment_id": assessment_id, "is_published": True}


@router.post("/assessments/{assessment_id}/marks-imports/preview")
async def preview_marks_import(
    assessment_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
    file: Annotated[UploadFile | None, File()] = None,
    raw_text: Annotated[str | None, Form()] = None,
) -> dict[str, Any]:
    a = db.get(Assessment, assessment_id)
    if not a:
        raise HTTPException(404, "Assessment not found")
    off = db.get(CourseOffering, a.offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    _authorize_offering_actor(db, user, off, a.date)
    roster = db.query(Student).filter(Student.course_id == off.course_id).order_by(Student.usn).all()
    if not roster:
        raise HTTPException(400, "Offering roster is empty")

    if file is not None:
        raw = await file.read()
        fname = file.filename or "upload"
    elif raw_text is not None:
        raw = raw_text.encode("utf-8")
        fname = "pasted.txt"
    else:
        raise HTTPException(400, "Provide either a file upload (CSV, XLSX, TXT, Photo) or raw_text")

    try:
        parsed = import_pipeline.parse_marks_source(raw, fname, a.max_marks, roster, override_text=raw_text)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None

    preview_id = str(uuid.uuid4())
    imp = MarksImport(
        preview_id=preview_id,
        assessment_id=assessment_id,
        actor_id=user.user_id,
        file_hash=str(parsed["file_hash"]),
        payload_json=json.dumps(parsed),
        can_commit=bool(parsed["can_commit"]),
        expires_at=datetime.now(UTC) + timedelta(minutes=30),
    )
    db.add(imp)
    db.commit()
    return {"preview_id": preview_id, "assessment_id": assessment_id, "max_marks": a.max_marks, **parsed}


@router.post("/marks-imports/{preview_id}/commit")
def commit_marks_import(
    preview_id: str,
    body: MarksCommitIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    imp = db.get(MarksImport, preview_id)
    if not imp:
        raise HTTPException(404, "Preview not found")
    existing = db.query(MarksImport).filter(MarksImport.idempotency_key == body.idempotency_key).first()
    if existing and existing.committed_at is not None:
        return {"status": "already_committed", "preview_id": existing.preview_id}
    if _ensure_tz(imp.expires_at) < datetime.now(UTC):
        raise HTTPException(410, "Marks preview expired")

    a = db.get(Assessment, imp.assessment_id)
    if not a:
        raise HTTPException(404, "Assessment not found")
    off = db.get(CourseOffering, a.offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    _authorize_offering_actor(db, user, off, a.date)
    payload = json.loads(imp.payload_json)
    if payload.get("errors") or payload.get("duplicates"):
        raise HTTPException(400, "Cannot commit marks import while errors or duplicates exist")

    roster_ids = {s.student_id for s in db.query(Student).filter(Student.course_id == off.course_id).all()}
    resolved_rows = list(payload.get("rows", []))
    unresolved = []
    for amb in payload.get("ambiguous", []):
        tok = amb["source_token"]
        chosen_sid = body.resolutions.get(tok)
        cand_ids = {c["student_id"] for c in amb["candidates"]}
        if chosen_sid and chosen_sid in cand_ids:
            chosen = next(c for c in amb["candidates"] if c["student_id"] == chosen_sid)
            resolved_rows.append({
                "token": tok,
                "student_id": chosen["student_id"],
                "usn": chosen["usn"],
                "name": chosen["name"],
                "status": amb["proposed_status"],
                "score": amb.get("score"),
            })
        else:
            unresolved.append(tok)

    if unresolved:
        raise HTTPException(400, f"Resolve ambiguous USN tokens first: {', '.join(unresolved)}")
    if not resolved_rows:
        raise HTTPException(400, "No valid student mark rows to commit")

    committed = 0
    for r in resolved_rows:
        if r["student_id"] not in roster_ids:
            continue
        rec = db.query(MarkRecord).filter(
            MarkRecord.assessment_id == a.assessment_id,
            MarkRecord.student_id == r["student_id"],
        ).first()
        if rec:
            rec.score = r["score"]
            rec.status = r["status"]
        else:
            db.add(MarkRecord(
                assessment_id=a.assessment_id,
                student_id=r["student_id"],
                score=r["score"],
                status=r["status"],
            ))
        committed += 1

    if a.is_published:
        db.flush()
        _sync_published_assessment_to_matrix(db, off, a)

    imp.idempotency_key = body.idempotency_key
    imp.committed_at = datetime.now(UTC)
    write_audit(db, user, "marks_import.commit", "Assessment", a.assessment_id, None, f"rows={committed}")
    db.commit()
    return {"assessment_id": a.assessment_id, "committed_count": committed, "is_published": a.is_published}


@router.get("/me/courses")
def my_courses_summary(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("student"))],
) -> dict[str, Any]:
    enrollments = db.query(Student).filter(func.lower(Student.email) == user.email.lower()).all()
    items = []
    for st in enrollments:
        off = db.query(CourseOffering).filter(CourseOffering.course_id == st.course_id).first()
        if off:
            items.append(policy_calc.student_offering_summary(db, st, off))
    return {"student_email": user.email, "courses": items}


@router.get("/me/courses/{course_id}/summary")
def my_course_summary(
    course_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("student"))],
    remaining_sessions: int = 30,
) -> dict[str, Any]:
    st = db.query(Student).filter(
        Student.course_id == course_id,
        func.lower(Student.email) == user.email.lower(),
    ).first()
    if not st:
        raise HTTPException(403, "You are not enrolled in this course")
    off = db.query(CourseOffering).filter(CourseOffering.course_id == course_id).first()
    if not off:
        raise HTTPException(404, "Course offering not found")
    return policy_calc.student_offering_summary(db, st, off, remaining_sessions=remaining_sessions)


@router.post("/resources", status_code=201)
async def upload_resource(
    resource_type: Annotated[str, Form(...)],
    title: Annotated[str, Form(...)],
    file: Annotated[UploadFile, File(...)],
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
    offering_id: Annotated[int | None, Form()] = None,
    course_id: Annotated[int | None, Form()] = None,
    semester: Annotated[int | None, Form()] = None,
    subject_code: Annotated[str | None, Form()] = None,
    exam_year: Annotated[int | None, Form()] = None,
    version: Annotated[str, Form()] = "v1",
) -> dict[str, Any]:
    off = db.get(CourseOffering, offering_id) if offering_id is not None else None
    course: Course | None = None
    if off is None and course_id is not None:
        course = get_course_for_user(db, user, course_id)
        off = db.query(CourseOffering).filter(CourseOffering.course_id == course.course_id).first()
        if off is None:
            off = CourseOffering(
                course_id=course.course_id,
                department=DEPARTMENT,
                term=TERM,
                section=SECTION,
                faculty_id=course.faculty_id,
                policy_version="v1.0",
                lab_attendance_rule="single_session",
            )
            db.add(off)
            db.flush()
    if off is None and subject_code:
        course = db.query(Course).filter(Course.course_code == subject_code.strip().upper()).first()
        if course:
            get_course_for_user(db, user, course.course_id)
            off = db.query(CourseOffering).filter(CourseOffering.course_id == course.course_id).first()
            if off is None:
                off = CourseOffering(
                    course_id=course.course_id,
                    department=DEPARTMENT,
                    term=TERM,
                    section=SECTION,
                    faculty_id=course.faculty_id,
                    policy_version="v1.0",
                    lab_attendance_rule="single_session",
                )
                db.add(off)
                db.flush()
    if not off:
        raise HTTPException(404, "Course offering not found")
    _authorize_offering_actor(db, user, off, datetime.now(UTC).date())
    if course is None:
        course = db.get(Course, off.course_id)

    clean_title = sanitize_text(title, max_len=160)
    if not clean_title:
        raise HTTPException(400, "Resource title is required")
    if resource_type not in ("notes", "slides", "question_paper", "syllabus"):
        raise HTTPException(400, "Invalid resource_type")
    if resource_type == "question_paper" and not exam_year:
        raise HTTPException(400, "exam_year is required for question_paper resources")

    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_RES_EXTS:
        raise HTTPException(400, f"Allowed file extensions: {', '.join(sorted(ALLOWED_RES_EXTS))}")
    raw = await file.read()
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(400, "Resource file must be between 1 byte and 10 MB")

    PRIVATE_RES_DIR.mkdir(parents=True, exist_ok=True)
    server_name = f"{uuid.uuid4()}{ext}"
    dest = PRIVATE_RES_DIR / server_name
    dest.write_bytes(raw)

    eff_sem = semester if semester and semester > 0 else (course.semester if course else 3)
    eff_code = sanitize_text(subject_code or (course.course_code if course else "GEN"), max_len=30).upper() or "GEN"
    res = CourseResource(
        offering_id=off.offering_id,
        semester=eff_sem,
        subject_code=eff_code,
        exam_year=exam_year,
        resource_type=resource_type,
        title=clean_title,
        file_path=server_name,
        version=sanitize_text(version, max_len=20) or "v1",
        is_published=True,
        uploaded_by_id=user.user_id,
    )
    db.add(res)
    db.flush()
    write_audit(db, user, "resource.upload", "CourseResource", res.resource_id, None, f"{eff_code}:{resource_type}:{clean_title}")
    db.commit()
    return {
        "resource_id": res.resource_id,
        "offering_id": off.offering_id,
        "course_id": off.course_id,
        "title": res.title,
        "resource_type": res.resource_type,
        "exam_year": res.exam_year,
        "file_ext": ext,
    }


@router.get("/resources")
def list_resources(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    semester: int | None = None,
    subject_code: str | None = None,
    resource_type: str | None = None,
    exam_year: int | None = None,
    course_id: int | None = None,
) -> list[dict[str, Any]]:
    q = (
        db.query(CourseResource, CourseOffering)
        .join(CourseOffering, CourseOffering.offering_id == CourseResource.offering_id)
        .filter(CourseResource.is_published.is_(True))
    )
    if user.role == "student":
        enrolled_cids = [
            s.course_id
            for s in db.query(Student).filter(func.lower(Student.email) == user.email.lower()).all()
        ]
        if not enrolled_cids:
            return []
        q = q.filter(CourseOffering.course_id.in_(enrolled_cids))
    elif user.role == "faculty":
        q = q.filter(CourseOffering.faculty_id == user.user_id)

    if course_id is not None:
        q = q.filter(CourseOffering.course_id == course_id)
    if semester is not None:
        q = q.filter(CourseResource.semester == semester)
    if subject_code:
        q = q.filter(CourseResource.subject_code == subject_code.strip().upper())
    if resource_type:
        q = q.filter(CourseResource.resource_type == resource_type)
    if exam_year is not None:
        q = q.filter(CourseResource.exam_year == exam_year)

    rows = q.order_by(CourseResource.created_at.desc()).all()
    return [
        {
            "resource_id": r.resource_id,
            "offering_id": r.offering_id,
            "course_id": o.course_id,
            "semester": r.semester,
            "subject_code": r.subject_code,
            "exam_year": r.exam_year,
            "resource_type": r.resource_type,
            "title": r.title,
            "version": r.version,
            "file_ext": Path(r.file_path).suffix.lower(),
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r, o in rows
    ]


@router.get("/resources/{resource_id}/download")
def download_resource(
    resource_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
) -> FileResponse:
    res = db.get(CourseResource, resource_id)
    if not res:
        raise HTTPException(404, "Resource not found")
    off = db.get(CourseOffering, res.offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    if user.role == "student":
        st = db.query(Student).filter(
            Student.course_id == off.course_id,
            func.lower(Student.email) == user.email.lower(),
        ).first()
        if not st:
            raise HTTPException(403, "Forbidden: not enrolled in this offering")
    elif user.role == "faculty" and off.faculty_id != user.user_id:
        raise HTTPException(403, "Forbidden: not assigned to this offering")

    fpath = (PRIVATE_RES_DIR / res.file_path).resolve()
    if not str(fpath).startswith(str(PRIVATE_RES_DIR.resolve())) or not fpath.is_file():
        raise HTTPException(404, "Resource file missing from private store")
    safe_title = "".join(ch if (ch.isalnum() or ch in ("-", "_", " ")) else "_" for ch in (res.title or "")).strip().replace(" ", "_")
    dl_name = f"{safe_title or f'{res.subject_code}_{res.resource_type}'}{fpath.suffix}"
    return FileResponse(
        path=str(fpath),
        filename=dl_name,
        headers={"X-Content-Type-Options": "nosniff"},
    )
