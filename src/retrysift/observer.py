# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

"""Passive, bounded JSON-RPC observer. No response bodies or request IDs escape it."""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from dataclasses import dataclass

from . import privacy, store

FRAME_LIMIT = 1024 * 1024
PENDING_LIMIT = 1024


@dataclass(frozen=True, slots=True)
class Chunk:
    client: bool
    data: bytes
    wall: int
    tick: int


def _object(pairs: list[tuple]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _invalid(_: str) -> None:
    raise ValueError


def _id(value: object) -> int | str:
    if type(value) is int or (type(value) is str and len(value) <= 256):
        return value
    raise ValueError


class Observer:
    def __init__(self, db: sqlite3.Connection, cid: str, redacted: bool):
        self.db, self.cid, self.redacted = db, cid, redacted
        self.buffers = [bytearray(), bytearray()]
        self.skipping = [False, False]
        self.key = secrets.token_bytes(32)
        self.pending: dict[int | str, int] = {}
        self.seq = self.bad = 0
        self.disabled = False

    def feed(self, chunk: Chunk) -> None:
        if self.disabled:
            return
        side = int(chunk.client)
        buf = self.buffers[side]
        pos = 0
        while pos < len(chunk.data) and not self.disabled:
            end = chunk.data.find(b"\n", pos)
            part = chunk.data[pos : end if end >= 0 else None]
            if not self.skipping[side]:
                if len(buf) + len(part) > FRAME_LIMIT:
                    self.skipping[side] = True
                    self.bad += 1
                    buf.clear()
                else:
                    buf.extend(part)
            if end < 0:
                break
            if buf.strip() and not self.skipping[side]:
                try:
                    msg = json.loads(
                        buf.decode("utf-8"), object_pairs_hook=_object, parse_constant=_invalid
                    )
                    self.message(chunk, msg)
                except (ValueError, RecursionError, OverflowError):
                    self.bad += 1
            self.skipping[side] = False
            buf.clear()
            pos = end + 1

    def message(self, chunk: Chunk, msg: dict) -> None:
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            raise ValueError
        if "method" in msg:
            if not isinstance(msg["method"], str) or "result" in msg or "error" in msg:
                raise ValueError
            if not chunk.client:
                return
            params = msg.get("params", {})
            if "id" not in msg:
                if msg["method"] == "notifications/cancelled" and isinstance(params, dict):
                    self.finish(chunk, _id(params.get("requestId")), "cancelled")
                return
            rid = _id(msg["id"])
            if rid in self.pending:
                # No way to know which overlapping request a later response refers to.
                self.disabled = True
                self.bad += 1
                return
            if len(self.pending) >= PENDING_LIMIT:
                self.disabled = True
                self.bad += 1
                return
            if msg["method"] != "tools/call":
                # Reserve the ID without persisting unrelated RPCs.
                self.pending[rid] = 0
                return
            if not isinstance(params, dict) or not isinstance(params.get("name"), str):
                raise ValueError
            args = params.get("arguments", {})
            if not isinstance(args, dict):
                raise ValueError
            canonical = json.dumps(
                [params["name"], args], sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode()
            op = hashlib.blake2b(canonical, key=self.key, digest_size=16).hexdigest()
            self.seq += 1
            self.pending[rid] = self.seq
            summary = ("arguments omitted" if args else "no arguments") if self.redacted else None
            store.request(
                self.db,
                self.cid,
                self.seq,
                op,
                privacy.label(params["name"]),
                chunk.wall,
                chunk.tick,
                summary,
            )
        elif ("error" in msg) == ("result" in msg) or "id" not in msg:
            raise ValueError
        elif not chunk.client:
            rid = _id(msg.get("id"))
            if rid not in self.pending:
                return
            if self.pending[rid] == 0:
                del self.pending[rid]
                return
            if "error" in msg:
                if not isinstance(msg["error"], dict):
                    raise ValueError
                code = msg["error"].get("code")
                self.finish(
                    chunk, rid, "cancelled" if code == -32800 else "rpc_error", msg["error"]
                )
            else:
                result = msg["result"]
                if not isinstance(result, dict) or type(result.get("isError", False)) is not bool:
                    raise ValueError
                self.finish(
                    chunk, rid, "tool_error" if result.get("isError") else "success", result
                )

    def finish(self, chunk: Chunk, rid: str | int, status: str, body: dict | None = None) -> None:
        seq = self.pending.pop(rid, None)
        if not seq:
            return
        family = summary = None
        if body is not None and status.endswith("_error"):
            family, summary = privacy.failure_info(body, self.redacted)
        store.response(self.db, self.cid, seq, chunk.wall, chunk.tick, status, family, summary)

    def finalize(self) -> bool:
        self.bad += sum(bool(b.strip()) for b in self.buffers)
        return not (self.bad or self.pending or self.disabled)
