# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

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
