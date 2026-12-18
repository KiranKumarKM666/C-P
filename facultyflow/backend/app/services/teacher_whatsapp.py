"""Teacher WhatsApp attendance: contact mapping, inbound queue, confirmations and the message parser.

The FacultyFlow backend stays the source of truth. n8n only claims queued inbound events,
asks the backend to preview/confirm/cancel them, and sends the reply text the backend returns.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .. import config
from ..database import Base
from .parent_notifications import PHONE, digest, insert_once, utc

CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O/1/I/L look-alikes
# A reply word applies to the sender's latest pending preview(s).
CODE = re.compile(r"\s*(YES|Y|CONFIRM|NO|N|CANCEL)\s*[.!]*\s*\Z", re.IGNORECASE)
DECISION = {"yes": "confirm", "y": "confirm", "confirm": "confirm", "no": "cancel", "n": "cancel", "cancel": "cancel"}
SUFFIX = re.compile(r"\d{3}\Z")
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # WhatsApp's own image limit
IMAGE_TYPES = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG": "image/png", b"RIFF": "image/webp"}
INBOUND_LIMIT, INBOUND_WINDOW = 20, timedelta(minutes=10)
MAX_ATTEMPTS = 5
HELP = (
    "To record attendance, type it in any simple way, for example:\n"
    "B section\nP: 066, 067, 068\nA: 070, 071\n\n"
    "Optional: a date (today, 18/12/2026), Subject: CODE, FN or AN, Period: 2.\n"
    "Use the last 3 digits of the USN or the full USN. Unlisted students stay unmarked unless you add "
    "'All remaining students are present'.\n"
    "Corrections: 'Change 070 from ABSENT to PRESENT', 'Add 075 as PRESENT', 'Remove 078', "
    "'REPLACE ATTENDANCE', 'Cancel attendance for B section on 18/12/2026'.\n"
    "You can also send a clear photo of the handwritten attendance sheet.\n"
    "Nothing is saved until you reply YES (or NO to discard)."
)


class TeacherContact(Base):
    __tablename__ = "teacher_whatsapp_contacts"

    contact_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"), unique=True)
    phone: Mapped[str] = mapped_column(String(16), unique=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TeacherEvent(Base):
    """One inbound Meta message. `wamid` is Meta's message ID and makes redelivery a no-op."""
    __tablename__ = "teacher_whatsapp_events"
    __table_args__ = (Index("ix_teacher_whatsapp_queue", "status", "available_at"),)

    event_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    wamid: Mapped[str] = mapped_column(String(180), unique=True)
    phone_hash: Mapped[str] = mapped_column(String(64), index=True)
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("teacher_whatsapp_contacts.contact_id", ondelete="SET NULL"))
    msg_type: Mapped[str] = mapped_column(String(20))
    text: Mapped[str | None] = mapped_column(Text)  # cleared once the reply is accepted
    # queued | processing | replied | failed | unknown | ignored | rate_limited
    status: Mapped[str] = mapped_column(String(20))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    claim_token: Mapped[str | None] = mapped_column(String(36), unique=True)
    action: Mapped[str | None] = mapped_column(String(10))
    result: Mapped[str | None] = mapped_column(String(30))
    reply: Mapped[str | None] = mapped_column(Text)
    preview_id: Mapped[str | None] = mapped_column(ForeignKey("attendance_imports.preview_id", ondelete="SET NULL"))
    reply_provider_id: Mapped[str | None] = mapped_column(String(180), unique=True)
    reply_status: Mapped[str | None] = mapped_column(String(20))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TeacherConfirmation(Base):
    """A pending WhatsApp attendance preview waiting for YES/NO from the same contact."""
    __tablename__ = "teacher_whatsapp_confirmations"

    preview_id: Mapped[str] = mapped_column(ForeignKey("attendance_imports.preview_id", ondelete="CASCADE"), primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("teacher_whatsapp_contacts.contact_id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"))
    code_hash: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | confirmed | cancelled
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TeacherMedia(Base):
    """The original WhatsApp photo, byte-for-byte as received, linked to its message and preview."""
    __tablename__ = "teacher_whatsapp_media"

    media_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("teacher_whatsapp_events.event_id", ondelete="CASCADE"), unique=True)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    mime_type: Mapped[str] = mapped_column(String(60))
    size_bytes: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def enabled():
    return os.getenv("TEACHER_WHATSAPP_ENABLED") == "true"


def confirmation_required():
    return os.getenv("TEACHER_WHATSAPP_REQUIRE_CONFIRMATION", "true") != "false"


def ai_fallback_enabled():
    return os.getenv("TEACHER_WHATSAPP_AI_FALLBACK") == "true" and config.AI_PROVIDER != "mock"


def new_code():
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))


