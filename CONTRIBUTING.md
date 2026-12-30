# Contributing to RetrySift

The [official repository](https://github.com/faridahmadkan/retrysift) is maintained by [Farid Ahmad Khan](https://faridahmad.com/). Contributions are welcome under the [Apache License 2.0](LICENSE).

From a source checkout, create and activate a Python 3.11+ virtual environment. Then run

```sh
python -m pip install -e ".[dev]"
python -m ruff check .
python -m ruff format --check .
python -m pytest -q
retrysift demo
retrysift demo --show B12
```

The real-model test skips when weights are absent. [Semantic setup](docs/semantic.md) describes the separate environment. Run the installed proxy round trip with

```sh
python -m pytest -q tests/test_proxy.py::test_installed_round_trip
```

## Where changes belong

| Responsibility | Module under `src/retrysift` |
| --- | --- |
| Commands, terminal and JSON views | `cli.py`, `report.py` |
| Transport and observer queue | `recorder.py` |
| JSON-RPC, correlation and persistence boundary | `observer.py`, `privacy.py`, `store.py` |
| Recovery and paired metrics | `mining.py`, `compare.py` |
| Optional local embeddings | `semantic.py` |
| Temporary demo dataset | `demo.py`, `sessions_sample.json` |

Keep the default runtime standard-library only. Keep the two fixture copies identical. Change the input and independent test expectations in the same patch. A change to a count should come with an example showing the affected calls.

Use synthetic reproductions with bounded timeouts. Never attach real captures, database files, host configuration, secrets or raw stderr. For a reproducible issue, include OS, Python and RetrySift versions, sanitized commands, expected behavior and actual behavior. Follow [the security guidance](SECURITY.md) for privacy defects.

Before proposing a release, run `python scripts/check_release.py`. It creates local files only.
