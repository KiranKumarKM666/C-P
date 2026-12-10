import datetime as dt

from fastapi import APIRouter, Body, Depends, File, HTTPException, Response, UploadFile
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from ..auth import get_course_for_user, require_role
from ..database import get_db
from ..models import Attendance, AttendanceAuditLog, Student, User
from ..schemas import AttendanceEditIn, AttendanceIn
from ..services import uploads

router = APIRouter(tags=["attendance"])
STAFF = ("faculty", "admin")


@router.post("/attendance")
def save_attendance(body: AttendanceIn, db: Session = Depends(get_db),
                    user: User = Depends(require_role(*STAFF))):
    get_course_for_user(db, user, body.course_id)
    valid = {s for (s,) in db.query(Student.student_id).filter(Student.course_id == body.course_id)}
    ids = [r.student_id for r in body.records]
    if len(set(ids)) != len(ids):
        raise HTTPException(400, "A student appears more than once")
    bad = [i for i in ids if i not in valid]
    if bad:
        raise HTTPException(400, f"Student(s) {bad} are not in this course")
    existing = {a.student_id: a for a in db.query(Attendance).filter(
        Attendance.course_id == body.course_id, Attendance.date == body.date, Attendance.period == body.period)}
    for r in body.records:
        if r.student_id in existing:
            existing[r.student_id].status = r.status
            existing[r.student_id].reason = r.reason.strip() if r.reason and r.reason.strip() else None
        else:
            db.add(Attendance(student_id=r.student_id, course_id=body.course_id,
                              date=body.date, period=body.period, status=r.status,
                              reason=r.reason.strip() if r.reason and r.reason.strip() else None))
    db.commit()
    return {"saved": len(body.records), "date": body.date.isoformat()}


@router.get("/courses/{course_id}/attendance")
def attendance_for_date(course_id: int, date: dt.date, db: Session = Depends(get_db),
                        user: User = Depends(require_role(*STAFF))):
    get_course_for_user(db, user, course_id)
    rows = db.query(Attendance).filter(Attendance.course_id == course_id,
                                       Attendance.date == date).all()
    return [{"student_id": a.student_id, "status": a.status,
             "reason": a.reason if hasattr(a, "reason") else None} for a in rows]


@router.get("/courses/{course_id}/attendance-trend")
def attendance_trend(course_id: int, db: Session = Depends(get_db),
                     user: User = Depends(require_role(*STAFF))):
    get_course_for_user(db, user, course_id)
    records = (db.query(Attendance.date,
                        func.count(Attendance.attendance_id),
                        func.sum(case((Attendance.status == "Present", 1), else_=0)))
               .filter(Attendance.course_id == course_id)
               .group_by(Attendance.date)
               .order_by(Attendance.date.asc()).all())
    rows = [{"date": str(d), "total": int(tot), "present": int(att or 0),
             "percentage": round((att or 0) / tot * 100, 1) if tot else 0.0}
            for d, tot, att in records]
    # Also return chart-friendly format for React
    return {
        "rows": rows,
        "labels": [r["date"] for r in rows],
        "values": [r["percentage"] for r in rows],
    }



@router.post("/attendance/upload")
def upload_attendance(course_id: int, file: UploadFile = File(...), db: Session = Depends(get_db),
                      user: User = Depends(require_role(*STAFF))):
    course = get_course_for_user(db, user, course_id)
    df = uploads.read_table(file.file.read(), file.filename)
    return uploads.import_attendance(db, course, df)


