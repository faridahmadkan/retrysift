# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

"""Terminal views of the same dictionaries returned by --json."""

from __future__ import annotations

import json
import shutil
import sys
import textwrap
import unicodedata
from datetime import UTC, datetime


def _safe(line: str) -> str:
    return "".join(
        c if c.isprintable() or unicodedata.category(c) == "Zs" else f" \\u{ord(c):04x} "
        for c in line
    )


def emit(data: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, allow_nan=False, ensure_ascii=True))
        return
    width = max(20, shutil.get_terminal_size((100, 24)).columns)
    view = {"demo": demo, "show": show, "mine": mine, "compare": comparison, "list": listing}
    encoding = sys.stdout.encoding or "utf-8"
    for line in view[data["view"]](data):
        rendered = textwrap.wrap(
            _safe(line),
            width=width,
            subsequent_indent="  ",
            replace_whitespace=False,
            break_on_hyphens=False,
        ) or [""]
        for chunk in rendered:
            print(chunk.encode(encoding, errors="backslashreplace").decode(encoding))


def _duration(ns: int | None) -> str:
    return f"{ns / 1e6:.2f} ms" if ns is not None else "open"


def _time(ns: int) -> str:
    return datetime.fromtimestamp(ns / 1e9, tz=UTC).isoformat(timespec="seconds")


def listing(data: dict):
    if not data["items"]:
        yield "No matching captures. Run retrysift proxy -- COMMAND to record a connection."
    for u in data["items"]:
        yield f"{u['id']}  {u['scope']}  {u['coverage']}  {_duration(u['duration_ns'])}"
        yield (
            f"  {u['call_count']} calls · {u['errors']} errors · task {u['outcome'] or 'unknown'}"
            f" · model {u['model'] or 'unknown'} · {_time(u['started_ns'])}"
        )


def show(data: dict):
    u = data["unit"]
    source = u["source"] or "no declaration"
    yield f"{'Synthetic · ' if data.get('synthetic') else ''}{u['scope'].title()} {u['id']} · {u['coverage']}"
    yield f"{_time(u['started_ns'])} · {_duration(u['duration_ns'])}"
    if u["scope"] == "run":
        yield " · ".join(
            f"{k} {u[k] or 'unknown'}" for k in ("case_id", "task", "prompt", "model", "setup")
        )
    outcome = u["outcome"] or "unknown"
    yield f"Task outcome {outcome} ({source}) · {u['call_count']} observed calls · {u['errors']} errors"
    for c in u["connections"]:
        state = "open" if not c["ended_ns"] else "complete" if c["complete"] else "incomplete"
        yield ""
        yield f"{c['server'] or 'Unnamed server'} · {c['id']} · {state} · child exit {c['child_status'] if c['child_status'] is not None else 'unknown'}"
        if c["run_id"] and u["scope"] == "connection":
            yield f"  Part of run {c['run_id']}"
        if not c["complete"]:
            yield f"  {c['dropped_chunks']} chunks dropped ({c['dropped_bytes']} bytes) · {c['bad_frames']} invalid frames"
        yield f"  {c['capture']} capture · {'summaries omitted' if c['capture'] == 'metadata' else 'unsafe content omitted'}"
        for call in c["calls"]:
            status = call["status"] if call["status"] != "missing" or c["ended_ns"] else "pending"
            family = f" · {call['family']}" if call["family"] else ""
            latency = _duration(call["latency_ns"]) if call["latency_ns"] is not None else "n/a"
            yield (
                f"  {call['seq']:>3}  {call['tool'] or '[omitted]'}  {status}{family}  "
                f"{latency}  op {call['operation'][:10]}"
            )
            if c["capture"] == "redacted":
                yield f"       {call['request_summary'] or 'omitted'} · response {call['response_summary'] or 'omitted'}"
        for e in data["episodes"]:
            if e["connection"] == c["id"]:
                last = e["attempts"][-1]["seq"]
                span = f"call {last}" if last == e["opening"] else f"calls {e['opening']}–{last}"
                yield (f"  {e['tool'] or '[omitted]'} {e['state']} ({span})  |  Task {outcome}")


