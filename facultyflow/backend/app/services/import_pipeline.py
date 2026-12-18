"""Content-checked multi-format attendance & marks import parser with strict roster matching."""
import hashlib
import io
import re
from collections.abc import Iterable
from typing import Any

from . import ocr_parser

PIPELINE_VERSION = "import-pipeline-v2.1"
MAX_FILE_BYTES = 10 * 1024 * 1024

STATUS_ALIASES = {
    "present": "Present", "p": "Present",
    "absent": "Absent", "absentees": "Absent", "a": "Absent",
    "late": "Late", "l": "Late",
    "on duty": "On Duty", "onduty": "On Duty", "od": "On Duty",
    "excused": "Excused", "e": "Excused",
}

MARK_STATUS_ALIASES = {
    "a": ("Absent", None),
    "ab": ("Absent", None),
    "absent": ("Absent", None),
    "ns": ("Not Submitted", None),
    "not submitted": ("Not Submitted", None),
    "ex": ("Exempt", None),
    "exempt": ("Exempt", None),
    "": ("Not Submitted", None),
}

TOKEN_RE = re.compile(r"\b(\d[A-Z0-9]{2,}|\d{2,4})\b", re.IGNORECASE)


def detect_content_type(raw: bytes, filename: str = "") -> str:
    if raw.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")) or (raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"):
        return "image"
    if raw.startswith(b"PK\x03\x04"):
        return "xlsx"
    try:
        txt = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("Unsupported binary file format")
    lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
    first_line = lines[0].lower() if lines else ""
    if "," in first_line and any(k in first_line for k in ("usn", "status", "roll", "marks", "score", "assessment")):
        return "csv"
    if (filename or "").lower().endswith(".csv") and "," in first_line and not first_line.startswith(("absent", "present", "late", "on duty", "excused")):
        return "csv"
    return "txt"


def _match_token(tok: str, roster: list) -> tuple[str, list]:
    upper = tok.upper()
    exact = [s for s in roster if s.usn.upper() == upper]
    if len(exact) == 1:
        return "matched", exact
    suffix = [s for s in roster if s.usn.upper().endswith(upper)]
    if len(suffix) == 1:
        return "matched", suffix
    if len(suffix) > 1:
        return "ambiguous", suffix
    return "unmatched", []


