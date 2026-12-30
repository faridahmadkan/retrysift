# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

"""Evidence-first episode construction, independent of task outcomes."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from itertools import groupby
from math import inf

FAILURES = {"rpc_error", "tool_error"}
PatternKey = tuple[str, str, str]

HYPOTHESES = {
    ("run_tests", "ModuleNotFoundError"): "Check the module path before editing an import.",
    (
        "write_file",
        "FileNotFoundError",
    ): "Check whether the parent directory exists before writing.",
    ("fetch_docs", "TimeoutError"): "Test one bounded retry with a delay on read-only requests.",
}


def _predecessors(calls: list[dict]) -> dict[int, dict]:
    """Only certify adjacent actions when no earlier request overlaps either one."""
    result = {}
    barrier = -1
    previous = None
    for call in calls:
        if previous:
            end = previous["end_tick"]
            if (
                barrier < previous["start_tick"]
                and end is not None
                and end < call["start_tick"]
                and previous["tool"]
                and previous["seq"] + 1 == call["seq"]
            ):
                result[call["seq"]] = {k: previous[k] for k in ("tool", "status", "seq")}
            barrier = max(barrier, end if end is not None else inf)
        previous = call
    return result


def _overlaps(calls: list[dict]) -> set[int]:
    ambiguous = set()
    until = -1
    last = None
    for call in calls:
        if call["start_tick"] <= until:
            ambiguous.update((last, call["seq"]))
        until = max(until, call["end_tick"] if call["end_tick"] is not None else inf)
        last = call["seq"]
    return ambiguous


def episodes(unit: dict) -> Iterable[dict]:
    for conn in unit["connections"]:
        before = _predecessors(conn["calls"]) if unit["coverage"] == "complete" else {}
        operations = defaultdict(list)
        for call in conn["calls"]:
            operations[call["operation"]].append(call)
        for calls in operations.values():
            ambiguous = _overlaps(calls)
            ep = None
            failures = 0
            for call in calls:
                seq, status = call["seq"], call["status"]
                failed = status in FAILURES
                if ep is None:
                    if not failed:
                        continue
                    failures = 0
                    ep = dict(
                        unit=unit["id"],
                        connection=conn["id"],
                        server=conn["server"],
                        tool=call["tool"],
                        family=call["family"],
                        summary=call["response_summary"],
                        opening=seq,
                        attempts=[],
                        retries=0,
                        loop=False,
                        state="unresolved",
                        before_failure=before.get(seq),
                        before_success=None,
                    )
                elif seq not in ambiguous and ep["attempts"][-1]["seq"] not in ambiguous:
                    ep["retries"] += 1
                ep["attempts"].append(dict(seq=seq, status=status, family=call["family"]))
                if (
                    seq in ambiguous
                    or status in ("missing", "cancelled")
                    or unit["coverage"] != "complete"
                ):
                    ep["state"] = "unknown"
                failures = failures + 1 if failed and seq not in ambiguous else 0
                if failures >= 3:
                    ep["loop"] = True
                if status == "success":
                    if ep["state"] != "unknown":
                        ep["state"] = "recovered"
                        ep["before_success"] = before.get(seq)
                    yield ep
                    ep = None
            if ep:
                yield ep


def identity(ep: dict) -> PatternKey:
    # No cross-connection guesses for unnamed servers or unsafe tool names.
    ref = f"@{ep['connection']}.{ep['opening']}"
    return (
        ep["server"] or "@" + ep["connection"],
        ep["tool"] or ref,
        ep["family"] or ep["summary"] or ref,
    )


def _state(states: Iterable[str]) -> str:
    states = set(states)
    if "unresolved" in states:
        return "unresolved"
    if "unknown" in states:
        return "unknown"
    return "recovered" if states else "clean"


def _actions(evidence: list[dict], field: str, allowed: set[str]) -> dict:
    support = defaultdict(set)
    for ep in evidence:
        prev = ep[field]
        if prev and ep["unit"] in allowed:
            support[prev["tool"], prev["status"]].add(ep["unit"])
    top = max(map(len, support.values()), default=0)
    return dict(
        denominator=len(allowed),
        support=top,
        actions=[
            dict(tool=tool, status=status, ids=sorted(ids))
            for (tool, status), ids in sorted(support.items())
            if len(ids) == top
        ],
    )


def pattern(key: PatternKey, evidence: list[dict]) -> dict:
    first = evidence[0]
    states = {
        uid: _state(e["state"] for e in group)
        for uid, group in groupby(evidence, lambda e: e["unit"])
    }
    split = Counter(states.values())
    recovered = {uid for uid, s in states.items() if s == "recovered"}
    return dict(
        key=list(key),
        server=first["server"],
        tool=first["tool"],
        family=first["family"],
        summary=None if first["family"] else first["summary"],
        affected=len(states),
        low_support=len(states) < 5,
        recovered=len(recovered),
        unresolved=split["unresolved"],
        unknown=split["unknown"],
        recovery_denominator=len(states) - split["unknown"],
        retries=sum(e["retries"] for e in evidence),
        loops=sum(e["loop"] for e in evidence),
        before_failure=_actions(evidence, "before_failure", set(states)),
        before_success=_actions(evidence, "before_success", recovered),
        hypothesis=HYPOTHESES.get((first["tool"], first["family"])),
        states=states,
        evidence=evidence,
    )


def analyze(units: list[dict], minimum: int = 1, encoder=None) -> dict:
    events = []
    coverage = Counter()
    for u in units:
        found = list(episodes(u))
        state = _state(e["state"] for e in found) if u["coverage"] == "complete" else "unknown"
        coverage[state] += 1
        events.extend(found)
    groups = defaultdict(list)
    merged = {}
    if encoder is not None:
        from .semantic import group_summaries

        merged = group_summaries(events, encoder)
    for e in events:
        key = identity(e)
        if key in merged:
            key = merged[key]["representative"]
        groups[key].append(e)
    patterns = []
    for key, items in groups.items():
        items.sort(key=lambda e: (e["unit"], e["connection"], e["opening"]))
        p = pattern(key, items)
        if key in merged:
            p["semantic"] = merged[key]
            p["summary"] = key[2]
        patterns.append(p)
    patterns.sort(key=lambda p: (-p["unresolved"], -p["affected"], p["key"]))
    return dict(
        total=len(units),
        coverage={k: coverage[k] for k in ("clean", "recovered", "unresolved", "unknown")},
        retries=sum(e["retries"] for e in events),
        loops=sum(e["loop"] for e in events),
        singletons=sum(p["affected"] == 1 for p in patterns),
        minimum=minimum,
        below_minimum=sum(p["affected"] < minimum for p in patterns),
        unnamed=sum(not c["server"] for u in units for c in u["connections"]),
        semantic_groups=len({v["representative"] for v in merged.values()}),
        patterns=[p for p in patterns if p["affected"] >= minimum],
    )
