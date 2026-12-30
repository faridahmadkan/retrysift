# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

import json
from pathlib import Path

from conftest import report, run

from retrysift import demo, store
from retrysift.mining import analyze


def call(
    seq,
    status="tool_error",
    op="A",
    family="TimeoutError",
    tool="fetch_docs",
    start=None,
    end=None,
    summary=None,
):
    return dict(
        seq=seq,
        tool=tool,
        operation=op,
        start_tick=seq * 10 if start is None else start,
        end_tick=seq * 10 + 1 if end is None else end,
        status=status,
        family=family if status.endswith("_error") else None,
        response_summary=summary,
    )


def unit(*calls, uid="A", complete=True, server="docs"):
    return dict(
        id=uid,
        coverage="complete" if complete else "incomplete",
        connections=[dict(id=uid + "-conn", server=server, calls=list(calls))],
    )


def test_demo_numbers_and_fixture_integrity(home):
    assert not home.exists()
    data = report("demo")
    m = data["analysis"]
    assert m["total"] == 24 and m["retries"] == 22 and m["loops"] == 4
    assert m["coverage"] == {"clean": 2, "recovered": 14, "unresolved": 8, "unknown": 0}
    assert [
        (p["family"], p["affected"], p["recovered"], p["unresolved"]) for p in m["patterns"]
    ] == [
        ("ModuleNotFoundError", 8, 2, 6),
        ("FileNotFoundError", 4, 2, 2),
        ("TimeoutError", 10, 10, 0),
    ]
    action = m["patterns"][0]["before_success"]
    assert action["denominator"] == action["support"] == 2
    assert action["actions"] == [dict(tool="edit_file", status="success", ids=["A06", "B02"])]
    shown = report("demo", "--show", "B12")
    assert shown["unit"]["outcome"] == "failed" and shown["episodes"][0]["state"] == "recovered"
    assert b"write_file recovered" in run("demo", "--show", "B12").stdout
    assert data["schema_version"] == 1 and data["synthetic"]
    assert not home.exists()
    path = Path(__file__).parents[1] / "examples" / "sessions_sample.json"
    assert json.loads(path.read_bytes()) == demo.sample()


def test_change_one_fixture_event_changes_analysis(db):
    rows = demo.sample()
    rows[0]["calls"][0]["result"] = {"content": []}
    demo.populate(db, rows)
    m = analyze(store.cohort(db, "run", 200)[0])
    assert m["patterns"][0]["unresolved"] == 5
    assert m["coverage"]["clean"] == 3


def test_count_distinct_units_even_after_many_failures():
    (p,) = analyze([unit(*(call(i) for i in range(1, 102)), call(102, "success"))])["patterns"]
    assert (p["affected"], p["recovered"], p["retries"], p["loops"]) == (1, 1, 101, 1)


def test_changed_arguments_other_tool_and_multiple_connections_do_not_recover():
    a = unit(call(1), call(2, "success", "B"), call(3, "success", "C", tool="other"))
    a["connections"].extend(unit(call(1, "success"), uid="other")["connections"])
    (p,) = analyze([a])["patterns"]
    assert p["unresolved"] == 1 and p["retries"] == 0


def test_mixed_episodes_and_subsequent_family_change():
    data = analyze([unit(call(1), call(2, family="PermissionError"), call(3, "success"), call(4))])
    (p,) = data["patterns"]
    assert p["retries"] == 2 and p["unresolved"] == 1 and not p["recovered"]
    assert len(p["evidence"]) == 2
    assert p["evidence"][0]["attempts"][1]["family"] == "PermissionError"


def test_overlap_missing_predecessor_and_incomplete_unknown():
    units = [unit(call(1, end=22), call(2, "success")), unit(call(1), uid="B", complete=False)]
    data = analyze(units)
    (p,) = data["patterns"]
    assert p["unknown"] == 2 and p["unresolved"] == p["recovery_denominator"] == p["retries"] == 0
    assert not p["before_success"]["actions"] and not p["before_failure"]["actions"]
    assert data["coverage"]["unknown"] == 2


def test_interleaved_predecessor_omitted_when_overlapping():
    (p,) = analyze(
        [unit(call(1), call(2, "success", "fix", tool="edit", end=35), call(3, "success"))]
    )["patterns"]
    assert p["recovered"] == 1 and not p["before_success"]["actions"]


def test_tied_joint_actions_and_marginal_counts():
    units = [
        unit(call(1, "success", "B", tool=tool), call(2), uid=str(i))
        for i, tool in enumerate(("edit", "list"))
    ]
    a = analyze(units)["patterns"][0]["before_failure"]
    assert a["support"] == 1 and a["denominator"] == 2
    assert [r["tool"] for r in a["actions"]] == ["edit", "list"]


def test_no_failures_or_unique_failures_and_threshold():
    assert not analyze([unit(call(1, "success"))])["patterns"]
    assert analyze([], 2)["total"] == 0
    m = analyze([unit(call(1, family=None), uid=str(i)) for i in range(8)], 2)
    assert m["singletons"] == 8 and not m["patterns"]
    assert analyze([unit(call(1)), unit(call(1), uid="b")], 2)["patterns"][0]["low_support"]
    assert not analyze([unit(call(1), server=None), unit(call(1), uid="b", server=None)], 2)[
        "patterns"
    ]


def test_coverage_and_latest_closed_limit(db):
    demo.populate(db)
    store.start(db, run_id="unclosed")
    data = report("mine", "--last", "1", "--min-runs", "1")["scopes"][0]
    assert data["total"] == 1 and data["excluded"] == {"open": 1, "older": 23, "unobserved": 0}
    assert data["patterns"][0]["states"] == {"B12": "recovered"}
    text = run("mine").stdout.decode()
    assert "6 unresolved" in text and "retrysift show" in text and "low support" in text


def test_readme_demo_matches_the_executable(monkeypatch):
    monkeypatch.setenv("COLUMNS", "100")
    text = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
    expected = text.split("```text\n", 1)[1].split("```", 1)[0]
    monkeypatch.setenv("PYTHONIOENCODING", "utf-8")
    assert run("demo").stdout.decode().replace("\r\n", "\n") == expected
