# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

import json
import os
import signal
import subprocess
import time

import pytest
from conftest import CLI, PYTHON, frame, request, result, run

from retrysift import recorder

ECHO = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"
REPLY = """import sys, json
for line in sys.stdin.buffer:
 m=json.loads(line)
 if m.get("method")=="tools/call":
    print(json.dumps(dict(jsonrpc="2.0",id=m["id"],result=dict(content=[]))),flush=True)
"""


def test_installed_round_trip(tmp_path, db):
    received = tmp_path / "received"
    replies = tmp_path / "replies"
    host = (
        b'  {"jsonrpc":"2.0", "id":1, "method":"initialize"}  \r\n'
        + frame(method="notifications/initialized")
        + request("call", "lookup", {"q": "Kabul کابل 🦋"})
        + frame(id=2, method="shutdown")
    )
    server = (
        b' {"jsonrpc":"2.0", "id":1, "result":{}}\r\n'
        + result("call", "no TimeoutError, all fine 🦋")
        + frame(id=2, result={})
    )
    replies.write_bytes(server)
    mock = """import sys
from pathlib import Path
raw=sys.stdin.buffer.read()
Path(sys.argv[1]).write_bytes(raw)
assert sys.argv[3:] == ['--json', 'with spaces', '$HOME']
print('child diagnostic',file=sys.stderr)
for b in Path(sys.argv[2]).read_bytes():
 sys.stdout.buffer.write(bytes([b]))
 sys.stdout.buffer.flush()
"""
    p = run(
        "proxy",
        "--server",
        "sample",
        "--",
        PYTHON,
        "-u",
        "-c",
        mock,
        received,
        replies,
        "--json",
        "with spaces",
        "$HOME",
        data=host,
    )
    assert p.stdout == server and received.read_bytes() == host
    assert p.stderr.strip() == b"child diagnostic"
    (conn,) = db.execute("SELECT * FROM connections").fetchall()
    assert conn["ended_ns"] >= conn["started_ns"] and conn["complete"] == 1
    assert conn["run_id"] is None and conn["child_status"] == 0 and conn["server"] == "sample"
    (call,) = db.execute("SELECT * FROM calls").fetchall()
    assert (call["seq"], call["tool"], call["status"]) == (1, "lookup", "success")
    assert call["latency_ns"] >= 0 and call["family"] is None


