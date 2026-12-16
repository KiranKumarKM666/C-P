from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    Column,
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
from sqlalchemy.orm import relationship

from .database import Base


class User(Base):
    __tablename__ = "users"
    user_id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    email = Column(String(120), unique=True, nullable=False, index=True)
    password_hash = Column(String(200), nullable=False)
    role = Column(String(20), nullable=False)  # faculty | admin | student
    courses = relationship("Course", back_populates="faculty")


class Course(Base):
    __tablename__ = "courses"
    course_id = Column(Integer, primary_key=True)
    course_name = Column(String(150), nullable=False)
    course_code = Column(String(30), unique=True, nullable=False)
    semester = Column(Integer, nullable=False)
    faculty_id = Column(Integer, ForeignKey("users.user_id"), nullable=False, index=True)
    faculty = relationship("User", back_populates="courses")
    students = relationship("Student", back_populates="course")


class Student(Base):
    __tablename__ = "students"
    student_id = Column(Integer, primary_key=True)
    usn = Column(String(30), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    email = Column(String(120))
    course_id = Column(Integer, ForeignKey("courses.course_id"), nullable=False, index=True)
    course = relationship("Course", back_populates="students")
    __table_args__ = (
        UniqueConstraint("usn", "course_id", name="uq_student_usn_course"),
    )


class Attendance(Base):
    __tablename__ = "attendance"
    attendance_id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("students.student_id"), nullable=False)
    course_id = Column(Integer, ForeignKey("courses.course_id"), nullable=False)
    date = Column(Date, nullable=False)
    period = Column(Integer, default=1, nullable=False)
    status = Column(String(20), nullable=False)  # Present | Absent | Late | On Duty
    reason = Column(String(240))
    is_locked = Column(Boolean, default=False, nullable=False)
    __table_args__ = (
        UniqueConstraint("student_id", "course_id", "date", "period", name="uq_attendance_day_period"),
        Index("ix_attendance_student_course", "student_id", "course_id"),
    )


class AttendanceAuditLog(Base):
    __tablename__ = "attendance_audit_logs"
    log_id = Column(Integer, primary_key=True)
    attendance_id = Column(Integer, ForeignKey("attendance.attendance_id"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("students.student_id"), nullable=False)
    course_id = Column(Integer, ForeignKey("courses.course_id"), nullable=False)
    old_status = Column(String(20), nullable=False)
    new_status = Column(String(20), nullable=False)
    reason = Column(String(240), nullable=False)
    editor_id = Column(Integer, ForeignKey("users.user_id"), nullable=False)
    editor_name = Column(String(100), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class Mark(Base):
    __tablename__ = "marks"
    mark_id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("students.student_id"), nullable=False)
    course_id = Column(Integer, ForeignKey("courses.course_id"), nullable=False)
    assessment_name = Column(String(80), nullable=False)
    max_marks = Column(Float, nullable=False)
    marks_obtained = Column(Float)            # None when absent
    is_absent = Column(Boolean, default=False, nullable=False)
    is_locked = Column(Boolean, default=False, nullable=False)
    __table_args__ = (
        UniqueConstraint("student_id", "course_id", "assessment_name", name="uq_mark_assessment"),
        Index("ix_marks_student_course", "student_id", "course_id"),
    )


class MarksAuditLog(Base):
    __tablename__ = "marks_audit_logs"
    log_id = Column(Integer, primary_key=True)
    mark_id = Column(Integer, ForeignKey("marks.mark_id"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("students.student_id"), nullable=False)
    course_id = Column(Integer, ForeignKey("courses.course_id"), nullable=False)
    assessment_name = Column(String(80), nullable=False)
    old_marks = Column(Float)
    new_marks = Column(Float)
    original_marks = Column(Float)
    reason = Column(String(240), nullable=False)
    editor_id = Column(Integer, ForeignKey("users.user_id"), nullable=False)
    editor_name = Column(String(100), nullable=False)
    approved_by_name = Column(String(100))
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class CorrectionRequest(Base):
    __tablename__ = "correction_requests"
    request_id = Column(Integer, primary_key=True)
    mark_id = Column(Integer, ForeignKey("marks.mark_id"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("students.student_id"), nullable=False)
    course_id = Column(Integer, ForeignKey("courses.course_id"), nullable=False)
    assessment_name = Column(String(80), nullable=False)
    current_marks = Column(Float)
    requested_marks = Column(Float, nullable=False)
    reason = Column(String(240), nullable=False)
    status = Column(String(20), default="Pending", nullable=False)  # Pending | Approved | Rejected
    requested_by_id = Column(Integer, ForeignKey("users.user_id"), nullable=False)
    requested_by_name = Column(String(100), nullable=False)
    reviewed_by_name = Column(String(100))
    review_note = Column(String(240))
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))
    reviewed_at = Column(DateTime)


class Advisory(Base):
    __tablename__ = "advisories"
    advisory_id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("students.student_id"), nullable=False)
    course_id = Column(Integer, ForeignKey("courses.course_id"), nullable=False)
    issue_type = Column(String(30), nullable=False)
    risk_level = Column(String(20), default="Yellow", nullable=False)
    why_flagged = Column(Text)
    possible_impact = Column(Text)
    recommended_actions = Column(Text)
    ai_draft = Column(Text, nullable=False)
    final_message = Column(Text)              # filled only on approval
    faculty_approved = Column(Boolean, default=False, nullable=False)
    generated_by = Column(String(100))
    edited_by = Column(String(100))
    approved_by = Column(String(100))
    assigned_action = Column(String(240))
    follow_up_completed = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))
    approved_at = Column(DateTime)


