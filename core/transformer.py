"""On-demand transformations enabled by CLI flags.

Each function returns ``(new_df, summary)`` where ``summary`` is a one-line,
human-readable description used in the delivery report.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import pandas as pd
from dateutil import parser as date_parser  # installed with pandas

from core.cleaner import resolve_column

# --------------------------------------------------------------------------- #
# Merge
# --------------------------------------------------------------------------- #


@dataclass
class MergeResult:
    df: pd.DataFrame
    warnings: list[str] = field(default_factory=list)


def merge_frames(frames: list[tuple[str, pd.DataFrame]]) -> MergeResult:
    """Stack several datasets into one master table.

    Columns are matched by name, ignoring case. When files do not share the
    exact same columns the union is used, missing cells are left empty and a
    warning lists what each file was missing.
    """
    if not frames:
        return MergeResult(pd.DataFrame())

    canonical: dict[str, str] = {}  # casefolded -> first spelling seen
    order: list[str] = []
    aligned: list[pd.DataFrame] = []
    for _, df in frames:
        renames: dict[str, str] = {}
        for col in df.columns:
            key = str(col).casefold()
            if key not in canonical:
                canonical[key] = str(col)
                order.append(str(col))
            renames[col] = canonical[key]
        aligned.append(df.rename(columns=renames))

    warnings: list[str] = []
    for (name, _), df in zip(frames, aligned):
        missing = [c for c in order if c not in df.columns]
        if missing:
            warnings.append(f"{name} has no column(s) {', '.join(missing)}; left empty for its rows.")

    merged = pd.concat([df.reindex(columns=order) for df in aligned], ignore_index=True)
    return MergeResult(merged.fillna(""), warnings)


# --------------------------------------------------------------------------- #
# Split full name
# --------------------------------------------------------------------------- #

_HONORIFICS = {
    "mr", "mrs", "ms", "miss", "mx", "dr", "prof", "sir", "madam",
    "sr", "sra", "srta", "señor", "señora", "señorita", "don", "doña", "dña",
}
_PARTICLES = {"de", "del", "la", "las", "los", "da", "das", "do", "dos", "di", "van", "von", "der", "den", "y", "e"}
_WORD_PARTS_RE = re.compile(r"([-'’])")


def _smart_title(word: str) -> str:
    """Title-case a single word, keeping deliberate mixed case (``McDonald``)."""
    if not (word.islower() or word.isupper()):
        return word
    parts = _WORD_PARTS_RE.split(word.lower())
    out = []
    for part in parts:
        if part in "-'’" or not part:
            out.append(part)
        elif part.startswith("mc") and len(part) > 2:
            out.append("Mc" + part[2:].capitalize())
        else:
            out.append(part.capitalize())
    return "".join(out)


def _format_last(words: list[str]) -> str:
    formatted = []
    for i, w in enumerate(words):
        lowered = w.lower()
        is_last_word = i == len(words) - 1
        if lowered in _PARTICLES and not is_last_word and (w.islower() or w.isupper()):
            formatted.append(lowered)
        else:
            formatted.append(_smart_title(w))
    return " ".join(formatted)


def parse_full_name(value: str) -> tuple[str, str]:
    """Split ``"dr. JOHN  o'neil"`` -> ``("John", "O'Neil")``; ``"Doe, Jane"`` -> ``("Jane", "Doe")``."""
    text = " ".join(value.split())
    if not text:
        return "", ""
    if text.count(",") == 1:
        last, first = (p.strip() for p in text.split(","))
        if last and first:
            text = f"{first} {last}"
        else:
            text = (first or last)
    words = text.split(" ")
    while len(words) > 1 and words[0].rstrip(".").casefold() in _HONORIFICS:
        words = words[1:]
    first = _smart_title(words[0])
    last = _format_last(words[1:]) if len(words) > 1 else ""
    return first, last


def _free_name(df: pd.DataFrame, wanted: str) -> str:
    existing = {str(c).casefold() for c in df.columns}
    name, n = wanted, 1
    while name.casefold() in existing:
        n += 1
        name = f"{wanted} ({n})"
    return name


def split_name(df: pd.DataFrame, column: str) -> tuple[pd.DataFrame, str]:
    """Add ``First Name`` / ``Last Name`` right after ``column`` (which is kept)."""
    col = resolve_column(df, column)
    parsed = df[col].map(parse_full_name)
    first_col = _free_name(df, "First Name")
    last_col = _free_name(df, "Last Name")

    out = df.copy()
    pos = out.columns.get_loc(col) + 1
    out.insert(pos, first_col, parsed.map(lambda p: p[0]))
    out.insert(pos + 1, last_col, parsed.map(lambda p: p[1]))

    filled = int(df[col].ne("").sum())
    single = int(out[last_col].eq("").sum() - df[col].eq("").sum())
    summary = f"Split '{col}' into '{first_col}' / '{last_col}' for {filled} rows"
    if single:
        summary += f" ({single} single-word names left with an empty last name)"
    return out, summary + "."


# --------------------------------------------------------------------------- #
# Dates
# --------------------------------------------------------------------------- #

_EXCEL_EPOCH = date(1899, 12, 30)
_ISO_DATETIME_RE = re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[ T]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?)?(?:Z|[+-]\d{2}:?\d{2})?$")
_NUMERIC_DATE_RE = re.compile(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2}|\d{4})(?:[ T]\d{1,2}:\d{2}(?::\d{2})?(?:\s?[AaPp][Mm])?)?$")
_COMPACT_RE = re.compile(r"^(19|20)\d{6}$")
_SERIAL_RE = re.compile(r"^\d{5}(?:\.\d+)?$")

_ES_MONTHS = {
    "enero": "January", "febrero": "February", "marzo": "March", "abril": "April",
    "mayo": "May", "junio": "June", "julio": "July", "agosto": "August",
    "septiembre": "September", "setiembre": "September", "octubre": "October",
    "noviembre": "November", "diciembre": "December",
    "ene": "Jan", "abr": "Apr", "ago": "Aug", "dic": "Dec",
}
_ES_MONTH_RE = re.compile(r"\b(" + "|".join(sorted(_ES_MONTHS, key=len, reverse=True)) + r")\b\.?", re.IGNORECASE)


@dataclass
class DateStats:
    converted: int = 0
    unchanged: int = 0
    ambiguous: int = 0
    failed: list[str] = field(default_factory=list)


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _expand_year(y: int) -> int:
    if y >= 100:
        return y
    return 2000 + y if y < 70 else 1900 + y  # same pivot as strptime %y


def parse_date(value: str, dayfirst: bool, stats: DateStats | None = None) -> date | None:
    """Parse one messy date string. Returns ``None`` when it is not a full date."""
    text = value.strip()
    if not text:
        return None

    if m := _ISO_DATETIME_RE.match(text):
        return _safe_date(int(m[1]), int(m[2]), int(m[3]))

    if _COMPACT_RE.match(text):
        return _safe_date(int(text[:4]), int(text[4:6]), int(text[6:]))

    if _SERIAL_RE.match(text):  # Excel serial number (1954..2173)
        serial = float(text)
        if 20000 <= serial <= 99999:
            return _EXCEL_EPOCH + timedelta(days=int(serial))
        return None

    if m := _NUMERIC_DATE_RE.match(text):
        a, b, y = int(m[1]), int(m[2]), _expand_year(int(m[3]))
        if a > 12 >= b:
            return _safe_date(y, b, a)  # must be day-first
        if b > 12 >= a:
            return _safe_date(y, a, b)  # must be month-first
        if a != b and stats is not None:
            stats.ambiguous += 1
        return _safe_date(y, b, a) if dayfirst else _safe_date(y, a, b)

    if not any(ch.isalpha() for ch in text):
        return None  # unrecognised numeric pattern; don't let dateutil guess

    english = _ES_MONTH_RE.sub(lambda mm: _ES_MONTHS[mm[1].lower()], text)
    english = re.sub(r"\bde\b", " ", english, flags=re.IGNORECASE)
    try:
        # Parse twice with different defaults: if the results differ, the text
        # was missing a day/month/year and we refuse to invent it.
        p1 = date_parser.parse(english, dayfirst=dayfirst, default=datetime(2000, 1, 1))
        p2 = date_parser.parse(english, dayfirst=dayfirst, default=datetime(2001, 2, 2))
    except (ValueError, OverflowError):
        return None
    if p1.date() != p2.date():
        return None
    return p1.date()


def fix_dates(df: pd.DataFrame, column: str, dayfirst: bool = True) -> tuple[pd.DataFrame, str]:
    """Rewrite ``column`` as ISO ``YYYY-MM-DD``. Unparseable values are kept as-is."""
    col = resolve_column(df, column)
    stats = DateStats()

    def convert(value: str) -> str:
        if not value:
            return value
        parsed = parse_date(value, dayfirst, stats)
        if parsed is None:
            stats.failed.append(value)
            return value
        iso = parsed.isoformat()
        if iso == value:
            stats.unchanged += 1
        else:
            stats.converted += 1
        return iso

    out = df.copy()
    out[col] = df[col].map(convert)

    order = "day-first (DD/MM)" if dayfirst else "month-first (MM/DD)"
    summary = f"Standardized '{col}' to YYYY-MM-DD: {stats.converted} converted, {stats.unchanged} already ISO"
    if stats.ambiguous:
        summary += f", {stats.ambiguous} ambiguous read as {order}"
    if stats.failed:
        examples = ", ".join(f"'{v}'" for v in list(dict.fromkeys(stats.failed))[:5])
        summary += f", {len(stats.failed)} unparseable kept unchanged (e.g. {examples})"
    return out, summary + "."


# --------------------------------------------------------------------------- #
# Emails
# --------------------------------------------------------------------------- #

_EMAIL_RE = re.compile(
    r"^(?!\.)(?!.*\.\.)[a-z0-9.!#$%&'*+/=?^_`{|}~-]+(?<!\.)"
    r"@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"
)
EMAIL_STATUS_VALID = "valid"
EMAIL_STATUS_INVALID = "invalid"
EMAIL_STATUS_EMPTY = "empty"


def normalize_email(value: str) -> str:
    text = "".join(value.split()).lower()
    if text.startswith("mailto:"):
        text = text[len("mailto:"):]
    return text.strip("<>\"'").rstrip(".,;:")


def is_valid_email(value: str) -> bool:
    return bool(_EMAIL_RE.match(value))


def clean_emails(df: pd.DataFrame, column: str, mode: str = "flag") -> tuple[pd.DataFrame, str, int]:
    """Lower-case and trim emails, then flag or drop invalid ones.

    ``mode="flag"`` adds a ``<column> Status`` column (valid / invalid / empty).
    ``mode="drop"`` removes rows with an invalid email; rows with an empty email
    are kept because they may still hold useful data.

    Returns ``(df, summary, rows_dropped)``.
    """
    if mode not in ("flag", "drop"):
        raise ValueError("mode must be 'flag' or 'drop'")
    col = resolve_column(df, column)
    original = df[col]
    cleaned = original.map(normalize_email)
    status = cleaned.map(
        lambda v: EMAIL_STATUS_EMPTY if not v else (EMAIL_STATUS_VALID if is_valid_email(v) else EMAIL_STATUS_INVALID)
    )
    changed = int((cleaned != original).sum())
    invalid = int(status.eq(EMAIL_STATUS_INVALID).sum())
    empty = int(status.eq(EMAIL_STATUS_EMPTY).sum())

    out = df.copy()
    out[col] = cleaned
    dropped = 0
    if mode == "flag":
        status_col = _free_name(out, f"{col} Status")
        out.insert(out.columns.get_loc(col) + 1, status_col, status)
        action = f"flagged in '{status_col}'"
    else:
        keep = status.ne(EMAIL_STATUS_INVALID)
        out = out.loc[keep].reset_index(drop=True)
        dropped = invalid
        action = "removed"

    summary = f"Cleaned emails in '{col}': {changed} normalized (lower-case/spaces), {invalid} invalid {action}"
    if empty:
        summary += f", {empty} empty"
    return out, summary + ".", dropped
