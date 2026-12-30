# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

"""SQLite boundary. Each writer owns its connection, including the observer."""

from __future__ import annotations

import os
import sqlite3
import stat
import time
import uuid
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY, case_id TEXT, prompt TEXT, model TEXT, setup TEXT, task TEXT,
    started_ns INTEGER NOT NULL, ended_ns INTEGER, outcome TEXT, source TEXT
);
CREATE TABLE IF NOT EXISTS connections (
    id TEXT PRIMARY KEY, run_id TEXT REFERENCES runs(id), server TEXT,
    capture TEXT NOT NULL, started_ns INTEGER NOT NULL, ended_ns INTEGER,
    child_status INTEGER, complete INTEGER NOT NULL DEFAULT 0,
    dropped_chunks INTEGER NOT NULL DEFAULT 0, dropped_bytes INTEGER NOT NULL DEFAULT 0,
    bad_frames INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS calls (
    connection_id TEXT REFERENCES connections(id), seq INTEGER NOT NULL,
    operation TEXT NOT NULL, tool TEXT, requested_ns INTEGER NOT NULL,
    responded_ns INTEGER, start_tick INTEGER NOT NULL, end_tick INTEGER,
    latency_ns INTEGER, status TEXT NOT NULL DEFAULT 'missing',
    family TEXT, request_summary TEXT, response_summary TEXT,
    PRIMARY KEY (connection_id,seq)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS by_run ON connections(run_id, started_ns);
CREATE INDEX IF NOT EXISTS by_prompt ON runs(prompt, case_id, model, setup);
CREATE INDEX IF NOT EXISTS recent_runs ON runs(ended_ns DESC);
CREATE INDEX IF NOT EXISTS recent_connections ON connections(ended_ns DESC) WHERE run_id IS NULL;
PRAGMA user_version=1;
COMMIT;
"""


class UsageError(Exception):
    """Fixed public diagnostic, never populated from an exception or user input."""


def home_dir() -> Path:
    custom = os.environ.get("RETRYSIFT_HOME")
    return Path(custom).expanduser() if custom else Path.home() / ".retrysift"


def _private_file(home: Path) -> Path:
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = home / "runs.db"
    if os.name == "posix":
        info = home.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise UsageError("Use a dedicated private RETRYSIFT_HOME directory with mode 0700.")
        for suffix in ("", "-wal", "-shm", "-journal"):
            path = home / ("runs.db" + suffix)
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
                raise UsageError("Unsafe database or sidecar path.")
            if info.st_mode & 0o077:
                path.chmod(0o600)
    os.close(os.open(db, os.O_CREAT | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600))
    return db


@contextmanager
def connect(home: Path | None = None) -> Iterator[sqlite3.Connection]:
    path = _private_file(home if home is not None else home_dir())
    with closing(sqlite3.connect(path, timeout=0.8, isolation_level=None)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        # Competing first opens can race on the transition into WAL mode.
        # SQLite can return SQLITE_BUSY immediately on this lock upgrade.
        deadline = time.monotonic() + 0.8
        while True:
            try:
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version not in (0, 1):
                    raise UsageError("Unsupported database version. Use another RETRYSIFT_HOME.")
                if db.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
                    raise UsageError("This storage location does not support SQLite WAL.")
                if version == 0:
                    db.executescript(SCHEMA)
                break
            except sqlite3.OperationalError as exc:
                if (
                    getattr(exc, "sqlite_errorcode", 0) & 255 != sqlite3.SQLITE_BUSY
                    or time.monotonic() >= deadline
                ):
                    raise
                db.rollback()
                time.sleep(0.01)
        yield db


def start(
    db: sqlite3.Connection,
    *,
    case: str | None = None,
    prompt: str | None = None,
    model: str | None = None,
    setup: str | None = None,
    task: str | None = None,
    run_id: str | None = None,
    now: int | None = None,
) -> str:
    rid = run_id or uuid.uuid4().hex
    db.execute(
        "INSERT INTO runs(id,case_id,prompt,model,setup,task,started_ns) VALUES(?,?,?,?,?,?,?)",
        (rid, case, prompt, model, setup, task, now or time.time_ns()),
    )
    return rid


def resolve(db: sqlite3.Connection, prefix: str, *, runs_only: bool = False) -> str:
    query = "SELECT id FROM runs"
    if not runs_only:
        query += " UNION ALL SELECT id FROM connections"
    rows = db.execute(
        f"SELECT id FROM ({query}) WHERE substr(id,1,length(?))=? LIMIT 2", (prefix, prefix)
    ).fetchall()
    if not rows or not prefix:
        raise UsageError("Unknown ID. Use retrysift list.")
    if len(rows) != 1:
        raise UsageError("Ambiguous ID. Use a longer prefix.")
    return rows[0][0]


def finish(
    db: sqlite3.Connection,
    prefix: str,
    outcome: str,
    *,
    now: int | None = None,
    source: str = "declared",
) -> str:
    with db:
        db.execute("BEGIN IMMEDIATE")
        rid = resolve(db, prefix, runs_only=True)
        if db.execute(
            "SELECT 1 FROM connections WHERE run_id=? AND ended_ns IS NULL", (rid,)
        ).fetchone():
            raise UsageError("Run has an active or unclosed connection. Finish its proxy first.")
        change = db.execute(
            """UPDATE runs SET ended_ns=?, outcome=?, source=?
                               WHERE id=? AND ended_ns IS NULL""",
            (now or time.time_ns(), outcome, source, rid),
        )
        if not change.rowcount:
            raise UsageError("Run is already closed.")
        return rid


def register(
    db: sqlite3.Connection, cid: str, run: str | None, server: str | None, capture: str, now: int
) -> bool:
    with db:
        db.execute("BEGIN IMMEDIATE")
        # Exact IDs prevent later connections from accidentally attaching to a reused prefix.
        linked = run is not None and bool(
            db.execute("SELECT 1 FROM runs WHERE id=? AND ended_ns IS NULL", (run,)).fetchone()
        )
        db.execute(
            """INSERT INTO connections(id,run_id,server,capture,started_ns)
                      VALUES(?,?,?,?,?)""",
            (cid, run if linked else None, server, capture, now),
        )
    return run is None or linked


def close_connection(
    db: sqlite3.Connection,
    cid: str,
    now: int,
    status: int,
    complete: bool,
    dropped: int = 0,
    size: int = 0,
    bad: int = 0,
) -> None:
    db.execute(
        """UPDATE connections SET ended_ns=?,child_status=?,complete=?,
                  dropped_chunks=?,dropped_bytes=?,bad_frames=? WHERE id=?""",
        (now, status, int(complete), dropped, size, bad, cid),
    )


def request(
    db: sqlite3.Connection,
    cid: str,
    seq: int,
    op: str,
    tool: str | None,
    wall: int,
    tick: int,
    summary: str | None,
) -> None:
    db.execute(
        """INSERT INTO calls(connection_id,seq,operation,tool,requested_ns,start_tick,
                request_summary) VALUES(?,?,?,?,?,?,?)""",
        (cid, seq, op, tool, wall, tick, summary),
    )


def response(
    db: sqlite3.Connection,
    cid: str,
    seq: int,
    wall: int,
    tick: int,
    status: str,
    family: str | None = None,
    summary: str | None = None,
) -> None:
    db.execute(
        """UPDATE calls SET responded_ns=?,end_tick=?,latency_ns=?-start_tick,
                  status=?,family=?,response_summary=? WHERE connection_id=? AND seq=?""",
        (wall, tick, tick, status, family, summary, cid, seq),
    )


def _connection(db: sqlite3.Connection, row: sqlite3.Row) -> dict:
    conn = dict(row)
    conn["complete"] = bool(conn["complete"] and conn["ended_ns"])
    conn["calls"] = [
        dict(r)
        for r in db.execute("SELECT * FROM calls WHERE connection_id=? ORDER BY seq", (conn["id"],))
    ]
    return conn


def unit(db: sqlite3.Connection, uid: str) -> dict:
    row = db.execute("SELECT * FROM runs WHERE id=?", (uid,)).fetchone()
    if row:
        result = dict(row, scope="run")
        conns = [
            _connection(db, c)
            for c in db.execute(
                "SELECT * FROM connections WHERE run_id=? ORDER BY started_ns,id", (uid,)
            )
        ]
    else:
        c = db.execute("SELECT * FROM connections WHERE id=?", (uid,)).fetchone()
        if c is None:
            raise UsageError("Unknown connection.")
        result = dict(
            id=uid,
            scope="connection",
            started_ns=c["started_ns"],
            ended_ns=c["ended_ns"],
            outcome=None,
            model=None,
            source=None,
        )
        conns = [_connection(db, c)]
    calls = [call for c in conns for call in c["calls"]]
    result.update(
        connections=conns,
        call_count=len(calls),
        errors=sum(c["status"] in ("rpc_error", "tool_error") for c in calls),
        coverage="open"
        if result["ended_ns"] is None
        else "unobserved"
        if not conns
        else "complete"
        if all(c["complete"] for c in conns)
        else "incomplete",
        duration_ns=(result["ended_ns"] - result["started_ns"]) if result["ended_ns"] else None,
    )
    return result


def recent(db: sqlite3.Connection, limit: int, failed: bool, errors: bool) -> list[dict]:
    rows = db.execute(
        """
    SELECT id FROM (
        SELECT id, started_ns, outcome, 1 AS is_run FROM runs UNION ALL
        SELECT id, started_ns, NULL, 0 FROM connections WHERE run_id IS NULL
    ) AS u WHERE (NOT ? OR outcome='failed') AND (NOT ? OR EXISTS (
        SELECT 1 FROM connections c JOIN calls x ON c.id=x.connection_id
        WHERE (CASE WHEN u.is_run THEN c.run_id ELSE c.id END)=u.id
        AND x.status IN ('rpc_error','tool_error')
    )) ORDER BY started_ns DESC,id LIMIT ?""",
        (failed, errors, limit),
    )
    return [{k: v for k, v in unit(db, r[0]).items() if k != "connections"} for r in rows]


def cohort(db: sqlite3.Connection, scope: str, limit: int) -> tuple[list[dict], dict]:
    base = "FROM runs WHERE 1" if scope == "run" else "FROM connections WHERE run_id IS NULL"
    opened, closed = db.execute(
        "SELECT count(*) FILTER (WHERE ended_ns IS NULL), count(ended_ns) " + base
    ).fetchone()
    rows = db.execute(
        "SELECT id " + base + " AND ended_ns IS NOT NULL ORDER BY ended_ns DESC,id LIMIT ?",
        (limit,),
    )
    units = [unit(db, r[0]) for r in rows]
    observed = [u for u in units if u["connections"]]
    return observed, dict(
        open=opened, older=closed - len(units), unobserved=len(units) - len(observed)
    )