class Intervention(Base):
    __tablename__ = "interventions"
    intervention_id = Column(Integer, primary_key=True)
    advisory_id = Column(Integer, ForeignKey("advisories.advisory_id"))
    student_id = Column(Integer, ForeignKey("students.student_id"), nullable=False, index=True)
    course_id = Column(Integer, ForeignKey("courses.course_id"), nullable=False, index=True)
    issue = Column(String(240), nullable=False)
    risk_level = Column(String(20), nullable=False)
    action = Column(String(240), nullable=False)
    assigned_to = Column(String(100), nullable=False)
    due_date = Column(Date)
    status = Column(String(20), default="Pending", nullable=False)  # Pending | In Progress | Completed
    follow_up_date = Column(Date)
    outcome = Column(String(60), default="Pending")  # Pending | Attendance improved | No improvement | Escalated
    notes = Column(Text)
    created_by = Column(String(100), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))
    updated_at = Column(DateTime, default=lambda: datetime.now(UTC))


class WhatsAppMessage(Base):
    __tablename__ = "whatsapp_messages"
    message_id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("students.student_id"), nullable=False, index=True)
    course_id = Column(Integer, ForeignKey("courses.course_id"), nullable=False, index=True)
    parent_phone = Column(String(30), default="+91-0000000000")
    parent_opt_in = Column(Boolean, default=True, nullable=False)
    template_name = Column(String(60), default="attendance_alert_v1", nullable=False)
    message_text = Column(Text, nullable=False)
    status = Column(String(20), default="Draft", nullable=False)  # Draft | Approved | Sent | Delivered | Failed
    drafted_by = Column(String(100), nullable=False)
    approved_by = Column(String(100))
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))
    sent_at = Column(DateTime)


