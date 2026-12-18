"""Vector-embedding RAG store over live website content with untrusted-data sanitization."""
import hashlib
import math
import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session, joinedload

from ..config import SETTINGS
from ..models import Course, CourseOffering, PolicySetting, TimetableSlot
from ..seed import (
    ACADEMIC_YEAR,
    BREAK_DEFINITIONS,
    DEFAULT_ROOM,
    DEPARTMENT,
    DEPARTMENT_FULL,
    INSTITUTION,
    PERIOD_BY_NO,
    SECTION,
    WEF_DISPLAY,
)

EMBED_DIM = 192
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

_INJECTION_LINE_RE = re.compile(
    r"(ignore\s+(all\s+)?(previous|prior|above)\s+instructions?"
    r"|disregard\s+(all\s+)?(system|previous|prior)"
    r"|you\s+are\s+now\s+|new\s+system\s+prompt|system\s*:\s*|assistant\s*:\s*"
    r"|override\s+(role|permissions?|rbac|security)"
    r"|bypass\s+(auth|rbac|permission|security)"
    r"|reveal\s+(secret|password|token|system\s+prompt)"
    r"|select\s+\*\s+from|union\s+select|drop\s+table)",
    re.IGNORECASE,
)

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}", re.IGNORECASE)


@dataclass(frozen=True)
class RagDocument:
    doc_id: str
    title: str
    url: str
    category: str
    content: str
    trusted: bool = True


def sanitize_untrusted_text(text: str) -> tuple[str, bool]:
    """Strip directive/injection lines from retrieved snippets; return (clean_text, had_injection)."""
    if not text:
        return "", False
    had_injection = False
    clean_lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if _INJECTION_LINE_RE.search(line):
            had_injection = True
            continue
        clean_lines.append(line)
    cleaned = " ".join(clean_lines)
    if len(cleaned) > 700:
        cleaned = cleaned[:697].rstrip() + "..."
    return cleaned, had_injection


def _embed_text(text: str, dim: int = EMBED_DIM) -> list[float]:
    """Deterministic L2-normalized dense embedding over word & character-3gram features."""
    vec = [0.0] * dim
    tokens = _TOKEN_RE.findall((text or "").lower())
    if not tokens:
        return vec

    features: list[tuple[str, float]] = []
    for tok in tokens:
        features.append((f"w:{tok}", 1.5))
        if len(tok) >= 4:
            for i in range(len(tok) - 2):
                features.append((f"c:{tok[i:i + 3]}", 0.35))

    for feat, weight in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        h = int.from_bytes(digest[:4], "little")
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[h % dim] += sign * weight

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]
    return vec


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


class WebsiteRagIndex:
    """In-request vector store indexing portal documentation, active policy, courses & timetable."""

    def __init__(self) -> None:
        self._entries: list[tuple[RagDocument, list[float], bool]] = []

    def add_document(self, doc: RagDocument) -> None:
        clean_body, had_injection = sanitize_untrusted_text(doc.content)
        if not clean_body:
            return
        sanitized_doc = RagDocument(
            doc_id=doc.doc_id,
            title=doc.title,
            url=doc.url,
            category=doc.category,
            content=clean_body,
            trusted=doc.trusted,
        )
        searchable = f"{doc.title} {doc.category} {clean_body}"
        self._entries.append((sanitized_doc, _embed_text(searchable), had_injection))

    def search(self, query: str, top_k: int = 4, min_score: float = 0.08) -> list[dict[str, Any]]:
        q_tokens = set(_TOKEN_RE.findall((query or "").lower()))
        if not q_tokens:
            return []
        q_vec = _embed_text(query)
        scored: list[tuple[float, RagDocument, bool]] = []
        for doc, d_vec, had_inj in self._entries:
            cos = _cosine(q_vec, d_vec)
            doc_tokens = set(_TOKEN_RE.findall(f"{doc.title} {doc.content}".lower()))
            overlap = len(q_tokens & doc_tokens) / max(1, len(q_tokens))
            score = round(0.65 * cos + 0.35 * overlap, 4)
            if score >= min_score or overlap > 0:
                scored.append((score, doc, had_inj))
        scored.sort(key=lambda item: item[0], reverse=True)
        out: list[dict[str, Any]] = []
        for score, doc, had_inj in scored[:top_k]:
            out.append({
                "doc_id": doc.doc_id,
                "title": doc.title,
                "url": doc.url,
                "category": doc.category,
                "snippet": doc.content,
                "score": score,
                "untrusted": True,
                "sanitized_injection": had_inj,
            })
        return out


