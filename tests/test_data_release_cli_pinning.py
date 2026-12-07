"""End-to-end CLI-call pinning for the data release lane (#1754).

The lane has two halves — the ``data-release`` CLI in ``vig-utils`` and the
managed workflows + ``just`` recipes that invoke it. They were built
separately against ADR-data-release-lane, so each ``data-release ...``
command line in the shell must stay parseable by the CLI's real argparse
parser, or a workflow will fail at runtime with a usage error.

This suite extracts every ``data-release ...`` command line from the managed
workflows (``data-release.yml``, ``data-release-reconcile.yml``) and from
both ``justfile.gh`` copies (root + devcontainer mirror), substitutes dummy
values for ``$VAR`` / ``${VAR}`` references, and parses the result with
``vig_utils.data_release.cli._build_parser``. A silent rename of a flag or a
left-over placeholder is then caught mechanically.

Other invariants pinned here (same parser, same files):

- The signing secret envs the workflow passes to the package step must be
  the ADR-named ``DATA_SIGNING_KEY`` / ``DATA_SIGNING_KEY_PASSWORD``, not
  the placeholder ``MINISIGN_*`` names.
- ``data-release sign`` is called with ``--secret-key`` (the real flag),
  never ``--key`` and never with a magic ``MINISIGN_PASSWORD_PASSED``
  sentinel.
- The resolve step feeds the published-tags list to ``version check --tag``
  (otherwise "strictly newer" is a no-op) and classifies tag existence by
  HTTP 404 specifically, the same way it does for releases.
- ``just data-bump`` parses the CLI's ``key=value`` stdout before feeding
  the result to ``version write`` — a bare command substitution captures
  the ``version=`` key too.
- Preflight receives the signing-secret presence via a documented flag
  (not a magic env sentinel).

Refs: #1754
"""

from __future__ import annotations

import re
import shlex
import sys
from pathlib import Path

import pytest
import yaml

# The tests/ harness normally imports vig-utils from the Nix-store install,
# which may ship an older cut without the data_release package. Extend that
# namespace package's __path__ with the in-repo source so the pinning test
# exercises the parser that will land with this branch.
_VIG_UTILS_SRC = (
    Path(__file__).resolve().parent.parent / "packages" / "vig-utils" / "src"
)
if str(_VIG_UTILS_SRC) not in sys.path:
    sys.path.insert(0, str(_VIG_UTILS_SRC))
import vig_utils  # noqa: E402

_data_release_dir = _VIG_UTILS_SRC / "vig_utils" / "data_release"
if _data_release_dir.is_dir() and str(_VIG_UTILS_SRC / "vig_utils") not in list(
    vig_utils.__path__
):
    vig_utils.__path__.append(str(_VIG_UTILS_SRC / "vig_utils"))

from vig_utils.data_release.cli import _build_parser  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO_ROOT / "assets" / "workspace" / ".github" / "workflows"
DATA_RELEASE_WF = WORKFLOWS / "data-release.yml"
DATA_RECONCILE_WF = WORKFLOWS / "data-release-reconcile.yml"
JUSTFILE_ROOT = REPO_ROOT / "justfile.gh"
JUSTFILE_DC = REPO_ROOT / "assets" / "workspace" / ".devcontainer" / "justfile.gh"

# ── Call-line extraction ─────────────────────────────────────────────────────

# $VAR or ${VAR} — these are shell variable references the workflow / recipe
# would expand at runtime. Substituting a non-empty placeholder lets argparse
# accept them without changing structure. The placeholder is chosen to be
# argparse-safe (no leading '-') and version-shaped where that matters.
_VAR_RE = re.compile(r"\$\{[A-Z_][A-Z0-9_]*\}|\$[A-Z_][A-Z0-9_]*")
# A `key=value` prefix like `FOO=bar data-release …` is env, not CLI args.
_ENV_ASSIGN_RE = re.compile(r"\A[A-Z_][A-Z0-9_]*=")


def _expand_vars(line: str) -> str:
    """Replace shell var refs with an argparse-safe placeholder."""
    return _VAR_RE.sub("XVAR", line)


