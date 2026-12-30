# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

import json
import os
import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest

from retrysift import store

CLI = str(
    Path(sysconfig.get_path("scripts")) / ("retrysift.exe" if os.name == "nt" else "retrysift")
)
PYTHON = sys.executable


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    path = tmp_path / "isolated"
    monkeypatch.setenv("RETRYSIFT_HOME", str(path))
    monkeypatch.delenv("RETRYSIFT_RUN_ID", raising=False)
    monkeypatch.delenv("COLUMNS", raising=False)
    return path


@pytest.fixture
def db(home):
    with store.connect() as database:
        yield database


def run(*args, data=b"", check=True, env=None):
    return subprocess.run(
        [CLI, *args], input=data, capture_output=True, timeout=10, check=check, env=env
    )


def report(*args):
    return json.loads(run(*args, "--json").stdout)


def frame(**kw):
    return json.dumps({"jsonrpc": "2.0", **kw}, ensure_ascii=False).encode() + b"\n"


def request(rid=0, name="read_file", args=None):
    return frame(id=rid, method="tools/call", params={"name": name, "arguments": args or {}})


def result(rid=0, text="done", error=False):
    return frame(id=rid, result={"isError": error, "content": [{"type": "text", "text": text}]})
