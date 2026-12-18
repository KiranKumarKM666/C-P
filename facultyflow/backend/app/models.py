from datetime import UTC, datetime
from datetime import date as dt_date

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class User(Base):
    __tablename__ = "users"
    user_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)  # faculty | admin | student
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    token_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    courses: Mapped[list["Course"]] = relationship("Course", back_populates="faculty")


class Course(Base):
    __tablename__ = "courses"
    course_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    course_name: Mapped[str] = mapped_column(String(150), nullable=False)
    course_code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    semester: Mapped[int] = mapped_column(Integer, nullable=False)
    faculty_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False, index=True)
    faculty_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    category: Mapped[str] = mapped_column(String(32), default="Theory", nullable=False)
    faculty: Mapped["User"] = relationship("User", back_populates="courses")
    students: Mapped[list["Student"]] = relationship("Student", back_populates="course")


class Student(Base):
    __tablename__ = "students"
    student_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    usn: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str | None] = mapped_column(String(120))
    course_id: Mapped[int] = mapped_column(Integer, ForeignKey("courses.course_id"), nullable=False, index=True)
    course: Mapped["Course"] = relationship("Course", back_populates="students")
    __table_args__ = (
        UniqueConstraint("usn", "course_id", name="uq_student_usn_course"),
    )


class Attendance(Base):
    __tablename__ = "attendance"
    attendance_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(Integer, ForeignKey("students.student_id"), nullable=False)
    course_id: Mapped[int] = mapped_column(Integer, ForeignKey("courses.course_id"), nullable=False)
    date: Mapped[dt_date] = mapped_column(Date, nullable=False)
    period: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # Present | Absent | Late | On Duty
    reason: Mapped[str | None] = mapped_column(String(240))
    is_locked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    __table_args__ = (
        UniqueConstraint("student_id", "course_id", "date", "period", name="uq_attendance_day_period"),
        Index("ix_attendance_student_course", "student_id", "course_id"),
    )


class AttendanceAuditLog(Base):
    __tablename__ = "attendance_audit_logs"
    log_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    attendance_id: Mapped[int] = mapped_column(Integer, ForeignKey("attendance.attendance_id"), nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(Integer, ForeignKey("students.student_id"), nullable=False)
    course_id: Mapped[int] = mapped_column(Integer, ForeignKey("courses.course_id"), nullable=False)
    old_status: Mapped[str] = mapped_column(String(20), nullable=False)
    new_status: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str] = mapped_column(String(240), nullable=False)
    editor_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False)
    editor_name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class Mark(Base):
    __tablename__ = "marks"
    mark_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(Integer, ForeignKey("students.student_id"), nullable=False)
    course_id: Mapped[int] = mapped_column(Integer, ForeignKey("courses.course_id"), nullable=False)
    assessment_name: Mapped[str] = mapped_column(String(80), nullable=False)
    max_marks: Mapped[float] = mapped_column(Float, nullable=False)
    marks_obtained: Mapped[float | None] = mapped_column(Float)  # None when absent
    is_absent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_locked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    __table_args__ = (
        UniqueConstraint("student_id", "course_id", "assessment_name", name="uq_mark_assessment"),
        Index("ix_marks_student_course", "student_id", "course_id"),
    )


class MarksAuditLog(Base):
    __tablename__ = "marks_audit_logs"
    log_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mark_id: Mapped[int] = mapped_column(Integer, ForeignKey("marks.mark_id"), nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(Integer, ForeignKey("students.student_id"), nullable=False)
    course_id: Mapped[int] = mapped_column(Integer, ForeignKey("courses.course_id"), nullable=False)
    assessment_name: Mapped[str] = mapped_column(String(80), nullable=False)
    old_marks: Mapped[float | None] = mapped_column(Float)
    new_marks: Mapped[float | None] = mapped_column(Float)
    original_marks: Mapped[float | None] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(String(240), nullable=False)
    editor_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False)
    editor_name: Mapped[str] = mapped_column(String(100), nullable=False)
    approved_by_name: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class CorrectionRequest(Base):
    __tablename__ = "correction_requests"
    request_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mark_id: Mapped[int] = mapped_column(Integer, ForeignKey("marks.mark_id"), nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(Integer, ForeignKey("students.student_id"), nullable=False)
    course_id: Mapped[int] = mapped_column(Integer, ForeignKey("courses.course_id"), nullable=False)
    assessment_name: Mapped[str] = mapped_column(String(80), nullable=False)
    current_marks: Mapped[float | None] = mapped_column(Float)
    requested_marks: Mapped[float] = mapped_column(Float, nullable=False)
    reason: Mapped[str] = mapped_column(String(240), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="Pending", nullable=False)  # Pending | Approved | Rejected
    requested_by_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False)
    requested_by_name: Mapped[str] = mapped_column(String(100), nullable=False)
    reviewed_by_name: Mapped[str | None] = mapped_column(String(100))
    review_note: Mapped[str | None] = mapped_column(String(240))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)


