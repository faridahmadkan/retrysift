# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

from conftest import report, run

from retrysift import demo, store
from retrysift.compare import compare


def add(db, version, case, mode="complete", model="m", setup="test"):
    rid = store.start(db, prompt=version, case=case, model=model, setup=setup)
    if mode != "unobserved":
        store.register(db, "conn" + rid, rid, "fs", "metadata", 10)
        store.close_connection(db, "conn" + rid, 20, 0, mode != "incomplete")
    if mode != "open":
        store.finish(db, rid, "unknown" if mode == "unknown" else "success")
    return rid


def test_matched_comparison_and_reverse(db):
    demo.populate(db)
    c = report("compare", "v1", "v2")["comparison"]
    assert c["matched"] == 12 and c["counts"] == dict(improved=4, regressed=1, unchanged=7)
    assert (c["failure_change_pp"], c["retry_change"]) == (-25, 2)
    assert (c["before"]["failed"], c["after"]["failed"]) == (5, 2)
    assert c["before"]["retries"] == 10 and c["after"]["mean_retries"] == 1
    assert c["patterns"][0]["delta"] == -4
    assert [x["right"] for x in c["pairs"] if x["change"] == "regressed"] == ["B12"]
    rev = compare(db, "v2", "v1")
    assert rev["failure_change_pp"] == 25 and rev["retry_change"] == -2
    assert rev["counts"]["regressed"] == 4 and rev["patterns"][-1]["delta"] == 4
    assert "largest reduction" in run("compare", "v1", "v2").stdout.decode()


def test_exclusion_accounting_and_no_best_attempt(db):
    for version in ("v1", "v2"):
        add(db, version, "same")
        add(db, version, "duplicate")
    add(db, "v1", "duplicate")
    add(db, "v1", None)
    add(db, "v1", "wrong", model="x")
    add(db, "v2", "wrong", model="y")
    for mode in ("incomplete", "unknown", "open", "unobserved"):
        add(db, "v1", mode, mode)
        add(db, "v2", mode)
    c = compare(db, "v1", "v2")
    assert c["matched"] == 1 and c["pairs"][0]["case"] == "same"
    assert c["excluded"][0] == dict(
        missing_fields=1,
        duplicate=2,
        unmatched=1,
        incomplete=1,
        unknown_outcome=1,
        open=1,
        unobserved=1,
    )
    assert c["excluded"][1] == dict(ambiguous_peer=1, ineligible_peer=4, unmatched=1)
    assert c["before"]["known"] == 0 and c["after"]["known"] == 0


def test_zero_pairs_and_identical_cohorts(db):
    c = compare(db, "v1", "v2")
    assert c["matched"] == 0 and c["failure_change_pp"] is None
    assert c["before"]["mean_retries"] is None
    assert b"No pairs" in run("compare", "v1", "v2").stdout
    demo.populate(db)
    same = compare(db, "v2", "v2")
    assert same["failure_change_pp"] == same["retry_change"] == 0
    assert same["counts"]["unchanged"] == 12 and all(p["delta"] == 0 for p in same["patterns"])


def test_unresolved_deltas_keep_call_evidence(db):
    demo.populate(db)
    row = compare(db, "v1", "v2")["patterns"][0]
    assert row["largest_reduction"] and row["comparable"]
    a, b = row["evidence"]
    assert len(a) == 5 and b == [dict(unit="B01", connection="conn-B01", opening=1)]
