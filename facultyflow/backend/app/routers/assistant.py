from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..auth import get_course_for_user, require_role
from ..config import SETTINGS
from ..database import get_db
from ..models import Course, User
from ..services.analytics import course_summary

router = APIRouter(tags=["assistant"])
STAFF = ("faculty", "admin")

KNOWLEDGE_BASE = [
    {
        "topic": "attendance",
        "source": "College Academic Handbook §4.1 (Attendance Eligibility)",
        "text": f"Students must maintain at least {SETTINGS['critical_below']:g}% attendance in each course to be eligible for semester-end examinations. Attendance between {SETTINGS['critical_below']:g}% and {SETTINGS['advisory_upto']:g}% is in the Advisory band.",
    },
    {
        "topic": "cie",
        "source": "College Examination Policy §2.3 (CIE Rules)",
        "text": f"Continuous Internal Evaluation (CIE) requires a minimum of {SETTINGS['cie_cutoff']:g}% cumulative score. A drop of more than {SETTINGS['drop_points']:g} points between consecutive assessments triggers an academic alert.",
    },
    {
        "topic": "advisory",
        "source": "Faculty Mentoring Guidelines §3.2",
        "text": "AI-generated advisories and parent updates are drafts only. Faculty must review, edit if needed, and explicitly approve before any advisory or WhatsApp message is dispatched.",
    },
]


class AssistantQueryIn(BaseModel):
    query: str
    course_id: int | None = None


@router.post("/assistant/query")
def query_assistant(body: AssistantQueryIn, db: Session = Depends(get_db),
                    user: User = Depends(require_role(*STAFF))):
    q = body.query.strip().lower()
    courses = (
        [get_course_for_user(db, user, body.course_id)]
        if body.course_id
        else (db.query(Course).all() if user.role == "admin" else db.query(Course).filter(Course.faculty_id == user.user_id).all())
    )

    # 1. RAG Knowledge Base lookup
    if any(k in q for k in ("rule", "requirement", "eligibility", "policy", "handbook", "guideline")):
        hits = [kb for kb in KNOWLEDGE_BASE if kb["topic"] in q or "rule" in q or "requirement" in q or "eligibility" in q]
        if not hits:
            hits = KNOWLEDGE_BASE
        return {
            "answer": " ".join(h["text"] for h in hits),
            "sources": [h["source"] for h in hits],
            "data": [],
            "action_type": "rag_policy",
        }

    if not courses:
        return {"answer": "No courses found for your account.", "sources": [], "data": [], "action_type": "none"}

    all_rows = []
    for c in courses:
        for r in course_summary(db, c.course_id):
            all_rows.append({**r, "course_code": c.course_code})

    # 1b. Specific student lookup by name or USN
    matched_student = [
        r for r in all_rows
        if r["usn"].lower() in q or any(part in q for part in r["name"].lower().split() if len(part) >= 3)
    ]
    if matched_student:
        lines = []
        for r in matched_student:
            reasons_txt = "; ".join(r["reasons"]) if r["reasons"] else "No flags"
            lines.append(
                f"{r['name']} ({r['usn']}) in {r['course_code']}: "
                f"Attendance {r['attendance_pct']}% ({r['attended']}/{r['total_classes']}), "
                f"CIE {r['cie_pct']}% (Class Avg: {r['class_avg_cie']}%), "
                f"Risk: {r['risk_level']}, Consecutive Absences: {r['consecutive_absences']}. "
                f"Flags: {reasons_txt}."
            )
        return {
            "answer": "\n".join(lines),
            "data": matched_student,
            "sources": ["Live Database: students, attendance, marks & risk engine"],
            "action_type": "student_detail",
        }

    # 2. Attendance below threshold
    if "attendance" in q or "below 75" in q or "deficit" in q:
        flagged = [r for r in all_rows if r["attendance_pct"] is not None and r["attendance_pct"] < SETTINGS["critical_below"]]
        return {
            "answer": f"Found {len(flagged)} student(s) below {SETTINGS['critical_below']:g}% attendance.",
            "data": [{"usn": r["usn"], "name": r["name"], "course": r["course_code"], "attendance_pct": r["attendance_pct"], "risk_level": r["risk_level"]} for r in flagged],
            "sources": ["Live Database: attendance & students"],
            "action_type": "attendance_deficit",
        }

    # 3. Low CIE
    if "cie" in q or "marks" in q or "low" in q:
        flagged = [r for r in all_rows if r["cie_pct"] is not None and r["cie_pct"] < SETTINGS["cie_cutoff"]]
        return {
            "answer": f"Found {len(flagged)} student(s) below {SETTINGS['cie_cutoff']:g}% CIE.",
            "data": [{"usn": r["usn"], "name": r["name"], "course": r["course_code"], "cie_pct": r["cie_pct"], "class_avg_cie": r["class_avg_cie"]} for r in flagged],
            "sources": ["Live Database: marks & students"],
            "action_type": "low_cie",
        }

    # 4. At risk / Red alert
    if "risk" in q or "red" in q or "flag" in q:
        flagged = [r for r in all_rows if r["risk_level"] in ("Red", "Orange")]
        return {
            "answer": f"Found {len(flagged)} high/moderate risk student(s) (Red/Orange).",
            "data": [{"usn": r["usn"], "name": r["name"], "course": r["course_code"], "risk_level": r["risk_level"], "reasons": r["reasons"]} for r in flagged],
            "sources": ["Live Risk Engine"],
            "action_type": "risk_summary",
        }

    # 5. Class performance summary
    att_vals = [r["attendance_pct"] for r in all_rows if r["attendance_pct"] is not None]
    cie_vals = [r["cie_pct"] for r in all_rows if r["cie_pct"] is not None]
    avg_att = round(sum(att_vals) / len(att_vals), 1) if att_vals else 0.0
    avg_cie = round(sum(cie_vals) / len(cie_vals), 1) if cie_vals else 0.0
    return {
        "answer": f"Across {len(all_rows)} student(s): average attendance is {avg_att}%, average CIE is {avg_cie}%.",
        "data": [{"total_students": len(all_rows), "avg_attendance": avg_att, "avg_cie": avg_cie}],
        "sources": ["Live Database Summary"],
        "action_type": "class_summary",
    }
