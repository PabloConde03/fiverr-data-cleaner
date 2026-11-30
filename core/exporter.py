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
    applied: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    outputs: list[str] = field(default_factory=list)


def _excel_value(value: str) -> str | int | float:
    if _SAFE_INT_RE.match(value):
        return int(value)
    if _SAFE_DEC_RE.match(value):
        return float(value)
    return ILLEGAL_CHARACTERS_RE.sub("", value)


MONEY_FORMAT = "#,##0.00"
_MONEY_RE = re.compile(r"^-?\d+\.\d{2}$")


def _write_summary_sheet(wb: Workbook, data_title: str, headers: list[str], n_rows: int,
                         numeric: list[bool], money: list[bool]) -> None:
    """Live Excel formulas over the data sheet: filled count, and for numeric
    columns SUM / AVERAGE / MIN / MAX."""
    ws = wb.create_sheet("Summary")
    titles = ["Column", "Filled", "Empty", "Sum", "Average", "Min", "Max"]
    for c_idx, title in enumerate(titles, start=1):
        cell = ws.cell(row=1, column=c_idx, value=title)
        cell.font, cell.fill = _HEADER_FONT, _HEADER_FILL
    ref_sheet = "'" + data_title.replace("'", "''") + "'"
    ws.cell(row=2, column=1, value="Total rows").font = Font(bold=True)
    ws.cell(row=2, column=2, value=n_rows)
    last = max(n_rows + 1, 2)
    for i, header in enumerate(headers):
        r = i + 3
        letter = get_column_letter(i + 1)
        rng = f"{ref_sheet}!{letter}2:{letter}{last}"
        name_cell = ws.cell(row=r, column=1, value=ILLEGAL_CHARACTERS_RE.sub("", header))
        name_cell.data_type = "s"
        ws.cell(row=r, column=2, value=f"=COUNTA({rng})")
        ws.cell(row=r, column=3, value=f"={n_rows}-B{r}")
        if numeric[i]:
            for c_idx, fn in enumerate(("SUM", "AVERAGE", "MIN", "MAX"), start=4):
                cell = ws.cell(row=r, column=c_idx, value=f"=IFERROR({fn}({rng}),\"\")")
                cell.number_format = MONEY_FORMAT if money[i] or fn == "AVERAGE" else "General"
    ws.column_dimensions["A"].width = min(max([len(h) for h in headers] + [12]) + 2, _MAX_COL_WIDTH)
    for letter in "BCDEFG":
        ws.column_dimensions[letter].width = 14
    ws.freeze_panes = "A2"


def write_xlsx(df: pd.DataFrame, path: Path, sheet_name: str = "Cleaned Data",
               money_columns: set[str] | None = None, summary: bool = False) -> None:
    """Bold coloured header, autofilter, frozen first row, auto-fit column widths.

    ``money_columns`` are written as numbers with a ``#,##0.00`` format.
    ``summary`` adds a "Summary" sheet with live formulas.

    Cells starting with ``=`` are forced to text so client data can never be
    executed as a formula (CSV/formula injection).
    """
    if len(df) + 1 > EXCEL_MAX_ROWS or len(df.columns) > EXCEL_MAX_COLS:
        raise ValueError(f"{len(df)} rows x {len(df.columns)} columns exceeds Excel's sheet limits.")

    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name[:31]

    headers = [str(c) for c in df.columns]
    money = [h in (money_columns or set()) for h in headers]
    widths = [len(h) for h in headers]
    has_number = [False] * len(headers)
    has_text = [False] * len(headers)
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
            i = c_idx - 1
            if money[i] and _MONEY_RE.match(text):
                cell = ws.cell(row=r_idx, column=c_idx, value=float(text))
                cell.number_format = MONEY_FORMAT
            else:
                cell = ws.cell(row=r_idx, column=c_idx, value=_excel_value(text))
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    cell.data_type = "s"
            if isinstance(cell.value, str):
                has_text[i] = True
            else:
                has_number[i] = True
            longest = max(len(line) for line in text.split("\n"))
            if longest > widths[i]:
                widths[i] = longest

    for c_idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(c_idx)].width = max(_MIN_COL_WIDTH, min(width + 2, _MAX_COL_WIDTH))

    if headers:
        last = f"{get_column_letter(len(headers))}{max(len(df) + 1, 1)}"
        ws.auto_filter.ref = f"A1:{last}"
        ws.freeze_panes = "A2"
        if summary:
            # Money columns get totals even if a few cells stayed as text
            # ("n/a"): Excel's SUM/AVERAGE simply ignore text cells.
            numeric = [n and (m or not t) for n, t, m in zip(has_number, has_text, money)]
            _write_summary_sheet(wb, ws.title, headers, len(df), numeric, money)
    wb.save(path)


