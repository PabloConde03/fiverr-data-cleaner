# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Test suite (pytest): unit tests for loading, cleaning, transformations and export, plus end-to-end `new` → `run` → `purge` tests.
- GitHub Actions CI: ruff, plus tests on Ubuntu and Windows with Python 3.10–3.13. Dependabot for pip and Actions.
- `pyproject.toml` with project metadata and pytest/ruff settings, and `requirements-dev.txt`.
- `examples/` with synthetic messy CSV files (UTF-8 and cp1252/semicolon).
- `SECURITY.md`, `CODE_OF_CONDUCT.md`, a pull request template and `.editorconfig`.
- README: centered header, CI badge, and a "See it in action" section with real before/after output.
- `--fix-names COL [COL…]`: proper-name capitalization for person names (`Maria de la Cruz`, `Ludwig van Beethoven`, `O'Neil`, `John Smith III`).

### Fixed

- `--fix-case` (title): cells typed only in lower case and ALL CAPS, such as `jane DOE`, are now fully title-cased (`Jane Doe`) instead of keeping `DOE` as an acronym. Short all-caps words are still kept when the rest of the cell is already cased by hand (`Contact IBM Today`).

## [1.0.0] - 2026-11-28

### Added

- `new`, `list`, `run` and `purge` commands, with one self-contained folder per job under `orders/`.
- Lossless loading of `.csv`, `.tsv`, `.xlsx` and `.xls`, with automatic encoding and delimiter detection.
- Base cleaning: headers, invisible and control characters, whitespace, empty rows and columns, and exact duplicates.
- `run` flags: `--merge`, `--dedup-col`, `--fix-case` / `--case`, `--split-name`, `--split-address`, `--fix-phones` / `--phone-country`, `--fix-currency` / `--decimal`, `--fix-dates` / `--date-order`, `--clean-emails` / `--invalid-emails`, `--summary` and `--package`.
- Formatted `.xlsx` output (optional *Summary* sheet with live formulas), `utf-8-sig` `.csv`, and `delivery_report.md`.
- `purge` command that overwrites data files before deleting them.

[Unreleased]: https://github.com/PabloConde03/fiverr-data-cleaner/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/PabloConde03/fiverr-data-cleaner/releases/tag/v1.0.0
