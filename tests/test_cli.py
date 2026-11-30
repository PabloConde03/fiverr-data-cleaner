"""End-to-end: new -> run -> purge against a temporary orders/ folder."""

import shutil
from pathlib import Path

import pytest
from openpyxl import load_workbook

import main

REPO = Path(__file__).resolve().parent.parent
EXAMPLES = REPO / "examples"


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    orders = tmp_path / "orders"
    shutil.copytree(REPO / "orders" / main.TEMPLATE_NAME, orders / main.TEMPLATE_NAME)
    monkeypatch.setattr(main, "ROOT", tmp_path)
    monkeypatch.setattr(main, "ORDERS_DIR", orders)
    return orders


def _new_order(workspace: Path, *sources: Path) -> Path:
    assert main.main(["new", "--client", "Demo Co"]) == 0
    (order,) = main.list_orders()
    for src in sources:
        shutil.copy(src, order / main.RAW / src.name)
    return order


def test_full_run_on_example_files(workspace: Path) -> None:
    order = _new_order(workspace, EXAMPLES / "contacts_export_a.csv", EXAMPLES / "contacts_export_b.csv")
    raw_before = {p.name: p.read_bytes() for p in (order / main.RAW).iterdir()}

    code = main.main([
        "run", "--order", "demo", "--merge",
        "--clean-emails", "Email", "--dedup-col", "Email",
        "--split-name", "Full Name", "--fix-phones", "Phone", "--phone-country", "1",
        "--fix-dates", "Signup Date", "--fix-currency", "Lifetime Value", "--summary",
    ])

    assert code == 0
    assert {p.name: p.read_bytes() for p in (order / main.RAW).iterdir()} == raw_before  # raw untouched
    ws = load_workbook(order / main.CLEANED / "master_cleaned.xlsx")["Cleaned Data"]
    headers = [c.value for c in ws[1]]
    rows = [dict(zip(headers, (c.value for c in row))) for row in ws.iter_rows(min_row=2)]
    emails = [r["Email"] for r in rows]
    assert len(emails) == len(set(emails))
    assert all(r["Customer ID"].startswith("00") for r in rows)
    assert {"First Name", "Last Name", "Email Status", "Lifetime Value Currency"} <= set(headers)
    report = (order / main.REPORT).read_text(encoding="utf-8")
    assert "master_cleaned" in report and "Key duplicates" in report


def test_fix_names_and_fix_case_in_one_run(workspace: Path) -> None:
    order = _new_order(workspace, EXAMPLES / "contacts_export_a.csv")

    code = main.main(["run", "--order", "demo", "--fix-names", "Full Name", "--fix-case", "Email", "--case", "lower"])

    assert code == 0
    ws = load_workbook(order / main.CLEANED / "contacts_export_a_cleaned.xlsx")["Cleaned Data"]
    names = [row[1].value for row in ws.iter_rows(min_row=2)]
    assert names[:4] == ["Jane Doe", "Smith, John", "Dr. Maria de la Cruz", "Ana Lopez"]
    assert "--fix-names" in (order / main.REPORT).read_text(encoding="utf-8")


def test_unknown_column_fails_with_available_list(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _new_order(workspace, EXAMPLES / "contacts_export_a.csv")

    assert main.main(["run", "--order", "demo", "--fix-phones", "Mobile"]) == 1
    assert "Available:" in capsys.readouterr().err


def test_purge_keeps_report_by_default(workspace: Path) -> None:
    order = _new_order(workspace, EXAMPLES / "contacts_export_a.csv")
    assert main.main(["run", "--order", "demo"]) == 0

    assert main.main(["purge", "--order", "demo", "-y"]) == 0

    assert not any((order / main.RAW).iterdir())
    assert not any((order / main.CLEANED).iterdir())
    assert (order / main.REPORT).is_file()


def test_order_name_cannot_escape_orders_dir(workspace: Path) -> None:
    assert main.main(["run", "--order", "../outside"]) == 1


def test_phone_strict_run_records_options_in_report(workspace: Path) -> None:
    order = _new_order(workspace, EXAMPLES / "contacts_export_a.csv")

    code = main.main(["run", "--order", "demo", "--fix-phones", "Phone", "--phone-region", "es", "--phone-strict"])

    assert code == 0
    report = (order / main.REPORT).read_text(encoding="utf-8")
    assert "--phone-region ES" in report and "--phone-strict" in report


def test_phone_strict_needs_country_or_region(workspace: Path) -> None:
    _new_order(workspace, EXAMPLES / "contacts_export_a.csv")

    assert main.main(["run", "--order", "demo", "--fix-phones", "Phone", "--phone-strict"]) == 1


def test_phone_country_and_region_must_agree(workspace: Path) -> None:
    _new_order(workspace, EXAMPLES / "contacts_export_a.csv")

    assert main.main(["run", "--order", "demo", "--fix-phones", "Phone",
                      "--phone-country", "34", "--phone-region", "US"]) == 1


def test_output_stem_is_unique_case_insensitively() -> None:
    taken: set[str] = set()

    assert main._output_stem(Path("contacts.csv"), taken) == "contacts_cleaned"
    assert main._output_stem(Path("contacts.xlsx"), taken) == "contacts_xlsx_cleaned"
    assert main._output_stem(Path("CONTACTS.csv"), taken) == "CONTACTS_csv_cleaned"


def test_output_stem_fallback_collision_gets_numeric_suffix() -> None:
    taken = {"a_cleaned", "a_xlsx_cleaned"}

    assert main._output_stem(Path("a.xlsx"), taken) == "a_xlsx_cleaned_2"
    assert "a_xlsx_cleaned_2" in taken
