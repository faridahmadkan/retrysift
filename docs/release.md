# Maintainer checklist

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
- [ ] Update the version, changelog and supported-version notes, then rebuild and verify the exact artifacts to be distributed.
- [ ] Have the maintainer approve distribution and publish a GitHub release for the reviewed commit. Attach the two checked distributions and their checksum manifest.


## Publishing the GitHub release files to PyPI

Publication is manual. A push, pull request or new tag cannot start the publishing workflow. The repository owner can verify the release assets without uploading them.

1. Use a reviewed tag in the form `vX.Y.Z`. Keep the original build directory. Run `sha256sum dist/SHA256SUMS` to get the manifest digest from the local build.
2. For the first publication, configure a [pending trusted publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/) under the maintainer’s own PyPI account. Use project `retrysift`, owner `faridahmadkan`, repository `retrysift`, workflow `publish.yml` and environment `pypi`. No PyPI password or API token belongs in this repository.
3. Open [Publish to PyPI](https://github.com/faridahmadkan/retrysift/actions/workflows/publish.yml). Choose **Run workflow**, select the release tag, enter the manifest digest and leave **Publish** unchecked. Review the verification run.
4. To publish, repeat with the same tag and digest and check **Publish**. The workflow submits the exact wheel and source distribution from the GitHub release. It never rebuilds them.
5. Verify the files and SHA-256 values on PyPI. In a new environment install the exact version from PyPI and run `retrysift demo` and `retrysift demo --show B12`.