def test_live_exchange_before_eof(db):
    with subprocess.Popen(
        [CLI, "proxy", "--", PYTHON, "-u", "-c", REPLY],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as proc:
        for i in range(40):
            proc.stdin.write(request(i))
            proc.stdin.flush()
            assert json.loads(proc.stdout.readline())["id"] == i
        assert proc.communicate(timeout=5) == (b"", b"")
    assert db.execute("SELECT count(*) FROM calls WHERE status='success'").fetchone()[0] == 40


@pytest.mark.parametrize("raw", [b"\x00{\x80}\r\n\n\t\x1b[2J", b"x" * (1024 * 1024 + 9) + b"\r\n"])
def test_bad_frames_transparent(raw, db):
    p = run("proxy", "--", PYTHON, "-c", ECHO, data=raw)
    assert p.stdout == raw and p.stderr.count(b"retrysift:") == 1
    assert db.execute("SELECT complete FROM connections").fetchone()[0] == 0


def test_child_failure_and_missing_response(db):
    p = run(
        "proxy",
        "--",
        PYTHON,
        "-c",
        "import sys;sys.stdin.buffer.read();sys.exit(9)",
        data=request(),
        check=False,
    )
    assert p.returncode == 9
    assert tuple(db.execute("SELECT complete,child_status FROM connections").fetchone()) == (0, 9)
    assert db.execute("SELECT status FROM calls").fetchone()[0] == "missing"


def test_spawn_error_private():
    p = run("proxy", "--", "/missing/DO_NOT_LEAK", "arg", check=False)
    assert p.returncode == 127 and b"DO_NOT_LEAK" not in p.stderr


def test_unavailable_store(home):
    home.write_text("not a directory")
    p = run("proxy", "--", PYTHON, "-c", ECHO, data=b"still moving")
    assert (
        p.stdout == b"still moving"
        and b"unavailable" in p.stderr
        and str(home).encode() not in p.stderr
    )


def test_early_child_exit_with_open_stdin():
    p = subprocess.Popen(
        [CLI, "proxy", "--", PYTHON, "-c", "print('goodbye')"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        assert p.wait(timeout=4) == 0
        assert p.stdout.read().strip() == b"goodbye"
    finally:
        p.kill()
        p.communicate(timeout=3)


@pytest.mark.skipif(os.name == "nt", reason="POSIX signal handling")
def test_interrupt_leaves_incomplete(db):
    p = subprocess.Popen(
        [CLI, "proxy", "--", PYTHON, "-u", "-c", "import time;print('ready');time.sleep(30)"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        assert p.stdout.readline().strip() == b"ready"
        p.send_signal(signal.SIGINT)
        p.communicate(timeout=5)
        assert p.returncode == 130
        assert db.execute("SELECT complete FROM connections").fetchone()[0] == 0
    finally:
        p.kill()


def test_short_writes(monkeypatch):
    seen = bytearray()

    def short(fd, buf):
        seen.extend(buf[:3])
        return min(len(buf), 3)

    monkeypatch.setattr(os, "write", short)
    recorder.write_all(8, b"a" * 50 + b"b" * 21)
    assert seen == b"a" * 50 + b"b" * 21


@pytest.mark.parametrize("capacity,expected_drops", [(128, False), (2, True)])
def test_stalled_writer_does_not_block_either_direction(db, tmp_path, capacity, expected_drops):
    marker, release = tmp_path / "stalled", tmp_path / "release"
    code = """import sys, time
from pathlib import Path
from retrysift import cli, recorder, store
recorder.QUEUE_SIZE=int(sys.argv[3])
real=store.request
def delay(*args):
    Path(sys.argv[1]).touch()
    while not Path(sys.argv[2]).exists(): time.sleep(.01)
    real(*args)
store.request=delay
sys.exit(cli.main(sys.argv[4:]))
"""
    p = subprocess.Popen(
        [
            PYTHON,
            "-c",
            code,
            marker,
            release,
            str(capacity),
            "proxy",
            "--",
            PYTHON,
            "-u",
            "-c",
            REPLY,
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        for i in range(10):
            p.stdin.write(request(i))
            p.stdin.flush()
            assert json.loads(p.stdout.readline())["id"] == i
            if i == 0:
                deadline = time.monotonic() + 3
                while not marker.exists() and time.monotonic() < deadline:
                    time.sleep(0.01)
                assert marker.exists()
        assert not release.exists()
    finally:
        release.touch()
        _, err = p.communicate(timeout=6)
    assert p.returncode == 0
    row = db.execute("SELECT * FROM connections").fetchone()
    assert bool(row["complete"]) != expected_drops
    assert (row["dropped_chunks"] > 0) == (row["dropped_bytes"] > 0) == expected_drops
    assert err.count(b"retrysift:") == int(expected_drops)
    if not expected_drops:
        assert db.execute("SELECT count(*) FROM calls").fetchone()[0] == 10


def test_bounded_shutdown_marks_incomplete(db):
    code = """import time,sys
from retrysift import recorder,cli,store
recorder.SHUTDOWN_WAIT=0.25
store.request=lambda *a:time.sleep(30)
sys.exit(cli.main(sys.argv[1:]))
"""
    p = subprocess.run(
        [PYTHON, "-c", code, "proxy", "--", PYTHON, "-c", REPLY],
        capture_output=True,
        timeout=5,
        input=request(),
    )
    assert json.loads(p.stdout)["id"] == 0 and b"timed out" in p.stderr
    assert tuple(db.execute("SELECT complete,ended_ns FROM connections").fetchone()) == (0, None)


@pytest.mark.parametrize("mode", ["metadata", "redacted"])
def test_secret_markers_never_reach_database_or_diagnostics(db, home, mode):
    marker = "CANARY_Unshared_4689"
    secret = f"https://user:{marker}@example.test/path"
    source = {
        "password": marker,
        "inner": [{"Authorization": "Bearer " + marker}],
        "path": "/private/" + marker,
        "url": secret,
        "pem": "-----BEGIN PRIVATE KEY-----" + marker,
    }
    server = frame(
        id=marker,
        result={
            "isError": True,
            "structuredContent": {"password": marker},
            "content": [
                {"type": "text", "text": "TimeoutError: " + secret},
                {"type": "text", "text": marker},
            ],
        },
    )
    script = "import sys; sys.stdin.buffer.read();sys.stdout.buffer.write(" + repr(server) + ")"
    p = run(
        "proxy",
        "--capture",
        mode,
        "--",
        PYTHON,
        "-c",
        script,
        marker,
        env={**os.environ, "EXAMPLE_SECRET": marker},
        data=request(marker, "read_file", source),
    )
    assert p.stdout == server and not p.stderr
    row = db.execute("SELECT * FROM calls").fetchone()
    assert row["family"] == "TimeoutError" and row["response_summary"] is None
    assert (row["request_summary"] is None) == (mode == "metadata")
    assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    files = list(home.glob("runs.db*"))
    assert {"runs.db", "runs.db-wal", "runs.db-shm"} <= {f.name for f in files}
    for f in files:
        assert marker.encode() not in f.read_bytes()
        if os.name == "posix":
            assert not f.stat().st_mode & 0o077
    if os.name == "posix":
        assert not home.stat().st_mode & 0o077


def test_host_closes_output_early(db):
    p = subprocess.Popen(
        [CLI, "proxy", "--", PYTHON, "-u", "-c", "import time;print('ready');time.sleep(30)"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    p.stdout.close()
    try:
        p.wait(timeout=5)
        assert db.execute("SELECT complete FROM connections").fetchone()[0] == 0
    finally:
        p.kill()
        p.stdin.close()
        p.stderr.close()


@pytest.mark.skipif(os.name == "nt", reason="POSIX half-close")
def test_child_closes_input_before_flushing_output(db):
    program = "import os,time;os.close(0);time.sleep(.2);os.write(1,b'final output')"
    p = run("proxy", "--", PYTHON, "-c", program, data=b"x" * 500000)
    assert p.stdout == b"final output"
    assert db.execute("SELECT complete FROM connections").fetchone()[0] == 0
