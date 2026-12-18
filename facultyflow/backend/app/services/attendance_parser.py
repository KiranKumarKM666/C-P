"""WhatsApp attendance parser: many typing styles (and AI/vision output) -> structured blocks.

Pure functions, no database. Parsing only extracts what the teacher wrote; the router validates
everything against the roster and permissions, and nothing is saved until the teacher replies YES.
"""
import base64
import json
import re
from dataclasses import dataclass, field
from datetime import date as Date, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SESSION_PERIOD = {"FN": 1, "AN": 5, "full_day": 1}  # no session column exists: FN/full day -> period 1, AN -> period 5

# Common Kannada-English words, rewritten to English before parsing (order matters).
KANNADA = [
    (r"\bgairu\s*ha+jar[a-z]*|\bgairha+jar[a-z]*|\bbandilla\b|\bbarlilla\b|\bbaralilla\b", " absent "),
    (r"\bha+jar[a-z]*|\bbandidd?are\b|\bbandavru\b", " present "),
    (r"\b(?:mattu|mathu|matthu)\b", ","),
    (r"\b(?:indu|ivattu)\b", " today "),
    (r"\bninne\b", " yesterday "),
    (r"\b(?:baaki|baki|ulidavaru)\s+(?:ella|yella|ellaru|ellru)\b", " all remaining "),
    (r"\b(?:idare|iddare|aagiddare)\b", " "),
]
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
MONTH = (r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
         r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
DATES = [
    (re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b"), "ymd"),
    (re.compile(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4}|\d{2})\b"), "dmy"),  # Indian order: day first
    (re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{MONTH}\.?(?:,?\s+(\d{{4}}))?\b", re.I), "d_mon"),
    (re.compile(rf"\b{MONTH}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?\b", re.I), "mon_d"),
    (re.compile(r"\btoday\b", re.I), "today"),
    (re.compile(r"\byesterday\b", re.I), "yesterday"),
]
NO_YEAR = re.compile(r"\b\d{1,2}/\d{1,2}\b")
USN = re.compile(r"\A\d[A-Z]{2}\d{2}[A-Z]{2,3}\d{3}\Z")
SECTION_INLINE = re.compile(r"\b(\d?[A-Za-z])\s+section\b|\bsection\s*[:\-]?\s*(\d?[A-Za-z])\b", re.I)
SECTION_LINE = re.compile(r"\A\s*(\d?[A-Za-z])\s*(?:[,\-]\s*(.*))?\Z")  # "B" or "B, 18/12/2026"
SUBJECT = re.compile(r"\bsubject\s*[:\-]\s*([A-Za-z0-9&\- ]{2,30}?)\s*\Z", re.I)
PERIOD = re.compile(r"\bperiod\s*[:\-]?\s*(\d{1,2})\b|\b(\d)(?:st|nd|rd|th)\s+period\b", re.I)
SESSIONS = [(re.compile(r"\bFN\b|\bforenoon\b|\bmorning\b"), "FN"), (re.compile(r"\b(?:forenoon|morning)\b", re.I), "FN"),
            (re.compile(r"\bAN\b"), "AN"), (re.compile(r"\bafternoon\b", re.I), "AN"),
            (re.compile(r"\bfull[\s\-]?day\b", re.I), "full_day")]
COMPLETE = re.compile(r"\b(?:all\s+(?:the\s+)?)?(?:remaining|other|rest)(?:\s+all)?(?:\s+of\s+the)?(?:\s+enrolled)?"
                      r"(?:\s+students?)?(?:\s+(?:are|were|is))?\s+(present|absent)\b", re.I)
STATUS_WORD = re.compile(r"\b(present|absent|late)\b", re.I)
STATUS_LABEL = re.compile(r"\A\s*([pal])\s*(?:[:\-]|(?=\s+\d))", re.I)  # "P: 066", "A - 070", "P 066"
CHANGE = re.compile(r"\bfrom\s+(present|absent|late)\s+to\s+(present|absent|late)\b", re.I)
HYPHENS = re.compile(r"\b\d{2,3}(?:\s*[-–]\s*\d{2,3})+\b")
TO_RANGE = re.compile(r"\b\d{2,3}\s+to\s+\d{2,3}\b", re.I)
QUERY = re.compile(r"\?\s*\Z|\A\s*(?:show|check|status|how\s+many|what\s+is)\b", re.I)


@dataclass
class Block:
    """One section's worth of attendance, in the shape of the documented JSON schema."""
    intent: str = "submit_attendance"
    input_type: str = "text"
    section: str = ""
    date: Date | None = None
    subject: str = ""
    session: str | None = None
    period: int | None = None
    present: list[str] = field(default_factory=list)
    absent: list[str] = field(default_factory=list)
    late: list[str] = field(default_factory=list)
    remove: list[str] = field(default_factory=list)
    expect: dict = field(default_factory=dict)  # token -> status it must have now ("change X from A to P")
    complete: str | None = None  # "Present"/"Absent": all remaining enrolled students get this status
    uncertain: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    by_ai: bool = False

    def lists(self):
        return (("Present", self.present), ("Absent", self.absent), ("Late", self.late))

    def as_json(self):
        return dict(intent=self.intent, input_type=self.input_type, section=self.section or None,
                    date=self.date.isoformat() if self.date else None, subject=self.subject or None,
                    session=self.session, period=self.period, present=self.present, absent=self.absent,
                    late=self.late, remove=self.remove, complete=self.complete, uncertain=self.uncertain,
                    unclassified=[], requires_clarification=bool(self.errors or self.uncertain),
                    clarification_reason="; ".join(self.errors) or None)


def kannada_to_english(text):
    for pattern, english in KANNADA:
        text = re.sub(pattern, english, text, flags=re.I)
    return text


def find_date(line, today):
    """Return (date, line without the date text, error)."""
    for regex, kind in DATES:
        m = regex.search(line)
        if not m:
            continue
        rest = line[:m.start()] + " " + line[m.end():]
        try:
            if kind == "today":
                return today, rest, None
            if kind == "yesterday":
                return today - timedelta(days=1), rest, None
            if kind == "ymd":
                return Date(int(m[1]), int(m[2]), int(m[3])), rest, None
            if kind == "dmy":
                return Date(int(m[3]) + (2000 if len(m[3]) == 2 else 0), int(m[2]), int(m[1])), rest, None
            day, mon, year = (m[1], m[2], m[3]) if kind == "d_mon" else (m[2], m[1], m[3])
            value = Date(int(year) if year else today.year, MONTHS.index(mon[:3].lower()) + 1, int(day))
            if not year and value > today:  # "28 Dec" sent in January means last year
                value = value.replace(year=value.year - 1)
            return value, rest, None
        except ValueError:
            return None, rest, f"'{m[0].strip()}' is not a valid date"
    if NO_YEAR.search(line):
        return None, NO_YEAR.sub(" ", line), "Write the full date with the year, e.g. 18/12/2026"
    return None, line, None


def id_tokens(text, pad=False):
    """Split on commas, spaces, semicolons and newlines; returns (ids, bad_tokens).

    Typed numbers must have 3 digits; pad=True (photos only) reads a handwritten "66" as 066."""
    ids, bad = [], []
    for raw in re.split(r"[\s,;/]+", text):
        token = raw.strip(" .:-()[]").upper()
        if not token or not any(c.isdigit() for c in token):
            continue
        if USN.fullmatch(token):
            ids.append(token)
        elif token.isdigit() and (len(token) == 3 or pad and len(token) == 2):
            ids.append(token.zfill(3))
        else:
            bad.append(raw.strip()[:20])
    return ids, bad


def detect_intent(text):
    lowered = text.lower()
    if re.search(r"\b(?:cancel|delete)\s+(?:the\s+)?attendance\b", lowered):
        return "cancel_attendance"
    if re.search(r"\breplace\s+attendance\b", lowered):
        return "replace_attendance"
    if re.search(r"\bcorrection\b|\bchange\b", lowered):
        return "correct_attendance"
    if re.search(r"\bremove\b", lowered):
        return "remove_student"
    if re.search(r"^\s*add\b", lowered, re.M):
        return "add_student"
    if QUERY.search(text.strip()) and not re.search(r"\d{3}", text):
        return "query_attendance"
    return "submit_attendance"


def parse_text(text, today):
    """Parse a free-form teacher message into blocks (one per section). None if it is not about attendance."""
    text = kannada_to_english((text or "")[:3000])
    intent = detect_intent(text)
    blocks, block, current = [], Block(intent=intent), None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.lower() == "attendance":
            continue
        sec = SECTION_INLINE.search(line)
        line_match = None if sec else SECTION_LINE.match(line)
        if line_match and line_match[1].upper() in "PAL" and id_tokens(find_date(line_match[2] or "", today)[1])[0]:
            line_match = None  # "A - 070, 071" is an absent list, not section A
        section = (sec[1] or sec[2]) if sec else (line_match[1] if line_match else None)
        if section:
            if block.section:  # a second section starts a new block with the same header details
                blocks.append(block)
                block = Block(intent=intent, date=block.date, subject=block.subject, session=block.session,
                              period=block.period)
            block.section, current = section.upper(), None
            line = SECTION_INLINE.sub(" ", line) if sec else (line_match[2] or "")
        day, line, error = find_date(line, today)
        if error:
            block.errors.append(error)
        if day:
            if block.date and block.date != day:
                block.errors.append("Two different dates are given")
            block.date = day
        if m := SUBJECT.search(line):
            block.subject, line = m[1].strip(), line[:m.start()]
        if m := PERIOD.search(line):
            block.period, line = int(m[1] or m[2]), line[:m.start()] + " " + line[m.end():]
            if not 1 <= block.period <= 8:
                block.errors.append("Period must be a number from 1 to 8")
        for regex, name in SESSIONS:
            if regex.search(line):
                block.session, line = name, regex.sub(" ", line)
        if m := COMPLETE.search(line):
            block.complete, line = m[1].title(), line[:m.start()] + " " + line[m.end():]
        for chain in [*HYPHENS.finditer(line), *TO_RANGE.finditer(line)]:
            if len(re.findall(r"\d+", chain[0])) == 2:  # "066-070" may mean a range: never expand it
                block.errors.append(f"'{chain[0]}' looks like a range; list each number")
                line = line.replace(chain[0], " ")
        line = re.sub(r"(?<=\d)\s*[-–]\s*(?=\d)", ",", line)  # 066-067-068 is a list

        change = CHANGE.search(line)
        if change:
            status, line = change[2].title(), line[:change.start()] + " " + line[change.end():]
        else:
            words = {w.title() for w in STATUS_WORD.findall(line)}
            if label := STATUS_LABEL.match(line):
                words.add({"P": "Present", "A": "Absent", "L": "Late"}[label[1].upper()])
                line = line[label.end():]
            if len(words) > 1:
                block.errors.append(f"Put present and absent numbers on separate lines: '{raw_line.strip()[:40]}'")
                continue
            status = words.pop() if words else None
        line = STATUS_WORD.sub(" ", line)
        removing = re.search(r"\b(?:remove|delete)\b", line, re.I)
        ids, bad = id_tokens(line)
        if bad:
            block.errors.append("Unrecognised student numbers: " + ", ".join(bad[:5]))
        if status:
            current = status
        if not ids:
            continue
        if removing:
            block.remove.extend(ids)
        elif current:
            dict(block.lists())[current].extend(ids)
            if change:
                block.expect.update({i: change[1].title() for i in ids})
        else:
            block.errors.append("Numbers without PRESENT/ABSENT: " + ", ".join(ids[:5]))
    blocks.append(block)
    if not any(b.section or b.present or b.absent or b.late or b.remove for b in blocks):
        return None  # not recognisably attendance: help reply or the optional AI reader
    for b in blocks:
        for _, values in b.lists():
            values[:] = dict.fromkeys(values)  # the same number repeated under one status is one entry
        b.date = b.date or today  # no date means today; it is shown back for confirmation
        if not b.section:
            b.errors.append("Section is missing (e.g. 'B section')")
        if not (b.present or b.absent or b.late or b.remove) and b.intent not in ("cancel_attendance", "query_attendance"):
            b.errors.append("No student numbers found")
    return blocks


# ── AI fallback and photo reading (output is schema-checked, then validated like typed text) ──

class AIBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: Literal["submit_attendance", "correct_attendance", "replace_attendance", "add_student",
                    "remove_student", "cancel_attendance", "query_attendance", "unknown_intent"]
    section: str | None = Field(default=None, max_length=4)
    date: Date | None = None
    subject: str | None = Field(default=None, max_length=30)
    session: Literal["FN", "AN", "full_day"] | None = None
    present: list[str] = Field(default_factory=list, max_length=300)
    absent: list[str] = Field(default_factory=list, max_length=300)
    uncertain: list[str] = Field(default_factory=list, max_length=100)
    unclassified: list[str] = Field(default_factory=list, max_length=100)
    requires_clarification: bool
    clarification_reason: str | None = Field(default=None, max_length=300)


class AIResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sections: list[AIBlock] = Field(min_length=1, max_length=10)


AI_RULES = """Reply with JSON only: {{"sections": [{{"intent": one of submit_attendance|correct_attendance|
replace_attendance|add_student|remove_student|cancel_attendance|query_attendance|unknown_intent,
"section": str|null, "date": "YYYY-MM-DD"|null, "subject": str|null, "session": "FN"|"AN"|"full_day"|null,
"present": [str], "absent": [str], "uncertain": [str], "unclassified": [str],
"requires_clarification": bool, "clarification_reason": str|null}}]}}
One object per class section. Today is {today} (Asia/Kolkata). Copy student numbers exactly as written
(roll numbers like 066 or full USNs like 3BR25AI066). Never invent or guess numbers, dates or sections.
Put any number you cannot read with certainty in "uncertain" (write what you see, e.g. "6?" or "07?"),
and numbers whose PRESENT/ABSENT group is unclear in "unclassified". Never infer absent students from
present ones."""
TEXT_PROMPT = AI_RULES + "\nTeacher's WhatsApp message:\n<<<\n{text}\n>>>"
IMAGE_PROMPT = (AI_RULES + "\nThe image is a photo of a handwritten attendance sheet. Read section, date, "
                "the PRESENT list and the ABSENT list. Teacher's caption (may be empty): <<<{text}>>>")


def from_ai(raw, today, input_type):
    """Schema-check provider output and convert it to blocks; None if unusable."""
    try:
        raw = re.sub(r"\A```(?:json)?|```\Z", "", raw.strip()).strip()
        result = AIResult.model_validate(json.loads(raw))
    except Exception:
        return None
    blocks = []
    for item in result.sections:
        if item.intent == "unknown_intent":
            return None
        b = Block(intent=item.intent, input_type=input_type, section=(item.section or "").upper(),
                  date=item.date or today, subject=item.subject or "", session=item.session, by_ai=True,
                  uncertain=[u[:12] for u in item.uncertain])
        for status, values in (("Present", item.present), ("Absent", item.absent)):
            ids, bad = id_tokens(" ".join(values), pad=input_type == "image")
            dict(b.lists())[status].extend(ids)
            b.uncertain.extend(bad)  # anything that is not a clean number goes back to the teacher
        if item.unclassified:
            b.errors.append("Not clear if present or absent: " + ", ".join(v[:12] for v in item.unclassified[:10]))
        if item.requires_clarification and item.clarification_reason:
            b.errors.append(item.clarification_reason)
        if not b.section:
            b.errors.append("Section is missing")
        if not (b.present or b.absent or b.uncertain) and item.intent not in ("cancel_attendance", "query_attendance"):
            b.errors.append("No student numbers found")
        blocks.append(b)
    return blocks


def ai_parse_text(text, today):
    from .ai import _call_provider

    try:
        return from_ai(_call_provider(TEXT_PROMPT.format(today=today, text=text[:1500])), today, "text")
    except Exception:  # provider/network failures fall back to the help reply
        return None


def ai_read_image(data, mime, caption, today):
    """Send the original image bytes, untouched (only base64-encoded for transport), to the vision model."""
    from .ai import _call_provider

    prompt = IMAGE_PROMPT.format(today=today, text=(caption or "")[:300])
    return from_ai(_call_provider(prompt, image=(base64.b64encode(data).decode(), mime)), today, "image")