def _unwrap_continuations(text: str) -> list[str]:
    """Collapse trailing-backslash line continuations into single lines."""
    text = text.replace("\\\n", " ")
    return [line.strip() for line in text.splitlines() if line.strip()]


def _strip_env_prefix(tokens: list[str]) -> list[str]:
    """Drop leading ``FOO=bar`` env assignments from a shell command."""
    while tokens and _ENV_ASSIGN_RE.match(tokens[0]):
        tokens = tokens[1:]
    return tokens


_REDIR_TOKENS = {">", ">>", "<", "<<", "2>", "2>>", "&>", "<<<"}


def _strip_redirects(tokens: list[str]) -> list[str]:
    """Drop trailing shell redirects (``>``, ``>>``, ``<``, …) and their targets."""
    out: list[str] = []
    skip_next = False
    for tok in tokens:
        if skip_next:
            skip_next = False
            continue
        if tok in _REDIR_TOKENS:
            skip_next = True
            continue
        out.append(tok)
    return out


def _is_data_release_call(tokens: list[str]) -> bool:
    if not tokens:
        return False
    head = tokens[0]
    if head == "data-release":
        return True
    # `uv run data-release …` — strip the `uv run` prefix.
    return (
        head == "uv"
        and len(tokens) >= 3
        and tokens[1] == "run"
        and tokens[2] == "data-release"
    )


def _data_release_argv(tokens: list[str]) -> list[str]:
    """Return the argv after the ``data-release`` program name."""
    if tokens[0] == "uv":
        return tokens[3:]
    return tokens[1:]


def _extract_from_run_block(run_text: str) -> list[list[str]]:
    """Every ``data-release …`` command found in a ``run:`` body."""
    calls: list[list[str]] = []
    for raw in _unwrap_continuations(run_text):
        # Skip lines inside heredocs, comments, and shell control constructs
        # by splitting with shlex and only keeping the leading command.
        line = _expand_vars(raw)
        # Peel off pipeline / && / ; separators: look at each command.
        # shlex can't split by operators; split manually first.
        pieces = re.split(r"\s*(?:\|\||&&|\||;)\s*", line)
        for piece in pieces:
            piece = piece.strip()
            if not piece or piece.startswith("#"):
                continue
            try:
                toks = shlex.split(piece, posix=True)
            except ValueError:
                continue
            toks = _strip_env_prefix(toks)
            if _is_data_release_call(toks):
                argv = _strip_redirects(_data_release_argv(toks))
                calls.append(argv)
    return calls


def _collect_workflow_calls(path: Path) -> list[tuple[str, list[str]]]:
    """``(location, argv)`` for every ``data-release`` command in ``path``."""
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    out: list[tuple[str, list[str]]] = []
    jobs = doc.get("jobs") or {}
    for job_name, job in jobs.items():
        for step in job.get("steps") or []:
            run = step.get("run")
            if not isinstance(run, str):
                continue
            step_id = step.get("name") or step.get("id") or "<step>"
            for argv in _extract_from_run_block(run):
                out.append((f"{path.name}:{job_name}:{step_id}", argv))
    return out


def _collect_justfile_calls(path: Path) -> list[tuple[str, list[str]]]:
    """Every ``data-release`` command found in a ``justfile.gh`` recipe."""
    text = path.read_text(encoding="utf-8")
    out: list[tuple[str, list[str]]] = []
    # Just recipes are indented bodies after a header `name:`; collect everything
    # under the `data-release` group.
    for argv in _extract_from_run_block(text):
        out.append((f"{path.relative_to(REPO_ROOT)}", argv))
    return out


_ALL_CALLS: list[tuple[str, list[str]]] = (
    _collect_workflow_calls(DATA_RELEASE_WF)
    + _collect_workflow_calls(DATA_RECONCILE_WF)
    + _collect_justfile_calls(JUSTFILE_ROOT)
    + _collect_justfile_calls(JUSTFILE_DC)
)


