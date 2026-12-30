# Releasing RetrySift

When the repository owner publishes a stable GitHub release, [Publish to PyPI](https://github.com/faridahmadkan/retrysift/actions/workflows/publish.yml) tests the tagged commit, builds the wheel and source archive, and attaches them to the release with `SHA256SUMS`. It downloads the attachments and compares their contents before submitting the same two packages to [PyPI](https://pypi.org/project/retrysift/).

## Prepare the release

1. Choose a new stable version in the form `X.Y.Z`. Update `pyproject.toml`, the CLI version in `src/retrysift/cli.py`, `CITATION.cff` and `CHANGELOG.md` together.
2. Merge the reviewed changes into `main` and check the test results. For a rehearsal, select **Run workflow** on `main` with the checksum blank and **Recover** unchecked. This runs the checks and saves a temporary Actions artifact without changing GitHub Releases or PyPI.
3. Open [New release](https://github.com/faridahmadkan/retrysift/releases/new). Create the matching tag, such as `v0.1.1` for version `0.1.1`, on the reviewed commit. Write the release notes and leave the package attachments to the workflow.
4. After completing the checks below, choose **Publish release**. This is the public release decision. Ordinary pushes, tag creation alone, drafts and prereleases do not publish to PyPI.
5. Check the workflow results and verify the files on both sites. In a fresh environment, install the new version with `python -m pip install retrysift==X.Y.Z` and run `retrysift demo`.

## Local checks

Run locally in a clean virtual environment from the repository root.

```sh
python -m pip install -e ".[dev]"
python -m ruff check .
python -m ruff format --check .
python -m pytest -q
python scripts/check_release.py
python -m pip install twine
python -m twine check --strict dist/*.whl dist/*.tar.gz
```

The check builds a source archive, builds the wheel from that archive, then installs the wheel without an index or dependencies into a new virtual environment outside the checkout. It checks package consistency, CLI dispatch, synthetic counts, B12, database isolation, a live child, schema version and SQLite integrity. The outputs in `dist/` are the wheel, source distribution and their `SHA256SUMS` manifest. The check compares the packaged license and notices with the repository and verifies the maintainer and website metadata. Build isolation may need the package index unless the build requirements are cached locally.

Before a public release, the maintainer should complete the following checks.

- [ ] Check current GitHub and PyPI name conflicts, project ownership and license notices.
- [ ] Review all changes and inspect both archives for secrets, sample data, bundled files and unexpected dependencies.
- [ ] Run tests on the supported operating systems and Python versions. Review CI results.
- [ ] Reproduce the SDK check, offline model test, semantic evaluation and latency measurements described in [validation](validation.md).
- [ ] Check reported exclusions, paired outcomes, privacy defaults and loss behavior on a disposable installation.
- [ ] If authorized field captures are available, review at least ten affected runs for the top hypothesis. Record confirmed observations and counterexamples without disclosing private traces.
- [ ] Confirm the version, changelog and supported-version notes, then review the packages from the test build.

## Verification and recovery

The trusted publisher is scoped to `faridahmadkan/retrysift`, workflow `publish.yml` and environment `pypi`. Only the publishing job requests an OpenID Connect token. It downloads the checked packages without checking out or running project code. No PyPI password or API token belongs in this repository.

If a job fails, inspect its log and check which files reached each site. For transient failures, rerun only the failed jobs while the original build artifact is available. The workflow preserves existing attachments and stops if their bytes differ. Never move a published tag or replace an existing version to correct a package.

To verify an existing stable GitHub release, review its two files against the original build and compute the manifest digest with `sha256sum SHA256SUMS`. Select **Run workflow**, choose the release tag, enter the digest and leave **Recover** unchecked. To recover a release missing from PyPI, first confirm that the version is absent, then repeat with **Recover** checked. Manual recovery requires the matching release tag and reviewed digest and uses the existing files.
