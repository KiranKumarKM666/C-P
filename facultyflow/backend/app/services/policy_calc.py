"""Unified attendance & recovery calculation service governed by PolicySetting."""
import math
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from ..models import (
    Assessment,
    Attendance,
    ClassSession,
    Course,
    CourseOffering,
    MarkRecord,
    PolicySetting,
    Student,
)


def _policy_dict(p: PolicySetting) -> dict[str, Any]:
    return {
        "policy_id": p.policy_id,
        "version": p.version,
        "source_doc": p.source_doc,
        "effective_date": p.effective_date.isoformat() if p.effective_date else None,
        "min_attendance_pct": float(p.min_attendance_pct),
        "advisory_upto": float(getattr(p, "advisory_upto", 85.0)),
        "cie_cutoff_pct": float(p.cie_cutoff_pct),
        "drop_points": float(getattr(p, "drop_points", 20.0)),
        "late_weight": float(p.late_weight),
        "on_duty_counts": bool(p.on_duty_counts),
        "excused_in_denominator": bool(p.excused_in_denominator),
        "same_day_lock_hour": int(p.same_day_lock_hour),
    }


def get_effective_policy(
    db: Session,
    department: str = "AI & ML",
    version: str | None = None,
) -> dict[str, Any]:
    q = db.query(PolicySetting).filter(PolicySetting.department == department)
    if version:
        p = q.filter(PolicySetting.version == version).order_by(PolicySetting.policy_id.desc()).first()
        if p:
            return _policy_dict(p)
    p = q.filter(PolicySetting.status == "Effective").order_by(PolicySetting.policy_id.desc()).first()
    if p:
        return _policy_dict(p)
    return {
        "version": "v1.0",
        "source_doc": "BITM AI & ML Academic Ordinance",
        "min_attendance_pct": 75.0,
        "advisory_upto": 85.0,
        "cie_cutoff_pct": 40.0,
        "drop_points": 20.0,
        "late_weight": 1.0,
        "on_duty_counts": True,
        "excused_in_denominator": False,
        "same_day_lock_hour": 23,
    }


def compute_attendance_with_policy(
    records: list[Attendance],
    cancelled_slots: set[tuple[Any, int]],
    lab_slots: set[tuple[Any, int]],
    policy: dict[str, Any],
    lab_rule: str = "single_session",
) -> tuple[float, float, float | None]:
    """Return (attended_units, eligible_units, percentage)."""
    attended = 0.0
    eligible = 0.0
    seen_lab_dates = set()

    for r in records:
        key = (r.date, r.period)
        if key in cancelled_slots:
            continue
        if lab_rule == "single_session" and key in lab_slots:
            if r.date in seen_lab_dates:
                continue
            seen_lab_dates.add(r.date)

        st = r.status
        if st == "Excused":
            if policy["excused_in_denominator"]:
                eligible += 1.0
            continue

        eligible += 1.0
        if st == "Present":
            attended += 1.0
        elif st == "Late":
            attended += float(policy["late_weight"])
        elif st == "On Duty":
            attended += 1.0 if policy["on_duty_counts"] else 0.0

    if eligible <= 0:
        return 0.0, 0.0, None
    return round(attended, 2), round(eligible, 2), round(100.0 * attended / eligible, 2)


def compute_recovery(
    attended: float,
    eligible: float,
    target_pct: float = 75.0,
    remaining_sessions: int = 30,
) -> dict[str, Any]:
    """Calculate minimum consecutive sessions needed to hit target_pct: ceil((T*N - A) / (1 - T))."""
    target_ratio = max(0.01, min(0.99, target_pct / 100.0))
    if eligible <= 0:
        return {"needed": 0, "reachable": True, "explanation": "No eligible sessions held yet."}
    current = (attended / eligible) * 100.0
    if current >= target_pct:
        return {"needed": 0, "reachable": True, "explanation": f"Already meets {target_pct:g}% threshold."}
    raw = (target_ratio * eligible - attended) / (1.0 - target_ratio)
    needed = max(0, math.ceil(raw))
    reachable = needed <= remaining_sessions
    if reachable:
        msg = f"Attend the next {needed} consecutive eligible session(s) to reach {target_pct:g}%."
    else:
        msg = (
            f"Target {target_pct:g}% is unreachable in the remaining {remaining_sessions} session(s) "
            f"(needs {needed}); please meet your faculty adviser."
        )
    return {"needed": needed, "reachable": reachable, "explanation": msg}


