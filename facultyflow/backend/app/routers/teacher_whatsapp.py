"""Teacher WhatsApp attendance: admin contact mapping and the n8n worker API.

Flow: signed Meta webhook (parent_notifications.meta_status) stores inbound messages ->
n8n claims them here -> n8n calls the matching action -> n8n sends the returned reply -> n8n posts the outcome.
Attendance is written only by the existing import commit (phase2_schedule.commit_attendance_import).
"""
import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import uuid4

from collections import Counter

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import config

from ..auth import require_role
from ..database import get_db
from ..models import (Attendance, AttendanceAuditLog, AttendanceImport, ClassSession, Course, CourseOffering,
                      Student, User)
from ..services.parent_notifications import PHONE, institution_now
from ..services.attendance_parser import SESSION_PERIOD, ai_parse_text, ai_read_image, parse_text
from ..services.teacher_whatsapp import (
    CODE, DECISION, HELP, IMAGE_TYPES, MAX_ATTEMPTS, MAX_IMAGE_BYTES, TeacherConfirmation, TeacherContact,
    TeacherEvent, TeacherMedia, ai_fallback_enabled, code_hash, confirmation_required, enabled, expired, new_code,
    resolve_ids,
)
from .parent_notifications import same_secret
from .phase1_academic import write_audit
from .phase2_schedule import CommitImportIn, _authorize_offering_actor, _has_active_delegation, commit_attendance_import

router = APIRouter(prefix="/teacher-whatsapp", tags=["teacher whatsapp"])
admin = require_role("admin")
Action = Literal["preview", "confirm", "cancel", "help"]
PREVIEW_MINUTES = 30  # matches the existing attendance import preview expiry
LEASE = timedelta(minutes=5)


def worker_auth(x_facultyflow_worker_key: str = Header(default="")):
    if not same_secret(os.getenv("TEACHER_WHATSAPP_WORKER_KEY"), x_facultyflow_worker_key):
        raise HTTPException(401, "Invalid worker credential")
    if not enabled():
        raise HTTPException(503, "Teacher WhatsApp attendance disabled")


# ── Admin: map teacher accounts to WhatsApp numbers ─────────────────────────────

class ContactIn(BaseModel):
    phone: str = Field(min_length=9, max_length=16)


def contact_dict(c):
    return dict(contact_id=c.contact_id, user_id=c.user_id, phone=c.phone, active=c.active)


@router.get("/teachers")
def list_contacts(db: Session = Depends(get_db), user: User = Depends(admin)):
    return [contact_dict(c) for c in db.query(TeacherContact).order_by(TeacherContact.contact_id)]


@router.put("/teachers/{user_id}")
def register_contact(user_id: int, body: ContactIn, db: Session = Depends(get_db), user: User = Depends(admin)):
    if not PHONE.fullmatch(body.phone):
        raise HTTPException(422, "Use international format with + and country code")
    teacher = db.get(User, user_id)
    if not teacher or teacher.role not in ("faculty", "admin"):
        raise HTTPException(404, "Teacher account not found")
    taken = db.query(TeacherContact).filter(TeacherContact.phone == body.phone, TeacherContact.user_id != user_id).first()
    if taken:
        raise HTTPException(409, "This number is linked to another account")
    now = datetime.now(UTC)
    contact = db.query(TeacherContact).filter_by(user_id=user_id).with_for_update().one_or_none()
    old = contact.phone if contact else None
    if contact is None:
        contact = TeacherContact(user_id=user_id, created_at=now)
        db.add(contact)
    contact.phone, contact.active, contact.updated_at = body.phone, True, now
    db.flush()
    write_audit(db, user, "teacher_whatsapp.link", "TeacherContact", contact.contact_id,
                "changed" if old and old != body.phone else None, "active")
    db.commit()
    return contact_dict(contact)


@router.post("/teachers/{user_id}/deactivate")
def deactivate_contact(user_id: int, db: Session = Depends(get_db), user: User = Depends(admin)):
    contact = db.query(TeacherContact).filter_by(user_id=user_id).with_for_update().one_or_none()
    if not contact:
        raise HTTPException(404, "No WhatsApp number linked")
    contact.active, contact.updated_at = False, datetime.now(UTC)
    write_audit(db, user, "teacher_whatsapp.deactivate", "TeacherContact", contact.contact_id, "active", "inactive")
    db.commit()
    return contact_dict(contact)


