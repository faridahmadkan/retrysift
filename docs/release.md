# Releasing RetrySift

Tests, package publishing and website deployment start manually. A GitHub release does not publish to PyPI. Run each workflow from the current main branch. The package upload checkbox is off by default.

## Prepare the release

1. Choose a new stable version in the form `X.Y.Z`. Update `pyproject.toml`, the CLI version in `src/retrysift/cli.py`, `CITATION.cff` and `CHANGELOG.md` together.
2. Merge the reviewed changes. Open [Test](https://github.com/faridahmadkan/retrysift/actions/workflows/test.yml), choose **Run workflow** on main and review the results on all platforms.
3. For a rehearsal, open [Publish to PyPI](https://github.com/faridahmadkan/retrysift/actions/workflows/publish.yml). Choose **Run workflow** on main and leave all inputs blank or unchecked. The workflow tests and builds the packages without publishing them.
4. After the checks below, create a [stable GitHub release](https://github.com/faridahmadkan/retrysift/releases/new) with the matching tag `vX.Y.Z` on the reviewed commit. Add the notes and leave the package attachments to the manual publishing step.
5. Open [Publish to PyPI](https://github.com/faridahmadkan/retrysift/actions/workflows/publish.yml) on main. Enter the tag in **Stable GitHub release tag**. For a new release leave the manifest digest blank. Leave **Publish** unchecked to test that tag. When you are ready to publish, check **Publish** and run the workflow. The owner must request the upload. The workflow verifies the release and version, tests the tagged code, then attaches and checks the files before uploading the same packages to PyPI.
6. Verify [PyPI](https://pypi.org/project/retrysift/) and the GitHub release. In a fresh environment run `python -m pip install retrysift==X.Y.Z` and `retrysift demo`.
7. To update the website separately, open [Publish verified downloads](https://github.com/faridahmadkan/retrysift-pages/actions/workflows/pages.yml), choose **Run workflow** on main and enter `X.Y.Z` without the v. Verify the [downloads](https://retrysift.faridahmad.com/releases/) after deployment.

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

To verify an existing stable GitHub release, check its files against the original build and compute the manifest digest with `sha256sum SHA256SUMS`. Run **Publish to PyPI** from main, enter the tag and digest, and leave **Publish** unchecked. To recover missing PyPI files, first confirm that the version is absent, then repeat with **Publish** checked. Recovery uses the existing verified files.
