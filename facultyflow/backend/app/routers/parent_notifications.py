"""Authorized faculty requests, n8n delivery claims and signed Meta receipts."""
import hashlib
import hmac
import json
import os
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import get_course_for_user, require_role
from ..database import get_db
from ..models import (
    Attendance,
    ClassSession,
    CourseOffering,
    GuardianLink,
    Intervention,
    Student,
    User,
)
from ..services.parent_notifications import (
    LIVE_CONSENT_PREFIX,
    PHONE,
    AttendanceAlertState,
    ParentDelivery,
    ParentRequestReceipt,
    absence_params,
    digest,
    eligible,
    enabled,
    enqueue,
    insert_once,
    institution_now,
    low_params,
    report_parts,
    utc,
)
from .phase1_academic import write_audit

router = APIRouter(prefix="/parent-notifications", tags=["parent notifications"])
staff = require_role("faculty", "admin")
Kind = Literal["absence", "low_attendance", "marks_report", "performance", "intervention", "custom"]


def same_secret(expected: str | None, supplied: str | None) -> bool:
    return bool(expected and hmac.compare_digest(expected.encode(), (supplied or "").encode()))


def worker_auth(x_facultyflow_worker_key: Annotated[str, Header()] = "") -> None:
    if not same_secret(os.getenv("PARENT_WHATSAPP_WORKER_KEY"), x_facultyflow_worker_key):
        raise HTTPException(401, "Invalid worker credential")
    if not enabled():
        raise HTTPException(503, "Parent notifications disabled")


class ParentRequest(BaseModel):
    student_id: int
    action: Literal["marks_report", "absence", "low_attendance", "progress"]
    class_date: date | None = None
    period: int | None = Field(default=None, ge=1)
    request_key: str = Field(min_length=12, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")


def request_notification(
    course_id: int,
    body: ParentRequest,
    db: Session,
    user: User,
    kind: Kind,
) -> dict[str, Any]:
    course = get_course_for_user(db, user, course_id)
    student = db.get(Student, body.student_id)
    if not student or student.course_id != course_id:
        raise HTTPException(404, "Student not found in this course")
    if not enabled():
        raise HTTPException(503, "Parent notifications disabled")

    request_key = f"manual:{user.user_id}:{kind}:{body.action}:{body.request_key}"
    source_id = None
    if body.action in ("marks_report", "progress"):
        parts = report_parts(db, student, course, progress=body.action == "progress")
    elif body.action == "low_attendance":
        params = low_params(db, student, course)
        parts = [params] if params else []
    else:
        class_date = body.class_date or institution_now().date()
        query = db.query(Attendance).filter_by(
            student_id=student.student_id,
            course_id=course_id,
            date=class_date,
            status="Absent",
        )
        if body.period is not None:
            query = query.filter_by(period=body.period)
        records = query.order_by(Attendance.period).limit(2).all()
        if len(records) != 1:
            raise HTTPException(409, "Select a period with a recorded absence")
        record = records[0]
        request_key = f"absence:{course_id}:{record.date}:{record.period}"
        source_id = record.attendance_id
        parts = [absence_params(student, course, record)]
    if not parts:
        raise HTTPException(409, "No qualifying academic record")
    if not insert_once(
        db,
        ParentRequestReceipt,
        {"key": digest(f"{request_key}:{student.student_id}"), "student_id": student.student_id},
        ["key"],
    ):
        return {"queued": 0, "duplicate": True}
    queued = enqueue(db, student, kind, body.action, request_key, parts, actor=user.user_id, source_id=source_id)
    if queued:
        db.commit()
    else:
        db.rollback()
    return {"queued": queued, "duplicate": False}


@router.post("/courses/{course_id}/marks-report", status_code=202)
def marks_report(
    course_id: int,
    body: ParentRequest,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(staff)],
) -> dict[str, Any]:
    if body.action != "marks_report":
        raise HTTPException(422, "Use the marks_report action")
    return request_notification(course_id, body, db, user, "marks_report")


@router.post("/courses/{course_id}/request", status_code=202)
def custom_request(
    course_id: int,
    body: ParentRequest,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(staff)],
) -> dict[str, Any]:
    return request_notification(course_id, body, db, user, "custom")


