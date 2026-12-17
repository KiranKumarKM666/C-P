"""Attendance %, CIE %, rule engine and deficit detection."""
import datetime as dt
from collections import defaultdict
from typing import Any

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from ..config import SETTINGS
from ..models import Attendance, Mark, Student


def attendance_pct(attended: int, total: int) -> float | None:
    """Attendance % = attended / total * 100. None when no classes held."""
    if not total:
        return None
    return round(100.0 * attended / total, 2)


def classify(pct: float | None) -> str:
    """Rule engine: explicit if-then thresholds (configurable)."""
    if pct is None:
        return "No Data"
    if pct < SETTINGS["critical_below"]:
        return "Critical"
    if pct <= SETTINGS["advisory_upto"]:
        return "Advisory"
    return "Safe"


def cie_pct(obtained: float, maximum: float) -> float | None:
    if not maximum or maximum <= 0:
        return None
    return round(100.0 * obtained / maximum, 2)


def fmt(p: float | None) -> str:
    return "N/A" if p is None else f"{p:g}"


COUNTED_STATUSES = ("Present", "Late", "On Duty")


def attendance_stats(
    db: Session,
    course_id: int,
    date_from: dt.date | None = None,
    date_to: dt.date | None = None,
) -> dict[int, tuple[int, int]]:
    q = db.query(
        Attendance.student_id,
        func.sum(case((Attendance.status != "Excused", 1), else_=0)),
        func.sum(case((Attendance.status.in_(COUNTED_STATUSES), 1), else_=0)),
    ).filter(Attendance.course_id == course_id)
    if date_from:
        q = q.filter(Attendance.date >= date_from)
    if date_to:
        q = q.filter(Attendance.date <= date_to)
    q = q.group_by(Attendance.student_id)
    return {sid: (int(att or 0), int(eligible or 0)) for sid, eligible, att in q.all()}


def consecutive_absences_map(db: Session, course_id: int) -> dict[int, int]:
    rows = (
        db.query(Attendance.student_id, Attendance.status)
        .filter(Attendance.course_id == course_id)
        .order_by(Attendance.student_id, Attendance.date.desc(), Attendance.period.desc())
        .all()
    )
    consec: dict[int, int] = defaultdict(int)
    done: set[int] = set()
    for sid, st in rows:
        if sid in done:
            continue
        if st == "Absent":
            consec[sid] += 1
        else:
            done.add(sid)
    return consec


