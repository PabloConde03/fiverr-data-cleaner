# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- `--phone-region ISO` (for example `ES` or `US`) and `--phone-strict` for `--fix-phones`. Strict mode validates each number with `python-phonenumbers` for its country; invalid numbers are kept unchanged and counted in the report. Without `--phone-strict` the existing digit-based rules are unchanged.
- `python-phonenumbers` is a new dependency.
- `--email-strict` for `--clean-emails`. Validates each address with `email-validator` (no DNS lookups): it rejects special-use domains such as `.test` and `.local` and requires a TLD of two or more characters, and it accepts internationalized domains. Without the flag the existing regex is unchanged, so previous outputs do not change.
- `email-validator` is a new dependency (it brings `dnspython` and `idna`).

### Security

- CSV formula injection: cells and headers in `.csv` output that start with `=`, `+`, `-`, `@`, tab or carriage return are prefixed with `'` so Excel does not run them as formulas. Plain signed numbers and phone numbers (`-12.50`, `+34 600 111 222`) are not changed. `write_csv` and `export_dataset` take `guard_formulas=False` to disable this.

### Changed

- `fix_dates` defaults to month-first (`dayfirst=False`), matching the CLI's `--date-order mdy` default.
- `python-dateutil` is declared as a dependency (it was imported but only installed through pandas).

### Fixed

- Output names are unique even when the fallback name collides with another file (`_output_stem` adds a numeric suffix).

## [1.0.0] - 2026-11-28

First public release.

### Added

- `new`, `list`, `run` and `purge` commands, with one self-contained folder per job under `orders/`.
- Lossless loading of `.csv`, `.tsv`, `.xlsx` and `.xls`, with automatic encoding and delimiter detection.
- Base cleaning: headers, invisible and control characters, whitespace, empty rows and columns, and exact duplicates.
- `run` flags: `--merge`, `--dedup-col`, `--fix-case` / `--case`, `--fix-names`, `--split-name`, `--split-address`, `--fix-phones` / `--phone-country`, `--fix-currency` / `--decimal`, `--fix-dates` / `--date-order`, `--clean-emails` / `--invalid-emails`, `--summary` and `--package`.
- `--fix-case` title mode keeps known acronyms (`LLC`, `USA`). In cells already partly cased by hand it also keeps short all-caps words and mixed case (`Contact IBM Today`, `iPhone`). Cells typed only in lower case and ALL CAPS are fully title-cased (`jane DOE` → `Jane Doe`).
- `--fix-names`: proper-name capitalization for person names (`Maria de la Cruz`, `Ludwig van Beethoven`, `O'Neil`, `John Smith III`).
- Formatted `.xlsx` output (optional *Summary* sheet with live formulas), `utf-8-sig` `.csv`, and `delivery_report.md`.
- `purge` command that overwrites data files before deleting them.
- Test suite (pytest) with unit and end-to-end tests, and GitHub Actions CI (ruff, plus tests on Ubuntu and Windows with Python 3.10–3.13).
- `examples/` with synthetic messy CSV files, `pyproject.toml`, Dependabot, `SECURITY.md`, `CODE_OF_CONDUCT.md`, `CONTRIBUTING.md`, and issue and PR templates.

[Unreleased]: https://github.com/PabloConde03/fiverr-data-cleaner/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/PabloConde03/fiverr-data-cleaner/releases/tag/v1.0.0
