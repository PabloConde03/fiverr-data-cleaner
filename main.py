"""fiverr-data-cleaner — per-order CLI to clean client Excel/CSV files.

    python main.py new   --client "Acme Corp"
    python main.py run   --order 2026-11-28_acme-corp [flags]
    python main.py purge --order 2026-11-28_acme-corp
    python main.py list
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import unicodedata
from datetime import date
from pathlib import Path

import pandas as pd

from core import cleaner, exporter, loader, transformer
from core.exporter import DatasetReport

ROOT = Path(__file__).resolve().parent
ORDERS_DIR = ROOT / "orders"
TEMPLATE_NAME = "_template_order"
RAW = "01_raw"
CLEANED = "02_cleaned"
REPORT = "delivery_report.md"


class CliError(Exception):
    """User-facing error: printed without a traceback, exit code 1."""


# --------------------------------------------------------------------------- #
# Order folders
# --------------------------------------------------------------------------- #


def slugify(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    chars = [c.lower() if c.isalnum() else "-" for c in ascii_text]
    slug = "-".join(part for part in "".join(chars).split("-") if part)
    return slug[:60]


def list_orders() -> list[Path]:
    if not ORDERS_DIR.is_dir():
        return []
    return sorted(p for p in ORDERS_DIR.iterdir() if p.is_dir() and p.name != TEMPLATE_NAME)


def resolve_order(name: str) -> Path:
    """Find an order folder by exact name, or by a unique partial match."""
    base = ORDERS_DIR.resolve()
    candidate = (ORDERS_DIR / name).resolve()
    if candidate.parent != base:
        raise CliError(f"Invalid order name '{name}': it must be a folder directly inside orders/.")
    if candidate.name == TEMPLATE_NAME:
        raise CliError("The template order cannot be used. Create one with: python main.py new --client NAME")
    if candidate.is_dir():
        return candidate

    matches = [p for p in list_orders() if name.casefold() in p.name.casefold()]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise CliError(f"'{name}' matches several orders: {', '.join(p.name for p in matches)}")
    raise CliError(f"Order '{name}' not found in orders/. Run 'python main.py list' to see existing orders.")


def cmd_new(args: argparse.Namespace) -> int:
    slug = slugify(args.client)
    if not slug:
        raise CliError("Client name must contain at least one letter or number.")
    base_name = f"{date.today().isoformat()}_{slug}"
    order_dir, n = ORDERS_DIR / base_name, 1
    while order_dir.exists():
        n += 1
        order_dir = ORDERS_DIR / f"{base_name}_{n}"

    (order_dir / RAW).mkdir(parents=True)
    (order_dir / CLEANED).mkdir()
    template_report = ORDERS_DIR / TEMPLATE_NAME / REPORT
    if template_report.is_file():
        shutil.copyfile(template_report, order_dir / REPORT)

    rel = order_dir.relative_to(ROOT)
    print(f"Created order: {order_dir.name}")
    print(f"  1. Put the client's files in: {rel / RAW}")
    print(f"  2. Run: python main.py run --order {order_dir.name}")
    return 0


def cmd_list(_: argparse.Namespace) -> int:
    orders = list_orders()
    if not orders:
        print("No orders yet. Create one with: python main.py new --client NAME")
        return 0
    for order in orders:
        raw_count = len(loader.find_raw_files(order / RAW)) if (order / RAW).is_dir() else 0
        done = "cleaned" if any((order / CLEANED).glob("*.xlsx")) else "pending"
        print(f"{order.name:<45} {raw_count} raw file(s)  [{done}]")
    return 0


# --------------------------------------------------------------------------- #
# run
# --------------------------------------------------------------------------- #


def _has_column(df: pd.DataFrame, name: str) -> bool:
    try:
        cleaner.resolve_column(df, name)
        return True
    except cleaner.ColumnNotFoundError:
        return False


def _requested_columns(args: argparse.Namespace) -> list[tuple[str, str]]:
    cols: list[tuple[str, str]] = []
    if args.dedup_col:
        cols.append(("--dedup-col", args.dedup_col))
    if args.split_name:
        cols.append(("--split-name", args.split_name))
    if args.split_address:
        cols.append(("--split-address", args.split_address))
    for flag, values in (("--fix-case", args.fix_case), ("--fix-names", args.fix_names),
                         ("--fix-phones", args.fix_phones),
                         ("--fix-dates", args.fix_dates), ("--fix-currency", args.fix_currency),
                         ("--clean-emails", args.clean_emails)):
        cols += [(flag, c) for c in values or []]
    return cols


def _apply_transforms(df: pd.DataFrame, args: argparse.Namespace, report: DatasetReport) -> tuple[pd.DataFrame, set[str]]:
    """Transformations, then duplicate removal (so normalized values compare equal).

    Returns the frame and the names of the columns holding money amounts.
    """
    money_columns: set[str] = set()

    def skip(flag: str, column: str) -> bool:
        if _has_column(df, column):
            return False
        report.notes.append(f"{flag} '{column}' skipped: column not present in this file.")
        return True

    def record(key: str, summary: str) -> None:
        report.transformations.append(summary)
        if key not in report.applied:
            report.applied.append(key)

    for column in args.clean_emails or []:
        if not skip("--clean-emails", column):
            df, summary, dropped = transformer.clean_emails(
                df, column, args.invalid_emails, strict=args.email_strict)
            report.invalid_emails_removed += dropped
            record("emails", summary)

    for column in args.fix_case or []:
        if not skip("--fix-case", column):
            df, summary = transformer.fix_case(df, column, args.case)
            record("case", summary)

    for column in args.fix_names or []:
        if not skip("--fix-names", column):
            df, summary = transformer.fix_names(df, column)
            record("name_case", summary)

    if args.split_name and not skip("--split-name", args.split_name):
        df, summary = transformer.split_name(df, args.split_name)
        record("split_name", summary)

    if args.split_address and not skip("--split-address", args.split_address):
        df, summary = transformer.split_address(df, args.split_address)
        record("split_address", summary)

    for column in args.fix_phones or []:
        if not skip("--fix-phones", column):
            df, summary = transformer.fix_phones(df, column, args.phone_country,
                                                 region=args.phone_region, strict=args.phone_strict)
            record("phones", summary)

    for column in args.fix_dates or []:
        if not skip("--fix-dates", column):
            df, summary = transformer.fix_dates(df, column, dayfirst=args.date_order == "dmy")
            record("dates", summary)

    for column in args.fix_currency or []:
        if not skip("--fix-currency", column):
            df, summary = transformer.fix_currency(df, column, args.decimal)
            money_columns.add(cleaner.resolve_column(df, column))
            record("currency", summary)

    df, report.exact_duplicates_removed = cleaner.drop_exact_duplicates(df)

    if args.dedup_col and not skip("--dedup-col", args.dedup_col):
        report.key_column = cleaner.resolve_column(df, args.dedup_col)
        df, report.key_duplicates_removed = cleaner.drop_key_duplicates(df, args.dedup_col)

    return df.reset_index(drop=True), money_columns


# Limits of the Fiverr gig packages: (max files, max rows). None = no limit.
PACKAGE_LIMITS: dict[str, tuple[int | None, int]] = {
    "basic": (1, 1_000),
    "standard": (3, 10_000),
    "premium": (None, 50_000),
}


def _check_package(package: str | None, files: int, rows: int) -> None:
    if not package:
        return
    max_files, max_rows = PACKAGE_LIMITS[package]
    problems = []
    if max_files is not None and files > max_files:
        problems.append(f"{files} files (limit {max_files})")
    if rows > max_rows:
        problems.append(f"{rows:,} rows (limit {max_rows:,})")
    if problems:
        print(f"  ! Order exceeds the {package.upper()} package: {', '.join(problems)}. "
              "Consider asking the buyer to upgrade or send a custom offer.")
    else:
        print(f"  Within {package.upper()} package limits ({files} files, {rows:,} rows).")


def _base_clean_into(df: pd.DataFrame, report: DatasetReport) -> pd.DataFrame:
    out, stats = cleaner.base_clean(df)
    report.empty_rows_removed += stats.empty_rows_removed
    report.empty_cols_removed += stats.empty_cols_removed
    report.headers_renamed += stats.headers_renamed
    return out


def _output_stem(path: Path, taken: set[str]) -> str:
    """Output name for one input file, unique within ``taken`` (case-insensitive)."""
    stem = f"{path.stem}_cleaned"
    if stem.casefold() in taken:  # e.g. data.csv and data.xlsx in the same order
        stem = f"{path.stem}_{path.suffix.lstrip('.').lower()}_cleaned"
    base, n = stem, 2
    while stem.casefold() in taken:  # the fallback can collide too
        stem = f"{base}_{n}"
        n += 1
    taken.add(stem.casefold())
    return stem


def _run_options(args: argparse.Namespace) -> list[str]:
    opts: list[str] = []
    if args.merge:
        opts.append("--merge")
    for flag, value in _requested_columns(args):
        opts.append(f'{flag} "{value}"')
    if args.fix_case:
        opts.append(f"--case {args.case}")
    if args.fix_phones and args.phone_country:
        opts.append(f"--phone-country {args.phone_country}")
    if args.fix_dates:
        opts.append(f"--date-order {args.date_order}")
    if args.fix_currency:
        opts.append(f"--decimal {args.decimal}")
    if args.clean_emails:
        opts.append(f"--invalid-emails {args.invalid_emails}")
    if args.clean_emails and args.email_strict:
        opts.append("--email-strict")
    if args.summary:
        opts.append("--summary")
    if args.package:
        opts.append(f"--package {args.package}")
    if args.fix_phones and args.phone_region:
        opts.append(f"--phone-region {args.phone_region.upper()}")
    if args.fix_phones and args.phone_strict:
        opts.append("--phone-strict")
    return opts


def cmd_run(args: argparse.Namespace) -> int:
    if args.fix_phones:
        problem = transformer.phone_options_error(args.phone_country, args.phone_region, args.phone_strict)
        if problem:
            raise CliError(problem)
    order_dir = resolve_order(args.order)
    raw_dir, out_dir = order_dir / RAW, order_dir / CLEANED
    if not raw_dir.is_dir():
        raise CliError(f"{raw_dir.relative_to(ROOT)} does not exist.")
    files = loader.find_raw_files(raw_dir)
    if not files:
        raise CliError(f"No .csv/.tsv/.xlsx/.xls files found in {raw_dir.relative_to(ROOT)}.")

    # 1. Load (read-only) ------------------------------------------------------
    loaded: list[loader.LoadedFile] = []
    for path in files:
        try:
            item = loader.load_file(path)
        except loader.LoaderError as exc:
            print(f"  ! Skipped {exc}", file=sys.stderr)
            continue
        how = f"encoding={item.encoding}, separator={item.separator!r}" if item.encoding else f"sheet='{item.sheet}'"
        print(f"  Loaded {path.name}: {len(item.df):,} rows x {len(item.df.columns)} cols ({how})")
        loaded.append(item)
    if not loaded:
        raise CliError("None of the raw files could be read.")
    _check_package(args.package, len(loaded), sum(len(f.df) for f in loaded))

    # 2. Base clean, optionally merge -----------------------------------------
    datasets: list[tuple[DatasetReport, pd.DataFrame]] = []
    taken: set[str] = set()
    if args.merge and len(loaded) > 1:
        report = DatasetReport(name="master_cleaned", sources=[f.name for f in loaded])
        frames: list[tuple[str, pd.DataFrame]] = []
        for item in loaded:
            report.initial_rows += len(item.df)
            report.notes += [f"{item.name}: {w}" for w in item.warnings]
            frames.append((item.name, _base_clean_into(item.df, report)))
        report.initial_cols = max(len(f.df.columns) for f in loaded)
        merged = transformer.merge_frames(frames)
        report.notes += merged.warnings
        report.transformations.append(f"Merged {len(frames)} files into one master table ({len(merged.df):,} rows before deduplication).")
        report.applied.append("merge")
        datasets.append((report, merged.df))
        taken.add("master_cleaned")
    else:
        if args.merge:
            print("  (--merge ignored: only one readable file)")
        for item in loaded:
            report = DatasetReport(
                name=_output_stem(item.path, taken),
                sources=[item.name],
                initial_rows=len(item.df),
                initial_cols=len(item.df.columns),
                notes=list(item.warnings),
            )
            datasets.append((report, _base_clean_into(item.df, report)))

    # 3. Validate requested columns exist somewhere -----------------------------
    for flag, column in _requested_columns(args):
        if not any(_has_column(df, column) for _, df in datasets):
            seen: dict[str, str] = {}
            for _, df in datasets:
                for c in df.columns:
                    seen.setdefault(str(c).casefold(), str(c))
            available = sorted(seen.values(), key=str.casefold)
            raise CliError(f"{flag}: column '{column}' not found in any file. Available: {', '.join(available)}")

    # 4. Transform, deduplicate, export -----------------------------------------
    out_dir.mkdir(exist_ok=True)
    for old in out_dir.iterdir():  # stale outputs from a previous run
        if old.is_file() and old.suffix.lower() in (".xlsx", ".csv"):
            old.unlink()

    reports: list[DatasetReport] = []
    for report, df in datasets:
        df, money_columns = _apply_transforms(df, args, report)
        report.final_rows, report.final_cols = len(df), len(df.columns)
        if args.summary:
            report.applied.append("summary")
            report.transformations.append("Added a 'Summary' sheet to the .xlsx with live formulas (filled/empty counts; sum, average, min and max of numeric columns).")
        try:
            paths = exporter.export_dataset(df, out_dir, report.name, money_columns=money_columns, summary=args.summary)
        except PermissionError as exc:
            raise CliError(f"Cannot write {Path(exc.filename or '').name}: close it in Excel and run again.") from exc
        except ValueError as exc:  # too large for Excel; the CSV was written
            report.notes.append(f"XLSX not created: {exc} Only the CSV was delivered.")
            paths = [out_dir / f"{report.name}.csv"]
        report.outputs = [str(p.relative_to(order_dir)).replace(os.sep, "/") for p in paths]
        reports.append(report)

    report_path = exporter.write_delivery_report(order_dir, reports, _run_options(args))

    # 5. Console summary ---------------------------------------------------------
    print()
    for r in reports:
        dups = r.exact_duplicates_removed + r.key_duplicates_removed
        print(f"  {r.name}: {r.initial_rows:,} -> {r.final_rows:,} rows "
              f"({dups:,} duplicates, {r.empty_rows_removed:,} empty rows removed)")
        for note in r.notes:
            print(f"    ! {note}")
    print(f"\nDone. Outputs in {out_dir.relative_to(ROOT)}  |  Report: {report_path.relative_to(ROOT)}")
    return 0


# --------------------------------------------------------------------------- #
# purge
# --------------------------------------------------------------------------- #


def _overwrite_and_delete(path: Path) -> None:
    """Overwrite the file with zeros before unlinking it.

    Note: on SSDs and journaling/copy-on-write filesystems this cannot
    guarantee the old blocks are unrecoverable; use full-disk encryption too.
    """
    size = path.stat().st_size
    chunk = b"\0" * min(size, 1024 * 1024) if size else b""
    with path.open("r+b") as fh:
        remaining = size
        while remaining > 0:
            n = min(remaining, len(chunk))
            fh.write(chunk[:n])
            remaining -= n
        fh.flush()
        os.fsync(fh.fileno())
    path.unlink()


def cmd_purge(args: argparse.Namespace) -> int:
    order_dir = resolve_order(args.order)
    targets = [p for sub in (RAW, CLEANED) if (order_dir / sub).is_dir() for p in (order_dir / sub).rglob("*") if p.is_file()]
    if args.all:
        targets += [p for p in order_dir.iterdir() if p.is_file()]

    if not targets and not args.all:
        print(f"Nothing to purge in {order_dir.name}.")
        return 0

    what = "the ENTIRE order folder" if args.all else f"{len(targets)} data file(s) in {RAW}/ and {CLEANED}/"
    print(f"This will permanently delete {what} of '{order_dir.name}'. This cannot be undone.")
    if not args.yes:
        answer = input(f"Type the order name to confirm ({order_dir.name}): ").strip()
        if answer != order_dir.name:
            print("Aborted: nothing was deleted.")
            return 1

    for path in targets:
        _overwrite_and_delete(path)
    if args.all:
        shutil.rmtree(order_dir)
        print(f"Purged and removed order folder {order_dir.name}.")
    else:
        print(f"Purged {len(targets)} file(s). The folder and {REPORT} were kept for your records.")
    return 0


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="main.py",
        description="Clean, validate and deliver client Excel/CSV files, one isolated folder per Fiverr order.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_new = sub.add_parser("new", help="create a new order folder")
    p_new.add_argument("--client", required=True, help="client name (used in the folder name)")
    p_new.set_defaults(func=cmd_new)

    p_list = sub.add_parser("list", help="list existing orders")
    p_list.set_defaults(func=cmd_list)

    p_run = sub.add_parser("run", help="clean every file in an order's 01_raw/ into 02_cleaned/")
    p_run.add_argument("--order", required=True, help="order folder name (a unique partial name also works)")
    p_run.add_argument("--merge", action="store_true", help="merge all raw files into one master file")
    p_run.add_argument("--dedup-col", metavar="COLUMN", help="also remove duplicates by this column (e.g. Email, ID)")
    p_run.add_argument("--package", choices=tuple(PACKAGE_LIMITS),
                       help="warn if the order exceeds this gig package's file/row limits")
    p_run.add_argument("--fix-case", metavar="COLUMN", nargs="+", help="fix inconsistent capitalization in these columns")
    p_run.add_argument("--case", choices=transformer.CASE_MODES, default="title",
                       help="capitalization for --fix-case (default: title)")
    p_run.add_argument("--fix-names", metavar="COLUMN", nargs="+",
                       help="proper-name capitalization for person names (O'Neil, McDonald, de la Cruz)")
    p_run.add_argument("--split-name", metavar="COLUMN", help="split a full-name column into First Name / Last Name")
    p_run.add_argument("--split-address", metavar="COLUMN",
                       help="split a full address into Street / City / State / Postal Code / Country")
    p_run.add_argument("--fix-phones", metavar="COLUMN", nargs="+", help="standardize phones to international format (+34600111222)")
    p_run.add_argument("--phone-region", metavar="ISO",
                       help="country of the numbers as ISO 3166 code, e.g. ES or US (used with --phone-strict)")
    p_run.add_argument("--phone-strict", action="store_true",
                       help="validate each number for its country with python-phonenumbers; invalid numbers are kept unchanged")
    p_run.add_argument("--phone-country", metavar="CODE",
                       help="country calling code for numbers without one, e.g. 1 (US) or 34 (Spain)")
    p_run.add_argument("--fix-currency", metavar="COLUMN", nargs="+",
                       help="convert amounts like '€ 1.234,50' to numbers; the currency goes to its own column")
    p_run.add_argument("--decimal", choices=("auto", "dot", "comma"), default="auto",
                       help="decimal separator for --fix-currency (default: auto-detect per column)")
    p_run.add_argument("--summary", action="store_true", help="add a Summary sheet with formulas to the .xlsx")
    p_run.add_argument("--fix-dates", metavar="COLUMN", nargs="+", help="standardize these date columns to YYYY-MM-DD")
    p_run.add_argument("--date-order", choices=("mdy", "dmy"), default="mdy",
                       help="how to read ambiguous dates like 03/04/2024 (default: mdy = US)")
    p_run.add_argument("--clean-emails", metavar="COLUMN", nargs="+", help="normalize and validate these email columns")
    p_run.add_argument("--invalid-emails", choices=("flag", "drop"), default="flag",
                       help="flag invalid emails in a status column (default) or drop those rows")
    p_run.add_argument("--email-strict", action="store_true",
                       help="validate emails with python-email-validator (syntax, special-use domains, "
                            "TLD of 2+ characters; no DNS) instead of the default regex; requires --clean-emails")
    p_run.set_defaults(func=cmd_run)

    p_purge = sub.add_parser("purge", help="securely delete an order's client data files")
    p_purge.add_argument("--order", required=True, help="order folder name")
    p_purge.add_argument("--all", action="store_true", help="also delete the report and the order folder itself")
    p_purge.add_argument("-y", "--yes", action="store_true", help="do not ask for confirmation")
    p_purge.set_defaults(func=cmd_purge)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except CliError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
