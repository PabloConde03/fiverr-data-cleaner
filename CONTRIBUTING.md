# Contributing

Thanks for taking the time to improve **fiverr-data-cleaner**!

## Ground rules

- **Never share real personal data.** Issues, pull requests, test files and screenshots must use synthetic data only (`jane.doe@example.com`, `+1 415 555 0100`, ...).
- Keep the core promise: raw files are read-only, and values are never silently altered (leading zeros, long IDs, `NA`).
- One topic per pull request.

## Development setup

```bash
git clone https://github.com/PabloConde03/fiverr-data-cleaner.git
cd fiverr-data-cleaner
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1    macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
python main.py -h
python -m pytest
ruff check .
```

## Workflow

1. Open an issue first for anything bigger than a small fix, so we can agree on the approach.
2. Create a branch from `main` with a descriptive prefix:
   - `feat/<short-name>` for new features
   - `fix/<short-name>` for bug fixes
   - `docs/<short-name>` for documentation
   - `chore/<short-name>` for tooling and maintenance
3. Write clear commit messages in the imperative mood ("Add --dry-run flag", not "added stuff").
4. Add or update tests in `tests/` and make sure `python -m pytest` and `ruff check .` pass. CI runs both on Linux and Windows with Python 3.10–3.13.
5. Try the change by hand on the files in `examples/` (see [examples/README.md](examples/README.md)) and read the output and `delivery_report.md`.
6. Update `README.md` and `CHANGELOG.md` if behavior or flags change.
7. Open a pull request. The template asks what changed, why, and how you tested it.

## Code style

- Python 3.10+, type hints, and small pure functions in `core/` that return new DataFrames.
- New transformations return `(df, summary)`, so the delivery report can explain what happened.
- Follow PEP 8. Lint rules and the 120-character line length live in `pyproject.toml` (`ruff check .`).

## Reporting bugs and requesting features

Use the issue templates. For bugs, include the exact command, the console output, and a minimal **synthetic** file that reproduces the problem.

Everyone taking part is expected to follow the [Code of Conduct](CODE_OF_CONDUCT.md). Report security issues privately, as described in [SECURITY.md](SECURITY.md).

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