# ── Worker: claim, act, record outcome ──────────────────────────────────────────

def route_for(row):
    if row.msg_type == "image":
        return "image"
    if row.msg_type not in ("text", "interactive"):
        return "help"
    match = CODE.fullmatch(row.text or "")
    return DECISION[match.group(1).lower()] if match else "preview"


@router.post("/worker/claim", dependencies=[Depends(worker_auth)])
def claim(db: Session = Depends(get_db)):
    now = datetime.now(UTC)
    for row in (db.query(TeacherEvent).filter(TeacherEvent.status == "processing", TeacherEvent.available_at <= now)
                .with_for_update(skip_locked=True).limit(100)):
        row.status = "failed" if row.attempts >= MAX_ATTEMPTS else "queued"  # lease expired: retry or give up
        if row.status == "failed":
            row.text, row.reply, row.result = None, None, row.result or "lease_expired"
        row.updated_at = now
    db.flush()  # sessions use autoflush=False; requeued rows must be visible to the next query
    rows = (db.query(TeacherEvent).filter(TeacherEvent.status == "queued", TeacherEvent.available_at <= now)
            .order_by(TeacherEvent.event_id).with_for_update(skip_locked=True).limit(20).all())
    jobs = []
    for row in rows:
        contact = db.get(TeacherContact, row.contact_id) if row.contact_id else None
        if not contact or not contact.active:
            row.status, row.text, row.result, row.updated_at = "ignored", None, "sender_inactive", now
            continue
        row.claim_token, row.status, row.attempts = str(uuid4()), "processing", row.attempts + 1
        row.available_at, row.updated_at = now + LEASE, now
        # No message text leaves the backend: n8n only needs the route and the reply address.
        job = dict(event_id=row.event_id, claim_token=row.claim_token, route=route_for(row), to=contact.phone[1:])
        if job["route"] == "image":  # n8n downloads the original photo from Meta with this id
            job["media_id"] = json.loads(row.text or "{}").get("media_id")
        jobs.append(job)
    db.commit()
    return {"jobs": jobs}


class Claim(BaseModel):
    claim_token: str = Field(min_length=36, max_length=36)


class Outcome(Claim):
    outcome: Literal["accepted", "rate_limited", "rejected", "unknown"]
    provider_id: str | None = Field(default=None, max_length=180)
    retry_after_seconds: int = Field(default=0, ge=0, le=86400)


def claimed(db, event_id, token):
    row = db.query(TeacherEvent).filter_by(event_id=event_id, claim_token=token).with_for_update().one_or_none()
    if not row or row.status != "processing":
        raise HTTPException(409, "Event is not claimed by this worker")
    return row


# Registered before /{action} so "outcome" is not captured as an action.
@router.post("/worker/events/{event_id}/outcome", dependencies=[Depends(worker_auth)])
def outcome(event_id: int, body: Outcome, db: Session = Depends(get_db)):
    row = db.query(TeacherEvent).filter_by(event_id=event_id, claim_token=body.claim_token).with_for_update().one_or_none()
    if not row or row.status != "processing" or row.reply is None:
        return {"recorded": False}
    now = datetime.now(UTC)
    if body.outcome == "rate_limited" and row.attempts < MAX_ATTEMPTS:
        # Requeue: the next claim returns the stored reply, so nothing is processed twice.
        row.status = "queued"
        row.available_at = now + timedelta(seconds=max(body.retry_after_seconds, 30 * 2 ** (row.attempts - 1)))
    else:
        row.status = {"accepted": "replied", "unknown": "unknown"}.get(body.outcome, "failed")
        if body.outcome == "accepted" and body.provider_id:
            row.reply_provider_id = row.reply_provider_id or body.provider_id
            row.reply_status = row.reply_status or "accepted"
        row.text = row.reply = None  # keep no message content once the exchange is finished
    row.updated_at = now
    db.commit()
    return {"recorded": True}