def student_offering_summary(
    db: Session,
    student: Student,
    offering: CourseOffering,
    remaining_sessions: int = 30,
) -> dict[str, Any]:
    course = db.get(Course, offering.course_id)
    policy = get_effective_policy(db, offering.department, offering.policy_version)

    sessions = db.query(ClassSession).filter(ClassSession.offering_id == offering.offering_id).all()
    cancelled = set()
    lab_slots = set()
    for sess in sessions:
        for p in range(sess.period_start, sess.period_end + 1):
            if sess.status == "Cancelled":
                cancelled.add((sess.date, p))
            if sess.is_lab:
                lab_slots.add((sess.date, p))

    att_rows = (
        db.query(Attendance)
        .filter(Attendance.student_id == student.student_id, Attendance.course_id == offering.course_id)
        .all()
    )
    attended, eligible, pct = compute_attendance_with_policy(
        att_rows,
        cancelled,
        lab_slots,
        policy,
        lab_rule=offering.lab_attendance_rule,
    )
    recovery = compute_recovery(attended, eligible, policy["min_attendance_pct"], remaining_sessions)

    published_assessments = (
        db.query(Assessment)
        .filter(Assessment.offering_id == offering.offering_id, Assessment.is_published.is_(True))
        .order_by(Assessment.date.asc(), Assessment.assessment_id.asc())
        .all()
    )
    marks_out: list[dict[str, Any]] = []
    scored_pcts: list[float] = []
    missing_assessment = False
    for a in published_assessments:
        mr = (
            db.query(MarkRecord)
            .filter(MarkRecord.assessment_id == a.assessment_id, MarkRecord.student_id == student.student_id)
            .first()
        )
        if not mr:
            missing_assessment = True
            marks_out.append({
                "assessment_id": a.assessment_id,
                "title": a.title,
                "max_marks": a.max_marks,
                "score": None,
                "status": "Not Recorded",
                "pct": None,
            })
        else:
            p_val = round(100.0 * mr.score / a.max_marks, 2) if (mr.score is not None and a.max_marks > 0) else None
            if p_val is not None:
                scored_pcts.append(p_val)
            marks_out.append({
                "assessment_id": a.assessment_id,
                "title": a.title,
                "max_marks": a.max_marks,
                "score": mr.score,
                "status": mr.status,
                "pct": p_val,
            })

    avg_cie_pct = round(sum(scored_pcts) / len(scored_pcts), 2) if scored_pcts else None

    reasons: list[str] = []
    if pct is None:
        risk_level = "Unknown/Needs data"
        reasons.append("No eligible attendance sessions recorded yet.")
    else:
        if pct < policy["min_attendance_pct"]:
            reasons.append(f"Attendance {pct:g}% is below {policy['min_attendance_pct']:g}% ({policy['version']}).")
        if avg_cie_pct is not None and avg_cie_pct < policy["cie_cutoff_pct"]:
            reasons.append(f"Published CIE average {avg_cie_pct:g}% is below {policy['cie_cutoff_pct']:g}%.")
        if missing_assessment:
            reasons.append("One or more published assessments have no recorded mark yet.")

        if pct < 65.0 or (avg_cie_pct is not None and avg_cie_pct < policy["cie_cutoff_pct"] and pct < policy["min_attendance_pct"]):
            risk_level = "Red"
        elif reasons:
            risk_level = "Orange" if pct < policy["min_attendance_pct"] else "Yellow"
        elif missing_assessment:
            risk_level = "Unknown/Needs data"
        else:
            risk_level = "Green"

    plain_language = (
        f"{attended:g} of {eligible:g} eligible classes attended ({pct:g}%) under the {course.course_code if course else ''} {policy['version']} policy"
        if pct is not None
        else f"0 eligible classes held under the {course.course_code if course else ''} {policy['version']} policy"
    )

    return {
        "offering_id": offering.offering_id,
        "course_id": offering.course_id,
        "course_code": course.course_code if course else "",
        "course_name": course.course_name if course else "",
        "section": offering.section,
        "policy": policy,
        "attended": attended,
        "eligible": eligible,
        "attendance_pct": pct,
        "plain_language": plain_language,
        "recovery": recovery,
        "published_marks": marks_out,
        "avg_cie_pct": avg_cie_pct,
        "risk_level": risk_level,
        "reasons": reasons,
        "last_updated_at": datetime.now(UTC).isoformat(),
    }