# ── Mechanical parse check ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("location", "argv"),
    _ALL_CALLS,
    ids=lambda x: x if isinstance(x, str) else " ".join(x),
)
def test_every_data_release_call_parses(location: str, argv: list[str]) -> None:
    """Every `data-release …` command in a workflow / justfile parses."""
    parser = _build_parser()
    try:
        parser.parse_args(argv)
    except SystemExit as error:
        pytest.fail(
            f"{location}: `data-release {' '.join(argv)}` is not accepted by the "
            f"real CLI parser (argparse exited {error.code}). "
            "Either the workflow / recipe drifted from the CLI contract, or the "
            "CLI's argparse definition did."
        )


def test_at_least_one_call_per_subcommand_group_is_covered() -> None:
    """Sanity: workflows + recipes exercise every public subcommand group."""
    groups = {argv[0] for _, argv in _ALL_CALLS if argv}
    required = {"version", "package", "sign", "verify", "reconcile", "preflight"}
    missing = required - groups
    assert not missing, (
        f"No workflow / recipe invokes these data-release subcommand groups: "
        f"{sorted(missing)} — the pinning test only covers what is called."
    )


# ── Secret and flag naming (ADR-locked) ──────────────────────────────────────


def _sign_step_run() -> str:
    """The run body of the step that actually calls ``data-release sign``.

    fix-round-2 B2 split the pack / sign halves into two jobs; this
    walks both so the pinning tests keep working whether a consumer is
    on the pre-fix single-job shape or the post-fix split.
    """
    doc = yaml.safe_load(DATA_RELEASE_WF.read_text(encoding="utf-8"))
    for job_name in ("sign", "package"):
        job = doc["jobs"].get(job_name)
        if not job:
            continue
        for step in job["steps"]:
            run = step.get("run")
            if isinstance(run, str) and "data-release sign" in run:
                return run
    raise AssertionError("No job step with `data-release sign` found")


def _sign_step_env() -> dict[str, str]:
    doc = yaml.safe_load(DATA_RELEASE_WF.read_text(encoding="utf-8"))
    for job_name in ("sign", "package"):
        job = doc["jobs"].get(job_name)
        if not job:
            continue
        for step in job["steps"]:
            run = step.get("run")
            if isinstance(run, str) and "data-release sign" in run:
                return step.get("env") or {}
    raise AssertionError("No job step with `data-release sign` found")


# Legacy aliases for pre-fix-round-2 call sites in this file.
_package_step_run = _sign_step_run
_package_step_env = _sign_step_env


def test_sign_uses_secret_key_flag_not_key() -> None:
    """`data-release sign` is invoked with --secret-key (real flag, ADR §3)."""
    run = _package_step_run()
    assert "data-release sign" in run
    assert "--secret-key" in run, (
        "`data-release sign` takes --secret-key FILE, never --key. See "
        "vig_utils.data_release.cli._add_sign_parser."
    )
    assert re.search(r"data-release sign[^\n]*--key\b", run) is None, (
        "`--key` is not a real flag of `data-release sign`; ADR / CLI use --secret-key."
    )


def test_sign_does_not_use_placeholder_password_env_sentinel() -> None:
    """The MINISIGN_PASSWORD_PASSED=1 placeholder is gone (ADR §3)."""
    run = _package_step_run()
    assert "MINISIGN_PASSWORD_PASSED" not in run, (
        "MINISIGN_PASSWORD_PASSED=1 was a placeholder — the real contract is "
        "`--password-env DATA_SIGNING_KEY_PASSWORD`."
    )


def test_package_step_env_uses_adr_signing_secret_names() -> None:
    """The package step exports DATA_SIGNING_KEY[_PASSWORD], not MINISIGN_* (ADR §3)."""
    env = _package_step_env()
    assert "DATA_SIGNING_KEY" in env, (
        f"package step env missing DATA_SIGNING_KEY (got {sorted(env)}); "
        "ADR §3 locks the signing secret name."
    )
    # Password is optional (the CLI treats it that way via --password-env), but
    # the workflow must either not mention it or pass the canonical name.
    assert "MINISIGN_PRIVATE_KEY" not in env, (
        "MINISIGN_PRIVATE_KEY is the placeholder name; ADR §3 uses DATA_SIGNING_KEY."
    )
    assert "MINISIGN_PASSWORD" not in env, (
        "MINISIGN_PASSWORD is the placeholder name; ADR §3 uses DATA_SIGNING_KEY_PASSWORD."
    )


