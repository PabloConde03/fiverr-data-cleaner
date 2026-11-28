from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

from core import exporter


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


def test_summary_sheet_has_live_formulas(tmp_path: Path) -> None:
    df = pd.DataFrame({"Revenue": ["10.00", "20.50"], "Region": ["N", "S"]})

    exporter.write_xlsx(df, tmp_path / "s.xlsx", money_columns={"Revenue"}, summary=True)

    ws = load_workbook(tmp_path / "s.xlsx")["Summary"]
    assert ws["A3"].value == "Revenue"
    assert ws["B3"].value.startswith("=COUNTA(")
    assert ws["D3"].value.startswith("=IFERROR(SUM(")
    assert ws["D4"].value is None  # text column: no SUM
