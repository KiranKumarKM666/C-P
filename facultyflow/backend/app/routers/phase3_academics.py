"""Phase 3: Assessments, Marks Import Preview/Commit (blank != 0), Student Summaries & Private Course Resources."""
import hashlib
import json
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import get_current_user, require_role
from ..database import get_db
from ..models import (
    Assessment, Course, CourseOffering, CourseResource, MarkRecord, MarksImport,
    Student, User,
)
from ..services import policy_calc
from .phase1_academic import write_audit
from .phase2_schedule import _authorize_offering_actor, _ensure_tz

router = APIRouter(tags=["phase3-marks-resources"])
STAFF = ("faculty", "admin")
PRIVATE_RES_DIR = Path(__file__).resolve().parents[2] / "private_uploads" / "resources"
ALLOWED_RES_EXTS = {".pdf", ".txt", ".md", ".csv"}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024

MARK_STATUS_WORDS = {
    "a": ("Absent", None),
    "ab": ("Absent", None),
    "absent": ("Absent", None),
    "ns": ("Not Submitted", None),
    "not submitted": ("Not Submitted", None),
    "ex": ("Exempt", None),
    "exempt": ("Exempt", None),
    "": ("Not Submitted", None),
}


class AssessmentIn(BaseModel):
    offering_id: int
    title: str = Field(min_length=2)
    date: date
    assessment_type: str = "CIE"
    max_marks: float = Field(gt=0)
    weight: float = Field(default=1.0, gt=0)


class MarksCommitIn(BaseModel):
    idempotency_key: str = Field(min_length=6)