def test_sign_call_passes_password_env_flag() -> None:
    """The sign call passes --password-env DATA_SIGNING_KEY_PASSWORD."""
    run = _package_step_run()
    assert "--password-env" in run, (
        "sign must be invoked with --password-env NAME so minisign reads the "
        "password from the environment rather than stdin interactively."
    )
    assert "DATA_SIGNING_KEY_PASSWORD" in run


# ── resolve-step invariants ──────────────────────────────────────────────────


def _resolve_state_step_run() -> str:
    doc = yaml.safe_load(DATA_RELEASE_WF.read_text(encoding="utf-8"))
    for step in doc["jobs"]["resolve"]["steps"]:
        if "Compute" in str(step.get("name", "")):
            return step.get("run", "")
    raise AssertionError("No `Compute (tag x release) state` step in resolve job")


def test_resolve_feeds_published_tags_to_version_check() -> None:
    """`data-release version check` is piped a tag list — otherwise 'strictly newer' is a no-op."""
    run = _resolve_state_step_run()
    # Either `… | data-release version check …` or a heredoc / file redirect.
    # Mechanical check: the tags source is produced before the check call.
    assert "git tag --list" in run or "gh api" in run, (
        "resolve must enumerate published data tags (git or gh) before calling "
        "`data-release version check --tag`"
    )
    # And the check must receive them via a pipe or a stdin redirect.
    for match in re.finditer(r"data-release version check[^\n]*", run):
        block = run[max(0, match.start() - 400) : match.end()]
        has_pipe = bool(re.search(r"\|\s*data-release version check", block))
        has_redir = bool(
            re.search(r"data-release version check[^\n]*<", match.group(0))
        )
        assert has_pipe or has_redir, (
            "`data-release version check` reads tags from stdin; the resolve "
            "step must pipe / redirect them in."
        )


def test_resolve_tag_existence_is_http_404_specific() -> None:
    """Tag existence uses the same 404-only classifier as the release lookup."""
    run = _resolve_state_step_run()
    # The release lookup already uses `gh api -i … | head -n1 | awk '{print $2}'`
    # against HTTP codes. The tag lookup must be the same shape: a bare
    # `if gh api … --silent` swallows 403/5xx as "no tag" and would mint a
    # duplicate tag.
    # Count "404" case labels: one for release, one for tag after the fix.
    assert run.count("404)") >= 2, (
        "Tag existence must be 404-specific, same classifier as release "
        "existence (ADR §4 step 2)."
    )


def test_resolve_job_checkout_fetches_tags() -> None:
    """The resolve job's checkout fetches tags so `git tag --list` is populated."""
    doc = yaml.safe_load(DATA_RELEASE_WF.read_text(encoding="utf-8"))
    checkout = next(
        s
        for s in doc["jobs"]["resolve"]["steps"]
        if "actions/checkout@" in str(s.get("uses", ""))
    )
    with_block = checkout.get("with") or {}
    # `fetch-tags: true` or `fetch-depth: 0` both make tags available.
    assert with_block.get("fetch-tags") is True or with_block.get("fetch-depth") == 0, (
        "resolve's checkout must fetch tags: `version check --tag` compares "
        "against the published data tags on stdin."
    )


def test_resolve_reads_version_from_key_value_output() -> None:
    """The resolve step parses `version=<v>` from `data-release version get`.

    A bare ``VERSION=$(data-release version get)`` captures ``version=2026.12.0``,
    not ``2026.12.0``. Either redirect to ``$GITHUB_OUTPUT`` directly (the CLI
    emits the key the output needs) or parse the key=value with awk/cut.
    """
    doc = yaml.safe_load(DATA_RELEASE_WF.read_text(encoding="utf-8"))
    for step in doc["jobs"]["resolve"]["steps"]:
        run = step.get("run", "")
        if "data-release version get" not in run:
            continue
        # Any of three legitimate shapes:
        #   1. `data-release version get >> "$GITHUB_OUTPUT"` (the CLI writes
        #      the exact `version=<v>` the output needs)
        #   2. `data-release version get | awk -F= …`
        #   3. `data-release version get | cut -d= -f2`
        ok = re.search(
            r"data-release version get[^\n]*>>\s*\"?\$GITHUB_OUTPUT", run
        ) or re.search(r"data-release version get[^\n]*\|\s*(awk|cut|sed)", run)
        assert ok, (
            "`data-release version get` writes `version=<v>` to stdout; the "
            "resolve step must either redirect that to $GITHUB_OUTPUT or parse "
            "the key=value, not capture the whole key=value string into $VERSION."
        )
        return
    raise AssertionError("resolve job has no step calling `data-release version get`")


