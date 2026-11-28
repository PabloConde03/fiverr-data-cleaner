import pandas as pd
import pytest

from core import cleaner


def test_base_clean_headers_whitespace_and_empties() -> None:
    df = pd.DataFrame(
        [["  Jane   Doe ", "", "a"], ["", "", ""], ["John​", "", "b"]],
        columns=[" Name ", "Unnamed: 1", "name"],
    )

    out, stats = cleaner.base_clean(df)

    assert list(out.columns) == ["Name", "name (2)"]
    assert out["Name"].tolist() == ["Jane Doe", "John"]
    assert stats.empty_rows_removed == 1
    assert stats.empty_cols_removed == 1


def test_key_duplicates_ignore_case_and_keep_empty_keys() -> None:
    df = pd.DataFrame({"Email": ["a@x.com", "A@X.COM ", "", ""], "n": ["1", "2", "3", "4"]})

    out, removed = cleaner.drop_key_duplicates(df, "email")

    assert removed == 1
    assert out["n"].tolist() == ["1", "3", "4"]


def test_resolve_column_is_case_insensitive_and_reports_available() -> None:
    df = pd.DataFrame(columns=["Full Name", "Email"])

    assert cleaner.resolve_column(df, "  full   name ") == "Full Name"
    with pytest.raises(cleaner.ColumnNotFoundError, match="Available columns: Full Name, Email"):
        cleaner.resolve_column(df, "Phone")
