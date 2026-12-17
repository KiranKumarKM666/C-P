"""Phase 2: Timetable, 8-period sessions, schedule overrides, import preview/commit, delegations & corrections."""
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..auth import get_current_user, require_role
from ..database import get_db
from ..models import (
    Attendance,
    AttendanceAuditLog,
    AttendanceCorrectionRequest,
    AttendanceImport,
    ClassSession,
    Course,
    CourseOffering,
    DelegatedEditPermission,
    ScheduleOverride,
    Student,
    TimetableSlot,
    User,
)
from ..sanitize import sanitize_text
from ..seed import (
    ACADEMIC_YEAR,
    BITM_SUBJECTS,
    BRANCH,
    BREAK_DEFINITIONS,
    DEFAULT_ROOM,
    DEPARTMENT,
    DEPARTMENT_FULL,
    INSTITUTION,
    PERIOD_BY_NO,
    PERIOD_DEFINITIONS,
    SECTION,
    SEMESTER,
    SUBJECT_META_BY_CODE,
    TERM,
    TIMEZONE,
    WEF,
    WEF_DISPLAY,
)
from ..services import import_pipeline
from .phase1_academic import write_audit

router = APIRouter(tags=["phase2-schedule-attendance"])
STAFF = ("faculty", "admin")


class TimetableSlotIn(BaseModel):
    offering_id: int
    weekday: int = Field(ge=0, le=6)
    period_start: int = Field(ge=1, le=8)
    period_end: int = Field(ge=1, le=8)
    room: str = DEFAULT_ROOM
    default_faculty_id: int | None = None
    is_lab: bool = False
    batch: str | None = None
    notes: str | None = None


class ScheduleOverrideIn(BaseModel):
    slot_id: int
    date: date
    actual_period: int = Field(ge=1, le=8)
    actual_offering_id: int
    actual_faculty_id: int
    reason: str = Field(min_length=3)


class SessionCreateIn(BaseModel):
    offering_id: int
    date: date
    period_start: int = Field(default=1, ge=1, le=8)
    period_end: int = Field(default=1, ge=1, le=8)
    is_lab: bool = False
    status: str = "Open"


class CommitImportIn(BaseModel):
    complete_list_confirmed: bool = False
    resolutions: dict[str, int] = Field(default_factory=dict)  # source_token -> student_id
    idempotency_key: str = Field(min_length=6)


class DelegationIn(BaseModel):
    faculty_id: int
    offering_id: int
    session_id: int | None = None
    date_from: date
    date_to: date
    hours: int = Field(default=24, ge=1, le=72)
    reason: str = Field(min_length=3)


class CorrectionReqIn(BaseModel):
    requested_status: str
    reason: str = Field(min_length=3)


class CorrectionDecisionIn(BaseModel):
    decision: str  # "approve" | "reject"
    note: str | None = None


def _ensure_tz(dt_val: datetime) -> datetime:
    return dt_val if dt_val.tzinfo else dt_val.replace(tzinfo=UTC)


def _has_active_delegation(
    db: Session,
    user: User,
    offering_id: int,
    session_date: date,
    session_id: int | None = None,
) -> bool:
    now = datetime.now(UTC)
    rows = db.query(DelegatedEditPermission).filter(
        DelegatedEditPermission.faculty_id == user.user_id,
        DelegatedEditPermission.offering_id == offering_id,
        DelegatedEditPermission.status == "Granted",
    ).all()
    for d in rows:
        if _ensure_tz(d.expires_at) < now:
            continue
        if d.session_id and session_id and d.session_id != session_id:
            continue
        if d.date_from <= session_date <= d.date_to:
            return True
    return False


def _authorize_offering_actor(
    db: Session,
    user: User,
    offering: CourseOffering,
    target_date: date,
    session_id: int | None = None,
) -> None:
    if user.role in ("admin", "hod"):
        return
    if user.role == "faculty":
        if offering.faculty_id == user.user_id:
            return
        if _has_active_delegation(db, user, offering.offering_id, target_date, session_id):
            return
    raise HTTPException(403, "Not authorized for this course offering or session")


def _slot_times(period_start: int, period_end: int) -> tuple[str, str, str]:
    p1 = PERIOD_BY_NO.get(period_start, PERIOD_BY_NO[1])
    p2 = PERIOD_BY_NO.get(period_end, PERIOD_BY_NO[8])
    disp_start = str(p1["display_time"]).split(" - ")[0]
    disp_end = str(p2["display_time"]).split(" - ")[1]
    return str(p1["start_time"]), str(p2["end_time"]), f"{disp_start} - {disp_end}"