class PasswordResetRequest(Base):
    __tablename__ = "password_reset_requests"
    request_id = Column(Integer, primary_key=True)
    email = Column(String(120), nullable=False, index=True)
    reason = Column(String(240))
    status = Column(String(20), default="Pending", nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


# ─── Phase 1–4 Domain Architecture Tables ─────────────────────────────────────

class CourseOffering(Base):
    __tablename__ = "course_offerings"
    offering_id = Column(Integer, primary_key=True)
    course_id = Column(Integer, ForeignKey("courses.course_id"), nullable=False, index=True)
    department = Column(String(60), default="CSE", nullable=False)
    term = Column(String(40), default="2026-Odd", nullable=False)
    section = Column(String(10), default="A", nullable=False)
    faculty_id = Column(Integer, ForeignKey("users.user_id"), nullable=False, index=True)
    policy_version = Column(String(30), default="v1.0", nullable=False)
    lab_attendance_rule = Column(String(20), default="single_session", nullable=False)  # single_session | per_period
    __table_args__ = (
        UniqueConstraint("course_id", "term", "section", name="uq_offering_course_term_sec"),
    )


class AccountInvitation(Base):
    __tablename__ = "account_invitations"
    invite_id = Column(Integer, primary_key=True)
    email = Column(String(120), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    role = Column(String(20), default="student", nullable=False)
    usn = Column(String(30))
    token_hash = Column(String(128), unique=True, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime)
    created_by = Column(Integer, ForeignKey("users.user_id"))
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class EnrollmentRequest(Base):
    __tablename__ = "enrollment_requests"
    request_id = Column(Integer, primary_key=True)
    offering_id = Column(Integer, ForeignKey("course_offerings.offering_id"), nullable=False, index=True)
    usn = Column(String(30), nullable=False)
    name = Column(String(100), nullable=False)
    email = Column(String(120), nullable=False)
    requested_by_id = Column(Integer, ForeignKey("users.user_id"), nullable=False)
    status = Column(String(20), default="Pending", nullable=False)  # Pending | Approved | Rejected
    reviewed_by_id = Column(Integer, ForeignKey("users.user_id"))
    review_note = Column(String(240))
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))
    reviewed_at = Column(DateTime)


class PolicySetting(Base):
    __tablename__ = "policy_settings"
    policy_id = Column(Integer, primary_key=True)
    department = Column(String(60), default="CSE", nullable=False)
    version = Column(String(30), nullable=False)
    source_doc = Column(String(160), default="Department Academic Ordinance", nullable=False)
    effective_date = Column(Date, nullable=False)
    min_attendance_pct = Column(Float, default=75.0, nullable=False)
    cie_cutoff_pct = Column(Float, default=40.0, nullable=False)
    late_weight = Column(Float, default=1.0, nullable=False)       # 1.0 or 0.5
    on_duty_counts = Column(Boolean, default=True, nullable=False)
    excused_in_denominator = Column(Boolean, default=False, nullable=False)
    same_day_lock_hour = Column(Integer, default=23, nullable=False)
    status = Column(String(20), default="Effective", nullable=False)  # Draft | Approved | Effective


class AuditEvent(Base):
    __tablename__ = "audit_events"
    event_id = Column(Integer, primary_key=True)
    actor_id = Column(Integer, ForeignKey("users.user_id"), nullable=False)
    actor_role = Column(String(20), nullable=False)
    action = Column(String(80), nullable=False)
    entity_type = Column(String(50), nullable=False)
    entity_id = Column(String(50), nullable=False)
    old_value = Column(Text)
    new_value = Column(Text)
    reason = Column(String(240))
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class TimetableSlot(Base):
    __tablename__ = "timetable_slots"
    slot_id = Column(Integer, primary_key=True)
    offering_id = Column(Integer, ForeignKey("course_offerings.offering_id"), nullable=False, index=True)
    weekday = Column(Integer, nullable=False)       # 0=Mon..6=Sun
    period_start = Column(Integer, nullable=False)  # 1..8
    period_end = Column(Integer, nullable=False)    # 1..8
    room = Column(String(40), default="LH-101")
    default_faculty_id = Column(Integer, ForeignKey("users.user_id"), nullable=False)
    is_lab = Column(Boolean, default=False, nullable=False)