def _title(p: dict) -> str:
    return f"{p['tool'] or '[omitted]'} / {p['family'] or p['summary'] or 'unclassified'}"


def _actions(a: dict) -> str:
    verbs = {
        "success": "succeeded",
        "tool_error": "failed",
        "rpc_error": "returned a protocol error",
        "cancelled": "was cancelled",
    }
    labels = [
        f"{item['tool']} {verbs.get(item['status'], item['status'])}" for item in a["actions"]
    ]
    return " / ".join(labels)


def _sequences(a: dict, group: str, event: str):
    tied = " (tied)" if len(a["actions"]) > 1 else ""
    for action in a["actions"]:
        label = _actions({"actions": [action]})
        yield f"In {a['support']}/{a['denominator']} {group}, {label} immediately before {event}{tied}."


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _ratio(n: int, d: int) -> str:
    return f"{n}/{d}" if d else "n/a (0 known)"


def mine(data: dict):
    for scope in data["scopes"]:
        kind = "runs" if scope["scope"] == "run" else "standalone connections"
        yield f"{_plural(scope['total'], kind[:-1])} · {scope['mode']} grouping · minimum {scope['minimum']}"
        yield "Excluded  " + " · ".join(f"{n} {k}" for k, n in scope["excluded"].items())
        yield " · ".join(f"{n} {k}" for k, n in scope["coverage"].items()) + "  (tool observations)"
        yield f"{_plural(scope['singletons'], 'singleton pattern')} · {scope['below_minimum']} below minimum"
        if scope["unnamed"]:
            yield f"{scope['unnamed']} unnamed connections kept separate. Use --server for stable grouping."
        if scope["mode"] == "semantic":
            yield f"{scope['semantic_groups']} merged groups. Only approved summaries from --capture redacted qualify."
        if not scope["patterns"]:
            if scope["below_minimum"]:
                yield "No patterns at this support level. Try --min-runs 1 to inspect singletons."
            else:
                yield "No tool failures observed."
        for p in scope["patterns"]:
            yield ""
            yield f"{p['server'] or '[unnamed]'} · {_title(p)}" + (
                " · low support" if p["low_support"] else ""
            )
            a = p["before_failure"]
            if a["actions"]:
                yield from _sequences(
                    a,
                    "affected " + (kind if a["denominator"] != 1 else kind[:-1]),
                    (p["tool"] or "the tool") + " failed",
                )
            else:
                yield f"This failure affected {p['affected']} of {_plural(scope['total'], kind[:-1])}."
            yield (
                f"{p['affected']} affected · {p['recovered']} recovered · {p['unresolved']} unresolved"
                f" · {p['unknown']} unknown · recovery {_ratio(p['recovered'], p['recovery_denominator'])}"
            )
            retries = "1 retry" if p["retries"] == 1 else str(p["retries"]) + " retries"
            yield f"{retries} · {_plural(p['loops'], 'possible loop')}"
            b = p["before_success"]
            if b["actions"]:
                yield from _sequences(
                    b,
                    "recovered " + (kind if b["denominator"] != 1 else kind[:-1]),
                    "a successful retry",
                )
            if "semantic" in p:
                sem = p["semantic"]
                yield f"Minimum cosine {sem['minimum_cosine']:.3f} · summaries " + " / ".join(
                    sem["members"][:3]
                )
            if p["hypothesis"] and p["recovered"]:
                yield f"Hypothesis to test — {p['hypothesis']}"
            for e in _examples(p):
                seqs = ",".join(str(x["seq"]) for x in e["attempts"][:8])
                if len(e["attempts"]) > 8:
                    seqs += ",…"
                yield f"  {e['state']} · connection {e['connection']} · calls {seqs}"
                yield f"  retrysift show {e['unit']}"
        yield ""