@router.post("/worker/events/{event_id}/{action}", dependencies=[Depends(worker_auth)])
def handle(event_id: int, action: Action, body: Claim, db: Session = Depends(get_db)):
    row = claimed(db, event_id, body.claim_token)
    if action != route_for(row):
        raise HTTPException(409, "Action does not match the message")
    contact = db.get(TeacherContact, row.contact_id)
    if row.reply is None:  # a retried call returns the stored reply instead of acting twice
        user = db.get(User, contact.user_id)
        if not contact.active or user.role not in ("faculty", "admin"):
            result, reply = "unauthorized", "This WhatsApp number is not authorised to record attendance."
        elif action == "help":
            result = "help"
            reply = HELP if row.msg_type in ("text", "interactive") else "Only text messages and photos are supported.\n\n" + HELP
        elif action == "preview":
            result, reply = preview(db, row, contact, user)
        else:
            result, reply = decide(db, row, contact, user, action)
        row = claimed(db, event_id, body.claim_token)  # reload: a commit/rollback may have expired it
        row.action, row.result, row.reply, row.updated_at = action, result, reply, datetime.now(UTC)
        db.commit()
    return reply_job(row, contact)


def reply_job(row, contact):
    # n8n shows YES/NO buttons for a preview that fits WhatsApp's 1024-character button message.
    return dict(event_id=row.event_id, claim_token=row.claim_token, to=contact.phone[1:], reply=row.reply,
                result=row.result, buttons=row.result == "preview" and len(row.reply or "") <= 1024)


@router.post("/worker/events/{event_id}/image/upload", dependencies=[Depends(worker_auth)])
async def upload_image(event_id: int, request: Request, claim_token: str = Query(min_length=36, max_length=36),
                       db: Session = Depends(get_db)):
    """n8n posts the original photo bytes exactly as downloaded from Meta."""
    data = await request.body()
    return await run_in_threadpool(handle_image, db, event_id, claim_token, data)


def handle_image(db, event_id, token, data):
    row = claimed(db, event_id, token)
    if route_for(row) != "image":
        raise HTTPException(409, "Action does not match the message")
    contact = db.get(TeacherContact, row.contact_id)
    if row.reply is None:  # a retried upload returns the stored reply instead of reading twice
        user = db.get(User, contact.user_id)
        if not contact.active or user.role not in ("faculty", "admin"):
            result, reply = "unauthorized", "This WhatsApp number is not authorised to record attendance."
        else:
            result, reply = read_image(db, row, contact, user, data)
        row = claimed(db, event_id, token)
        row.action, row.result, row.reply, row.updated_at = "image", result, reply, datetime.now(UTC)
        db.commit()
    return reply_job(row, contact)


def errors_reply(errors):
    return "Attendance not recorded. Please check and send again:\n" + "\n".join(f"- {e}" for e in errors[:15])


def past_date_blocked(db, user, offering_id, day, session_id=None):
    """ADR C: faculty edit same-day only; earlier dates need HOD or an active delegation."""
    return (day < institution_now().date() and user.role != "admin"
            and not _has_active_delegation(db, user, offering_id, day, session_id))


def authorized(db, user, offering, day):
    try:
        _authorize_offering_actor(db, user, offering, day)
        return True
    except HTTPException:
        return False


def find_offering(db, user, b):
    """The one class this teacher may mark for the section (and subject, if given)."""
    section, subject = b.section.upper(), b.subject.strip().lower()
    matches = [
        (off, course) for off, course in db.query(CourseOffering, Course).join(Course, Course.course_id == CourseOffering.course_id)
        if section in (off.section.upper(), f"{course.semester}{off.section}".upper())
        and (not subject or subject in (course.course_code.lower(), course.course_name.lower()))
        and authorized(db, user, off, b.date)
    ]
    if not matches:  # one message for missing and not-assigned, so classes are not enumerable
        return None, f"You are not assigned to {b.subject[:30] + ' ' if b.subject else ''}section {b.section[:4]}"
    if len(matches) > 1:
        codes = ", ".join(sorted(course.course_code for _, course in matches))
        return None, f"Section {b.section} has more than one of your subjects ({codes}); add 'Subject: CODE'"
    return matches[0], None


def recorded(db, course_id, day, period):
    return {a.student_id: a for a in db.query(Attendance).filter(
        Attendance.course_id == course_id, Attendance.date == day, Attendance.period == period)}