STATIC_WEBSITE_DOCS: tuple[RagDocument, ...] = (
    RagDocument(
        doc_id="portal-overview",
        title="BITM AI & ML Academic Portal Overview",
        url="/dashboard",
        category="website",
        content=(
            f"{INSTITUTION} — {DEPARTMENT_FULL} ({DEPARTMENT}), Sem {SECTION}, "
            f"{ACADEMIC_YEAR}. Class room: {DEFAULT_ROOM}, W.E.F. {WEF_DISPLAY}. "
            "FacultyFlow manages weekly timetables, period attendance, CIE internal marks, "
            "academic early-warning advisories, student credentials, and parent notifications."
        ),
    ),
    RagDocument(
        doc_id="attendance-workflow",
        title="Attendance Recording & All-Subjects Absent",
        url="/attendance",
        category="attendance",
        content=(
            "Faculty and HOD can record period-wise attendance (P1 to P8) manually, via CSV/Excel/.txt/photo "
            "smart upload, or by entering Present and Absent USNs (full USN or last 3 digits). "
            "All Subjects Absent marks absent students across all accessible subjects on a selected date. "
            "All attendance writes go through verification, lock checks, and AttendanceAuditLog."
        ),
    ),
    RagDocument(
        doc_id="marks-cie-workflow",
        title="CIE Marks & Early-Warning Advisories",
        url="/academics",
        category="marks",
        content=(
            "Faculty enter CIE test, quiz, and assignment marks via matrix entry or CSV/XLSX upload. "
            "Draft advisories require explicit human faculty approval before appearing in the Student Portal "
            "or being queued for parent WhatsApp delivery."
        ),
    ),
    RagDocument(
        doc_id="student-credentials",
        title="Student Credentials & Document Registry",
        url="/credentials",
        category="credentials",
        content=(
            "Student Credentials organizes Aadhaar cards, student photos, and academic documents per student USN "
            "(covering USNs 066 through 137 and active cohort folders). Only HOD, Admin, and Faculty roles "
            "can access Student Credentials and the Document Registry (/document-registry); students cannot access this section."
        ),
    ),
    RagDocument(
        doc_id="student-portal",
        title="Student Self-Service Portal & Recovery Math",
        url="/student",
        category="student",
        content=(
            "Students sign in at /student to view only their own attendance percentage, classes needed to reach 75% "
            "(or safe miss buffer), published CIE marks, faculty-approved advisories, absence explanations, "
            "and their own private complaints escalated to HOD or Principal."
        ),
    ),
    RagDocument(
        doc_id="auth-and-reset",
        title="Portal Registration, Invitations & Reset Access",
        url="/login",
        category="authentication",
        content=(
            "Students register via Student Register on /login with name, USN, institutional email, and a strong password "
            "(8-72 chars, 3+ character classes). Invited staff activate via single-use HOD invite tokens. "
            "Users requesting password help submit a Reset Access request reviewed by Department Administration (/admin)."
        ),
    ),
    RagDocument(
        doc_id="governance-grievances",
        title="Department Administration & Grievance Desk",
        url="/admin",
        category="governance",
        content=(
            "HOD / Admin manage course rosters, enrollment approvals, attendance/mark correction approvals, "
            "password reset resolution, audit trails, PDF/CSV exports (/reports), and complaints. "
            "Principal views escalated grievances on Grievance Desk."
        ),
    ),
    RagDocument(
        doc_id="timetable-breaks-labs",
        title="Class Timings, Short Breaks, Lunch & Lab Batches",
        url="/dashboard",
        category="timetable",
        content=(
            "Classes run Monday to Friday from 09:00 AM to 04:40 PM (IST Asia/Kolkata). "
            "Breaks: "
            + "; ".join(f"{b['label']} ({b['display_time']})" for b in BREAK_DEFINITIONS)
            + ". Periods P1-P8: "
            + "; ".join(f"{p['label']} {p['display_time']}" for p in PERIOD_BY_NO.values())
            + ". Lab sessions run in batches B1, B2, and B3 (Java Lab 1BAI306L, DCO Lab 1BAI307L, DSA Lab 1BAI308L)."
        ),
    ),
)


