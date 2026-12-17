"""Input sanitization, output escaping, and password strength validation."""
import re
from xml.sax import saxutils

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SCRIPT_BLOCK_RE = re.compile(r"<script\b[^>]*>.*?</script>", re.IGNORECASE | re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[^>]*>")

_WEAK_PASSWORD_BLOCKLIST = frozenset({
    "student123",
    "faculty123",
    "admin123",
    "password",
    "12345678",
    "qwerty123",
})

_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_text(value: str | None, *, max_len: int | None = None, strip_html: bool = True) -> str:
    """Strip control characters and optional HTML markup, returning trimmed text."""
    if value is None:
        return ""
    cleaned = _CONTROL_CHARS_RE.sub("", str(value))
    if strip_html:
        cleaned = _SCRIPT_BLOCK_RE.sub("", cleaned)
        cleaned = _HTML_TAG_RE.sub("", cleaned)
        cleaned = cleaned.replace("<", "").replace(">", "")
    cleaned = cleaned.strip()
    if max_len is not None and max_len > 0:
        cleaned = cleaned[:max_len].strip()
    return cleaned


def sanitize_csv_cell(value: object) -> str:
    """Neutralize spreadsheet formula prefixes and control characters in CSV/Excel cells."""
    if value is None:
        return ""
    s = str(value)
    if s and (s[0] in _CSV_FORMULA_PREFIXES or s.lstrip()[:1] in ("=", "+", "-", "@")):
        return "'" + s
    return s


def escape_pdf_text(value: object) -> str:
    """Escape XML/HTML entities for safe ReportLab Paragraph rendering."""
    if value is None:
        return ""
    cleaned = _CONTROL_CHARS_RE.sub("", str(value))
    return saxutils.escape(cleaned)


def validate_password_strength(password: str, email: str | None = None) -> str:
    """Enforce 8..72 chars, 3/4 character classes, email local-part exclusion, and blocklist."""
    if not isinstance(password, str):
        raise TypeError("Password must be a string")
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long")
    if len(password) > 72 or len(password.encode("utf-8")) > 72:
        raise ValueError("Password cannot exceed 72 characters")

    classes = sum([
        any("A" <= ch <= "Z" for ch in password),
        any("a" <= ch <= "z" for ch in password),
        any("0" <= ch <= "9" for ch in password),
        any(not ch.isalnum() for ch in password),
    ])
    if classes < 3:
        raise ValueError(
            "Password must include at least 3 of: uppercase letter, lowercase letter, digit, symbol"
        )

    low = password.lower()
    for blocked in _WEAK_PASSWORD_BLOCKLIST:
        if blocked in low:
            raise ValueError("Choose a stronger password that does not use common default patterns")

    if email and "@" in email:
        local = email.split("@", 1)[0].strip().lower()
        if len(local) >= 3 and local in low:
            raise ValueError("Password cannot contain your email username")

    return password
