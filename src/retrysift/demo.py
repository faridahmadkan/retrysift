# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

"""Feed a packaged, synthetic transcript through the actual observer and store."""

from __future__ import annotations

import json
import sqlite3
from importlib import resources

from . import store
from .observer import Chunk, Observer


def sample() -> list[dict]:
    return json.loads(resources.files("retrysift").joinpath("sessions_sample.json").read_bytes())


def populate(db: sqlite3.Connection, rows: list[dict] | None = None) -> None:
    for i, run in enumerate(sample() if rows is None else rows):
        rid = run["id"]
        cid = "conn-" + rid
        now = 1_735_689_600_000_000_000 + i * 10**9
        store.start(
            db,
            case=run["case"],
            model=run["model"],
            setup=run["setup"],
            prompt=run["prompt"],
            run_id=rid,
            now=now,
        )
        store.register(db, cid, rid, run["server"], "metadata", now + 1)
        obs = Observer(db, cid, False)
        tick = 0
        for j, call in enumerate(run["calls"]):
            msg = {"jsonrpc": "2.0", "id": j}
            request = dict(
                msg, method="tools/call", params={"name": call["tool"], "arguments": call["args"]}
            )
            response = dict(msg, result=call["result"])
            for client, event in ((True, request), (False, response)):
                tick += 10_000_000
                obs.feed(Chunk(client, json.dumps(event).encode() + b"\n", now + tick, tick))
        store.close_connection(db, cid, now + tick + 1, 0, obs.finalize())
        store.finish(db, rid, run["outcome"], now=now + tick + 2, source="synthetic")
