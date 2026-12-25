"""BITM AI & ML Sem III B curriculum migration and dev/test seeding."""
import datetime as dt
import os
import random
import secrets
from collections.abc import Callable
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from .auth import hash_password, verify_password
from .config import (
    ENVIRONMENT,
    SEED_ADMIN_PASSWORD,
    SEED_FACULTY_PASSWORD,
    SEED_STUDENT_PASSWORD,
)
from .database import Base, SessionLocal, engine
from .models import (
    AbsenceExplanation,
    AccountInvitation,
    Advisory,
    Assessment,
    Attendance,
    AttendanceAuditLog,
    AttendanceCorrectionRequest,
    AttendanceImport,
    AuditEvent,
    ClassSession,
    Complaint,
    ComplaintReply,
    CorrectionRequest,
    Course,
    CourseOffering,
    CourseResource,
    DelegatedEditPermission,
    EnrollmentRequest,
    GuardianLink,
    Intervention,
    Mark,
    MarkRecord,
    MarksAuditLog,
    MarksImport,
    MessageCampaign,
    PolicySetting,
    ScheduleOverride,
    Student,
    StudentCredential,
    StudentCredentialFolder,
    TimetableSlot,
    User,
    WhatsAppMessage,
)
from .services.parent_notifications import (
    AttendanceAlertState,
    ParentDelivery,
    ParentRequestReceipt,
)

INSTITUTION = "BALLARI INSTITUTE OF TECHNOLOGY & MANAGEMENT"
DEPARTMENT = "AI & ML"
DEPARTMENT_FULL = "DEPARTMENT OF ARTIFICIAL INTELLIGENCE & MACHINE LEARNING"
ACADEMIC_YEAR = "2026-2027 (ODD SEMESTER)"
TERM = "2026-2027 Odd"
BRANCH = "AI & ML"
SEMESTER = 3
SECTION = "III B"
DEFAULT_ROOM = "LH-3 APG-BLOCK 2nd Floor"
WEF = "2026-09-07"
WEF_DISPLAY = "07.09.2026"
TIMEZONE = "Asia/Kolkata"
ANCHOR_COURSE_CODE = "1BAI305"

PERIOD_DEFINITIONS: list[dict[str, Any]] = [
    {"period_no": 1, "label": "P1", "start_time": "09:00", "end_time": "09:50", "display_time": "09:00 - 09:50"},
    {"period_no": 2, "label": "P2", "start_time": "09:50", "end_time": "10:40", "display_time": "09:50 - 10:40"},
    {"period_no": 3, "label": "P3", "start_time": "10:45", "end_time": "11:35", "display_time": "10:45 - 11:35"},
    {"period_no": 4, "label": "P4", "start_time": "11:35", "end_time": "12:25", "display_time": "11:35 - 12:25"},
    {"period_no": 5, "label": "P5", "start_time": "13:15", "end_time": "14:05", "display_time": "01:15 - 02:05"},
    {"period_no": 6, "label": "P6", "start_time": "14:05", "end_time": "14:55", "display_time": "02:05 - 02:55"},
    {"period_no": 7, "label": "P7", "start_time": "15:00", "end_time": "15:50", "display_time": "03:00 - 03:50"},
    {"period_no": 8, "label": "P8", "start_time": "15:50", "end_time": "16:40", "display_time": "03:50 - 04:40"},
]

PERIOD_BY_NO: dict[int, dict[str, Any]] = {p["period_no"]: p for p in PERIOD_DEFINITIONS}

BREAK_DEFINITIONS: list[dict[str, Any]] = [
    {"key": "break_1", "label": "Short Break", "after_period": 2, "start_time": "10:40", "end_time": "10:45", "display_time": "10:40 - 10:45"},
    {"key": "lunch", "label": "Lunch", "after_period": 4, "start_time": "12:25", "end_time": "13:15", "display_time": "12:25 - 01:15"},
    {"key": "break_2", "label": "Short Break", "after_period": 6, "start_time": "14:55", "end_time": "15:00", "display_time": "02:55 - 03:00"},
]

