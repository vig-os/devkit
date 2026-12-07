"""The ``harness`` command: ``check``, ``validate``, ``render [--check]``, ``refcheck``
and ``judge``."""

from __future__ import annotations

import argparse
from pathlib import Path

from vig_utils.harness import judge
from vig_utils.harness.check import run_check, run_validate
from vig_utils.harness.refcheck import run_refcheck
from vig_utils.harness.views import run_render


def _root(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--root", type=Path, default=Path(), help="repository root (default: .)"
    )


def _ref(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--ref", help="read the config at this git ref instead of the working tree"
    )


def _judge(commands: argparse._SubParsersAction) -> None:
    """``harness judge prepare`` (ADR-harness §4); ``record`` and ``verdict`` follow."""
    parser = commands.add_parser(
        "judge",
        help="the fast judge: prepare a request",
        description="Exit 0 with JSON on stdout, 1 on a config or I/O error, "
        "2 when the call is refused.",
    )
    calls = parser.add_subparsers(dest="judge_command", required=True)
    prepare = calls.add_parser(
        "prepare", help="print a call_id, the prompt, the labels"
    )
    prepare.add_argument("type", help="a judgment type, such as findings.dedupe")
    prepare.add_argument(
        "--input",
        action="append",
        default=[],
        metavar="NAME=VALUE|NAME=@FILE",
        help="one input of the type; repeat for each",
    )
    _root(prepare)


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and dispatch; usage errors exit 2."""
    parser = argparse.ArgumentParser(
        prog="harness", description="Harness mechanism (docs/rfcs/ADR-harness.md)."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser(
        "check",
        help="validate the harness config and its conformance invariants",
        description="Exit 0 when valid, 1 on any config error or invariant failure.",
    )
    validate = commands.add_parser(
        "validate",
        help="validate the tracking items against the config",
        description="Exit 0 when every item is valid, 1 otherwise.",
    )
    render = commands.add_parser(
        "render",
        help="write the generated tracking views",
        description="Write every tracking view; exit 1 on any failure.",
    )
    render.add_argument(
        "--check", action="store_true", help="write nothing; exit 1 on any drift"
    )
    refcheck = commands.add_parser(
        "refcheck",
        help="run the reference rules listed in refcheck.rules",
        description="Exit 0 when every listed rule passes, 1 otherwise.",
    )
    refcheck.add_argument(
        "--base",
        help="read the config (rules and their inputs) at this git ref; the "
        "files checked stay the working tree's",
    )
    for command in (check, validate, render, refcheck):
        _root(command)
    for command in (check, validate):
        _ref(command)
    _judge(commands)
    args = parser.parse_args(argv)
    if args.command == "judge":
        return judge.run_judge(args)
    if args.command == "render":
        return run_render(args.root, args.check)
    if args.command == "refcheck":
        return run_refcheck(args.root, args.base)
    runner = run_check if args.command == "check" else run_validate
    return runner(args.root, args.ref)