# A cell that starts with one of these can be run as a formula by Excel when the
# .csv is opened (CSV injection). Quoting the field does NOT prevent it.
_FORMULA_START_RE = re.compile(r"^[=+\-@\t\r]")
# Signed plain numbers such as "-12.50" or "+34 600 111 222" contain no letters
# and therefore no function calls, so they are left untouched.
_PLAIN_NUMBER_RE = re.compile(r"^[+-]\d[\d\s.,()/-]*$")


def neutralise_formula(text: str) -> str:
    """Prefix a single quote to text that a spreadsheet could execute as a formula."""
    if not _FORMULA_START_RE.match(text):
        return text
    if text[0] in "+-" and _PLAIN_NUMBER_RE.match(text):
        return text
    return "'" + text


def write_csv(df: pd.DataFrame, path: Path, guard_formulas: bool = True) -> None:
    """UTF-8 with BOM so Excel on Windows shows accents and ñ correctly.

    With ``guard_formulas`` (default) every cell and header that could be read as
    a formula is prefixed with ``'``. Excel shows that apostrophe as text; it is
    the price of not letting client data run code when the file is opened.
    """
    out = df.copy()
    if guard_formulas:
        out.columns = [neutralise_formula(str(c)) for c in df.columns]
        for i in range(out.shape[1]):
            out.iloc[:, i] = out.iloc[:, i].map(
                lambda v: neutralise_formula(v) if isinstance(v, str) else v
            )
    out.to_csv(path, index=False, encoding="utf-8-sig", lineterminator="\r\n")


def export_dataset(df: pd.DataFrame, out_dir: Path, stem: str,
                   money_columns: set[str] | None = None, summary: bool = False,
                   guard_formulas: bool = True) -> list[Path]:
    """Write ``<stem>.xlsx`` and ``<stem>.csv``. The CSV is always written; the
    XLSX is skipped (with ValueError) only if the data exceeds Excel's limits."""
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / f"{stem}.csv"
    xlsx_path = out_dir / f"{stem}.xlsx"
    write_csv(df, csv_path, guard_formulas=guard_formulas)
    write_xlsx(df, xlsx_path, money_columns=money_columns, summary=summary)
    return [xlsx_path, csv_path]


# --------------------------------------------------------------------------- #
# Delivery report
# --------------------------------------------------------------------------- #


def _plural(n: int, word: str) -> str:
    return f"{n:,} {word}{'' if n == 1 else 's'}"


# Keys added to DatasetReport.applied by main.py, in the order they are mentioned.
FIVERR_PHRASES: dict[str, str] = {
    "merge": "merged your files into one master sheet",
    "case": "fixed inconsistent capitalization",
    "name_case": "fixed the capitalization of names",
    "split_name": "split full names into first and last name",
    "split_address": "split addresses into street, city, state, postal code and country",
    "phones": "standardized phone numbers to international format",
    "dates": "standardized dates to YYYY-MM-DD",
    "currency": "converted amounts to clean numeric values",
    "emails": "validated and normalized emails",
    "summary": "added a Summary sheet with totals and averages",
}


def build_fiverr_message(reports: list[DatasetReport]) -> str:
    files = len(reports)
    rows_in = sum(r.initial_rows for r in reports)
    rows_out = sum(r.final_rows for r in reports)
    dups = sum(r.exact_duplicates_removed + r.key_duplicates_removed for r in reports)
    empty = sum(r.empty_rows_removed for r in reports)
    applied = {key for r in reports for key in r.applied}

    done: list[str] = []
    if dups:
        done.append(f"Removed {_plural(dups, 'duplicate row')}")
    if empty:
        done.append(f"Removed {_plural(empty, 'empty row')}")
    done.append("Cleaned headers and extra spaces")
    done.extend(phrase[0].upper() + phrase[1:] for key, phrase in FIVERR_PHRASES.items() if key in applied)

    return (
        "Hi! Your cleaned data is ready.\n\n"
        f"I processed {_plural(rows_in, 'row')} and delivered {_plural(rows_out, 'clean row')} "
        f"in {_plural(files, 'file')} (Excel .xlsx + CSV). What I did:\n"
        + "\n".join(f"- {item}" for item in done)
        + "\n\nYour original files were not modified. "
        "Please review the files and let me know if you'd like any adjustments. "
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