def plan_block(db, user, b):
    """Validate one parsed section against permissions, sessions and the roster. Returns (plan, errors)."""
    if b.date > institution_now().date():
        return None, ["Date is in the future"]
    found, error = find_offering(db, user, b)
    if error:
        return None, [error]
    off, course = found
    if past_date_blocked(db, user, off.offering_id, b.date):
        return None, ["Past dates need HOD approval; use the FacultyFlow app"]
    period = b.period or SESSION_PERIOD.get(b.session, 1)
    sess = (db.query(ClassSession).filter(ClassSession.offering_id == off.offering_id, ClassSession.date == b.date,
                                          ClassSession.period_start <= period, ClassSession.period_end >= period)
            .order_by(ClassSession.session_id.desc()).first())
    if sess and sess.status == "Cancelled":
        return None, ["That class session was cancelled"]
    if sess and sess.status == "Locked" and user.role != "admin" and not _has_active_delegation(
            db, user, off.offering_id, sess.date, sess.session_id):
        return None, ["That session is locked; ask the HOD for a correction"]

    roster = db.query(Student).filter_by(course_id=off.course_id).all()
    rows, removals, errors = resolve_ids(b, roster)
    existing = recorded(db, off.course_id, b.date, period)
    for r in rows:
        want, have = b.expect.get(r["source_token"]), existing.get(r["student_id"])
        if want and (have is None or have.status != want):
            errors.append(f"{r['source_token']} is recorded as {have.status if have else 'not marked'}, not {want}")
    by_id = {s.student_id: s for s in roster}
    if b.intent in ("cancel_attendance", "replace_attendance"):
        listed = {r["student_id"] for r in rows}
        removals = [{"source_token": by_id[sid].usn[-3:], "student_id": sid, "usn": by_id[sid].usn}
                    for sid in existing if sid not in listed and sid in by_id]
        if b.intent == "cancel_attendance" and not removals:
            errors.append(f"No attendance is recorded for section {off.section} on {b.date:%d/%m/%Y}, period {period}")
    for r in removals:
        rec = existing.get(r["student_id"])
        if rec is None:
            errors.append(f"{r['source_token']} has no attendance recorded on {b.date:%d/%m/%Y}, period {period}")
        elif db.query(AttendanceAuditLog).filter_by(attendance_id=rec.attendance_id).first():
            errors.append(f"{r['source_token']} already has correction history; ask the HOD to change it in FacultyFlow")
        else:
            r["old_status"] = rec.status
    if errors:
        return None, errors
    listed = {r["student_id"] for r in rows}
    fill = [s for s in roster if s.student_id not in listed] if b.complete else []
    status_of = lambda sid: existing[sid].status if sid in existing else None
    changes = sum(1 for r in rows if status_of(r["student_id"]) not in (None, r["proposed_status"]))
    noop = (not removals and all(status_of(r["student_id"]) == r["proposed_status"] for r in rows)
            and all(status_of(s.student_id) == b.complete for s in fill))
    return dict(block=b, off=off, course=course, period=period, sess=sess, roster=roster, rows=rows,
                removals=removals, fill=fill, changes=changes, noop=noop), []


TITLES = {"correct_attendance": "CORRECTION", "replace_attendance": "REPLACE ATTENDANCE", "add_student": "ADD STUDENT",
          "cancel_attendance": "CANCEL ATTENDANCE", "remove_student": "REMOVE STUDENT"}


def summary(p, ref):
    b, rows = p["block"], p["rows"]
    by = {s: [r["source_token"] for r in rows if r["proposed_status"] == s] for s in ("Present", "Absent", "Late")}
    session = {"FN": "FN", "AN": "AN", "full_day": "Full day"}.get(b.session)
    lines = [f"{TITLES.get(b.intent, 'ATTENDANCE SUMMARY')} (ref {ref})",
             "Read from your photo - check every number." if b.input_type == "image"
             else "Read with AI assistance - check every number." if b.by_ai else None,
             f"Section: {p['off'].section}  Subject: {p['course'].course_code}",
             f"Date: {b.date:%d/%m/%Y}  " + (f"{session} (period {p['period']})" if session else f"Period {p['period']}")]
    if rows:
        lines += [""] + [f"{s}: {len(v)}" for s, v in by.items() if v or s != "Late"]
        for s, v in by.items():
            if v:
                lines += ["", f"{s.upper()}:", ", ".join(v)]
    if p["removals"]:
        lines += ["", "REMOVE:", ", ".join(f"{r['source_token']} (was {r['old_status']})" for r in p["removals"])]
    if p["fill"]:
        lines += ["", f"All other {len(p['fill'])} students will be marked {b.complete}."]
    elif rows and b.intent == "submit_attendance" and len(p["roster"]) > len(rows):
        lines += ["", f"Not listed (left unmarked): {len(p['roster']) - len(rows)}"]
    if p["changes"]:
        lines.append(f"Changes to already recorded students: {p['changes']}")
    return "\n".join(line for line in lines if line is not None)