# ── justfile.gh data-bump invariants ─────────────────────────────────────────


def _justfile_data_bump(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    match = re.search(r"\ndata-bump:\n((?:[ \t]+[^\n]*\n)+)", text)
    assert match, f"{path}: no `data-bump:` recipe"
    return match.group(1)


@pytest.mark.parametrize(
    "justfile",
    [JUSTFILE_ROOT, JUSTFILE_DC],
    ids=lambda p: str(p.relative_to(REPO_ROOT)),
)
def test_data_bump_does_not_strip_tag_prefix_before_version_next(
    justfile: Path,
) -> None:
    """`version next` wants tags WITH the prefix (CLI _parse_tag requires it)."""
    body = _justfile_data_bump(justfile)
    # A `sed "s|^${PREFIX}||"` between `git tag --list` and `version next`
    # strips the prefix, so _parse_tag ignores every line.
    pipeline = re.search(
        r"git tag --list[^\n|]*\|(?P<mid>[^\n]*)\|[^\n]*data-release version next",
        body,
    )
    if pipeline is None:
        # Pipeline may be split across lines; also check line-by-line.
        between = re.search(
            r"git tag --list[^\n]*(?P<mid>.*?)data-release version next",
            body,
            flags=re.DOTALL,
        )
        assert between, (
            f"{justfile}: no `git tag --list … | data-release version next` pipeline"
        )
        mid = between.group("mid")
    else:
        mid = pipeline.group("mid")
    assert "sed" not in mid or "^${PREFIX}" not in mid, (
        f"{justfile}: stripping the tag prefix before `version next` makes _parse_tag "
        "ignore every line; pipe raw tags instead."
    )


@pytest.mark.parametrize(
    "justfile",
    [JUSTFILE_ROOT, JUSTFILE_DC],
    ids=lambda p: str(p.relative_to(REPO_ROOT)),
)
def test_data_bump_parses_version_from_key_value(justfile: Path) -> None:
    """`version next` emits `version=<v>\\ntag=<t>` — don't feed that to `version write`."""
    body = _justfile_data_bump(justfile)
    # A bare `NEXT="$(... data-release version next)"` captures the whole
    # key=value pair and `version write` then rejects it as a bad CalVer.
    bad = re.search(r'NEXT="?\$\([^)]*data-release version next\)"?\s*\n', body)
    if bad is None:
        return  # already parses — nothing to pin
    # If the plain command substitution is still there, there must be an awk /
    # cut / sed that pulls the value out of the key=value line.
    extraction_window = body[bad.end() : bad.end() + 400]
    assert re.search(r"awk|cut|sed", extraction_window), (
        f"{justfile}: `version next` emits `version=<v>` + `tag=<t>`; the "
        "recipe must parse the value, not pass the whole key=value string to "
        "`version write`."
    )


# ── Preflight: explicit secret-presence flag, not an env sentinel ────────────


def test_preflight_passes_secret_presence_via_cli_flag() -> None:
    """The preflight step passes DATA_SIGNING_KEY presence via a documented flag.

    Passing the secret's value as an env var in a presence-only job is a #1279
    anti-pattern. The CLI accepts `--secret-present NAME=yes|no` so the
    workflow can carry just the boolean.
    """
    doc = yaml.safe_load(DATA_RELEASE_WF.read_text(encoding="utf-8"))
    pf_step = next(
        s
        for s in doc["jobs"]["preflight"]["steps"]
        if "data-release preflight" in str(s.get("run", ""))
    )
    run = pf_step["run"]
    assert "--secret-present" in run, (
        "preflight must receive secret presence via `--secret-present NAME=…`; "
        "a `*_SET` env in the step is not read by the CLI."
    )
    assert "DATA_SIGNING_KEY" in run
