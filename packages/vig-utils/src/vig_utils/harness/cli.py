"""The ``harness`` command: ``check``, ``validate``, ``render [--check]``, ``refcheck``,
``prcheck``, ``ci-local``, ``land``, ``deliver``, ``judge`` and ``context``
(``template``, ``diff``)."""

from __future__ import annotations

import argparse
from pathlib import Path

from vig_utils.harness import context, judge
from vig_utils.harness.check import run_check, run_validate
from vig_utils.harness.cilocal import SHA, run_ci_local
from vig_utils.harness.contextdiff import run_context_diff
from vig_utils.harness.deliver import run_deliver
from vig_utils.harness.land import run_land
from vig_utils.harness.prcheck import run_prcheck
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
    """``harness judge prepare|record|verdict|run`` (ADR-harness §4)."""
    parser = commands.add_parser(
        "judge",
        help="the fast judge: prepare a request, record its answer, give a "
        "verdict, or run all three from a script",
        description="Exit 0 with JSON on stdout, 1 on a config or I/O error, "
        "2 when the call is refused, 3 when run prints the request for the "
        "calling agent to judge.",
    )
    calls = parser.add_subparsers(dest="judge_command", required=True)
    prepare = calls.add_parser(
        "prepare", help="print a call_id, the prompt, the labels"
    )
    run = calls.add_parser(
        "run",
        help="prepare, ask the Haiku API judge.haiku_samples times, record "
        f"(needs {judge.KEY_ENV} and judge.model; else exit 3)",
    )
    for command in (prepare, run):
        command.add_argument("type", help="a judgment type, such as findings.dedupe")
        command.add_argument(
            "--input",
            action="append",
            default=[],
            metavar="NAME=VALUE|NAME=@FILE",
            help="one input of the type; repeat for each",
        )
    record = calls.add_parser("record", help="record the provider's answer")
    record.add_argument("--call-id", required=True, help="the call_id from prepare")
    record.add_argument("--provider", required=True, choices=judge.PROVIDERS)
    record.add_argument("--label", help="the label returned (s1, self)")
    record.add_argument("--p", type=float, help="the probability s1 returned (s1)")
    record.add_argument("--samples", metavar="A,B,C", help="the haiku sample labels")
    record.add_argument("--model", help="the model name; recorded in lowercase")
    record.add_argument("--provider-call-id", help="the provider's own call id")
    verdict = calls.add_parser("verdict", help="record whether a call was right")
    verdict.add_argument("call_id")
    verdict.add_argument("verdict", choices=judge.VERDICTS)
    for command in (prepare, record, verdict, run):
        _root(command)


def _prcheck(commands: argparse._SubParsersAction) -> None:
    """``harness prcheck`` (ADR-harness §5)."""
    parser = commands.add_parser(
        "prcheck",
        help="run the PR rules listed in prcheck.rules",
        description="Judge the PR from the merge base of --base and --head to "
        "--head by the config at --base. Exit 0 when every listed rule passes, "
        "1 otherwise.",
    )
    _root(parser)
    parser.add_argument(
        "--base", required=True, help="the PR's base branch; config is read here"
    )
    parser.add_argument("--head", default="HEAD", help="the PR's head (default: HEAD)")
    parser.add_argument(
        "--body-file", required=True, help="the PR body; - reads standard input"
    )
    parser.add_argument(
        "--pr", type=int, help="the PR number (open_pr_cap looks up its author)"
    )


def _pr_number(text: str) -> int:
    """A PR number: a positive integer."""
    number = int(text)
    if number < 1:
        raise ValueError(text)
    return number


def _ci_local(commands: argparse._SubParsersAction) -> None:
    """``harness ci-local <pr>`` (ADR-harness §5)."""
    parser = commands.add_parser(
        "ci-local",
        help="run gate.steps at a PR's head in a clean worktree and post "
        "gate.local_context",
        description="Exit 0 when every step passes, 1 when a step fails or "
        "errors or the run errors, 2 when it refuses (no flake: DEVKIT_MODE "
        "devcontainer or bare).",
    )
    parser.add_argument("pr", type=_pr_number, help="the PR number")
    _root(parser)


