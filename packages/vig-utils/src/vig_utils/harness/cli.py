"""The ``harness`` command. Part 1 of #2121 ships the ``check`` subcommand."""

from __future__ import annotations

import argparse
from pathlib import Path

from vig_utils.harness.check import run_check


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
    check.add_argument(
        "--root", type=Path, default=Path(), help="repository root (default: .)"
    )
    check.add_argument(
        "--ref", help="read the config at this git ref instead of the working tree"
    )
    args = parser.parse_args(argv)
    return run_check(args.root, args.ref)