class Advisory(Base):
    __tablename__ = "advisories"
    advisory_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(Integer, ForeignKey("students.student_id"), nullable=False)
    course_id: Mapped[int] = mapped_column(Integer, ForeignKey("courses.course_id"), nullable=False)
    issue_type: Mapped[str] = mapped_column(String(30), nullable=False)
    risk_level: Mapped[str] = mapped_column(String(20), default="Yellow", nullable=False)
    why_flagged: Mapped[str | None] = mapped_column(Text)
    possible_impact: Mapped[str | None] = mapped_column(Text)
    recommended_actions: Mapped[str | None] = mapped_column(Text)
    ai_draft: Mapped[str] = mapped_column(Text, nullable=False)
    final_message: Mapped[str | None] = mapped_column(Text)  # filled only on approval
    faculty_approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    generated_by: Mapped[str | None] = mapped_column(String(100))
    edited_by: Mapped[str | None] = mapped_column(String(100))
    approved_by: Mapped[str | None] = mapped_column(String(100))
    assigned_action: Mapped[str | None] = mapped_column(String(240))
    follow_up_completed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)


class Intervention(Base):
    __tablename__ = "interventions"
    intervention_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    advisory_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("advisories.advisory_id"))
    student_id: Mapped[int] = mapped_column(Integer, ForeignKey("students.student_id"), nullable=False, index=True)
    course_id: Mapped[int] = mapped_column(Integer, ForeignKey("courses.course_id"), nullable=False, index=True)
    issue: Mapped[str] = mapped_column(String(240), nullable=False)
    risk_level: Mapped[str] = mapped_column(String(20), nullable=False)
    action: Mapped[str] = mapped_column(String(240), nullable=False)
    assigned_to: Mapped[str] = mapped_column(String(100), nullable=False)
    due_date: Mapped[dt_date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="Pending", nullable=False)  # Pending | In Progress | Completed
    follow_up_date: Mapped[dt_date | None] = mapped_column(Date)
    outcome: Mapped[str | None] = mapped_column(String(60), default="Pending")  # Pending | Attendance improved | No improvement | Escalated
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class WhatsAppMessage(Base):
    __tablename__ = "whatsapp_messages"
    message_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(Integer, ForeignKey("students.student_id"), nullable=False, index=True)
    course_id: Mapped[int] = mapped_column(Integer, ForeignKey("courses.course_id"), nullable=False, index=True)
    parent_phone: Mapped[str | None] = mapped_column(String(30), default="+91-0000000000")
    parent_opt_in: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    template_name: Mapped[str] = mapped_column(String(60), default="attendance_alert_v1", nullable=False)
    message_text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="Draft", nullable=False)  # Draft | Approved | Sent | Delivered | Failed
    drafted_by: Mapped[str] = mapped_column(String(100), nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)


class PasswordResetRequest(Base):
    __tablename__ = "password_reset_requests"
    request_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    reason: Mapped[str | None] = mapped_column(String(240))
    status: Mapped[str] = mapped_column(String(20), default="Pending", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


# ─── Phase 1–4 Domain Architecture Tables ─────────────────────────────────────

class CourseOffering(Base):
    __tablename__ = "course_offerings"
    offering_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    course_id: Mapped[int] = mapped_column(Integer, ForeignKey("courses.course_id"), nullable=False, index=True)
    department: Mapped[str] = mapped_column(String(60), default="AI & ML", nullable=False)
    term: Mapped[str] = mapped_column(String(40), default="2026-2027 Odd", nullable=False)
    section: Mapped[str] = mapped_column(String(10), default="III B", nullable=False)
    faculty_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False, index=True)
    policy_version: Mapped[str] = mapped_column(String(30), default="v1.0", nullable=False)
    lab_attendance_rule: Mapped[str] = mapped_column(String(20), default="single_session", nullable=False)  # single_session | per_period
    __table_args__ = (
        UniqueConstraint("course_id", "term", "section", name="uq_offering_course_term_sec"),
    )


