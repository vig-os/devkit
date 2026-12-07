"""The ``harness`` command: ``check``, ``validate`` and ``render [--check]``."""

from __future__ import annotations

import argparse
from pathlib import Path

from vig_utils.harness.check import run_check, run_validate
from vig_utils.harness.views import run_render


def _root(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--root", type=Path, default=Path(), help="repository root (default: .)"
    )


def _ref(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--ref", help="read the config at this git ref instead of the working tree"
    )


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
    for command in (check, validate, render):
        _root(command)
    for command in (check, validate):
        _ref(command)
    args = parser.parse_args(argv)
    if args.command == "render":
        return run_render(args.root, args.check)
    runner = run_check if args.command == "check" else run_validate
    return runner(args.root, args.ref)
