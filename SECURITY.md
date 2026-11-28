# Security policy

## Supported versions

Only the latest release on `main` receives fixes.

## Reporting a vulnerability

Please **do not open a public issue** for security problems (for example formula/CSV injection in the exported files, or `purge`/order-name handling that could touch files outside `orders/`).

Report them privately through GitHub: **Security → Report a vulnerability** on this repository ([private vulnerability reporting](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)).

Include the version or commit, the exact command, and a minimal **synthetic** file that reproduces the issue. You can expect a first answer within 7 days.

## Scope notes

- The tool runs locally and makes no network requests.
- `purge` overwrites files before deleting them, but on SSDs and journaling or copy-on-write filesystems this can't guarantee the data is unrecoverable. This is documented behavior, not a vulnerability. Use full-disk encryption.