class AccountInvitation(Base):
    __tablename__ = "account_invitations"
    invite_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    role: Mapped[str] = mapped_column(String(20), default="student", nullable=False)
    usn: Mapped[str | None] = mapped_column(String(30))
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_by: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.user_id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class EnrollmentRequest(Base):
    __tablename__ = "enrollment_requests"
    request_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    offering_id: Mapped[int] = mapped_column(Integer, ForeignKey("course_offerings.offering_id"), nullable=False, index=True)
    usn: Mapped[str] = mapped_column(String(30), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(String(120), nullable=False)
    requested_by_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="Pending", nullable=False)  # Pending | Approved | Rejected
    reviewed_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.user_id"))
    review_note: Mapped[str | None] = mapped_column(String(240))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)


class PolicySetting(Base):
    __tablename__ = "policy_settings"
    policy_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    department: Mapped[str] = mapped_column(String(60), default="AI & ML", nullable=False)
    version: Mapped[str] = mapped_column(String(30), nullable=False)
    source_doc: Mapped[str] = mapped_column(String(160), default="Department Academic Ordinance", nullable=False)
    effective_date: Mapped[dt_date] = mapped_column(Date, nullable=False)
    min_attendance_pct: Mapped[float] = mapped_column(Float, default=75.0, nullable=False)
    advisory_upto: Mapped[float] = mapped_column(Float, default=85.0, nullable=False)
    cie_cutoff_pct: Mapped[float] = mapped_column(Float, default=40.0, nullable=False)
    drop_points: Mapped[float] = mapped_column(Float, default=20.0, nullable=False)
    late_weight: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)       # 1.0 or 0.5
    on_duty_counts: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    excused_in_denominator: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    same_day_lock_hour: Mapped[int] = mapped_column(Integer, default=23, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="Effective", nullable=False)  # Draft | Approved | Effective


class AuditEvent(Base):
    __tablename__ = "audit_events"
    event_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(20), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(50), nullable=False)
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(String(240))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class TimetableSlot(Base):
    __tablename__ = "timetable_slots"
    slot_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    offering_id: Mapped[int] = mapped_column(Integer, ForeignKey("course_offerings.offering_id"), nullable=False, index=True)
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)       # 0=Mon..6=Sun
    period_start: Mapped[int] = mapped_column(Integer, nullable=False)  # 1..8
    period_end: Mapped[int] = mapped_column(Integer, nullable=False)    # 1..8
    room: Mapped[str | None] = mapped_column(String(60), default="LH-3 APG-BLOCK 2nd Floor")
    default_faculty_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False)
    is_lab: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    batch: Mapped[str | None] = mapped_column(String(16), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)


class ScheduleOverride(Base):
    __tablename__ = "schedule_overrides"
    override_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slot_id: Mapped[int] = mapped_column(Integer, ForeignKey("timetable_slots.slot_id"), nullable=False)
    date: Mapped[dt_date] = mapped_column(Date, nullable=False, index=True)
    actual_period: Mapped[int] = mapped_column(Integer, nullable=False)
    actual_offering_id: Mapped[int] = mapped_column(Integer, ForeignKey("course_offerings.offering_id"), nullable=False)
    actual_faculty_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False)
    reason: Mapped[str] = mapped_column(String(240), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="Active", nullable=False)  # Proposed | Accepted | Active | Completed
    approved_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.user_id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class ClassSession(Base):
    __tablename__ = "class_sessions"
    session_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    offering_id: Mapped[int] = mapped_column(Integer, ForeignKey("course_offerings.offering_id"), nullable=False, index=True)
    date: Mapped[dt_date] = mapped_column(Date, nullable=False, index=True)
    period_start: Mapped[int] = mapped_column(Integer, nullable=False)
    period_end: Mapped[int] = mapped_column(Integer, nullable=False)
    actual_faculty_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False)
    is_lab: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="Open", nullable=False)  # Scheduled | Open | Draft | Committed | Locked | Cancelled
    policy_version: Mapped[str] = mapped_column(String(30), default="v1.0", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class AttendanceImport(Base):
    __tablename__ = "attendance_imports"
    preview_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[int] = mapped_column(Integer, ForeignKey("class_sessions.session_id"), nullable=False)
    actor_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False)  # csv | xlsx | txt | ocr
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    parser_version: Mapped[str] = mapped_column(String(40), nullable=False)
    detected_mode: Mapped[str] = mapped_column(String(30), nullable=False)  # full-roster | absent-list | present-list | conflict
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    can_commit: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime)