def _course_display_meta(course: Course | None, fac: User | None) -> dict[str, str]:
    code = course.course_code if course else ""
    meta = SUBJECT_META_BY_CODE.get(code)
    if meta:
        return {
            "display_code": str(meta["display_code"]),
            "short_label": str(meta["short_label"]),
            "category": str(meta["category"]),
            "staff_display": str(meta["staff_display"]),
        }
    return {
        "display_code": code,
        "short_label": course.course_name if course else "",
        "category": (course.category if course else "Theory") or "Theory",
        "staff_display": (
            course.faculty_label
            if course and course.faculty_label is not None
            else (fac.name if fac else "")
        ),
    }


def _merge_concurrent_slots(items: list[dict[str, Any]], *, allow_merge: bool) -> list[dict[str, Any]]:
    """Group concurrent same-period batch lab slots into one merged slot object when unfiltered."""
    if not allow_merge:
        return sorted(items, key=lambda x: (x["period_start"], x["batch"] or "", x["slot_id"]))

    grouped: dict[tuple[int, int, bool], list[dict[str, Any]]] = {}
    singles: list[dict[str, Any]] = []
    for item in items:
        if item["batch"] or item["is_lab"]:
            key = (int(item["period_start"]), int(item["period_end"]), bool(item["is_lab"]))
            grouped.setdefault(key, []).append(item)
        else:
            singles.append(item)

    merged_out: list[dict[str, Any]] = list(singles)
    for sub_items in grouped.values():
        sub_sorted = sorted(sub_items, key=lambda x: (x["batch"] or "", x["slot_id"]))
        if len(sub_sorted) == 1:
            merged_out.append(sub_sorted[0])
            continue
        primary = dict(sub_sorted[0])
        sub_sessions = [
            {
                "slot_id": sub["slot_id"],
                "batch": sub["batch"],
                "offering_id": sub["offering_id"],
                "course_id": sub["course_id"],
                "course_code": sub["course_code"],
                "display_code": sub["display_code"],
                "course_name": sub["course_name"],
                "short_label": sub["short_label"],
                "staff_display": sub["staff_display"],
                "room": sub["room"],
            }
            for sub in sub_sorted
        ]
        primary["course_code"] = " / ".join(s["course_code"] for s in sub_sorted)
        primary["display_code"] = " / ".join(s["display_code"] or s["course_code"] for s in sub_sorted)
        primary["short_label"] = " / ".join(
            f"{s['short_label']} ({s['batch']})" if s["batch"] else s["short_label"]
            for s in sub_sorted
        )
        primary["course_name"] = " / ".join(
            f"{s['course_name']} ({s['batch']})" if s["batch"] else s["course_name"]
            for s in sub_sorted
        )
        primary["staff_display"] = " / ".join(
            s["staff_display"] for s in sub_sorted if s["staff_display"]
        )
        primary["batch"] = None
        primary["is_merged_lab"] = True
        primary["sub_sessions"] = sub_sessions
        merged_out.append(primary)

    return sorted(merged_out, key=lambda x: (x["period_start"], x["slot_id"]))


