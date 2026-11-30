import csv
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

from core import exporter
from core.exporter import DatasetReport


def _read_csv(path: Path) -> list[list[str]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.reader(fh))


def test_xlsx_keeps_ids_as_text_and_blocks_formulas(tmp_path: Path) -> None:
    df = pd.DataFrame(
        {
            "ID": ["00123", "1234567890123456789", "42"],
            "Price": ["1.50", "2.25", "3"],
            "Note": ["=HYPERLINK(\"http://evil\")", "ok", ""],
        }
    )

    paths = exporter.export_dataset(df, tmp_path, "out")

    assert [p.name for p in paths] == ["out.xlsx", "out.csv"]
    ws = load_workbook(paths[0])["Cleaned Data"]
    assert ws["A2"].value == "00123"
    assert ws["A3"].value == "1234567890123456789"
    assert ws["A4"].value == 42
    assert ws["B2"].value == "1.50"  # trailing zero would be lost as a number
    assert ws["B3"].value == 2.25
    assert ws["C2"].data_type == "s"
    assert ws.freeze_panes == "A2"
    assert ws.auto_filter.ref == "A1:C4"


def test_csv_is_utf8_with_bom(tmp_path: Path) -> None:
    exporter.write_csv(pd.DataFrame({"Name": ["Peña"]}), tmp_path / "x.csv")

    assert (tmp_path / "x.csv").read_bytes().startswith(b"\xef\xbb\xbf")


def test_csv_neutralises_formula_cells(tmp_path: Path) -> None:
    values = ['=HYPERLINK("http://evil")', "+SUM(1,2)", "-2+3", "@cmd", "\t=1", "\r=1", "normal"]
    path = tmp_path / "x.csv"

    exporter.write_csv(pd.DataFrame({"Note": values}), path)

    rows = _read_csv(path)
    assert [r[0] for r in rows[1:]] == ["'" + v for v in values[:6]] + ["normal"]


def test_csv_guards_headers_too(tmp_path: Path) -> None:
    path = tmp_path / "x.csv"

    exporter.write_csv(pd.DataFrame({"=cmd": ["1"]}), path)

    assert _read_csv(path)[0] == ["'=cmd"]


def test_csv_leaves_plain_numbers_and_phones_alone(tmp_path: Path) -> None:
    values = ["+34 600 111 222", "-12.50", "1-2", "Peña", "0042"]
    path = tmp_path / "x.csv"

    exporter.write_csv(pd.DataFrame({"V": values}), path)

    assert [r[0] for r in _read_csv(path)[1:]] == values


def test_csv_guard_can_be_disabled(tmp_path: Path) -> None:
    path = tmp_path / "x.csv"

    exporter.write_csv(pd.DataFrame({"V": ['=HYPERLINK("x")']}), path, guard_formulas=False)

    assert _read_csv(path)[1] == ['=HYPERLINK("x")']


def test_summary_sheet_has_live_formulas(tmp_path: Path) -> None:
    df = pd.DataFrame({"Revenue": ["10.00", "20.50"], "Region": ["N", "S"]})

    exporter.write_xlsx(df, tmp_path / "s.xlsx", money_columns={"Revenue"}, summary=True)

    ws = load_workbook(tmp_path / "s.xlsx")["Summary"]
    assert ws["A3"].value == "Revenue"
    assert ws["B3"].value.startswith("=COUNTA(")
    assert ws["D3"].value.startswith("=IFERROR(SUM(")
    assert ws["D4"].value is None  # text column: no SUM


def test_fiverr_message_summarises_counts_and_applied_steps() -> None:
    report = DatasetReport(
        name="master_cleaned", sources=["a.csv", "b.csv"], initial_rows=10, final_rows=7,
        exact_duplicates_removed=2, key_duplicates_removed=1, applied=["merge", "emails", "summary"],
    )

    msg = exporter.build_fiverr_message([report])

    assert "I processed 10 rows and delivered 7 clean rows in 1 file" in msg
    assert "- Removed 3 duplicate rows" in msg
    assert "- Merged your files into one master sheet" in msg
    assert "- Validated and normalized emails" in msg
    assert "- Added a Summary sheet with totals and averages" in msg
    assert "- Fixed inconsistent" not in msg


def test_fiverr_message_singular_forms() -> None:
    report = DatasetReport(name="x", sources=["x.csv"], initial_rows=1, final_rows=1, exact_duplicates_removed=1)

    msg = exporter.build_fiverr_message([report])

    assert "I processed 1 row and delivered 1 clean row in 1 file" in msg
    assert "- Removed 1 duplicate row" in msg
    assert "- Cleaned headers and extra spaces" in msg


def test_delivery_report_has_table_notes_totals_and_message(tmp_path: Path) -> None:
    order_dir = tmp_path / "2026-11-30_demo"
    order_dir.mkdir()
    reports = [
        DatasetReport(
            name="contacts_cleaned", sources=["contacts.csv"], initial_rows=3, initial_cols=2,
            final_rows=2, final_cols=2, exact_duplicates_removed=1, key_column="Email",
            outputs=["02_cleaned/contacts_cleaned.xlsx"],
            transformations=["Standardized dates to YYYY-MM-DD: 2 converted."],
            notes=["'Signup' skipped: column not present in this file."], applied=["dates"],
        ),
        DatasetReport(
            name="other_cleaned", sources=["other.csv"], initial_rows=4, final_rows=4,
            initial_cols=1, final_cols=1, empty_rows_removed=1,
        ),
    ]

    path = exporter.write_delivery_report(order_dir, reports, ["--merge", '--dedup-col "Email"'])

    text = path.read_text(encoding="utf-8")
    assert path == order_dir / "delivery_report.md"
    assert "# Delivery report — 2026-11-30_demo" in text
    assert "| contacts_cleaned | 3 | 2 | 0 | 0 | 1 | 0 | 0 |" in text
    assert "| **Total** | **7** | **6** | 1 | 0 | 1 | 0 | 0 |" in text
    assert "- **Options:** --merge --dedup-col \"Email\"" in text
    assert "- **Deduplicated by:** `Email` (first valid record kept)" in text
    assert "'Signup' skipped" in text
    assert "`02_cleaned/contacts_cleaned.xlsx`" in text
    assert "## Fiverr delivery message" in text
    assert "I processed 7 rows and delivered 6 clean rows in 2 files" in text
