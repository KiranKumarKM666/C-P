"""Phase 4: Absence Explanations, Private Complaints, 5-Queue HOD Inbox, Guardians & Channel Messaging."""
import hashlib
import hmac
import os
import urllib.parse
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..auth import get_course_for_user, get_current_user, require_role
from ..config import ENVIRONMENT, WHATSAPP_ALLOW_INSECURE_DEV
from ..database import get_db
from ..models import (
    AbsenceExplanation,
    AttendanceCorrectionRequest,
    ClassSession,
    Complaint,
    ComplaintReply,
    CorrectionRequest,
    CourseOffering,
    DelegatedEditPermission,
    EnrollmentRequest,
    GuardianLink,
    MessageCampaign,
    MessageDelivery,
    PasswordResetRequest,
    ScheduleOverride,
    Student,
    User,
)
from ..sanitize import sanitize_text
from ..seed import TIMEZONE
from .phase1_academic import write_audit
from .phase2_schedule import _authorize_offering_actor

router = APIRouter(tags=["phase4-support-messaging"])
STAFF = ("faculty", "admin")
PRIVATE_PROOFS_DIR = Path(__file__).resolve().parents[2] / "private_uploads" / "proofs"
PRIVATE_COMPLAINTS_DIR = Path(__file__).resolve().parents[2] / "private_uploads" / "complaints"
ALLOWED_PROOF_EXTS = {".pdf", ".png", ".jpg", ".jpeg", ".txt"}
MAX_FILE_BYTES = 5 * 1024 * 1024


class AbsenceReviewIn(BaseModel):
    status: str  # Reviewed | Accepted | Declined
    note: str = ""


class ComplaintIn(BaseModel):
    category: str = Field(default="studies")
    severity: str = Field(default="Normal")
    against_faculty_id: int | None = None
    escalate_to_principal: bool = False
    description: str = Field(min_length=5)

    @field_validator("description")
    @classmethod
    def clean_desc(cls, v: str) -> str:
        cleaned = sanitize_text(v, max_len=2000)
        if len(cleaned) < 5:
            raise ValueError("Description must be at least 5 characters")
        return cleaned


class ComplaintReplyIn(BaseModel):
    body: str = Field(min_length=1)

    @field_validator("body")
    @classmethod
    def clean_body(cls, v: str) -> str:
        cleaned = sanitize_text(v, max_len=2000)
        if not cleaned:
            raise ValueError("Reply cannot be empty")
        return cleaned


class ComplaintStatusIn(BaseModel):
    status: Literal["Open", "In Review", "Resolved", "Closed"]


class GuardianLinkIn(BaseModel):
    student_id: int
    guardian_name: str = Field(min_length=1, max_length=100)
    relationship_type: str = "Parent"
    phone: str = Field(min_length=8, max_length=30)
    verified: bool = True
    opt_in: bool = True
    opt_in_source: str = "signed_intake_form"
    digest_mode: str = "eod_digest"
    allow_marks: bool = False
    quiet_hours_start: int = Field(default=21, ge=0, le=23)
    quiet_hours_end: int = Field(default=7, ge=0, le=23)

    @field_validator("guardian_name", "phone")
    @classmethod
    def clean_text_fields(cls, v: str) -> str:
        cleaned = sanitize_text(v, max_len=100)
        if not cleaned:
            raise ValueError("Field cannot be empty")
        return cleaned


class MessageDraftIn(BaseModel):
    channel: str = "whatsapp"  # in_app | whatsapp | click_to_chat
    purpose: str = "attendance"  # attendance | marks | resource | general
    template_name: str = "attendance_digest_v1"
    student_ids: list[int]
    recipient_type: str = "guardian"  # guardian | student
    message_text: str | None = None
    force_send_hour: int | None = None


def _iso_min(items: list[Any], attr: str = "created_at") -> str | None:
    vals = [getattr(x, attr) for x in items if getattr(x, attr, None) is not None]
    if not vals:
        return None
    oldest = min(vals)
    return oldest.isoformat() if hasattr(oldest, "isoformat") else str(oldest)


