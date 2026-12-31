# Changelog

## [0.1.2] · 2026-12-31

- Linked the [official website](https://retrysift.faridahmad.com/) and [documentation](https://retrysift.faridahmad.com/docs/) from PyPI and the README. Updated the software citation to point to the project website. No runtime changes.

## [0.1.1] · 2026-12-30

- Fixed the example server and client for MCP SDK 2.x while keeping compatibility with 1.x. The example resolves the settings warning seen with SDK 1.29.0.
- Added offline integration checks for both SDK generations against the installed wheel. Updated the GitHub Actions used for checkout and Python setup to remove the Node.js 20 warning.
- Automated stable releases. GitHub Actions builds the packages once, checks the GitHub attachments and sends the same files to PyPI through Trusted Publishing.

The default installation still has no runtime dependencies. Existing databases and JSON reports keep schema version 1.

## [0.1.0] · 2026-12-30

First public release of RetrySift for Python 3.11 and later.

- Record MCP stdio tool calls in local SQLite storage with metadata-only capture by default.
- Identify recurring failures, successful retries and possible retry loops. Follow each claim back to the run and call numbers.
- Compare task outcomes across matched cases while tracking retries separately.
- Explore 24 synthetic runs with `retrysift demo`. Inspect the recovered file write and failed task with `retrysift demo --show B12`.
- Optionally group approved redacted error summaries with a local embedding model.

[0.1.2]: https://github.com/faridahmadkan/retrysift/releases/tag/v0.1.2
[0.1.1]: https://github.com/faridahmadkan/retrysift/releases/tag/v0.1.1
[0.1.0]: https://github.com/faridahmadkan/retrysift/releases/tag/v0.1.0
