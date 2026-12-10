"""Content-checked multi-format attendance import parser with strict roster matching."""
import csv
import hashlib
import io
import json
import re
from typing import Iterable

from . import ocr_parser

PIPELINE_VERSION = "import-pipeline-v2.0"
MAX_FILE_BYTES = 10 * 1024 * 1024

STATUS_ALIASES = {
    "present": "Present", "p": "Present",
    "absent": "Absent", "absentees": "Absent", "a": "Absent",
    "late": "Late", "l": "Late",
    "on duty": "On Duty", "onduty": "On Duty", "od": "On Duty",
    "excused": "Excused", "e": "Excused",
}

TOKEN_RE = re.compile(r"\b(\d[A-Z0-9]{2,}|\d{2,4})\b", re.IGNORECASE)


def detect_content_type(raw: bytes) -> str:
    if raw.startswith(b"\x89PNG\r\n\x1a\n") or raw.startswith(b"\xff\xd8\xff") or (raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"):
        return "image"
    if raw.startswith(b"PK\x03\x04"):
        return "xlsx"
    # Check UTF-8 text / CSV
    try:
        txt = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("Unsupported binary file format")
    first_line = (txt.splitlines()[0] if txt.splitlines() else "").lower()
    if "," in first_line and ("usn" in first_line or "status" in first_line or "roll" in first_line):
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


def parse_attendance_source(raw: bytes, filename: str, roster: Iterable) -> dict:
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError("File exceeds 10 MB limit")
    roster_list = list(roster)
    file_hash = hashlib.sha256(raw).hexdigest()
    ctype = detect_content_type(raw)

    rows_out = []
    seen = set()
    detected_headings = set()
    has_inline = False
    conflicts = []
    unmatched = []
    ambiguous = []
    duplicates = []

    if ctype == "image":
        txt, ocr_mode = ocr_parser.extract_text_from_image(raw, filename or "upload.png")
        source_type = f"ocr:{ocr_mode}"
        lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
    elif ctype in ("csv", "xlsx"):
        import pandas as pd
        source_type = ctype
        df = pd.read_csv(io.BytesIO(raw), dtype=str) if ctype == "csv" else pd.read_excel(io.BytesIO(raw), dtype=str)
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
        lines = [ln.strip() for ln in raw.decode("utf-8-sig").splitlines() if ln.strip()]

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
            if kind == "matched":
                s = matches[0]
                rows_out.append({
                    "source_token": tok_up, "student_id": s.student_id, "usn": s.usn, "name": s.name,
                    "proposed_status": st, "confidence": 0.95, "source_location": f"Line {line_no}",
                })
            elif kind == "ambiguous":
                ambiguous.append({
                    "source_token": tok_up, "proposed_status": st, "source_location": f"Line {line_no}",
                    "candidates": [{"student_id": c.student_id, "usn": c.usn, "name": c.name} for c in matches],
                })
            else:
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
            if kind == "matched":
                s = matches[0]
                rows_out.append({
                    "source_token": tok_up, "student_id": s.student_id, "usn": s.usn, "name": s.name,
                    "proposed_status": st, "confidence": 0.95, "source_location": f"Line {line_no}",
                })
            elif kind == "ambiguous":
                ambiguous.append({
                    "source_token": tok_up, "proposed_status": st, "source_location": f"Line {line_no}",
                    "candidates": [{"student_id": c.student_id, "usn": c.usn, "name": c.name} for c in matches],
                })
            else:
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
        "detected_mode": detected_mode, "rows": rows_out, "ambiguous": ambiguous,
        "unmatched": unmatched, "duplicates": duplicates, "conflicts": conflicts,
        "summary": {
            "matched": len(rows_out), "unmatched": len(unmatched), "ambiguous": len(ambiguous),
            "duplicate": len(duplicates), "conflict": len(conflicts), "unmarked": unmarked,
        },
        "can_commit": can_commit,
    }