BITM_SUBJECTS: list[dict[str, Any]] = [
    {
        "course_code": "1BMDA301",
        "display_code": "1BMDA301",
        "course_name": "Mathematics for AI & ML",
        "short_label": "Maths",
        "staff_display": "Ms. Likitha",
        "staff_email": "likitha@bitm.edu",
        "user_name": "Ms. Likitha",
        "category": "Theory",
    },
    {
        "course_code": "1BAI302",
        "display_code": "1BAI302",
        "course_name": "Operating Systems",
        "short_label": "OS",
        "staff_display": "Dr. Mallikarjuna",
        "staff_email": "mallikarjuna@bitm.edu",
        "user_name": "Dr. Mallikarjuna",
        "category": "Theory",
    },
    {
        "course_code": "1BAI303",
        "display_code": "1BAI303",
        "course_name": "Object Oriented Programming with Java",
        "short_label": "Java",
        "staff_display": "Mr. Tukaram",
        "staff_email": "tukaram@bitm.edu",
        "user_name": "Mr. Tukaram",
        "category": "Theory",
    },
    {
        "course_code": "1BAI304",
        "display_code": "1BAI304",
        "course_name": "Digital Design & Computer Organization",
        "short_label": "DCO",
        "staff_display": "Mr. Praveen Kumar C T M",
        "staff_email": "praveen.ctm@bitm.edu",
        "user_name": "Mr. Praveen Kumar C T M",
        "category": "Theory",
    },
    {
        "course_code": "1BAI305",
        "display_code": "1BAI305",
        "course_name": "Data Structures and Applications",
        "short_label": "DSA",
        "staff_display": "Dr. B M Vidyavathi",
        "staff_email": "vidyavathi@bitm.edu",
        "user_name": "Dr. B M Vidyavathi",
        "category": "Theory",
    },
    {
        "course_code": "1BBFE309",
        "display_code": "1BBFE309",
        "course_name": "Biology for Engineers",
        "short_label": "Bio",
        "staff_display": "Ms. Javeriya",
        "staff_email": "javeriya@bitm.edu",
        "user_name": "Ms. Javeriya",
        "category": "Theory",
    },
    {
        "course_code": "1BAI306L",
        "display_code": "1BAI306L",
        "course_name": "Java Lab",
        "short_label": "Java Lab",
        "staff_display": "Mr. Veerendra Swamy / Ms. Trupti Shetty",
        "staff_email": "veerendra@bitm.edu",
        "user_name": "Mr. Veerendra Swamy",
        "category": "Lab",
    },
    {
        "course_code": "1BAI307L",
        "display_code": "1BAI307L",
        "course_name": "DCO Lab",
        "short_label": "DCO Lab",
        "staff_display": "Mr. Hema Sai / Ms. Bhuvaneshwari",
        "staff_email": "hemasai@bitm.edu",
        "user_name": "Mr. Hema Sai",
        "category": "Lab",
    },
    {
        "course_code": "1BAI308L",
        "display_code": "1BAI308L",
        "course_name": "DSA Lab",
        "short_label": "DSA Lab",
        "staff_display": "Ms. Shruthi A / Ms. Ashwini",
        "staff_email": "shruthi.a@bitm.edu",
        "user_name": "Ms. Shruthi A",
        "category": "Lab",
    },
    {
        "course_code": "1BAI30CP",
        "display_code": "",
        "course_name": "Community Project",
        "short_label": "Community Project",
        "staff_display": "Mr. B Aravind",
        "staff_email": "aravind@bitm.edu",
        "user_name": "Mr. B Aravind",
        "category": "Activity",
    },
    {
        "course_code": "1BAI30PR",
        "display_code": "",
        "course_name": "Proctoring",
        "short_label": "Proctoring",
        "staff_display": "",
        "staff_email": "proctor.aiml@bitm.edu",
        "user_name": "Faculty Mentors (AI & ML)",
        "category": "Activity",
    },
    {
        "course_code": "1BAI30NY",
        "display_code": "",
        "course_name": "NSS / Physical Education / Yoga",
        "short_label": "NSS/PE/YOGA",
        "staff_display": "Mr. Lakshmi Reddy / Mr. Ashok Bhupal / Dr. Chidananda H",
        "staff_email": "lakshmireddy@bitm.edu",
        "user_name": "Mr. Lakshmi Reddy",
        "category": "Activity",
    },
]

SUBJECT_META_BY_CODE: dict[str, dict[str, Any]] = {s["course_code"]: s for s in BITM_SUBJECTS}