class ScheduleOverride(Base):
    __tablename__ = "schedule_overrides"
    override_id = Column(Integer, primary_key=True)
    slot_id = Column(Integer, ForeignKey("timetable_slots.slot_id"), nullable=False)
    date = Column(Date, nullable=False, index=True)
    actual_period = Column(Integer, nullable=False)
    actual_offering_id = Column(Integer, ForeignKey("course_offerings.offering_id"), nullable=False)
    actual_faculty_id = Column(Integer, ForeignKey("users.user_id"), nullable=False)
    reason = Column(String(240), nullable=False)
    status = Column(String(20), default="Active", nullable=False)  # Proposed | Accepted | Active | Completed
    approved_by_id = Column(Integer, ForeignKey("users.user_id"))
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class ClassSession(Base):
    __tablename__ = "class_sessions"
    session_id = Column(Integer, primary_key=True)
    offering_id = Column(Integer, ForeignKey("course_offerings.offering_id"), nullable=False, index=True)
    date = Column(Date, nullable=False, index=True)
    period_start = Column(Integer, nullable=False)
    period_end = Column(Integer, nullable=False)
    actual_faculty_id = Column(Integer, ForeignKey("users.user_id"), nullable=False)
    is_lab = Column(Boolean, default=False, nullable=False)
    status = Column(String(20), default="Open", nullable=False)  # Scheduled | Open | Draft | Committed | Locked | Cancelled
    policy_version = Column(String(30), default="v1.0", nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class AttendanceImport(Base):
    __tablename__ = "attendance_imports"
    preview_id = Column(String(36), primary_key=True)
    session_id = Column(Integer, ForeignKey("class_sessions.session_id"), nullable=False)
    actor_id = Column(Integer, ForeignKey("users.user_id"), nullable=False)
    source_type = Column(String(20), nullable=False)  # csv | xlsx | txt | ocr
    file_hash = Column(String(64), nullable=False)
    parser_version = Column(String(40), nullable=False)
    detected_mode = Column(String(30), nullable=False)  # full-roster | absent-list | present-list | conflict
    payload_json = Column(Text, nullable=False)
    can_commit = Column(Boolean, default=False, nullable=False)
    idempotency_key = Column(String(64), unique=True)
    expires_at = Column(DateTime, nullable=False)
    committed_at = Column(DateTime)


class DelegatedEditPermission(Base):
    __tablename__ = "delegated_edit_permissions"
    delegation_id = Column(Integer, primary_key=True)
    faculty_id = Column(Integer, ForeignKey("users.user_id"), nullable=False, index=True)
    offering_id = Column(Integer, ForeignKey("course_offerings.offering_id"), nullable=False)
    session_id = Column(Integer, ForeignKey("class_sessions.session_id"))
    date_from = Column(Date, nullable=False)
    date_to = Column(Date, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    reason = Column(String(240), nullable=False)
    status = Column(String(20), default="Granted", nullable=False)  # Granted | Used | Expired | Revoked
    granted_by_id = Column(Integer, ForeignKey("users.user_id"), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class AttendanceCorrectionRequest(Base):
    __tablename__ = "attendance_correction_requests"
    request_id = Column(Integer, primary_key=True)
    attendance_id = Column(Integer, ForeignKey("attendance.attendance_id"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("students.student_id"), nullable=False)
    course_id = Column(Integer, ForeignKey("courses.course_id"), nullable=False)
    current_status = Column(String(20), nullable=False)
    requested_status = Column(String(20), nullable=False)
    reason = Column(String(240), nullable=False)
    evidence_path = Column(String(240))
    status = Column(String(20), default="Submitted", nullable=False)  # Submitted | Under review | Approved | Rejected | Withdrawn
    requested_by_id = Column(Integer, ForeignKey("users.user_id"), nullable=False)
    reviewed_by_id = Column(Integer, ForeignKey("users.user_id"))
    review_note = Column(String(240))
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))
    reviewed_at = Column(DateTime)


class Assessment(Base):
    __tablename__ = "assessments"
    assessment_id = Column(Integer, primary_key=True)
    offering_id = Column(Integer, ForeignKey("course_offerings.offering_id"), nullable=False, index=True)
    title = Column(String(80), nullable=False)
    date = Column(Date, nullable=False)
    assessment_type = Column(String(30), default="CIE", nullable=False)
    max_marks = Column(Float, nullable=False)
    weight = Column(Float, default=1.0, nullable=False)
    is_published = Column(Boolean, default=False, nullable=False)


class MarkRecord(Base):
    __tablename__ = "mark_records"
    record_id = Column(Integer, primary_key=True)
    assessment_id = Column(Integer, ForeignKey("assessments.assessment_id"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("students.student_id"), nullable=False)
    score = Column(Float)  # None when Absent, Not Submitted, or Exempt (never silent 0!)
    status = Column(String(20), default="Scored", nullable=False)  # Scored | Absent | Not Submitted | Exempt | Zero
    __table_args__ = (
        UniqueConstraint("assessment_id", "student_id", name="uq_mark_record_assessment_student"),
    )


class CourseResource(Base):
    __tablename__ = "course_resources"
    resource_id = Column(Integer, primary_key=True)
    offering_id = Column(Integer, ForeignKey("course_offerings.offering_id"), nullable=False, index=True)
    semester = Column(Integer, nullable=False)
    subject_code = Column(String(30), nullable=False)
    exam_year = Column(Integer)  # Required for question papers
    resource_type = Column(String(30), nullable=False)  # notes | slides | question_paper | syllabus
    title = Column(String(160), nullable=False)
    file_path = Column(String(260), nullable=False)
    version = Column(String(20), default="v1", nullable=False)
    is_published = Column(Boolean, default=True, nullable=False)
    uploaded_by_id = Column(Integer, ForeignKey("users.user_id"), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class AbsenceExplanation(Base):
    __tablename__ = "absence_explanations"
    explanation_id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("class_sessions.session_id"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("students.student_id"), nullable=False)
    reason = Column(String(240), nullable=False)
    proof_file_path = Column(String(260))
    status = Column(String(20), default="Submitted", nullable=False)  # Submitted | Reviewed | Accepted | Declined
    reviewer_note = Column(String(240))
    reviewed_by_id = Column(Integer, ForeignKey("users.user_id"))
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class Complaint(Base):
    __tablename__ = "complaints"
    complaint_id = Column(Integer, primary_key=True)
    reference_code = Column(String(24), unique=True, nullable=False)
    student_user_id = Column(Integer, ForeignKey("users.user_id"), nullable=False, index=True)
    category = Column(String(40), nullable=False)  # studies | timetable | facilities | classroom | other
    severity = Column(String(20), default="Normal", nullable=False)
    against_faculty_id = Column(Integer, ForeignKey("users.user_id"))
    escalated_to = Column(String(40), default="HOD", nullable=False)  # HOD | Principal
    description = Column(Text, nullable=False)
    attachment_path = Column(String(260))
    status = Column(String(20), default="Open", nullable=False)  # Open | In Review | Resolved
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class ComplaintReply(Base):
    __tablename__ = "complaint_replies"
    reply_id = Column(Integer, primary_key=True)
    complaint_id = Column(Integer, ForeignKey("complaints.complaint_id"), nullable=False, index=True)
    sender_user_id = Column(Integer, ForeignKey("users.user_id"), nullable=False)
    sender_role = Column(String(20), nullable=False)
    body = Column(Text, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class GuardianLink(Base):
    __tablename__ = "guardian_links"
    link_id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("students.student_id"), nullable=False, index=True)
    guardian_name = Column(String(100), nullable=False)
    relationship_type = Column(String(40), default="Parent", nullable=False)
    phone = Column(String(30), nullable=False)
    verified = Column(Boolean, default=False, nullable=False)
    opt_in = Column(Boolean, default=False, nullable=False)
    opt_in_source = Column(String(80))
    digest_mode = Column(String(30), default="eod_digest", nullable=False)  # eod_digest | threshold | per_period
    allow_marks = Column(Boolean, default=False, nullable=False)
    quiet_hours_start = Column(Integer, default=21, nullable=False)
    quiet_hours_end = Column(Integer, default=7, nullable=False)
    revoked_at = Column(DateTime)


class MessageCampaign(Base):
    __tablename__ = "message_campaigns"
    campaign_id = Column(Integer, primary_key=True)
    sender_id = Column(Integer, ForeignKey("users.user_id"), nullable=False)
    channel = Column(String(20), nullable=False)  # in_app | whatsapp | click_to_chat
    purpose = Column(String(40), nullable=False)  # attendance | marks | resource | general
    template_name = Column(String(60), nullable=False)
    status = Column(String(20), default="Draft", nullable=False)  # Draft | Approved | Sent
    created_at = Column(DateTime, default=lambda: datetime.now(UTC))


class MessageDelivery(Base):
    __tablename__ = "message_deliveries"
    delivery_id = Column(Integer, primary_key=True)
    campaign_id = Column(Integer, ForeignKey("message_campaigns.campaign_id"), nullable=False, index=True)
    recipient_type = Column(String(20), nullable=False)  # student | guardian
    recipient_id = Column(Integer, nullable=False)
    recipient_label = Column(String(120), nullable=False)
    rendered_text = Column(Text, nullable=False)
    status = Column(String(20), default="queued", nullable=False)  # queued | sent | delivered | failed | unknown | skipped
    skip_reason = Column(String(160))
    provider_message_id = Column(String(120))
    idempotency_key = Column(String(64), unique=True, nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(UTC))


class MarksImport(Base):
    __tablename__ = "marks_imports"
    preview_id = Column(String(36), primary_key=True)
    assessment_id = Column(Integer, ForeignKey("assessments.assessment_id"), nullable=False, index=True)
    actor_id = Column(Integer, ForeignKey("users.user_id"), nullable=False)
    file_hash = Column(String(64), nullable=False)
    payload_json = Column(Text, nullable=False)
    can_commit = Column(Boolean, default=False, nullable=False)
    idempotency_key = Column(String(64), unique=True)
    expires_at = Column(DateTime, nullable=False)
    committed_at = Column(DateTime)


# ─── Student Credentials (PoC) Tables ────────────────────────────────────────

class StudentCredentialFolder(Base):
    __tablename__ = "student_credential_folders"
    folder_id = Column(Integer, primary_key=True)
    usn = Column(String(30), unique=True, nullable=False, index=True)
    roll_number = Column(String(10), nullable=False, index=True)
    display_name = Column(String(100), nullable=True)
    student_id = Column(Integer, ForeignKey("students.student_id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    credentials = relationship("StudentCredential", back_populates="folder", cascade="all, delete-orphan")


class StudentCredential(Base):
    __tablename__ = "student_credentials"
    credential_id = Column(Integer, primary_key=True)
    folder_id = Column(
        Integer,
        ForeignKey("student_credential_folders.folder_id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    usn = Column(String(30), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("students.student_id", ondelete="SET NULL"), nullable=True, index=True)
    category = Column(String(20), nullable=False, index=True)  # aadhaar | photos | documents
    original_filename = Column(String(255), nullable=False)
    stored_filename = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=False, unique=True)
    file_type = Column(String(120), nullable=False)
    file_ext = Column(String(20), nullable=False)
    file_size = Column(Integer, nullable=False)
    sha256 = Column(String(64), nullable=False)
    label = Column(String(160), nullable=True)
    uploaded_by_id = Column(Integer, ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    uploaded_by_name = Column(String(100), nullable=False)
    uploaded_by_role = Column(String(20), nullable=False)
    uploaded_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    updated_by_id = Column(Integer, ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True)
    updated_by_name = Column(String(100), nullable=True)
    folder = relationship("StudentCredentialFolder", back_populates="credentials")
    __table_args__ = (
        Index("ix_student_credentials_usn_category", "usn", "category"),
    )
