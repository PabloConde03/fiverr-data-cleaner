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
pip install -r requirements.txt
python main.py -h
```

## Workflow

1. Open an issue first for anything bigger than a small fix, so we can agree on the approach.
2. Create a branch from `main` with a descriptive prefix:
   - `feat/<short-name>` for new features
   - `fix/<short-name>` for bug fixes
   - `docs/<short-name>` for documentation
   - `chore/<short-name>` for tooling and maintenance
3. Write clear commit messages in the imperative mood ("Add --dry-run flag", not "added stuff").
4. Check your change by hand: create a job with `python main.py new`, put a small synthetic file in `01_raw/`, run `python main.py run` with the affected flags, and read the output and `delivery_report.md`. (An automated test suite is on the roadmap. Tests are very welcome.)
5. Update `README.md` and `CHANGELOG.md` if behavior or flags change.
6. Open a pull request that describes what changed and why.

## Code style

- Python 3.10+, type hints, and small pure functions in `core/` that return new DataFrames.
- New transformations return `(df, summary)`, so the delivery report can explain what happened.
- Follow PEP 8. Keep lines readable, roughly 120 characters at most.

## Reporting bugs and requesting features

Use the issue templates. For bugs, include the exact command, the console output, and a minimal **synthetic** file that reproduces the problem.

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