# (weekday, period_start, period_end, course_code, is_lab, batch, notes)
BITM_WEEKLY_SLOTS: list[tuple[int, int, int, str, bool, str | None, str | None]] = [
    # Monday (0)
    (0, 1, 1, "1BAI303", False, None, None),
    (0, 2, 2, "1BAI302", False, None, None),
    (0, 3, 3, "1BAI305", False, None, None),
    (0, 4, 4, "1BMDA301", False, None, None),
    (0, 5, 5, "1BAI304", False, None, None),
    (0, 6, 8, "1BAI306L", True, "B1", "Java Lab (B1)"),
    (0, 6, 8, "1BAI308L", True, "B2", "DSA Lab (B2)"),
    (0, 6, 8, "1BAI307L", True, "B3", "DCO Lab (B3)"),
    # Tuesday (1)
    (1, 1, 1, "1BAI303", False, None, None),
    (1, 2, 2, "1BAI304", False, None, None),
    (1, 3, 3, "1BAI305", False, None, None),
    (1, 4, 4, "1BAI303", False, None, None),
    (1, 5, 5, "1BMDA301", False, None, None),
    (1, 6, 8, "1BAI306L", True, "B2", "Java Lab (B2)"),
    (1, 6, 8, "1BAI308L", True, "B3", "DSA Lab (B3)"),
    (1, 6, 8, "1BAI307L", True, "B1", "DCO Lab (B1)"),
    # Wednesday (2)
    (2, 1, 1, "1BAI302", False, None, None),
    (2, 2, 2, "1BAI304", False, None, None),
    (2, 3, 3, "1BAI305", False, None, None),
    (2, 4, 4, "1BMDA301", False, None, None),
    (2, 5, 5, "1BBFE309", False, None, None),
    (2, 6, 8, "1BAI306L", True, "B3", "Java Lab (B3)"),
    (2, 6, 8, "1BAI308L", True, "B1", "DSA Lab (B1)"),
    (2, 6, 8, "1BAI307L", True, "B2", "DCO Lab (B2)"),
    # Thursday (3)
    (3, 1, 1, "1BAI302", False, None, None),
    (3, 2, 2, "1BAI304", False, None, None),
    (3, 3, 3, "1BAI305", False, None, None),
    (3, 4, 4, "1BBFE309", False, None, None),
    (3, 5, 5, "1BAI303", False, None, None),
    (3, 6, 6, "1BMDA301", False, None, None),
    (3, 7, 7, "1BAI302", False, None, None),
    (3, 8, 8, "1BAI305", False, None, None),
    # Friday (4)
    (4, 1, 1, "1BMDA301", False, None, None),
    (4, 2, 2, "1BAI302", False, None, None),
    (4, 3, 3, "1BAI303", False, None, None),
    (4, 4, 4, "1BAI304", False, None, None),
    (4, 5, 6, "1BAI30CP", False, None, "Community Project"),
    (4, 7, 7, "1BAI30PR", False, None, "Proctoring"),
    (4, 8, 8, "1BAI30NY", False, None, "NSS / Physical Education / Yoga"),
]

SEED_STUDENTS_COHORT = [
    ("3BR25AI001", "Aarav Sharma"),
    ("3BR25AI002", "Bhavana Rao"),
    ("3BR25AI003", "Chetan Gowda"),
    ("3BR25AI004", "Divya Nair"),
    ("3BR25AI005", "Eshan Verma"),
    ("3BR25AI006", "Farah Khan"),
    ("3BR25AI007", "Girish Hegde"),
    ("3BR25AI008", "Harshitha B"),
    ("3BR25AI009", "Ibrahim Syed"),
    ("3BR25AI010", "Jhanvi Reddy"),
    ("3BR25AI011", "Karthik Menon"),
    ("3BR25AI012", "Lavanya Shetty"),
    ("3BR25AI013", "Manoj Kulkarni"),
    ("3BR25AI014", "Nandini Joshi"),
    ("3BR25AI015", "Pranav Patil"),
]

LEGACY_COURSE_CODES = ("CS301", "CS302")
LEGACY_FACULTY_EMAILS = ("meera@college.edu", "ravi@college.edu")


def resolve_seed_password(env_name: str, dev_default: str, *, allow_default: bool = False) -> str:
    """Resolve seed password from env; allow configured defaults when explicitly enabled or outside production."""
    configured = os.getenv(env_name, "").strip()
    if configured:
        return configured
    if env_name == "SEED_ADMIN_PASSWORD" and SEED_ADMIN_PASSWORD:
        return SEED_ADMIN_PASSWORD
    if env_name == "SEED_FACULTY_PASSWORD" and SEED_FACULTY_PASSWORD:
        return SEED_FACULTY_PASSWORD
    if env_name == "SEED_STUDENT_PASSWORD" and SEED_STUDENT_PASSWORD:
        return SEED_STUDENT_PASSWORD

    seed_demo = os.getenv("SEED_DEMO_DATA", "").strip().lower() in ("1", "true", "yes")
    if allow_default or seed_demo or ENVIRONMENT not in ("production", "staging", "railway"):
        return dev_default
    return secrets.token_urlsafe(16)


LEGACY_WEAK_PASSWORDS = ("admin123", "faculty123", "student123")


def _has_legacy_weak_password(user: User) -> bool:
    return any(verify_password(weak, user.password_hash) for weak in LEGACY_WEAK_PASSWORDS)


