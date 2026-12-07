"""The ``data-release`` CLI (vig-os/devkit #1754).

A devkit consumer that opts in to the data-release lane (see
``docs/rfcs/ADR-data-release-lane.md``) publishes CalVer ``YYYY.M.MICRO``
data tags from a scalar in a committed file. This package holds the
lane's tool: a single console script with argparse subparsers covering
the whole ADR §5 contract::

    data-release version {get,next,write,check}
    data-release package <outdir> --version V --tag T --repo R [--min-files N]
    data-release sign <outdir> --secret-key FILE [--password-env VAR] [--pubkey FILE]
    data-release verify <target> [--pubkey FILE] [--offline]
                                 [--extracted DIR] [--partial]
                                 [--json] [--repo R]
    data-release reconcile [--report FILE] [--repo R]
    data-release preflight [--repo R]

Signing uses a committed public key (default
``docs/security/data-signing-key.pub``, overridable with
``DEVKIT_DATA_PUBKEY`` or ``--pubkey``). The signing secret is passed as
a path on disk via ``--secret-key``; the workflow is expected to source
it from ``DATA_SIGNING_KEY`` (with an optional
``DATA_SIGNING_KEY_PASSWORD`` for encrypted keys). A manifest signature
that fails to verify against the committed key fails the job before
anything is uploaded (ADR §3).

Exit codes:

- ``0`` ok.
- ``1`` invariant failure, tampering, or a hard gate (file-count floor,
  size ceiling, path safety, set equality, digest mismatch, replay).
- ``2`` usage or configuration error.
- ``3`` ``verify --partial --extracted DIR`` saw missing but not
  tampered files (the consumer has a partial extraction).

Machine output goes to stdout as ``key=value`` lines ready for
``$GITHUB_OUTPUT``; human messages go to stderr.

Refs: #1754
"""

from __future__ import annotations

from .calver import CheckResult, check_tag, next_version, parse_calver
from .cli import main
from .config import (
    DEFAULT_PUBKEY_PATH,
    DEFAULT_TAG_PREFIX,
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
from .github import gh_download
from .hashing import _sha256_bytes, _sha256_file
from .json_pointer import read_json_pointer, write_json_pointer
from .minisign import sign_manifest, verify_signature
from .package import ARCHIVE_SIZE_CEILING, build_package, format_set_diff
from .preflight import PreflightResult, preflight
from .reconcile import ReconcileResult, reconcile
from .verify import VerifyResult, load_manifest, verify_release

__all__ = [
    "ARCHIVE_SIZE_CEILING",
    "DEFAULT_PUBKEY_PATH",
    "DEFAULT_TAG_PREFIX",
    "PUBKEY_ENV",
    "SIGNING_KEY_ENV",
    "SIGNING_KEY_PASSWORD_ENV",
    "SOURCE_ENV",
    "TAG_PREFIX_ENV",
    "CheckResult",
    "ConfigError",
    "DataReleaseError",
    "IncompleteError",
    "PreflightResult",
    "ReconcileResult",
    "VerifyResult",
    "_sha256_bytes",
    "_sha256_file",
    "build_package",
    "check_tag",
    "format_set_diff",
    "gh_download",
    "load_manifest",
    "main",
    "next_version",
    "parse_calver",
    "preflight",
    "read_json_pointer",
    "reconcile",
    "resolve_pubkey",
    "resolve_repo",
    "resolve_source",
    "resolve_tag_prefix",
    "sign_manifest",
    "verify_release",
    "verify_signature",
    "write_json_pointer",
]
