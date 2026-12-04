from datetime import datetime, timezone

from sqlalchemy import (Boolean, Column, Date, DateTime, Float, ForeignKey, Index,
                        Integer, String, Text, UniqueConstraint)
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
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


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
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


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
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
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
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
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
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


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
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    sent_at = Column(DateTime)


class PasswordResetRequest(Base):
    __tablename__ = "password_reset_requests"
    request_id = Column(Integer, primary_key=True)
    email = Column(String(120), nullable=False, index=True)
    reason = Column(String(240))
    status = Column(String(20), default="Pending", nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