@router.get("/courses/{course_id}/history")
def history(
    course_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(staff)],
    before: int | None = None,
) -> list[dict[str, Any]]:
    get_course_for_user(db, user, course_id)
    rows = db.query(ParentDelivery).filter_by(course_id=course_id)
    if before is not None:
        rows = rows.filter(ParentDelivery.id < before)
    return [
        {
            "id": row.id,
            "student_id": row.student_id,
            "kind": row.kind,
            "purpose": row.purpose,
            "status": row.status,
            "requested_by": row.requested_by,
            "attempts": row.attempts,
            "created_at": utc(row.created_at),
            "failure": row.failure,
            "updated_at": utc(row.updated_at),
        }
        for row in rows.order_by(ParentDelivery.id.desc()).limit(100)
    ]


@router.get("/students/{student_id}/guardians")
def guardians(
    student_id: int,
    db: Annotated[Session, Depends(get_db)],
    _user: Annotated[User, Depends(require_role("admin"))],
) -> list[dict[str, Any]]:
    return [
        {
            "link_id": g.link_id,
            "guardian_name": g.guardian_name,
            "phone": g.phone,
            "verified": g.verified,
            "opt_in": g.opt_in,
            "allow_marks": g.allow_marks,
            "revoked_at": g.revoked_at,
            "live_consent": eligible(g, "absence"),
        }
        for g in db.query(GuardianLink).filter_by(student_id=student_id).order_by(GuardianLink.link_id)
    ]


class GuardianRegistration(BaseModel):
    guardian_name: str = Field(min_length=1, max_length=100)
    phone: str = Field(min_length=8, max_length=16)
    consent_reference: str = Field(min_length=3, max_length=75)
    allow_marks: bool = False
    quiet_hours_start: int = Field(default=21, ge=0, le=23)
    quiet_hours_end: int = Field(default=7, ge=0, le=23)


@router.put("/students/{student_id}/guardians")
def register_guardian(
    student_id: int,
    body: GuardianRegistration,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("admin"))],
) -> dict[str, int]:
    if not PHONE.fullmatch(body.phone) or not body.guardian_name.strip() or len(body.consent_reference.strip()) < 3:
        raise HTTPException(422, "Enter a guardian name, international phone number and consent reference")
    if not db.query(Student).filter_by(student_id=student_id).with_for_update().one_or_none():
        raise HTTPException(404, "Student not found")
    guardian = (
        db.query(GuardianLink)
        .filter_by(student_id=student_id, phone=body.phone)
        .order_by(GuardianLink.link_id)
        .with_for_update()
        .first()
    )
    if guardian is None:
        guardian = GuardianLink(student_id=student_id, phone=body.phone, guardian_name=body.guardian_name.strip())
        db.add(guardian)
    guardian.guardian_name = body.guardian_name.strip()
    guardian.verified = True
    guardian.opt_in = True
    guardian.opt_in_source = LIVE_CONSENT_PREFIX + body.consent_reference.strip()
    guardian.allow_marks = body.allow_marks
    guardian.quiet_hours_start = body.quiet_hours_start
    guardian.quiet_hours_end = body.quiet_hours_end
    guardian.revoked_at = None
    db.flush()
    write_audit(db, user, "guardian_link.live_consent", "GuardianLink", guardian.link_id, None, "verified opt-in")
    db.commit()
    return {"link_id": guardian.link_id}


@router.post("/guardians/{link_id}/revoke")
def revoke(
    link_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("admin"))],
) -> dict[str, Any]:
    g = db.query(GuardianLink).filter_by(link_id=link_id).with_for_update().one_or_none()
    if not g:
        raise HTTPException(404, "Guardian contact not found")
    g.opt_in = False
    g.revoked_at = datetime.now(UTC)
    write_audit(db, user, "guardian_link.revoke", "GuardianLink", g.link_id, None, "revoked")
    db.commit()
    return {"link_id": link_id, "opt_in": False}