def _examples(p: dict):
    for state in ("unresolved", "recovered", "unknown"):
        e = next((e for e in p["evidence"] if e["state"] == state), None)
        if e:
            yield e


def _comparison(c: dict, short: bool):
    a, b, n = c["before"], c["after"], c["matched"]
    left, right = c["versions"]
    yield f"Prompt {left} → {right} · {_plural(n, 'matched pair')} · {'Small sample, descriptive' if n < 30 else 'Descriptive'}"
    if not short:
        for version, x, ex in zip((left, right), (a, b), c["excluded"], strict=True):
            reason = ", ".join(f"{k} {v}" for k, v in sorted(ex.items())) or "none"
            yield f"{version} · {x['n']} included · excluded {reason}"
    if not n:
        yield "No pairs. Use one closed run per version with the same --case, --model and --setup, complete captures and declared success or failed outcomes."
        return
    yield f"Failed tasks     {a['failed']}/{n} → {b['failed']}/{n}    {c['failure_change_pp']:+.2f} percentage points"
    yield f"Total retries    {a['retries']} → {b['retries']}    {c['retry_change']:+d}"
    if not short:
        yield f"Mean retries/run {a['mean_retries']:.2f} → {b['mean_retries']:.2f}"
        yield f"Recovery by affected run and pattern  {_ratio(a['recovered'], a['known'])} → {_ratio(b['recovered'], b['known'])}"
        yield f"Unknown recovery  {a['unknown']} → {b['unknown']}"
    yield " · ".join(f"{v} {k}" for k, v in c["counts"].items())
    if not short:
        for row in c["patterns"]:
            tag = (
                "largest reduction"
                if row["largest_reduction"]
                else "new"
                if row["before"] == 0
                else "worse"
                if row["delta"] > 0
                else "unresolved"
            )
            if not row["comparable"]:
                tag = "isolated evidence, no cross-run identity"
            yield f"{tag} · {' / '.join(row['key'])} · unresolved {row['before']} → {row['after']}"
        for p in c["pairs"]:
            yield f"{p['change']} · case {p['case']} · {p['left']} → {p['right']}"


def comparison(data: dict):
    yield from _comparison(data["comparison"], False)


def demo(data: dict):
    m, c = data["analysis"], data["comparison"]
    yield f"RetrySift · Synthetic demo · {m['total']} runs · {c['matched']} matched tasks"
    yield ""
    for p in m["patterns"]:
        if p["family"] == "TimeoutError":
            yield f"{p['affected']} runs hit a timeout. {p['recovered']} recovered."
        if p["family"] == "ModuleNotFoundError":
            yield f"Missing imports stayed unresolved in {p['unresolved']} of {p['affected']} affected runs."
    yield ""
    yield f"{'Pattern':<36} {'Affected':>8} {'Recovered':>10} {'Unresolved':>11}"
    for p in m["patterns"]:
        yield f"{_title(p):<36} {p['affected']:>8} {p['recovered']:>10} {p['unresolved']:>11}"
    yield f"{m['loops']} possible retry loops · {m['coverage']['clean']} runs without observed errors"
    yield ""
    for p in m["patterns"]:
        b = p["before_success"]
        if p["family"] == "ModuleNotFoundError" and b["actions"]:
            refs = ", ".join(
                f"{e['unit']} (calls {e['opening']}–{e['attempts'][-1]['seq']})"
                for e in p["evidence"]
                if e["before_success"] and e["unit"] in b["actions"][0]["ids"]
            )
            yield f"{b['support']}/{b['denominator']} import recoveries · {_actions(b)} before the same test passed."
            yield refs
            yield f"Hypothesis to test — {p['hypothesis']}"
    yield ""
    yield from _comparison(c, True)
    for pair in c["pairs"]:
        if pair["change"] == "regressed":
            yield f"Inspect the regression with retrysift demo --show {pair['right']}"