def parse_attendance_source(raw: bytes, filename: str, roster: Iterable[Any], override_text: str | None = None) -> dict[str, Any]:
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError("File exceeds 10 MB limit")
    roster_list = list(roster)
    file_hash = hashlib.sha256(raw).hexdigest()
    ctype = detect_content_type(raw, filename)

    rows_out: list[dict[str, Any]] = []
    seen: set[str] = set()
    detected_headings: set[str] = set()
    has_inline = False
    conflicts: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []
    ambiguous: list[dict[str, Any]] = []
    duplicates: list[dict[str, Any]] = []
    ocr_provider: str | None = None
    extracted_text = ""
    requires_transcription = False

    if ctype == "image":
        txt, ocr_mode = ocr_parser.extract_text_from_image(raw, filename or "upload.png")
        ocr_provider = ocr_mode
        source_type = f"ocr:{ocr_mode}"
        extracted_text = override_text.strip() if (override_text and override_text.strip()) else txt
        requires_transcription = bool(not extracted_text.strip())
        lines = [ln.strip() for ln in extracted_text.splitlines() if ln.strip()]
    elif ctype in ("csv", "xlsx"):
        import pandas as pd  # type: ignore[import-untyped]
        source_type = ctype
        df = pd.read_csv(io.BytesIO(raw), dtype=str, keep_default_na=False) if ctype == "csv" else pd.read_excel(io.BytesIO(raw), dtype=str, keep_default_na=False)
        df.columns = [str(c).strip().lower() for c in df.columns]
        if "roll_no" in df.columns and "usn" not in df.columns:
            df = df.rename(columns={"roll_no": "usn"})
        if "usn" not in df.columns or "status" not in df.columns:
            raise ValueError("Spreadsheet must contain 'usn' and 'status' columns")
        for idx, row in df.dropna(how="all").iterrows():
            tok = str(row.get("usn", "")).strip()
            raw_st = str(row.get("status", "")).strip().lower()
            st = STATUS_ALIASES.get(raw_st)
            if not tok:
                continue
            if tok.upper() in seen:
                duplicates.append({"row": idx + 2, "token": tok.upper(), "error": "Duplicate identifier"})
                continue
            seen.add(tok.upper())
            if st is None:
                conflicts.append({"row": idx + 2, "token": tok, "error": f"Invalid status '{raw_st}'"})
                continue
            kind, matches = _match_token(tok, roster_list)
            if kind == "matched":
                s = matches[0]
                rows_out.append({
                    "source_token": tok, "student_id": s.student_id, "usn": s.usn, "name": s.name,
                    "proposed_status": st, "confidence": 1.0, "source_location": f"Row {idx + 2}",
                })
            elif kind == "ambiguous":
                ambiguous.append({
                    "source_token": tok, "proposed_status": st, "source_location": f"Row {idx + 2}",
                    "candidates": [{"student_id": c.student_id, "usn": c.usn, "name": c.name} for c in matches],
                })
            else:
                unmatched.append({"source_token": tok, "proposed_status": st, "source_location": f"Row {idx + 2}"})

        can_commit = len(conflicts) == 0 and len(duplicates) == 0 and len(ambiguous) == 0 and len(rows_out) > 0
        unmarked = max(0, len(roster_list) - len(rows_out))
        return {
            "source_type": source_type, "file_hash": file_hash, "parser_version": PIPELINE_VERSION,
            "ocr_provider": None, "extracted_text": "", "requires_transcription": False,
            "detected_mode": "full-roster", "rows": rows_out, "ambiguous": ambiguous,
            "unmatched": unmatched, "duplicates": duplicates, "conflicts": conflicts,
            "summary": {
                "matched": len(rows_out), "unmatched": len(unmatched), "ambiguous": len(ambiguous),
                "duplicate": len(duplicates), "conflict": len(conflicts), "unmarked": unmarked,
            },
            "can_commit": can_commit,
        }
    else:
        source_type = "txt"
        extracted_text = raw.decode("utf-8-sig")
        lines = [ln.strip() for ln in extracted_text.splitlines() if ln.strip()]

    # TXT / OCR line parsing supporting ABSENT: ..., PRESENT: ..., and per-line tokens
    current_status = None
    for line_no, line in enumerate(lines, 1):
        hdr = re.match(r"^(absentees|absent|present|late|on\s*duty|od|excused)\b\s*[:\-]?\s*(.*)$", line, re.IGNORECASE)
        if hdr:
            lbl = re.sub(r"\s+", " ", hdr.group(1).lower())
            mapped = STATUS_ALIASES.get(lbl)
            if mapped in ("Absent", "Present"):
                detected_headings.add(mapped)
            current_status = mapped
            work = hdr.group(2).strip()
            if not work:
                continue
        else:
            work = line

        # Check if line has a single inline pair like "021 Present" or "021 A"
        inline_pair = re.match(r"^([A-Z0-9]{2,20})[\s,\-:]+(present|absent|absentees|late|on\s*duty|onduty|od|excused|p|a|l|e)$", work, re.IGNORECASE)
        if inline_pair and not hdr:
            has_inline = True
            tok_up = inline_pair.group(1).upper()
            lbl = re.sub(r"\s+", " ", inline_pair.group(2).lower())
            st = STATUS_ALIASES.get(lbl)
            if tok_up in seen:
                duplicates.append({"line": line_no, "token": tok_up, "error": f"Duplicate identifier {tok_up}"})
                continue
            seen.add(tok_up)
            kind, matches = _match_token(tok_up, roster_list)
            if kind == "matched" and st is not None:
                s = matches[0]
                rows_out.append({
                    "source_token": tok_up, "student_id": s.student_id, "usn": s.usn, "name": s.name,
                    "proposed_status": st, "confidence": 0.95, "source_location": f"Line {line_no}",
                })
            elif kind == "ambiguous" and st is not None:
                ambiguous.append({
                    "source_token": tok_up, "proposed_status": st, "source_location": f"Line {line_no}",
                    "candidates": [{"student_id": c.student_id, "usn": c.usn, "name": c.name} for c in matches],
                })
            elif st is not None:
                unmatched.append({"source_token": tok_up, "proposed_status": st, "source_location": f"Line {line_no}"})
            continue

        # Block/header token extraction (e.g., "ABSENT: 021, 034")
        tokens = TOKEN_RE.findall(work)
        if not tokens:
            continue
        for tok in tokens:
            tok_up = tok.upper()
            if tok_up in seen:
                duplicates.append({"line": line_no, "token": tok_up, "error": f"Duplicate identifier {tok_up}"})
                continue
            seen.add(tok_up)
            st = current_status
            if st is None:
                conflicts.append({"line": line_no, "token": tok_up, "error": "No ABSENT/PRESENT heading found"})
                continue
            kind, matches = _match_token(tok_up, roster_list)
            if kind == "matched" and st is not None:
                s = matches[0]
                rows_out.append({
                    "source_token": tok_up, "student_id": s.student_id, "usn": s.usn, "name": s.name,
                    "proposed_status": st, "confidence": 0.95, "source_location": f"Line {line_no}",
                })
            elif kind == "ambiguous" and st is not None:
                ambiguous.append({
                    "source_token": tok_up, "proposed_status": st, "source_location": f"Line {line_no}",
                    "candidates": [{"student_id": c.student_id, "usn": c.usn, "name": c.name} for c in matches],
                })
            elif st is not None:
                unmatched.append({"source_token": tok_up, "proposed_status": st, "source_location": f"Line {line_no}"})

    # Mixed ABSENT and PRESENT headings in one TXT/OCR list -> conflict blocking commit
    if "Absent" in detected_headings and "Present" in detected_headings:
        conflicts.append({"line": 0, "token": "MIXED", "error": "Mixed ABSENT and PRESENT lists in one file conflict"})
        detected_mode = "conflict"
    elif "Absent" in detected_headings:
        detected_mode = "absent-list"
    elif "Present" in detected_headings:
        detected_mode = "present-list"
    elif has_inline:
        detected_mode = "full-roster"
    else:
        detected_mode = "ambiguous"

    can_commit = (
        detected_mode != "conflict"
        and len(conflicts) == 0
        and len(duplicates) == 0
        and len(ambiguous) == 0
        and len(rows_out) > 0
    )
    unmarked = max(0, len(roster_list) - len(rows_out))
    return {
        "source_type": source_type, "file_hash": file_hash, "parser_version": PIPELINE_VERSION,
        "ocr_provider": ocr_provider, "extracted_text": extracted_text, "requires_transcription": requires_transcription,
        "detected_mode": detected_mode, "rows": rows_out, "ambiguous": ambiguous,
        "unmatched": unmatched, "duplicates": duplicates, "conflicts": conflicts,
        "summary": {
            "matched": len(rows_out), "unmatched": len(unmatched), "ambiguous": len(ambiguous),
            "duplicate": len(duplicates), "conflict": len(conflicts), "unmarked": unmarked,
        },
        "can_commit": can_commit,
    }


