# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

import pytest
from conftest import frame, request, result

from retrysift import observer, privacy, store
from retrysift.observer import Chunk, Observer


def observe(db, parts, cid="c", redacted=False):
    store.register(db, cid, None, "fs", "redacted" if redacted else "metadata", 10)
    obj = Observer(db, cid, redacted)
    for n, (client, part) in enumerate(parts, 1):
        obj.feed(Chunk(client, part, 10000 - n, n))
    store.close_connection(db, cid, 100, 0, obj.finalize(), bad=obj.bad)
    return store.unit(db, cid)["connections"][0]


def test_fragmented_frames_unicode_reversed_ids_and_direction(db):
    a = request(0, "test", {"k": "🐈"})
    b = request("0", "edit")
    incoming = frame(method="notifications/progress", params={}) + result(
        "0", "SyntaxError: harmless"
    )
    incoming += frame(id=0, error={"code": -32602, "message": "invalid"})
    parts = [(True, bytes([v])) for v in a] + [
        (True, b + frame(method="tools/list", id=22)),
        (False, request(0, "server_calls_client")),
        (True, result(0)),
        (False, frame(method="notifications/cancelled", params={"requestId": 0})),
        (False, incoming),
        (False, frame(id=22, result={"tools": []})),
    ]
    c = observe(db, parts)
    assert c["complete"]
    first, second = c["calls"]
    assert (
        first["seq"] == 1 and first["status"] == "rpc_error" and first["family"] == "InvalidParams"
    )
    assert second["status"] == "success" and second["family"] is None
    assert second["latency_ns"] > 0 and second["responded_ns"] < second["requested_ns"]


def test_cancellation_missing_and_late_result(db):
    c = observe(
        db,
        [
            (True, request(1) + request(2) + request(3)),
            (True, frame(method="notifications/cancelled", params={"requestId": 1})),
            (False, result(1) + frame(id=2, error={"code": -32800, "message": "cancelled"})),
        ],
    )
    assert not c["complete"]
    assert [x["status"] for x in c["calls"]] == ["cancelled", "cancelled", "missing"]


def test_operation_ids_ignore_nested_key_order_but_not_lists_or_tool(db):
    args = {"c": [1, 2], "nested": {"a": 1, "k": 2}}
    same = {"nested": {"k": 2, "a": 1}, "c": [1, 2]}
    parts = [
        (
            True,
            request(1, args=args)
            + request(2, args=same)
            + request(3, "different", args)
            + request(4, args=dict(args, c=[2, 1])),
        ),
        (False, b"".join(result(i) for i in range(4, 0, -1))),
    ]
    a, b, c, d = [x["operation"] for x in observe(db, parts)["calls"]]
    assert a == b and len({a, c, d}) == 3
    assert a != observe(db, parts, "other")["calls"][0]["operation"]


def test_too_many_pending_never_mispairs(monkeypatch, db):
    monkeypatch.setattr(observer, "PENDING_LIMIT", 1)
    c = observe(db, [(True, request(1) + request(2)), (False, result(1))])
    assert not c["complete"] and c["bad_frames"] == 1
    assert [x["status"] for x in c["calls"]] == ["missing"]


def test_duplicate_id_stops_correlation(db):
    c = observe(db, [(True, request(1) + request(1, "different")), (False, result(1))])
    assert not c["complete"] and c["calls"][0]["status"] == "missing"


@pytest.mark.parametrize(
    "garbage",
    [
        b"not json\n",
        b"\xff\n",
        b"[]\n",
        b'{"jsonrpc":"2.0","method":"x","id":1,"id":0}\n',
        request(True),
        request(None),
        request("x" * 300),
        request(4, args={"foo": float("nan")}),
        b"[" * 2000 + b"]" * 2000 + b"\n",
        b"z" * (observer.FRAME_LIMIT + 100) + b"\n",
    ],
)
def test_malformed_and_oversize_resync_on_newline(garbage, db):
    c = observe(db, [(True, garbage[:25]), (True, garbage[25:] + request()), (False, result())])
    assert c["bad_frames"] == 1 and not c["complete"]
    assert len(c["calls"]) == 1 and c["calls"][0]["status"] == "success"


def test_partial_eof_is_incomplete(db):
    c = observe(db, [(True, request()[:-1])])
    assert c["bad_frames"] == 1 and not c["complete"]


@pytest.mark.parametrize(
    "description,family,summary",
    [
        ("FileNotFoundError: /home/user", "FileNotFoundError", None),
        ("UnknownError: private", None, None),
        ("The database is locked!", None, "the database is locked"),
        ("Permission denied " + "a" * 1000, None, None),
        ("Bearer protected", None, None),
        ("https://user:pass@domain", None, None),
        ("-----BEGIN PRIVATE KEY-----", None, None),
        ("Traceback\nModuleNotFoundError: xyz", "ModuleNotFoundError", None),
    ],
)
def test_closed_vocabulary(description, family, summary, db):
    c = observe(
        db, [(True, request()), (False, result(text=description, error=True))], redacted=True
    )
    (call,) = c["calls"]
    assert call["status"] == "tool_error" and call["response_summary"] == summary
    assert call["family"] == family


@pytest.mark.parametrize(
    "s",
    [
        "\x1b[2J",
        "example\n",
        "../file",
        "secret_key",
        "AKIAIOSFODNN7EXAMPLE",
        "github_pat_foo",
        "ghp_ABC",
        "sk-proj-test",
        "ab" * 30,
    ],
)
def test_suspicious_labels_omitted(s):
    assert privacy.label(s) is None


def test_non_tool_and_tool_overlapping_id_is_ambiguous(db):
    c = observe(db, [(True, frame(id=0, method="tools/list") + request(0)), (False, result(0))])
    assert not c["complete"] and not c["calls"]
