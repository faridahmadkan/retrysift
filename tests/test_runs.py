# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

import json
import os
import subprocess

import pytest
from conftest import CLI, PYTHON, report, request, run
from test_proxy import REPLY

from retrysift import store


def start(*args):
    return run("start", *args).stdout.decode().strip()


def test_multiple_live_servers_and_atomic_finish(db):
    rid = start(
        "--task",
        "smoke",
        "--case",
        "task1",
        "--prompt",
        "v1",
        "--model",
        "example",
        "--setup",
        "test",
    )
    assert len(rid) == 32
    procs = []
    try:
        for i, server in enumerate(("docs", "files")):
            opts = ["--run", rid] if not i else []
            proc = subprocess.Popen(
                [CLI, "proxy", "--server", server, *opts, "--", PYTHON, "-u", "-c", REPLY],
                env={**os.environ, "RETRYSIFT_RUN_ID": rid if i else "unknown"},
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            procs.append(proc)
            proc.stdin.write(request(i))
            proc.stdin.flush()
            assert json.loads(proc.stdout.readline())["id"] == i
        assert run("finish", rid, "--outcome", "failed", check=False).returncode == 2
        u = report("show", rid[:12])["unit"]
        assert {c["server"] for c in u["connections"]} == {"docs", "files"} and u[
            "coverage"
        ] == "open"
    finally:
        for p in procs:
            assert p.communicate(timeout=6) == (b"", b"")
    run("finish", rid, "--outcome", "failed")
    assert run("finish", rid, "--outcome", "success", check=False).returncode == 2
    (task,) = report("list", "--failed-only")["items"]
    assert (
        task["call_count"] == 2 and task["outcome"] == "failed" and task["coverage"] == "complete"
    )
    assert report("list", "--with-errors")["items"] == []
    assert b"failed" in run("list").stdout
    assert report("mine")["scopes"][1]["total"] == 0


def test_invalid_and_finished_run_detach(home):
    rid = start()
    run("finish", rid, "--outcome", "unknown")
    for bad in (rid, "nonexistent"):
        p = run("proxy", "--run", bad, "--", PYTHON, "-c", REPLY, data=request())
        assert json.loads(p.stdout)["id"] == 0 and b"standalone" in p.stderr
    scopes = report("mine")["scopes"]
    assert scopes[0]["excluded"]["unobserved"] == 1 and scopes[1]["total"] == 2
    assert len(report("list", "--last", "2")["items"]) == 2


def test_empty_and_open_exclusions(db):
    assert report("list")["items"] == []
    assert b"No matching" in run("list").stdout
    ids = [start("--case", "repeat") for _ in range(2)]
    assert ids[0] != ids[1]
    assert report("mine")["scopes"][0]["excluded"]["open"] == 2


def test_schema_foreign_keys_prefixes_and_filters(db):
    assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert db.execute("PRAGMA user_version").fetchone()[0] == 1
    for i in ("abc1", "abc2"):
        store.start(db, run_id=i)
    with pytest.raises(store.UsageError, match="Ambiguous"):
        store.resolve(db, "abc")
    assert run("show", "abc", check=False).returncode == 2
    assert run("show", "%", check=False).returncode == 2
    assert run("list", "--with-errors", "--failed-only", check=False).returncode == 2
    assert run("mine", "--last", "0", check=False).returncode == 2
    assert run("proxy", "python", check=False).returncode == 2


def test_distinct_failure_filters_and_omissions(db):
    store.register(db, "c", None, "tools", "metadata", 1)
    store.request(db, "c", 1, "a", "run_tests", 1, 1, None)
    store.response(db, "c", 1, 2, 2, "rpc_error", "InvalidParams")
    store.close_connection(db, "c", 3, 0, True)
    assert report("list", "--failed-only")["items"] == []
    assert report("list", "--with-errors")["items"][0]["id"] == "c"
    assert b"summaries omitted" in run("show", "c").stdout


def test_cli_errors_do_not_echo_inputs():
    p = run("start", "--case", "/private/SECRET_CANARY", check=False)
    assert p.returncode == 2 and b"CANARY" not in p.stderr


def test_escape_controls_and_narrow_terminal(db):
    store.start(db, task="injected\x1b[31m\r\ntext", run_id="x")
    p = run("show", "x", env={**os.environ, "COLUMNS": "32", "NO_COLOR": "1"})
    assert b"\x1b" not in p.stdout and b"\\u001b" in p.stdout
    assert max(len(s) for s in p.stdout.decode().splitlines()) <= 32


def test_foreign_schema_is_rejected(db):
    db.execute("PRAGMA user_version=999")
    p = run("list", check=False)
    assert p.returncode == 2 and b"Unsupported" in p.stderr


def test_concurrent_first_open(home):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    workers = 6
    gate = threading.Barrier(workers, timeout=5)

    def register_one(_):
        gate.wait()
        with store.connect() as db:
            return store.start(db)

    with ThreadPoolExecutor(workers) as pool:
        ids = list(pool.map(register_one, range(workers)))
    with store.connect() as db:
        assert {r[0] for r in db.execute("SELECT id FROM runs")} == set(ids)


@pytest.mark.skipif(os.name != "posix", reason="POSIX directory permissions")
def test_insecure_directory_is_not_modified(home):
    home.mkdir(mode=0o755)
    home.chmod(0o755)
    p = run("list", check=False)
    assert p.returncode == 2 and b"0700" in p.stderr
    assert home.stat().st_mode & 0o777 == 0o755 and not (home / "runs.db").exists()


@pytest.mark.skipif(os.name != "posix", reason="POSIX symlink checks")
def test_untrusted_database_symlink_rejected(home, tmp_path):
    home.mkdir(mode=0o700)
    other = tmp_path / "other"
    other.write_bytes(b"ordinary file")
    (home / "runs.db").symlink_to(other)
    assert run("list", check=False).returncode == 2
    assert other.read_bytes() == b"ordinary file"
