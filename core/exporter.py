"""Client-ready outputs: formatted .xlsx, Excel-friendly .csv and the delivery report."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

EXCEL_MAX_ROWS = 1_048_576
EXCEL_MAX_COLS = 16_384
_MAX_COL_WIDTH = 60
_MIN_COL_WIDTH = 8

# Only plain numbers that round-trip exactly are written as Excel numbers.
# Leading zeros ("00123"), long IDs (>15 digits, Excel's precision limit),
# "+34..." phones and trailing-zero decimals ("1.50") stay as text.
_SAFE_INT_RE = re.compile(r"^-?(?:0|[1-9]\d{0,14})$")
_SAFE_DEC_RE = re.compile(r"^-?(?:0|[1-9]\d{0,13})\.\d*[1-9]$")

_HEADER_FONT = Font(bold=True, color="FFFFFF")
_HEADER_FILL = PatternFill("solid", fgColor="305496")


@dataclass
class DatasetReport:
    """Metrics for one cleaned output file."""

    name: str
    sources: list[str]
    initial_rows: int = 0
    initial_cols: int = 0
    final_rows: int = 0
    final_cols: int = 0
    empty_rows_removed: int = 0
    empty_cols_removed: int = 0
    exact_duplicates_removed: int = 0
    key_duplicates_removed: int = 0
    key_column: str | None = None
    invalid_emails_removed: int = 0
    headers_renamed: int = 0
    transformations: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)


def _excel_value(value: str) -> str | int | float:
    if _SAFE_INT_RE.match(value):
        return int(value)
    if _SAFE_DEC_RE.match(value):
        return float(value)
    return ILLEGAL_CHARACTERS_RE.sub("", value)


def write_xlsx(df: pd.DataFrame, path: Path, sheet_name: str = "Cleaned Data") -> None:
    """Bold coloured header, autofilter, frozen first row, auto-fit column widths.

    Cells starting with ``=`` are forced to text so client data can never be
    executed as a formula (CSV/formula injection).
    """
    if len(df) + 1 > EXCEL_MAX_ROWS or len(df.columns) > EXCEL_MAX_COLS:
        raise ValueError(f"{len(df)} rows x {len(df.columns)} columns exceeds Excel's sheet limits.")

    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name[:31]

    headers = [str(c) for c in df.columns]
    widths = [len(h) for h in headers]
    for c_idx, header in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=c_idx, value=ILLEGAL_CHARACTERS_RE.sub("", header))
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(vertical="center")

    for r_idx, row in enumerate(df.itertuples(index=False, name=None), start=2):
        for c_idx, raw in enumerate(row, start=1):
            text = "" if raw is None else str(raw)
            if not text:
                continue
            cell = ws.cell(row=r_idx, column=c_idx, value=_excel_value(text))
            if isinstance(cell.value, str) and cell.value.startswith("="):
                cell.data_type = "s"
            longest = max(len(line) for line in text.split("\n"))
            if longest > widths[c_idx - 1]:
                widths[c_idx - 1] = longest

    for c_idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(c_idx)].width = max(_MIN_COL_WIDTH, min(width + 2, _MAX_COL_WIDTH))

    if headers:
        last = f"{get_column_letter(len(headers))}{max(len(df) + 1, 1)}"
        ws.auto_filter.ref = f"A1:{last}"
        ws.freeze_panes = "A2"
    wb.save(path)


def write_csv(df: pd.DataFrame, path: Path) -> None:
    """UTF-8 with BOM so Excel on Windows shows accents and ñ correctly."""
    df.to_csv(path, index=False, encoding="utf-8-sig", lineterminator="\r\n")


def export_dataset(df: pd.DataFrame, out_dir: Path, stem: str) -> list[Path]:
    """Write ``<stem>.xlsx`` and ``<stem>.csv``. The CSV is always written; the
    XLSX is skipped (with ValueError) only if the data exceeds Excel's limits."""
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / f"{stem}.csv"
    xlsx_path = out_dir / f"{stem}.xlsx"
    write_csv(df, csv_path)
    write_xlsx(df, xlsx_path)
    return [xlsx_path, csv_path]


