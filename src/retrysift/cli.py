# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

"""Command dispatch. Only the wrapped child writes to stdout during proxying."""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

from . import demo, mining, privacy, recorder, report, store
from .compare import compare


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        self.print_usage(sys.stderr)
        self.exit(2, "retrysift: invalid arguments or unsafe label. See --help.\n")


def _label(value: str) -> str:
    if not privacy.label(value):
        raise argparse.ArgumentTypeError("unsafe label")
    return value


def _positive(value: str) -> int:
    n = int(value)
    if not 1 <= n <= 2**31 - 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return n


def parser() -> Parser:
    result = Parser(
        prog="retrysift",
        allow_abbrev=False,
        description="Find repeated MCP tool failures and check which retries worked.",
        epilog=(
            "RetrySift by Farid Ahmad Khan · https://faridahmad.com/ · "
            "https://github.com/faridahmadkan/retrysift"
        ),
    )
    result.add_argument("--version", action="version", version="%(prog)s 0.1.2")
    commands = result.add_subparsers(dest="command", required=True)

    def sub(name: str, description: str, *, reporting: bool = False):
        p = commands.add_parser(name, help=description, description=description, allow_abbrev=False)
        if reporting:
            p.add_argument("--json", action="store_true", help="emit versioned JSON")
        return p

    p = sub("proxy", "Wrap a stdio server. End options with -- COMMAND [ARGS...].")
    p.usage = (
        "%(prog)s [--server LABEL] [--run ID] [--capture metadata|redacted] -- COMMAND [ARGS...]"
    )
    p.add_argument("--server", type=_label, help="stable, non-sensitive server label")
    p.add_argument("--run", help="full open run ID (default RETRYSIFT_RUN_ID)")
    p.add_argument("--capture", choices=["metadata", "redacted"], default="metadata")
    p = sub("start", "Open a task and print its ID. Use short non-sensitive labels only.")
    for arg in ("case", "prompt", "model", "setup", "task"):
        p.add_argument("--" + arg, type=_label, metavar="LABEL")
    p = sub("finish", "Close a task and declare its outcome.")
    p.add_argument("id")
    p.add_argument("--outcome", required=True, choices=["success", "failed", "unknown"])
    p = sub("list", "List runs and standalone connections.", reporting=True)
    filters = p.add_mutually_exclusive_group()
    filters.add_argument("--failed-only", action="store_true", help="declared failed tasks")
    filters.add_argument("--with-errors", action="store_true", help="observed tool or RPC errors")
    p.add_argument("--last", type=_positive, default=20)
    p = sub("show", "Inspect one run or connection by ID or unique prefix.", reporting=True)
    p.add_argument("id")
    p = sub("mine", "Find recurring tool errors and show recovery evidence.", reporting=True)
    p.add_argument(
        "--last", type=_positive, default=200, help="latest closed units per scope (default 200)"
    )
    p.add_argument(
        "--min-runs", type=_positive, default=2, help="minimum distinct units (default 2)"
    )
    p.add_argument("--semantic", action="store_true", help="group redacted summaries locally")
    p.add_argument("--model-dir", type=Path, help="trusted local BGE directory for --semantic")
    p = sub("compare", "Compare matched cases by prompt version.", reporting=True)
    p.add_argument("left", type=_label)
    p.add_argument("right", type=_label)
    p = sub("demo", "Analyze an isolated synthetic experiment.", reporting=True)
    p.add_argument("--show", dest="id", metavar="ID", help="inspect a synthetic run, e.g. B12")
    return result


def _show(db: sqlite3.Connection, prefix: str, synthetic: bool = False) -> dict:
    unit = store.unit(db, store.resolve(db, prefix))
    return dict(view="show", unit=unit, episodes=list(mining.episodes(unit)), synthetic=synthetic)


def _demo(args: argparse.Namespace) -> dict:
    with tempfile.TemporaryDirectory() as tmp, store.connect(Path(tmp)) as db:
        demo.populate(db)
        if args.id is not None:
            return _show(db, args.id, True)
        units, _ = store.cohort(db, "run", 200)
        return dict(
            view="demo",
            synthetic=True,
            analysis=mining.analyze(units),
            comparison=compare(db, "v1", "v2"),
        )


def _local(args: argparse.Namespace) -> dict | None:
    cmd = args.command
    encoder = None
    if cmd == "mine":
        if args.semantic != bool(args.model_dir):
            raise store.UsageError(
                "Use --semantic --model-dir PATH together, or use retrysift mine."
            )
        if args.semantic:
            from .semantic import load

            encoder = load(args.model_dir)
    with store.connect() as db:
        if cmd == "start":
            print(
                store.start(
                    db,
                    case=args.case,
                    prompt=args.prompt,
                    model=args.model,
                    setup=args.setup,
                    task=args.task,
                )
            )
            return None
        if cmd == "finish":
            print(store.finish(db, args.id, args.outcome))
            return None
        db.execute("BEGIN")
        if cmd == "list":
            return dict(
                view="list", items=store.recent(db, args.last, args.failed_only, args.with_errors)
            )
        if cmd == "show":
            return _show(db, args.id)
        if cmd == "compare":
            return dict(view="compare", comparison=compare(db, args.left, args.right))
        cohorts = [(s, *store.cohort(db, s, args.last)) for s in ("run", "connection")]
    return dict(
        view="mine",
        scopes=[
            dict(
                scope=s,
                excluded=excluded,
                mode="semantic" if encoder else "exact",
                **mining.analyze(units, args.min_runs, encoder),
            )
            for s, units, excluded in cohorts
        ],
    )


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    command = []
    if argv[:1] == ["proxy"] and "--" in argv:
        cut = argv.index("--")
        argv, command = argv[:cut], argv[cut + 1 :]
    root = parser()
    args = root.parse_args(argv)
    try:
        if args.command == "proxy":
            if not command:
                recorder.warn("expected proxy [options] -- COMMAND [ARGS...].")
                return 2
            run = args.run if args.run is not None else os.environ.get("RETRYSIFT_RUN_ID")
            return recorder.proxy(command, args.server, run, args.capture)
        data = _demo(args) if args.command == "demo" else _local(args)
        if data is not None:
            report.emit(dict(schema_version=1, **data), args.json)
        return 0
    except store.UsageError as error:
        recorder.warn(str(error))
        return 2
    except BrokenPipeError:
        return 1
    except (OSError, sqlite3.Error, UnicodeError):
        recorder.warn(
            "could not access data. Check private storage, permissions and available space."
        )
        return 1
    except KeyboardInterrupt:
        return 130
