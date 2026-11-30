<div align="center">

# 🧹 fiverr-data-cleaner

**A safe, reproducible command-line tool for cleaning messy Excel and CSV files with pandas, without losing a single leading zero.**

[![CI](https://github.com/PabloConde03/fiverr-data-cleaner/actions/workflows/ci.yml/badge.svg)](https://github.com/PabloConde03/fiverr-data-cleaner/actions/workflows/ci.yml)
[![Python 3.10–3.13](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![pandas](https://img.shields.io/badge/pandas-2.x-150458?logo=pandas&logoColor=white)](https://pandas.pydata.org/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

[Quick start](#quick-start) · [Recipes](#recipes) · [All options](#run-options) · [Privacy](#privacy) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md)

</div>

Drop raw spreadsheets into a folder, run one command, and get back a formatted `.xlsx`, an Excel-friendly `.csv`, and a Markdown report of every change. The original files are **never modified**.

## See it in action

Two contact exports from different systems: one UTF-8 with commas, one **cp1252 with semicolons**, and both full of inconsistent names, phones, dates and amounts ([`examples/`](examples/)):

```text
Customer ID,Full Name,Email,Phone,Signup Date,Lifetime Value
00101,jane DOE,Jane.Doe@Example.com ,(415) 555-0101,03/04/2024,"$1,250.00"
00102,"Smith, John",john.smith@example.org,415.555.0102,2024-02-29,$89.90
00103,Dr. Maria de la Cruz,mailto:maria.cruz@example.net,+1 415 555 0103 ext 12,"March 7, 2024",(15.00)

Customer ID;full name;EMAIL;Phone;Signup Date;Lifetime Value
00105;Peter O'NEIL;peter.oneil@example.com;001 415 555 0105;12/31/2023;€ 1.234,50
```

```console
$ python main.py run --order demo --merge --clean-emails Email --dedup-col Email \
    --split-name "Full Name" --fix-phones Phone --phone-country 1 \
    --fix-dates "Signup Date" --fix-currency "Lifetime Value" --summary
  Loaded contacts_export_a.csv: 5 rows x 6 cols (encoding=utf-8, separator=',')
  Loaded contacts_export_b.csv: 4 rows x 6 cols (encoding=cp1252, separator=';')

  master_cleaned: 9 -> 6 rows (2 duplicates, 1 empty rows removed)
```

The result is `master_cleaned.xlsx` plus `.csv`, with a *Summary* sheet and a `delivery_report.md` that logs every change:

| Customer ID | First Name | Last Name | Email | Email Status | Phone | Signup Date | Lifetime Value | Currency |
|---|---|---|---|---|---|---|---|---|
| `00101` | Jane | Doe | `jane.doe@example.com` | valid | `+14155550101` | `2024-03-04` | `1250.00` | `$` |
| `00102` | John | Smith | `john.smith@example.org` | valid | `+14155550102` | `2024-02-29` | `89.90` | `$` |
| `00103` | Maria | de la Cruz | `maria.cruz@example.net` | valid | `+14155550103 ext. 12` | `2024-03-07` | `-15.00` | |
| `00104` | Ana | Lopez | `ana.lopez@example` | **invalid** | `+14155550104` | `2023-03-15` | `300.00` | `USD` |
| `00105` | Peter | O'Neil | `peter.oneil@example.com` | valid | `+14155550105` | `2023-12-31` | `1234.50` | `EUR` |
| `00106` | José | Peña | `jose.pena@example.com` | valid | `+14155550106` | `2024-01-15` | `99.00` | `EUR` |

The leading zeros survive, accents decode correctly, and the duplicate `jane.doe@example.com` from the second file is removed even though it was written in different case.

## Why

Opening a CSV in Excel, or loading it with pandas defaults, quietly damages data:

- `00123` becomes `123`, and ZIP codes and product codes lose their leading zeros.
- Phone numbers and 16+ digit IDs turn into floats or `1.23457E+15`.
- `NA`, `null` or `N/A` become empty cells.
- Files saved as `cp1252` or `latin-1` show `Ã±` instead of `ñ`, and the `€` sign breaks.

`fiverr-data-cleaner` reads **every cell as text**, detects the encoding and delimiter on its own, and only writes a value to Excel as a number when it can round-trip exactly. Every run is repeatable, and every change is logged.

## Features

- **Lossless loading** of `.csv`, `.tsv`, `.xlsx` and `.xls`, with automatic encoding detection (`utf-8`, `utf-8-sig`, `cp1252`, `latin-1`) and delimiter detection (`,` `;` tab `|`).
- **Base cleaning on every run:** headers trimmed and made unique; invisible characters, control characters and repeated spaces removed; empty rows, empty columns and exact duplicates dropped.
- **Optional transformations**, enabled one flag at a time:
  - merge several exports into one master table, matching columns by name
  - deduplicate by a key column (email, ID…)
  - fix capitalization while keeping acronyms (`LLC`, `USA`) and names like `McDonald` and `iPhone`
  - proper-case person names (`MARIA DE LA CRUZ` → `Maria de la Cruz`, `jane o'neil` → `Jane O'Neil`)
  - split full names into first and last name
  - split addresses into Street / City / State / Postal Code / Country
  - normalize phone numbers to E.164 (`+14155550123`), keeping extensions
  - convert money strings (`€ 1.234,50`, `$1,000`, `(15.00)`) to numbers and put the currency in its own column
  - standardize dates to `YYYY-MM-DD`
  - lower-case and validate emails, then flag or drop the invalid ones
- **Professional Excel output:** styled header, autofilter, frozen first row, auto-fit widths, an optional *Summary* sheet with live formulas, and protection against formula injection.
- **Per-job workspaces:** each job gets its own folder, so raw input, output and report stay together.
- **Privacy tools:** job data is git-ignored by default, and the `purge` command overwrites the files before deleting them.

## Quick start

Requires **Python 3.10+**.

```bash
git clone https://github.com/PabloConde03/fiverr-data-cleaner.git
cd fiverr-data-cleaner
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

The tool works on **orders**, which are self-contained job folders under `orders/`.

```bash
# 1. Create a job folder -> orders/2026-11-28_acme-newsletter/{01_raw,02_cleaned}
python main.py new --client "Acme Newsletter"

# 2. Copy your raw files into orders/2026-11-28_acme-newsletter/01_raw/

# 3. Clean them (any unique part of the folder name works)
python main.py run --order acme-newsletter --clean-emails Email --dedup-col Email

# 4. Pick up the results from 02_cleaned/ and read delivery_report.md

# 5. When you are done, securely delete the data files
python main.py purge --order acme-newsletter
```

`python main.py list` shows every job, how many raw files it has, and whether it has been cleaned.

## Recipes

All column names below are examples. Column matching ignores case and surrounding spaces, and if a column doesn't exist in any file the command stops and lists the columns it found.

### Deduplicate an email list

```bash
python main.py run --order mailing-list --clean-emails Email --invalid-emails drop --dedup-col Email
```

This lower-cases and trims the emails, strips `mailto:`, drops rows with invalid addresses and keeps the first row for each email. Use `--invalid-emails flag` (the default) to keep every row and get an `Email Status` column (`valid` / `invalid` / `empty`) instead.

### Merge several exports into one table

```bash
python main.py run --order crm-exports --merge --dedup-col "Customer ID"
```

This stacks every file in `01_raw/` into `master_cleaned.xlsx`. Columns are matched by name, case-insensitively. When a file is missing a column, its rows are left empty there and the report says so.

### Normalize phones, addresses and amounts

```bash
python main.py run --order store-orders \
  --fix-phones Phone --phone-country 1 \
  --split-address "Shipping Address" \
  --fix-currency Price Total \
  --fix-dates "Order Date" --date-order mdy \
  --fix-names "Full Name" --split-name "Full Name" --fix-case City
```

| Before | After |
|---|---|
| `(415) 555-0123 ext 4` | `+14155550123 ext. 4` |
| `742 Evergreen Terrace, Apt 2, Springfield, IL 62704, USA` | Street `742 Evergreen Terrace, Apt 2` · City `Springfield` · State `IL` · Postal Code `62704` · Country `USA` |
| `€ 1.234,50` | `1234.50` (+ `Price Currency` = `EUR`) |
| `March 4, 2024` / `03/04/24` | `2024-03-04` |
| `dr. JANE o'neil` | Full Name `Dr. Jane O'Neil` · First Name `Jane` · Last Name `O'Neil` |
| `MARIA DE LA CRUZ` | `Maria de la Cruz` |

### Report-ready workbook with a Summary sheet

```bash
python main.py run --order q3-sales --fix-currency Revenue --summary
```

This adds a *Summary* sheet with live Excel formulas: filled and empty counts for every column, plus `SUM`, `AVERAGE`, `MIN` and `MAX` for numeric columns. Money columns use the `#,##0.00` format.

## `run` options

| Flag | Description |
|---|---|
| `--order NAME` | **Required.** Job folder under `orders/`. Any unique part of the name works. |
| `--merge` | Merge every raw file into a single `master_cleaned` output. Columns are matched by name, case-insensitively, and missing columns are left empty and reported. |
| `--dedup-col COL` | Also remove duplicates by this column, keeping the first row. Case and spaces are ignored. Rows with an empty key are never removed. |
| `--package {basic,standard,premium}` | Warn when a job exceeds the configured file/row limits. The data is never changed. Defaults: `basic` = 1 file / 1,000 rows, `standard` = 3 files / 10,000 rows, `premium` = any number of files / 50,000 rows. Edit `PACKAGE_LIMITS` in `main.py` to change them. |
| `--fix-case COL [COL…]` | Fix inconsistent capitalization in these columns (cities, companies, products…). For person names, use `--fix-names`. |
| `--fix-names COL [COL…]` | Proper-name capitalization for person-name columns: `jane DOE` → `Jane Doe`, `MARIA DE LA CRUZ` → `Maria de la Cruz`, `ludwig VAN beethoven` → `Ludwig van Beethoven`, `john smith iii` → `John Smith III`. Keeps `O'Neil`, `McDonald`, hyphenated names and `Last, First` order. Names already cased by hand (`DeShawn`) are left alone. Can be combined with `--fix-case` on other columns in the same run. |
| `--case {title,upper,lower,sentence}` | Style for `--fix-case` (default `title`). Title case always upper-cases known acronyms (`LLC`, `USA`). In cells that are already partly cased by hand it also keeps short all-caps words (`Contact IBM Today`) and mixed case (`iPhone`). Cells typed only in lower case and ALL CAPS (`jane DOE`) are fully title-cased (`Jane Doe`). |
| `--split-name COL` | Add `First Name` and `Last Name` next to the column. Handles `Last, First`, strips honorifics (`Mr.`, `Dr.`, `Sra.`), and keeps `O'Neil`, `McDonald` and `de la Cruz`. |
| `--split-address COL` | Add `Street`, `City`, `State`, `Postal Code` and `Country` from comma-separated addresses. Recognizes US, UK, Canadian, Spanish, Portuguese and Dutch postal codes, plus 4-digit formats, and unit details such as `Apt 4B` or `3º B`. Addresses without commas are copied to `Street` for manual review. |
| `--fix-phones COL [COL…]` | Convert phone numbers to E.164 (`+34600111222`), keeping extensions (`ext. 12`). Numbers without a country code stay as digits only unless you pass `--phone-country`. |
| `--phone-country CODE` | Calling code for numbers that have none, e.g. `1` (US/Canada), `34` (Spain) or `44` (UK). The national trunk `0` is removed, except for Italy. |
| `--fix-currency COL [COL…]` | Convert amounts such as `€ 1.234,50`, `$1,000`, `(15.00)` or `USD 3` into numbers with 2 decimals. Detected currencies go to `<COL> Currency`. Excel stores the values as numbers formatted `#,##0.00`. |
| `--decimal {auto,dot,comma}` | Decimal separator for `--fix-currency` (default `auto`). In `auto` mode, `1,234` and `1.234` are read as thousands. |
| `--summary` | Add a *Summary* sheet with live formulas to the `.xlsx`. |
| `--fix-dates COL [COL…]` | Standardize dates to `YYYY-MM-DD`. Accepts `03/04/24`, `2024.3.4`, `March 4, 2024`, `4 de marzo de 2024`, Excel serial numbers and more. Values that aren't dates are kept unchanged and listed in the report. |
| `--date-order {mdy,dmy}` | How to read ambiguous dates such as `03/04/2024` (default `mdy`, US style). The report counts how many dates were ambiguous. |
| `--clean-emails COL [COL…]` | Lower-case and trim emails, strip `mailto:`, and validate them. |
| `--invalid-emails {flag,drop}` | `flag` (default) adds a `<COL> Status` column. `drop` removes rows with an invalid email, and rows with an empty email are kept. |
| `--email-strict` | Validate emails with `email-validator` (syntax, special-use domains such as `.test` and `.local`, TLD of 2+ characters; no DNS lookups) instead of the default regex. Use with `--clean-emails`. Outputs can differ from runs without it. |

Processing order: base cleaning → merge → emails → case → name case → name split → addresses → phones → dates → currency → exact duplicates → key duplicates. Duplicates are removed **after** normalization, so `Jane@Example.com ` and `jane@example.com` count as the same address.

Other commands:

| Command | Description |
|---|---|
| `new --client NAME` | Create `orders/<YYYY-MM-DD>_<slug>/` with `01_raw/`, `02_cleaned/` and a report placeholder. |
| `list` | List jobs with their raw file count and status (`pending` / `cleaned`). |
| `purge --order NAME [--all] [-y]` | Overwrite with zeros, then delete, every file in `01_raw/` and `02_cleaned/`. `--all` also removes the report and the folder. `-y` skips the confirmation prompt. |

## Output

Each run writes to `02_cleaned/` and replaces the outputs of any earlier run:

- **`<file>_cleaned.xlsx`**: bold colored header, autofilter, frozen first row and auto-fit column widths. Plain numbers that round-trip exactly are stored as numbers. Leading zeros, IDs longer than 15 digits and `+` phone numbers stay as text. Cells starting with `=` are always stored as text, never as formulas. With `--merge` the file is named `master_cleaned.xlsx`.
- **`<file>_cleaned.csv`**: UTF-8 with BOM (`utf-8-sig`), so Excel on Windows shows accents correctly. If the data exceeds Excel's sheet limits (1,048,576 rows), you only get the CSV, and the report says so.
- **`delivery_report.md`**, in the job folder: the options used, before/after row counts, duplicates and empty rows removed, every transformation with its counts, warnings (for example, a workbook with several sheets, where only the first sheet is processed), and a ready-to-paste plain-English summary for whoever receives the files.

## Privacy

The tool is built for files that contain personal data:

- **Nothing leaves your machine.** No network calls, no telemetry.
- **Job data is never committed.** `.gitignore` excludes `orders/*`, except the empty `orders/_template_order/`.
- **Raw files are read-only.** Nothing in `01_raw/` is ever written to.
- **`purge`** overwrites each data file with zeros before deleting it. By default it keeps `delivery_report.md` as a record, which contains counts but no rows.

> ⚠️ **SSD / journaling filesystems:** on SSDs (wear leveling) and on journaling or copy-on-write filesystems, overwriting a file can't guarantee the old blocks are gone. Use full-disk encryption (BitLocker, FileVault, LUKS) as well.

## Project structure

```
main.py                 CLI: new, list, run, purge
core/loader.py          encoding/delimiter detection, lossless text-only loading
core/cleaner.py         headers, whitespace, empty rows/columns, duplicates
core/transformer.py     merge, names, addresses, case, phones, dates, currency, emails
core/exporter.py        formatted .xlsx (+ Summary sheet), .csv, delivery_report.md
orders/_template_order/ skeleton copied by `new`; real job folders are git-ignored
examples/               synthetic messy CSV files to try the tool on
tests/                  pytest suite (unit tests + end-to-end new → run → purge)
.github/                CI workflow, Dependabot, issue and PR templates
requirements.txt        pandas, openpyxl, xlrd (only for legacy .xls)
requirements-dev.txt    + pytest and ruff
pyproject.toml          project metadata, pytest and ruff settings
```

## Roadmap

- [x] Test suite (pytest) and GitHub Actions CI on Linux and Windows, Python 3.10–3.13
- [ ] Installable package with a `data-cleaner` console command (`pip install .`)
- [ ] Configurable limits and defaults through a config file instead of editing `main.py`
- [ ] Choose which Excel sheet to process (today only the first sheet is used)
- [ ] `--dry-run` mode that prints the report without writing any output

Ideas and votes are welcome in [Issues](https://github.com/PabloConde03/fiverr-data-cleaner/issues).

## Contributing

Contributions are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md) first. **Never attach real personal data** to issues or pull requests, only synthetic samples. To report a security issue, see [SECURITY.md](SECURITY.md).

```bash
pip install -r requirements-dev.txt
python -m pytest      # unit + end-to-end tests
ruff check .          # lint
```

## License

[MIT](LICENSE) © 2026 Pablo Conde

## Support

If this tool saved you a few hours of spreadsheet pain, starring the repo helps others find it ⭐

**About:** I built this tool for my own data-cleaning work and use it every day on my Fiverr data-cleaning orders. If you'd rather have someone clean your data for you, you can find me there.
