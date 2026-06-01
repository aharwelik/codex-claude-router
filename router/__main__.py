"""Entry point for ``python -m router``.

Usage
-----
  python -m router plan <backlog.json>         # print routing table
  python -m router plan <backlog.json> --json  # machine-readable JSON
  python -m router explain "<task text>"       # route a single ad-hoc task
"""
from __future__ import annotations

import sys

from .formatter import format_json, format_table
from .io_utils import ParseError, load_backlog
from .planner import plan_backlog
from .scorer import score_task


_USAGE = """\
codex-claude-router -- deterministic task router for Codex and Claude Opus 4.8

Usage:
  python -m router plan <backlog.json|backlog.txt> [--json]
  python -m router explain "<task text>"

Commands:
  plan     Route all tasks in a backlog file and print a routing table.
           Pass --json to emit machine-readable JSON instead.
  explain  Route a single ad-hoc task string and print the result.
"""


def cmd_plan(args: list[str]) -> int:
    emit_json = "--json" in args
    paths = [a for a in args if not a.startswith("--")]

    if not paths:
        print("ERROR: 'plan' requires a backlog file path.", file=sys.stderr)
        print(_USAGE)
        return 2

    path = paths[0]
    try:
        tasks = load_backlog(path)
    except ParseError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if not tasks:
        print("No tasks found in input.", file=sys.stderr)
        return 1

    results = plan_backlog(tasks)

    if emit_json:
        print(format_json(results))
    else:
        print(format_table(results))

    return 0


def cmd_explain(args: list[str]) -> int:
    if not args:
        print("ERROR: 'explain' requires a task text argument.", file=sys.stderr)
        print(_USAGE)
        return 2

    text = " ".join(args)
    result = score_task("adhoc", title=text, description="")

    print(f"Lane       : {result.lane.value}")
    print(f"Confidence : {result.confidence:.2f}")
    print(f"Rationale  : {result.rationale}")

    if result.signals_depth:
        print(f"  Depth signals  : {len(result.signals_depth)} fired")
    if result.signals_volume:
        print(f"  Volume signals : {len(result.signals_volume)} fired")
    if result.signals_review:
        print(f"  Review signals : {len(result.signals_review)} fired")

    return 0


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]

    if not argv:
        print(_USAGE)
        return 0

    command = argv[0].lower()
    rest = argv[1:]

    if command == "plan":
        return cmd_plan(rest)
    elif command == "explain":
        return cmd_explain(rest)
    elif command in ("-h", "--help", "help"):
        print(_USAGE)
        return 0
    else:
        print(f"ERROR: Unknown command '{command}'.", file=sys.stderr)
        print(_USAGE)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