def read_back(blocks):
    return "\n\n".join(f"Section {b.section or '?'}, {b.date:%d/%m/%Y}\nPRESENT: {', '.join(b.present) or '-'}\n"
                       f"ABSENT: {', '.join(b.absent) or '-'}" for b in blocks)


def query_reply(db, user, b):
    found, error = find_offering(db, user, b)
    if error:
        return error
    off, course = found
    period = b.period or SESSION_PERIOD.get(b.session, 1)
    counts = Counter(a.status for a in recorded(db, off.course_id, b.date, period).values())
    total = db.query(Student).filter_by(course_id=off.course_id).count()
    marked = ", ".join(f"{s}: {n}" for s, n in sorted(counts.items())) or "nothing recorded yet"
    return (f"Section {off.section} {course.course_code}, {b.date:%d/%m/%Y} period {period}:\n{marked}\n"
            f"Not marked: {total - sum(counts.values())}")


def preview(db, row, contact, user):
    text, today = row.text or "", institution_now().date()
    blocks = parse_text(text, today)
    if (blocks is None or any(b.errors for b in blocks)) and ai_fallback_enabled():
        read = ai_parse_text(text, today)  # used only if it is clean; otherwise the teacher sees our questions
        if read and not any(b.errors or b.uncertain for b in read) or blocks is None:
            blocks = read
    if blocks is None:
        return "help", HELP
    return prepare(db, contact, user, row, blocks, hashlib.sha256(text.encode()).hexdigest())


def vision_enabled():
    return os.getenv("TEACHER_WHATSAPP_IMAGES", "true") != "false" and config.AI_PROVIDER != "mock"


def read_image(db, row, contact, user, data):
    mime = next((m for sig, m in IMAGE_TYPES.items() if data.startswith(sig)), None)
    if not data or len(data) > MAX_IMAGE_BYTES or mime is None:
        return "invalid", "Please send the attendance sheet as a JPEG or PNG photo under 5 MB."
    media = db.query(TeacherMedia).filter_by(event_id=row.event_id).one_or_none()
    if media is None:  # the original is stored byte-for-byte and never modified
        media = TeacherMedia(event_id=row.event_id, sha256=hashlib.sha256(data).hexdigest(), mime_type=mime,
                             size_bytes=len(data), data=data, created_at=datetime.now(UTC))
        db.add(media)
        db.commit()
    if not vision_enabled():
        return "unsupported", "Reading photos is not switched on yet. Please type the attendance instead."
    try:
        blocks = ai_read_image(media.data, media.mime_type, json.loads(row.text or "{}").get("caption"),
                               institution_now().date())
    except Exception:  # provider/network failure: ask again rather than guess
        blocks = None
    if not blocks:
        return "unreadable", "I could not read attendance from this photo. Please send a clearer photo or type it."
    return prepare(db, contact, user, row, blocks, media.sha256,
                   media=dict(media_id=media.media_id, sha256=media.sha256, event_id=row.event_id))


