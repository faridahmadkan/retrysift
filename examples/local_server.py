# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

"""A real stdio MCP server with disposable state. Requires the optional MCP SDK."""

from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import types
from mcp.server.fastmcp import FastMCP

server = FastMCP("notes", log_level="WARNING")
sandbox = TemporaryDirectory()
note = Path(sandbox.name) / "note.txt"


@server.tool()
def read_note() -> types.CallToolResult:
    """Read the one example note."""
    try:
        text = note.read_text(encoding="utf-8")
    except FileNotFoundError:
        return types.CallToolResult(
            isError=True,
            content=[types.TextContent(type="text", text="FileNotFoundError: No example note yet")],
        )
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)])


@server.tool()
def create_note() -> str:
    """Create the disposable example note."""
    note.write_text("example", encoding="utf-8")
    return "created"


if __name__ == "__main__":
    server.run(transport="stdio")