def sync_bitm_students_from_anchor(
    db: Session,
    courses_by_code: dict[str, Course] | None = None,
    allowed_course_ids: set[int] | None = None,
) -> dict[str, int]:
    """Copy every student enrolled in 1BAI305 (DSA) into all other BITM subjects idempotently."""
    if courses_by_code is None:
        bitm_codes = [s["course_code"] for s in BITM_SUBJECTS]
        courses_by_code = {
            c.course_code: c
            for c in db.query(Course).filter(Course.course_code.in_(bitm_codes)).all()
        }

    anchor = courses_by_code.get(ANCHOR_COURSE_CODE)
    if anchor is None:
        return {"added": 0, "anchor_count": 0, "courses_updated": 0}

    anchor_students = (
        db.query(Student)
        .filter(Student.course_id == anchor.course_id)
        .order_by(Student.usn.asc(), Student.student_id.asc())
        .all()
    )
    if not anchor_students:
        return {"added": 0, "anchor_count": 0, "courses_updated": 0}

    targets = [
        c
        for code, c in courses_by_code.items()
        if code != ANCHOR_COURSE_CODE
        and (allowed_course_ids is None or c.course_id in allowed_course_ids)
    ]
    if not targets:
        return {"added": 0, "anchor_count": len(anchor_students), "courses_updated": 0}

    target_cids = [c.course_id for c in targets]
    existing_by_cid: dict[int, set[str]] = {cid: set() for cid in target_cids}
    for cid, usn in db.query(Student.course_id, Student.usn).filter(Student.course_id.in_(target_cids)).all():
        existing_by_cid.setdefault(cid, set()).add(usn.strip().upper())

    added = 0
    touched_courses: set[int] = set()
    for course in targets:
        seen_usns = existing_by_cid[course.course_id]
        for src in anchor_students:
            clean_usn = src.usn.strip().upper()
            if clean_usn in seen_usns:
                continue
            db.add(
                Student(
                    usn=clean_usn,
                    name=src.name,
                    email=src.email,
                    course_id=course.course_id,
                )
            )
            seen_usns.add(clean_usn)
            added += 1
            touched_courses.add(course.course_id)

    if added:
        db.flush()
    return {
        "added": added,
        "anchor_count": len(anchor_students),
        "courses_updated": len(touched_courses),
    }


def _merge_duplicate_attendance(
    db: Session,
    rows: list[Attendance],
    existing: dict[tuple[Any, ...], int],
    key_fn: Callable[[Attendance], tuple[Any, ...]],
    target_fields: dict[str, int],
) -> None:
    """Reassign or merge Attendance rows cleanly even when Session autoflush is False."""
    for att in rows:
        key = key_fn(att)
        winner_id = existing.get(key)
        if winner_id is not None:
            upd: dict[Any, Any] = {"attendance_id": winner_id, **target_fields}
            db.query(AttendanceAuditLog).filter(
                AttendanceAuditLog.attendance_id == att.attendance_id
            ).update(upd, synchronize_session=False)
            db.query(AttendanceCorrectionRequest).filter(
                AttendanceCorrectionRequest.attendance_id == att.attendance_id
            ).update(upd, synchronize_session=False)
            db.delete(att)
        else:
            for attr, val in target_fields.items():
                setattr(att, attr, val)
            existing[key] = att.attendance_id


def _merge_duplicate_marks(
    db: Session,
    rows: list[Mark],
    existing: dict[tuple[Any, ...], int],
    key_fn: Callable[[Mark], tuple[Any, ...]],
    target_fields: dict[str, int],
) -> None:
    """Reassign or merge Mark rows cleanly even when Session autoflush is False."""
    for mk in rows:
        key = key_fn(mk)
        winner_id = existing.get(key)
        if winner_id is not None:
            upd: dict[Any, Any] = {"mark_id": winner_id, **target_fields}
            db.query(MarksAuditLog).filter(
                MarksAuditLog.mark_id == mk.mark_id
            ).update(upd, synchronize_session=False)
            db.query(CorrectionRequest).filter(
                CorrectionRequest.mark_id == mk.mark_id
            ).update(upd, synchronize_session=False)
            db.delete(mk)
        else:
            for attr, val in target_fields.items():
                setattr(mk, attr, val)
            existing[key] = mk.mark_id


def _merge_or_remap_student_rows(
    db: Session,
    legacy_cids: list[int],
    anchor_cid: int,
) -> None:
    """Deduplicate and remap legacy course students onto anchor_cid without violating uq_student_usn_course."""
    anchor_by_usn: dict[str, Student] = {
        s.usn.strip().upper(): s
        for s in db.query(Student).filter(Student.course_id == anchor_cid).all()
    }
    legacy_students = db.query(Student).filter(Student.course_id.in_(legacy_cids)).order_by(Student.student_id).all()

    for leg_stu in legacy_students:
        usn_key = leg_stu.usn.strip().upper()
        canon_stu = anchor_by_usn.get(usn_key)
        if canon_stu is None:
            leg_stu.course_id = anchor_cid
            anchor_by_usn[usn_key] = leg_stu
            continue

        # Merge child records from leg_stu -> canon_stu before removing duplicate leg_stu
        existing_att: dict[tuple[Any, ...], int] = {
            (a.course_id, a.date, a.period): a.attendance_id
            for a in db.query(Attendance).filter(Attendance.student_id == canon_stu.student_id).all()
        }
        leg_atts = (
            db.query(Attendance)
            .filter(Attendance.student_id == leg_stu.student_id)
            .order_by(Attendance.attendance_id)
            .all()
        )
        _merge_duplicate_attendance(
            db,
            leg_atts,
            existing_att,
            lambda a: (a.course_id, a.date, a.period),
            {"student_id": canon_stu.student_id},
        )

        existing_marks: dict[tuple[Any, ...], int] = {
            (m.course_id, m.assessment_name): m.mark_id
            for m in db.query(Mark).filter(Mark.student_id == canon_stu.student_id).all()
        }
        leg_marks = (
            db.query(Mark)
            .filter(Mark.student_id == leg_stu.student_id)
            .order_by(Mark.mark_id)
            .all()
        )
        _merge_duplicate_marks(
            db,
            leg_marks,
            existing_marks,
            lambda m: (m.course_id, m.assessment_name),
            {"student_id": canon_stu.student_id},
        )

        existing_mrs = {
            mr.assessment_id
            for mr in db.query(MarkRecord).filter(MarkRecord.student_id == canon_stu.student_id).all()
        }
        for mr in (
            db.query(MarkRecord)
            .filter(MarkRecord.student_id == leg_stu.student_id)
            .order_by(MarkRecord.record_id)
            .all()
        ):
            if mr.assessment_id in existing_mrs:
                db.delete(mr)
            else:
                mr.student_id = canon_stu.student_id
                existing_mrs.add(mr.assessment_id)

        for model in (
            AttendanceAuditLog,
            MarksAuditLog,
            CorrectionRequest,
            Advisory,
            Intervention,
            WhatsAppMessage,
            GuardianLink,
            AbsenceExplanation,
            AttendanceCorrectionRequest,
            ParentDelivery,
            ParentRequestReceipt,
            StudentCredential,
            StudentCredentialFolder,
        ):
            db.query(model).filter(model.student_id == leg_stu.student_id).update(
                {"student_id": canon_stu.student_id}, synchronize_session=False
            )

        has_alert = db.query(AttendanceAlertState).filter(
            AttendanceAlertState.student_id == canon_stu.student_id
        ).first()
        if has_alert:
            db.query(AttendanceAlertState).filter(
                AttendanceAlertState.student_id == leg_stu.student_id
            ).delete(synchronize_session=False)
        else:
            db.query(AttendanceAlertState).filter(
                AttendanceAlertState.student_id == leg_stu.student_id
            ).update({"student_id": canon_stu.student_id}, synchronize_session=False)

        db.flush()
        db.delete(leg_stu)
    db.flush()