def prepare(db, contact, user, row, blocks, file_hash, media=None):
    """Validate every section; create previews only if all are valid. Nothing is written to attendance here."""
    tag = lambda b, e: f"Section {b.section}: {e}" if len(blocks) > 1 and b.section else e
    unsure = [tag(b, ", ".join(b.uncertain)) for b in blocks if b.uncertain]
    if unsure:
        source = "photo" if blocks[0].input_type == "image" else "message"
        return "needs_verification", (f"I read this from your {source}:\n\n" + read_back(blocks) +
                                      "\n\nThese numbers were not clear: " + "; ".join(unsure) +
                                      "\nPlease type the corrected attendance and send it. Nothing was saved.")
    if all(b.intent == "query_attendance" and not b.errors for b in blocks):
        return "query", "\n\n".join(query_reply(db, user, b) for b in blocks)
    errors, plans = [], []
    for b in blocks:  # report format and roster problems together, so the teacher fixes everything at once
        errors += [tag(b, e) for e in b.errors]
        plan, errs = plan_block(db, user, b) if b.section else (None, [])
        errors += [tag(b, e) for e in errs]
        plans.append(plan)
    if errors:
        return ("unauthorized" if any("not assigned" in e for e in errors) else "invalid"), errors_reply(errors)
    if all(p["noop"] for p in plans):
        return "duplicate", "This attendance is already recorded exactly like this. Nothing was changed."

    now = datetime.now(UTC)
    parts, skipped, imports = [], [], []
    for p in plans:
        b, off = p["block"], p["off"]
        if p["noop"]:
            skipped.append(f"Section {off.section}: already recorded exactly like this, no change.")
            continue
        sess = p["sess"]
        if sess is None:
            sess = ClassSession(offering_id=off.offering_id, date=b.date, period_start=p["period"], period_end=p["period"],
                                actual_faculty_id=user.user_id, is_lab=False, status="Open", policy_version=off.policy_version)
            db.add(sess)
            db.flush()
            write_audit(db, user, "session.create", "ClassSession", sess.session_id, None,
                        f"{b.date} P{p['period']} Open", "source=whatsapp")
        mode = {"Present": "absent-list", "Absent": "present-list"}.get(b.complete, "explicit-lists")
        version = "whatsapp-v2-image" if b.input_type == "image" else "whatsapp-v2-ai" if b.by_ai else "whatsapp-v2"
        payload = dict(source_type="whatsapp", file_hash=file_hash, parser_version=version, detected_mode=mode,
                       rows=p["rows"], ambiguous=[], conflicts=[], duplicates=[], unmatched=[], can_commit=True,
                       whatsapp=dict(intent=b.intent, remove=[r["student_id"] for r in p["removals"]],
                                     complete=bool(p["fill"]), parsed=b.as_json(), original_image=media))
        imp = AttendanceImport(preview_id=str(uuid4()), session_id=sess.session_id, actor_id=user.user_id,
                               source_type="whatsapp", file_hash=file_hash, parser_version=version, detected_mode=mode,
                               payload_json=json.dumps(payload), can_commit=True,
                               expires_at=now + timedelta(minutes=PREVIEW_MINUTES))
        db.add(imp)
        db.flush()
        write_audit(db, user, "attendance_import.whatsapp_preview", "AttendanceImport", imp.preview_id, None,
                    f"intent={b.intent},rows={len(p['rows'])},remove={len(p['removals'])}", "source=whatsapp")
        imports.append(imp)
        parts.append(summary(p, imp.preview_id[:8]))
    row.preview_id = imports[0].preview_id
    # Photos, AI reads, corrections and "all remaining" always need an explicit YES.
    risky = any(b.by_ai or b.intent != "submit_attendance" or b.complete for b in blocks)
    if not confirmation_required() and not risky:
        results = [commit(db, imp, user) for imp in imports]
        ok = all(r == "committed" for r, _ in results)
        return ("committed" if ok else "commit_failed"), "\n\n".join([t for _, t in results] + skipped)
    # A new preview replaces any older one still waiting, so YES/NO is never ambiguous.
    db.query(TeacherConfirmation).filter(TeacherConfirmation.contact_id == contact.contact_id,
                                         TeacherConfirmation.status == "pending").update(
        {"status": "cancelled", "decided_at": now})
    for imp in imports:
        db.add(TeacherConfirmation(preview_id=imp.preview_id, contact_id=contact.contact_id, user_id=user.user_id,
                                   code_hash=code_hash(contact.contact_id, new_code()), status="pending",
                                   expires_at=imp.expires_at, created_at=now))
    db.commit()
    return "preview", ("\n\n".join(parts + skipped) + "\n\nPlease review and confirm.\n"
                       f"Reply YES to save or NO to discard. Expires in {PREVIEW_MINUTES} minutes.")


