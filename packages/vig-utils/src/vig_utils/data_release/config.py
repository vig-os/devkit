"""Configuration resolution: ``.vig-os`` manifest, env vars and git.

The data-release CLI reads four knobs from three places: the
``--source``, ``--tag-prefix``, ``--pubkey`` and ``--repo`` command-line
flags (highest precedence), the matching environment variables and,
finally, the ``.vig-os`` file in the working tree (lowest). Signing
secrets are passed as a path via ``--secret-key`` and sourced from
``DATA_SIGNING_KEY`` by the workflow; ``DATA_SIGNING_KEY_PASSWORD``
carries the optional key password.

Refs: #1754
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
from pathlib import Path

from .errors import ConfigError

DEFAULT_TAG_PREFIX = "data-"
SOURCE_ENV = "DEVKIT_DATA_VERSION_SOURCE"
TAG_PREFIX_ENV = "DEVKIT_DATA_TAG_PREFIX"
PUBKEY_ENV = "DEVKIT_DATA_PUBKEY"
DEFAULT_PUBKEY_PATH = "docs/security/data-signing-key.pub"
SIGNING_KEY_ENV = "DATA_SIGNING_KEY"
SIGNING_KEY_PASSWORD_ENV = "DATA_SIGNING_KEY_PASSWORD"


def _manifest_value(key: str, root: Path | None = None) -> str:
    """Read ``key`` from ``.vig-os`` in ``root`` (default cwd).

    Shaped like ``vig_utils.typst_guard.manifest_value`` (quoted values
    supported via ``shlex``) but with ``comments=False``: a '#' in the
    value is a JSON pointer separator, not a comment start. A whole-line
    shell comment is still skipped. Kept local rather than imported from
    ``typst_guard`` so that module's Typst imports stay out of the data
    lane's dependency set.
    """
    manifest = (root or Path.cwd()) / ".vig-os"
    if not manifest.exists():
        return ""
    for line in manifest.read_text(encoding="utf-8").splitlines():
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith(key + "="):
            value = stripped.split("=", 1)[1]
            return " ".join(shlex.split(value, comments=False))
    return ""


def resolve_source(flag: str | None, root: Path | None = None) -> tuple[Path, str]:
    """Resolve ``<path>#<pointer>`` from ``--source`` > env > ``.vig-os``.

    Returns the path (as a ``Path`` relative to ``root`` / cwd) and the
    RFC 6901 pointer string.
    """
    raw = flag or os.environ.get(SOURCE_ENV) or _manifest_value(SOURCE_ENV, root=root)
    if not raw:
        raise ConfigError(
            f"{SOURCE_ENV} is not set (pass --source, export the env var, "
            "or add it to .vig-os)"
        )
    if "#" not in raw:
        raise ConfigError(
            f"{SOURCE_ENV}={raw!r}: expected '<repo-relative path>#"
            "<RFC 6901 JSON pointer>' (e.g. 'data/catalog.json#/data_version')"
        )
    path_str, pointer = raw.split("#", 1)
    if not path_str or not pointer:
        raise ConfigError(
            f"{SOURCE_ENV}={raw!r}: path and pointer must both be non-empty"
        )
    if not pointer.startswith("/"):
        raise ConfigError(
            f"{SOURCE_ENV}={raw!r}: JSON pointer must start with '/' (RFC 6901)"
        )
    path = (
        (root or Path.cwd()) / path_str
        if Path(path_str).is_absolute() is False
        else Path(path_str)
    )
    # Use a repo-relative path verbatim when no root is given.
    if root is None and not Path(path_str).is_absolute():
        path = Path(path_str)
    return path, pointer


def resolve_tag_prefix(flag: str | None, root: Path | None = None) -> str:
    """Resolve the data tag prefix from ``--tag-prefix`` > env > ``.vig-os``."""
    value = (
        flag
        or os.environ.get(TAG_PREFIX_ENV)
        or _manifest_value(TAG_PREFIX_ENV, root=root)
    )
    return value or DEFAULT_TAG_PREFIX


def resolve_pubkey(flag: str | None, root: Path | None = None) -> Path:
    """Resolve the committed public key path.

    Precedence: ``--pubkey`` > ``DEVKIT_DATA_PUBKEY`` >
    ``docs/security/data-signing-key.pub`` under ``root`` / cwd.
    """
    raw = flag or os.environ.get(PUBKEY_ENV) or DEFAULT_PUBKEY_PATH
    path = Path(raw)
    if not path.is_absolute():
        path = (root or Path.cwd()) / path
    return path


# Legacy underscored alias retained so pre-#1754 consumers that reached into
# the private name keep working; the preferred spelling is ``resolve_pubkey``.
_resolve_pubkey = resolve_pubkey


def resolve_repo(flag: str | None) -> str:
    """Resolve ``owner/name`` from ``--repo`` > ``GITHUB_REPOSITORY`` > git remote."""
    if flag:
        return flag
    env = os.environ.get("GITHUB_REPOSITORY")
    if env:
        return env
    try:
        result = subprocess.run(  # noqa: S603, S607 -- git on PATH
            ["git", "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as error:
        raise ConfigError(
            "Could not resolve repo: pass --repo or export GITHUB_REPOSITORY"
        ) from error
    if result.returncode != 0:
        raise ConfigError(
            "Could not resolve repo: pass --repo or export GITHUB_REPOSITORY"
        )
    url = result.stdout.strip()
    match = re.search(r"[:/]([^:/]+/[^:/]+?)(?:\.git)?\Z", url)
    if not match:
        raise ConfigError(
            f"Could not parse owner/name from git remote {url!r}: pass --repo"
        )
    return match.group(1)


# Legacy underscored alias retained for symmetry with ``resolve_pubkey``.
_resolve_repo = resolve_repo
