"""Phase 5: Role-Aware Academic Assistant (Narrow Permission-Checked Tools, Draft-Only Actions)."""
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..auth import get_course_for_user, get_current_user
from ..config import SETTINGS
from ..database import get_db
from ..models import Complaint, Course, CourseOffering, Student, User
from ..services import analytics, policy_calc

router = APIRouter(tags=["assistant"])

KNOWLEDGE_BASE = [
    {
        "topic": "attendance",
        "source": "Phase 0 Institutional Decision Record §A/E (Attendance Policy v1.0)",
        "text": "Present, Late, and On Duty count toward attendance under v1.0; Excused is excluded from the eligible denominator; same-day lock occurs at 23:59.",
    },
    {
        "topic": "cie",
        "source": "College Examination Policy §2.3 (CIE Rules)",
        "text": f"Continuous Internal Evaluation (CIE) benchmark uses the configured cutoff ({SETTINGS['cie_cutoff']:g}%). Unpublished mark drafts are excluded from student views and AI answers.",
    },
    {
        "topic": "advisory",
        "source": "Faculty Mentoring Guidelines §3.2",
        "text": "AI-generated advisories, message drafts, and voice-initiated actions are drafts only and require explicit human confirmation before sending.",
    },
]


class AssistantQueryIn(BaseModel):
    query: str
    course_id: int | None = None
    voice_initiated: bool = False


def tool_get_my_attendance(db: Session, user: User, course_id: int | None = None) -> dict[str, Any]:
    enrollments = db.query(Student).filter(func.lower(Student.email) == user.email.lower()).all()
    if course_id:
        enrollments = [s for s in enrollments if s.course_id == course_id]
    summaries: list[dict[str, Any]] = []
    for st in enrollments:
        off = db.query(CourseOffering).filter(CourseOffering.course_id == st.course_id).first()
        if off:
            summaries.append(policy_calc.student_offering_summary(db, st, off))
        else:
            rows = analytics.course_summary(db, st.course_id)
            match = next((r for r in rows if r["student_id"] == st.student_id), None)
            if match:
                summaries.append(match)
    return {
        "tool": "get_my_attendance",
        "answer": "; ".join(s.get("plain_language", f"{s.get('attendance_pct')}%") for s in summaries) or "No enrolled courses found.",
        "data": summaries,
        "sources": [f"policy_calc:{s.get('policy', {}).get('version', 'v1.0')}" for s in summaries] or ["Student Enrollments"],
        "action_type": "student_attendance",
    }


def tool_get_my_complaints(db: Session, user: User) -> dict[str, Any]:
    cmps = db.query(Complaint).filter(Complaint.student_user_id == user.user_id).order_by(Complaint.created_at.desc()).all()
    data = [
        {"reference_code": c.reference_code, "category": c.category, "status": c.status, "escalated_to": c.escalated_to}
        for c in cmps
    ]
    return {
        "tool": "get_my_complaints",
        "answer": f"You have {len(data)} private complaint(s) on record.",
        "data": data,
        "sources": ["Private Complaint Records (caller-scoped)"],
        "action_type": "student_complaints",
    }


def tool_get_course_roster(db: Session, user: User, course_id: int) -> dict[str, Any]:
    if user.role not in ("faculty", "admin", "hod"):
        raise HTTPException(403, "Roster lookup requires faculty or HOD role")
    c = get_course_for_user(db, user, course_id)
    roster = db.query(Student).filter(Student.course_id == c.course_id).order_by(Student.usn).all()
    return {
        "tool": "get_course_roster",
        "answer": f"Course {c.course_code} has {len(roster)} enrolled student(s).",
        "data": [{"student_id": s.student_id, "usn": s.usn, "name": s.name} for s in roster],
        "sources": [f"Course Roster: {c.course_code}"],
        "action_type": "course_roster",
    }


def tool_draft_message(user: User, _q: str, matched_rows: list[dict[str, Any]], voice_initiated: bool) -> dict[str, Any]:
    if user.role not in ("faculty", "admin", "hod"):
        raise HTTPException(403, "Only faculty or HOD may draft outbound messages")
    target = matched_rows[0] if matched_rows else {"name": "Selected Student", "usn": "N/A", "attendance_pct": "N/A"}
    draft_text = (
        f"Academic update for {target.get('name')} ({target.get('usn')}): "
        f"Current attendance is {target.get('attendance_pct')}%. Please connect with your mentor via FacultyFlow."
    )
    return {
        "tool": "draft_message",
        "answer": "Prepared an editable message draft card. Review recipients and confirm explicitly before sending.",
        "draft_card": {
            "channel": "whatsapp",
            "purpose": "attendance",
            "recipient_student": target.get("usn"),
            "draft_text": draft_text,
            "requires_human_confirmation": True,
            "voice_confirmation_note": "Voice-initiated drafts never send automatically." if voice_initiated else None,
        },
        "data": [target],
        "sources": ["Structured Attendance/Risk Record"],
        "action_type": "draft_card",
    }


