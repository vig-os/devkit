"""Argparse parser and dispatch for ``data-release``.

Every subcommand builds a parser here, delegates to a ``_cmd_*`` adapter
that calls into the lane's domain functions, prints machine output on
stdout and human messages on stderr, and returns the documented process
exit code via :func:`main`.

Refs: #1754
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from .calver import _parse_date, check_tag, next_version, parse_calver
from .config import (
    DEFAULT_PUBKEY_PATH,
    PUBKEY_ENV,
    SIGNING_KEY_ENV,
    SIGNING_KEY_PASSWORD_ENV,
    SOURCE_ENV,
    TAG_PREFIX_ENV,
    resolve_pubkey,
    resolve_repo,
    resolve_source,
    resolve_tag_prefix,
)
from .errors import ConfigError, DataReleaseError, IncompleteError
from .github import verify_tag_via_download
from .hashing import _sha256_bytes
from .json_pointer import read_json_pointer, write_json_pointer
from .minisign import sign_manifest
from .package import build_package
from .preflight import preflight
from .reconcile import ReconcileResult, reconcile, render_reconcile_report
from .verify import VerifyResult, verify_release

if TYPE_CHECKING:
    from collections.abc import Sequence


# Shape-only tag regex (``<prefix><YYYY>.<M>.<MICRO>``). Prefix-independent so
# ``verify <tag>`` and the resolver work with any configured prefix; strict
# CalVer validation happens in :func:`_check_verify_target_prefix`.
_TAG_SHAPE_RE = re.compile(r"\A[^/\s]+-\d{4}\.(?:[1-9]|1[0-2])\.(?:0|[1-9]\d*)\Z")


# ────────────────────────────────────────────────────────────────────────────
# Parser
# ────────────────────────────────────────────────────────────────────────────


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="data-release",
        description=(
            "Manage the data release lane (ADR-data-release-lane). "
            "Subcommand groups: version, package, sign, verify, "
            "reconcile, preflight."
        ),
    )
    subparsers = parser.add_subparsers(dest="group", required=True)

    _add_version_group(subparsers)
    _add_package_parser(subparsers)
    _add_sign_parser(subparsers)
    _add_verify_parser(subparsers)
    _add_reconcile_parser(subparsers)
    _add_preflight_parser(subparsers)

    return parser


def _add_source(sp: argparse.ArgumentParser) -> None:
    sp.add_argument(
        "--source",
        default=None,
        help=(
            "'<repo-relative path>#<RFC 6901 JSON pointer>' (overrides "
            f"${SOURCE_ENV} and .vig-os)"
        ),
    )


def _add_tag_prefix(sp: argparse.ArgumentParser) -> None:
    sp.add_argument(
        "--tag-prefix",
        default=None,
        help=f"Data tag prefix (overrides ${TAG_PREFIX_ENV}; default 'data-')",
    )


def _add_pubkey(sp: argparse.ArgumentParser) -> None:
    sp.add_argument(
        "--pubkey",
        default=None,
        help=(
            f"Public key to verify against (overrides ${PUBKEY_ENV}; "
            f"default: {DEFAULT_PUBKEY_PATH})"
        ),
    )


def _add_version_group(subparsers: argparse._SubParsersAction) -> None:
    """``data-release version {get,next,write,check}``."""
    version = subparsers.add_parser(
        "version",
        help="Read, compute, write or validate the data version",
    )
    version_subs = version.add_subparsers(dest="action", required=True)

    get_p = version_subs.add_parser("get", help="Print the claimed data version")
    _add_source(get_p)

    next_p = version_subs.add_parser(
        "next", help="Print the next data version from stdin tags + file"
    )
    _add_source(next_p)
    _add_tag_prefix(next_p)
    next_p.add_argument(
        "--date",
        default=None,
        help="UTC date YYYYMMDD (default: today)",
    )
    next_p.add_argument(
        "--tombstoned",
        default=None,
        help="Optional path to a newline list of tombstoned tag names",
    )

    write_p = version_subs.add_parser(
        "write", help="Rewrite the file scalar to <version>"
    )
    write_p.add_argument("value", help="New CalVer value, e.g. 2026.12.0")
    _add_source(write_p)

    check_p = version_subs.add_parser(
        "check",
        help=(
            "Validate a tag against the file and the other published data tags on stdin"
        ),
    )
    check_p.add_argument("--tag", required=True, help="The tag to validate")
    _add_source(check_p)
    _add_tag_prefix(check_p)
    check_p.add_argument(
        "--today",
        default=None,
        help="UTC date YYYYMMDD for the stale-month check (default: today)",
    )


def _add_package_parser(subparsers: argparse._SubParsersAction) -> None:
    """``data-release package <outdir> --version V --tag T --repo R``."""
    p = subparsers.add_parser(
        "package",
        help="Build the deterministic tar.zst and canonical MANIFEST.json",
    )
    p.add_argument("outdir", help="Output directory (holds payload/ already)")
    p.add_argument("--version", required=True, help="CalVer version (e.g. 2026.12.0)")
    p.add_argument("--tag", required=True, help="Full data tag (prefix + version)")
    p.add_argument("--repo", required=True, help="owner/name (archive stem = name)")
    p.add_argument(
        "--min-files",
        type=int,
        default=1,
        help="Minimum number of payload files to accept (default: 1)",
    )
    _add_tag_prefix(p)
    p.add_argument(
        "--commit",
        default=None,
        help=(
            "Source git sha1 recorded in MANIFEST.json so landing can "
            "trace the archive back to its source tree (default: "
            "`git rev-parse HEAD` in the cwd, omitted when not a repo)"
        ),
    )


def _add_sign_parser(subparsers: argparse._SubParsersAction) -> None:
    """``data-release sign <outdir> --secret-key FILE``."""
    p = subparsers.add_parser(
        "sign",
        help="Sign MANIFEST.json with minisign and self-verify against the committed key",
    )
    p.add_argument("outdir", help="Directory containing the built MANIFEST.json")
    p.add_argument(
        "--secret-key",
        required=True,
        help=(
            "Path to the minisign secret key file (CI sources this from "
            f"${SIGNING_KEY_ENV})"
        ),
    )
    p.add_argument(
        "--password-env",
        default=None,
        help=(
            "Env var carrying the key password (defaults to feeding none; "
            f"CI uses ${SIGNING_KEY_PASSWORD_ENV})"
        ),
    )
    p.add_argument(
        "--pubkey",
        default=None,
        help=(
            "Public key to verify against after signing (overrides "
            f"${PUBKEY_ENV}; default: {DEFAULT_PUBKEY_PATH})"
        ),
    )


def _add_verify_parser(subparsers: argparse._SubParsersAction) -> None:
    """``data-release verify <target>``."""
    p = subparsers.add_parser(
        "verify",
        help=(
            "Verify a release bundle (dir, archive or data-tag) against the "
            "manifest, archives and committed public key"
        ),
    )
    p.add_argument(
        "target",
        help=(
            "A directory holding the built assets, a path to an archive "
            "(the archive is compared to the manifest in its sibling), or "
            "a data tag (e.g. 'data-2026.12.0') to resolve via GitHub"
        ),
    )
    _add_pubkey(p)
    _add_tag_prefix(p)
    p.add_argument(
        "--repo",
        default=None,
        help=(
            "owner/name; required for a tag target when no git remote and "
            "no $GITHUB_REPOSITORY is set"
        ),
    )
    p.add_argument(
        "--offline",
        action="store_true",
        help="Never attempt a network fetch; a tag target then fails fast",
    )
    p.add_argument(
        "--extracted",
        default=None,
        help="Verify this extracted tree against the manifest instead of the archive",
    )
    p.add_argument(
        "--partial",
        action="store_true",
        help=(
            "With --extracted, missing files exit 3 (incomplete) rather "
            "than 1 (tampered); tampered files always exit 1"
        ),
    )
    p.add_argument(
        "--json",
        action="store_true",
        help="Emit a JSON result on stdout instead of key=value lines",
    )


def _add_reconcile_parser(subparsers: argparse._SubParsersAction) -> None:
    """``data-release reconcile [--report FILE] [--tag TAG] [--repo R]``."""
    p = subparsers.add_parser(
        "reconcile",
        help=(
            "Check that the version claimed on the default branch is "
            "published, complete and verified"
        ),
    )
    p.add_argument(
        "--repo",
        default=None,
        help="owner/name (default: resolved from $GITHUB_REPOSITORY or git remote)",
    )
    _add_source(p)
    _add_tag_prefix(p)
    _add_pubkey(p)
    p.add_argument(
        "--tag",
        default=None,
        help=(
            "Check this exact tag instead of the version claimed on the "
            "default branch (used by the ``landed`` workflow job right "
            "after publish, where the file on main has not yet caught up)"
        ),
    )
    p.add_argument(
        "--report",
        default=None,
        help="Write a markdown report for the tracking issue to this path",
    )


def _add_preflight_parser(subparsers: argparse._SubParsersAction) -> None:
    """``data-release preflight [--repo R]``."""
    p = subparsers.add_parser(
        "preflight",
        help="Check every precondition for a release-lane job",
    )
    p.add_argument(
        "--repo",
        default=None,
        help="owner/name; when set, the workflow's 'state' is checked too",
    )
    # Reuse the shared ``--source`` and ``--pubkey`` declarations so a help
    # text / validation change to the helpers reaches preflight too
    # (fix-round-2 S7: C7 leftover was a hand-declared duplicate pair).
    _add_source(p)
    _add_pubkey(p)
    # Presence-only secret gating (#1279): the preflight step is scoped to
    # 'are the secrets wired?', not 'what are they?'. Workflows pass each
    # secret's presence as NAME=true|false (built from `secrets.X != ''`)
    # instead of exporting the value into a preflight shell.
    p.add_argument(
        "--secret-present",
        action="append",
        default=[],
        metavar="NAME=true|false",
        dest="secret_present",
        help=(
            "Mark a secret as present / absent without exposing its value. "
            "Repeat per secret. Overrides the env-lookup fallback for that "
            "name. Known names: DATA_SIGNING_KEY, DATA_SIGNING_KEY_PASSWORD, "
            "RELEASE_APP_CLIENT_ID, RELEASE_APP_PRIVATE_KEY."
        ),
    )


# ────────────────────────────────────────────────────────────────────────────
# Shared helpers
# ────────────────────────────────────────────────────────────────────────────


def _today() -> str:
    return datetime.now(UTC).strftime("%Y%m%d")


def _read_lines(stream: object) -> list[str]:
    return [line.rstrip("\n").rstrip("\r") for line in stream if line.strip()]


def _read_tombstones(path_str: str | None) -> list[str]:
    if path_str is None:
        return []
    path = Path(path_str)
    if not path.exists():
        raise ConfigError(f"--tombstoned file does not exist: {path}")
    return [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _emit_kv(pairs: dict[str, object] | list[tuple[str, object]]) -> None:
    """Print ``key=value`` lines in order. Values are rendered with ``str``."""
    items = pairs.items() if isinstance(pairs, dict) else pairs
    for key, value in items:
        print(f"{key}={value}")


# ────────────────────────────────────────────────────────────────────────────
# version subcommands
# ────────────────────────────────────────────────────────────────────────────


def _cmd_get(args: argparse.Namespace) -> int:
    path, pointer = resolve_source(args.source)
    value = read_json_pointer(path, pointer)
    parse_calver(value)  # validate spelling
    print(f"version={value}")
    return 0


def _cmd_next(args: argparse.Namespace) -> int:
    path, pointer = resolve_source(args.source)
    tag_prefix = resolve_tag_prefix(args.tag_prefix)
    try:
        file_value = read_json_pointer(path, pointer)
    except ConfigError:
        raise
    except DataReleaseError:
        file_value = None  # file may not yet carry a version
    tags = _read_lines(sys.stdin)
    tombstoned = _read_tombstones(args.tombstoned)
    date = args.date or _today()
    nxt = next_version(
        file_value=file_value,
        tags=tags,
        date=date,
        tag_prefix=tag_prefix,
        tombstoned=tombstoned,
    )
    _emit_kv([("version", nxt), ("tag", f"{tag_prefix}{nxt}")])
    return 0


def _cmd_write(args: argparse.Namespace) -> int:
    path, pointer = resolve_source(args.source)
    write_json_pointer(path, pointer, args.value)
    print(f"version={args.value}")
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    path, pointer = resolve_source(args.source)
    tag_prefix = resolve_tag_prefix(args.tag_prefix)
    file_value = read_json_pointer(path, pointer)
    today = _parse_date(args.today or _today())
    tags = _read_lines(sys.stdin)
    result = check_tag(
        tag=args.tag,
        file_value=file_value,
        tags=tags,
        tag_prefix=tag_prefix,
        today=today,
    )
    for warning in result.warnings:
        print(f"WARNING: {warning}", file=sys.stderr)
    if not result.ok:
        print(f"ERROR: {result.reason}", file=sys.stderr)
        return 1
    _emit_kv(
        [
            ("version", args.tag[len(tag_prefix) :]),
            ("tag", args.tag),
        ]
    )
    return 0


# ────────────────────────────────────────────────────────────────────────────
# package / sign
# ────────────────────────────────────────────────────────────────────────────


def _detect_head_sha() -> str | None:
    """Return ``git rev-parse HEAD`` for the cwd or ``None`` outside a repo."""
    import subprocess as _sp  # local import keeps the dispatch module lean

    try:
        result = _sp.run(  # noqa: S603, S607 -- git on PATH, argv is literal
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return None
    if result.returncode != 0:
        return None
    sha = result.stdout.strip()
    return sha or None


def _cmd_package(args: argparse.Namespace) -> int:
    outdir = Path(args.outdir)
    tag_prefix = resolve_tag_prefix(args.tag_prefix)
    commit = args.commit if args.commit is not None else _detect_head_sha()
    manifest = build_package(
        outdir,
        version=args.version,
        tag=args.tag,
        repo=args.repo,
        min_files=args.min_files,
        tag_prefix=tag_prefix,
        commit=commit,
    )
    manifest_bytes = (outdir / "MANIFEST.json").read_bytes()
    archive = manifest["archives"][0]
    pairs: list[tuple[str, object]] = [
        ("version", manifest["version"]),
        ("tag", manifest["tag"]),
        ("archive", archive["name"]),
        ("archive_sha256", archive["sha256"]),
        ("archive_size", archive["size"]),
        ("file_count", manifest["file_count"]),
        ("manifest_sha256", _sha256_bytes(manifest_bytes)),
    ]
    if "commit" in manifest:
        pairs.append(("commit", manifest["commit"]))
    _emit_kv(pairs)
    return 0


def _cmd_sign(args: argparse.Namespace) -> int:
    outdir = Path(args.outdir)
    sig = sign_manifest(
        outdir,
        secret_key=args.secret_key,
        pubkey=args.pubkey,
        password_env=args.password_env,
    )
    _emit_kv([("signature", "ok"), ("signature_path", sig)])
    return 0


# ────────────────────────────────────────────────────────────────────────────
# verify
# ────────────────────────────────────────────────────────────────────────────


def _resolve_verify_target(
    target: str, *, tag_prefix: str
) -> tuple[Path | None, Path | None, Path | None, str | None]:
    """Turn ``target`` into ``(manifest, sig, archive_dir, expected_tag)``.

    A directory holds every asset; an archive path pairs with its
    sibling ``MANIFEST.json`` / ``.minisig``; a ``<prefix>…`` tag asks
    the caller (``_verify_tag_target``) to download the bundle. Any
    tag whose shape matches ``<prefix>YYYY.M.MICRO`` is accepted so
    repos that reconfigured ``DEVKIT_DATA_TAG_PREFIX`` do not break.
    The old hard-coded ``data-`` regex was cli.py C1.
    """
    path = Path(target)
    if path.is_dir():
        return (
            path / "MANIFEST.json",
            path / "MANIFEST.json.minisig",
            path,
            None,
        )
    if path.is_file():
        parent = path.parent
        return (
            parent / "MANIFEST.json",
            parent / "MANIFEST.json.minisig",
            parent,
            None,
        )
    if target.startswith(tag_prefix) and _TAG_SHAPE_RE.match(target):
        return (None, None, None, target)
    raise ConfigError(
        f"verify target not found and is not a '{tag_prefix}YYYY.M.MICRO' tag: {target}"
    )


def _format_verify_result(result: VerifyResult, use_json: bool) -> str:
    if use_json:
        return (
            json.dumps(
                {
                    "status": result.status,
                    "tag": result.tag,
                    "version": result.version,
                    "manifest_sha256": result.manifest_sha256,
                    "files_verified": list(result.files_verified),
                    "missing": list(result.missing),
                },
                sort_keys=True,
                indent=2,
            )
            + "\n"
        )
    return (
        f"status={result.status}\n"
        f"tag={result.tag}\n"
        f"version={result.version}\n"
        f"manifest_sha256={result.manifest_sha256}\n"
        f"files_verified={len(result.files_verified)}\n"
    )


def _verify_tag_target(
    expected_tag: str, pubkey_path: Path, args: argparse.Namespace
) -> VerifyResult:
    """Download the release behind a tag and verify it in a temp dir."""
    if args.offline:
        raise ConfigError(
            f"--offline forbids a tag target ({expected_tag}); point "
            "verify at a directory or archive instead"
        )
    repo = resolve_repo(args.repo)
    workdir = Path(tempfile.mkdtemp(prefix="data-release-verify-"))
    try:
        return verify_tag_via_download(
            expected_tag, repo=repo, pubkey=pubkey_path, workdir=workdir
        )
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _check_verify_flags(args: argparse.Namespace, is_tag_target: bool) -> None:
    """Refuse incompatible ``verify`` flag combinations with exit 2.

    Before the fix, ``verify <tag>`` silently swallowed ``--extracted`` /
    ``--partial`` (there is no local tree yet), and ``--partial`` without
    ``--extracted`` fell through to the archive walker which never emits
    the ``incomplete`` status. Both are now usage errors.
    """
    if is_tag_target and args.extracted is not None:
        raise ConfigError(
            "--extracted is only meaningful for a directory or archive "
            "target, not a tag target; download the bundle first"
        )
    if is_tag_target and args.partial:
        raise ConfigError("--partial is only meaningful for an --extracted tree")
    if args.partial and args.extracted is None:
        raise ConfigError(
            "--partial requires --extracted; a '--partial' result is "
            "only emitted when hashing an on-disk tree"
        )
    if args.extracted is not None:
        extracted = Path(args.extracted)
        if not extracted.is_dir():
            raise ConfigError(f"--extracted directory does not exist: {extracted}")


def _cmd_verify(args: argparse.Namespace) -> int:
    tag_prefix = resolve_tag_prefix(args.tag_prefix)
    manifest_path, sig_path, archive_dir, expected_tag = _resolve_verify_target(
        args.target, tag_prefix=tag_prefix
    )
    _check_verify_flags(args, is_tag_target=expected_tag is not None)
    pubkey_path = Path(args.pubkey) if args.pubkey else resolve_pubkey(None)
    if expected_tag is not None:
        result = _verify_tag_target(expected_tag, pubkey_path, args)
    else:
        assert manifest_path is not None  # for type narrowing
        assert sig_path is not None
        assert archive_dir is not None
        target_path = Path(args.target)
        # Honour ``--repo`` for a local target (fix-round-2 S3): the tag
        # path already enforces ``expected_repo`` via resolve_repo; a
        # directory / archive target has no implicit source of ``repo``,
        # so we pass the flag through verbatim when set.
        expected_repo = args.repo if getattr(args, "repo", None) else None
        result = verify_release(
            manifest_path=manifest_path,
            sig_path=sig_path,
            archive_dir=archive_dir,
            pubkey=pubkey_path,
            expected_tag=None,
            expected_repo=expected_repo,
            extracted=Path(args.extracted) if args.extracted else None,
            partial=args.partial,
            archive_target=target_path if target_path.is_file() else None,
        )
    print(_format_verify_result(result, args.json), end="")
    if result.status == "incomplete":
        if result.missing:
            print(
                f"missing: {', '.join(result.missing)}",
                file=sys.stderr,
            )
        return 3
    return 0


# ────────────────────────────────────────────────────────────────────────────
# reconcile / preflight
# ────────────────────────────────────────────────────────────────────────────


def _write_reconcile_report(path_str: str | None, result: ReconcileResult) -> None:
    if path_str:
        Path(path_str).write_text(render_reconcile_report(result), encoding="utf-8")


def _cmd_reconcile(args: argparse.Namespace) -> int:
    repo = resolve_repo(args.repo)
    try:
        result = reconcile(
            repo=repo,
            source=args.source,
            tag_prefix=args.tag_prefix,
            pubkey=args.pubkey,
            tag=args.tag,
        )
    except DataReleaseError as error:
        placeholder = ReconcileResult(
            status="undetermined",
            tag=args.tag or "<unknown>",
            reasons=(str(error),),
        )
        _write_reconcile_report(args.report, placeholder)
        # Always emit the machine ``status=`` line even in the exception
        # path so a downstream workflow step can read it without special-
        # casing "the job crashed" (fix-round-1 F7).
        _emit_kv([("status", placeholder.status), ("tag", placeholder.tag)])
        raise
    _write_reconcile_report(args.report, result)
    for warning in result.warnings:
        print(f"WARNING: {warning}", file=sys.stderr)
    for reason in result.reasons:
        print(f"ERROR: {reason}", file=sys.stderr)
    _emit_kv([("status", result.status), ("tag", result.tag)])
    if result.status == "ok":
        return 0
    return 1


def _parse_secret_presence(items: list[str]) -> dict[str, bool]:
    """Parse ``--secret-present NAME=true|false`` repeats into a map.

    The workflow builds each ``true``/``false`` from ``secrets.X != ''`` so
    this only has to accept those literals; anything else is a usage error.
    """
    out: dict[str, bool] = {}
    for raw in items:
        if "=" not in raw:
            raise ConfigError(f"--secret-present expects NAME=true|false, got {raw!r}")
        name, _, value = raw.partition("=")
        name = name.strip()
        value_norm = value.strip().lower()
        if not name:
            raise ConfigError(f"--secret-present {raw!r}: empty secret name")
        if value_norm not in {"true", "false"}:
            raise ConfigError(
                f"--secret-present {raw!r}: value must be 'true' or 'false' "
                "(built from `secrets.NAME != ''` in the workflow)"
            )
        out[name] = value_norm == "true"
    return out


def _cmd_preflight(args: argparse.Namespace) -> int:
    presence = _parse_secret_presence(args.secret_present)
    result = preflight(
        source=args.source,
        pubkey=args.pubkey,
        repo=args.repo,
        secret_presence=presence,
    )
    _emit_kv(list(result.pairs))
    for reason in result.reasons:
        print(f"ERROR: {reason}", file=sys.stderr)
    return 0 if not result.reasons else 1


# ────────────────────────────────────────────────────────────────────────────
# Dispatch
# ────────────────────────────────────────────────────────────────────────────


# Groups with a single action pass through ``action=None`` from argparse;
# the lookup key uses an empty string so the table stays uniform.
_ACTIONS = {
    ("version", "get"): _cmd_get,
    ("version", "next"): _cmd_next,
    ("version", "write"): _cmd_write,
    ("version", "check"): _cmd_check,
    ("package", None): _cmd_package,
    ("sign", None): _cmd_sign,
    ("verify", None): _cmd_verify,
    ("reconcile", None): _cmd_reconcile,
    ("preflight", None): _cmd_preflight,
}


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    # Treat argparse's own SystemExit on missing/unknown subcommand as
    # exit-code 2 (usage error), matching the module's exit-code contract.
    # A real ``--help`` still exits 0 via SystemExit; we honour that too.
    try:
        args = parser.parse_args(argv)
    except SystemExit as error:
        # argparse already printed usage or help text on stderr/stdout.
        code = error.code
        return code if isinstance(code, int) else 2
    action = getattr(args, "action", None)
    handler = _ACTIONS.get((args.group, action))
    if handler is None:  # pragma: no cover -- argparse rejects first
        parser.error(f"unknown command: {args.group} {action}")
    try:
        return handler(args)
    except ConfigError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    except IncompleteError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 3
    except DataReleaseError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