def _remap_legacy_course_and_offering_fks(
    db: Session,
    legacy_cids: list[int],
    legacy_off_ids: list[int],
    anchor_cid: int,
    anchor_off_id: int,
) -> None:
    """Deduplicate and remap course_id / offering_id foreign keys onto anchor course/offering."""
    # Deduplicate Attendance on (student_id, anchor_cid, date, period)
    existing_att: dict[tuple[Any, ...], int] = {
        (a.student_id, a.date, a.period): a.attendance_id
        for a in db.query(Attendance).filter(Attendance.course_id == anchor_cid).all()
    }
    legacy_atts = (
        db.query(Attendance)
        .filter(Attendance.course_id.in_(legacy_cids))
        .order_by(Attendance.attendance_id)
        .all()
    )
    _merge_duplicate_attendance(
        db,
        legacy_atts,
        existing_att,
        lambda a: (a.student_id, a.date, a.period),
        {"course_id": anchor_cid},
    )
    db.flush()

    # Deduplicate Mark on (student_id, anchor_cid, assessment_name)
    existing_marks: dict[tuple[Any, ...], int] = {
        (m.student_id, m.assessment_name): m.mark_id
        for m in db.query(Mark).filter(Mark.course_id == anchor_cid).all()
    }
    legacy_marks = (
        db.query(Mark)
        .filter(Mark.course_id.in_(legacy_cids))
        .order_by(Mark.mark_id)
        .all()
    )
    _merge_duplicate_marks(
        db,
        legacy_marks,
        existing_marks,
        lambda m: (m.student_id, m.assessment_name),
        {"course_id": anchor_cid},
    )
    db.flush()

    for model in (
        AttendanceAuditLog,
        MarksAuditLog,
        CorrectionRequest,
        Intervention,
        WhatsAppMessage,
        Advisory,
        AttendanceCorrectionRequest,
        ParentDelivery,
    ):
        db.query(model).filter(model.course_id.in_(legacy_cids)).update(
            {"course_id": anchor_cid}, synchronize_session=False
        )

    if legacy_off_ids:
        for off_model in (
            ClassSession,
            Assessment,
            CourseResource,
            DelegatedEditPermission,
            EnrollmentRequest,
        ):
            db.query(off_model).filter(off_model.offering_id.in_(legacy_off_ids)).update(
                {"offering_id": anchor_off_id}, synchronize_session=False
            )
        db.query(ScheduleOverride).filter(
            ScheduleOverride.actual_offering_id.in_(legacy_off_ids)
        ).update({"actual_offering_id": anchor_off_id}, synchronize_session=False)

        legacy_slot_ids = [
            row[0]
            for row in db.query(TimetableSlot.slot_id)
            .filter(TimetableSlot.offering_id.in_(legacy_off_ids))
            .all()
        ]
        if legacy_slot_ids:
            db.query(ScheduleOverride).filter(
                ScheduleOverride.slot_id.in_(legacy_slot_ids)
            ).delete(synchronize_session=False)
            db.query(TimetableSlot).filter(
                TimetableSlot.slot_id.in_(legacy_slot_ids)
            ).delete(synchronize_session=False)

        db.query(CourseOffering).filter(CourseOffering.offering_id.in_(legacy_off_ids)).delete(
            synchronize_session=False
        )

    db.query(Course).filter(Course.course_id.in_(legacy_cids)).delete(synchronize_session=False)
    db.flush()


