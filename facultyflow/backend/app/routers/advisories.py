from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from pydantic import Field as PydField
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..auth import get_course_for_user, require_role
from ..config import SETTINGS
from ..database import get_db
from ..models import (
    Advisory,
    Attendance,
    CorrectionRequest,
    Course,
    Intervention,
    Mark,
    Student,
    User,
)
from ..schemas import ApproveIn, DraftIn, InterventionIn, InterventionUpdateIn
from ..services import ai
from ..services.analytics import course_summary, strip_internal

router = APIRouter(tags=["advisories"])
STAFF = ("faculty", "admin")


class GenerateAdvisoryIn(BaseModel):
    student_id: int
    course_id: int
    issue_type: str | None = None


@router.get("/advisories")
def list_course_advisories(
    course_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> list[dict[str, Any]]:
    get_course_for_user(db, user, course_id)
    rows = (
        db.query(Advisory, Student)
        .join(Student, Student.student_id == Advisory.student_id)
        .filter(Advisory.course_id == course_id)
        .order_by(Advisory.created_at.desc())
        .all()
    )
    return [
        {
            "advisory_id": a.advisory_id,
            "student_id": s.student_id,
            "usn": s.usn,
            "student_name": s.name,
            "issue_type": a.issue_type,
            "risk_level": a.risk_level,
            "ai_draft": a.ai_draft,
            "final_message": a.final_message,
            "faculty_approved": bool(a.faculty_approved),
            "approved_at": a.approved_at.isoformat() if a.approved_at else None,
        }
        for a, s in rows
    ]


@router.post("/advisories/generate", status_code=201)
def generate_advisory(
    body: GenerateAdvisoryIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    issue = body.issue_type
    if not issue:
        course = get_course_for_user(db, user, body.course_id)
        row = next((r for r in course_summary(db, course.course_id) if r["student_id"] == body.student_id), None)
        if not row:
            raise HTTPException(404, "Student not found in this course")
        low_att = row["attendance_pct"] is not None and row["attendance_pct"] < SETTINGS["critical_below"]
        low_cie = row["cie_pct"] is not None and row["cie_pct"] < SETTINGS["cie_cutoff"]
        issue = "both" if (low_att and low_cie) else ("cie" if low_cie else "attendance")
    return draft(DraftIn(student_id=body.student_id, course_id=body.course_id, issue_type=issue), db=db, user=user)


@router.post("/advisories/draft", status_code=201)
def draft(
    body: DraftIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    course = get_course_for_user(db, user, body.course_id)
    student = db.get(Student, body.student_id)
    if not student or student.course_id != course.course_id:
        raise HTTPException(404, "Student not found in this course")
    row = next(
        r for r in course_summary(db, course.course_id)
        if r["student_id"] == student.student_id
    )
    result = ai.generate_draft(
        student.name,
        course.course_name,
        row["attendance_pct"],
        row["cie_pct"],
        body.issue_type,
    )
    why_list = row["reasons"] or [
        f"Attendance: {row['attendance_pct']}% (required: {SETTINGS['critical_below']:g}%)"
    ]
    impact_lines = []
    if row["attendance_pct"] is not None and row["attendance_pct"] < SETTINGS["critical_below"]:
        impact_lines.append("Student may become ineligible for exams due to attendance deficit.")
    if row["cie_pct"] is not None and row["cie_pct"] < SETTINGS["cie_cutoff"]:
        impact_lines.append("CIE performance is below the required cutoff.")
    if not impact_lines:
        impact_lines.append("Early academic intervention recommended to prevent further decline.")
    actions = [
        "1. Schedule mentor meeting within 2 days.",
        "2. Assign targeted revision work for weak topics.",
        "3. Monitor attendance and CIE progress for the next 2 weeks.",
        "4. Escalate to HOD if no improvement is observed.",
    ]
    structured_draft = (
        f"Student: {student.name} ({student.usn}) | Course: {course.course_code}\n"
        f"Risk Level: {row['risk_level']}\n\n"
        "Why flagged:\n- " + "\n- ".join(why_list) + "\n\n"
        "Possible impact:\n- " + "\n- ".join(impact_lines) + "\n\n"
        "Recommended actions:\n" + "\n".join(actions)
    )
    adv = Advisory(
        student_id=student.student_id,
        course_id=course.course_id,
        issue_type=body.issue_type,
        risk_level=row["risk_level"],
        why_flagged="\n".join(why_list),
        possible_impact="\n".join(impact_lines),
        recommended_actions="\n".join(actions),
        ai_draft=structured_draft,
        generated_by=user.name,
    )
    db.add(adv)
    db.commit()
    return {
        "advisory_id": adv.advisory_id,
        "ai_draft": structured_draft,
        "draft": structured_draft,
        "risk_level": row["risk_level"],
        "why_flagged": why_list,
        "possible_impact": impact_lines,
        "recommended_actions": actions,
        "provider": result["provider"],
        "warnings": result["warnings"],
        "attendance_pct": row["attendance_pct"],
        "cie_pct": row["cie_pct"],
    }


@router.post("/advisories/{advisory_id}/approve")
def approve(
    advisory_id: int,
    body: ApproveIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    adv = db.get(Advisory, advisory_id)
    if not adv:
        raise HTTPException(404, "Advisory not found")
    get_course_for_user(db, user, adv.course_id)
    if not body.final_message.strip():
        raise HTTPException(400, "Message cannot be empty")
    adv.final_message = body.final_message.strip()   # AI draft kept separately (audit trail)
    adv.edited_by = user.name
    adv.approved_by = user.name
    adv.faculty_approved = True
    adv.approved_at = datetime.now(UTC)
    db.commit()
    return {"advisory_id": adv.advisory_id, "approved": True}


@router.get("/courses/{course_id}/advisories")
def list_advisories(
    course_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> list[dict[str, Any]]:
    get_course_for_user(db, user, course_id)
    rows = (
        db.query(Advisory, Student)
        .join(Student, Student.student_id == Advisory.student_id)
        .filter(Advisory.course_id == course_id, Advisory.faculty_approved.is_(True))
        .order_by(Advisory.approved_at.desc())
        .all()
    )
    return [
        {
            "advisory_id": a.advisory_id,
            "student": s.name,
            "usn": s.usn,
            "issue_type": a.issue_type,
            "final_message": a.final_message,
            "approved_at": a.approved_at.isoformat() if a.approved_at else None,
        }
        for a, s in rows
    ]


@router.get("/student/me")
def my_records(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("student"))],
) -> dict[str, Any]:
    """Students see only their own record and only approved advisories."""
    out = []
    for s in db.query(Student).filter(func.lower(Student.email) == user.email.lower()).all():
        summary_rows = strip_internal(course_summary(db, s.course_id))
        row = next((r for r in summary_rows if r["student_id"] == s.student_id), None)
        if not row:
            continue
        course = db.get(Course, s.course_id)
        if not course:
            continue
        advs = db.query(Advisory).filter(
            Advisory.student_id == s.student_id,
            Advisory.faculty_approved.is_(True),
        ).all()
        marks = db.query(Mark).filter(
            Mark.student_id == s.student_id,
            Mark.is_absent.is_(False),
        ).order_by(Mark.mark_id).all()
        cie_scores = []
        for m in marks:
            if m.marks_obtained is not None and m.max_marks:
                cie_scores.append({
                    "mark_id": m.mark_id,
                    "assessment_name": m.assessment_name,
                    "marks_obtained": m.marks_obtained,
                    "max_marks": m.max_marks,
                    "pct": round(m.marks_obtained / m.max_marks * 100, 1),
                })
        out.append({
            "course_id": course.course_id,
            "course_name": course.course_name,
            "course_code": course.course_code,
            "semester": course.semester,
            "faculty_id": course.faculty_id,
            "faculty_name": course.faculty.name if course.faculty else None,
            "attendance_pct": row["attendance_pct"],
            "attendance_status": row["attendance_status"],
            "attended": row["attended"],
            "total_classes": row["total_classes"],
            "cie_pct": row["cie_pct"],
            "cie_scores": cie_scores,
            "advisories": [
                {
                    "advisory_id": a.advisory_id,
                    "final_message": a.final_message,
                    "approved_at": a.approved_at.isoformat() if a.approved_at else None,
                }
                for a in advs
            ],
        })
    return {"courses": out}


@router.get("/student-portal")
def student_portal_records(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("student"))],
) -> dict[str, Any]:
    """Recent period-wise attendance scoped strictly to the logged-in student."""
    rows = (
        db.query(Attendance, Student, Course)
        .join(Student, Student.student_id == Attendance.student_id)
        .join(Course, Course.course_id == Attendance.course_id)
        .filter(func.lower(Student.email) == user.email.lower())
        .order_by(Attendance.date.desc(), Attendance.period.desc(), Attendance.attendance_id.desc())
        .limit(40)
        .all()
    )
    return {
        "recent_attendance": [
            {
                "attendance_id": a.attendance_id,
                "course_id": a.course_id,
                "course_code": c.course_code,
                "date": a.date.isoformat(),
                "period": a.period,
                "status": a.status,
                "is_locked": bool(a.is_locked),
            }
            for a, _s, c in rows
        ]
    }


@router.post("/interventions", status_code=201)
def create_intervention(
    body: InterventionIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    get_course_for_user(db, user, body.course_id)
    student = db.get(Student, body.student_id)
    if not student or student.course_id != body.course_id:
        raise HTTPException(404, "Student not found in this course")
    inv = Intervention(
        advisory_id=body.advisory_id,
        student_id=body.student_id,
        course_id=body.course_id,
        issue=body.issue.strip(),
        risk_level=body.risk_level,
        action=body.action.strip(),
        assigned_to=body.assigned_to.strip(),
        due_date=body.due_date,
        follow_up_date=body.follow_up_date,
        notes=body.notes,
        created_by=user.name,
    )
    db.add(inv)
    if body.advisory_id:
        adv = db.get(Advisory, body.advisory_id)
        if adv:
            adv.assigned_action = body.action.strip()
    db.commit()
    return {"intervention_id": inv.intervention_id, "status": inv.status}


@router.get("/courses/{course_id}/interventions")
def list_interventions(
    course_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> list[dict[str, Any]]:
    get_course_for_user(db, user, course_id)
    rows = (
        db.query(Intervention, Student)
        .join(Student, Student.student_id == Intervention.student_id)
        .filter(Intervention.course_id == course_id)
        .order_by(Intervention.created_at.desc())
        .all()
    )
    return [
        {
            "intervention_id": inv.intervention_id,
            "advisory_id": inv.advisory_id,
            "student_id": inv.student_id,
            "usn": s.usn,
            "student_name": s.name,
            "issue": inv.issue,
            "risk_level": inv.risk_level,
            "action": inv.action,
            "assigned_to": inv.assigned_to,
            "due_date": inv.due_date.isoformat() if inv.due_date else None,
            "status": inv.status,
            "follow_up_date": inv.follow_up_date.isoformat() if inv.follow_up_date else None,
            "outcome": inv.outcome,
            "notes": inv.notes,
            "created_by": inv.created_by,
            "created_at": inv.created_at.isoformat() if inv.created_at else None,
        }
        for inv, s in rows
    ]


@router.patch("/interventions/{intervention_id}")
def update_intervention(
    intervention_id: int,
    body: InterventionUpdateIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role(*STAFF))],
) -> dict[str, Any]:
    inv = db.get(Intervention, intervention_id)
    if not inv:
        raise HTTPException(404, "Intervention not found")
    get_course_for_user(db, user, inv.course_id)
    if body.status is not None:
        inv.status = body.status
    if body.outcome is not None:
        inv.outcome = body.outcome
    if body.follow_up_date is not None:
        inv.follow_up_date = body.follow_up_date
    if body.notes is not None:
        inv.notes = body.notes
    inv.updated_at = datetime.now(UTC)
    if inv.status == "Completed" and inv.advisory_id:
        adv = db.get(Advisory, inv.advisory_id)
        if adv:
            adv.follow_up_completed = True
    db.commit()
    return {"intervention_id": inv.intervention_id, "status": inv.status, "outcome": inv.outcome}


class StudentContestIn(BaseModel):
    mark_id: int
    requested_marks: float = PydField(ge=0)
    reason: str = PydField(min_length=3)


@router.post("/student/correction-request", status_code=201)
def student_contest_mark(
    body: StudentContestIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("student"))],
) -> dict[str, Any]:
    """Contestability: students can submit a correction request for their own marks."""
    mark = db.get(Mark, body.mark_id)
    if not mark:
        raise HTTPException(404, "Mark record not found")
    stu = db.get(Student, mark.student_id)
    if not stu or (stu.email or "").lower() != user.email.lower():
        raise HTTPException(403, "Access denied")
    if body.requested_marks > mark.max_marks:
        raise HTTPException(400, f"Requested marks cannot exceed {mark.max_marks}")
    cr = CorrectionRequest(
        mark_id=mark.mark_id,
        student_id=stu.student_id,
        course_id=mark.course_id,
        assessment_name=mark.assessment_name,
        current_marks=mark.marks_obtained,
        requested_marks=body.requested_marks,
        reason=f"[Student Appeal] {body.reason.strip()}",
        requested_by_id=user.user_id,
        requested_by_name=user.name,
    )
    db.add(cr)
    db.commit()
    return {"request_id": cr.request_id, "status": cr.status}