def _sha(text: str) -> str:
    """A full lowercase commit SHA."""
    if not SHA.fullmatch(text):
        raise ValueError(text)
    return text


def _land(commands: argparse._SubParsersAction) -> None:
    """``harness land <pr>`` and ``harness deliver <sha>`` (ADR-harness §5)."""
    land = commands.add_parser(
        "land",
        help="merge a topic PR whose gate.contexts passed at its exact head, "
        "then deliver the merge",
        description="Exit 0 when merged and the delivery is green or skipped, 1 "
        "on a red gate, a moved head, an error or a red delivery, 2 when refused "
        "(the base, the head type, a release-train PR or a fork).",
    )
    land.add_argument("pr", type=_pr_number, help="the PR number")
    deliver = commands.add_parser(
        "deliver",
        help="run deliver.command on a trunk commit and record its report",
        description="Exit 0 when the hook is green or none is configured, 1 when "
        "it is red or errors, 2 on a usage error.",
    )
    deliver.add_argument("sha", type=_sha, help="the full SHA of the trunk commit")
    deliver.add_argument("--pr", type=_pr_number, help="the PR merged as the SHA")
    for command in (land, deliver):
        _root(command)


def _folder(text: str) -> str:
    """A repository-relative directory: not absolute, never leaving the root."""
    folder = context.directory(text)
    if text.startswith("/") or folder == ".." or folder.startswith("../"):
        raise ValueError(text)
    return folder


def _context(commands: argparse._SubParsersAction) -> None:
    """``harness context template <dir>`` (ADR-harness §7)."""
    parser = commands.add_parser("context", help="the context layout (AGENTS.md)")
    calls = parser.add_subparsers(dest="context_command", required=True)
    template = calls.add_parser(
        "template",
        help="print an AGENTS.md template for a context directory",
        description="Print the template; write it to <dir>/AGENTS.md yourself, "
        "beside a CLAUDE.md whose first line is @AGENTS.md. Exit 0.",
    )
    template.add_argument(
        "dir", type=_folder, help="the directory, relative to the root (. is it)"
    )
    diff = calls.add_parser(
        "diff",
        help="record context.prefix_changed when a push changed a measured file",
        description="Compare the measured set (auto-loaded files plus "
        "context.prefix_files) between two commits; exit 0 when measured, 1 "
        "on an unreadable ref, config or file.",
    )
    diff.add_argument("before", help="the commit before the push")
    diff.add_argument("after", help="the pushed commit")
    diff.add_argument("--pr", type=_pr_number, help="the PR merged as <after>")
    diff.add_argument(
        "--body-file", help="that PR's body; approved when it carries the marker"
    )
    _root(diff)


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
    _prcheck(commands)
    _ci_local(commands)
    _land(commands)
    _judge(commands)
    _context(commands)
    args = parser.parse_args(argv)
    if args.command == "context" and args.context_command == "diff":
        return run_context_diff(
            args.root, args.before, args.after, args.pr, args.body_file
        )
    if args.command == "context":
        print(context.template(args.dir), end="")
        return 0
    if args.command == "land":
        return run_land(args.root, args.pr)
    if args.command == "deliver":
        return run_deliver(args.root, args.sha, args.pr)
    if args.command == "ci-local":
        return run_ci_local(args.root, args.pr)
    if args.command == "prcheck":
        return run_prcheck(args.root, args.base, args.head, args.body_file, args.pr)
    if args.command == "judge":
        return judge.run_judge(args)
    if args.command == "render":
        return run_render(args.root, args.check)
    if args.command == "refcheck":
        return run_refcheck(args.root, args.base)
    runner = run_check if args.command == "check" else run_validate
    return runner(args.root, args.ref)