def decide(db, row, contact, user, action):
    confs = (db.query(TeacherConfirmation)
             .filter_by(contact_id=contact.contact_id, user_id=user.user_id, status="pending")
             .order_by(TeacherConfirmation.created_at, TeacherConfirmation.preview_id).with_for_update().all())
    if not confs:
        return "nothing_pending", "There is no attendance waiting for confirmation. Send the attendance first."
    if any(expired(c.expires_at) for c in confs):
        return "expired", "That preview has expired. Send the attendance again."
    now, refs = datetime.now(UTC), ", ".join(c.preview_id[:8] for c in confs)
    if action == "cancel":
        for conf in confs:
            conf.status, conf.decided_at = "cancelled", now
            write_audit(db, user, "attendance_import.whatsapp_cancel", "AttendanceImport", conf.preview_id,
                        "pending", "cancelled", "source=whatsapp")
        db.commit()
        return "cancelled", f"Discarded (ref {refs}). No attendance was recorded."
    results = []
    for preview_id in [c.preview_id for c in confs]:
        result, reply = commit(db, db.get(AttendanceImport, preview_id), user)
        if result == "committed":
            conf = db.get(TeacherConfirmation, preview_id)
            conf.status, conf.decided_at = "confirmed", now
            db.commit()
        results.append((result, reply))
    ok = all(r == "committed" for r, _ in results)
    return ("committed" if ok else "commit_failed"), "\n\n".join(t for _, t in results)


def commit(db, imp, user):
    """Revalidate, remove what the teacher asked to remove, then write through the existing import commit."""
    ref = imp.preview_id[:8]
    if imp.committed_at is not None:
        return "committed", f"Attendance is recorded (ref {ref}). This confirmation was already processed."
    sess = db.get(ClassSession, imp.session_id)
    off = db.get(CourseOffering, sess.offering_id)
    if past_date_blocked(db, user, sess.offering_id, sess.date, sess.session_id):
        return "commit_failed", f"Attendance not recorded (ref {ref}): the day has closed; ask the HOD."
    payload = json.loads(imp.payload_json)
    wa = payload.get("whatsapp", {})
    removed = []
    try:
        _authorize_offering_actor(db, user, off, sess.date, sess.session_id)
        if sess.status == "Locked" and user.role != "admin" and not _has_active_delegation(
                db, user, off.offering_id, sess.date, sess.session_id):
            raise HTTPException(403, "the session is locked")
        existing = recorded(db, off.course_id, sess.date, sess.period_start)
        for sid in wa.get("remove", []):
            rec = existing.get(sid)
            if rec is None:
                continue
            if db.query(AttendanceAuditLog).filter_by(attendance_id=rec.attendance_id).first():
                raise HTTPException(409, "a student now has correction history; ask the HOD")
            removed.append((sid, rec.status))
            db.delete(rec)
        db.flush()
        if payload["rows"]:  # also commits the removals above in the same transaction
            result = commit_attendance_import(imp.preview_id, CommitImportIn(
                idempotency_key=f"wa-{imp.preview_id}", complete_list_confirmed=wa.get("complete", False)), db, user)
        else:
            imp.idempotency_key, imp.committed_at = f"wa-{imp.preview_id}", datetime.now(UTC)
            result = {}
    except HTTPException as exc:
        db.rollback()
        return "commit_failed", f"Attendance not recorded (ref {ref}): {exc.detail}"
    for sid, old in removed:  # correction history for removals (the per-row log needs a surviving row)
        write_audit(db, user, "attendance.whatsapp_remove", "Attendance",
                    f"{sid}:{sess.date}:P{sess.period_start}", old, "removed", "source=whatsapp")
    write_audit(db, user, "attendance.whatsapp_commit", "AttendanceImport", imp.preview_id, None,
                json.dumps({"removed": len(removed), **{k: result.get(k) for k in
                            ("committed_count", "present_total", "absent_total", "status")}}), "source=whatsapp")
    db.commit()
    lines = [f"Attendance {'updated' if removed or wa.get('intent') != 'submit_attendance' else 'recorded'} (ref {ref})."]
    if result:
        lines += [f"Present: {result['present_total']}", f"Absent: {result['absent_total']}",
                  f"Unmarked: {result['unmarked_count']}"]
    if removed:
        lines.append(f"Removed: {len(removed)}")
    return "committed", "\n".join(lines)
