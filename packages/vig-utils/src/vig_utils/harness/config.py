"""Load a consumer's harness config from one source (ADR-harness §2).

The loader reads, from the working tree or a git ref (:mod:`.source`):

- ``docs/process/harness.yaml`` and ``docs/process/ownership.yaml``;
- ``<tracking.dir>/milestones.yaml`` and the ``tracking.now_source`` file;
- the header lines of every ADR in ``adr.dir`` whose file name matches
  ``adr.name_pattern``.

Validation against the contract lives in :mod:`.contract`; this module adds the
file I/O, YAML parsing (duplicate keys rejected, dates kept as strings so the
schema checks them), the cross-file rules and the typed :class:`Config`.

Every failure is collected into one :class:`ConfigError`. Files whose location
depends on harness.yaml are read only once harness.yaml is valid.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import yaml

from vig_utils.glossary import UniqueLoader
from vig_utils.harness.contract import (
    HARNESS_PATH,
    NEWEST_MINOR,
    Contract,
    Harness,
    validate_document,
    validate_harness,
)
from vig_utils.harness.errors import ConfigError

if TYPE_CHECKING:
    from vig_utils.harness.source import GitRef, WorkTree
    from vig_utils.harness.vocabulary import Vocabulary

    Source = WorkTree | GitRef

__all__ = [
    "Adr",
    "AdrText",
    "Config",
    "ConfigError",
    "Contract",
    "Milestone",
    "Ownership",
]

OWNERSHIP_PATH = "docs/process/ownership.yaml"
LIVE_STATUSES = ("proposed", "accepted")
_BULLET = re.compile(r"- ([A-Za-z][A-Za-z ]*):\s*(.*)")
_NONE = "—"
# A supersession note (ADR-harness §5, R10): ``> Superseded by ADR-NNNN``,
# directly under the title; refcheck R10 checks its exact form.
SUPERSESSION_NOTE = re.compile(r"> Superseded by \S.*")
# The header keys parse_adr reads; refcheck R10 lets only these change.
HEADER_KEYS = ("Status", "Scope", "Areas")


_BOOL = "tag:yaml.org,2002:bool"
_TIMESTAMP = "tag:yaml.org,2002:timestamp"


class _Loader(UniqueLoader):
    """UniqueLoader with YAML 1.2 booleans that keeps dates as strings.

    YAML 1.1 reads ``on``, ``off``, ``yes`` and ``no`` as booleans, which turns
    the now source's ``waiting: [{key: x, on: owner}]`` into a ``True`` key. Only
    ``true`` and ``false`` (any case) are booleans here; dates stay strings so
    the schema checks them.
    """


_Loader.yaml_implicit_resolvers = {
    first: [(tag, rx) for tag, rx in resolvers if tag not in (_BOOL, _TIMESTAMP)]
    for first, resolvers in UniqueLoader.yaml_implicit_resolvers.items()
}
_Loader.add_implicit_resolver(
    _BOOL, re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"), list("tTfF")
)


@dataclass(frozen=True)
class Milestone:
    """One roadmap entry; ``backlog`` milestones read as the backlog urgency."""

    id: str
    title: str
    backlog: bool


@dataclass(frozen=True)
class Ownership:
    """``ownership.yaml``: the area vocabulary and the globs each area owns."""

    areas: tuple[str, ...]
    area_paths: dict[str, tuple[str, ...]]
    always_allowed: tuple[str, ...]
    shared: tuple[str, ...]
    paired_tests: tuple[str, ...]
    surface: tuple[str, ...]


@dataclass(frozen=True)
class Adr:
    """The header lines of one ADR. Missing lines read as empty; R4/R9 judge them."""

    path: str
    number: str
    status: str
    scope: tuple[str, ...]
    areas: tuple[str, ...]

    @property
    def live(self) -> bool:
        """A proposed or accepted ADR; only live ADRs confer ownership."""
        return self.status in LIVE_STATUSES


@dataclass(frozen=True)
class Config:
    """Validated config. ``harness`` is harness.yaml with every default filled in."""

    contract: Contract
    version: str
    harness: dict[str, Any]
    vocabulary: Vocabulary
    ownership: Ownership
    milestones: tuple[Milestone, ...]
    now: dict[str, Any]
    adrs: tuple[Adr, ...]
    warnings: tuple[str, ...]


def read_yaml(source: Source, path: str) -> Any:
    text = source.read(path)
    if text is None:
        raise ConfigError([f"{path}: not found"])
    loader = _Loader(text)
    try:
        return loader.get_single_data()
    except yaml.YAMLError as error:
        raise ConfigError([f"{path}: invalid YAML: {error}"]) from error
    except ValueError as error:
        raise ConfigError([f"{path}: {error}"]) from error
    finally:
        loader.dispose()


def _load_ownership(source: Source, major: int) -> Ownership:
    doc = read_yaml(source, OWNERSHIP_PATH)
    doc = validate_document("ownership", doc, OWNERSHIP_PATH, major)
    lists = ("always_allowed", "shared", "paired_tests", "surface")
    return Ownership(
        areas=tuple(doc["areas"]),
        area_paths={area: tuple(globs) for area, globs in doc["area_paths"].items()},
        **{key: tuple(doc[key]) for key in lists},
    )


def _load_tracking(
    source: Source, harness: Harness
) -> tuple[tuple[Milestone, ...], dict]:
    """Load milestones.yaml and the now source; ``now.milestone`` must be an id."""
    tracking, major = harness.settings["tracking"], harness.contract.major
    milestones_path = f"{tracking['dir']}/milestones.yaml"
    doc = validate_document(
        "milestones", read_yaml(source, milestones_path), milestones_path, major
    )
    milestones = tuple(Milestone(m["id"], m["title"], m["backlog"]) for m in doc)
    now_path = tracking["now_source"]
    now = validate_document("now", read_yaml(source, now_path), now_path, major)
    if "milestone" in now and now["milestone"] not in {m.id for m in milestones}:
        raise ConfigError(
            [f"{now_path}: milestone {now['milestone']!r} is not in {milestones_path}"]
        )
    return milestones, now


@dataclass(frozen=True)
class AdrText:
    """An ADR's lines split the way :func:`parse_adr` reads them.

    ``header`` maps each header key to its (0-based line, value); a key given
    twice keeps its last line. ``bullets`` lists every header line as
    (0-based line, key), repeats included. ``note`` is the line of a supersession note
    directly under the title, or None. ``body`` is the first line after the
    header, so ``lines[body:]`` is the body.
    """

    lines: tuple[str, ...]
    header: dict[str, tuple[int, str]]
    bullets: tuple[tuple[int, str], ...]
    note: int | None
    body: int


def split_adr(text: str) -> AdrText:
    """Split the title, an optional supersession note, the header and the body.

    The header is the ``- Key: value`` lines after the title, up to the first
    other line. Blank lines directly after the title (or the note) are
    skipped, so a Markdown-linted file whose title is followed by a blank line
    still has its header read.
    """
    lines = tuple(text.splitlines())
    at, note = 1, None
    if len(lines) > 1 and SUPERSESSION_NOTE.fullmatch(lines[1].rstrip()):
        note, at = 1, 2
    while at < len(lines) and not lines[at].strip():
        at += 1
    header, bullets = {}, []
    while at < len(lines):
        match = _BULLET.fullmatch(lines[at].rstrip())
        if match is None:
            break
        header[match[1]] = (at, match[2].strip())
        bullets.append((at, match[1]))
        at += 1
    return AdrText(lines, header, tuple(bullets), note, at)


def parse_adr(path: str, text: str, number: str) -> Adr:
    """Parse the header lines of an ADR (:func:`split_adr`)."""
    header = {key: value for key, (_, value) in split_adr(text).header.items()}

    def listed(key: str, values: list[str]) -> tuple[str, ...]:
        return () if header.get(key, _NONE) == _NONE else tuple(values)

    scope = listed("Scope", re.findall(r"`([^`]+)`", header.get("Scope", "")))
    names = re.split(r"[,\s]+", header.get("Areas", "").replace("`", ""))
    areas = listed("Areas", [name for name in names if name])
    return Adr(path, number, header.get("Status", ""), scope, areas)


def _load_adrs(source: Source, adr: dict[str, Any]) -> tuple[Adr, ...]:
    pattern = re.compile(adr["name_pattern"])
    adrs = []
    for path in source.list_files(adr["dir"]):
        match = pattern.fullmatch(path.rsplit("/", 1)[-1])
        if match:
            adrs.append(parse_adr(path, source.read(path) or "", match[1]))
    return tuple(adrs)


def load_config(source: Source) -> Config:
    """Read and validate every config file from ``source``; fail closed on any error."""
    errors: list[str] = []
    harness = ownership = None
    try:
        harness = validate_harness(read_yaml(source, HARNESS_PATH))
    except ConfigError as error:
        errors += error.errors
    try:
        major = harness.contract.major if harness else max(NEWEST_MINOR)
        ownership = _load_ownership(source, major)
    except ConfigError as error:
        errors += error.errors
    if harness is None:
        raise ConfigError(errors)
    milestones = now = adrs = None
    try:
        milestones, now = _load_tracking(source, harness)
    except ConfigError as error:
        errors += error.errors
    try:
        adrs = _load_adrs(source, harness.settings["adr"])
    except ConfigError as error:
        errors += error.errors
    if errors:
        raise ConfigError(errors)
    return Config(
        contract=harness.contract,
        version=harness.version,
        harness=harness.settings,
        vocabulary=harness.vocabulary,
        ownership=ownership,
        milestones=milestones,
        now=now,
        adrs=adrs,
        warnings=harness.warnings,
    )
