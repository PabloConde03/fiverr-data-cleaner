"""On-demand transformations enabled by CLI flags.

Each function returns ``(new_df, summary)`` where ``summary`` is a one-line,
human-readable description used in the delivery report.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import pandas as pd
import phonenumbers
from dateutil import parser as date_parser
from email_validator import EmailNotValidError
from email_validator import validate_email as _validate_email_strict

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
    for idx, part in enumerate(parts):
        if part in "-'’" or not part:
            out.append(part)
        elif idx >= 2 and parts[idx - 1] in "'’" and len(parts[idx - 2]) > 2:
            out.append(part)  # possessive / contraction: McDonald's, Rock'n
        elif idx >= 2 and parts[idx - 1] in "'’" and len(part) == 1:
            out.append(part)  # Jane's -> no capital S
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


def fix_dates(df: pd.DataFrame, column: str, dayfirst: bool = False) -> tuple[pd.DataFrame, str]:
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


# Strict mode: python-email-validator checks syntax and special-use domains,
# without DNS (check_deliverability=False). It accepts one-letter TLDs, so an
# ASCII or punycode TLD of two or more characters is required on top.
_STRICT_TLD_RE = re.compile(r"\.(?:[a-z]{2,63}|xn--[a-z0-9-]+)$")


def is_valid_email_strict(value: str) -> bool:
    try:
        result = _validate_email_strict(value, check_deliverability=False)
    except EmailNotValidError:
        return False
    return bool(_STRICT_TLD_RE.search(result.ascii_domain))


def clean_emails(
    df: pd.DataFrame, column: str, mode: str = "flag", strict: bool = False
) -> tuple[pd.DataFrame, str, int]:
    """Lower-case and trim emails, then flag or drop invalid ones.

    ``mode="flag"`` adds a ``<column> Status`` column (valid / invalid / empty).
    ``mode="drop"`` removes rows with an invalid email; rows with an empty email
    are kept because they may still hold useful data.

    ``strict=True`` decides validity with ``is_valid_email_strict`` instead of the
    default regex. The stored value is the same normalized text in both modes.

    Returns ``(df, summary, rows_dropped)``.
    """
    if mode not in ("flag", "drop"):
        raise ValueError("mode must be 'flag' or 'drop'")
    check = is_valid_email_strict if strict else is_valid_email
    col = resolve_column(df, column)
    original = df[col]
    cleaned = original.map(normalize_email)
    status = cleaned.map(
        lambda v: EMAIL_STATUS_EMPTY if not v else (EMAIL_STATUS_VALID if check(v) else EMAIL_STATUS_INVALID)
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


# --------------------------------------------------------------------------- #
# Capitalization
# --------------------------------------------------------------------------- #

CASE_MODES: tuple[str, ...] = ("title", "upper", "lower", "sentence")


# Always upper-case in title mode (legal suffixes, common acronyms).
_ALWAYS_UPPER = {"llc", "llp", "plc", "ltd.", "usa", "uk", "us", "eu", "uae", "nyc", "ceo", "cto", "cfo",
                 "vp", "hr", "it", "ai", "b2b", "b2c", "sl", "s.l.", "sa", "s.a.", "sas", "bv", "nv", "ag", "ii", "iii", "iv"}


def _is_deliberately_cased(word: str) -> bool:
    """``Smith`` / ``McDonald`` / ``iPhone``: has letters, neither all-lower nor all-upper."""
    return any(c.isalpha() for c in word) and not (word.islower() or word.isupper())


def _title_text(value: str) -> str:
    """Title-case a cell. Known acronyms (LLC, USA) are always upper-cased.

    When the cell already contains a deliberately cased word (``Acme Corp``,
    ``McDonald``), the text is treated as edited by hand: short all-caps words
    are kept as acronyms (``Visit IBM Today``) and mixed case is kept as is.
    Cells made only of lower-case and ALL-CAPS words (``jane DOE``) are
    inconsistent typing, so every word is title-cased (``Jane Doe``).
    """
    words = value.split(" ")
    curated = any(_is_deliberately_cased(w) for w in words)
    out = []
    for w in words:
        if w.lower().strip(",") in _ALWAYS_UPPER and len(words) > 1:
            out.append(w.upper())
        elif curated and w.isupper() and len(w) <= 5:
            out.append(w)
        elif curated and _is_deliberately_cased(w):
            out.append(w)
        else:
            out.append(_smart_title(w.lower()))
    return " ".join(out)


def change_case(value: str, mode: str) -> str:
    if not value:
        return value
    if mode == "upper":
        return value.upper()
    if mode == "lower":
        return value.lower()
    if mode == "sentence":
        lowered = value.lower()
        return lowered[:1].upper() + lowered[1:]
    return _title_text(value)


def fix_case(df: pd.DataFrame, column: str, mode: str = "title") -> tuple[pd.DataFrame, str]:
    if mode not in CASE_MODES:
        raise ValueError(f"mode must be one of {CASE_MODES}")
    col = resolve_column(df, column)
    out = df.copy()
    out[col] = df[col].map(lambda v: change_case(v, mode))
    changed = int((out[col] != df[col]).sum())
    return out, f"Fixed capitalization in '{col}' ({mode} case): {changed} cells changed."


_ROMAN_SUFFIXES = {"ii", "iii", "iv", "v", "vi"}


def format_name(value: str) -> str:
    """Proper-name capitalization for a person-name cell.

    ``"dr. JANE o'neil"`` -> ``"Dr. Jane O'Neil"``,
    ``"MARIA DE LA CRUZ"`` -> ``"Maria de la Cruz"``,
    ``"DOE, JANE"`` -> ``"Doe, Jane"``.

    Particles (de, la, van, von...) are lower-cased inside a name but not at
    the start of it or as its last word; words someone already cased by hand
    (``McDonald``, ``DeShawn``) are kept; roman-numeral suffixes stay upper.
    """
    if not value:
        return value
    words = value.split(" ")
    out = []
    starts_part = True  # first word of the name, or first word after a comma
    for i, w in enumerate(words):
        core = w.strip(",")
        lowered = core.lower()
        is_last = i == len(words) - 1 or w.endswith(",")
        if not core:
            out.append(w)
        elif lowered in _ROMAN_SUFFIXES and not starts_part:
            out.append(w.upper())
        elif (lowered in _PARTICLES and not starts_part and not is_last
              and (core.islower() or core.isupper())):
            out.append(w.lower())
        else:
            out.append(_smart_title(w))
        starts_part = w.endswith(",")
    return " ".join(out)


def fix_names(df: pd.DataFrame, column: str) -> tuple[pd.DataFrame, str]:
    """Apply :func:`format_name` to every cell of ``column``."""
    col = resolve_column(df, column)
    out = df.copy()
    out[col] = df[col].map(format_name)
    changed = int((out[col] != df[col]).sum())
    return out, f"Fixed name capitalization in '{col}': {changed} cells changed."


# --------------------------------------------------------------------------- #
# Phones
# --------------------------------------------------------------------------- #

_EXT_RE = re.compile(r"\s*(?:ext\.?|extension|x|#)\s*(\d{1,6})\s*$", re.IGNORECASE)
_PHONE_CHARS_RE = re.compile(r"^[\d\s().+\-/]+$")
# Countries where the national trunk "0" is kept in international format.
_KEEP_TRUNK_ZERO = {"39", "378", "379"}


@dataclass
class PhoneStats:
    converted: int = 0
    unchanged: int = 0
    no_country: int = 0
    region_mismatch: int = 0
    failed: list[str] = field(default_factory=list)


def phone_options_error(country_code: str | None, region: str | None, strict: bool) -> str | None:
    """Return a user-facing message if the phone options contradict each other, else None."""
    if country_code and not country_code.lstrip("+").isdigit():
        return f"--phone-country must be a numeric calling code, e.g. 34 (got '{country_code}')."
    if region is not None and region.upper() not in phonenumbers.SUPPORTED_REGIONS:
        return f"--phone-region '{region}' is not a supported ISO 3166 code, e.g. ES, US or GB."
    if country_code and region:
        cc = int(country_code.lstrip("+"))
        if region.upper() not in phonenumbers.region_codes_for_country_code(cc):
            return f"--phone-country {country_code} and --phone-region {region.upper()} disagree."
    if strict and not (country_code or region):
        return "--phone-strict needs --phone-country or --phone-region to know which rules to apply."
    return None


def _strict_phone(text: str, ext: str, country_code: str | None, region: str | None,
                  stats: PhoneStats | None) -> str | None:
    """Validate with python-phonenumbers. Returns E.164 + extension, or None if invalid."""
    if region is None and country_code:
        region = phonenumbers.region_code_for_country_code(int(country_code))
        if region == "ZZ":
            return None
    try:
        number = phonenumbers.parse(text, region.upper() if region else None)
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(number):
        return None
    expected = int(country_code) if country_code else (
        phonenumbers.country_code_for_region(region.upper()) if region else None)
    if expected and number.country_code != expected and stats is not None:
        stats.region_mismatch += 1  # written with another country's prefix: kept, but counted
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164) + ext


def normalize_phone(value: str, country_code: str | None, stats: PhoneStats | None = None, *,
                    region: str | None = None, strict: bool = False) -> str | None:
    """Return the phone in E.164 (``+34600111222``), or digits only when no
    country code is known. Extensions are kept as ``" ext. 123"``.
    Returns ``None`` when the value does not look like a phone number.

    With ``strict`` the number is parsed and validated by python-phonenumbers
    for ``region`` (or the region of ``country_code``); invalid numbers return None.
    """
    text = value.strip()
    ext = ""
    if m := _EXT_RE.search(text):
        ext = f" ext. {m[1]}"
        text = text[: m.start()]
    if not text or not _PHONE_CHARS_RE.match(text):
        return None
    if strict:
        return _strict_phone(text, ext, country_code, region, stats)

    has_plus = text.lstrip().startswith("+")
    digits = re.sub(r"\D", "", text)
    if not has_plus and digits.startswith("00"):
        has_plus, digits = True, digits[2:]

    if has_plus:
        result = digits
    elif country_code:
        if digits.startswith(country_code) and len(digits) >= 11:
            result = digits  # already includes the country code
        else:
            national = digits
            if national.startswith("0") and country_code not in _KEEP_TRUNK_ZERO:
                national = national[1:]
            result = country_code + national
    else:
        if not 6 <= len(digits) <= 15:
            return None
        if stats is not None:
            stats.no_country += 1
        return digits + ext

    if not 8 <= len(result) <= 15:  # E.164 allows at most 15 digits
        return None
    return f"+{result}{ext}"


def fix_phones(df: pd.DataFrame, column: str, country_code: str | None = None, *,
               region: str | None = None, strict: bool = False) -> tuple[pd.DataFrame, str]:
    """Standardize phones to E.164. Values that are not phones are kept as-is.

    Default (legacy) rules are digit-based. ``strict=True`` validates each number
    with python-phonenumbers for ``region`` / ``country_code``; invalid numbers stay as they were.
    """
    col = resolve_column(df, column)
    cc = country_code.lstrip("+") if country_code else None
    stats = PhoneStats()

    def convert(value: str) -> str:
        if not value:
            return value
        result = normalize_phone(value, cc, stats, region=region, strict=strict)
        if result is None:
            stats.failed.append(value)
            return value
        if result == value:
            stats.unchanged += 1
        else:
            stats.converted += 1
        return result

    out = df.copy()
    out[col] = df[col].map(convert)
    summary = f"Standardized phones in '{col}' to international format: {stats.converted} converted, {stats.unchanged} already clean"
    if strict:
        summary = summary.replace("to international format", "validated with python-phonenumbers", 1)
    if stats.no_country:
        summary += f", {stats.no_country} without country code left as digits only (use --phone-country)"
    if stats.region_mismatch:
        summary += f", {stats.region_mismatch} with a foreign country code kept"
    if stats.failed:
        examples = ", ".join(f"'{v}'" for v in list(dict.fromkeys(stats.failed))[:5])
        summary += f", {len(stats.failed)} invalid kept unchanged (e.g. {examples})"
    return out, summary + "."


# --------------------------------------------------------------------------- #
# Addresses
# --------------------------------------------------------------------------- #

ADDRESS_FIELDS: tuple[str, ...] = ("Street", "City", "State", "Postal Code", "Country")

_COUNTRIES = {
    "usa", "us", "u.s.", "u.s.a.", "united states", "united states of america", "uk", "u.k.",
    "united kingdom", "england", "scotland", "wales", "ireland", "spain", "españa", "espana",
    "mexico", "méxico", "canada", "germany", "deutschland", "france", "italy", "italia",
    "portugal", "netherlands", "belgium", "switzerland", "austria", "australia", "new zealand",
    "argentina", "colombia", "chile", "peru", "perú", "brazil", "brasil", "india", "uruguay",
    "venezuela", "ecuador", "puerto rico", "dominican republic", "república dominicana",
}
_UNIT_RE = re.compile(
    r"^(?:(?:apt\.?|apartment|suite|ste\.?|unit|floor|fl\.?|piso|puerta|planta|bajo|esc\.?|escalera|"
    r"bloque|portal|dcha\.?|izda\.?|#)\s*\S*|\d+\s*[ºª°])",
    re.IGNORECASE,
)
_POSTAL_PATTERNS = (
    re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}\b", re.IGNORECASE),  # UK
    re.compile(r"\b[A-Z]\d[A-Z]\s?\d[A-Z]\d\b", re.IGNORECASE),  # Canada
    re.compile(r"\b\d{5}(?:-\d{4})?\b"),  # US / ES / MX / DE / FR / IT
    re.compile(r"\b\d{4}-\d{3}\b"),  # PT
    re.compile(r"\b\d{4}\s?[A-Z]{2}\b"),  # NL
    re.compile(r"\b\d{4}\b"),  # AU / AT / BE / CH / AR
)
_STATE_RE = re.compile(r"^[A-Z]{2,3}$")


def parse_address(value: str) -> dict[str, str] | None:
    """Split a comma-separated address. Returns ``None`` if it has no commas."""
    parts = [p.strip() for p in value.replace("\n", ",").split(",") if p.strip()]
    if len(parts) < 2:
        return None
    result = dict.fromkeys(ADDRESS_FIELDS, "")

    if len(parts) >= 3 and parts[-1].casefold().rstrip(".") in {c.rstrip(".") for c in _COUNTRIES}:
        result["Country"] = parts.pop()

    street = [parts.pop(0)]
    while parts and _UNIT_RE.match(parts[0]):
        street.append(parts.pop(0))
    result["Street"] = ", ".join(street)

    # Postal code: search from the end, where it usually lives.
    for i in range(len(parts) - 1, -1, -1):
        for pattern in _POSTAL_PATTERNS:
            if m := pattern.search(parts[i]):
                result["Postal Code"] = m[0].upper()
                rest = (parts[i][: m.start()] + " " + parts[i][m.end():]).strip(" -")
                parts[i] = " ".join(rest.split())
                break
        if result["Postal Code"]:
            break
    parts = [p for p in parts if p]

    if parts and len(parts) >= 2:
        result["City"] = parts[0]
        result["State"] = ", ".join(parts[1:])
    elif parts:
        # "Springfield IL" or "Madrid": a trailing 2-3 letter code is a state.
        words = parts[0].split(" ")
        if len(words) > 1 and _STATE_RE.match(words[-1]):
            result["City"], result["State"] = " ".join(words[:-1]), words[-1]
        elif _STATE_RE.match(parts[0]) and result["Postal Code"]:
            result["State"] = parts[0]
        else:
            result["City"] = parts[0]
    return result


def split_address(df: pd.DataFrame, column: str) -> tuple[pd.DataFrame, str]:
    """Add Street / City / State / Postal Code / Country after ``column`` (kept)."""
    col = resolve_column(df, column)
    parsed = df[col].map(lambda v: parse_address(v) if v else None)
    names = {f: _free_name(df, f) for f in ADDRESS_FIELDS}

    out = df.copy()
    pos = out.columns.get_loc(col) + 1
    for offset, f in enumerate(ADDRESS_FIELDS):
        values = [p[f] if p else "" for p in parsed]
        if f == "Street":  # unsplittable addresses stay whole in Street
            values = [p["Street"] if p else v for p, v in zip(parsed, df[col])]
        out.insert(pos + offset, names[f], values)

    filled = int(df[col].ne("").sum())
    unsplit = int(sum(1 for p, v in zip(parsed, df[col]) if v and p is None))
    summary = f"Split '{col}' into {', '.join(names.values())} for {filled - unsplit} rows"
    if unsplit:
        summary += f" ({unsplit} without commas copied to '{names['Street']}' for manual review)"
    return out, summary + "."


# --------------------------------------------------------------------------- #
# Currency
# --------------------------------------------------------------------------- #

_CURRENCY_SYMBOLS = {"€": "EUR", "£": "GBP", "¥": "JPY", "₹": "INR", "₽": "RUB", "₩": "KRW",
                     "us$": "USD", "u$s": "USD", "c$": "CAD", "a$": "AUD", "r$": "BRL", "mx$": "MXN", "$": "$"}
_CURRENCY_CODES = {"usd", "eur", "gbp", "mxn", "cad", "aud", "jpy", "chf", "cop", "ars", "clp",
                   "pen", "brl", "inr", "cny", "sek", "nok", "dkk", "pln", "uyu"}
_CURRENCY_TOKEN_RE = re.compile(
    r"(us\$|u\$s|c\$|a\$|r\$|mx\$|[€£¥₹₽₩$]|\b(?:" + "|".join(_CURRENCY_CODES) + r")\b)", re.IGNORECASE
)
_AMOUNT_RE = re.compile(r"^[+-]?\d[\d.,' ]*$|^[+-]?[.,]\d+$")


@dataclass
class CurrencyStats:
    converted: int = 0
    ambiguous: int = 0
    failed: list[str] = field(default_factory=list)


def _split_currency(value: str) -> tuple[str, str, bool] | None:
    """Return ``(number_text, currency, negative)`` or ``None``."""
    text = value.strip().replace(" ", " ")
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative, text = True, text[1:-1].strip()
    currency = ""
    for m in _CURRENCY_TOKEN_RE.finditer(text):
        token = m[0].lower()
        currency = _CURRENCY_SYMBOLS.get(token, token.upper())
    text = _CURRENCY_TOKEN_RE.sub("", text).strip()
    if text.startswith("-") or text.endswith("-"):
        negative, text = True, text.strip("-").strip()
    text = text.replace(" ", "").replace("'", "")
    if not text or not _AMOUNT_RE.match(text):
        return None
    return text, currency, negative


def _decimal_style(number: str) -> str | None:
    """'dot', 'comma' or None (ambiguous) for a number string."""
    if "." in number and "," in number:
        return "dot" if number.rfind(".") > number.rfind(",") else "comma"
    for sep, style in ((",", "comma"), (".", "dot")):
        if sep in number:
            groups = number.split(sep)
            if len(groups) > 2:  # 1.234.567 -> sep is thousands
                return "comma" if sep == "." else "dot"
            if len(groups[1]) != 3:  # 12,5 / 12.50 -> sep is decimal
                return style
            return None  # 1,234 or 1.234
    return "dot"  # integer: any style works


def _to_number(number: str, style: str) -> float:
    if style == "comma":
        number = number.replace(".", "").replace(",", ".")
    else:
        number = number.replace(",", "")
    return float(number)


def fix_currency(df: pd.DataFrame, column: str, decimal: str = "auto") -> tuple[pd.DataFrame, str]:
    """Turn ``"€ 1.234,50"`` / ``"$1,234.50"`` into ``1234.50`` plus a currency column.

    With ``decimal="auto"`` each value's own separators decide (``1.234,50``,
    ``12,5``). A single separator followed by exactly three digits (``1,234``
    / ``1.234``) is read as a thousands separator, since amounts with three
    decimals are rare. ``decimal="dot"|"comma"`` forces the reading instead.
    """
    col = resolve_column(df, column)
    stats = CurrencyStats()
    parsed = [(_split_currency(v) if v else None) for v in df[col]]

    numbers: list[str] = []
    currencies: list[str] = []
    for raw, p in zip(df[col], parsed):
        if not raw:
            numbers.append(raw)
            currencies.append("")
            continue
        if p is None:
            stats.failed.append(raw)
            numbers.append(raw)
            currencies.append("")
            continue
        number, currency, negative = p
        if decimal in ("dot", "comma"):
            style = decimal
        else:
            style = _decimal_style(number)
            if style is None:  # 1,234 / 1.234 -> thousands separator
                stats.ambiguous += 1
                style = "comma" if "." in number else "dot"
        try:
            amount = _to_number(number, style)
        except ValueError:
            stats.failed.append(raw)
            numbers.append(raw)
            currencies.append("")
            continue
        numbers.append(f"{-amount if negative else amount:.2f}")
        currencies.append(currency)
        stats.converted += 1

    out = df.copy()
    out[col] = numbers
    detected = sorted({c for c in currencies if c})
    summary = f"Standardized amounts in '{col}' to plain numbers (2 decimals): {stats.converted} converted"
    if detected:
        cur_col = _free_name(df, f"{col} Currency")
        out.insert(out.columns.get_loc(col) + 1, cur_col, currencies)
        summary += f", currency moved to '{cur_col}' ({', '.join(detected)})"
    if stats.ambiguous:
        summary += f", {stats.ambiguous} ambiguous like '1,234' read as thousands (use --decimal to override)"
    if stats.failed:
        examples = ", ".join(f"'{v}'" for v in list(dict.fromkeys(stats.failed))[:5])
        summary += f", {len(stats.failed)} not numeric kept unchanged (e.g. {examples})"
    return out, summary + "."