def _is_user_referenced(db: Session, user_id: int) -> bool:
    checks = [
        db.query(AuditEvent).filter(AuditEvent.actor_id == user_id).first(),
        db.query(AttendanceAuditLog).filter(AttendanceAuditLog.editor_id == user_id).first(),
        db.query(MarksAuditLog).filter(MarksAuditLog.editor_id == user_id).first(),
        db.query(CorrectionRequest).filter(CorrectionRequest.requested_by_id == user_id).first(),
        db.query(ClassSession).filter(ClassSession.actual_faculty_id == user_id).first(),
        db.query(ScheduleOverride).filter(ScheduleOverride.actual_faculty_id == user_id).first(),
        db.query(ScheduleOverride).filter(ScheduleOverride.approved_by_id == user_id).first(),
        db.query(AttendanceImport).filter(AttendanceImport.actor_id == user_id).first(),
        db.query(MarksImport).filter(MarksImport.actor_id == user_id).first(),
        db.query(DelegatedEditPermission).filter(DelegatedEditPermission.faculty_id == user_id).first(),
        db.query(DelegatedEditPermission).filter(DelegatedEditPermission.granted_by_id == user_id).first(),
        db.query(EnrollmentRequest).filter(EnrollmentRequest.requested_by_id == user_id).first(),
        db.query(EnrollmentRequest).filter(EnrollmentRequest.reviewed_by_id == user_id).first(),
        db.query(AccountInvitation).filter(AccountInvitation.created_by == user_id).first(),
        db.query(CourseResource).filter(CourseResource.uploaded_by_id == user_id).first(),
        db.query(AbsenceExplanation).filter(AbsenceExplanation.reviewed_by_id == user_id).first(),
        db.query(Complaint).filter(Complaint.student_user_id == user_id).first(),
        db.query(Complaint).filter(Complaint.against_faculty_id == user_id).first(),
        db.query(ComplaintReply).filter(ComplaintReply.sender_user_id == user_id).first(),
        db.query(MessageCampaign).filter(MessageCampaign.sender_id == user_id).first(),
        db.query(AttendanceCorrectionRequest).filter(AttendanceCorrectionRequest.requested_by_id == user_id).first(),
        db.query(AttendanceCorrectionRequest).filter(AttendanceCorrectionRequest.reviewed_by_id == user_id).first(),
        db.query(StudentCredential).filter(StudentCredential.uploaded_by_id == user_id).first(),
        db.query(StudentCredential).filter(StudentCredential.updated_by_id == user_id).first(),
        db.query(ParentDelivery).filter(ParentDelivery.requested_by == user_id).first(),
        db.query(Course).filter(Course.faculty_id == user_id).first(),
        db.query(CourseOffering).filter(CourseOffering.faculty_id == user_id).first(),
        db.query(TimetableSlot).filter(TimetableSlot.default_faculty_id == user_id).first(),
    ]
    return any(x is not None for x in checks)


