"""Exception hierarchy for the data-release lane.

Each subclass pairs with a documented process exit code:

- :class:`DataReleaseError` -> ``1`` (invariant failure, tampering, hard
  gate)
- :class:`ConfigError`       -> ``2`` (usage or configuration error; the
  operation never ran)
- :class:`IncompleteError`   -> ``3`` (``verify --partial --extracted DIR``
  saw missing but not tampered files)

The CLI dispatcher in :mod:`vig_utils.data_release.cli` is the only place
that maps these classes back to exit codes.

Refs: #1754
"""

from __future__ import annotations


class DataReleaseError(Exception):
    """A data-release operation hit an invariant it refuses to cross."""


class ConfigError(DataReleaseError):
    """Usage or configuration is wrong; the operation never ran."""


class IncompleteError(DataReleaseError):
    """``verify --partial`` found missing-but-not-tampered members.

    Mapped to exit code ``3`` by :func:`vig_utils.data_release.cli.main`.
    """


class TransientDownloadError(DataReleaseError):
    """A download failed with an HTTP 5xx or a network error.

    Reserved for :func:`vig_utils.data_release.github.gh_download` so the
    reconcile layer can distinguish "API transiently down" (undetermined,
    exit 2) from "release is missing an asset" (violated, exit 1). A 404
    is still a :class:`DataReleaseError` because an archive named in a
    signed manifest but not served by the Release is the invariant-break
    we want to flag red (fix-round-2 S5).
    """
