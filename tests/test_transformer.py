"""Behaviour documented in the README's recipes and flag table."""

from datetime import date

import pandas as pd
import pytest

from core import transformer as t


@pytest.mark.parametrize(
    ("raw", "country", "expected"),
    [
        ("(415) 555-0123 ext 4", "1", "+14155550123 ext. 4"),
        ("600 11 12 22", "34", "+34600111222"),
        ("0034 600 111 222", None, "+34600111222"),
        ("020 7946 0958", "44", "+442079460958"),
        ("555-0123-4567", None, "55501234567"),
    ],
)
def test_normalize_phone(raw: str, country: str | None, expected: str) -> None:
    assert t.normalize_phone(raw, country) == expected


def test_normalize_phone_rejects_text() -> None:
    assert t.normalize_phone("call me", "1") is None


def test_parse_address_us() -> None:
    assert t.parse_address("742 Evergreen Terrace, Apt 2, Springfield, IL 62704, USA") == {
        "Street": "742 Evergreen Terrace, Apt 2",
        "City": "Springfield",
        "State": "IL",
        "Postal Code": "62704",
        "Country": "USA",
    }


def test_split_address_keeps_unsplittable_value_in_street() -> None:
    df = pd.DataFrame({"Address": ["Calle Mayor 1, 28013 Madrid, Spain", "no commas here"]})

    out, _ = t.split_address(df, "Address")

    assert out.loc[0, "City"] == "Madrid"
    assert out.loc[0, "Postal Code"] == "28013"
    assert out.loc[1, "Street"] == "no commas here"


def test_fix_currency_numbers_and_currency_column() -> None:
    df = pd.DataFrame({"Price": ["€ 1.234,50", "$1,000", "(15.00)", "USD 3", "n/a"]})

    out, summary = t.fix_currency(df, "Price")

    assert out["Price"].tolist() == ["1234.50", "1000.00", "-15.00", "3.00", "n/a"]
    assert out["Price Currency"].tolist() == ["EUR", "$", "", "USD", ""]
    assert "1 not numeric kept unchanged" in summary


@pytest.mark.parametrize(
    ("raw", "dayfirst", "expected"),
    [
        ("March 4, 2024", False, date(2024, 3, 4)),
        ("03/04/24", False, date(2024, 3, 4)),
        ("03/04/24", True, date(2024, 4, 3)),
        ("25/12/2024", False, date(2024, 12, 25)),
        ("4 de marzo de 2024", True, date(2024, 3, 4)),
        ("45000", True, date(2023, 3, 15)),
        ("March 2024", True, None),
    ],
)
def test_parse_date(raw: str, dayfirst: bool, expected: date | None) -> None:
    assert t.parse_date(raw, dayfirst) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("dr. JANE o'neil", ("Jane", "O'Neil")),
        ("Doe, John", ("John", "Doe")),
        ("maria de la cruz", ("Maria", "de la Cruz")),
        ("Madonna", ("Madonna", "")),
    ],
)
def test_parse_full_name(raw: str, expected: tuple[str, str]) -> None:
    assert t.parse_full_name(raw) == expected


def test_clean_emails_flag_and_drop() -> None:
    df = pd.DataFrame({"Email": [" Jane@Example.COM ", "mailto:bob@example.org", "not-an-email", ""]})

    flagged, _, dropped = t.clean_emails(df, "Email", "flag")
    assert flagged["Email"].tolist() == ["jane@example.com", "bob@example.org", "not-an-email", ""]
    assert flagged["Email Status"].tolist() == ["valid", "valid", "invalid", "empty"]
    assert dropped == 0

    kept, _, dropped = t.clean_emails(df, "Email", "drop")
    assert len(kept) == 3
    assert dropped == 1


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("jane@example.com", True),
        ("first.last+tag@sub.domain.co.uk", True),
        ("user@xn--mnchen-3ya.de", True),
        ("user@münchen.de", True),
        ("user@x.test", False),
        ("user@mail.local", False),
        ("user@x.c", False),
        ("user@localhost", False),
        ("a..b@x.com", False),
        ("not-an-email", False),
    ],
)
def test_is_valid_email_strict(address: str, expected: bool) -> None:
    assert t.is_valid_email_strict(address) is expected


def test_clean_emails_strict_keeps_regex_default() -> None:
    df = pd.DataFrame({"Email": ["user@x.test", "user@x.c", "user@münchen.de"]})

    default, _, _ = t.clean_emails(df, "Email", "flag")
    assert default["Email Status"].tolist() == ["valid", "invalid", "invalid"]

    strict, summary, _ = t.clean_emails(df, "Email", "flag", strict=True)
    assert strict["Email Status"].tolist() == ["invalid", "invalid", "valid"]
    assert strict["Email"].tolist() == ["user@x.test", "user@x.c", "user@münchen.de"]
    assert "2 invalid" in summary


