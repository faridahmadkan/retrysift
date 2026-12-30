# Validation record for 0.1.0

## Automated checks

Local checks ran on Linux x86-64. The default suite, including subprocess tests against the installed executable, passed on Python 3.11, 3.12 and 3.15. The optional BGE check ran on Python 3.12. The full offline run with weights had **83 passes**. The [release CI run](https://github.com/faridahmadkan/retrysift/actions/runs/52666307297) passed on Linux, macOS and Windows with Python 3.11 and 3.15. CI excludes the real-model test, and Windows skips four POSIX-specific tests.

The tests cover byte preservation in both directions, typed IDs, fragmentation, reversed replies, cancellation, lost observations, sensitive markers in database and sidecar bytes, stalled storage, early exits, interruption, concurrent registration, paired exclusions and changed fixture input. They also verify that the README demo comes from the installed executable.

The original SDK check used `mcp==1.29.0` with protocol 2025-11-25. In two separate sessions the client initialized the server, listed `read_note` and `create_note`, and attempted a read. The first run ended with a missing file. In the second, the client created the disposable note and a retry returned the expected content. The scripted harness declared one failure and one success.

The updated example on `main` was tested offline against the 0.1.0 wheel with MCP SDK versions 1.29.0, 1.30.0 and 2.4.1. Each used protocol 2025-11-25 and produced the expected outcomes without warnings. The two Linux CI jobs exercise the installed wheel with SDK 1.30.0 on Python 3.11 and SDK 2.4.1 on Python 3.15.

### Reproducing offline checks

On Linux with libseccomp installed, the test helper denies creation of IPv4 and IPv6 sockets in the launched process and descendants, verifies denial before launching the command, and leaves local IPC available. Use a clean test environment without inherited network handles. It is a validation aid and is never enabled by RetrySift in normal use.

```sh
python scripts/deny_network.py python -m pytest -q -m "not real_model"
python scripts/deny_network.py python examples/sdk_check.py
python scripts/deny_network.py python -m pytest -q -m real_model
python scripts/deny_network.py python scripts/evaluate_semantic.py "$RETRYSIFT_MODEL_DIR"
```

Install the example SDK separately. For the last two commands, prepare the [local model](semantic.md) first. On systems without libseccomp, omit the wrapper or use an isolated test environment.

## Synthetic experiment

The bundled fixture contains 24 runs, 12 pairs and 50 calls. Tool evidence includes four possible loops and 22 retries. The paired task failure counts are 5/12 and 2/12. Four tasks improved, one regressed and seven were unchanged. The second strategy recorded two additional retries. B12 demonstrates why the task outcome must come from a separate evaluator. These are fixture checks, not a measured effect on a deployed agent.

## Local latency

One run on Linux 6.18.64 x86-64, glibc 2.41, CPython 3.12.16, SQLite 3.55.0. The script times one request and matching reply at a time over local pipes, after an initial ping. It excludes process startup, request construction, response parsing and shutdown. The child parses each request and immediately returns an empty success. The p95 is the nearest-rank percentile.

```sh
python scripts/deny_network.py python scripts/benchmark.py --calls 1000
```

| Path | Replies | Median µs | p95 µs | Recorded successes | Dropped chunks | Coverage |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Direct | 1,000 | 28.3 | 93.2 | n/a | n/a | n/a |
| Proxy | 1,000 | 159.2 | 830.1 | 1,000 | 0 | Complete |
| Proxy with a held SQLite write lock | 1,000 | 83.2 | 727.5 | 64 | 1,880 | Incomplete |

The locked trial held an independent write transaction throughout the timed calls. It delivered every reply but discarded most observations. It did less recording work. Chunks are reads of bounded size, so one dropped chunk can include parts of several messages. Scheduling, batching, filesystem and hardware affect these measurements. This single run gives no throughput guarantee.

## Semantic holdout

The fixed 0.86 threshold was set before running the labeled evaluation. The test set has 21 phrases across nine labels for one tool on one server, including duplicates and confusing pairs such as connection refusal versus connection reset. Pairwise precision is the fraction of predicted matches that share a label. Recall is the fraction of same-label pairs recovered. There are 15 positive pairs among 210 total pairs.

| Method | True positives | False positives | False negatives | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Exact summary | 2 | 0 | 13 | 1.000 | 0.133 |
| Local BGE | 12 | 0 | 3 | 1.000 | 0.800 |

No exact match was lost in this set. BGE missed both pairings of “disk is full” with “no space on disk” and the pairing of “rate limit exceeded” with “too many requests”. This small English fixture cannot establish field accuracy. Neither score measures whether a task succeeded.

## Open validation

No authorized production traces were supplied. The most frequent action and any suggested experiment still need review against at least ten affected real runs. Use the evidence references, record disagreements and keep raw traces outside the project. No public package upload or remote workflow run is part of these checks.