@router.post("/assistant/query")
def query_assistant(
    body: AssistantQueryIn,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
) -> dict[str, Any]:
    """Execute narrow, session-scoped assistant tools; prompt text cannot override identity or role."""
    q = body.query.strip().lower()

    if any(k in q for k in ("rule", "requirement", "eligibility", "policy", "handbook", "guideline")):
        hits = [kb for kb in KNOWLEDGE_BASE if kb["topic"] in q or "rule" in q or "policy" in q or "eligibility" in q] or KNOWLEDGE_BASE
        return {
            "answer": " ".join(h["text"] for h in hits),
            "sources": [h["source"] for h in hits],
            "data": [],
            "action_type": "rag_policy",
        }

    if user.role == "student":
        if "complaint" in q:
            return tool_get_my_complaints(db, user)
        if "roster" in q or "all student" in q or ("draft" in q and "message" in q):
            raise HTTPException(403, "Students can only query their own attendance, marks, and complaints")
        other_usn = db.query(Student).filter(func.lower(Student.email) != user.email.lower()).all()
        for os_row in other_usn:
            if os_row.usn.lower() in q:
                raise HTTPException(403, "Cross-student access denied: you may only query your own records")
        return tool_get_my_attendance(db, user, body.course_id)

    courses = (
        [get_course_for_user(db, user, body.course_id)]
        if body.course_id
        else (db.query(Course).all() if user.role in ("admin", "hod") else db.query(Course).filter(Course.faculty_id == user.user_id).all())
    )
    if "roster" in q and body.course_id:
        return tool_get_course_roster(db, user, body.course_id)
    if not courses:
        return {"answer": "No courses found for your account.", "sources": [], "data": [], "action_type": "none"}

    all_rows = []
    for c in courses:
        for r in analytics.course_summary(db, c.course_id):
            all_rows.append({**r, "course_code": c.course_code})

    matched_student = [
        r for r in all_rows
        if r["usn"].lower() in q or any(part in q for part in r["name"].lower().split() if len(part) >= 3)
    ]

    if "draft" in q or "send" in q or "parent" in q or "message" in q:
        return tool_draft_message(user, q, matched_student or all_rows[:1], body.voice_initiated)

    if matched_student:
        lines = [
            f"{r['name']} ({r['usn']}) in {r['course_code']}: Attendance {r['attendance_pct']}% ({r['attended']}/{r['total_classes']}), "
            f"CIE {r['cie_pct']}%, Risk {r['risk_level']}."
            for r in matched_student
        ]
        return {
            "tool": "get_student_summary",
            "answer": "\n".join(lines),
            "data": matched_student,
            "sources": ["Live Database: students, attendance, marks"],
            "action_type": "student_detail",
        }

    if "attendance" in q or "below" in q or "deficit" in q:
        flagged = [r for r in all_rows if r["attendance_pct"] is not None and r["attendance_pct"] < SETTINGS["critical_below"]]
        return {
            "answer": f"Found {len(flagged)} student(s) below {SETTINGS['critical_below']:g}% attendance.",
            "data": [
                {
                    "usn": r["usn"],
                    "name": r["name"],
                    "course": r["course_code"],
                    "attendance_pct": r["attendance_pct"],
                    "risk_level": r["risk_level"],
                }
                for r in flagged
            ],
            "sources": ["Live Database: attendance & students"],
            "action_type": "attendance_deficit",
        }

    if "cie" in q or "marks" in q or "low" in q:
        flagged = [r for r in all_rows if r["cie_pct"] is not None and r["cie_pct"] < SETTINGS["cie_cutoff"]]
        return {
            "answer": f"Found {len(flagged)} student(s) below {SETTINGS['cie_cutoff']:g}% CIE.",
            "data": [
                {
                    "usn": r["usn"],
                    "name": r["name"],
                    "course": r["course_code"],
                    "cie_pct": r["cie_pct"],
                    "class_avg_cie": r["class_avg_cie"],
                }
                for r in flagged
            ],
            "sources": ["Live Database: marks & students"],
            "action_type": "low_cie",
        }

    if "risk" in q or "red" in q or "flag" in q:
        flagged = [r for r in all_rows if r["risk_level"] in ("Red", "Orange")]
        return {
            "answer": f"Found {len(flagged)} high/moderate risk student(s).",
            "data": [
                {
                    "usn": r["usn"],
                    "name": r["name"],
                    "course": r["course_code"],
                    "risk_level": r["risk_level"],
                    "reasons": r["reasons"],
                }
                for r in flagged
            ],
            "sources": ["Live Risk Engine"],
            "action_type": "risk_summary",
        }

    att_vals = [float(r["attendance_pct"]) for r in all_rows if r["attendance_pct"] is not None]
    cie_vals = [float(r["cie_pct"]) for r in all_rows if r["cie_pct"] is not None]
    avg_att = round(sum(att_vals) / len(att_vals), 1) if att_vals else 0.0
    avg_cie = round(sum(cie_vals) / len(cie_vals), 1) if cie_vals else 0.0
    return {
        "answer": f"Across {len(all_rows)} student(s): average attendance is {avg_att}%, average CIE is {avg_cie}%.",
        "data": [{"total_students": len(all_rows), "avg_attendance": avg_att, "avg_cie": avg_cie}],
        "sources": ["Live Database Summary"],
        "action_type": "class_summary",
    }
