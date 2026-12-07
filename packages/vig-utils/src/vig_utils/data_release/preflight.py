"""Preflight: what must be true before a release-lane job can start.

Collects every precondition the data-release workflow depends on
(version source resolves, public key committed, signing env wired, the
workflow is ``active``) and returns a :class:`PreflightResult` the CLI
prints as ``key=value`` lines + an exit code.

Refs: #1754
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from . import github as _github
from .calver import parse_calver
from .config import (
    SIGNING_KEY_ENV,
    SIGNING_KEY_PASSWORD_ENV,
    _resolve_pubkey,
    resolve_source,
)
from .errors import DataReleaseError
from .json_pointer import read_json_pointer
from .minisign import _is_valid_minisign_pubkey


def _file_is_tracked_by_git(path: Path) -> bool:
    """Return True when ``git ls-files --error-unmatch`` finds ``path``."""
    try:
        result = subprocess.run(  # noqa: S603, S607
            ["git", "ls-files", "--error-unmatch", str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return False
    return result.returncode == 0


@dataclass(frozen=True)
class PreflightResult:
    pairs: tuple[tuple[str, str], ...]
    reasons: tuple[str, ...]


def _check_version_source(
    source: str | None, pairs: list[tuple[str, str]], reasons: list[str]
) -> None:
    try:
        path, pointer = resolve_source(source)
        value = read_json_pointer(path, pointer)
        parse_calver(value)
    except DataReleaseError as error:
        pairs.append(("version_source", "invalid"))
        reasons.append(str(error))
    else:
        pairs.append(("version_source", "ok"))
        pairs.append(("version", value))


def _check_pubkey(
    pubkey: str | None, pairs: list[tuple[str, str]], reasons: list[str]
) -> None:
    pubkey_path = Path(pubkey) if pubkey else _resolve_pubkey(None)
    if not pubkey_path.is_file():
        pairs.append(("pubkey", "missing"))
        reasons.append(f"Public key file missing: {pubkey_path}")
    elif not _is_valid_minisign_pubkey(pubkey_path):
        pairs.append(("pubkey", "unparsable"))
        reasons.append(f"Public key file does not parse as minisign: {pubkey_path}")
    else:
        pairs.append(("pubkey", "ok"))
    if pubkey_path.is_file():
        tracked = _file_is_tracked_by_git(pubkey_path)
        pairs.append(("pubkey_tracked", "ok" if tracked else "no"))
        if not tracked:
            reasons.append(
                f"Public key is not tracked by git: commit {pubkey_path} "
                "so consumers verify against a committed key"
            )


def _presence_label(name: str, presence: dict[str, bool] | None) -> str:
    """Return ``yes``/``no`` for ``name``, preferring an explicit map entry.

    The workflow passes presence via ``--secret-present NAME=true|false``
    (built from ``secrets.X != ''``) so a preflight step does not need the
    secret value in-shell. The env-var fallback keeps local invocations
    working for a developer who exported the real secret.
    """
    if presence is not None and name in presence:
        return "yes" if presence[name] else "no"
    return "yes" if os.environ.get(name) else "no"


_RELEASE_APP_SECRETS = ("RELEASE_APP_CLIENT_ID", "RELEASE_APP_PRIVATE_KEY")


def _check_signing_env(
    pairs: list[tuple[str, str]],
    reasons: list[str],
    presence: dict[str, bool] | None,
) -> None:
    pairs.append(("signing_key_env", SIGNING_KEY_ENV))
    pairs.append(("signing_key_password_env", SIGNING_KEY_PASSWORD_ENV))
    pairs.append(("signing_key_present", _presence_label(SIGNING_KEY_ENV, presence)))
    # Password is optional; preflight only reports its presence, doesn't fail.
    pairs.append(
        (
            "signing_key_password_present",
            _presence_label(SIGNING_KEY_PASSWORD_ENV, presence),
        )
    )
    # Release App secrets gate the publish job; preflight reports them when
    # the CI passed them in via --secret-present (ADR §4 step 1). A developer
    # running `data-release preflight` locally without those flags only sees
    # the signing-key pair — they can't check App secrets from a shell.
    for name in _RELEASE_APP_SECRETS:
        if presence is not None and name in presence:
            label = "yes" if presence[name] else "no"
            pairs.append((name.lower() + "_present", label))
            if label == "no":
                reasons.append(
                    f"Release App secret missing: {name} is not set (needed "
                    "to push the data tag and open the draft release)"
                )
    # Only fail on an EXPLICIT absence of the signing key: CI passes
    # `--secret-present DATA_SIGNING_KEY=false` when the secret is empty,
    # which lets this step refuse the lane before any ref moves. The env
    # fallback mode (no flags) stays informational — a local developer may
    # not have exported the real key.
    if (
        presence is not None
        and SIGNING_KEY_ENV in presence
        and not presence[SIGNING_KEY_ENV]
    ):
        reasons.append(
            f"Signing secret missing: {SIGNING_KEY_ENV} is not set "
            "(minisign secret key the package job needs)"
        )


def _check_workflow(
    repo: str, pairs: list[tuple[str, str]], reasons: list[str]
) -> None:
    try:
        info = _github._gh_api_json(f"repos/{repo}/actions/workflows/data-release.yml")
        state = info.get("state") if isinstance(info, dict) else None
        pairs.append(("workflow", str(state or "unknown")))
        if state != "active":
            reasons.append(f"Workflow data-release.yml is {state!r}, expected 'active'")
    except _github._GhNotFoundError:
        pairs.append(("workflow", "missing"))
        reasons.append("Workflow data-release.yml not found on repo")
    except _github._GhApiError as error:
        pairs.append(("workflow", "undetermined"))
        reasons.append(f"Could not read workflow state: {error}")


def preflight(
    *,
    source: str | None = None,
    pubkey: str | None = None,
    repo: str | None = None,
    secret_presence: dict[str, bool] | None = None,
) -> PreflightResult:
    """Collect every precondition check for a release-lane job.

    ``secret_presence`` carries the CI-provided ``--secret-present NAME=…``
    flags. When a name is absent from the map, preflight falls back to the
    env var — so a developer running ``data-release preflight`` locally with
    ``DATA_SIGNING_KEY`` exported still sees ``signing_key_present=yes``.
    """
    pairs: list[tuple[str, str]] = []
    reasons: list[str] = []

    _check_version_source(source, pairs, reasons)
    _check_pubkey(pubkey, pairs, reasons)
    _check_signing_env(pairs, reasons, secret_presence)
    if repo:
        _check_workflow(repo, pairs, reasons)

    return PreflightResult(pairs=tuple(pairs), reasons=tuple(reasons))
