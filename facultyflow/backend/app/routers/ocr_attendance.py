import datetime as dt
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import get_course_for_user, require_role
from ..database import get_db
from ..models import Attendance, AttendanceAuditLog, User
from ..schemas import campus_today
from ..services import ocr_parser

router = APIRouter(tags=["ocr-attendance"])
STAFF = ("faculty", "admin")


class OcrConfirmRecord(BaseModel):
    student_id: int
    status: Literal["Present", "Absent", "Late", "On Duty", "Excused"]
    reason: str | None = None


class OcrConfirmIn(BaseModel):
    course_id: int
    date: dt.date
    period: int = Field(default=1, ge=1, le=10)
    records: list[OcrConfirmRecord] = Field(default_factory=list)
    mark_remaining_present: bool = False
    source_note: str = "OCR/Text roll-call confirmation"


@router.post("/attendance/ocr/parse")
def parse_ocr_attendance(
    course_id: Annotated[int, Form(...)],
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
    text: Annotated[str, Form()] = "",
    file: Annotated[UploadFile | None, File()] = None,
) -> dict[str, Any]:
    course = get_course_for_user(db, user, course_id)
    ocr_provider = "text_input"
    extracted_text = text or ""

    if file is not None:
        raw = file.file.read()
        try:
            img_text, ocr_provider = ocr_parser.extract_text_from_image(raw, file.filename or "")
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        if img_text and not extracted_text.strip():
            extracted_text = img_text

    parsed = ocr_parser.parse_roll_call(extracted_text, course.students)
    return {
        **parsed,
        "course_id": course.course_id,
        "ocr_provider": ocr_provider,
        "extracted_text": extracted_text,
    }


@router.post("/attendance/ocr/confirm")
def confirm_ocr_attendance(
    body: OcrConfirmIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    if body.date > campus_today():
        raise HTTPException(400, "Date cannot be in the future")
    course = get_course_for_user(db, user, body.course_id)
    roster_ids = {s.student_id for s in course.students}
    by_sid = {r.student_id: r for r in body.records if r.student_id in roster_ids}

    if body.mark_remaining_present:
        for sid in roster_ids:
            if sid not in by_sid:
                by_sid[sid] = OcrConfirmRecord(student_id=sid, status="Present", reason=None)

    saved = 0
    for sid, rec_in in by_sid.items():
        existing = db.query(Attendance).filter(
            Attendance.course_id == course.course_id,
            Attendance.student_id == sid,
            Attendance.date == body.date,
            Attendance.period == body.period,
        ).first()
        if existing:
            if existing.is_locked:
                continue
            old_st = existing.status
            existing.status = rec_in.status
            existing.reason = rec_in.reason
            if old_st != rec_in.status:
                db.add(AttendanceAuditLog(
                    attendance_id=existing.attendance_id,
                    student_id=sid,
                    course_id=course.course_id,
                    old_status=old_st,
                    new_status=rec_in.status,
                    reason=body.source_note,
                    editor_id=user.user_id,
                    editor_name=user.name,
                ))
        else:
            att = Attendance(
                student_id=sid,
                course_id=course.course_id,
                date=body.date,
                period=body.period,
                status=rec_in.status,
                reason=rec_in.reason,
            )
            db.add(att)
        saved += 1

    db.commit()
    return {
        "confirmed": saved,
        "date": body.date.isoformat(),
        "period": body.period,
        "confirmed_by": user.name,
    }