# --------------------------------------------------------------------------- #
# Delivery report
# --------------------------------------------------------------------------- #


def _plural(n: int, word: str) -> str:
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def build_fiverr_message(reports: list[DatasetReport]) -> str:
    files = len(reports)
    rows_in = sum(r.initial_rows for r in reports)
    rows_out = sum(r.final_rows for r in reports)
    dups = sum(r.exact_duplicates_removed + r.key_duplicates_removed for r in reports)
    empty = sum(r.empty_rows_removed for r in reports)
    extras = sorted({t.split(" ", 1)[0] for r in reports for t in r.transformations})

    done = [f"removed {_plural(dups, 'duplicate row')}", f"removed {_plural(empty, 'empty row')}"]
    done.append("cleaned headers and extra spaces")
    verbs = {"Split": "split full names", "Standardized": "standardized dates to YYYY-MM-DD",
             "Cleaned": "validated and normalized emails", "Merged": "merged your files into one master sheet"}
    done.extend(verbs[e] for e in extras if e in verbs)

    return (
        "Hi! Your cleaned data is ready.\n\n"
        f"I processed {_plural(rows_in, 'row')} and delivered {_plural(rows_out, 'clean row')} "
        f"in {_plural(files, 'file')} (Excel .xlsx + CSV). "
        f"I {', '.join(done[:-1])} and {done[-1]}. "
        "Your original files were not modified.\n\n"
        "Please review it and let me know if you'd like any adjustments. "
        "Thanks for your order!"
    )


def write_delivery_report(order_dir: Path, reports: list[DatasetReport], options: list[str]) -> Path:
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        f"# Delivery report — {order_dir.name}",
        "",
        f"- **Generated:** {now}",
        f"- **Options:** {' '.join(options) if options else '(defaults)'}",
        "",
        "## Summary",
        "",
        "| Output | Initial rows | Final rows | Empty rows removed | Empty cols removed | Exact duplicates | Key duplicates | Invalid emails removed |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in reports:
        lines.append(
            f"| {r.name} | {r.initial_rows:,} | {r.final_rows:,} | {r.empty_rows_removed:,} | "
            f"{r.empty_cols_removed:,} | {r.exact_duplicates_removed:,} | {r.key_duplicates_removed:,} | "
            f"{r.invalid_emails_removed:,} |"
        )
    if len(reports) > 1:
        t = {
            k: sum(getattr(r, k) for r in reports)
            for k in ("initial_rows", "final_rows", "empty_rows_removed", "empty_cols_removed",
                      "exact_duplicates_removed", "key_duplicates_removed", "invalid_emails_removed")
        }
        lines.append(
            f"| **Total** | **{t['initial_rows']:,}** | **{t['final_rows']:,}** | {t['empty_rows_removed']:,} | "
            f"{t['empty_cols_removed']:,} | {t['exact_duplicates_removed']:,} | {t['key_duplicates_removed']:,} | "
            f"{t['invalid_emails_removed']:,} |"
        )

    for r in reports:
        lines += ["", f"## {r.name}", ""]
        lines.append(f"- **Source:** {', '.join(r.sources)}")
        lines.append(f"- **Columns:** {r.initial_cols} → {r.final_cols}")
        if r.headers_renamed:
            lines.append(f"- **Headers cleaned:** {r.headers_renamed}")
        if r.key_column:
            lines.append(f"- **Deduplicated by:** `{r.key_column}` (first valid record kept)")
        lines.append(f"- **Files:** {', '.join(f'`{o}`' for o in r.outputs) or '—'}")
        lines += ["", "**Transformations applied**", ""]
        base = "Base cleaning: headers trimmed, whitespace normalized, empty rows/columns and exact duplicates removed."
        lines += [f"- {base}"] + [f"- {t}" for t in r.transformations]
        if r.notes:
            lines += ["", "**Notes**", ""] + [f"- ⚠️ {n}" for n in r.notes]

    lines += [
        "",
        "## Fiverr delivery message",
        "",
        "```text",
        build_fiverr_message(reports),
        "```",
        "",
    ]
    path = order_dir / "delivery_report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
