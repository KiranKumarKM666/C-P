"""Phase 2: Timetable, 8-period sessions, schedule overrides, import preview/commit, delegations & corrections."""
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import get_current_user, require_role
from ..database import get_db
from ..models import (
    Attendance, AttendanceAuditLog, AttendanceCorrectionRequest, AttendanceImport,
    ClassSession, Course, CourseOffering, DelegatedEditPermission, ScheduleOverride,
    Student, TimetableSlot, User,
)
from ..services import import_pipeline, policy_calc
from .phase1_academic import write_audit

router = APIRouter(tags=["phase2-schedule-attendance"])
STAFF = ("faculty", "admin")


class TimetableSlotIn(BaseModel):
    offering_id: int
    weekday: int = Field(ge=0, le=6)
    period_start: int = Field(ge=1, le=8)
    period_end: int = Field(ge=1, le=8)
    room: str = "LH-101"
    default_faculty_id: Optional[int] = None
    is_lab: bool = False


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
    resolutions: Dict[str, int] = Field(default_factory=dict)  # source_token -> student_id
    idempotency_key: str = Field(min_length=6)


class DelegationIn(BaseModel):
    faculty_id: int
    offering_id: int
    session_id: Optional[int] = None
    date_from: date
    date_to: date
    hours: int = Field(default=24, ge=1, le=72)
    reason: str = Field(min_length=3)


class CorrectionReqIn(BaseModel):
    requested_status: str
    reason: str = Field(min_length=3)


class CorrectionDecisionIn(BaseModel):
    decision: str  # "approve" | "reject"
    note: Optional[str] = None