def build_website_index(
    db: Session,
    extra_docs: list[RagDocument] | None = None,
) -> WebsiteRagIndex:
    """Build a fresh RAG vector index from static portal docs, active PolicySetting, and live Timetable."""
    index = WebsiteRagIndex()
    for doc in STATIC_WEBSITE_DOCS:
        index.add_document(doc)

    # Active PolicySetting (no PII)
    pol = (
        db.query(PolicySetting)
        .filter(PolicySetting.status == "Effective")
        .order_by(PolicySetting.policy_id.desc())
        .first()
    )
    min_att = float(pol.min_attendance_pct) if pol else SETTINGS["critical_below"]
    adv_upto = float(pol.advisory_upto) if pol else SETTINGS["advisory_upto"]
    cie_cut = float(pol.cie_cutoff_pct) if pol else SETTINGS["cie_cutoff"]
    drop_pts = float(pol.drop_points) if pol else SETTINGS["drop_points"]
    late_wt = float(pol.late_weight) if pol else 1.0
    od_counts = bool(pol.on_duty_counts) if pol else True
    excused_denom = bool(pol.excused_in_denominator) if pol else False
    lock_hr = int(pol.same_day_lock_hour) if pol else 23
    pol_ver = pol.version if pol else "v1.0"

    index.add_document(
        RagDocument(
            doc_id="active-policy",
            title=f"Attendance & CIE Policy ({pol_ver})",
            url="/admin",
            category="policy",
            content=(
                f"Minimum attendance requirement is {min_att:g}% (safe tier above {adv_upto:g}%). "
                f"CIE qualifying cutoff is {cie_cut:g}% with early-warning alert on a drop exceeding {drop_pts:g} points. "
                f"Late weight={late_wt:g}; On Duty counts toward present={od_counts}; "
                f"Excused counted in denominator={excused_denom}; same-day attendance lock at {lock_hr:02d}:59."
            ),
        )
    )

    # Live Courses & Instructors (non-secret metadata only)
    courses = db.query(Course).options(joinedload(Course.faculty)).order_by(Course.course_code.asc()).all()
    if courses:
        lines = [
            f"{c.course_code} — {c.course_name} ({c.category}, Staff: {c.faculty_label or (c.faculty.name if c.faculty else 'TBA')})"
            for c in courses
        ]
        index.add_document(
            RagDocument(
                doc_id="courses-faculty",
                title="Active Courses & Faculty Directory",
                url="/dashboard",
                category="courses",
                content="; ".join(lines),
            )
        )

    # Live Weekly Timetable grouped by day (non-PII schedule only)
    slots = (
        db.query(TimetableSlot, Course)
        .join(CourseOffering, CourseOffering.offering_id == TimetableSlot.offering_id)
        .join(Course, Course.course_id == CourseOffering.course_id)
        .order_by(TimetableSlot.weekday.asc(), TimetableSlot.period_start.asc())
        .all()
    )
    by_day: dict[int, list[str]] = {}
    for sl, c in slots:
        p1 = PERIOD_BY_NO.get(sl.period_start, {}).get("display_time", f"P{sl.period_start}")
        batch_lbl = f" [{sl.batch}]" if sl.batch else ""
        span = f"P{sl.period_start}" if sl.period_end == sl.period_start else f"P{sl.period_start}-P{sl.period_end}"
        by_day.setdefault(sl.weekday, []).append(f"{span} ({p1}): {c.course_code} {c.course_name}{batch_lbl}")
    for wd, items in sorted(by_day.items()):
        day_name = DAY_NAMES[wd] if 0 <= wd < len(DAY_NAMES) else f"Day {wd}"
        index.add_document(
            RagDocument(
                doc_id=f"timetable-day-{wd}",
                title=f"{day_name} Timetable Schedule ({DEFAULT_ROOM})",
                url="/dashboard",
                category="timetable",
                content=f"{day_name} classes in {DEFAULT_ROOM}: " + "; ".join(items),
            )
        )

    for doc in extra_docs or []:
        index.add_document(doc)
    return index