@router.post("/worker/scan-attendance", dependencies=[Depends(worker_auth)])
def scan_attendance(db: Annotated[Session, Depends(get_db)]) -> dict[str, int]:
    reminder_days = int(os.getenv("PARENT_ATTENDANCE_REMINDER_DAYS", "7"))
    if not 1 <= reminder_days <= 365:
        raise HTTPException(503, "Invalid attendance reminder interval")
    now = datetime.now(UTC)
    queued = 0
    prior_id = 0
    while True:
        students = (
            db.query(Student)
            .filter(Student.student_id > prior_id)
            .filter(
                db.query(GuardianLink.link_id)
                .filter(
                    GuardianLink.student_id == Student.student_id,
                    GuardianLink.opt_in.is_(True),
                    GuardianLink.verified.is_(True),
                    GuardianLink.revoked_at.is_(None),
                )
                .exists()
            )
            .order_by(Student.student_id)
            .limit(100)
            .all()
        )
        if not students:
            return {"queued": queued}
        prior_id = students[-1].student_id
        for student in students:
            params = low_params(db, student, student.course)
            insert_once(db, AttendanceAlertState, {"student_id": student.student_id}, ["student_id"])
            state = db.query(AttendanceAlertState).filter_by(student_id=student.student_id).with_for_update().one()
            last = state.last_queued_at
            if params and (not state.below or last is None or now - utc(last) >= timedelta(days=reminder_days)):
                count = enqueue(
                    db,
                    student,
                    "low_attendance",
                    "low_attendance",
                    f"threshold:{now.isoformat()}",
                    [params],
                )
                if count:
                    state.last_queued_at = now
                    queued += count
            state.below = bool(params)
        db.commit()


def set_status(row: ParentDelivery, state: str, failure: str | None = None) -> None:
    row.status = state
    row.failure = failure
    row.updated_at = datetime.now(UTC)
    if state not in ("queued", "sending"):
        row.params = []


@router.post("/worker/claim/{kind}", dependencies=[Depends(worker_auth)])
def claim(kind: Kind, db: Annotated[Session, Depends(get_db)]) -> dict[str, list[dict[str, Any]]]:
    now = datetime.now(UTC)
    expired = (
        db.query(ParentDelivery)
        .filter_by(kind=kind, status="sending")
        .filter(ParentDelivery.available_at <= now)
        .with_for_update(skip_locked=True)
        .limit(100)
        .all()
    )
    for row in expired:
        set_status(row, "unknown", "claim_expired")
    rows = (
        db.query(ParentDelivery)
        .filter(
            ParentDelivery.kind == kind,
            ParentDelivery.status == "queued",
            ParentDelivery.available_at <= now,
        )
        .order_by(ParentDelivery.available_at, ParentDelivery.id)
        .with_for_update(skip_locked=True)
        .limit(25)
        .all()
    )
    jobs: list[dict[str, Any]] = []
    local_hour = institution_now().hour
    for row in rows:
        if now - utc(row.created_at) > timedelta(hours=48):
            set_status(row, "skipped", "expired")
            continue
        template = os.getenv(f"PARENT_TEMPLATE_{row.purpose.upper()}", "")
        if not template:
            row.available_at = now + timedelta(hours=1)
            set_status(row, "queued", "template_unconfigured")
            continue
        guardian = db.query(GuardianLink).filter_by(link_id=row.guardian_id).with_for_update().one_or_none()
        if not guardian or not eligible(guardian, row.purpose) or digest(guardian.phone) != row.phone_hash:
            set_status(row, "skipped", "contact_ineligible")
            continue
        if row.purpose == "absence":
            record = db.get(Attendance, row.source_id) if row.source_id else None
            if not record or record.status != "Absent":
                set_status(row, "skipped", "attendance_corrected")
                continue
            cancelled = (
                db.query(ClassSession.session_id)
                .join(CourseOffering, CourseOffering.offering_id == ClassSession.offering_id)
                .filter(
                    CourseOffering.course_id == row.course_id,
                    ClassSession.date == record.date,
                    ClassSession.period_start <= record.period,
                    ClassSession.period_end >= record.period,
                    ClassSession.status == "Cancelled",
                )
                .first()
            )
            if cancelled:
                set_status(row, "skipped", "class_cancelled")
                continue
        if row.purpose == "intervention":
            intervention = db.get(Intervention, row.source_id) if row.source_id else None
            if not intervention or intervention.status == "Completed":
                set_status(row, "skipped", "intervention_closed")
                continue
        if row.purpose == "low_attendance":
            student = db.get(Student, row.student_id)
            if not student:
                set_status(row, "skipped", "student_missing")
                continue
            params = low_params(db, student, student.course)
            if not params:
                set_status(row, "skipped", "attendance_recovered")
                continue
        else:
            params = row.params

        start, end = guardian.quiet_hours_start, guardian.quiet_hours_end
        quiet = start <= local_hour < end if start <= end else local_hour >= start or local_hour < end
        if quiet:
            row.available_at = now + timedelta(minutes=15)
            continue
        row.claim_token = str(uuid4())
        row.available_at = now + timedelta(minutes=10)
        row.attempts += 1
        set_status(row, "sending")
        jobs.append({
            "claim_token": row.claim_token,
            "message": {
                "messaging_product": "whatsapp",
                "to": guardian.phone[1:],
                "type": "template",
                "biz_opaque_callback_data": row.claim_token,
                "template": {
                    "name": template,
                    "language": {"code": os.getenv("PARENT_WHATSAPP_TEMPLATE_LANGUAGE", "en_US")},
                    "components": [
                        {
                            "type": "body",
                            "parameters": [{"type": "text", "text": " ".join(value.split())} for value in params],
                        }
                    ],
                },
            },
        })
    db.commit()
    return {"jobs": jobs}


