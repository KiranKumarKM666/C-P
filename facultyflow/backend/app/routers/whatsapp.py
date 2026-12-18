from datetime import UTC, datetime
from typing import Annotated, Any, Literal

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
SIMULATED_DISCLAIMER = "Simulated queue for hackathon demo; not connected to live Meta WhatsApp Cloud API."


class WhatsAppDraftIn(BaseModel):
    student_id: int
    course_id: int
    purpose: Literal["attendance", "marks", "document_notice"] = "attendance"
    parent_phone: str = "+91-9000000000"
    parent_opt_in: bool = True


@router.post("/whatsapp/draft", status_code=201)
def create_whatsapp_draft(
    body: WhatsAppDraftIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    course = get_course_for_user(db, user, body.course_id)
    student = db.get(Student, body.student_id)
    if not student or student.course_id != course.course_id:
        raise HTTPException(404, "Student not found in this course")
    row = next(r for r in course_summary(db, course.course_id) if r["student_id"] == student.student_id)
    att = row["attendance_pct"] if row["attendance_pct"] is not None else 0

    if body.purpose == "document_notice":
        msg_text = (
            f"Academic Notice ({course.course_code}): An official attendance/academic summary notice "
            f"for {student.name} is ready on the FacultyFlow portal. Please sign in to review."
        )
        tpl = "portal_document_notice_v1"
    elif body.purpose == "marks":
        msg_text = (
            f"Academic Update ({course.course_code}): Please check the FacultyFlow student portal "
            f"for {student.name}'s latest Continuous Internal Evaluation (CIE) update."
        )
        tpl = "portal_cie_notice_v1"
    else:
        msg_text = (
            f"Academic Update ({course.course_code}): {student.name}'s attendance is currently {att}% "
            f"(required: {SETTINGS['critical_below']:g}%). Please review details on the portal or contact the mentor."
        )
        tpl = "attendance_alert_v1"

    msg = WhatsAppMessage(
        student_id=student.student_id,
        course_id=course.course_id,
        parent_phone=body.parent_phone,
        parent_opt_in=body.parent_opt_in,
        template_name=tpl,
        message_text=msg_text,
        status="Draft",
        drafted_by=user.name,
    )
    db.add(msg)
    db.commit()
    return {
        "message_id": msg.message_id,
        "status": msg.status,
        "template_name": msg.template_name,
        "message_text": msg.message_text,
        "mode": "simulated",
        "disclaimer": SIMULATED_DISCLAIMER,
    }


@router.post("/whatsapp/{message_id}/approve")
def approve_whatsapp(
    message_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    msg = db.get(WhatsAppMessage, message_id)
    if not msg:
        raise HTTPException(404, "WhatsApp draft not found")
    get_course_for_user(db, user, msg.course_id)
    if msg.status == "Failed":
        raise HTTPException(400, "Recipient opted out")
    msg.status = "Approved"
    msg.approved_by = user.name
    db.commit()
    return {
        "message_id": msg.message_id,
        "status": msg.status,
        "approved_by": msg.approved_by,
        "mode": "simulated",
    }


@router.post("/whatsapp/{message_id}/send")
def send_whatsapp(
    message_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    msg = db.get(WhatsAppMessage, message_id)
    if not msg:
        raise HTTPException(404, "WhatsApp message not found")
    get_course_for_user(db, user, msg.course_id)
    if msg.status == "Delivered":
        return {
            "message_id": msg.message_id,
            "status": msg.status,
            "already_delivered": True,
            "sent_at": msg.sent_at.isoformat() if msg.sent_at else None,
            "mode": "simulated",
            "disclaimer": SIMULATED_DISCLAIMER,
        }
    if msg.status != "Approved":
        raise HTTPException(400, "Message must be approved before sending")
    if not msg.parent_opt_in:
        raise HTTPException(400, "Recipient opt-in is required before sending template messages")
    msg.status = "Delivered"
    msg.sent_at = datetime.now(UTC)
    db.commit()
    return {
        "message_id": msg.message_id,
        "status": msg.status,
        "already_delivered": False,
        "sent_at": msg.sent_at.isoformat(),
        "mode": "simulated",
        "disclaimer": SIMULATED_DISCLAIMER,
    }


@router.post("/whatsapp/{message_id}/opt-out")
def opt_out_whatsapp(
    message_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    msg = db.get(WhatsAppMessage, message_id)
    if not msg:
        raise HTTPException(404, "WhatsApp message not found")
    get_course_for_user(db, user, msg.course_id)
    msg.parent_opt_in = False
    msg.status = "Failed"
    db.commit()
    return {"message_id": msg.message_id, "parent_opt_in": False, "status": msg.status}


@router.get("/courses/{course_id}/whatsapp")
def list_whatsapp(
    course_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> list[dict[str, Any]]:
    get_course_for_user(db, user, course_id)
    rows = (
        db.query(WhatsAppMessage, Student)
        .join(Student, Student.student_id == WhatsAppMessage.student_id)
        .filter(WhatsAppMessage.course_id == course_id)
        .order_by(WhatsAppMessage.created_at.desc())
        .all()
    )
    return [
        {
            "message_id": m.message_id,
            "student_id": m.student_id,
            "usn": s.usn,
            "student_name": s.name,
            "parent_phone": m.parent_phone,
            "parent_opt_in": m.parent_opt_in,
            "template_name": m.template_name,
            "message_text": m.message_text,
            "status": m.status,
            "drafted_by": m.drafted_by,
            "approved_by": m.approved_by,
            "mode": "simulated",
            "created_at": m.created_at.isoformat() if m.created_at else None,
            "sent_at": m.sent_at.isoformat() if m.sent_at else None,
        }
        for m, s in rows
    ]