def code_hash(contact_id, code):
    return hmac.new(config.SECRET_KEY.encode(), f"{contact_id}:{code.upper()}".encode(), hashlib.sha256).hexdigest()


# ── Inbound webhook ingestion (called from the signed Meta webhook) ─────────────

def ingest_message(db, message):
    """Store one inbound Meta message once. Unknown/inactive senders are recorded without content."""
    wamid, sender = message.get("id"), message.get("from", "")
    if not wamid or not sender.isdigit():
        return
    phone = "+" + sender
    phone_hash = digest(phone)
    now = datetime.now(UTC)
    contact = db.query(TeacherContact).filter_by(phone=phone, active=True).one_or_none() if PHONE.fullmatch(phone) else None
    msg_type = str(message.get("type", "unknown"))[:20]
    status, text = "ignored", None
    if contact:
        recent = (db.query(TeacherEvent).filter(TeacherEvent.phone_hash == phone_hash,
                                                TeacherEvent.received_at >= now - INBOUND_WINDOW).count())
        status = "rate_limited" if recent >= INBOUND_LIMIT else "queued"
        if status == "queued" and msg_type == "text":
            text = str(message.get("text", {}).get("body", ""))[:2000]
        elif status == "queued" and msg_type == "interactive":  # tapped YES/NO button
            reply = message.get("interactive", {}).get("button_reply", {})
            text = str(reply.get("id") or reply.get("title") or "")[:20]
        elif status == "queued" and msg_type == "image":  # n8n downloads it by media id (the token stays in n8n)
            image = message.get("image", {})
            text = json.dumps({"media_id": str(image.get("id", ""))[:100], "caption": str(image.get("caption", ""))[:500]})
    insert_once(db, TeacherEvent, dict(
        wamid=wamid[:180], phone_hash=phone_hash, contact_id=contact.contact_id if contact else None,
        msg_type=msg_type, text=text, status=status, attempts=0, available_at=now,
        received_at=now, updated_at=now,
    ), ["wamid"])
    return status == "queued"


def wake_worker():
    """Tell n8n a message is waiting so it claims it now; the ping carries no data (the claim needs the worker key)."""
    url = os.getenv("TEACHER_WHATSAPP_N8N_WAKE_URL")
    if url:
        try:
            httpx.post(url, timeout=5)
        except httpx.HTTPError:
            pass  # the router's schedule still picks the message up


REPLY_RANK = {"accepted": 1, "sent": 2, "failed": 3, "delivered": 4, "read": 5}


def reconcile_receipt(db, receipt):
    """Advance a teacher reply's delivery status from a signed Meta status webhook. Returns True if matched."""
    provider_id, state = receipt.get("id"), receipt.get("status")
    row = db.query(TeacherEvent).filter_by(reply_provider_id=provider_id).with_for_update().one_or_none()
    token = receipt.get("biz_opaque_callback_data") or ""
    if row is None and token.startswith("tw:"):
        row = db.query(TeacherEvent).filter_by(claim_token=token[3:]).with_for_update().one_or_none()
    if row is None or row.reply_provider_id not in (None, provider_id):
        return False
    if digest("+" + receipt.get("recipient_id", "")) != row.phone_hash:
        return False
    if REPLY_RANK[state] > REPLY_RANK.get(row.reply_status, 0):
        row.reply_provider_id = provider_id
        row.reply_status = state
        row.updated_at = datetime.now(UTC)
    return True


def resolve_ids(block, roster):
    """Map 3-digit USN suffixes or full USNs to roster students. Never guesses.

    Returns (rows to write, students to remove, errors)."""
    by_suffix, by_usn = {}, {s.usn.upper(): s for s in roster}
    for s in roster:
        by_suffix.setdefault(s.usn[-3:], []).append(s)
    errors, rows, removals, seen = [], [], [], {}
    for status, ids in (*block.lists(), ("Remove", block.remove)):
        for token in ids:
            matches = by_suffix.get(token, []) if SUFFIX.fullmatch(token) else [by_usn[token]] if token in by_usn else []
            if not matches:
                errors.append(f"{token} is not a student of this class")
                continue
            if len(matches) > 1:
                errors.append(f"{token} matches {len(matches)} students; send the full USN")
                continue
            student = matches[0]
            if student.student_id in seen:
                errors.append(f"{token} is listed as both {seen[student.student_id]} and {status}"
                              if seen[student.student_id] != status else f"{token} is listed twice")
                continue
            seen[student.student_id] = status
            row = {"source_token": token, "student_id": student.student_id, "usn": student.usn,
                   "name": student.name, "proposed_status": status}
            (removals if status == "Remove" else rows).append(row)
    return rows, removals, errors


def expired(value):
    return utc(value) < datetime.now(UTC)
