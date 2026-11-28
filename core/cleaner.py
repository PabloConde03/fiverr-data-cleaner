"""Base cleaning rules applied to every dataset.

All functions are pure: they return a new DataFrame and never touch the input.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd

# Zero-width and BOM characters that survive copy/paste from web pages/PDFs.
_INVISIBLE = "​‌‍⁠﻿­"
_INVISIBLE_RE = re.compile(f"[{_INVISIBLE}]")
# Control characters (except tab/newline/CR). openpyxl also refuses to write them.
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# Horizontal whitespace, including non-breaking and other unicode spaces.
_HSPACE_RE = re.compile(r"[ \t   -   　]+")
_ANY_SPACE_RE = re.compile(r"\s+")
_UNNAMED_RE = re.compile(r"^Unnamed: \d+$")


class ColumnNotFoundError(KeyError):
    """Raised when a column requested on the command line does not exist."""

    def __init__(self, column: str, available: list[str]) -> None:
        self.column = column
        self.available = available
        super().__init__(column)

    def __str__(self) -> str:
        return f"Column '{self.column}' not found. Available columns: {', '.join(self.available)}"


@dataclass
class CleanStats:
    empty_rows_removed: int = 0
    empty_cols_removed: int = 0
    exact_duplicates_removed: int = 0
    key_duplicates_removed: int = 0
    headers_renamed: int = 0


def resolve_column(df: pd.DataFrame, name: str) -> str:
    """Find ``name`` among the columns, ignoring case and surrounding spaces."""
    if name in df.columns:
        return name
    wanted = _ANY_SPACE_RE.sub(" ", name).strip().casefold()
    for col in df.columns:
        if str(col).casefold() == wanted:
            return str(col)
    raise ColumnNotFoundError(name, [str(c) for c in df.columns])


def _clean_header(value: object) -> str:
    text = _INVISIBLE_RE.sub("", str(value))
    text = _CONTROL_RE.sub("", text)
    return _ANY_SPACE_RE.sub(" ", text).strip()  # also folds internal line breaks


def clean_headers(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Strip, de-invisible and de-linebreak headers; make them unique and non-empty.

    Returns the new frame and how many headers changed.
    """
    new_cols: list[str] = []
    seen: dict[str, int] = {}
    for idx, original in enumerate(df.columns, start=1):
        name = _clean_header(original)
        if not name or _UNNAMED_RE.match(name):
            name = f"Column {idx}"
        key = name.casefold()
        if key in seen:
            seen[key] += 1
            name = f"{name} ({seen[key]})"
        else:
            seen[key] = 1
        new_cols.append(name)

    changed = sum(1 for old, new in zip(df.columns, new_cols) if str(old) != new)
    out = df.copy()
    out.columns = new_cols
    return out, changed


def _normalize_cell(value: str) -> str:
    value = _INVISIBLE_RE.sub("", value)
    value = _CONTROL_RE.sub("", value)
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    # Collapse horizontal whitespace per line but keep intentional line breaks
    # (e.g. multi-line addresses); drop blank lines created by stray spaces.
    lines = [_HSPACE_RE.sub(" ", line).strip() for line in value.split("\n")]
    return "\n".join(line for line in lines if line)


def normalize_whitespace(df: pd.DataFrame) -> pd.DataFrame:
    """Trim cells and collapse repeated spaces in every column."""
    return df.astype(str).apply(lambda col: col.map(_normalize_cell))


def drop_empty(df: pd.DataFrame) -> tuple[pd.DataFrame, int, int]:
    """Remove rows and columns whose cells are all empty strings.

    Returns ``(frame, rows_removed, cols_removed)``. Run after
    :func:`normalize_whitespace` so whitespace-only cells count as empty.
    """
    filled = df.ne("")
    keep_cols = filled.any(axis=0)
    keep_rows = filled.any(axis=1)
    out = df.loc[keep_rows, keep_cols]
    return out, int((~keep_rows).sum()), int((~keep_cols).sum())


def drop_exact_duplicates(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    out = df.drop_duplicates(keep="first")
    return out, len(df) - len(out)


def drop_key_duplicates(df: pd.DataFrame, column: str) -> tuple[pd.DataFrame, int]:
    """Keep the first row for each value of ``column`` (case/space-insensitive).

    Rows with an empty key are never treated as duplicates of each other, so
    the first *valid* record wins and incomplete rows are kept for review.
    """
    col = resolve_column(df, column)
    key = df[col].str.strip().str.casefold()
    has_key = key.ne("")
    # Repeated "" values are marked by duplicated() too; has_key excludes them.
    dup = has_key & key.duplicated(keep="first")
    return df.loc[~dup], int(dup.sum())


def base_clean(df: pd.DataFrame) -> tuple[pd.DataFrame, CleanStats]:
    """Headers, whitespace and empty rows/columns. Duplicates are handled later,
    after transformations, so normalized values (e.g. emails) compare equal."""
    stats = CleanStats()
    out, stats.headers_renamed = clean_headers(df)
    out = normalize_whitespace(out)
    out, stats.empty_rows_removed, stats.empty_cols_removed = drop_empty(out)
    return out.reset_index(drop=True), stats
