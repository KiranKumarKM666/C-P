"""OCR & Notepad roll-call parser with strict roster-only matching (proposals only, never auto-commits)."""
import io
import logging
import re
from collections.abc import Iterable
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError

logger = logging.getLogger(__name__)

PARSER_VERSION = "ocr-roster-parser-v1.0"
MAX_IMAGE_BYTES = 5 * 1024 * 1024
ALLOWED_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")

LABEL_MAP = {
    "present": "Present",
    "p": "Present",
    "absent": "Absent",
    "absentees": "Absent",
    "a": "Absent",
    "late": "Late",
    "l": "Late",
    "on duty": "On Duty",
    "onduty": "On Duty",
    "od": "On Duty",
    "excused": "Excused",
    "e": "Excused",
}

# Matches full USNs (e.g. 3BR25AI042) or numeric suffix fragments (e.g. 042, 007)
TOKEN_RE = re.compile(r"\b(\d[A-Z0-9]{2,}|\d{2,4})\b", re.IGNORECASE)
LABEL_RE = re.compile(r"\b(on\s*duty|onduty|absentees|absent|present|excused|late|od|p|a|l|e)\b", re.IGNORECASE)


def extract_text_from_image(raw: bytes, filename: str) -> tuple[str, str]:
    """Validate image and extract text via Pillow+Tesseract if installed, else simulated fallback."""
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError("Image exceeds the 5 MB limit")
    name = (filename or "").lower()
    if not name.endswith(ALLOWED_IMAGE_EXTS):
        raise ValueError("Only PNG, JPG, JPEG, and WEBP images are supported")

    try:
        img_raw = Image.open(io.BytesIO(raw))
        img_l = ImageOps.exif_transpose(img_raw).convert("L")
        img = ImageOps.autocontrast(img_l)
    except (UnidentifiedImageError, OSError, ValueError):
        raise ValueError("Invalid or unreadable image file") from None

    try:
        import pytesseract  # type: ignore[import-not-found]
        text = pytesseract.image_to_string(img)
        if text and text.strip():
            return text.strip(), "tesseract_local"
    except (ImportError, OSError, RuntimeError) as exc:
        logger.debug("Optional pytesseract OCR unavailable: %s", exc)

    return "", "simulated_offline"


def parse_roll_call(text: str, roster: Iterable[Any]) -> dict[str, Any]:
    """Parse pasted roll-call text against the selected course roster without auto-committing."""
    roster_list = list(roster)
    proposals = []
    ambiguous = []
    unmatched = []
    duplicates = []
    unclassified = []
    seen_tokens = set()

    current_section_status = None
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]

    for line_no, line in enumerate(lines, 1):
        # Check if line is a header like "Absentees:" or "On Duty:"
        header_match = re.match(r"^(absentees|absent|present|late|on\s*duty|od|excused)\s*[:\-]\s*(.*)$", line, re.IGNORECASE)
        if header_match:
            lbl = re.sub(r"\s+", " ", header_match.group(1).lower())
            current_section_status = LABEL_MAP.get(lbl)
            rest = header_match.group(2).strip()
            if not rest:
                continue
            work_line = rest
        else:
            work_line = line

        tokens = TOKEN_RE.findall(work_line)
        labels = LABEL_RE.findall(work_line)

        if not tokens:
            unclassified.append({"line": line_no, "text": line, "reason": "No USN or roll fragment found"})
            continue

        # Determine line status: explicit label on line, or section header
        line_status = None
        if labels:
            lbl = re.sub(r"\s+", " ", labels[-1].lower())
            line_status = LABEL_MAP.get(lbl)
        elif current_section_status:
            line_status = current_section_status

        if line_status is None:
            unclassified.append({"line": line_no, "text": line, "reason": "No recognized status label (Present/Absent/Late/OD/Excused)"})
            continue

        for raw_tok in tokens:
            tok = raw_tok.upper()  # Preserve leading zeroes; never blindly convert O -> 0
            if tok in seen_tokens:
                duplicates.append({"line": line_no, "token": tok, "status": line_status})
                continue
            seen_tokens.add(tok)

            exact = [s for s in roster_list if s.usn.upper() == tok]
            matches = exact if exact else [s for s in roster_list if s.usn.upper().endswith(tok)]

            if len(matches) == 1:
                s = matches[0]
                proposals.append({
                    "line": line_no,
                    "token": tok,
                    "student_id": s.student_id,
                    "usn": s.usn,
                    "name": s.name,
                    "proposed_status": line_status,
                    "confidence": 0.98 if exact else 0.88,
                })
            elif len(matches) > 1:
                ambiguous.append({
                    "line": line_no,
                    "token": tok,
                    "proposed_status": line_status,
                    "candidates": [{"student_id": c.student_id, "usn": c.usn, "name": c.name} for c in matches],
                })
            else:
                unmatched.append({"line": line_no, "token": tok, "proposed_status": line_status})

    return {
        "parser_version": PARSER_VERSION,
        "proposals": proposals,
        "ambiguous": ambiguous,
        "unmatched": unmatched,
        "duplicates": duplicates,
        "unclassified": unclassified,
        "requires_confirmation": True,
    }