def course_summary(
    db: Session,
    course_id: int,
    date_from: dt.date | None = None,
    date_to: dt.date | None = None,
) -> list[dict[str, Any]]:
    """One row per student with attendance, CIE, flags, reasons and priority."""
    students = (
        db.query(Student)
        .filter(Student.course_id == course_id)
        .order_by(Student.usn)
        .all()
    )
    att = attendance_stats(db, course_id, date_from, date_to)
    consec_map = consecutive_absences_map(db, course_id)
    marks: dict[int, list[Mark]] = defaultdict(list)
    for m in (
        db.query(Mark)
        .filter(Mark.course_id == course_id)
        .order_by(Mark.mark_id)
        .all()
    ):
        marks[m.student_id].append(m)

    all_cie: list[float] = []
    for s in students:
        scored = [m for m in marks.get(s.student_id, []) if not m.is_absent and m.marks_obtained is not None]
        if scored:
            c = cie_pct(sum(m.marks_obtained or 0.0 for m in scored), sum(m.max_marks for m in scored))
            if c is not None:
                all_cie.append(c)
    class_avg_cie = round(sum(all_cie) / len(all_cie), 2) if all_cie else None

    rows: list[dict[str, Any]] = []
    for s in students:
        attended, total = att.get(s.student_id, (0, 0))
        pct = attendance_pct(attended, total)
        status = classify(pct)

        scored = [m for m in marks.get(s.student_id, []) if not m.is_absent and m.marks_obtained is not None]
        cpct = cie_pct(
            sum(m.marks_obtained or 0.0 for m in scored),
            sum(m.max_marks for m in scored),
        ) if scored else None
        per = [100.0 * (m.marks_obtained or 0.0) / m.max_marks for m in scored]
        names = [m.assessment_name for m in scored]

        reasons: list[str] = []
        score = 0
        att_flag = status in ("Critical", "Advisory")
        if status == "Critical":
            reasons.append(f"Attendance {fmt(pct)}% is below {SETTINGS['critical_below']:g}% (Critical)")
            score += 3
        elif status == "Advisory":
            reasons.append(f"Attendance {fmt(pct)}% is in the advisory band")
            score += 1

        marks_flag = False
        if cpct is not None and cpct < SETTINGS["cie_cutoff"]:
            reasons.append(f"CIE {fmt(cpct)}% is below the {SETTINGS['cie_cutoff']:g}% cutoff")
            score += 2
            marks_flag = True
        for i in range(len(per) - 1):
            fall = per[i] - per[i + 1]
            if fall > SETTINGS["drop_points"]:
                reasons.append(f"Dropped {fall:.0f} points from {names[i]} to {names[i + 1]}")
                score += 2
                marks_flag = True
                break

        low_cie_count = sum(1 for p in per if p < SETTINGS["cie_cutoff"])
        consec_abs = consec_map.get(s.student_id, 0)
        att_deficit = round(max(0.0, SETTINGS["critical_below"] - pct), 2) if pct is not None else 0.0
        close_to_cutoff = pct is not None and SETTINGS["critical_below"] <= pct <= (SETTINGS["critical_below"] + 3.0)
        diff_from_avg = round(cpct - class_avg_cie, 2) if (cpct is not None and class_avg_cie is not None) else None

        if consec_abs >= SETTINGS.get("consecutive_absences", 3):
            reasons.append(f"{consec_abs} consecutive absences")
            score += 3

        red_below = SETTINGS.get("red_below", 65.0)
        if (pct is not None and pct < red_below) or low_cie_count >= 2 or (att_flag and marks_flag):
            risk_level = "Red"
        elif (pct is not None and pct < SETTINGS["critical_below"]) or (cpct is not None and cpct < SETTINGS["cie_cutoff"]):
            risk_level = "Orange"
        elif (pct is not None and pct <= SETTINGS["advisory_upto"]) or (diff_from_avg is not None and diff_from_avg < 0):
            risk_level = "Yellow"
        else:
            risk_level = "Green"

        explain = []
        if pct is not None and pct < SETTINGS["critical_below"]:
            explain.append({
                "rule": "attendance_below_minimum",
                "threshold": f"{SETTINGS['critical_below']:g}%",
                "value": f"{fmt(pct)}%",
                "source": f"attendance ({attended}/{total} sessions)",
            })
        if consec_abs >= SETTINGS.get("consecutive_absences", 3):
            explain.append({
                "rule": "consecutive_absences",
                "threshold": f"{SETTINGS.get('consecutive_absences', 3)} sessions",
                "value": f"{consec_abs} sessions",
                "source": "recent attendance streak",
            })
        if cpct is not None and cpct < SETTINGS["cie_cutoff"]:
            explain.append({
                "rule": "cie_below_cutoff",
                "threshold": f"{SETTINGS['cie_cutoff']:g}%",
                "value": f"{fmt(cpct)}%",
                "source": f"marks ({len(scored)} assessments)",
            })

        if att_flag and marks_flag:
            priority = "High"
            score += 10
        elif status == "Critical" or marks_flag:
            priority = "Medium"
        elif att_flag:
            priority = "Low"
        else:
            priority = "None"

        rows.append({
            "student_id": s.student_id,
            "usn": s.usn,
            "name": s.name,
            "email": s.email,
            "attended": attended,
            "total_classes": total,
            "attendance_pct": pct,
            "attendance_status": status,
            "attendance_deficit": att_deficit,
            "consecutive_absences": consec_abs,
            "close_to_cutoff": close_to_cutoff,
            "cie_pct": cpct,
            "class_avg_cie": class_avg_cie,
            "diff_from_class_avg": diff_from_avg,
            "low_cie_count": low_cie_count,
            "assessments": len(scored),
            "risk_level": risk_level,
            "risk_score": min(100, score * 10),
            "counted_statuses": list(COUNTED_STATUSES),
            "excused_excluded": True,
            "explain": explain,
            "reasons": reasons,
            "priority": priority,
            "_score": score,
        })
    return rows


def detect_deficits(db: Session, course_id: int) -> list[dict[str, Any]]:
    """Students needing attention, highest priority first."""
    rows = [r for r in course_summary(db, course_id) if r["reasons"]]
    rows.sort(
        key=lambda r: (
            -r["_score"],
            r["attendance_pct"] if r["attendance_pct"] is not None else 101,
        )
    )
    for r in rows:
        r.pop("_score", None)
    return rows


def strip_internal(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for r in rows:
        r.pop("_score", None)
    return rows