def _evaluate_mark_value(val_raw: str, max_marks: float) -> tuple[bool, str, float | None, str | None]:
    """Validate and classify a raw mark entry without converting blank cells to zero."""
    cleaned = (val_raw or "").strip()
    low = cleaned.lower()
    if low in MARK_STATUS_ALIASES:
        st, sc = MARK_STATUS_ALIASES[low]
        return True, st, sc, None
    try:
        num = float(cleaned)
    except ValueError:
        return False, "Error", None, f"Non-numeric mark '{cleaned}'"
    if num < 0 or num > max_marks:
        return False, "Error", None, f"Score {num} out of valid range [0, {max_marks}]"
    return True, ("Zero" if num == 0 else "Scored"), num, None


def _parse_marks_lines(raw_text: str, max_marks: float, roster_list: list[Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    duplicates: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []
    ambiguous: list[dict[str, Any]] = []
    seen = set()
    for ln_no, raw_ln in enumerate((raw_text or "").splitlines(), 1):
        line = raw_ln.strip()
        if not line:
            continue
        m = re.match(r"^([A-Z0-9]{2,20})(?:[\s,\-:]+(.*))?$", line, re.IGNORECASE)
        if not m:
            errors.append({"line": ln_no, "raw": line, "error": "Unparseable line"})
            continue
        tok = m.group(1).strip().upper()
        val_raw = (m.group(2) or "").strip()
        if tok in seen:
            duplicates.append({"line": ln_no, "token": tok, "error": f"Duplicate USN token {tok}"})
            continue
        seen.add(tok)

        ok, st, score, err = _evaluate_mark_value(val_raw, max_marks)
        if not ok:
            errors.append({"line": ln_no, "token": tok, "error": err})
            continue

        kind, matches = _match_token(tok, roster_list)
        if kind == "matched":
            s = matches[0]
            rows.append({
                "line": ln_no, "token": tok, "student_id": s.student_id, "usn": s.usn,
                "name": s.name, "status": st, "score": score,
            })
        elif kind == "ambiguous":
            ambiguous.append({
                "line": ln_no, "source_token": tok, "proposed_status": st, "score": score,
                "candidates": [{"student_id": c.student_id, "usn": c.usn, "name": c.name} for c in matches],
            })
        else:
            unmatched.append({"line": ln_no, "token": tok, "reason": kind})
    return rows, errors, duplicates, unmatched, ambiguous


def parse_marks_source(raw: bytes, filename: str, max_marks: float, roster: Iterable[Any], override_text: str | None = None) -> dict[str, Any]:
    """Parse CSV, Excel, TXT, or Photo OCR marks sources against an offering roster."""
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError("File exceeds 10 MB limit")
    roster_list = list(roster)
    file_hash = hashlib.sha256(raw).hexdigest()
    ctype = detect_content_type(raw, filename)

    ocr_provider: str | None = None
    extracted_text = ""
    requires_transcription = False
    rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    duplicates: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []
    ambiguous: list[dict[str, Any]] = []

    if ctype == "image":
        txt, ocr_mode = ocr_parser.extract_text_from_image(raw, filename or "marks.png")
        ocr_provider = ocr_mode
        source_type = f"ocr:{ocr_mode}"
        extracted_text = override_text.strip() if (override_text and override_text.strip()) else txt
        requires_transcription = bool(not extracted_text.strip())
        if extracted_text.strip():
            rows, errors, duplicates, unmatched, ambiguous = _parse_marks_lines(extracted_text, max_marks, roster_list)
    elif ctype in ("csv", "xlsx"):
        import pandas as pd  # type: ignore[import-untyped]
        source_type = ctype
        df = pd.read_csv(io.BytesIO(raw), dtype=str, keep_default_na=False) if ctype == "csv" else pd.read_excel(io.BytesIO(raw), dtype=str, keep_default_na=False)
        df.columns = [str(c).strip().lower() for c in df.columns]
        for alias in ("roll_no", "roll", "student_usn"):
            if alias in df.columns and "usn" not in df.columns:
                df = df.rename(columns={alias: "usn"})
        for alias in ("marks_obtained", "score"):
            if alias in df.columns and "marks" not in df.columns:
                df = df.rename(columns={alias: "marks"})
        if "usn" not in df.columns or "marks" not in df.columns:
            raise ValueError("Spreadsheet must contain 'usn' (or roll_no) and 'marks' (or score) columns")

        seen = set()
        for idx, row in df.dropna(how="all").iterrows():
            ln_no = idx + 2
            tok = str(row.get("usn", "")).strip().upper()
            if not tok:
                continue
            if tok in seen:
                duplicates.append({"line": ln_no, "token": tok, "error": f"Duplicate USN token {tok}"})
                continue
            seen.add(tok)

            val_raw = str(row.get("marks", "")).strip()
            if not val_raw and "status" in df.columns:
                val_raw = str(row.get("status", "")).strip()
            ok, st, score, err = _evaluate_mark_value(val_raw, max_marks)
            if not ok:
                errors.append({"line": ln_no, "token": tok, "error": err})
                continue

            kind, matches = _match_token(tok, roster_list)
            if kind == "matched":
                s = matches[0]
                rows.append({
                    "line": ln_no, "token": tok, "student_id": s.student_id, "usn": s.usn,
                    "name": s.name, "status": st, "score": score,
                })
            elif kind == "ambiguous":
                ambiguous.append({
                    "line": ln_no, "source_token": tok, "proposed_status": st, "score": score,
                    "candidates": [{"student_id": c.student_id, "usn": c.usn, "name": c.name} for c in matches],
                })
            else:
                unmatched.append({"line": ln_no, "token": tok, "reason": kind})
    else:
        source_type = "txt"
        extracted_text = raw.decode("utf-8-sig")
        rows, errors, duplicates, unmatched, ambiguous = _parse_marks_lines(extracted_text, max_marks, roster_list)

    can_commit = len(errors) == 0 and len(duplicates) == 0 and len(ambiguous) == 0 and len(rows) > 0
    return {
        "source_type": source_type,
        "ocr_provider": ocr_provider,
        "extracted_text": extracted_text,
        "requires_transcription": requires_transcription,
        "file_hash": file_hash,
        "rows": rows,
        "ambiguous": ambiguous,
        "errors": errors,
        "duplicates": duplicates,
        "unmatched": unmatched,
        "can_commit": can_commit,
    }
