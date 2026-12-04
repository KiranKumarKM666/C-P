from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..auth import get_course_for_user, require_role
from ..config import SETTINGS
from ..database import get_db
from ..models import Student, User, WhatsAppMessage
from ..services.analytics import course_summary

router = APIRouter(tags=["whatsapp"])
STAFF = ("faculty", "admin")


class WhatsAppDraftIn(BaseModel):
    student_id: int
    course_id: int
    parent_phone: str = "+91-9000000000"
    parent_opt_in: bool = True


@router.post("/whatsapp/draft", status_code=201)
def create_whatsapp_draft(body: WhatsAppDraftIn, db: Session = Depends(get_db),
                          user: User = Depends(require_role(*STAFF))):
    course = get_course_for_user(db, user, body.course_id)
    student = db.get(Student, body.student_id)
    if not student or student.course_id != course.course_id:
        raise HTTPException(404, "Student not found in this course")
    row = next(r for r in course_summary(db, course.course_id) if r["student_id"] == student.student_id)
    att = row["attendance_pct"] if row["attendance_pct"] is not None else 0
    msg_text = (
        f"Dear Parent, this is an automated academic update from FacultyFlow. "
        f"Your ward {student.name}'s attendance in {course.course_code} is currently {att}%, "
        f"below the required {SETTINGS['critical_below']:g}%. Please contact the class mentor for further details."
    )
    msg = WhatsAppMessage(
        student_id=student.student_id, course_id=course.course_id,
        parent_phone=body.parent_phone, parent_opt_in=body.parent_opt_in,
        message_text=msg_text, status="Draft", drafted_by=user.name,
    )
    db.add(msg)
    db.commit()
    return {"message_id": msg.message_id, "status": msg.status, "message_text": msg.message_text}


@router.post("/whatsapp/{message_id}/approve")
def approve_whatsapp(message_id: int, db: Session = Depends(get_db),
                     user: User = Depends(require_role(*STAFF))):
    msg = db.get(WhatsAppMessage, message_id)
    if not msg:
        raise HTTPException(404, "WhatsApp draft not found")
    get_course_for_user(db, user, msg.course_id)
    msg.status = "Approved"
    msg.approved_by = user.name
    db.commit()
    return {"message_id": msg.message_id, "status": msg.status, "approved_by": msg.approved_by}


@router.post("/whatsapp/{message_id}/send")
def send_whatsapp(message_id: int, db: Session = Depends(get_db),
                  user: User = Depends(require_role(*STAFF))):
    msg = db.get(WhatsAppMessage, message_id)
    if not msg:
        raise HTTPException(404, "WhatsApp message not found")
    get_course_for_user(db, user, msg.course_id)
    if msg.status != "Approved":
        raise HTTPException(400, "Message must be approved before sending")
    if not msg.parent_opt_in:
        raise HTTPException(400, "Parent opt-in is required before sending WhatsApp templates")
    msg.status = "Delivered"
    msg.sent_at = datetime.now(timezone.utc)
    db.commit()
    return {"message_id": msg.message_id, "status": msg.status, "sent_at": msg.sent_at.isoformat()}


@router.get("/courses/{course_id}/whatsapp")
def list_whatsapp(course_id: int, db: Session = Depends(get_db),
                  user: User = Depends(require_role(*STAFF))):
    get_course_for_user(db, user, course_id)
    rows = (db.query(WhatsAppMessage, Student)
            .join(Student, Student.student_id == WhatsAppMessage.student_id)
            .filter(WhatsAppMessage.course_id == course_id)
            .order_by(WhatsAppMessage.created_at.desc()).all())
    return [{
        "message_id": m.message_id, "student_id": m.student_id,
        "usn": s.usn, "student_name": s.name, "parent_phone": m.parent_phone,
        "parent_opt_in": m.parent_opt_in, "message_text": m.message_text,
        "status": m.status, "drafted_by": m.drafted_by, "approved_by": m.approved_by,
        "created_at": m.created_at.isoformat() if m.created_at else None,
        "sent_at": m.sent_at.isoformat() if m.sent_at else None,
    } for m, s in rows]
