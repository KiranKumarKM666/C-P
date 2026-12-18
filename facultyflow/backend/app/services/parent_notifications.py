"""Transactional notification enqueueing and FacultyFlow report data."""
import hashlib
import os
import re
from collections import defaultdict
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    event,
    inspect,
)
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from ..database import Base
from ..models import (
    Assessment,
    Attendance,
    ClassSession,
    Course,
    CourseOffering,
    GuardianLink,
    Intervention,
    Mark,
    MarkRecord,
    Student,
)
from .policy_calc import compute_attendance_with_policy, get_effective_policy

KINDS = ("absence", "low_attendance", "marks_report", "performance", "intervention", "custom")
MARKS_PURPOSES = {"marks_report", "performance", "progress"}
LIVE_CONSENT_PREFIX = "live:"
PHONE = re.compile(r"\+[1-9][0-9]{7,14}\Z")


class ParentDelivery(Base):
    __tablename__ = "parent_notification_deliveries"
    __table_args__ = (Index("ix_parent_notification_queue", "kind", "status", "available_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_key: Mapped[str] = mapped_column(String(64), unique=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.student_id", ondelete="CASCADE"), index=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.course_id", ondelete="CASCADE"), index=True)
    guardian_id: Mapped[int] = mapped_column(ForeignKey("guardian_links.link_id", ondelete="CASCADE"))
    phone_hash: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(20))
    purpose: Mapped[str] = mapped_column(String(20))
    params: Mapped[list] = mapped_column(JSON)
    requested_by: Mapped[int | None] = mapped_column(ForeignKey("users.user_id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), default="queued")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    claim_token: Mapped[str | None] = mapped_column(String(36), unique=True)
    provider_id: Mapped[str | None] = mapped_column(String(180), unique=True)
    failure: Mapped[str | None] = mapped_column(String(40))
    source_id: Mapped[int | None] = mapped_column(Integer)


class ParentRequestReceipt(Base):
    __tablename__ = "parent_notification_requests"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.student_id", ondelete="CASCADE"))


class AttendanceAlertState(Base):
    __tablename__ = "parent_attendance_alert_state"

    student_id: Mapped[int] = mapped_column(ForeignKey("students.student_id", ondelete="CASCADE"), primary_key=True)
    below: Mapped[bool] = mapped_column(Boolean, default=False)
    last_queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def enabled():
    return os.getenv("PARENT_WHATSAPP_ENABLED") == "true"


def institution_now():
    return datetime.now(ZoneInfo(os.getenv("PARENT_WHATSAPP_TIMEZONE", "Asia/Kolkata")))


def utc(value):
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def eligible(guardian, purpose):
    return bool(
        guardian and guardian.verified and guardian.opt_in and not guardian.revoked_at
        and (guardian.opt_in_source or "").startswith(LIVE_CONSENT_PREFIX)
        and PHONE.fullmatch(guardian.phone)
        and (purpose not in MARKS_PURPOSES or guardian.allow_marks)
    )


def insert_once(db, table, values, columns):
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else postgres_insert
    return db.execute(insert(table).values(**values).on_conflict_do_nothing(index_elements=columns)).rowcount


def enqueue(db, student, kind, purpose, key, parts, *, actor=None, source_id=None):
    if student is None:
        return 0
    now = datetime.now(UTC)
    guardians = db.query(GuardianLink).filter_by(student_id=student.student_id).order_by(GuardianLink.link_id)
    count = 0
    for guardian in guardians:
        if not eligible(guardian, purpose):
            continue
        phone_hash = digest(guardian.phone)
        for index, params in enumerate(parts):
            count += insert_once(db, ParentDelivery, {
                "event_key": digest(f"{key}:{student.student_id}:{phone_hash}:{index}"),
                "student_id": student.student_id,
                "course_id": student.course_id,
                "guardian_id": guardian.link_id,
                "phone_hash": phone_hash,
                "kind": kind,
                "purpose": purpose,
                "params": params,
                "requested_by": actor,
                "created_at": now,
                "updated_at": now,
                "available_at": now,
                "source_id": source_id,
            }, ["event_key"])
    return count


def course_label(course):
    return f"{course.course_name} ({course.course_code})"


def absence_params(student, course, record):
    return [student.name, course_label(course), record.date.isoformat(), str(record.period)]


def attendance_percent(db, student):
    course_id = student.course_id
    offering = db.query(CourseOffering).filter_by(course_id=course_id).order_by(CourseOffering.offering_id.desc()).first()
    policy = get_effective_policy(db, offering.department, offering.policy_version) if offering else get_effective_policy(db)
    cancelled, labs = set(), set()
    if offering:
        for session in db.query(ClassSession).filter_by(offering_id=offering.offering_id):
            slots = {(session.date, period) for period in range(session.period_start, session.period_end + 1)}
            if session.status == "Cancelled":
                cancelled.update(slots)
            if session.is_lab:
                labs.update(slots)
    rows = (db.query(Attendance).filter_by(student_id=student.student_id, course_id=course_id)
            .filter(Attendance.date <= institution_now().date()).order_by(Attendance.date, Attendance.period).all())
    return compute_attendance_with_policy(rows, cancelled, labs, policy,
                                          offering.lab_attendance_rule if offering else "single_session")[2]


def threshold():
    result = float(os.getenv("PARENT_ATTENDANCE_THRESHOLD", "75"))
    if not 0 < result <= 100:
        raise ValueError("PARENT_ATTENDANCE_THRESHOLD must be in (0, 100]")
    return result


def low_params(db, student, course):
    pct = attendance_percent(db, student)
    target = threshold()
    if pct is None or pct >= target:
        return None
    return [student.name, course_label(course), f"{pct:g}%", f"{target:g}%"]


def marks_data(db, student):
    """Use published assessment records ahead of their mirrors in the legacy marks matrix."""
    rows = (db.query(Assessment, MarkRecord).join(CourseOffering, CourseOffering.offering_id == Assessment.offering_id)
            .join(MarkRecord, MarkRecord.assessment_id == Assessment.assessment_id)
            .filter(CourseOffering.course_id == student.course_id, Assessment.is_published.is_(True),
                    MarkRecord.student_id == student.student_id)
            .order_by(Assessment.date, Assessment.assessment_id).all())
    marks = [
        (f"{assessment.assessment_type}: {assessment.title}", record.score, assessment.max_marks, record.status)
        for assessment, record in rows
    ]
    mirrored = {assessment.title for assessment, _ in rows}
    for mark in (db.query(Mark).filter_by(student_id=student.student_id, course_id=student.course_id)
                 .order_by(Mark.assessment_name)):
        if mark.assessment_name not in mirrored:
            marks.append((mark.assessment_name, mark.marks_obtained, mark.max_marks,
                          "Absent" if mark.is_absent else "Scored"))
    return marks


def report_parts(db, student, course, *, progress=False):
    marks = marks_data(db, student)
    if not marks:
        return []
    counted = [(score, maximum) for _, score, maximum, status in marks
               if status in ("Scored", "Zero", "Absent", "Not Submitted")]
    earned = sum(score or 0 for score, _ in counted)
    maximum = sum(maximum for _, maximum in counted)
    summary = f"{earned:g}/{maximum:g} ({earned / maximum:.1%})" if maximum else "No graded total yet"
    if progress:
        pct = attendance_percent(db, student)
        summary += f"; attendance {pct:g}%" if pct is not None else "; no attendance recorded"
    chunks = [""]
    for label, score, max_score, status in marks:
        detail = status if score is None or status not in ("Scored", "Zero") else f"{score:g}/{max_score:g}"
        line = f"{label}: {detail}"
        if len(chunks[-1]) + len(line) > 360:
            chunks.append("")
        chunks[-1] = " | ".join(filter(None, (chunks[-1], line)))
    return [[student.name, student.usn, course_label(course), f"{i}/{len(chunks)}", chunk, summary]
            for i, chunk in enumerate(chunks, 1)]


@event.listens_for(Session, "before_flush")
def collect_events(db, *_):
    if not enabled():
        return
    candidates = []
    notify_marks = os.getenv("PARENT_WHATSAPP_NOTIFY_MARKS") == "true"
    for row in (*db.new, *db.dirty):
        new = row in db.new
        attrs = inspect(row).attrs
        if isinstance(row, Attendance) and row.status == "Absent" and (new or attrs.status.history.has_changes()):
            candidates.append(("absence", row))
        elif isinstance(row, Intervention) and new:
            candidates.append(("intervention", row))
        elif notify_marks and isinstance(row, Mark) and (
            new or any(attrs[name].history.has_changes() for name in ("marks_obtained", "max_marks", "is_absent"))
        ):
            candidates.append(("performance", row))
        elif notify_marks and isinstance(row, MarkRecord) and (
            new or attrs.score.history.has_changes() or attrs.status.history.has_changes()
        ):
            candidates.append(("assessment_record", row))
        elif notify_marks and isinstance(row, Assessment) and row.is_published and attrs.is_published.history.has_changes():
            candidates.append(("assessment_publish", row))
    db.info["parent_notification_candidates"] = candidates


@event.listens_for(Session, "after_flush_postexec")
def enqueue_events(db, *_):
    updates = defaultdict(set)
    for kind, row in db.info.pop("parent_notification_candidates", []):
        if kind.startswith("assessment_"):
            assessment = row if kind == "assessment_publish" else db.get(Assessment, row.assessment_id)
            if assessment and assessment.is_published:
                offering = db.get(CourseOffering, assessment.offering_id)
                ids = (student_id for student_id, in db.query(MarkRecord.student_id)
                       .filter_by(assessment_id=assessment.assessment_id)) if kind == "assessment_publish" else (row.student_id,)
                updates[offering.course_id].update(ids)
            continue
        student = db.get(Student, row.student_id)
        if not student or student.course_id != row.course_id:
            continue
        course = db.get(Course, row.course_id)
        if kind == "absence":
            enqueue(db, student, kind, kind, f"absence:{course.course_id}:{row.date}:{row.period}",
                    [absence_params(student, course, row)], source_id=row.attendance_id)
        elif kind == "intervention":
            # Keep confidential intervention notes and reason codes inside FacultyFlow.
            enqueue(db, student, kind, kind, f"intervention:{row.intervention_id}",
                    [[student.name, course_label(course)]], source_id=row.intervention_id)
        else:
            updates[row.course_id].add(row.student_id)
    for course_id, ids in updates.items():
        course = db.get(Course, course_id)
        for student_id in ids:
            student = db.get(Student, student_id)
            if not student or student.course_id != course_id:
                continue
            marks = marks_data(db, student)
            if marks:
                enqueue(db, student, "performance", "performance", f"performance:{digest(repr(marks))}",
                        [[student.name, course_label(course)]])
