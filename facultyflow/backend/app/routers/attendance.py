import datetime as dt
from typing import Annotated, Any

from fastapi import (
    APIRouter,
    Body,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
)
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from ..auth import get_course_for_user, require_role
from ..database import get_db
from ..models import Attendance, AttendanceAuditLog, Student, User
from ..schemas import (
    AttendanceAllSubjectsIn,
    AttendanceAllSubjectsOut,
    AttendanceEditIn,
    AttendanceIn,
    AttendanceScanOut,
    AttendanceSyncIn,
    AttendanceSyncOut,
    AttendanceVerifyIn,
    AttendanceVerifyOut,
    BulkAttendanceItemIn,
)
from ..services import attendance_scan, uploads

router = APIRouter(tags=["attendance"])
STAFF = ("faculty", "admin")


@router.post("/attendance")
def save_attendance(
    body: AttendanceIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    get_course_for_user(db, user, body.course_id)
    valid = {s for (s,) in db.query(Student.student_id).filter(Student.course_id == body.course_id)}
    ids = [r.student_id for r in body.records]
    if len(set(ids)) != len(ids):
        raise HTTPException(400, "A student appears more than once")
    bad = [i for i in ids if i not in valid]
    if bad:
        raise HTTPException(400, f"Student(s) {bad} are not in this course")
    existing = {
        a.student_id: a
        for a in db.query(Attendance).filter(
            Attendance.course_id == body.course_id,
            Attendance.date == body.date,
            Attendance.period == body.period,
        )
    }
    for r in body.records:
        if r.student_id in existing:
            rec = existing[r.student_id]
            clean_reason = r.reason.strip() if r.reason and r.reason.strip() else None
            if rec.is_locked and (rec.status != r.status or (rec.reason or None) != clean_reason):
                raise HTTPException(400, f"Attendance record for student {r.student_id} is locked")
    for r in body.records:
        clean_reason = r.reason.strip() if r.reason and r.reason.strip() else None
        if r.student_id in existing:
            rec = existing[r.student_id]
            old_status = rec.status
            if old_status != r.status:
                rec.status = r.status
                rec.reason = clean_reason
                db.add(AttendanceAuditLog(
                    attendance_id=rec.attendance_id,
                    student_id=rec.student_id,
                    course_id=body.course_id,
                    old_status=old_status,
                    new_status=r.status,
                    reason=clean_reason or "Roll call update",
                    editor_id=user.user_id,
                    editor_name=user.name,
                ))
            else:
                rec.reason = clean_reason
        else:
            db.add(Attendance(
                student_id=r.student_id,
                course_id=body.course_id,
                date=body.date,
                period=body.period,
                status=r.status,
                reason=clean_reason,
            ))
    db.commit()
    return {"saved": len(body.records), "date": body.date.isoformat()}


@router.post("/attendance/scan", response_model=AttendanceScanOut)
async def scan_attendance(
    course_id: Annotated[int, Form(...)],
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
    file: Annotated[UploadFile | None, File()] = None,
    raw_text: Annotated[str | None, Form()] = None,
) -> AttendanceScanOut:
    get_course_for_user(db, user, course_id)
    roster = db.query(Student).filter(Student.course_id == course_id).all()
    raw_bytes: bytes | None = None
    filename = ""
    if file is not None:
        filename = file.filename or ""
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = await file.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > attendance_scan.MAX_SCAN_BYTES:
                raise HTTPException(413, "File exceeds the 10 MB upload limit")
            chunks.append(chunk)
        read_bytes = b"".join(chunks)
        if filename or read_bytes:
            raw_bytes = read_bytes
    return attendance_scan.scan_attendance_source(
        course_id=course_id,
        roster=roster,
        raw_bytes=raw_bytes,
        filename=filename,
        raw_text=raw_text,
    )


@router.post("/attendance/verify", response_model=AttendanceVerifyOut)
def verify_attendance(
    body: AttendanceVerifyIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> AttendanceVerifyOut:
    get_course_for_user(db, user, body.course_id)
    roster = db.query(Student).filter(Student.course_id == body.course_id).all()
    return attendance_scan.verify_token_lists(
        course_id=body.course_id,
        roster=roster,
        present_tokens=body.present_tokens,
        absent_tokens=body.absent_tokens,
        resolutions=body.resolutions,
        status_overrides=body.status_overrides,
    )


@router.post("/attendance/sync", response_model=AttendanceSyncOut)
def sync_attendance(
    body: AttendanceSyncIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> AttendanceSyncOut:
    get_course_for_user(db, user, body.course_id)
    return attendance_scan.sync_attendance_records(db=db, user=user, body=body)


@router.post("/attendance/all-subjects", response_model=AttendanceAllSubjectsOut)
def sync_attendance_all_subjects(
    body: AttendanceAllSubjectsIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> AttendanceAllSubjectsOut:
    return attendance_scan.sync_attendance_all_subjects(db=db, user=user, body=body)


@router.get("/courses/{course_id}/attendance")
def attendance_for_date(
    course_id: int,
    date: dt.date,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> list[dict[str, Any]]:
    get_course_for_user(db, user, course_id)
    rows = db.query(Attendance).filter(
        Attendance.course_id == course_id,
        Attendance.date == date,
    ).all()
    return [
        {"student_id": a.student_id, "status": a.status, "reason": a.reason}
        for a in rows
    ]


@router.get("/courses/{course_id}/attendance-trend")
def attendance_trend(
    course_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    get_course_for_user(db, user, course_id)
    records = (
        db.query(
            Attendance.date,
            func.count(Attendance.attendance_id),
            func.sum(case((Attendance.status == "Present", 1), else_=0)),
        )
        .filter(Attendance.course_id == course_id)
        .group_by(Attendance.date)
        .order_by(Attendance.date.asc())
        .all()
    )
    rows = [
        {
            "date": str(d),
            "total": int(tot),
            "present": int(att or 0),
            "percentage": round((att or 0) / tot * 100, 1) if tot else 0.0,
        }
        for d, tot, att in records
    ]
    return {
        "rows": rows,
        "labels": [r["date"] for r in rows],
        "values": [r["percentage"] for r in rows],
    }


@router.post("/attendance/upload")
def upload_attendance(
    course_id: int,
    file: Annotated[UploadFile, File(...)],
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
    default_period: Annotated[int, Query(ge=1, le=10)] = 1,
) -> dict[str, Any]:
    course = get_course_for_user(db, user, course_id)
    df = uploads.read_table(file.file.read(), file.filename or "")
    return uploads.import_attendance(db, course, df, default_period=default_period, editor=user)


@router.get("/attendance/template")
def attendance_template() -> Response:
    csv_data = (
        "usn,date,period,status,reason\n"
        "3BR25AI001,2026-09-07,1,Present,\n"
        "3BR25AI002,2026-09-07,1,Absent,Medical\n"
    )
    return Response(
        csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="attendance_template.csv"'},
    )


@router.post("/attendance/preview")
def preview_attendance_upload(
    course_id: int,
    file: Annotated[UploadFile, File(...)],
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
    default_period: Annotated[int, Query(ge=1, le=10)] = 1,
) -> dict[str, Any]:
    course = get_course_for_user(db, user, course_id)
    df = uploads.read_table(file.file.read(), file.filename or "")
    return uploads.preview_attendance(db, course, df, default_period=default_period)


@router.post("/attendance/commit")
def commit_attendance_upload(
    course_id: int,
    records: Annotated[list[BulkAttendanceItemIn], Body(...)],
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, int]:
    get_course_for_user(db, user, course_id)
    if not records:
        raise HTTPException(400, "No attendance rows to commit")
    valid_ids = {s for (s,) in db.query(Student.student_id).filter(Student.course_id == course_id)}
    bad = [r.student_id for r in records if r.student_id not in valid_ids]
    if bad:
        raise HTTPException(400, f"Student(s) {bad} are not in this course")

    inserted, updated, skipped_locked = 0, 0, 0
    for r in records:
        rec = db.query(Attendance).filter(
            Attendance.course_id == course_id,
            Attendance.student_id == r.student_id,
            Attendance.date == r.date,
            Attendance.period == r.period,
        ).first()
        if rec:
            if rec.is_locked:
                skipped_locked += 1
                continue
            old_status = rec.status
            rec.status = r.status
            rec.reason = r.reason
            if old_status != r.status:
                db.add(AttendanceAuditLog(
                    attendance_id=rec.attendance_id,
                    student_id=rec.student_id,
                    course_id=course_id,
                    old_status=old_status,
                    new_status=r.status,
                    reason=r.reason or "CSV/XLSX sheet commit",
                    editor_id=user.user_id,
                    editor_name=user.name,
                ))
            updated += 1
        else:
            db.add(Attendance(
                student_id=r.student_id,
                course_id=course_id,
                date=r.date,
                period=r.period,
                status=r.status,
                reason=r.reason,
            ))
            inserted += 1
    db.commit()
    return {"imported": inserted, "updated": updated, "skipped_locked": skipped_locked}


@router.put("/attendance/{attendance_id}")
@router.patch("/attendance/{attendance_id}")
def edit_attendance(
    attendance_id: int,
    body: AttendanceEditIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    rec = db.get(Attendance, attendance_id)
    if not rec:
        raise HTTPException(404, "Attendance record not found")
    get_course_for_user(db, user, rec.course_id)
    if rec.is_locked:
        raise HTTPException(400, "Attendance record is locked and cannot be edited")
    old_status = rec.status
    rec.status = body.status
    rec.reason = body.reason.strip()
    db.add(AttendanceAuditLog(
        attendance_id=rec.attendance_id,
        student_id=rec.student_id,
        course_id=rec.course_id,
        old_status=old_status,
        new_status=body.status,
        reason=body.reason.strip(),
        editor_id=user.user_id,
        editor_name=user.name,
    ))
    db.commit()
    return {"attendance_id": rec.attendance_id, "old_status": old_status, "new_status": rec.status}


@router.post("/courses/{course_id}/attendance/lock")
def lock_attendance(
    course_id: int,
    date: dt.date,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    get_course_for_user(db, user, course_id)
    count = db.query(Attendance).filter(
        Attendance.course_id == course_id,
        Attendance.date == date,
    ).update({"is_locked": True})
    db.commit()
    return {"locked": count, "date": date.isoformat()}


@router.get("/attendance/records")
def list_attendance_records(
    course_id: int,
    date: dt.date,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
    period: Annotated[int | None, Query(ge=1, le=10)] = None,
) -> list[dict[str, Any]]:
    get_course_for_user(db, user, course_id)
    query = (
        db.query(Attendance, Student)
        .join(Student, Student.student_id == Attendance.student_id)
        .filter(Attendance.course_id == course_id, Attendance.date == date)
    )
    if period is not None:
        query = query.filter(Attendance.period == period)
    rows = query.order_by(Student.usn.asc(), Attendance.period.asc()).all()
    return [
        {
            "attendance_id": a.attendance_id,
            "student_id": s.student_id,
            "usn": s.usn,
            "name": s.name,
            "period": a.period,
            "status": a.status,
            "reason": a.reason,
            "is_locked": bool(a.is_locked),
        }
        for a, s in rows
    ]


@router.get("/attendance/audit-logs")
@router.get("/courses/{course_id}/attendance/audit")
def attendance_audit_logs(
    course_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> list[dict[str, Any]]:
    get_course_for_user(db, user, course_id)
    rows = (
        db.query(AttendanceAuditLog, Student)
        .join(Student, Student.student_id == AttendanceAuditLog.student_id)
        .filter(AttendanceAuditLog.course_id == course_id)
        .order_by(AttendanceAuditLog.created_at.desc())
        .all()
    )
    return [
        {
            "log_id": log.log_id,
            "usn": s.usn,
            "student_name": s.name,
            "old_status": log.old_status,
            "new_status": log.new_status,
            "reason": log.reason,
            "editor_name": log.editor_name,
            "created_at": log.created_at.isoformat() if log.created_at else None,
        }
        for log, s in rows
    ]
