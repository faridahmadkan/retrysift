# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

"""Pair declared outcomes on equal case, model and setup before computing metrics."""

from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict

from . import store
from .mining import analyze


def _index(db: sqlite3.Connection, version: str, excluded: Counter) -> dict:
    index = defaultdict(list)
    for row in db.execute(
        "SELECT id,case_id,model,setup FROM runs WHERE prompt=? ORDER BY id", (version,)
    ):
        key = tuple(row)[1:]
        if all(key):
            index[key].append(row[0])
        else:
            excluded["missing_fields"] += 1
    return index


def _reason(u: dict) -> str | None:
    if u["coverage"] != "complete":
        return u["coverage"]
    if u["outcome"] not in ("success", "failed"):
        return "unknown_outcome"
    return None


def _metrics(cohort: list[dict]) -> tuple[dict, dict]:
    data = analyze(cohort)
    patterns = data["patterns"]
    unresolved = {
        tuple(p["key"]): [
            {"unit": e["unit"], "connection": e["connection"], "opening": e["opening"]}
            for e in p["evidence"]
            if e["state"] == "unresolved"
        ]
        for p in patterns
        if p["unresolved"]
    }
    n = len(cohort)
    return dict(
        n=n,
        failed=sum(u["outcome"] == "failed" for u in cohort),
        retries=data["retries"],
        mean_retries=data["retries"] / n if n else None,
        recovered=sum(p["recovered"] for p in patterns),
        known=sum(p["recovery_denominator"] for p in patterns),
        unknown=sum(p["unknown"] for p in patterns),
    ), unresolved


def compare(db: sqlite3.Connection, left: str, right: str) -> dict:
    excluded = [Counter(), Counter()]
    versions = [left, right]
    indices = [_index(db, v, e) for v, e in zip(versions, excluded, strict=True)]
    cohorts = [[], []]
    pairs = []
    for key in sorted(indices[0].keys() | indices[1].keys()):
        ids = [ix.get(key, []) for ix in indices]
        if any(len(side) != 1 for side in ids):
            for side, ex in zip(ids, excluded, strict=True):
                if side:
                    ex[
                        "duplicate"
                        if len(side) > 1
                        else "unmatched"
                        if [] in ids
                        else "ambiguous_peer"
                    ] += len(side)
            continue
        units = [store.unit(db, side[0]) for side in ids]
        reasons = list(map(_reason, units))
        if any(reasons):
            for reason, ex in zip(reasons, excluded, strict=True):
                ex[reason or "ineligible_peer"] += 1
            continue
        for side, u in zip(cohorts, units, strict=True):
            side.append(u)
        a, b = units
        change = (
            "unchanged"
            if a["outcome"] == b["outcome"]
            else "improved"
            if a["outcome"] == "failed"
            else "regressed"
        )
        pairs.append(
            dict(
                case=key[0],
                model=key[1],
                setup=key[2],
                left=a["id"],
                right=b["id"],
                before=a["outcome"],
                after=b["outcome"],
                change=change,
            )
        )
    (before, old), (after, new) = map(_metrics, cohorts)
    changes = []
    for k in sorted(old.keys() | new.keys()):
        refs = [old.get(k, []), new.get(k, [])]
        a_count, b_count = [len({e["unit"] for e in side}) for side in refs]
        changes.append(
            dict(
                key=list(k),
                before=a_count,
                after=b_count,
                delta=b_count - a_count,
                comparable=not any(x.startswith("@") for x in k),
                evidence=refs,
            )
        )
    changes.sort(key=lambda c: c["delta"])
    largest = min((c["delta"] for c in changes if c["comparable"]), default=0)
    for c in changes:
        c["largest_reduction"] = c["comparable"] and largest < 0 and c["delta"] == largest
    n = len(pairs)
    return dict(
        versions=versions,
        matched=n,
        excluded=excluded,
        before=before,
        after=after,
        failure_change_pp=100 * (after["failed"] - before["failed"]) / n if n else None,
        retry_change=after["retries"] - before["retries"],
        patterns=changes,
        counts={
            k: sum(p["change"] == k for p in pairs) for k in ("improved", "regressed", "unchanged")
        },
        pairs=pairs,
    )