@router.get("/assessments")
def list_assessments(offering_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    off = db.get(CourseOffering, offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    if user.role == "student":
        st = db.query(Student).filter(Student.course_id == off.course_id, Student.email == user.email).first()
        if not st:
            raise HTTPException(403, "Forbidden: not enrolled in this offering")
        rows = db.query(Assessment).filter(Assessment.offering_id == offering_id, Assessment.is_published == True).order_by(Assessment.date.asc()).all()
    else:
        _authorize_offering_actor(db, user, off, datetime.now(timezone.utc).date())
        rows = db.query(Assessment).filter(Assessment.offering_id == offering_id).order_by(Assessment.date.asc()).all()
    return [{
        "assessment_id": a.assessment_id, "offering_id": a.offering_id, "title": a.title,
        "date": a.date.isoformat(), "assessment_type": a.assessment_type,
        "max_marks": a.max_marks, "weight": a.weight, "is_published": bool(a.is_published),
    } for a in rows]


@router.post("/assessments", status_code=201)
def create_assessment(body: AssessmentIn, db: Session = Depends(get_db), user: User = Depends(require_role(*STAFF))):
    off = db.get(CourseOffering, body.offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    _authorize_offering_actor(db, user, off, body.date)
    a = Assessment(
        offering_id=body.offering_id, title=body.title.strip(), date=body.date,
        assessment_type=body.assessment_type, max_marks=body.max_marks, weight=body.weight,
        is_published=False,
    )
    db.add(a)
    db.flush()
    write_audit(db, user, "assessment.create", "Assessment", a.assessment_id, None, f"{a.title} max={a.max_marks}")
    db.commit()
    return {"assessment_id": a.assessment_id, "title": a.title, "max_marks": a.max_marks, "is_published": a.is_published}


@router.post("/assessments/{assessment_id}/publish")
def publish_assessment(assessment_id: int, db: Session = Depends(get_db), user: User = Depends(require_role(*STAFF))):
    a = db.get(Assessment, assessment_id)
    if not a:
        raise HTTPException(404, "Assessment not found")
    off = db.get(CourseOffering, a.offering_id)
    _authorize_offering_actor(db, user, off, a.date)
    old = a.is_published
    a.is_published = True
    write_audit(db, user, "assessment.publish", "Assessment", assessment_id, str(old), "True")
    db.commit()
    return {"assessment_id": assessment_id, "is_published": True}


def _match_student(tok: str, roster: list[Student]):
    up = tok.strip().upper()
    exact = [s for s in roster if s.usn.upper() == up]
    if len(exact) == 1:
        return "matched", exact[0]
    suf = [s for s in roster if s.usn.upper().endswith(up)]
    if len(suf) == 1:
        return "matched", suf[0]
    if len(suf) > 1:
        return "ambiguous", suf
    return "unmatched", None


def _parse_marks_lines(raw_text: str, max_marks: float, roster: list[Student]) -> dict:
    rows, errors, duplicates, unmatched = [], [], [], []
    seen = set()
    for ln_no, raw_ln in enumerate(raw_text.splitlines(), 1):
        line = raw_ln.strip()
        if not line:
            continue
        # Formats: "021 18", "123 - 18", "1RV24CS021, 18", "034", "034 A"
        m = re.match(r"^([A-Z0-9]{2,20})(?:[\s,\-:]+(.*))?$", line, re.IGNORECASE)
        if not m:
            errors.append({"line": ln_no, "raw": line, "error": "Unparseable line"})
            continue
        tok = m.group(1).strip().upper()
        val_raw = (m.group(2) or "").strip()
        if tok in seen:
            duplicates.append({"line": ln_no, "token": tok, "error": f"Duplicate USN token {tok}"})
            continue
        seen.add(tok)

        kind, match = _match_student(tok, roster)
        if kind != "matched":
            unmatched.append({"line": ln_no, "token": tok, "reason": kind})
            continue

        low_val = val_raw.lower()
        if low_val in MARK_STATUS_WORDS:
            st, score = MARK_STATUS_WORDS[low_val]
            rows.append({
                "line": ln_no, "token": tok, "student_id": match.student_id, "usn": match.usn,
                "name": match.name, "status": st, "score": score,
            })
        else:
            try:
                num = float(val_raw)
            except ValueError:
                errors.append({"line": ln_no, "token": tok, "error": f"Non-numeric mark '{val_raw}'"})
                continue
            if num < 0 or num > max_marks:
                errors.append({"line": ln_no, "token": tok, "error": f"Score {num} out of valid range [0, {max_marks}]"})
                continue
            st = "Zero" if num == 0 else "Scored"
            rows.append({
                "line": ln_no, "token": tok, "student_id": match.student_id, "usn": match.usn,
                "name": match.name, "status": st, "score": num,
            })

    can_commit = len(errors) == 0 and len(duplicates) == 0 and len(rows) > 0
    return {
        "file_hash": hashlib.sha256(raw_text.encode("utf-8")).hexdigest(),
        "rows": rows, "errors": errors, "duplicates": duplicates, "unmatched": unmatched,
        "can_commit": can_commit,
    }


@router.post("/assessments/{assessment_id}/marks-imports/preview")
def preview_marks_import(
    assessment_id: int,
    raw_text: str = Form(...),
    db: Session = Depends(get_db),
    user: User = Depends(require_role(*STAFF)),
):
    a = db.get(Assessment, assessment_id)
    if not a:
        raise HTTPException(404, "Assessment not found")
    off = db.get(CourseOffering, a.offering_id)
    _authorize_offering_actor(db, user, off, a.date)
    roster = db.query(Student).filter(Student.course_id == off.course_id).order_by(Student.usn).all()
    if not roster:
        raise HTTPException(400, "Offering roster is empty")

    parsed = _parse_marks_lines(raw_text, a.max_marks, roster)
    preview_id = str(uuid.uuid4())
    imp = MarksImport(
        preview_id=preview_id, assessment_id=assessment_id, actor_id=user.user_id,
        file_hash=parsed["file_hash"], payload_json=json.dumps(parsed),
        can_commit=parsed["can_commit"], expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
    )
    db.add(imp)
    db.commit()
    return {"preview_id": preview_id, "assessment_id": assessment_id, "max_marks": a.max_marks, **parsed}


@router.post("/marks-imports/{preview_id}/commit")
def commit_marks_import(preview_id: str, body: MarksCommitIn, db: Session = Depends(get_db), user: User = Depends(require_role(*STAFF))):
    imp = db.get(MarksImport, preview_id)
    if not imp:
        raise HTTPException(404, "Preview not found")
    existing = db.query(MarksImport).filter(MarksImport.idempotency_key == body.idempotency_key).first()
    if existing and existing.committed_at is not None:
        return {"status": "already_committed", "preview_id": existing.preview_id}
    if _ensure_tz(imp.expires_at) < datetime.now(timezone.utc):
        raise HTTPException(410, "Marks preview expired")

    a = db.get(Assessment, imp.assessment_id)
    off = db.get(CourseOffering, a.offering_id)
    _authorize_offering_actor(db, user, off, a.date)
    payload = json.loads(imp.payload_json)
    if not payload["can_commit"] or payload["errors"] or payload["duplicates"] or not payload["rows"]:
        raise HTTPException(400, "Cannot commit marks import while errors or duplicates exist")

    committed = 0
    for r in payload["rows"]:
        rec = db.query(MarkRecord).filter(
            MarkRecord.assessment_id == a.assessment_id,
            MarkRecord.student_id == r["student_id"],
        ).first()
        if rec:
            rec.score = r["score"]
            rec.status = r["status"]
        else:
            db.add(MarkRecord(
                assessment_id=a.assessment_id, student_id=r["student_id"],
                score=r["score"], status=r["status"],
            ))
        committed += 1

    imp.idempotency_key = body.idempotency_key
    imp.committed_at = datetime.now(timezone.utc)
    write_audit(db, user, "marks_import.commit", "Assessment", a.assessment_id, None, f"rows={committed}")
    db.commit()
    return {"assessment_id": a.assessment_id, "committed_count": committed, "is_published": a.is_published}


@router.get("/me/courses")
def my_courses_summary(db: Session = Depends(get_db), user: User = Depends(require_role("student"))):
    enrollments = db.query(Student).filter(Student.email == user.email).all()
    items = []
    for st in enrollments:
        off = db.query(CourseOffering).filter(CourseOffering.course_id == st.course_id).first()
        if off:
            items.append(policy_calc.student_offering_summary(db, st, off))
    return {"student_email": user.email, "courses": items}


@router.get("/me/courses/{course_id}/summary")
def my_course_summary(course_id: int, remaining_sessions: int = 30, db: Session = Depends(get_db), user: User = Depends(require_role("student"))):
    st = db.query(Student).filter(Student.course_id == course_id, Student.email == user.email).first()
    if not st:
        raise HTTPException(403, "You are not enrolled in this course")
    off = db.query(CourseOffering).filter(CourseOffering.course_id == course_id).first()
    if not off:
        raise HTTPException(404, "Course offering not found")
    return policy_calc.student_offering_summary(db, st, off, remaining_sessions=remaining_sessions)


@router.post("/resources", status_code=201)
async def upload_resource(
    offering_id: int = Form(...),
    semester: int = Form(...),
    subject_code: str = Form(...),
    resource_type: str = Form(...),
    title: str = Form(...),
    exam_year: Optional[int] = Form(None),
    version: str = Form("v1"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(require_role(*STAFF)),
):
    off = db.get(CourseOffering, offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    _authorize_offering_actor(db, user, off, datetime.now(timezone.utc).date())
    if resource_type not in ("notes", "slides", "question_paper", "syllabus"):
        raise HTTPException(400, "Invalid resource_type")
    if resource_type == "question_paper" and not exam_year:
        raise HTTPException(400, "exam_year is required for question_paper resources")

    ext = Path(file.filename or "file.txt").suffix.lower()
    if ext not in ALLOWED_RES_EXTS:
        raise HTTPException(400, f"Allowed file extensions: {', '.join(sorted(ALLOWED_RES_EXTS))}")
    raw = await file.read()
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(400, "Resource file must be between 1 byte and 5 MB")

    PRIVATE_RES_DIR.mkdir(parents=True, exist_ok=True)
    server_name = f"{uuid.uuid4()}{ext}"
    dest = PRIVATE_RES_DIR / server_name
    dest.write_bytes(raw)

    res = CourseResource(
        offering_id=offering_id, semester=semester, subject_code=subject_code.strip().upper(),
        exam_year=exam_year, resource_type=resource_type, title=title.strip(),
        file_path=server_name, version=version, is_published=True, uploaded_by_id=user.user_id,
    )
    db.add(res)
    db.flush()
    write_audit(db, user, "resource.upload", "CourseResource", res.resource_id, None, f"{subject_code}:{resource_type}:{title}")
    db.commit()
    return {"resource_id": res.resource_id, "title": res.title, "resource_type": res.resource_type, "exam_year": res.exam_year}


@router.get("/resources")
def list_resources(
    semester: Optional[int] = None,
    subject_code: Optional[str] = None,
    resource_type: Optional[str] = None,
    exam_year: Optional[int] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    q = db.query(CourseResource).filter(CourseResource.is_published == True)
    if user.role == "student":
        enrolled_cids = [s.course_id for s in db.query(Student).filter(Student.email == user.email).all()]
        off_ids = [o.offering_id for o in db.query(CourseOffering).filter(CourseOffering.course_id.in_(enrolled_cids)).all()] if enrolled_cids else []
        if not off_ids:
            return []
        q = q.filter(CourseResource.offering_id.in_(off_ids))
    elif user.role == "faculty":
        off_ids = [o.offering_id for o in db.query(CourseOffering).filter(CourseOffering.faculty_id == user.user_id).all()]
        q = q.filter(CourseResource.offering_id.in_(off_ids)) if off_ids else q.filter(CourseResource.offering_id == -1)

    if semester is not None:
        q = q.filter(CourseResource.semester == semester)
    if subject_code:
        q = q.filter(CourseResource.subject_code == subject_code.strip().upper())
    if resource_type:
        q = q.filter(CourseResource.resource_type == resource_type)
    if exam_year is not None:
        q = q.filter(CourseResource.exam_year == exam_year)

    rows = q.order_by(CourseResource.created_at.desc()).all()
    return [{
        "resource_id": r.resource_id, "offering_id": r.offering_id, "semester": r.semester,
        "subject_code": r.subject_code, "exam_year": r.exam_year, "resource_type": r.resource_type,
        "title": r.title, "version": r.version,
    } for r in rows]


@router.get("/resources/{resource_id}/download")
def download_resource(resource_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    res = db.get(CourseResource, resource_id)
    if not res:
        raise HTTPException(404, "Resource not found")
    off = db.get(CourseOffering, res.offering_id)
    if user.role == "student":
        st = db.query(Student).filter(Student.course_id == off.course_id, Student.email == user.email).first()
        if not st:
            raise HTTPException(403, "Forbidden: not enrolled in this offering")
    elif user.role == "faculty" and off.faculty_id != user.user_id:
        raise HTTPException(403, "Forbidden: not assigned to this offering")

    fpath = (PRIVATE_RES_DIR / res.file_path).resolve()
    if not str(fpath).startswith(str(PRIVATE_RES_DIR.resolve())) or not fpath.is_file():
        raise HTTPException(404, "Resource file missing from private store")
    return FileResponse(path=str(fpath), filename=f"{res.subject_code}_{res.resource_type}{fpath.suffix}")