@router.post("/timetable-slots", status_code=201)
def create_slot(
    body: TimetableSlotIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("admin"))],
) -> dict[str, Any]:
    if body.period_end < body.period_start:
        raise HTTPException(400, "period_end must be >= period_start")
    off = db.get(CourseOffering, body.offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    fid = body.default_faculty_id or off.faculty_id
    clean_batch = sanitize_text(body.batch, max_len=16).upper() or None
    clean_room = sanitize_text(body.room, max_len=60) or DEFAULT_ROOM
    clean_notes = sanitize_text(body.notes, max_len=255) or None

    dup_q = db.query(TimetableSlot).filter(
        TimetableSlot.offering_id == body.offering_id,
        TimetableSlot.weekday == body.weekday,
        TimetableSlot.period_start == body.period_start,
    )
    if clean_batch is None:
        dup_q = dup_q.filter(TimetableSlot.batch.is_(None))
    else:
        dup_q = dup_q.filter(TimetableSlot.batch == clean_batch)
    existing = dup_q.first()
    if existing:
        return {
            "slot_id": existing.slot_id,
            "offering_id": existing.offering_id,
            "period_start": existing.period_start,
            "period_end": existing.period_end,
            "batch": existing.batch,
            "room": existing.room,
        }

    conflict = db.query(TimetableSlot).filter(
        TimetableSlot.weekday == body.weekday,
        TimetableSlot.default_faculty_id == fid,
        TimetableSlot.period_start <= body.period_end,
        TimetableSlot.period_end >= body.period_start,
    ).first()
    if conflict:
        raise HTTPException(409, "Faculty already scheduled in overlapping period on this weekday")

    slot = TimetableSlot(
        offering_id=body.offering_id,
        weekday=body.weekday,
        period_start=body.period_start,
        period_end=body.period_end,
        room=clean_room,
        default_faculty_id=fid,
        is_lab=body.is_lab,
        batch=clean_batch,
        notes=clean_notes,
    )
    db.add(slot)
    db.flush()
    write_audit(
        db,
        user,
        "timetable_slot.create",
        "TimetableSlot",
        slot.slot_id,
        None,
        f"W{body.weekday} P{body.period_start}-{body.period_end}",
    )
    db.commit()
    return {
        "slot_id": slot.slot_id,
        "offering_id": slot.offering_id,
        "period_start": slot.period_start,
        "period_end": slot.period_end,
        "batch": slot.batch,
        "room": slot.room,
    }


@router.post("/schedule-overrides", status_code=201)
def create_override(
    body: ScheduleOverrideIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    slot = db.get(TimetableSlot, body.slot_id)
    if not slot:
        raise HTTPException(404, "Original timetable slot not found")
    # Conflict guard: same faculty cannot claim two different offerings in the same period on the same date
    clash = db.query(ScheduleOverride).filter(
        ScheduleOverride.date == body.date,
        ScheduleOverride.actual_period == body.actual_period,
        ScheduleOverride.actual_faculty_id == body.actual_faculty_id,
        ScheduleOverride.status.in_(["Accepted", "Active"]),
    ).first()
    if clash and clash.actual_offering_id != body.actual_offering_id:
        raise HTTPException(409, "Conflict: faculty already assigned to this period on target date")

    clean_reason = sanitize_text(body.reason, max_len=240)
    ov = ScheduleOverride(
        slot_id=body.slot_id,
        date=body.date,
        actual_period=body.actual_period,
        actual_offering_id=body.actual_offering_id,
        actual_faculty_id=body.actual_faculty_id,
        reason=clean_reason,
        status="Active",
        approved_by_id=user.user_id,
    )
    db.add(ov)
    db.flush()
    write_audit(
        db,
        user,
        "schedule.override",
        "ScheduleOverride",
        ov.override_id,
        f"slot:{slot.slot_id}:P{slot.period_start}",
        f"P{body.actual_period}:off:{body.actual_offering_id}",
        clean_reason,
    )
    db.commit()
    return {"override_id": ov.override_id, "slot_id": ov.slot_id, "status": ov.status, "reason": ov.reason}


@router.get("/me/today")
def my_today(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    target_date: date | None = None,
    batch: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    ist_now = datetime.now(ZoneInfo(TIMEZONE))
    day = target_date or ist_now.date()
    weekday = day.weekday()
    clean_batch = batch.strip().upper() if batch and batch.strip() else None

    if user.role == "student":
        enrollments = db.query(Student).filter(func.lower(Student.email) == user.email.lower()).all()
        cids = {s.course_id for s in enrollments}
        enrolled_offs = db.query(CourseOffering).filter(CourseOffering.course_id.in_(cids)).all() if cids else []
        # Sem III B cohort students receive the full Sem III B timetable for their section
        cohort_offs = (
            db.query(CourseOffering)
            .filter(CourseOffering.term == TERM, CourseOffering.section == SECTION)
            .all()
        )
        if any(o.term == TERM and o.section == SECTION for o in enrolled_offs) or (
            cohort_offs and not enrolled_offs
        ):
            off_map = {o.offering_id: o for o in cohort_offs}
            for o in enrolled_offs:
                off_map[o.offering_id] = o
            offerings = list(off_map.values())
        elif enrolled_offs:
            offerings = enrolled_offs
        else:
            offerings = cohort_offs
    elif user.role == "faculty":
        offerings = db.query(CourseOffering).filter(CourseOffering.faculty_id == user.user_id).all()
    else:
        offerings = db.query(CourseOffering).all()

    off_ids = {o.offering_id for o in offerings}
    slots = (
        db.query(TimetableSlot)
        .filter(TimetableSlot.weekday == weekday)
        .order_by(TimetableSlot.period_start.asc(), TimetableSlot.slot_id.asc())
        .all()
    )
    overrides = (
        db.query(ScheduleOverride)
        .filter(ScheduleOverride.date == day, ScheduleOverride.status.in_(["Active", "Completed"]))
        .all()
    )
    ov_by_slot = {o.slot_id: o for o in overrides}

    raw_items: list[dict[str, Any]] = []
    for sl in slots:
        if clean_batch and sl.batch and sl.batch.upper() != clean_batch:
            continue
        ov = ov_by_slot.get(sl.slot_id)
        eff_off_id = ov.actual_offering_id if ov else sl.offering_id
        eff_fac_id = ov.actual_faculty_id if ov else sl.default_faculty_id
        eff_period = ov.actual_period if ov else sl.period_start
        span = max(0, sl.period_end - sl.period_start)
        eff_end = min(8, eff_period + span) if ov else sl.period_end

        if eff_off_id not in off_ids and sl.offering_id not in off_ids and user.role not in ("admin", "hod"):
            continue

        off = db.get(CourseOffering, eff_off_id)
        course = db.get(Course, off.course_id) if off else None
        fac = db.get(User, eff_fac_id)
        orig_off = db.get(CourseOffering, sl.offering_id)
        orig_course = db.get(Course, orig_off.course_id) if orig_off else None
        meta = _course_display_meta(course, fac)
        start_time, end_time, display_time = _slot_times(eff_period, eff_end)

        raw_items.append({
            "slot_id": sl.slot_id,
            "date": day.isoformat(),
            "period": eff_period,
            "period_start": eff_period,
            "period_end": eff_end,
            "is_lab": bool(sl.is_lab),
            "room": sl.room or DEFAULT_ROOM,
            "offering_id": eff_off_id,
            "course_id": course.course_id if course else None,
            "course_code": course.course_code if course else "",
            "course_name": course.course_name if course else "",
            "display_code": meta["display_code"],
            "short_label": meta["short_label"],
            "category": meta["category"],
            "staff_display": meta["staff_display"],
            "actual_faculty_id": eff_fac_id,
            "actual_faculty_name": fac.name if fac else "",
            "start_time": start_time,
            "end_time": end_time,
            "display_time": display_time,
            "batch": sl.batch,
            "is_merged_lab": False,
            "sub_sessions": [],
            "is_swapped": bool(ov),
            "original_slot": {
                "period_start": sl.period_start,
                "period_end": sl.period_end,
                "course_code": orig_course.course_code if orig_course else "",
                "default_faculty_id": sl.default_faculty_id,
            } if ov else None,
            "swap_reason": ov.reason if ov else None,
        })

    merged = _merge_concurrent_slots(raw_items, allow_merge=(clean_batch is None))

    current_period_no: int | None = None
    if day == ist_now.date():
        hhmm = ist_now.strftime("%H:%M")
        for p in PERIOD_DEFINITIONS:
            if str(p["start_time"]) <= hhmm < str(p["end_time"]):
                current_period_no = int(p["period_no"])
                break

    return {
        "date": day.isoformat(),
        "weekday": weekday,
        "institution": INSTITUTION,
        "department": DEPARTMENT,
        "department_full": DEPARTMENT_FULL,
        "section": SECTION,
        "room": DEFAULT_ROOM,
        "wef": WEF,
        "wef_display": WEF_DISPLAY,
        "timezone": TIMEZONE,
        "current_period_no": current_period_no,
        "breaks": BREAK_DEFINITIONS,
        "periods": merged,
    }


@router.get("/timetable/weekly")
def weekly_timetable(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
    batch: Annotated[str | None, Query()] = None,
    course_id: Annotated[int | None, Query()] = None,
) -> dict[str, Any]:
    clean_batch = batch.strip().upper() if batch and batch.strip() else None

    cohort_offs = (
        db.query(CourseOffering)
        .filter(CourseOffering.term == TERM, CourseOffering.section == SECTION)
        .all()
    )
    if not cohort_offs:
        cohort_offs = db.query(CourseOffering).all()

    off_by_id = {o.offering_id: o for o in cohort_offs}
    course_ids = {o.course_id for o in cohort_offs}
    course_by_id = {
        c.course_id: c
        for c in db.query(Course).filter(Course.course_id.in_(course_ids)).all()
    } if course_ids else {}
    fac_ids = {o.faculty_id for o in cohort_offs}
    slots = (
        db.query(TimetableSlot)
        .filter(TimetableSlot.offering_id.in_(list(off_by_id.keys())))
        .order_by(TimetableSlot.weekday.asc(), TimetableSlot.period_start.asc(), TimetableSlot.slot_id.asc())
        .all()
    ) if off_by_id else []
    fac_ids |= {sl.default_faculty_id for sl in slots}
    fac_by_id = {
        u.user_id: u
        for u in db.query(User).filter(User.user_id.in_(fac_ids)).all()
    } if fac_ids else {}

    day_buckets: dict[str, list[dict[str, Any]]] = {str(d): [] for d in range(6)}
    for sl in slots:
        if sl.weekday < 0 or sl.weekday > 5:
            continue
        off = off_by_id.get(sl.offering_id)
        if not off:
            continue
        if course_id is not None and off.course_id != course_id:
            continue
        if clean_batch and sl.batch and sl.batch.upper() != clean_batch:
            continue
        course = course_by_id.get(off.course_id)
        fac = fac_by_id.get(sl.default_faculty_id)
        meta = _course_display_meta(course, fac)
        start_time, end_time, display_time = _slot_times(sl.period_start, sl.period_end)

        day_buckets[str(sl.weekday)].append({
            "slot_id": sl.slot_id,
            "weekday": sl.weekday,
            "period": sl.period_start,
            "period_start": sl.period_start,
            "period_end": sl.period_end,
            "is_lab": bool(sl.is_lab),
            "room": sl.room or DEFAULT_ROOM,
            "offering_id": sl.offering_id,
            "course_id": course.course_id if course else None,
            "course_code": course.course_code if course else "",
            "course_name": course.course_name if course else "",
            "display_code": meta["display_code"],
            "short_label": meta["short_label"],
            "category": meta["category"],
            "staff_display": meta["staff_display"],
            "faculty_id": sl.default_faculty_id,
            "faculty_name": fac.name if fac else "",
            "start_time": start_time,
            "end_time": end_time,
            "display_time": display_time,
            "batch": sl.batch,
            "notes": sl.notes,
            "is_merged_lab": False,
            "sub_sessions": [],
        })

    days_out = {
        wd: _merge_concurrent_slots(items, allow_merge=(clean_batch is None))
        for wd, items in day_buckets.items()
    }

    order_index = {subj["course_code"]: idx for idx, subj in enumerate(BITM_SUBJECTS)}
    off_by_course = {o.course_id: o for o in cohort_offs}
    legend = []
    for cid, course in sorted(
        course_by_id.items(),
        key=lambda item: (order_index.get(item[1].course_code, 999), item[1].course_code),
    ):
        fac = fac_by_id.get(course.faculty_id)
        meta = _course_display_meta(course, fac)
        off = off_by_course.get(cid)
        legend.append({
            "course_id": cid,
            "offering_id": off.offering_id if off else None,
            "course_code": course.course_code,
            "display_code": meta["display_code"],
            "course_name": course.course_name,
            "short_label": meta["short_label"],
            "staff_display": meta["staff_display"],
            "category": meta["category"],
        })

    return {
        "institution": INSTITUTION,
        "department": DEPARTMENT,
        "department_full": DEPARTMENT_FULL,
        "academic_year": ACADEMIC_YEAR,
        "branch": BRANCH,
        "semester": SEMESTER,
        "section": SECTION,
        "room": DEFAULT_ROOM,
        "wef": WEF,
        "wef_display": WEF_DISPLAY,
        "timezone": TIMEZONE,
        "periods": PERIOD_DEFINITIONS,
        "breaks": BREAK_DEFINITIONS,
        "days": days_out,
        "subjects_legend": legend,
    }


@router.post("/sessions", status_code=201)
def create_session(
    body: SessionCreateIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    off = db.get(CourseOffering, body.offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    _authorize_offering_actor(db, user, off, body.date)
    if body.status not in ("Scheduled", "Open", "Draft", "Committed", "Locked", "Cancelled"):
        raise HTTPException(400, "Invalid session status")
    sess = ClassSession(
        offering_id=body.offering_id,
        date=body.date,
        period_start=body.period_start,
        period_end=body.period_end,
        actual_faculty_id=user.user_id if user.role == "faculty" else off.faculty_id,
        is_lab=body.is_lab,
        status=body.status,
        policy_version=off.policy_version,
    )
    db.add(sess)
    db.flush()
    write_audit(
        db,
        user,
        "session.create",
        "ClassSession",
        sess.session_id,
        None,
        f"{body.date} P{body.period_start}-{body.period_end} {body.status}",
    )
    db.commit()
    return {
        "session_id": sess.session_id,
        "offering_id": sess.offering_id,
        "course_id": off.course_id,
        "date": sess.date.isoformat(),
        "period_start": sess.period_start,
        "period_end": sess.period_end,
        "status": sess.status,
        "is_lab": sess.is_lab,
    }


@router.post("/sessions/{session_id}/lock")
def lock_session(
    session_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    sess = db.get(ClassSession, session_id)
    if not sess:
        raise HTTPException(404, "Session not found")
    off = db.get(CourseOffering, sess.offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    _authorize_offering_actor(db, user, off, sess.date, sess.session_id)
    old_st = sess.status
    sess.status = "Locked"
    db.query(Attendance).filter(
        Attendance.course_id == off.course_id,
        Attendance.date == sess.date,
        Attendance.period >= sess.period_start,
        Attendance.period <= sess.period_end,
    ).update({"is_locked": True}, synchronize_session=False)
    write_audit(db, user, "session.lock", "ClassSession", session_id, old_st, "Locked")
    db.commit()
    return {"session_id": session_id, "status": "Locked"}


@router.get("/sessions/{session_id}/attendance")
def get_session_attendance(
    session_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any] | list[dict[str, Any]]:
    sess = db.get(ClassSession, session_id)
    if not sess:
        raise HTTPException(404, "Session not found")
    off = db.get(CourseOffering, sess.offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    if user.role == "student":
        me = db.query(Student).filter(
            Student.course_id == off.course_id,
            func.lower(Student.email) == user.email.lower(),
        ).first()
        if not me:
            raise HTTPException(403, "Forbidden")
        recs = db.query(Attendance).filter(
            Attendance.course_id == off.course_id,
            Attendance.student_id == me.student_id,
            Attendance.date == sess.date,
            Attendance.period == sess.period_start,
        ).all()
        return [
            {
                "attendance_id": r.attendance_id,
                "student_id": me.student_id,
                "usn": me.usn,
                "status": r.status,
                "is_locked": r.is_locked,
            }
            for r in recs
        ]

    _authorize_offering_actor(db, user, off, sess.date, sess.session_id)
    roster = db.query(Student).filter(Student.course_id == off.course_id).order_by(Student.usn).all()
    att_map = {
        r.student_id: r
        for r in db.query(Attendance).filter(
            Attendance.course_id == off.course_id,
            Attendance.date == sess.date,
            Attendance.period == sess.period_start,
        ).all()
    }
    return {
        "session_id": session_id,
        "status": sess.status,
        "date": sess.date.isoformat(),
        "rows": [
            {
                "student_id": s.student_id,
                "usn": s.usn,
                "name": s.name,
                "attendance_id": att_map[s.student_id].attendance_id if s.student_id in att_map else None,
                "status": att_map[s.student_id].status if s.student_id in att_map else "Unmarked",
                "is_locked": att_map[s.student_id].is_locked if s.student_id in att_map else False,
            }
            for s in roster
        ],
    }


@router.post("/sessions/{session_id}/attendance-imports/preview")
async def preview_attendance_import(
    session_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
    file: Annotated[UploadFile | None, File()] = None,
    raw_text: Annotated[str | None, Form()] = None,
) -> dict[str, Any]:
    sess = db.get(ClassSession, session_id)
    if not sess:
        raise HTTPException(404, "Session not found")
    if (
        sess.status == "Locked"
        and user.role not in ("admin", "hod")
        and not _has_active_delegation(db, user, sess.offering_id, sess.date, sess.session_id)
    ):
        raise HTTPException(403, "Session is locked")
    off = db.get(CourseOffering, sess.offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    _authorize_offering_actor(db, user, off, sess.date, sess.session_id)

    if file is not None:
        raw = await file.read()
        fname = file.filename or "upload"
    elif raw_text is not None:
        raw = raw_text.encode("utf-8")
        fname = "pasted.txt"
    else:
        raise HTTPException(400, "Provide either a file upload or raw_text")

    roster = db.query(Student).filter(Student.course_id == off.course_id).order_by(Student.usn).all()
    if not roster:
        raise HTTPException(400, "Course roster is empty")

    try:
        parsed = import_pipeline.parse_attendance_source(raw, fname, roster, override_text=raw_text)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None

    preview_id = str(uuid.uuid4())
    imp = AttendanceImport(
        preview_id=preview_id,
        session_id=session_id,
        actor_id=user.user_id,
        source_type=str(parsed["source_type"])[:20],
        file_hash=str(parsed["file_hash"]),
        parser_version=str(parsed["parser_version"]),
        detected_mode=str(parsed["detected_mode"]),
        payload_json=json.dumps(parsed),
        can_commit=bool(parsed["can_commit"]),
        expires_at=datetime.now(UTC) + timedelta(minutes=30),
    )
    db.add(imp)
    db.commit()
    return {"preview_id": preview_id, "session_id": session_id, "expires_in_minutes": 30, **parsed}


@router.post("/attendance-imports/{preview_id}/commit")
def commit_attendance_import(
    preview_id: str,
    body: CommitImportIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    imp = db.get(AttendanceImport, preview_id)
    if not imp:
        raise HTTPException(404, "Preview not found")

    # Idempotent replay guard
    existing_idem = db.query(AttendanceImport).filter(
        AttendanceImport.idempotency_key == body.idempotency_key
    ).first()
    if existing_idem and existing_idem.committed_at is not None:
        return {
            "status": "already_committed",
            "preview_id": existing_idem.preview_id,
            "session_id": existing_idem.session_id,
        }

    if _ensure_tz(imp.expires_at) < datetime.now(UTC):
        raise HTTPException(410, "Preview has expired; upload again")

    sess = db.get(ClassSession, imp.session_id)
    if not sess:
        raise HTTPException(404, "Session not found")
    off = db.get(CourseOffering, sess.offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    _authorize_offering_actor(db, user, off, sess.date, sess.session_id)

    if (
        sess.status == "Locked"
        and user.role != "admin"
        and not _has_active_delegation(db, user, off.offering_id, sess.date, sess.session_id)
    ):
        raise HTTPException(403, "Session is locked; historical change requires HOD or scoped delegation")

    payload = json.loads(imp.payload_json)
    if payload["conflicts"] or payload["duplicates"] or payload["detected_mode"] == "conflict":
        raise HTTPException(400, "Resolve duplicates and conflicts before committing")

    roster = db.query(Student).filter(Student.course_id == off.course_id).all()
    roster_ids = {s.student_id for s in roster}

    resolved_rows = list(payload["rows"])
    unresolved = []
    for amb in payload["ambiguous"]:
        tok = amb["source_token"]
        chosen_sid = body.resolutions.get(tok)
        cand_ids = {c["student_id"] for c in amb["candidates"]}
        if chosen_sid and chosen_sid in cand_ids:
            chosen = next(c for c in amb["candidates"] if c["student_id"] == chosen_sid)
            resolved_rows.append({
                "source_token": tok,
                "student_id": chosen["student_id"],
                "usn": chosen["usn"],
                "name": chosen["name"],
                "proposed_status": amb["proposed_status"],
            })
        else:
            unresolved.append(tok)

    if unresolved:
        raise HTTPException(400, f"Unresolved ambiguous identifiers: {', '.join(unresolved)}")

    status_by_sid: dict[int, str] = {}
    for row in resolved_rows:
        sid = row["student_id"]
        if sid not in roster_ids:
            raise HTTPException(400, f"Student {sid} not enrolled in offering roster")
        if sid in status_by_sid:
            raise HTTPException(400, f"Duplicate resolved student {row['usn']}")
        status_by_sid[sid] = row["proposed_status"]

    mode = payload["detected_mode"]
    if body.complete_list_confirmed:
        complement = "Present" if mode == "absent-list" else ("Absent" if mode == "present-list" else None)
        if complement:
            for sid in roster_ids:
                if sid not in status_by_sid:
                    status_by_sid[sid] = complement

    if not status_by_sid:
        raise HTTPException(400, "No rows to write; commit aborted")

    committed = 0
    present_total = 0
    absent_total = 0
    for sid, st in status_by_sid.items():
        if st in ("Present", "Late", "On Duty"):
            present_total += 1
        elif st == "Absent":
            absent_total += 1
        rec = db.query(Attendance).filter(
            Attendance.student_id == sid,
            Attendance.course_id == off.course_id,
            Attendance.date == sess.date,
            Attendance.period == sess.period_start,
        ).first()
        if rec:
            if rec.status != st:
                db.add(AttendanceAuditLog(
                    attendance_id=rec.attendance_id,
                    student_id=sid,
                    course_id=off.course_id,
                    old_status=rec.status,
                    new_status=st,
                    reason=f"Import commit {preview_id[:8]}",
                    editor_id=user.user_id,
                    editor_name=user.name,
                ))
                rec.status = st
        else:
            db.add(Attendance(
                student_id=sid,
                course_id=off.course_id,
                date=sess.date,
                period=sess.period_start,
                status=st,
            ))
        committed += 1

    sess.status = "Committed"
    imp.idempotency_key = body.idempotency_key
    imp.committed_at = datetime.now(UTC)
    write_audit(
        db,
        user,
        "attendance_import.commit",
        "ClassSession",
        sess.session_id,
        None,
        f"rows={committed},complete={body.complete_list_confirmed}",
    )
    db.commit()

    unmarked = max(0, len(roster_ids) - len(status_by_sid))
    return {
        "session_id": sess.session_id,
        "committed_count": committed,
        "unmarked_count": unmarked,
        "present_total": present_total,
        "absent_total": absent_total,
        "warnings": [f"{len(payload['unmatched'])} unmatched identifiers skipped"] if payload["unmatched"] else [],
        "student_view_updated_at": datetime.now(UTC).isoformat(),
    }


@router.post("/delegations", status_code=201)
def grant_delegation(
    body: DelegationIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("admin"))],
) -> dict[str, Any]:
    fac = db.get(User, body.faculty_id)
    if not fac or fac.role != "faculty":
        raise HTTPException(404, "Target faculty user not found")
    off = db.get(CourseOffering, body.offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    clean_reason = sanitize_text(body.reason, max_len=240)
    deleg = DelegatedEditPermission(
        faculty_id=body.faculty_id,
        offering_id=body.offering_id,
        session_id=body.session_id,
        date_from=body.date_from,
        date_to=body.date_to,
        expires_at=datetime.now(UTC) + timedelta(hours=body.hours),
        reason=clean_reason,
        status="Granted",
        granted_by_id=user.user_id,
    )
    db.add(deleg)
    db.flush()
    write_audit(
        db,
        user,
        "delegation.grant",
        "DelegatedEditPermission",
        deleg.delegation_id,
        None,
        f"fac:{fac.user_id}:off:{off.offering_id}",
        clean_reason,
    )
    db.commit()
    return {
        "delegation_id": deleg.delegation_id,
        "status": "Granted",
        "expires_at": deleg.expires_at.isoformat(),
    }


@router.post("/delegations/{delegation_id}/revoke")
def revoke_delegation(
    delegation_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("admin"))],
) -> dict[str, Any]:
    deleg = db.get(DelegatedEditPermission, delegation_id)
    if not deleg:
        raise HTTPException(404, "Delegation not found")
    old = deleg.status
    deleg.status = "Revoked"
    write_audit(db, user, "delegation.revoke", "DelegatedEditPermission", delegation_id, old, "Revoked")
    db.commit()
    return {"delegation_id": delegation_id, "status": "Revoked"}


@router.post("/attendance/{attendance_id}/correction-requests", status_code=201)
def submit_attendance_correction(
    attendance_id: int,
    body: CorrectionReqIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    rec = db.get(Attendance, attendance_id)
    if not rec:
        raise HTTPException(404, "Attendance record not found")
    if body.requested_status not in ("Present", "Absent", "Late", "On Duty", "Excused"):
        raise HTTPException(400, "Invalid attendance status")

    st = db.get(Student, rec.student_id)
    if user.role == "student" and (not st or (st.email or "").lower() != user.email.lower()):
        raise HTTPException(403, "Students may only request corrections for their own attendance")
    if user.role == "faculty":
        off = db.query(CourseOffering).filter(CourseOffering.course_id == rec.course_id).first()
        if not off or off.faculty_id != user.user_id:
            raise HTTPException(403, "Not assigned to this course")

    clean_reason = sanitize_text(body.reason, max_len=240)
    cr = AttendanceCorrectionRequest(
        attendance_id=attendance_id,
        student_id=rec.student_id,
        course_id=rec.course_id,
        current_status=rec.status,
        requested_status=body.requested_status,
        reason=clean_reason,
        status="Submitted",
        requested_by_id=user.user_id,
    )
    db.add(cr)
    db.flush()
    write_audit(
        db,
        user,
        "attendance_correction.submit",
        "AttendanceCorrectionRequest",
        cr.request_id,
        rec.status,
        body.requested_status,
        clean_reason,
    )
    db.commit()
    return {
        "request_id": cr.request_id,
        "status": cr.status,
        "current_status": cr.current_status,
        "requested_status": cr.requested_status,
    }


@router.post("/correction-requests/{request_id}/decision")
def decide_attendance_correction(
    request_id: int,
    body: CorrectionDecisionIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    cr = db.get(AttendanceCorrectionRequest, request_id)
    if not cr:
        raise HTTPException(404, "Correction request not found")
    if cr.status not in ("Submitted", "Under review"):
        raise HTTPException(400, "Correction request already resolved")

    rec = db.get(Attendance, cr.attendance_id)
    if not rec:
        raise HTTPException(404, "Attendance record not found")
    if user.role == "faculty":
        off = db.query(CourseOffering).filter(CourseOffering.course_id == cr.course_id).first()
        if not off or not _has_active_delegation(db, user, off.offering_id, rec.date):
            raise HTTPException(403, "Only HOD or a delegated faculty member may approve historical attendance corrections")

    dec = body.decision.lower()
    if dec not in ("approve", "reject"):
        raise HTTPException(400, "decision must be 'approve' or 'reject'")

    cr.reviewed_by_id = user.user_id
    cr.review_note = sanitize_text(body.note, max_len=240)
    cr.reviewed_at = datetime.now(UTC)

    if dec == "approve":
        old_val = rec.status
        rec.status = cr.requested_status
        cr.status = "Approved"
        db.add(AttendanceAuditLog(
            attendance_id=rec.attendance_id,
            student_id=rec.student_id,
            course_id=rec.course_id,
            old_status=old_val,
            new_status=cr.requested_status,
            reason=f"HOD Correction Approved: {cr.reason}",
            editor_id=user.user_id,
            editor_name=user.name,
        ))
        write_audit(
            db,
            user,
            "attendance_correction.approve",
            "Attendance",
            rec.attendance_id,
            old_val,
            cr.requested_status,
            cr.reason,
        )
    else:
        cr.status = "Rejected"
        write_audit(
            db,
            user,
            "attendance_correction.reject",
            "AttendanceCorrectionRequest",
            cr.request_id,
            cr.current_status,
            "Rejected",
            cr.review_note or cr.reason,
        )

    db.commit()
    return {"request_id": cr.request_id, "status": cr.status, "new_attendance_status": rec.status}
