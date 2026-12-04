from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, File, HTTPException, Response, UploadFile
from sqlalchemy.orm import Session

from ..auth import get_course_for_user, require_role
from ..config import SETTINGS
from ..database import get_db
from ..models import CorrectionRequest, Mark, MarksAuditLog, Student, User
from ..schemas import CorrectionRequestIn, CorrectionReviewIn, MarkEditIn, MarksIn
from ..services import uploads
from ..services.analytics import cie_pct

router = APIRouter(tags=["marks"])
STAFF = ("faculty", "admin")


@router.post("/marks")
def save_marks(body: MarksIn, db: Session = Depends(get_db),
               user: User = Depends(require_role(*STAFF))):
    get_course_for_user(db, user, body.course_id)
    valid = {s for (s,) in db.query(Student.student_id).filter(Student.course_id == body.course_id)}
    ids = [r.student_id for r in body.records]
    bad = [i for i in ids if i not in valid]
    if bad:
        raise HTTPException(400, f"Student(s) {bad} are not in this course")
    top_name = (body.assessment_name or "").strip()
    saved = 0
    for r in body.records:
        name = (r.assessment_name or top_name or "").strip()
        if not name:
            raise HTTPException(400, "assessment_name is required")
        eff_max = r.max_marks or body.max_marks
        if not eff_max or eff_max <= 0:
            raise HTTPException(400, "max_marks must be > 0")
        is_absent = r.eff_absent
        obtained = None if is_absent else r.marks_obtained
        existing = db.query(Mark).filter(
            Mark.course_id == body.course_id,
            Mark.student_id == r.student_id,
            Mark.assessment_name == name,
        ).first()
        if existing:
            existing.max_marks = eff_max
            existing.marks_obtained = obtained
            existing.is_absent = is_absent
        else:
            db.add(Mark(student_id=r.student_id, course_id=body.course_id,
                        assessment_name=name, max_marks=eff_max,
                        marks_obtained=obtained, is_absent=is_absent))
        saved += 1
    db.commit()
    return {"saved": saved, "assessment": top_name or "mixed"}


@router.get("/courses/{course_id}/marks")
def marks_table(course_id: int, db: Session = Depends(get_db),
                user: User = Depends(require_role(*STAFF))):
    get_course_for_user(db, user, course_id)
    marks = db.query(Mark).filter(Mark.course_id == course_id).order_by(Mark.mark_id).all()
    assessments = []
    for m in marks:
        if m.assessment_name not in assessments:
            assessments.append(m.assessment_name)
    by = {}
    for m in marks:
        by.setdefault(m.student_id, {})[m.assessment_name] = m
    rows = []
    for s in db.query(Student).filter(Student.course_id == course_id).order_by(Student.usn):
        mine = by.get(s.student_id, {})
        scored = [m for m in mine.values() if not m.is_absent]
        pct = cie_pct(sum(m.marks_obtained for m in scored),
                      sum(m.max_marks for m in scored)) if scored else None
        rows.append({
            "student_id": s.student_id, "usn": s.usn, "name": s.name,
            "cells": {n: (None if n not in mine else "AB" if mine[n].is_absent
                          else f"{mine[n].marks_obtained:g}/{mine[n].max_marks:g}")
                      for n in assessments},
            "mark_ids": {n: (mine[n].mark_id if n in mine else None) for n in assessments},
            "locked": {n: (mine[n].is_locked if n in mine else False) for n in assessments},
            "cie_pct": pct,
            "low_cie": pct is not None and pct < SETTINGS["cie_cutoff"],
        })
    valid_pcts = [r["cie_pct"] for r in rows if r["cie_pct"] is not None]
    class_avg = round(sum(valid_pcts) / len(valid_pcts), 2) if valid_pcts else None
    sorted_pcts = sorted(valid_pcts, reverse=True)
    for r in rows:
        r["rank"] = (sorted_pcts.index(r["cie_pct"]) + 1) if r["cie_pct"] is not None else None
    return {"assessments": assessments, "class_average": class_avg, "rows": rows}