class Outcome(BaseModel):
    claim_token: str = Field(min_length=36, max_length=36)
    outcome: Literal["accepted", "rate_limited", "rejected", "unknown"]
    provider_id: str | None = Field(default=None, max_length=180)
    retry_after_seconds: int = Field(default=0, ge=0, le=86400)


@router.post("/worker/outcome", dependencies=[Depends(worker_auth)])
def outcome(body: Outcome, db: Annotated[Session, Depends(get_db)]) -> dict[str, bool]:
    row = db.query(ParentDelivery).filter_by(claim_token=body.claim_token).with_for_update().one_or_none()
    if not row or (
        row.status != "sending"
        and not (row.status == "unknown" and body.outcome == "accepted" and body.provider_id)
    ):
        return {"recorded": False}
    if body.outcome == "accepted" and body.provider_id:
        row.provider_id = body.provider_id
        set_status(row, "accepted")
    elif body.outcome == "rate_limited" and row.attempts < 5:
        wait = max(body.retry_after_seconds, 60 * 2 ** (row.attempts - 1))
        row.available_at = datetime.now(UTC) + timedelta(seconds=wait)
        set_status(row, "queued", "rate_limited")
    elif body.outcome in ("rate_limited", "rejected"):
        set_status(row, "failed", body.outcome)
    else:
        set_status(row, "unknown", "provider_outcome_unknown")
    db.commit()
    return {"recorded": True}


@router.get("/meta")
def verify_meta(request: Request) -> PlainTextResponse:
    query = request.query_params
    if query.get("hub.mode") != "subscribe" or not same_secret(
        os.getenv("PARENT_WHATSAPP_VERIFY_TOKEN"), query.get("hub.verify_token")
    ):
        raise HTTPException(403, "Invalid webhook handshake")
    challenge = query.get("hub.challenge", "")
    if not challenge.isascii() or not challenge.isdigit():
        raise HTTPException(400, "Invalid webhook challenge")
    return PlainTextResponse(challenge)


@router.post("/meta")
async def meta_status(request: Request, db: Annotated[Session, Depends(get_db)]) -> dict[str, bool]:
    raw = await request.body()
    secret = os.getenv("PARENT_WHATSAPP_APP_SECRET")
    signature = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest() if secret else None
    if not same_secret(signature, request.headers.get("x-hub-signature-256")):
        raise HTTPException(401, "Invalid webhook signature")
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeError):
        raise HTTPException(400, "Invalid webhook body") from None

    rank = {"accepted": 1, "sent": 2, "failed": 3, "delivered": 4, "read": 5}
    expected_phone_id = os.getenv("PARENT_WHATSAPP_PHONE_NUMBER_ID")
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            if (
                change.get("field") != "messages"
                or not expected_phone_id
                or value.get("metadata", {}).get("phone_number_id") != expected_phone_id
            ):
                continue
            for receipt in value.get("statuses", []):
                state = receipt.get("status")
                provider_id = receipt.get("id")
                if state not in ("sent", "delivered", "read", "failed") or not provider_id:
                    continue
                row = db.query(ParentDelivery).filter_by(provider_id=provider_id).with_for_update().one_or_none()
                token = receipt.get("biz_opaque_callback_data")
                if row is None and token:
                    row = db.query(ParentDelivery).filter_by(claim_token=token).with_for_update().one_or_none()
                if row is None or row.provider_id not in (None, provider_id):
                    continue
                if digest("+" + receipt.get("recipient_id", "")) != row.phone_hash:
                    continue
                if rank[state] > rank.get(row.status, 0):
                    row.provider_id = provider_id
                    set_status(row, state, "provider_delivery_failed" if state == "failed" else None)
    db.commit()
    return {"received": True}