@pytest.mark.parametrize(
    ("raw", "mode", "expected"),
    [
        ("ACME LLC usa", "title", "Acme LLC USA"),
        ("NEW YORK", "title", "New York"),
        ("jane DOE", "title", "Jane Doe"),
        ("Contact IBM today", "title", "Contact IBM Today"),
        ("Acme Corp USA", "title", "Acme Corp USA"),
        ("visit McDonald today", "title", "Visit McDonald Today"),
        ("hello WORLD", "sentence", "Hello world"),
        ("Madrid", "upper", "MADRID"),
    ],
)
def test_change_case(raw: str, mode: str, expected: str) -> None:
    assert t.change_case(raw, mode) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("jane DOE", "Jane Doe"),
        ("dr. JANE o'neil", "Dr. Jane O'Neil"),
        ("MARIA DE LA CRUZ", "Maria de la Cruz"),
        ("ludwig VAN beethoven", "Ludwig van Beethoven"),
        ("DOE, JANE", "Doe, Jane"),
        ("john SMITH iii", "John Smith III"),
        ("anne-marie o'brien", "Anne-Marie O'Brien"),
        ("DeShawn McDonald", "DeShawn McDonald"),  # already cased by hand
        ("Del Smith", "Del Smith"),  # particle as first name
        ("", ""),
    ],
)
def test_format_name(raw: str, expected: str) -> None:
    assert t.format_name(raw) == expected


def test_fix_names_reports_changes() -> None:
    df = pd.DataFrame({"Name": ["jane DOE", "Jane Doe", ""]})

    out, summary = t.fix_names(df, "name")

    assert out["Name"].tolist() == ["Jane Doe", "Jane Doe", ""]
    assert summary == "Fixed name capitalization in 'Name': 1 cells changed."


def test_merge_frames_matches_columns_ignoring_case() -> None:
    a = pd.DataFrame({"Email": ["a@x.com"], "Name": ["A"]})
    b = pd.DataFrame({"email": ["b@x.com"], "Phone": ["1"]})

    result = t.merge_frames([("a.csv", a), ("b.csv", b)])

    assert list(result.df.columns) == ["Email", "Name", "Phone"]
    assert result.df["Email"].tolist() == ["a@x.com", "b@x.com"]
    assert len(result.warnings) == 2


def test_merge_frames_fills_missing_columns_and_keeps_first_seen_order() -> None:
    a = pd.DataFrame({"Email": ["a@x.com"], "Name": ["A"]})
    b = pd.DataFrame({"Phone": ["600"]})
    c = pd.DataFrame({"name": ["C"], "Email": ["c@x.com"], "Extra": ["e"]})

    result = t.merge_frames([("a.csv", a), ("b.csv", b), ("c.csv", c)])

    assert list(result.df.columns) == ["Email", "Name", "Phone", "Extra"]
    assert result.df.to_dict("records") == [
        {"Email": "a@x.com", "Name": "A", "Phone": "", "Extra": ""},
        {"Email": "", "Name": "", "Phone": "600", "Extra": ""},
        {"Email": "c@x.com", "Name": "C", "Phone": "", "Extra": "e"},
    ]
    assert result.warnings == [
        "a.csv has no column(s) Phone, Extra; left empty for its rows.",
        "b.csv has no column(s) Email, Name, Extra; left empty for its rows.",
        "c.csv has no column(s) Phone; left empty for its rows.",
    ]


def test_fix_dates_defaults_to_month_first_like_the_cli() -> None:
    df = pd.DataFrame({"Date": ["03/04/2024"]})

    out, _ = t.fix_dates(df, "Date")

    assert out.loc[0, "Date"] == "2024-03-04"


def test_strict_phones_validate_per_region() -> None:
    df = pd.DataFrame({"Phone": ["600 11 12 22", "0034 600 111 222", "+34 123", "call me", ""]})

    out, summary = t.fix_phones(df, "Phone", region="ES", strict=True)

    assert out["Phone"].tolist() == ["+34600111222", "+34600111222", "+34 123", "call me", ""]
    assert "validated with python-phonenumbers" in summary
    assert "2 invalid kept unchanged" in summary


def test_strict_phone_keeps_extension_and_uses_country_code() -> None:
    assert t.normalize_phone("(202) 456-1111 ext 4", "1", region="US", strict=True) == "+12024561111 ext. 4"


def test_strict_phone_with_foreign_prefix_is_kept_and_counted() -> None:
    stats = t.PhoneStats()

    assert t.normalize_phone("+44 20 7946 0958", "34", stats, region="ES", strict=True) == "+442079460958"
    assert stats.region_mismatch == 1


def test_strict_italian_landline_keeps_leading_zero() -> None:
    assert t.normalize_phone("06 698 33 1", None, region="IT", strict=True) == "+3906698331"


def test_strict_phone_without_country_info_is_rejected() -> None:
    assert t.normalize_phone("600111222", None, strict=True) is None


@pytest.mark.parametrize(
    ("country", "region", "strict", "fragment"),
    [
        ("34", "US", False, "disagree"),
        (None, "XX", False, "not a supported"),
        (None, None, True, "needs --phone-country"),
        ("3a", None, False, "numeric"),
    ],
)
def test_phone_options_errors(country: str | None, region: str | None, strict: bool, fragment: str) -> None:
    message = t.phone_options_error(country, region, strict)

    assert message is not None and fragment in message


def test_phone_options_accept_consistent_pairs() -> None:
    assert t.phone_options_error("1", "US", True) is None
    assert t.phone_options_error("1", "CA", False) is None  # shared calling code
    assert t.phone_options_error("34", "ES", True) is None
    assert t.phone_options_error(None, None, False) is None