class DelegatedEditPermission(Base):
    __tablename__ = "delegated_edit_permissions"
    delegation_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    faculty_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False, index=True)
    offering_id: Mapped[int] = mapped_column(Integer, ForeignKey("course_offerings.offering_id"), nullable=False)
    session_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("class_sessions.session_id"))
    date_from: Mapped[dt_date] = mapped_column(Date, nullable=False)
    date_to: Mapped[dt_date] = mapped_column(Date, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    reason: Mapped[str] = mapped_column(String(240), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="Granted", nullable=False)  # Granted | Used | Expired | Revoked
    granted_by_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class AttendanceCorrectionRequest(Base):
    __tablename__ = "attendance_correction_requests"
    request_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    attendance_id: Mapped[int] = mapped_column(Integer, ForeignKey("attendance.attendance_id"), nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(Integer, ForeignKey("students.student_id"), nullable=False)
    course_id: Mapped[int] = mapped_column(Integer, ForeignKey("courses.course_id"), nullable=False)
    current_status: Mapped[str] = mapped_column(String(20), nullable=False)
    requested_status: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str] = mapped_column(String(240), nullable=False)
    evidence_path: Mapped[str | None] = mapped_column(String(240))
    status: Mapped[str] = mapped_column(String(20), default="Submitted", nullable=False)  # Submitted | Under review | Approved | Rejected | Withdrawn
    requested_by_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False)
    reviewed_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.user_id"))
    review_note: Mapped[str | None] = mapped_column(String(240))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)


class Assessment(Base):
    __tablename__ = "assessments"
    assessment_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    offering_id: Mapped[int] = mapped_column(Integer, ForeignKey("course_offerings.offering_id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(80), nullable=False)
    date: Mapped[dt_date] = mapped_column(Date, nullable=False)
    assessment_type: Mapped[str] = mapped_column(String(30), default="CIE", nullable=False)
    max_marks: Mapped[float] = mapped_column(Float, nullable=False)
    weight: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    is_published: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class MarkRecord(Base):
    __tablename__ = "mark_records"
    record_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assessment_id: Mapped[int] = mapped_column(Integer, ForeignKey("assessments.assessment_id"), nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(Integer, ForeignKey("students.student_id"), nullable=False)
    score: Mapped[float | None] = mapped_column(Float)  # None when Absent, Not Submitted, or Exempt (never silent 0!)
    status: Mapped[str] = mapped_column(String(20), default="Scored", nullable=False)  # Scored | Absent | Not Submitted | Exempt | Zero
    __table_args__ = (
        UniqueConstraint("assessment_id", "student_id", name="uq_mark_record_assessment_student"),
    )


class CourseResource(Base):
    __tablename__ = "course_resources"
    resource_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    offering_id: Mapped[int] = mapped_column(Integer, ForeignKey("course_offerings.offering_id"), nullable=False, index=True)
    semester: Mapped[int] = mapped_column(Integer, nullable=False)
    subject_code: Mapped[str] = mapped_column(String(30), nullable=False)
    exam_year: Mapped[int | None] = mapped_column(Integer)  # Required for question papers
    resource_type: Mapped[str] = mapped_column(String(30), nullable=False)  # notes | slides | question_paper | syllabus
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    file_path: Mapped[str] = mapped_column(String(260), nullable=False)
    version: Mapped[str] = mapped_column(String(20), default="v1", nullable=False)
    is_published: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    uploaded_by_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class AbsenceExplanation(Base):
    __tablename__ = "absence_explanations"
    explanation_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(Integer, ForeignKey("class_sessions.session_id"), nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(Integer, ForeignKey("students.student_id"), nullable=False)
    reason: Mapped[str] = mapped_column(String(240), nullable=False)
    proof_file_path: Mapped[str | None] = mapped_column(String(260))
    status: Mapped[str] = mapped_column(String(20), default="Submitted", nullable=False)  # Submitted | Reviewed | Accepted | Declined
    reviewer_note: Mapped[str | None] = mapped_column(String(240))
    reviewed_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.user_id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class Complaint(Base):
    __tablename__ = "complaints"
    complaint_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    reference_code: Mapped[str] = mapped_column(String(24), unique=True, nullable=False)
    student_user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(40), nullable=False)  # studies | timetable | facilities | classroom | other
    severity: Mapped[str] = mapped_column(String(20), default="Normal", nullable=False)
    against_faculty_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.user_id"))
    escalated_to: Mapped[str] = mapped_column(String(40), default="HOD", nullable=False)  # HOD | Principal
    description: Mapped[str] = mapped_column(Text, nullable=False)
    attachment_path: Mapped[str | None] = mapped_column(String(260))
    status: Mapped[str] = mapped_column(String(20), default="Open", nullable=False)  # Open | In Review | Resolved
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class ComplaintReply(Base):
    __tablename__ = "complaint_replies"
    reply_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    complaint_id: Mapped[int] = mapped_column(Integer, ForeignKey("complaints.complaint_id"), nullable=False, index=True)
    sender_user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False)
    sender_role: Mapped[str] = mapped_column(String(20), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class GuardianLink(Base):
    __tablename__ = "guardian_links"
    link_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(Integer, ForeignKey("students.student_id"), nullable=False, index=True)
    guardian_name: Mapped[str] = mapped_column(String(100), nullable=False)
    relationship_type: Mapped[str] = mapped_column(String(40), default="Parent", nullable=False)
    phone: Mapped[str] = mapped_column(String(30), nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    opt_in: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    opt_in_source: Mapped[str | None] = mapped_column(String(80))
    digest_mode: Mapped[str] = mapped_column(String(30), default="eod_digest", nullable=False)  # eod_digest | threshold | per_period
    allow_marks: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    quiet_hours_start: Mapped[int] = mapped_column(Integer, default=21, nullable=False)
    quiet_hours_end: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)


class MessageCampaign(Base):
    __tablename__ = "message_campaigns"
    campaign_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sender_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False)
    channel: Mapped[str] = mapped_column(String(20), nullable=False)  # in_app | whatsapp | click_to_chat
    purpose: Mapped[str] = mapped_column(String(40), nullable=False)  # attendance | marks | resource | general
    template_name: Mapped[str] = mapped_column(String(60), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="Draft", nullable=False)  # Draft | Approved | Sent
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class MessageDelivery(Base):
    __tablename__ = "message_deliveries"
    delivery_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    campaign_id: Mapped[int] = mapped_column(Integer, ForeignKey("message_campaigns.campaign_id"), nullable=False, index=True)
    recipient_type: Mapped[str] = mapped_column(String(20), nullable=False)  # student | guardian
    recipient_id: Mapped[int] = mapped_column(Integer, nullable=False)
    recipient_label: Mapped[str] = mapped_column(String(120), nullable=False)
    rendered_text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="queued", nullable=False)  # queued | sent | delivered | failed | unknown | skipped
    skip_reason: Mapped[str | None] = mapped_column(String(160))
    provider_message_id: Mapped[str | None] = mapped_column(String(120))
    idempotency_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class MarksImport(Base):
    __tablename__ = "marks_imports"
    preview_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    assessment_id: Mapped[int] = mapped_column(Integer, ForeignKey("assessments.assessment_id"), nullable=False, index=True)
    actor_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    can_commit: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime)


