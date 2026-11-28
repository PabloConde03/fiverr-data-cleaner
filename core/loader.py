"""Safe loading of client files.

Every value is read as a string (``dtype=str``, ``keep_default_na=False``) so
pandas never turns ``"00123"`` into ``123``, phone numbers into floats or
``"NA"`` into a missing value. Original files are opened read-only.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

SUPPORTED_EXTENSIONS: tuple[str, ...] = (".csv", ".tsv", ".xlsx", ".xls")

# Order matters: strict encodings first. latin-1 decodes any byte sequence, so
# it is the last resort; cp1252 is tried before it because it maps the 0x80-0x9F
# range to real characters (euro sign, curly quotes) that latin-1 treats as
# control codes.
CANDIDATE_ENCODINGS: tuple[str, ...] = ("utf-8-sig", "utf-8", "cp1252", "latin-1")
CANDIDATE_SEPARATORS: tuple[str, ...] = (",", ";", "\t", "|")

_SNIFF_BYTES = 64 * 1024


class LoaderError(Exception):
    """Raised when a file cannot be read safely."""


@dataclass
class LoadedFile:
    """A raw file loaded into memory, plus how it was read."""

    path: Path
    df: pd.DataFrame
    encoding: str | None = None
    separator: str | None = None
    sheet: str | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.path.name


def find_raw_files(raw_dir: Path) -> list[Path]:
    """Return supported data files in ``raw_dir`` (non-recursive), sorted by name."""
    return sorted(
        p
        for p in raw_dir.iterdir()
        if p.is_file()
        and p.suffix.lower() in SUPPORTED_EXTENSIONS
        and not p.name.startswith(("~$", "."))  # Excel lock files, hidden files
    )


def detect_encoding(raw: bytes) -> str:
    """Return the first candidate encoding that decodes ``raw`` without errors."""
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    for encoding in CANDIDATE_ENCODINGS:
        try:
            raw.decode(encoding)
        except UnicodeDecodeError:
            continue
        # A file with no BOM is plain utf-8; keep the label honest.
        return "utf-8" if encoding == "utf-8-sig" else encoding
    return "latin-1"  # unreachable in practice: latin-1 accepts every byte


def detect_separator(sample: str, default: str = ",") -> str:
    """Guess the CSV delimiter from a text sample.

    Uses :class:`csv.Sniffer` restricted to the supported delimiters, then
    falls back to the delimiter that splits the first lines most consistently.
    """
    lines = [line for line in sample.splitlines() if line.strip()][:50]
    if not lines:
        return default
    try:
        dialect = csv.Sniffer().sniff("\n".join(lines), delimiters="".join(CANDIDATE_SEPARATORS))
        if dialect.delimiter in CANDIDATE_SEPARATORS:
            return dialect.delimiter
    except csv.Error:
        pass

    best, best_score = default, 0.0
    for sep in CANDIDATE_SEPARATORS:
        counts = [len(row) - 1 for row in csv.reader(lines, delimiter=sep)]
        if not counts or max(counts) == 0:
            continue
        header = counts[0]
        consistent = sum(1 for c in counts if c == header) / len(counts)
        score = header * consistent
        if score > best_score:
            best, best_score = sep, score
    return best


def _load_delimited(path: Path) -> LoadedFile:
    raw = path.read_bytes()
    if not raw.strip():
        return LoadedFile(path=path, df=pd.DataFrame(), warnings=["File is empty."])

    encoding = detect_encoding(raw)
    text = raw.decode(encoding)
    if path.suffix.lower() == ".tsv":
        separator = "\t"
    else:
        separator = detect_separator(text[:_SNIFF_BYTES])

    try:
        df = pd.read_csv(
            io.StringIO(text),
            sep=separator,
            dtype=str,
            keep_default_na=False,
            na_filter=False,
            skip_blank_lines=False,
            engine="python",
        )
    except (pd.errors.ParserError, csv.Error) as exc:
        raise LoaderError(f"{path.name}: could not parse as delimited text ({exc}).") from exc

    return LoadedFile(path=path, df=df, encoding=encoding, separator=separator)


def _load_excel(path: Path) -> LoadedFile:
    engine = "xlrd" if path.suffix.lower() == ".xls" else "openpyxl"
    try:
        book = pd.ExcelFile(path, engine=engine)
    except ImportError as exc:
        raise LoaderError(f"{path.name}: .xls files need 'xlrd' (pip install xlrd).") from exc
    except Exception as exc:  # corrupted / password-protected workbooks
        raise LoaderError(f"{path.name}: could not open workbook ({exc}).") from exc

    with book:
        sheets = book.sheet_names
        if not sheets:
            return LoadedFile(path=path, df=pd.DataFrame(), warnings=["Workbook has no sheets."])
        sheet = sheets[0]
        df = book.parse(sheet, dtype=str, keep_default_na=False, na_filter=False)

    warnings: list[str] = []
    if len(sheets) > 1:
        others = ", ".join(sheets[1:])
        warnings.append(f"Workbook has {len(sheets)} sheets; only '{sheet}' was processed (ignored: {others}).")
    return LoadedFile(path=path, df=df.astype(str), sheet=sheet, warnings=warnings)


def load_file(path: Path) -> LoadedFile:
    """Load any supported file with every cell kept as a string."""
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise LoaderError(f"{path.name}: unsupported extension '{suffix}'.")
    if suffix in (".csv", ".tsv"):
        return _load_delimited(path)
    return _load_excel(path)
