# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

"""End-to-end SDK exercise with no changes to the user's captures."""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

CLI = shutil.which("retrysift")
if not CLI:
    raise SystemExit("Install retrysift in the active environment first.")


async def attempt(directory: str, rid: str, recover: bool) -> bool:
    params = StdioServerParameters(
        command=CLI,
        args=[
            "proxy",
            "--server",
            "notes",
            "--run",
            rid,
            "--",
            sys.executable,
            str(Path(__file__).with_name("local_server.py").resolve()),
        ],
        env={"RETRYSIFT_HOME": directory},
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        # The SDK changed Python attribute names in v2. The MCP wire names are stable.
        async def call(name: str) -> dict:
            result = await session.call_tool(name, {})
            return result.model_dump(by_alias=True)

        info = (await session.initialize()).model_dump(by_alias=True)
        tools = await session.list_tools()
        names = {tool.name for tool in tools.tools}
        assert names == {"read_note", "create_note"}
        print(f"MCP {info['protocolVersion']} · {', '.join(sorted(names))}")
        error = await call("read_note")
        assert error["isError"]
        if not recover:
            return False
        created = await call("create_note")
        assert not created["isError"]
        retry = await call("read_note")
        return not retry["isError"] and retry["content"][0]["text"] == "example"


async def exercise(directory: str) -> None:
    env = {**os.environ, "RETRYSIFT_HOME": directory}

    def invoke(*args: str) -> str:
        return subprocess.check_output([CLI, *args], env=env, text=True, timeout=10).strip()

    print("Scripted harness · one case · two strategies · no model called")
    for version in ("v1", "v2"):
        rid = invoke(
            "start",
            "--case",
            "notes",
            "--task",
            "read",
            "--prompt",
            version,
            "--model",
            "script",
            "--setup",
            "empty-note",
        )
        ok = await attempt(directory, rid, recover=version == "v2")
        invoke("finish", rid, "--outcome", "success" if ok else "failed")
        shown = json.loads(invoke("show", rid, "--json"))
        assert shown["unit"]["coverage"] == "complete"
        assert shown["episodes"][0]["family"] == "FileNotFoundError"
        if version == "v2":
            assert ok and shown["unit"]["call_count"] == 3
            assert shown["episodes"][0]["state"] == "recovered"
        else:
            assert not ok and shown["episodes"][0]["state"] == "unresolved"
        print(invoke("show", rid))
    print(invoke("mine"))
    result = json.loads(invoke("compare", "v1", "v2", "--json"))["comparison"]
    assert result["matched"] == 1 and result["counts"]["improved"] == 1
    print(invoke("compare", "v1", "v2"))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        asyncio.run(asyncio.wait_for(exercise(tmp), timeout=60))