def ensure_bitm_curriculum(db: Session) -> dict[str, Course]:
    """Idempotently provision BITM AI & ML Sem III B curriculum & migrate legacy CS301/CS302."""
    admin_pw = resolve_seed_password("SEED_ADMIN_PASSWORD", "BitmAdmin@2026", allow_default=True)
    faculty_pw = resolve_seed_password("SEED_FACULTY_PASSWORD", "BitmFaculty@2026", allow_default=True)
    student_pw = resolve_seed_password("SEED_STUDENT_PASSWORD", "BitmStudent@2026", allow_default=True)

    hod = db.query(User).filter(func.lower(func.trim(User.email)) == "hod@college.edu").first()
    if not hod:
        hod = User(
            name="Dr. HOD — AI & ML",
            email="hod@college.edu",
            role="admin",
            password_hash=hash_password(admin_pw),
            is_active=True,
            token_version=1,
        )
        db.add(hod)
        db.flush()
    else:
        hod.is_active = True
        if _has_legacy_weak_password(hod):
            hod.password_hash = hash_password(admin_pw)
            hod.token_version = int(hod.token_version or 1) + 1
            hod.password_changed_at = dt.datetime.now(dt.UTC)

    faculty_by_email: dict[str, User] = {}
    for subj in BITM_SUBJECTS:
        email = subj["staff_email"].strip().lower()
        if email in faculty_by_email:
            continue
        fac = db.query(User).filter(func.lower(func.trim(User.email)) == email).first()
        if not fac:
            fac = User(
                name=subj["user_name"],
                email=email,
                role="faculty",
                password_hash=hash_password(faculty_pw),
                is_active=True,
                token_version=1,
            )
            db.add(fac)
            db.flush()
        else:
            fac.name = subj["user_name"]
            fac.is_active = True
            if _has_legacy_weak_password(fac):
                fac.password_hash = hash_password(faculty_pw)
                fac.token_version = int(fac.token_version or 1) + 1
                fac.password_changed_at = dt.datetime.now(dt.UTC)
        faculty_by_email[email] = fac

    courses_by_code: dict[str, Course] = {}
    offerings_by_code: dict[str, CourseOffering] = {}
    for subj in BITM_SUBJECTS:
        code = subj["course_code"]
        fac = faculty_by_email[subj["staff_email"].strip().lower()]
        course = db.query(Course).filter(Course.course_code == code).first()
        if not course:
            course = Course(
                course_name=subj["course_name"],
                course_code=code,
                semester=SEMESTER,
                faculty_id=fac.user_id,
                faculty_label=subj["staff_display"],
                category=subj["category"],
            )
            db.add(course)
            db.flush()
        else:
            course.course_name = subj["course_name"]
            course.semester = SEMESTER
            course.faculty_id = fac.user_id
            course.faculty_label = subj["staff_display"]
            course.category = subj["category"]
        courses_by_code[code] = course

        off = db.query(CourseOffering).filter(
            CourseOffering.course_id == course.course_id,
            CourseOffering.term == TERM,
            CourseOffering.section == SECTION,
        ).first()
        if not off:
            off = CourseOffering(
                course_id=course.course_id,
                department=DEPARTMENT,
                term=TERM,
                section=SECTION,
                faculty_id=fac.user_id,
                policy_version="v1.0",
                lab_attendance_rule="single_session",
            )
            db.add(off)
            db.flush()
        else:
            off.department = DEPARTMENT
            off.faculty_id = fac.user_id
        offerings_by_code[code] = off

    # Ensure PolicySetting for AI & ML exists (re-homing legacy CSE v1.0 row if present)
    aiml_policy = db.query(PolicySetting).filter(
        PolicySetting.department == DEPARTMENT,
        PolicySetting.version == "v1.0",
    ).first()
    if not aiml_policy:
        legacy_policy = db.query(PolicySetting).filter(
            PolicySetting.department == "CSE",
            PolicySetting.version == "v1.0",
        ).first()
        if legacy_policy:
            legacy_policy.department = DEPARTMENT
            legacy_policy.effective_date = dt.date(2026, 9, 7)
            legacy_policy.source_doc = "BITM AI & ML Academic Ordinance"
        else:
            db.add(PolicySetting(
                department=DEPARTMENT,
                version="v1.0",
                source_doc="BITM AI & ML Academic Ordinance",
                effective_date=dt.date(2026, 9, 7),
                min_attendance_pct=75.0,
                advisory_upto=85.0,
                cie_cutoff_pct=40.0,
                drop_points=20.0,
                late_weight=1.0,
                on_duty_counts=True,
                excused_in_denominator=False,
                same_day_lock_hour=23,
                status="Effective",
            ))
    db.flush()

    anchor_course = courses_by_code[ANCHOR_COURSE_CODE]
    anchor_off = offerings_by_code[ANCHOR_COURSE_CODE]

    # Migrate and clean up legacy CS301 / CS302 courses while preserving ALL existing students
    legacy_courses = db.query(Course).filter(Course.course_code.in_(LEGACY_COURSE_CODES)).all()
    if legacy_courses:
        legacy_cids = [c.course_id for c in legacy_courses]
        legacy_off_ids = [
            o.offering_id
            for o in db.query(CourseOffering).filter(CourseOffering.course_id.in_(legacy_cids)).all()
        ]
        _merge_or_remap_student_rows(db, legacy_cids, anchor_course.course_id)
        _remap_legacy_course_and_offering_fks(
            db, legacy_cids, legacy_off_ids, anchor_course.course_id, anchor_off.offering_id
        )

    # Upsert canonical Mon-Fri TimetableSlot rows
    for wd, p_start, p_end, code, is_lab, batch, notes in BITM_WEEKLY_SLOTS:
        off = offerings_by_code[code]
        fac = faculty_by_email[SUBJECT_META_BY_CODE[code]["staff_email"].strip().lower()]
        q = db.query(TimetableSlot).filter(
            TimetableSlot.offering_id == off.offering_id,
            TimetableSlot.weekday == wd,
            TimetableSlot.period_start == p_start,
        )
        if batch is None:
            q = q.filter(TimetableSlot.batch.is_(None))
        else:
            q = q.filter(TimetableSlot.batch == batch)
        existing_slot = q.first()
        if existing_slot:
            existing_slot.period_end = p_end
            existing_slot.room = DEFAULT_ROOM
            existing_slot.default_faculty_id = fac.user_id
            existing_slot.is_lab = is_lab
            existing_slot.notes = notes
        else:
            db.add(TimetableSlot(
                offering_id=off.offering_id,
                weekday=wd,
                period_start=p_start,
                period_end=p_end,
                room=DEFAULT_ROOM,
                default_faculty_id=fac.user_id,
                is_lab=is_lab,
                batch=batch,
                notes=notes,
            ))
    db.flush()

    # Pre-enroll every student from 1BAI305 (DSA) into all 12 BITM courses
    sync_bitm_students_from_anchor(db, courses_by_code)

    # Upgrade any legacy weak demo hashes on seeded cohort student accounts
    cohort_emails = [f"{usn.lower()}@student.college.edu" for usn, _ in SEED_STUDENTS_COHORT]
    for stu_user in db.query(User).filter(func.lower(func.trim(User.email)).in_(cohort_emails)).all():
        if _has_legacy_weak_password(stu_user):
            stu_user.password_hash = hash_password(student_pw)
            stu_user.is_active = True
            stu_user.token_version = int(stu_user.token_version or 1) + 1
            stu_user.password_changed_at = dt.datetime.now(dt.UTC)

    # Retire or remove legacy faculty accounts (meera@college.edu, ravi@college.edu)
    for leg_email in LEGACY_FACULTY_EMAILS:
        leg_user = db.query(User).filter(func.lower(User.email) == leg_email).first()
        if not leg_user:
            continue
        if _is_user_referenced(db, leg_user.user_id):
            leg_user.is_active = False
            leg_user.token_version = int(leg_user.token_version or 1) + 1
        else:
            db.delete(leg_user)

    db.commit()
    return courses_by_code