# ─── Student Credentials (PoC) Tables ────────────────────────────────────────

class StudentCredentialFolder(Base):
    __tablename__ = "student_credential_folders"
    folder_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    usn: Mapped[str] = mapped_column(String(30), unique=True, nullable=False, index=True)
    roll_number: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    display_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    student_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("students.student_id", ondelete="SET NULL"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    credentials: Mapped[list["StudentCredential"]] = relationship("StudentCredential", back_populates="folder", cascade="all, delete-orphan")


class StudentCredential(Base):
    __tablename__ = "student_credentials"
    credential_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    folder_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("student_credential_folders.folder_id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    usn: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    student_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("students.student_id", ondelete="SET NULL"), nullable=True, index=True)
    category: Mapped[str] = mapped_column(String(20), nullable=False, index=True)  # aadhaar | photos | documents
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    file_type: Mapped[str] = mapped_column(String(120), nullable=False)
    file_ext: Mapped[str] = mapped_column(String(20), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    uploaded_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    uploaded_by_name: Mapped[str] = mapped_column(String(100), nullable=False)
    uploaded_by_role: Mapped[str] = mapped_column(String(20), nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    updated_by_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    updated_by_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    folder: Mapped["StudentCredentialFolder | None"] = relationship("StudentCredentialFolder", back_populates="credentials")
    __table_args__ = (
        Index("ix_student_credentials_usn_category", "usn", "category"),
    )


class AssistantAttendancePreview(Base):
    """Server-side, user-bound, single-use preview before committing assistant attendance."""

    __tablename__ = "assistant_attendance_previews"
    preview_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_by_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.user_id"), nullable=False, index=True)
    course_id: Mapped[int] = mapped_column(Integer, ForeignKey("courses.course_id"), nullable=False, index=True)
    section: Mapped[str | None] = mapped_column(String(20), nullable=True)
    attendance_date: Mapped[dt_date] = mapped_column(Date, nullable=False)
    period: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    present_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    absent_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
