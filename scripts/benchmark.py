# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

"""Ping a local stdio child. Samples are round trips, excluding startup/teardown."""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

CHILD = """import sys,json
for line in sys.stdin.buffer:
    request=json.loads(line)
    print(json.dumps(dict(jsonrpc="2.0",id=request["id"],result=dict(content=[]))),flush=True)
"""


def trial(mode: str, count: int) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        command = [sys.executable, "-u", "-c", CHILD]
        if mode != "direct":
            command = [
                shutil.which("retrysift") or "retrysift",
                "proxy",
                "--server",
                "local",
                "--",
                *command,
            ]
        env = {**os.environ, "RETRYSIFT_HOME": tmp}
        env.pop("RETRYSIFT_RUN_ID", None)
        samples = []
        with subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env
        ) as child:
            watchdog = threading.Timer(30, child.kill)
            watchdog.start()
            db = None
            try:
                assert child.stdin is not None and child.stdout is not None
                child.stdin.write(b'{"jsonrpc":"2.0","id":0,"method":"ping"}\n')
                child.stdin.flush()
                assert json.loads(child.stdout.readline())["id"] == 0
                if mode != "direct":
                    path = Path(tmp) / "runs.db"
                    deadline = time.monotonic() + 4
                    while not path.exists() and time.monotonic() < deadline:
                        time.sleep(0.005)
                    db = sqlite3.connect(path)
                    while time.monotonic() < deadline:
                        try:
                            if db.execute("SELECT 1 FROM connections").fetchone():
                                break
                        except sqlite3.OperationalError:
                            pass
                        time.sleep(0.005)
                    else:
                        raise RuntimeError("Proxy did not open storage")
                    if mode == "locked":
                        db.execute("BEGIN IMMEDIATE")
                for i in range(1, count + 1):
                    request = (
                        json.dumps(
                            dict(
                                jsonrpc="2.0",
                                id=i,
                                method="tools/call",
                                params=dict(name="ping", arguments={}),
                            )
                        ).encode()
                        + b"\n"
                    )
                    start = time.perf_counter_ns()
                    child.stdin.write(request)
                    child.stdin.flush()
                    response = child.stdout.readline()
                    samples.append((time.perf_counter_ns() - start) / 1000)
                    if json.loads(response)["id"] != i:
                        raise ValueError("Incorrect response")
                if db:
                    db.rollback()
                _, err = child.communicate(timeout=5)
                if child.returncode:
                    raise RuntimeError("Child failed")
                if db:
                    recorded = db.execute(
                        "SELECT count(*) FROM calls WHERE status='success'"
                    ).fetchone()[0]
                    complete, drops = db.execute(
                        "SELECT complete,dropped_chunks FROM connections"
                    ).fetchone()
                    if mode == "proxy" and err:
                        print("Capture warning during benchmark", file=sys.stderr)
                else:
                    recorded = complete = drops = "n/a"
            finally:
                watchdog.cancel()
                if db:
                    db.close()
        med = statistics.median(samples)
        p95 = sorted(samples)[math.ceil(count * 0.95) - 1]
        print(
            f"{mode:8} n={count} median={med:.1f}us p95={p95:.1f}us recorded={recorded} "
            f"dropped_chunks={drops} complete={complete}"
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--calls", type=int, default=1000)
    args = p.parse_args()
    if args.calls < 1:
        p.error("--calls must be positive")
    print(platform.platform(), platform.python_version(), "SQLite", sqlite3.sqlite_version)
    for name in ("direct", "proxy", "locked"):
        trial(name, args.calls)
