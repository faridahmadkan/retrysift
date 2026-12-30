# Maintainer checklist

Run locally in a clean virtual environment from the repository root.

```sh
python -m pip install -e ".[dev]"
python -m ruff check .
python -m ruff format --check .
python -m pytest -q
python scripts/check_release.py
```

The check builds a source archive, builds the wheel from that archive, then installs the wheel without an index or dependencies into a new virtual environment outside the checkout. It checks package consistency, CLI dispatch, synthetic counts, B12, database isolation, a live child, schema version and SQLite integrity. The outputs are in `dist/`. Build isolation may need the package index unless the build requirements are cached locally.

Before a public release, the maintainer should complete the following checks.

- [ ] Check current GitHub and PyPI name conflicts, project ownership and license notices.
- [ ] Review all changes and inspect both archives for secrets, sample data, bundled files and unexpected dependencies.
- [ ] Run tests on the supported operating systems and Python versions. Review CI results.
- [ ] Reproduce the SDK check, offline model test, semantic evaluation and latency measurements described in [validation](validation.md).
- [ ] Check reported exclusions, paired outcomes, privacy defaults and loss behavior on a disposable installation.
- [ ] If authorized field captures are available, review at least ten affected runs for the top hypothesis. Record confirmed observations and counterexamples without disclosing private traces.
- [ ] Update the version, changelog and supported-version notes, then rebuild and verify the exact artifacts to be distributed.
- [ ] Have the maintainer approve distribution. This project contains no publishing workflow.
