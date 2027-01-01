# RetrySift

[![PyPI version](https://img.shields.io/pypi/v/retrysift.svg)](https://pypi.org/project/retrysift/)
[![Tests](https://github.com/faridahmadkan/retrysift/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/faridahmadkan/retrysift/actions/workflows/test.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776ab)](https://github.com/faridahmadkan/retrysift/blob/main/pyproject.toml)
[![Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-196b51)](https://github.com/faridahmadkan/retrysift/blob/main/LICENSE)
[![Featured on DevShelf](https://img.shields.io/badge/Featured%20on-DevShelf-blueviolet?style=flat-square&logo=googlechrome&logoColor=white)](https://devshelf.ritualdev.in/)

Find the errors your agent keeps hitting. See which retries work. Measure what changed after a prompt edit.

RetrySift is a local command-line tool for MCP stdio servers. It counts distinct affected tasks, links each pattern to the calls that support it, and keeps a successful tool retry separate from the task's final outcome.

Created and maintained by **[Farid Ahmad Khan](https://faridahmad.com/)** · [Official website](https://retrysift.faridahmad.com/) · [Documentation](https://retrysift.faridahmad.com/docs/) · [Repository](https://github.com/faridahmadkan/retrysift) · [Releases](https://github.com/faridahmadkan/retrysift/releases) · [Report an issue](https://github.com/faridahmadkan/retrysift/issues)

**[Try the interactive demo](https://retrysift.faridahmad.com/#demo)** — no installation required. Select **Trace a retry** to inspect synthetic run B12. The second file write succeeds. The task still fails.

## Try it in two commands

In a Python 3.11+ virtual environment, install RetrySift from [PyPI](https://pypi.org/project/retrysift/) and run the demo.

```sh
python -m pip install retrysift
retrysift demo
```

The default install uses only the Python standard library at runtime. For offline installation, download the wheel and `SHA256SUMS` from [GitHub Releases](https://github.com/faridahmadkan/retrysift/releases). From a source checkout, run `python -m pip install .`.

The bundled synthetic experiment produces the following output.

```text
RetrySift · Synthetic demo · 24 runs · 12 matched tasks

Missing imports stayed unresolved in 6 of 8 affected runs.
10 runs hit a timeout. 10 recovered.

Pattern                              Affected  Recovered  Unresolved
run_tests / ModuleNotFoundError             8          2           6
write_file / FileNotFoundError              4          2           2
fetch_docs / TimeoutError                  10         10           0
4 possible retry loops · 2 runs without observed errors

2/2 import recoveries · edit_file succeeded before the same test passed.
A06 (calls 1–3), B02 (calls 1–3)
Hypothesis to test — Check the module path before editing an import.

Prompt v1 → v2 · 12 matched pairs · Small sample, descriptive
Failed tasks     5/12 → 2/12    -25.00 percentage points
Total retries    10 → 12    +2
4 improved · 1 regressed · 7 unchanged
Inspect the regression with retrysift demo --show B12
```

**Why B12 matters** — The first write failed. The agent created a directory and repeated the same write successfully. The harness still marked the task failed. Counting successful retries alone would hide that regression.

```sh
retrysift demo --show B12
```

The demo uses a temporary database, the same observer and the same analysis functions as real traffic. It leaves your captures alone. See the [50 synthetic calls](https://github.com/faridahmadkan/retrysift/blob/main/examples/sessions_sample.json) and [validation notes](https://github.com/faridahmadkan/retrysift/blob/main/docs/validation.md).

## Use it with a server

Keep the host's existing server command and arguments intact after `--`. Give each server a short, stable, non-sensitive label. For example, wrap a Python server like this.

```sh
retrysift proxy --server docs -- python -m my_docs_server
```

The host sends and receives the original bytes. The child inherits stderr. RetrySift writes diagnostics to stderr and never emits a report on the protocol stream. The proxy runs the command directly, without a shell.

### A complete local example

The [example server](https://github.com/faridahmadkan/retrysift/tree/main/examples) uses the Python MCP SDK. Run these commands from the repository root. The scripted client initializes it, lists tools, reads a missing note, and tests a second strategy that creates the note and retries. A content check supplies the declared task outcome. No language model runs. Both the note and captures live in temporary directories.

```sh
python -m pip install "mcp==1.30.0"
python examples/sdk_check.py
```

The example in RetrySift 0.1.1 also works with `mcp==2.4.1`. The SDK is optional. RetrySift itself needs no extra packages to proxy a server.

For a host that accepts an `mcpServers` configuration, use absolute paths to the two executables in your virtual environment and the example in your checkout. On Windows use the executables under `Scripts`. This configuration records standalone connections in the normal data directory.

```json
{
  "mcpServers": {
    "notes": {
      "command": "/absolute/path/.venv/bin/retrysift",
      "args": [
        "proxy", "--server", "notes", "--",
        "/absolute/path/.venv/bin/python", "/absolute/path/retrysift/examples/local_server.py"
      ]
    }
  }
}
```

Call `read_note`, then `create_note`, then `read_note` again. Close the connection and run `retrysift mine --min-runs 1`. Use the printed `show` command to inspect each attempt. The example deletes the note on server shutdown.

### Record one task across multiple servers

A **connection** is one child process. A **run** is one task explicitly bounded by you or a test harness. Attach a connection only if it starts and stops inside that task. Leave a persistent server unassigned. A standalone connection is never counted as a confirmed task.

In a POSIX shell, create a run and export its ID to the process that launches both proxies.

```sh
export RETRYSIFT_RUN_ID="$(retrysift start --case import-07 --task repair \
  --prompt v1 --model local --setup sandbox-a)"
```

The host should start these two commands as separate stdio servers and pass the variable to both. Alternatively, supply the full ID with `--run` before `--`. Each command requires its own pair of pipes.

```sh
retrysift proxy --server files -- python -m my_file_server
retrysift proxy --server tests -- python -m my_test_server
```

After both proxies exit, run your independent acceptance check. Here the check is the workspace's unit test suite.

```sh
if python -m unittest discover; then outcome=success; else outcome=failed; fi
retrysift finish "$RETRYSIFT_RUN_ID" --outcome "$outcome"
retrysift show "$RETRYSIFT_RUN_ID"
unset RETRYSIFT_RUN_ID
```

Use `--outcome unknown` when no evaluation exists. An invalid or closed run ID generates a warning and records separately. A second finish or a finish while a registered proxy is active is rejected. An interrupted, unclosed connection can leave a run open. Preserve it as incomplete evidence and use a fresh run for a new attempt.

### Compare two prompt versions

Repeat the task once with `--prompt v2`, keeping the same case, model, setup, initial test data and outcome check. Use a different case label for each distinct task. The setup label identifies the tool configuration and evaluation protocol. Use version labels only. Never put prompt text or credentials in labels.

```sh
retrysift list --last 20
retrysift list --failed-only
retrysift list --with-errors
retrysift mine --last 200 --min-runs 2
retrysift compare v1 v2
```

`--failed-only` selects declared task failures. `--with-errors` selects observed protocol or tool failures. Use `retrysift show ID` with a full ID or unambiguous prefix. The reports `list`, `show`, `mine`, `compare` and `demo` accept `--json` and emit schema version 1. Text is uncolored and adapts to terminal width. Diagnostics use stderr.

## How to read the evidence

- **Unresolved** means an observed failure had no later successful, nonoverlapping retry of that exact operation in a complete capture. It says nothing about whether a workaround completed the task.
- **Recovered** requires every episode of that pattern in the run to have a matching success. A changed argument, a different server or an unrelated success cannot close the episode.
- **Unknown** covers missing evidence or ambiguous ordering. Recovery fractions exclude unknowns and display the denominator. A loop flag marks at least three consecutive failed attempts of one operation and can coexist with recovery.
- **Support** counts a run once per pattern. Standalone connections have their own denominator. Results are sorted by unresolved count, then affected count. Singletons are counted separately. Fewer than five affected units is low support.
- **Comparison** uses one eligible run on each side per exact case, model and setup. Missing labels, duplicates, incomplete observations, unknown outcomes and unmatched cases are reported as exclusions. Clean runs count. Paired differences are descriptive. They do not establish causation.

See [counting and storage details](https://github.com/faridahmadkan/retrysift/blob/main/docs/method.md) for ordering, evidence, limits and JSON fields. [Optional semantic grouping](https://github.com/faridahmadkan/retrysift/blob/main/docs/semantic.md) can combine similar, approved error phrases after redacted capture. Exact matching remains available without a model.

## Privacy and limits

The default capture stores short validated tool/server labels, optional task labels, times, outcomes, status, error categories and opaque operation IDs. It omits arguments, raw results, prompts, request IDs, command lines, environment variables and stack traces. Treat all labels as public metadata. Secret detection cannot identify every plausible name.

`--capture redacted` permits a coarse argument-presence indicator and short error phrases from a restricted vocabulary. It drops other content, including nested payloads. A permitted phrase can still be sensitive. Test with synthetic data first. Redaction only affects stored observations. A child can log any content on its own stderr.

All RetrySift runtime commands work offline. There is no telemetry, automatic model download, background service or update check. Child servers and your MCP host control their own network behavior. Installation can use a package index. For an offline install, use a local wheel with `python -m pip install --no-index /path/to/wheel.whl`.

The observer targets UTF-8, newline-delimited JSON-RPC 2.0 over MCP stdio. SDK integration was verified with protocol **2025-11-25**. Other protocol revisions have not been certified. HTTP, batches, built-in agent tools and calls outside the proxy are outside its coverage. It cannot infer prompts, model identity, token usage, root causes or completed tasks from tool traffic.

SQLite uses WAL at `~/.retrysift/runs.db`. Set `RETRYSIFT_HOME` to a dedicated private directory for another workspace. On POSIX the directory must be owner-only, normally mode 0700. Database and sidecar files are owner-only. On Windows restrict access using your account's directory permissions. **There is no encryption at rest.**

To remove the data, stop every proxy and close readers. Check which directory is configured, then remove only `runs.db`, `runs.db-wal`, `runs.db-shm` and `runs.db-journal` if present in that directory. Backups and exported reports require separate handling.

## Development

Read the [contributing guide](https://github.com/faridahmadkan/retrysift/blob/main/CONTRIBUTING.md), [security policy](https://github.com/faridahmadkan/retrysift/blob/main/SECURITY.md) and [release checklist](https://github.com/faridahmadkan/retrysift/blob/main/docs/release.md). See the [changelog](https://github.com/faridahmadkan/retrysift/blob/main/CHANGELOG.md) for release notes.

## License and attribution

Copyright © 2026 [Farid Ahmad Khan](https://faridahmad.com/). RetrySift is distributed under the [Apache License 2.0](https://github.com/faridahmadkan/retrysift/blob/main/LICENSE). See [NOTICE](https://github.com/faridahmadkan/retrysift/blob/main/NOTICE) for attribution and [CITATION.cff](https://github.com/faridahmadkan/retrysift/blob/main/CITATION.cff) for a software citation.