def _save_private_file(base_dir: Path, raw: bytes, orig_name: str) -> str:
    ext = Path(orig_name or "file.txt").suffix.lower()
    if ext not in ALLOWED_PROOF_EXTS:
        raise HTTPException(400, f"Allowed file extensions: {', '.join(sorted(ALLOWED_PROOF_EXTS))}")
    if not raw or len(raw) > MAX_FILE_BYTES:
        raise HTTPException(400, "Attachment must be between 1 byte and 5 MB")
    base_dir.mkdir(parents=True, exist_ok=True)
    srv_name = f"{uuid.uuid4()}{ext}"
    (base_dir / srv_name).write_bytes(raw)
    return srv_name


# ─── Absence Explanations ─────────────────────────────────────────────────────

@router.post("/absence-explanations", status_code=201)
async def submit_absence_explanation(
    session_id: Annotated[int, Form(...)],
    reason: Annotated[str, Form(...)],
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("student"))],
    file: Annotated[UploadFile | None, File()] = None,
) -> dict[str, Any]:
    sess = db.get(ClassSession, session_id)
    if not sess:
        raise HTTPException(404, "Session not found")
    off = db.get(CourseOffering, sess.offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    st = db.query(Student).filter(
        Student.course_id == off.course_id,
        func.lower(Student.email) == user.email.lower(),
    ).first()
    if not st:
        raise HTTPException(403, "Forbidden: not enrolled in this class session")

    proof_name = None
    if file is not None:
        proof_name = _save_private_file(PRIVATE_PROOFS_DIR, await file.read(), file.filename or "proof.pdf")

    clean_reason = sanitize_text(reason, max_len=240)
    exp = AbsenceExplanation(
        session_id=session_id,
        student_id=st.student_id,
        reason=clean_reason,
        proof_file_path=proof_name,
        status="Submitted",
    )
    db.add(exp)
    db.flush()
    write_audit(db, user, "absence_explanation.submit", "AbsenceExplanation", exp.explanation_id, None, clean_reason)
    db.commit()
    return {"explanation_id": exp.explanation_id, "status": exp.status, "has_proof": bool(proof_name)}


@router.get("/absence-explanations")
def list_absence_explanations(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    course_id: int | None = None,
) -> list[dict[str, Any]]:
    rows = db.query(AbsenceExplanation, ClassSession, CourseOffering, Student).join(
        ClassSession, ClassSession.session_id == AbsenceExplanation.session_id
    ).join(
        CourseOffering, CourseOffering.offering_id == ClassSession.offering_id
    ).join(
        Student, Student.student_id == AbsenceExplanation.student_id
    ).order_by(AbsenceExplanation.created_at.desc()).all()

    out = []
    for exp, sess, off, st in rows:
        if user.role == "student":
            if (st.email or "").lower() != user.email.lower():
                continue
        elif user.role == "faculty" and off.faculty_id != user.user_id:
            continue
        if course_id is not None and off.course_id != course_id:
            continue
        out.append({
            "explanation_id": exp.explanation_id,
            "session_id": exp.session_id,
            "course_id": off.course_id,
            "date": sess.date.isoformat(),
            "period": sess.period_start,
            "usn": st.usn,
            "student_name": st.name,
            "reason": exp.reason,
            "has_proof": bool(exp.proof_file_path),
            "status": exp.status,
            "reviewer_note": exp.reviewer_note,
            "created_at": exp.created_at.isoformat() if exp.created_at else None,
        })
    return out


@router.get("/absence-explanations/{explanation_id}/proof")
def download_absence_proof(
    explanation_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
) -> FileResponse:
    exp = db.get(AbsenceExplanation, explanation_id)
    if not exp or not exp.proof_file_path:
        raise HTTPException(404, "Proof not found")
    st = db.get(Student, exp.student_id)
    if user.role == "student" and (not st or (st.email or "").lower() != user.email.lower()):
        raise HTTPException(403, "Forbidden")
    if user.role == "faculty":
        sess = db.get(ClassSession, exp.session_id)
        off = db.get(CourseOffering, sess.offering_id) if sess else None
        if not off or off.faculty_id != user.user_id:
            raise HTTPException(403, "Forbidden")
    fpath = (PRIVATE_PROOFS_DIR / exp.proof_file_path).resolve()
    if not str(fpath).startswith(str(PRIVATE_PROOFS_DIR.resolve())) or not fpath.is_file():
        raise HTTPException(404, "Proof file missing")
    return FileResponse(path=str(fpath), filename=f"proof_{explanation_id}{fpath.suffix}")


@router.post("/absence-explanations/{explanation_id}/review")
def review_absence_explanation(
    explanation_id: int,
    body: AbsenceReviewIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    exp = db.get(AbsenceExplanation, explanation_id)
    if not exp:
        raise HTTPException(404, "Absence explanation not found")
    sess = db.get(ClassSession, exp.session_id)
    if not sess:
        raise HTTPException(404, "Session not found")
    off = db.get(CourseOffering, sess.offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    _authorize_offering_actor(db, user, off, sess.date, sess.session_id)
    if body.status not in ("Reviewed", "Accepted", "Declined"):
        raise HTTPException(400, "Invalid review status")
    old = exp.status
    clean_note = sanitize_text(body.note, max_len=240)
    exp.status = body.status
    exp.reviewer_note = clean_note
    exp.reviewed_by_id = user.user_id
    write_audit(db, user, "absence_explanation.review", "AbsenceExplanation", explanation_id, old, body.status, clean_note)
    db.commit()
    return {"explanation_id": explanation_id, "status": exp.status}


# ─── Private Complaints (Strictly Isolated) ───────────────────────────────────

@router.post("/complaints", status_code=201)
def file_complaint(
    body: ComplaintIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("student"))],
) -> dict[str, Any]:
    ref = f"CMP-{uuid.uuid4().hex[:8].upper()}"
    escalated = "Principal" if body.escalate_to_principal else "HOD"
    cmp = Complaint(
        reference_code=ref,
        student_user_id=user.user_id,
        category=body.category,
        severity=body.severity,
        against_faculty_id=body.against_faculty_id,
        escalated_to=escalated,
        description=body.description.strip(),
        status="Open",
    )
    db.add(cmp)
    db.flush()
    write_audit(db, user, "complaint.create", "Complaint", cmp.complaint_id, None, f"{ref}:{escalated}")
    db.commit()
    return {
        "complaint_id": cmp.complaint_id,
        "reference_code": cmp.reference_code,
        "escalated_to": cmp.escalated_to,
        "status": cmp.status,
    }


def _principal_exists(db: Session | None) -> bool:
    if db is None:
        return False
    return db.query(User.user_id).filter(User.role == "principal").first() is not None


def _can_access_complaint(cmp: Complaint, user: User, db: Session | None = None) -> bool:
    role = (user.role or "").strip().lower()
    if role == "student":
        return cmp.student_user_id == user.user_id
    # Faculty can NEVER see private student complaints (especially not complaints about themselves)
    if role == "faculty":
        return False
    if role == "principal":
        if cmp.escalated_to == "Principal":
            return True
        if cmp.against_faculty_id and db is not None:
            target = db.get(User, cmp.against_faculty_id)
            if target and (target.role or "").strip().lower() in ("admin", "hod"):
                return True
        return False
    # HOD (admin/hod) sees department complaints except ones about themselves.
    # Escalated Principal complaints remain visible as HOD fallback when no principal account exists.
    if role in ("admin", "hod"):
        if cmp.against_faculty_id == user.user_id:
            return False
        return not (cmp.escalated_to == "Principal" and _principal_exists(db))
    return False


@router.get("/complaints")
def list_complaints(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
) -> list[dict[str, Any]]:
    role = (user.role or "").strip().lower()
    if role == "faculty":
        raise HTTPException(403, "Complaints are private and restricted to the student and authorized grievance handler")
    if role not in ("student", "admin", "hod", "principal"):
        raise HTTPException(403, "Access denied")
    has_principal = _principal_exists(db)
    rows = db.query(Complaint).order_by(Complaint.created_at.desc()).all()
    visible = [c for c in rows if _can_access_complaint(c, user, db)]
    out: list[dict[str, Any]] = []
    for c in visible:
        replies = (
            db.query(ComplaintReply)
            .filter(ComplaintReply.complaint_id == c.complaint_id)
            .order_by(ComplaintReply.created_at.asc())
            .all()
        )
        item: dict[str, Any] = {
            "complaint_id": c.complaint_id,
            "reference_code": c.reference_code,
            "category": c.category,
            "severity": c.severity,
            "escalated_to": c.escalated_to,
            "description": c.description,
            "status": c.status,
            "created_at": c.created_at.isoformat() if c.created_at else None,
            "replies": [
                {
                    "reply_id": r.reply_id,
                    "sender_role": r.sender_role,
                    "body": r.body,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in replies
            ],
        }
        if role in ("admin", "hod", "principal"):
            stu_user = db.get(User, c.student_user_id)
            stu_row = (
                db.query(Student).filter(func.lower(Student.email) == stu_user.email.lower()).first()
                if stu_user
                else None
            )
            target_fac = db.get(User, c.against_faculty_id) if c.against_faculty_id else None
            item["student_name"] = stu_user.name if stu_user else None
            item["student_usn"] = stu_row.usn if stu_row else None
            item["against_faculty_id"] = c.against_faculty_id
            item["against_faculty_name"] = target_fac.name if target_fac else None
            item["routed_via_fallback"] = bool(c.escalated_to == "Principal" and not has_principal)
        out.append(item)
    return out


@router.post("/complaints/{complaint_id}/replies", status_code=201)
def reply_complaint(
    complaint_id: int,
    body: ComplaintReplyIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    cmp = db.get(Complaint, complaint_id)
    if not cmp:
        raise HTTPException(404, "Complaint not found")
    if not _can_access_complaint(cmp, user, db):
        raise HTTPException(403, "Forbidden: you are not an authorized handler for this complaint")
    rep = ComplaintReply(
        complaint_id=complaint_id,
        sender_user_id=user.user_id,
        sender_role=user.role,
        body=body.body.strip(),
    )
    if (user.role or "").strip().lower() in ("admin", "hod", "principal") and cmp.status == "Open":
        cmp.status = "In Review"
    db.add(rep)
    db.flush()
    write_audit(db, user, "complaint.reply", "Complaint", complaint_id, None, user.role)
    db.commit()
    return {"reply_id": rep.reply_id, "complaint_id": complaint_id, "status": cmp.status}


@router.patch("/complaints/{complaint_id}/status")
def update_complaint_status(
    complaint_id: int,
    body: ComplaintStatusIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("admin", "principal"))],
) -> dict[str, Any]:
    cmp = db.get(Complaint, complaint_id)
    if not cmp:
        raise HTTPException(404, "Complaint not found")
    if not _can_access_complaint(cmp, user, db):
        raise HTTPException(403, "Forbidden: you are not an authorized handler for this complaint")
    old_status = cmp.status
    cmp.status = body.status
    write_audit(db, user, "complaint.status", "Complaint", complaint_id, old_status, body.status)
    db.commit()
    return {"complaint_id": complaint_id, "old_status": old_status, "status": cmp.status}


# ─── HOD 5-Queue Separated Inbox ──────────────────────────────────────────────

@router.get("/hod/inbox")
def hod_inbox(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("admin"))],
) -> dict[str, Any]:
    enroll_reqs = db.query(EnrollmentRequest).filter(EnrollmentRequest.status == "Pending").all()
    pw_resets = db.query(PasswordResetRequest).filter(PasswordResetRequest.status == "Pending").all()
    att_corrs = db.query(AttendanceCorrectionRequest).filter(
        AttendanceCorrectionRequest.status.in_(["Submitted", "Under review"])
    ).all()
    mark_corrs = db.query(CorrectionRequest).filter(CorrectionRequest.status == "Pending").all()
    hod_complaints = [
        c for c in db.query(Complaint).filter(Complaint.status.in_(["Open", "In Review"])).all()
        if _can_access_complaint(c, user, db)
    ]
    delegations = db.query(DelegatedEditPermission).filter(DelegatedEditPermission.status == "Granted").all()
    overrides = db.query(ScheduleOverride).filter(ScheduleOverride.status.in_(["Proposed", "Active"])).all()
    draft_msgs = db.query(MessageCampaign).filter(MessageCampaign.status == "Draft").all()

    q1 = [{"kind": "enrollment", "id": r.request_id, "summary": f"{r.usn} ({r.name})", "created_at": r.created_at.isoformat()} for r in enroll_reqs]
    q1 += [{"kind": "password_reset", "id": p.request_id, "summary": f"Reset: {p.email}", "created_at": p.created_at.isoformat()} for p in pw_resets]
    q2 = [{"kind": "attendance_correction", "id": c.request_id, "summary": f"Att#{c.attendance_id}: {c.current_status}->{c.requested_status}", "created_at": c.created_at.isoformat()} for c in att_corrs]
    q2 += [{"kind": "mark_correction", "id": m.request_id, "summary": f"Mark#{m.mark_id}: {m.current_marks}->{m.requested_marks}", "created_at": m.created_at.isoformat()} for m in mark_corrs]
    q3 = [{"kind": "complaint", "id": c.complaint_id, "summary": f"{c.reference_code} [{c.category}]", "created_at": c.created_at.isoformat()} for c in hod_complaints]
    q4 = [{"kind": "delegation", "id": d.delegation_id, "summary": f"Fac#{d.faculty_id} -> Off#{d.offering_id}", "created_at": d.created_at.isoformat()} for d in delegations]
    q4 += [{"kind": "override", "id": o.override_id, "summary": f"Slot#{o.slot_id} -> P{o.actual_period}", "created_at": o.created_at.isoformat()} for o in overrides]
    q5 = [{"kind": "message_draft", "id": m.campaign_id, "summary": f"{m.channel}/{m.purpose}", "created_at": m.created_at.isoformat()} for m in draft_msgs]

    return {
        "queues": {
            "enrollment_and_account": {"count": len(q1), "oldest_waiting_at": _iso_min(list(enroll_reqs) + list(pw_resets)), "items": q1},
            "corrections": {"count": len(q2), "oldest_waiting_at": _iso_min(list(att_corrs) + list(mark_corrs)), "items": q2},
            "complaints": {"count": len(q3), "oldest_waiting_at": _iso_min(hod_complaints), "items": q3},
            "schedule_and_delegations": {"count": len(q4), "oldest_waiting_at": _iso_min(list(delegations) + list(overrides)), "items": q4},
            "messaging_alerts": {"count": len(q5), "oldest_waiting_at": _iso_min(draft_msgs), "items": q5},
        }
    }