@router.post("/marks/upload")
def upload_marks(course_id: int, file: UploadFile = File(...), db: Session = Depends(get_db),
                 user: User = Depends(require_role(*STAFF))):
    course = get_course_for_user(db, user, course_id)
    df = uploads.read_table(file.file.read(), file.filename)
    return uploads.import_marks(db, course, df)


@router.get("/marks/template")
def marks_template():
    csv_data = "usn,assessment,max_marks,marks\n1RV21CS001,CIE-1,50,42\n1RV21CS002,CIE-1,50,18\n"
    return Response(csv_data, media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="marks_template.csv"'})


@router.post("/marks/preview")
def preview_marks_upload(course_id: int, file: UploadFile = File(...), db: Session = Depends(get_db),
                         user: User = Depends(require_role(*STAFF))):
    course = get_course_for_user(db, user, course_id)
    df = uploads.read_table(file.file.read(), file.filename)
    return uploads.preview_marks(db, course, df)


@router.post("/marks/commit")
def commit_marks_upload(course_id: int, records: list[dict] = Body(...), db: Session = Depends(get_db),
                        user: User = Depends(require_role(*STAFF))):
    get_course_for_user(db, user, course_id)
    inserted, updated = 0, 0
    for r in records:
        rec = db.query(Mark).filter(
            Mark.course_id == course_id,
            Mark.student_id == r["student_id"],
            Mark.assessment_name == r["assessment"],
        ).first()
        if rec:
            if not rec.is_locked:
                rec.max_marks = r["max_marks"]
                rec.marks_obtained = r.get("marks_obtained")
                rec.is_absent = r.get("is_absent", False)
                updated += 1
        else:
            db.add(Mark(
                student_id=r["student_id"], course_id=course_id,
                assessment_name=r["assessment"], max_marks=r["max_marks"],
                marks_obtained=r.get("marks_obtained"), is_absent=r.get("is_absent", False),
            ))
            inserted += 1
    db.commit()
    return {"imported": inserted, "updated": updated}


@router.patch("/marks/{mark_id}")
def edit_mark(mark_id: int, body: MarkEditIn, db: Session = Depends(get_db),
              user: User = Depends(require_role(*STAFF))):
    rec = db.get(Mark, mark_id)
    if not rec:
        raise HTTPException(404, "Mark record not found")
    get_course_for_user(db, user, rec.course_id)
    if rec.is_locked:
        raise HTTPException(400, "Mark is locked. Submit a correction request instead.")
    if not body.is_absent and (body.marks_obtained is None or body.marks_obtained > rec.max_marks):
        raise HTTPException(400, f"Marks must be between 0 and {rec.max_marks}")
    old_val = rec.marks_obtained
    rec.is_absent = body.is_absent
    rec.marks_obtained = None if body.is_absent else body.marks_obtained
    db.add(MarksAuditLog(
        mark_id=rec.mark_id, student_id=rec.student_id, course_id=rec.course_id,
        assessment_name=rec.assessment_name, old_marks=old_val, new_marks=rec.marks_obtained,
        original_marks=old_val, reason=body.reason.strip(),
        editor_id=user.user_id, editor_name=user.name,
    ))
    db.commit()
    return {"mark_id": rec.mark_id, "old_marks": old_val, "new_marks": rec.marks_obtained}


@router.post("/courses/{course_id}/marks/lock")
def lock_marks(course_id: int, assessment_name: str, db: Session = Depends(get_db),
               user: User = Depends(require_role(*STAFF))):
    get_course_for_user(db, user, course_id)
    count = db.query(Mark).filter(
        Mark.course_id == course_id, Mark.assessment_name == assessment_name
    ).update({"is_locked": True})
    db.commit()
    return {"locked": count, "assessment_name": assessment_name}


@router.post("/marks/{mark_id}/correction-request", status_code=201)
def create_correction_request(mark_id: int, body: CorrectionRequestIn, db: Session = Depends(get_db),
                              user: User = Depends(require_role(*STAFF))):
    rec = db.get(Mark, mark_id)
    if not rec:
        raise HTTPException(404, "Mark record not found")
    get_course_for_user(db, user, rec.course_id)
    if body.requested_marks > rec.max_marks:
        raise HTTPException(400, f"Requested marks cannot exceed {rec.max_marks}")
    cr = CorrectionRequest(
        mark_id=rec.mark_id, student_id=rec.student_id, course_id=rec.course_id,
        assessment_name=rec.assessment_name, current_marks=rec.marks_obtained,
        requested_marks=body.requested_marks, reason=body.reason.strip(),
        requested_by_id=user.user_id, requested_by_name=user.name,
    )
    db.add(cr)
    db.commit()
    return {"request_id": cr.request_id, "status": cr.status}


@router.get("/correction-requests")
def list_correction_requests(course_id: int | None = None, db: Session = Depends(get_db),
                             user: User = Depends(require_role(*STAFF))):
    q = db.query(CorrectionRequest, Student).join(Student, Student.student_id == CorrectionRequest.student_id)
    if course_id:
        get_course_for_user(db, user, course_id)
        q = q.filter(CorrectionRequest.course_id == course_id)
    rows = q.order_by(CorrectionRequest.created_at.desc()).all()
    return [{
        "request_id": cr.request_id, "mark_id": cr.mark_id, "course_id": cr.course_id,
        "usn": s.usn, "student_name": s.name, "assessment_name": cr.assessment_name,
        "current_marks": cr.current_marks, "requested_marks": cr.requested_marks,
        "reason": cr.reason, "status": cr.status,
        "requested_by": cr.requested_by_name, "reviewed_by": cr.reviewed_by_name,
        "review_note": cr.review_note,
        "created_at": cr.created_at.isoformat() if cr.created_at else None,
    } for cr, s in rows]


@router.post("/correction-requests/{request_id}/review")
def review_correction_request(request_id: int, body: CorrectionReviewIn, db: Session = Depends(get_db),
                              user: User = Depends(require_role("admin"))):
    cr = db.get(CorrectionRequest, request_id)
    if not cr:
        raise HTTPException(404, "Correction request not found")
    if cr.status != "Pending":
        raise HTTPException(400, "Correction request already reviewed")
    cr.reviewed_by_name = user.name
    cr.review_note = body.review_note
    cr.reviewed_at = datetime.now(timezone.utc)
    if body.action == "approve":
        cr.status = "Approved"
        rec = db.get(Mark, cr.mark_id)
        if rec:
            old_val = rec.marks_obtained
            rec.marks_obtained = cr.requested_marks
            rec.is_absent = False
            db.add(MarksAuditLog(
                mark_id=rec.mark_id, student_id=rec.student_id, course_id=rec.course_id,
                assessment_name=rec.assessment_name, old_marks=old_val, new_marks=cr.requested_marks,
                original_marks=cr.current_marks, reason=f"Approved correction: {cr.reason}",
                editor_id=cr.requested_by_id, editor_name=cr.requested_by_name,
                approved_by_name=user.name,
            ))
    else:
        cr.status = "Rejected"
    db.commit()
    return {"request_id": cr.request_id, "status": cr.status}


@router.get("/courses/{course_id}/marks/audit")
def marks_audit_logs(course_id: int, db: Session = Depends(get_db),
                     user: User = Depends(require_role(*STAFF))):
    get_course_for_user(db, user, course_id)
    rows = (db.query(MarksAuditLog, Student)
            .join(Student, Student.student_id == MarksAuditLog.student_id)
            .filter(MarksAuditLog.course_id == course_id)
            .order_by(MarksAuditLog.created_at.desc()).all())
    return [{
        "log_id": log.log_id, "usn": s.usn, "student_name": s.name,
        "assessment_name": log.assessment_name,
        "old_marks": log.old_marks, "new_marks": log.new_marks,
        "original_marks": log.original_marks, "reason": log.reason,
        "editor_name": log.editor_name, "approved_by": log.approved_by_name,
        "created_at": log.created_at.isoformat() if log.created_at else None,
    } for log, s in rows]