def _ensure_tz(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _has_active_delegation(db: Session, user: User, offering_id: int, session_date: date, session_id: Optional[int] = None) -> bool:
    now = datetime.now(timezone.utc)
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


def _authorize_offering_actor(db: Session, user: User, offering: CourseOffering, target_date: date, session_id: Optional[int] = None):
    if user.role in ("admin", "hod"):
        return
    if user.role == "faculty":
        if offering.faculty_id == user.user_id:
            return
        if _has_active_delegation(db, user, offering.offering_id, target_date, session_id):
            return
    raise HTTPException(403, "Not authorized for this course offering or session")


@router.post("/timetable-slots", status_code=201)
def create_slot(body: TimetableSlotIn, db: Session = Depends(get_db), user: User = Depends(require_role("admin"))):
    if body.period_end < body.period_start:
        raise HTTPException(400, "period_end must be >= period_start")
    off = db.get(CourseOffering, body.offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    fid = body.default_faculty_id or off.faculty_id
    conflict = db.query(TimetableSlot).filter(
        TimetableSlot.weekday == body.weekday,
        TimetableSlot.default_faculty_id == fid,
        TimetableSlot.period_start <= body.period_end,
        TimetableSlot.period_end >= body.period_start,
    ).first()
    if conflict:
        raise HTTPException(409, "Faculty already scheduled in overlapping period on this weekday")
    slot = TimetableSlot(
        offering_id=body.offering_id, weekday=body.weekday,
        period_start=body.period_start, period_end=body.period_end,
        room=body.room, default_faculty_id=fid, is_lab=body.is_lab,
    )
    db.add(slot)
    db.flush()
    write_audit(db, user, "timetable_slot.create", "TimetableSlot", slot.slot_id, None, f"W{body.weekday} P{body.period_start}-{body.period_end}")
    db.commit()
    return {"slot_id": slot.slot_id, "offering_id": slot.offering_id, "period_start": slot.period_start, "period_end": slot.period_end}


@router.post("/schedule-overrides", status_code=201)
def create_override(body: ScheduleOverrideIn, db: Session = Depends(get_db), user: User = Depends(require_role(*STAFF))):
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

    ov = ScheduleOverride(
        slot_id=body.slot_id, date=body.date, actual_period=body.actual_period,
        actual_offering_id=body.actual_offering_id, actual_faculty_id=body.actual_faculty_id,
        reason=body.reason, status="Active", approved_by_id=user.user_id,
    )
    db.add(ov)
    db.flush()
    write_audit(db, user, "schedule.override", "ScheduleOverride", ov.override_id, f"slot:{slot.slot_id}:P{slot.period_start}", f"P{body.actual_period}:off:{body.actual_offering_id}", body.reason)
    db.commit()
    return {"override_id": ov.override_id, "slot_id": ov.slot_id, "status": ov.status, "reason": ov.reason}


@router.get("/me/today")
def my_today(target_date: Optional[date] = None, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    day = target_date or datetime.now(timezone.utc).date()
    weekday = day.weekday()

    if user.role == "student":
        enrollments = db.query(Student).filter(Student.email == user.email).all()
        cids = {s.course_id for s in enrollments}
        offerings = db.query(CourseOffering).filter(CourseOffering.course_id.in_(cids)).all() if cids else []
    elif user.role == "faculty":
        offerings = db.query(CourseOffering).filter(CourseOffering.faculty_id == user.user_id).all()
    else:
        offerings = db.query(CourseOffering).all()

    off_ids = {o.offering_id for o in offerings}
    slots = db.query(TimetableSlot).filter(TimetableSlot.weekday == weekday).order_by(TimetableSlot.period_start.asc()).all()
    overrides = db.query(ScheduleOverride).filter(ScheduleOverride.date == day, ScheduleOverride.status.in_(["Active", "Completed"])).all()
    ov_by_slot = {o.slot_id: o for o in overrides}

    out = []
    for sl in slots:
        ov = ov_by_slot.get(sl.slot_id)
        eff_off_id = ov.actual_offering_id if ov else sl.offering_id
        eff_fac_id = ov.actual_faculty_id if ov else sl.default_faculty_id
        eff_period = ov.actual_period if ov else sl.period_start
        if eff_off_id not in off_ids and sl.offering_id not in off_ids and user.role not in ("admin", "hod"):
            continue
        off = db.get(CourseOffering, eff_off_id)
        course = db.get(Course, off.course_id) if off else None
        fac = db.get(User, eff_fac_id)
        orig_off = db.get(CourseOffering, sl.offering_id)
        orig_course = db.get(Course, orig_off.course_id) if orig_off else None
        out.append({
            "slot_id": sl.slot_id,
            "date": day.isoformat(),
            "period": eff_period,
            "period_start": eff_period,
            "period_end": sl.period_end if not ov else eff_period,
            "is_lab": sl.is_lab,
            "room": sl.room,
            "offering_id": eff_off_id,
            "course_code": course.course_code if course else "",
            "course_name": course.course_name if course else "",
            "actual_faculty_id": eff_fac_id,
            "actual_faculty_name": fac.name if fac else "",
            "is_swapped": bool(ov),
            "original_slot": {
                "period_start": sl.period_start,
                "period_end": sl.period_end,
                "course_code": orig_course.course_code if orig_course else "",
                "default_faculty_id": sl.default_faculty_id,
            } if ov else None,
            "swap_reason": ov.reason if ov else None,
        })
    return {"date": day.isoformat(), "weekday": weekday, "periods": sorted(out, key=lambda x: x["period"])}


@router.post("/sessions", status_code=201)
def create_session(body: SessionCreateIn, db: Session = Depends(get_db), user: User = Depends(require_role(*STAFF))):
    off = db.get(CourseOffering, body.offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    _authorize_offering_actor(db, user, off, body.date)
    if body.status not in ("Scheduled", "Open", "Draft", "Committed", "Locked", "Cancelled"):
        raise HTTPException(400, "Invalid session status")
    sess = ClassSession(
        offering_id=body.offering_id, date=body.date,
        period_start=body.period_start, period_end=body.period_end,
        actual_faculty_id=user.user_id if user.role == "faculty" else off.faculty_id,
        is_lab=body.is_lab, status=body.status, policy_version=off.policy_version,
    )
    db.add(sess)
    db.flush()
    write_audit(db, user, "session.create", "ClassSession", sess.session_id, None, f"{body.date} P{body.period_start}-{body.period_end} {body.status}")
    db.commit()
    return {
        "session_id": sess.session_id, "offering_id": sess.offering_id, "course_id": off.course_id,
        "date": sess.date.isoformat(), "period_start": sess.period_start, "period_end": sess.period_end,
        "status": sess.status, "is_lab": sess.is_lab,
    }


@router.post("/sessions/{session_id}/lock")
def lock_session(session_id: int, db: Session = Depends(get_db), user: User = Depends(require_role(*STAFF))):
    sess = db.get(ClassSession, session_id)
    if not sess:
        raise HTTPException(404, "Session not found")
    off = db.get(CourseOffering, sess.offering_id)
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
def get_session_attendance(session_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    sess = db.get(ClassSession, session_id)
    if not sess:
        raise HTTPException(404, "Session not found")
    off = db.get(CourseOffering, sess.offering_id)
    if user.role == "student":
        me = db.query(Student).filter(Student.course_id == off.course_id, Student.email == user.email).first()
        if not me:
            raise HTTPException(403, "Forbidden")
        recs = db.query(Attendance).filter(
            Attendance.course_id == off.course_id, Attendance.student_id == me.student_id,
            Attendance.date == sess.date, Attendance.period == sess.period_start,
        ).all()
        return [{"attendance_id": r.attendance_id, "student_id": me.student_id, "usn": me.usn, "status": r.status, "is_locked": r.is_locked} for r in recs]

    _authorize_offering_actor(db, user, off, sess.date, sess.session_id)
    roster = db.query(Student).filter(Student.course_id == off.course_id).order_by(Student.usn).all()
    att_map = {
        r.student_id: r for r in db.query(Attendance).filter(
            Attendance.course_id == off.course_id,
            Attendance.date == sess.date,
            Attendance.period == sess.period_start,
        ).all()
    }
    return {
        "session_id": session_id, "status": sess.status, "date": sess.date.isoformat(),
        "rows": [{
            "student_id": s.student_id, "usn": s.usn, "name": s.name,
            "attendance_id": att_map[s.student_id].attendance_id if s.student_id in att_map else None,
            "status": att_map[s.student_id].status if s.student_id in att_map else "Unmarked",
            "is_locked": att_map[s.student_id].is_locked if s.student_id in att_map else False,
        } for s in roster],
    }


@router.post("/sessions/{session_id}/attendance-imports/preview")
async def preview_attendance_import(
    session_id: int,
    file: Optional[UploadFile] = File(None),
    raw_text: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    user: User = Depends(require_role(*STAFF)),
):
    sess = db.get(ClassSession, session_id)
    if not sess:
        raise HTTPException(404, "Session not found")
    if sess.status == "Locked" and user.role != "admin" and not _has_active_delegation(db, user, sess.offering_id, sess.date, sess.session_id):
        raise HTTPException(403, "Session is locked")
    off = db.get(CourseOffering, sess.offering_id)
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
        raise HTTPException(400, str(exc))

    preview_id = str(uuid.uuid4())
    imp = AttendanceImport(
        preview_id=preview_id,
        session_id=session_id,
        actor_id=user.user_id,
        source_type=parsed["source_type"][:20],
        file_hash=parsed["file_hash"],
        parser_version=parsed["parser_version"],
        detected_mode=parsed["detected_mode"],
        payload_json=json.dumps(parsed),
        can_commit=parsed["can_commit"],
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
    )
    db.add(imp)
    db.commit()
    return {"preview_id": preview_id, "session_id": session_id, "expires_in_minutes": 30, **parsed}


@router.post("/attendance-imports/{preview_id}/commit")
def commit_attendance_import(preview_id: str, body: CommitImportIn, db: Session = Depends(get_db), user: User = Depends(require_role(*STAFF))):
    imp = db.get(AttendanceImport, preview_id)
    if not imp:
        raise HTTPException(404, "Preview not found")

    # Idempotent replay guard
    existing_idem = db.query(AttendanceImport).filter(AttendanceImport.idempotency_key == body.idempotency_key).first()
    if existing_idem and existing_idem.committed_at is not None:
        return {"status": "already_committed", "preview_id": existing_idem.preview_id, "session_id": existing_idem.session_id}

    if _ensure_tz(imp.expires_at) < datetime.now(timezone.utc):
        raise HTTPException(410, "Preview has expired; upload again")

    sess = db.get(ClassSession, imp.session_id)
    off = db.get(CourseOffering, sess.offering_id)
    _authorize_offering_actor(db, user, off, sess.date, sess.session_id)

    if sess.status == "Locked" and user.role != "admin" and not _has_active_delegation(db, user, off.offering_id, sess.date, sess.session_id):
        raise HTTPException(403, "Session is locked; historical change requires HOD or scoped delegation")

    payload = json.loads(imp.payload_json)
    if payload["conflicts"] or payload["duplicates"] or payload["detected_mode"] == "conflict":
        raise HTTPException(400, "Resolve duplicates and conflicts before committing")

    roster = db.query(Student).filter(Student.course_id == off.course_id).all()
    roster_ids = {s.student_id for s in roster}

    # Resolve any ambiguous items using explicit resolutions from faculty
    resolved_rows = list(payload["rows"])
    unresolved = []
    for amb in payload["ambiguous"]:
        tok = amb["source_token"]
        chosen_sid = body.resolutions.get(tok)
        cand_ids = {c["student_id"] for c in amb["candidates"]}
        if chosen_sid and chosen_sid in cand_ids:
            chosen = next(c for c in amb["candidates"] if c["student_id"] == chosen_sid)
            resolved_rows.append({
                "source_token": tok, "student_id": chosen["student_id"], "usn": chosen["usn"],
                "name": chosen["name"], "proposed_status": amb["proposed_status"],
            })
        else:
            unresolved.append(tok)

    if unresolved:
        raise HTTPException(400, f"Unresolved ambiguous identifiers: {', '.join(unresolved)}")

    status_by_sid = {}
    for row in resolved_rows:
        sid = row["student_id"]
        if sid not in roster_ids:
            raise HTTPException(400, f"Student {sid} not enrolled in offering roster")
        if sid in status_by_sid:
            raise HTTPException(400, f"Duplicate resolved student {row['usn']}")
        status_by_sid[sid] = row["proposed_status"]

    # Teacher-controlled complete-list declaration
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
            Attendance.student_id == sid, Attendance.course_id == off.course_id,
            Attendance.date == sess.date, Attendance.period == sess.period_start,
        ).first()
        if rec:
            if rec.status != st:
                db.add(AttendanceAuditLog(
                    attendance_id=rec.attendance_id, student_id=sid, course_id=off.course_id,
                    old_status=rec.status, new_status=st, reason=f"Import commit {preview_id[:8]}",
                    editor_id=user.user_id, editor_name=user.name,
                ))
                rec.status = st
        else:
            db.add(Attendance(
                student_id=sid, course_id=off.course_id,
                date=sess.date, period=sess.period_start, status=st,
            ))
        committed += 1

    sess.status = "Committed"
    imp.idempotency_key = body.idempotency_key
    imp.committed_at = datetime.now(timezone.utc)
    write_audit(db, user, "attendance_import.commit", "ClassSession", sess.session_id, None, f"rows={committed},complete={body.complete_list_confirmed}")
    db.commit()

    unmarked = max(0, len(roster_ids) - len(status_by_sid))
    return {
        "session_id": sess.session_id,
        "committed_count": committed,
        "unmarked_count": unmarked,
        "present_total": present_total,
        "absent_total": absent_total,
        "warnings": [f"{len(payload['unmatched'])} unmatched identifiers skipped"] if payload["unmatched"] else [],
        "student_view_updated_at": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/delegations", status_code=201)
def grant_delegation(body: DelegationIn, db: Session = Depends(get_db), user: User = Depends(require_role("admin"))):
    # Strict non-transferable: ONLY HOD (admin) can grant delegations; faculty cannot re-delegate
    fac = db.get(User, body.faculty_id)
    if not fac or fac.role != "faculty":
        raise HTTPException(404, "Target faculty user not found")
    off = db.get(CourseOffering, body.offering_id)
    if not off:
        raise HTTPException(404, "Offering not found")
    deleg = DelegatedEditPermission(
        faculty_id=body.faculty_id, offering_id=body.offering_id, session_id=body.session_id,
        date_from=body.date_from, date_to=body.date_to,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=body.hours),
        reason=body.reason, status="Granted", granted_by_id=user.user_id,
    )
    db.add(deleg)
    db.flush()
    write_audit(db, user, "delegation.grant", "DelegatedEditPermission", deleg.delegation_id, None, f"fac:{fac.user_id}:off:{off.offering_id}", body.reason)
    db.commit()
    return {"delegation_id": deleg.delegation_id, "status": "Granted", "expires_at": deleg.expires_at.isoformat()}


@router.post("/delegations/{delegation_id}/revoke")
def revoke_delegation(delegation_id: int, db: Session = Depends(get_db), user: User = Depends(require_role("admin"))):
    deleg = db.get(DelegatedEditPermission, delegation_id)
    if not deleg:
        raise HTTPException(404, "Delegation not found")
    old = deleg.status
    deleg.status = "Revoked"
    write_audit(db, user, "delegation.revoke", "DelegatedEditPermission", delegation_id, old, "Revoked")
    db.commit()
    return {"delegation_id": delegation_id, "status": "Revoked"}


@router.post("/attendance/{attendance_id}/correction-requests", status_code=201)
def submit_attendance_correction(attendance_id: int, body: CorrectionReqIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rec = db.get(Attendance, attendance_id)
    if not rec:
        raise HTTPException(404, "Attendance record not found")
    if body.requested_status not in ("Present", "Absent", "Late", "On Duty", "Excused"):
        raise HTTPException(400, "Invalid attendance status")

    st = db.get(Student, rec.student_id)
    if user.role == "student" and (not st or st.email.lower() != user.email.lower()):
        raise HTTPException(403, "Students may only request corrections for their own attendance")
    elif user.role == "faculty":
        off = db.query(CourseOffering).filter(CourseOffering.course_id == rec.course_id).first()
        if not off or off.faculty_id != user.user_id:
            raise HTTPException(403, "Not assigned to this course")

    cr = AttendanceCorrectionRequest(
        attendance_id=attendance_id, student_id=rec.student_id, course_id=rec.course_id,
        current_status=rec.status, requested_status=body.requested_status,
        reason=body.reason, status="Submitted", requested_by_id=user.user_id,
    )
    db.add(cr)
    db.flush()
    write_audit(db, user, "attendance_correction.submit", "AttendanceCorrectionRequest", cr.request_id, rec.status, body.requested_status, body.reason)
    db.commit()
    return {"request_id": cr.request_id, "status": cr.status, "current_status": cr.current_status, "requested_status": cr.requested_status}


@router.post("/correction-requests/{request_id}/decision")
def decide_attendance_correction(request_id: int, body: CorrectionDecisionIn, db: Session = Depends(get_db), user: User = Depends(require_role(*STAFF))):
    cr = db.get(AttendanceCorrectionRequest, request_id)
    if not cr:
        raise HTTPException(404, "Correction request not found")
    if cr.status not in ("Submitted", "Under review"):
        raise HTTPException(400, "Correction request already resolved")

    rec = db.get(Attendance, cr.attendance_id)
    if user.role == "faculty":
        off = db.query(CourseOffering).filter(CourseOffering.course_id == cr.course_id).first()
        if not off or not _has_active_delegation(db, user, off.offering_id, rec.date):
            raise HTTPException(403, "Only HOD or a delegated faculty member may approve historical attendance corrections")

    dec = body.decision.lower()
    if dec not in ("approve", "reject"):
        raise HTTPException(400, "decision must be 'approve' or 'reject'")

    cr.reviewed_by_id = user.user_id
    cr.review_note = body.note or ""
    cr.reviewed_at = datetime.now(timezone.utc)

    if dec == "approve":
        old_val = rec.status
        rec.status = cr.requested_status
        cr.status = "Approved"
        db.add(AttendanceAuditLog(
            attendance_id=rec.attendance_id, student_id=rec.student_id, course_id=rec.course_id,
            old_status=old_val, new_status=cr.requested_status,
            reason=f"HOD Correction Approved: {cr.reason}", editor_id=user.user_id, editor_name=user.name,
        ))
        write_audit(db, user, "attendance_correction.approve", "Attendance", rec.attendance_id, old_val, cr.requested_status, cr.reason)
    else:
        cr.status = "Rejected"
        write_audit(db, user, "attendance_correction.reject", "AttendanceCorrectionRequest", cr.request_id, cr.current_status, "Rejected", body.note or cr.reason)

    db.commit()
    return {"request_id": cr.request_id, "status": cr.status, "new_attendance_status": rec.status}