def seed_if_empty(db: Session) -> None:
    """Idempotently ensure BITM curriculum and populate demo cohort only if no students exist."""
    courses_by_code = ensure_bitm_curriculum(db)
    if db.query(Student).count() > 0:
        return

    anchor_course = courses_by_code[ANCHOR_COURSE_CODE]
    anchor_off = db.query(CourseOffering).filter(
        CourseOffering.course_id == anchor_course.course_id,
        CourseOffering.term == TERM,
        CourseOffering.section == SECTION,
    ).first()
    student_pw = resolve_seed_password("SEED_STUDENT_PASSWORD", "BitmStudent@2026")

    random.seed(7)
    habits = [0.95, 0.9, 0.8, 0.6, 0.97, 0.7, 0.88, 0.5, 0.92, 0.82, 0.99, 0.65, 0.91, 0.78, 0.86]
    score_level = [0.8, 0.75, 0.6, 0.3, 0.9, 0.35, 0.7, 0.25, 0.85, 0.55, 0.95, 0.45, 0.72, 0.64, 0.88]
    days: list[dt.date] = []
    d = dt.date.today()
    while len(days) < 20:
        d -= dt.timedelta(days=1)
        if d.weekday() < 5:
            days.append(d)

    for i, (usn, nm) in enumerate(SEED_STUDENTS_COHORT):
        stu_email = f"{usn.lower()}@student.college.edu"
        s = Student(usn=usn, name=nm, course_id=anchor_course.course_id, email=stu_email)
        db.add(s)
        if not db.query(User).filter(func.lower(User.email) == stu_email).first():
            db.add(User(
                name=nm,
                email=stu_email,
                password_hash=hash_password(student_pw),
                role="student",
                is_active=True,
                token_version=1,
            ))
        db.flush()
        for day in days:
            db.add(Attendance(
                student_id=s.student_id,
                course_id=anchor_course.course_id,
                date=day,
                status="Present" if random.random() < habits[i] else "Absent",
            ))
        for j, (an, mx) in enumerate([("Quiz 1", 10), ("Internal Test 1", 25), ("Assignment 1", 10)]):
            lvl = score_level[i]
            if i == 6 and j == 2:
                lvl = 0.2
            obtained = round(min(mx, max(0, mx * (lvl + random.uniform(-0.1, 0.1)))), 1)
            db.add(Mark(
                student_id=s.student_id,
                course_id=anchor_course.course_id,
                assessment_name=an,
                max_marks=mx,
                marks_obtained=obtained,
                is_absent=False,
            ))

    if anchor_off:
        db.add(ClassSession(
            offering_id=anchor_off.offering_id,
            date=dt.date.today(),
            period_start=3,
            period_end=3,
            actual_faculty_id=anchor_course.faculty_id,
            is_lab=False,
            status="Open",
            policy_version="v1.0",
        ))

    first_two = (
        db.query(Student)
        .filter(Student.course_id == anchor_course.course_id)
        .order_by(Student.usn)
        .limit(2)
        .all()
    )
    for idx, st_row in enumerate(first_two, 1):
        db.add(GuardianLink(
            student_id=st_row.student_id,
            guardian_name=f"Guardian of {st_row.name.split()[0]}",
            relationship_type="Parent",
            phone=f"+91980000010{idx}",
            verified=True,
            opt_in=True,
            opt_in_source="seeded_demo_consent",
            digest_mode="eod_digest",
            allow_marks=False,
        ))
    sync_bitm_students_from_anchor(db, courses_by_code)
    db.commit()


def main() -> None:
    if os.getenv("SEED_DEMO_DATA", "").strip().lower() not in ("1", "true", "yes"):
        raise RuntimeError(
            "Demo seeding is disabled. Set SEED_DEMO_DATA=true only in an isolated development database."
        )
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_if_empty(db)
        print("Seeded BITM AI & ML Sem III B curriculum.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