@router.get("/attendance/template")
def attendance_template():
    csv_data = "usn,date,period,status,reason\n1RV21CS001,2026-12-01,1,Present,\n1RV21CS002,2026-12-01,1,Absent,Medical\n"
    return Response(csv_data, media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="attendance_template.csv"'})


@router.post("/attendance/preview")
def preview_attendance_upload(course_id: int, file: UploadFile = File(...), db: Session = Depends(get_db),
                              user: User = Depends(require_role(*STAFF))):
    course = get_course_for_user(db, user, course_id)
    df = uploads.read_table(file.file.read(), file.filename)
    return uploads.preview_attendance(db, course, df)


@router.post("/attendance/commit")
def commit_attendance_upload(course_id: int, records: list[dict] = Body(...), db: Session = Depends(get_db),
                             user: User = Depends(require_role(*STAFF))):
    get_course_for_user(db, user, course_id)
    inserted, updated = 0, 0
    for r in records:
        d = dt.date.fromisoformat(r["date"])
        period = int(r.get("period", 1))
        rec = db.query(Attendance).filter(
            Attendance.course_id == course_id,
            Attendance.student_id == r["student_id"],
            Attendance.date == d,
            Attendance.period == period,
        ).first()
        if rec:
            if not rec.is_locked:
                rec.status = r["status"]
                rec.reason = r.get("reason")
                updated += 1
        else:
            db.add(Attendance(
                student_id=r["student_id"], course_id=course_id,
                date=d, period=period, status=r["status"], reason=r.get("reason"),
            ))
            inserted += 1
    db.commit()
    return {"imported": inserted, "updated": updated}


@router.put("/attendance/{attendance_id}")
@router.patch("/attendance/{attendance_id}")
def edit_attendance(attendance_id: int, body: AttendanceEditIn, db: Session = Depends(get_db),
                    user: User = Depends(require_role(*STAFF))):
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
        attendance_id=rec.attendance_id, student_id=rec.student_id, course_id=rec.course_id,
        old_status=old_status, new_status=body.status, reason=body.reason.strip(),
        editor_id=user.user_id, editor_name=user.name,
    ))
    db.commit()
    return {"attendance_id": rec.attendance_id, "old_status": old_status, "new_status": rec.status}


@router.post("/courses/{course_id}/attendance/lock")
def lock_attendance(course_id: int, date: dt.date, db: Session = Depends(get_db),
                    user: User = Depends(require_role(*STAFF))):
    get_course_for_user(db, user, course_id)
    count = db.query(Attendance).filter(
        Attendance.course_id == course_id, Attendance.date == date
    ).update({"is_locked": True})
    db.commit()
    return {"locked": count, "date": date.isoformat()}


@router.get("/attendance/records")
def list_attendance_records(course_id: int, date: dt.date, db: Session = Depends(get_db),
                            user: User = Depends(require_role(*STAFF))):
    get_course_for_user(db, user, course_id)
    rows = (
        db.query(Attendance, Student)
        .join(Student, Student.student_id == Attendance.student_id)
        .filter(Attendance.course_id == course_id, Attendance.date == date)
        .order_by(Student.usn.asc(), Attendance.period.asc())
        .all()
    )
    return [{
        "attendance_id": a.attendance_id,
        "student_id": s.student_id,
        "usn": s.usn,
        "name": s.name,
        "period": a.period,
        "status": a.status,
        "reason": a.reason,
        "is_locked": bool(a.is_locked),
    } for a, s in rows]


@router.get("/attendance/audit-logs")
@router.get("/courses/{course_id}/attendance/audit")
def attendance_audit_logs(course_id: int, db: Session = Depends(get_db),
                          user: User = Depends(require_role(*STAFF))):
    get_course_for_user(db, user, course_id)
    rows = (db.query(AttendanceAuditLog, Student)
            .join(Student, Student.student_id == AttendanceAuditLog.student_id)
            .filter(AttendanceAuditLog.course_id == course_id)
            .order_by(AttendanceAuditLog.created_at.desc()).all())
    return [{
        "log_id": log.log_id, "usn": s.usn, "student_name": s.name,
        "old_status": log.old_status, "new_status": log.new_status,
        "reason": log.reason, "editor_name": log.editor_name,
        "created_at": log.created_at.isoformat() if log.created_at else None,
    } for log, s in rows]
