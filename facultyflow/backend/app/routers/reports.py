import csv
import datetime as dt
import io
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from ..auth import get_course_for_user, require_role
from ..config import SETTINGS
from ..database import get_db
from ..models import (
    Advisory,
    AttendanceAuditLog,
    CorrectionRequest,
    Course,
    Intervention,
    MarksAuditLog,
    Student,
    User,
)
from ..sanitize import sanitize_csv_cell
from ..services.analytics import course_summary
from ..services.reports import build_report, to_excel, to_pdf

router = APIRouter(tags=["reports"])


def _to_csv_bytes(headers: list[str], rows: list[list[Any]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([sanitize_csv_cell(h) for h in headers])
    for row in rows:
        w.writerow([sanitize_csv_cell(c) for c in row])
    return buf.getvalue().encode("utf-8")


@router.get("/reports/deficits.pdf")
def report_deficits_pdf(
    course_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("faculty", "admin"))],
) -> Response:
    return report(kind="deficit", course_id=course_id, format="pdf", db=db, user=user)


@router.get("/reports/attendance.csv")
def report_attendance_csv(
    course_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("faculty", "admin"))],
) -> Response:
    course = get_course_for_user(db, user, course_id)
    rep = build_report(db, course, "attendance")
    name = f"{course.course_code}_attendance_{dt.date.today().isoformat()}.csv"
    return Response(
        _to_csv_bytes(rep["headers"], rep["rows"]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/reports/marks.csv")
def report_marks_csv(
    course_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("faculty", "admin"))],
) -> Response:
    course = get_course_for_user(db, user, course_id)
    rep = build_report(db, course, "cie")
    name = f"{course.course_code}_marks_{dt.date.today().isoformat()}.csv"
    return Response(
        _to_csv_bytes(rep["headers"], rep["rows"]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/reports/audit.csv")
def report_audit_csv(
    course_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("faculty", "admin"))],
) -> Response:
    course = get_course_for_user(db, user, course_id)
    att_logs = db.query(AttendanceAuditLog, Student).join(
        Student, Student.student_id == AttendanceAuditLog.student_id
    ).filter(AttendanceAuditLog.course_id == course.course_id).all()
    mark_logs = db.query(MarksAuditLog, Student).join(
        Student, Student.student_id == MarksAuditLog.student_id
    ).filter(MarksAuditLog.course_id == course.course_id).all()
    rows: list[list[Any]] = [
        ["Attendance", s.usn, s.name, f"{l.old_status} -> {l.new_status}", l.reason, l.editor_name, str(l.created_at)]
        for l, s in att_logs
    ] + [
        [f"Marks ({l.assessment_name})", s.usn, s.name, f"{l.old_marks} -> {l.new_marks}", l.reason, l.editor_name, str(l.created_at)]
        for l, s in mark_logs
    ]
    name = f"{course.course_code}_audit_{dt.date.today().isoformat()}.csv"
    return Response(
        _to_csv_bytes(["Type", "USN", "Student", "Change", "Reason", "Editor", "Timestamp"], rows),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/reports/{kind}")
def report(
    kind: Literal[
        "attendance",
        "cie",
        "deficit",
        "flagged",
        "subject_performance",
        "correction_audit",
        "intervention_followup",
    ],
    course_id: int,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("faculty", "admin"))],
    format: Literal["pdf", "xlsx"] = "pdf",
    date_from: dt.date | None = None,
    date_to: dt.date | None = None,
    status: Annotated[str | None, Query(description="Critical, Advisory or Safe")] = None,
) -> Response:
    course = get_course_for_user(db, user, course_id)
    if kind in ("attendance", "cie", "deficit"):
        rep = build_report(db, course, kind, date_from, date_to, status)
    elif kind == "flagged":
        rows = [
            r for r in course_summary(db, course.course_id, date_from, date_to)
            if r["risk_level"] in ("Red", "Orange", "Yellow")
        ]
        rep = {
            "title": f"{course.course_code} — Flagged Students Report",
            "headers": ["USN", "Name", "Attendance %", "CIE %", "Risk Level", "Reasons"],
            "rows": [
                [r["usn"], r["name"], r["attendance_pct"], r["cie_pct"], r["risk_level"], "; ".join(r["reasons"])]
                for r in rows
            ],
            "summary": [],
        }
    elif kind == "subject_performance":
        rows = course_summary(db, course.course_id, date_from, date_to)
        rep = {
            "title": f"{course.course_code} — Subject Performance Report",
            "headers": ["USN", "Name", "Attended", "Total", "Attendance %", "CIE %", "Class Avg CIE %", "Risk Level"],
            "rows": [
                [r["usn"], r["name"], r["attended"], r["total_classes"], r["attendance_pct"], r["cie_pct"], r["class_avg_cie"], r["risk_level"]]
                for r in rows
            ],
            "summary": [],
        }
    elif kind == "correction_audit":
        att_logs = db.query(AttendanceAuditLog, Student).join(
            Student, Student.student_id == AttendanceAuditLog.student_id
        ).filter(AttendanceAuditLog.course_id == course.course_id).all()
        mark_logs = db.query(MarksAuditLog, Student).join(
            Student, Student.student_id == MarksAuditLog.student_id
        ).filter(MarksAuditLog.course_id == course.course_id).all()
        audit_rows = [
            ["Attendance", s.usn, s.name, f"{l.old_status} -> {l.new_status}", l.reason, l.editor_name, str(l.created_at)]
            for l, s in att_logs
        ] + [
            [f"Marks ({l.assessment_name})", s.usn, s.name, f"{l.old_marks} -> {l.new_marks}", l.reason, l.editor_name, str(l.created_at)]
            for l, s in mark_logs
        ]
        rep = {
            "title": f"{course.course_code} — Correction Audit Report",
            "headers": ["Type", "USN", "Student", "Change", "Reason", "Editor", "Timestamp"],
            "rows": audit_rows,
            "summary": [],
        }
    else:  # intervention_followup
        invs = db.query(Intervention, Student).join(
            Student, Student.student_id == Intervention.student_id
        ).filter(Intervention.course_id == course.course_id).all()
        rep = {
            "title": f"{course.course_code} — Intervention Follow-up Report",
            "headers": ["USN", "Student", "Issue", "Risk", "Action", "Assigned To", "Status", "Outcome"],
            "rows": [
                [s.usn, s.name, i.issue, i.risk_level, i.action, i.assigned_to, i.status, i.outcome]
                for i, s in invs
            ],
            "summary": [],
        }
    name = f"{course.course_code}_{kind}_{dt.date.today().isoformat()}.{format}"
    if format == "pdf":
        data, mime = to_pdf(rep), "application/pdf"
    else:
        data = to_excel(rep)
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(
        data,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/hod/dashboard")
def hod_dashboard(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(require_role("admin", "faculty"))],
) -> dict[str, Any]:
    courses = (
        db.query(Course).all()
        if user.role in ("admin", "hod")
        else db.query(Course).filter(Course.faculty_id == user.user_id).all()
    )
    total_students = 0
    att_pcts: list[float] = []
    red_count = 0
    low_cie_count = 0
    heatmap = []
    for c in courses:
        summary = course_summary(db, c.course_id)
        total_students += len(summary)
        counts = {"Green": 0, "Yellow": 0, "Orange": 0, "Red": 0}
        for r in summary:
            counts[r["risk_level"]] = counts.get(r["risk_level"], 0) + 1
            if r["attendance_pct"] is not None:
                att_pcts.append(float(r["attendance_pct"]))
            if r["risk_level"] == "Red":
                red_count += 1
            if r["cie_pct"] is not None and r["cie_pct"] < SETTINGS["cie_cutoff"]:
                low_cie_count += 1
        heatmap.append({
            "course_id": c.course_id,
            "course_code": c.course_code,
            "course_name": c.course_name,
            **counts,
        })
    pending_corrections = db.query(CorrectionRequest).filter(CorrectionRequest.status == "Pending").count()
    pending_advisories = db.query(Advisory).filter(Advisory.faculty_approved.is_(False)).count()
    open_interventions = db.query(Intervention).filter(Intervention.status != "Completed").count()
    return {
        "total_students": total_students,
        "total_courses": len(courses),
        "avg_attendance": round(sum(att_pcts) / len(att_pcts), 1) if att_pcts else 0.0,
        "red_alert_students": red_count,
        "low_cie_students": low_cie_count,
        "pending_correction_requests": pending_corrections,
        "pending_advisories": pending_advisories,
        "open_interventions": open_interventions,
        "course_heatmap": heatmap,
    }
