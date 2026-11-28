"""Loading must never alter values: leading zeros, long IDs, NA strings, accents."""

from pathlib import Path

from core import loader


def test_csv_values_are_kept_as_text(tmp_path: Path) -> None:
    path = tmp_path / "ids.csv"
    path.write_text("ID,Zip,Card,Note\n00123,02134,1234567890123456789,NA\n", encoding="utf-8")

    item = loader.load_file(path)

    row = item.df.iloc[0].to_dict()
    assert row == {"ID": "00123", "Zip": "02134", "Card": "1234567890123456789", "Note": "NA"}


def test_detects_cp1252_and_semicolon(tmp_path: Path) -> None:
    path = tmp_path / "es.csv"
    path.write_bytes("Nombre;Importe\nPeña;€ 10\n".encode("cp1252"))

    item = loader.load_file(path)

    assert item.encoding == "cp1252"
    assert item.separator == ";"
    assert item.df.iloc[0].tolist() == ["Peña", "€ 10"]


def test_utf8_bom_is_detected(tmp_path: Path) -> None:
    path = tmp_path / "bom.csv"
    path.write_bytes("﻿Name,City\nJosé,Málaga\n".encode())

    item = loader.load_file(path)

    assert item.encoding == "utf-8-sig"
    assert list(item.df.columns) == ["Name", "City"]


def test_find_raw_files_skips_lock_and_unsupported_files(tmp_path: Path) -> None:
    for name in ("a.csv", "b.xlsx", "~$b.xlsx", ".hidden.csv", "notes.txt"):
        (tmp_path / name).write_text("x", encoding="utf-8")

    assert [p.name for p in loader.find_raw_files(tmp_path)] == ["a.csv", "b.xlsx"]