# ─── Guardian Links & Per-Person Messaging ────────────────────────────────────

@router.post("/guardian-links", status_code=201)
def upsert_guardian_link(
    body: GuardianLinkIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    if body.opt_in_source.lower().strip().startswith("live:"):
        raise HTTPException(422, "Register live WhatsApp consent through the admin endpoint")
    st = db.get(Student, body.student_id)
    if not st:
        raise HTTPException(404, "Student not found")
    off = db.query(CourseOffering).filter(CourseOffering.course_id == st.course_id).first()
    if off:
        _authorize_offering_actor(db, user, off, datetime.now(UTC).date())
    else:
        get_course_for_user(db, user, st.course_id)
    g = GuardianLink(
        student_id=body.student_id,
        guardian_name=body.guardian_name.strip(),
        relationship_type=body.relationship_type,
        phone=body.phone.strip(),
        verified=body.verified,
        opt_in=body.opt_in,
        opt_in_source=body.opt_in_source,
        digest_mode=body.digest_mode,
        allow_marks=body.allow_marks,
        quiet_hours_start=body.quiet_hours_start,
        quiet_hours_end=body.quiet_hours_end,
    )
    db.add(g)
    db.flush()
    write_audit(
        db,
        user,
        "guardian_link.create",
        "GuardianLink",
        g.link_id,
        None,
        f"st:{st.usn}:opt_in={g.opt_in}:verified={g.verified}",
    )
    db.commit()
    return {"link_id": g.link_id, "student_id": g.student_id, "verified": g.verified, "opt_in": g.opt_in}


def _in_quiet_hours(hour: int, start_h: int, end_h: int) -> bool:
    if start_h == end_h:
        return False
    if start_h > end_h:
        return hour >= start_h or hour < end_h
    return start_h <= hour < end_h


@router.post("/messages/drafts", status_code=201)
def create_message_draft(
    body: MessageDraftIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    if body.channel not in ("in_app", "whatsapp", "click_to_chat"):
        raise HTTPException(400, "Invalid messaging channel")

    camp = MessageCampaign(
        sender_id=user.user_id,
        channel=body.channel,
        purpose=body.purpose,
        template_name=body.template_name,
        status="Draft",
    )
    db.add(camp)
    db.flush()

    now_hour = (
        body.force_send_hour
        if body.force_send_hour is not None
        else datetime.now(ZoneInfo(TIMEZONE)).hour
    )
    previews = []
    omitted = []

    for sid in body.student_ids:
        st = db.get(Student, sid)
        if not st:
            omitted.append({"student_id": sid, "reason": "Student not found"})
            continue

        off = db.query(CourseOffering).filter(CourseOffering.course_id == st.course_id).first()
        if user.role == "faculty" and off and off.faculty_id != user.user_id:
            omitted.append({"student_id": sid, "usn": st.usn, "reason": "Faculty not assigned to student's course"})
            continue

        if body.recipient_type == "guardian":
            g = db.query(GuardianLink).filter(
                GuardianLink.student_id == sid,
                GuardianLink.revoked_at.is_(None),
            ).order_by(GuardianLink.link_id.desc()).first()
            if not g:
                omitted.append({"student_id": sid, "usn": st.usn, "reason": "No linked guardian record"})
                continue
            if not g.verified:
                omitted.append({"student_id": sid, "usn": st.usn, "reason": "Guardian contact not verified"})
                continue
            if not g.opt_in:
                omitted.append({"student_id": sid, "usn": st.usn, "reason": "Guardian has not opted in"})
                continue
            if body.purpose == "marks" and not g.allow_marks:
                omitted.append({"student_id": sid, "usn": st.usn, "reason": "Marks disclosure disabled for guardian policy"})
                continue
            if _in_quiet_hours(now_hour, g.quiet_hours_start, g.quiet_hours_end):
                omitted.append({
                    "student_id": sid,
                    "usn": st.usn,
                    "reason": f"Within guardian quiet hours ({g.quiet_hours_start}:00-{g.quiet_hours_end}:00)",
                })
                continue
            rec_label = f"{g.guardian_name} ({g.relationship_type} of {st.usn}) <{g.phone}>"
            phone_digits = "".join(ch for ch in g.phone if ch.isdigit())
            rec_id = g.link_id
        else:
            rec_label = f"{st.name} ({st.usn})"
            phone_digits = ""
            rec_id = st.student_id

        msg_txt = (
            sanitize_text(body.message_text, max_len=2000)
            if body.message_text
            else f"Academic update ({body.purpose}) for {st.name} ({st.usn}). Please check the FacultyFlow student portal for details."
        )
        idem = f"cmp-{camp.campaign_id}-{body.recipient_type}-{rec_id}-{uuid.uuid4().hex[:8]}"
        deliv = MessageDelivery(
            campaign_id=camp.campaign_id,
            recipient_type=body.recipient_type,
            recipient_id=rec_id,
            recipient_label=rec_label,
            rendered_text=msg_txt,
            status="queued",
            idempotency_key=idem,
        )
        db.add(deliv)
        db.flush()
        click_url = (
            f"https://wa.me/{phone_digits}?text={urllib.parse.quote(msg_txt)}"
            if (phone_digits and body.channel == "click_to_chat")
            else None
        )
        previews.append({
            "delivery_id": deliv.delivery_id,
            "student_id": sid,
            "recipient_label": rec_label,
            "rendered_text": msg_txt,
            "status": deliv.status,
            "click_to_chat_url": click_url,
            "is_delivery_proof": False if body.channel == "click_to_chat" else None,
        })

    write_audit(db, user, "message_draft.create", "MessageCampaign", camp.campaign_id, None, f"previews={len(previews)},omitted={len(omitted)}")
    db.commit()
    return {
        "campaign_id": camp.campaign_id,
        "channel": camp.channel,
        "purpose": camp.purpose,
        "button_label": f"Send to {len(previews)} verified recipients",
        "previews": previews,
        "omitted": omitted,
    }


@router.post("/messages/drafts/{campaign_id}/approve-send")
def approve_and_send_campaign(
    campaign_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    camp = db.get(MessageCampaign, campaign_id)
    if not camp:
        raise HTTPException(404, "Message campaign not found")
    deliveries = db.query(MessageDelivery).filter(MessageDelivery.campaign_id == campaign_id).all()
    if not deliveries:
        raise HTTPException(400, "No eligible verified recipients in this draft")

    camp.status = "Sent"
    wa_token = os.getenv("WHATSAPP_TOKEN", "").strip()
    wa_phone = os.getenv("WHATSAPP_PHONE_ID", "").strip()
    mode = (
        "live_cloud_api"
        if (camp.channel == "whatsapp" and wa_token and wa_phone)
        else ("click_to_chat" if camp.channel == "click_to_chat" else "simulated_queue")
    )

    out = []
    for d in deliveries:
        if d.status in ("sent", "delivered"):
            out.append({
                "delivery_id": d.delivery_id,
                "status": d.status,
                "idempotency_key": d.idempotency_key,
                "deduplicated": True,
            })
            continue
        if camp.channel == "in_app":
            d.status = "delivered"
            d.provider_message_id = f"inapp-{uuid.uuid4().hex[:10]}"
        elif camp.channel == "click_to_chat":
            d.status = "unknown"
            d.provider_message_id = None
        else:
            d.status = "sent" if (wa_token and wa_phone) else "queued"
            d.provider_message_id = f"wamid.sim.{uuid.uuid4().hex[:12]}" if not (wa_token and wa_phone) else None
        d.updated_at = datetime.now(UTC)
        out.append({
            "delivery_id": d.delivery_id,
            "recipient_label": d.recipient_label,
            "status": d.status,
            "provider_message_id": d.provider_message_id,
            "idempotency_key": d.idempotency_key,
        })

    write_audit(db, user, "message_campaign.approve_send", "MessageCampaign", campaign_id, "Draft", mode)
    db.commit()
    return {"campaign_id": campaign_id, "mode": mode, "deliveries": out}


@router.post("/messages/deliveries/{delivery_id}/retry")
def retry_delivery(
    delivery_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    d = db.get(MessageDelivery, delivery_id)
    if not d:
        raise HTTPException(404, "Delivery record not found")
    if d.status in ("sent", "delivered"):
        return {
            "delivery_id": d.delivery_id,
            "status": d.status,
            "retried": False,
            "idempotency_key": d.idempotency_key,
        }
    d.status = "sent"
    d.provider_message_id = d.provider_message_id or f"wamid.retry.{uuid.uuid4().hex[:10]}"
    d.updated_at = datetime.now(UTC)
    write_audit(db, user, "message_delivery.retry", "MessageDelivery", delivery_id, "failed/queued", d.status)
    db.commit()
    return {
        "delivery_id": d.delivery_id,
        "status": d.status,
        "retried": True,
        "idempotency_key": d.idempotency_key,
    }


@router.post("/webhooks/whatsapp")
async def whatsapp_webhook(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    x_hub_signature_256: Annotated[str | None, Header()] = None,
) -> dict[str, int]:
    raw = await request.body()
    app_secret = os.getenv("WHATSAPP_APP_SECRET", "").strip()
    if app_secret:
        expected = "sha256=" + hmac.new(app_secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
        if not x_hub_signature_256 or not hmac.compare_digest(expected, x_hub_signature_256):
            raise HTTPException(403, "Invalid webhook signature")
    elif ENVIRONMENT in ("production", "staging", "railway") and not WHATSAPP_ALLOW_INSECURE_DEV:
        raise HTTPException(403, "WhatsApp webhook signature secret is required in production")

    payload = await request.json()
    updated = 0
    for entry in payload.get("statuses", []):
        pmid = entry.get("id")
        st = entry.get("status")
        if pmid and st in ("queued", "sent", "delivered", "failed"):
            d = db.query(MessageDelivery).filter(MessageDelivery.provider_message_id == pmid).first()
            if d:
                d.status = st
                d.updated_at = datetime.now(UTC)
                updated += 1
    db.commit()
    return {"updated": updated}
