"""Load and validate a consumer's harness config (ADR-harness §2).

The loader reads, from one source (the working tree or a git ref):

- ``docs/process/harness.yaml`` and ``docs/process/ownership.yaml``;
- ``<tracking.dir>/milestones.yaml`` and the ``tracking.now_source`` file;
- the header lines of every ADR in ``adr.dir`` whose file name matches
  ``adr.name_pattern``.

Only ``harness.yaml`` carries ``contract:``; it selects the schema major of
every file (``schemas/<file>.v<major>.schema.json``), because ``milestones.yaml``
is a bare list and the other files declare no such key. A contract is an integer
major or a quoted ``"major.minor"`` string: YAML reads an unquoted ``1.10`` as the
float 1.1, so a float is rejected rather than guessed.

Every failure is collected into one :class:`ConfigError`; nothing falls back to a
default file or skips a check silently. Defaults for absent keys come from the
schemas' ``default`` keywords, the one place they are written down.
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from importlib.resources import files
from typing import TYPE_CHECKING, Any

import yaml
from jsonschema import Draft202012Validator

from vig_utils.glossary import UniqueLoader
from vig_utils.harness import vocabulary
from vig_utils.harness.errors import ConfigError

if TYPE_CHECKING:
    from vig_utils.harness.source import GitRef, WorkTree

HARNESS_PATH = "docs/process/harness.yaml"
OWNERSHIP_PATH = "docs/process/ownership.yaml"
# Contract major this devkit reads -> newest minor it knows. It reads the current
# major N and N-1; dropping N-1 is a devkit major (§2).
NEWEST_MINOR = {1: 0}
LIVE_STATUSES = ("proposed", "accepted")
_CONTRACT = re.compile(r"(0|[1-9][0-9]*)(?:\.(0|[1-9][0-9]*))?")
_BULLET = re.compile(r"- ([A-Za-z][A-Za-z ]*): (.*)")
_NONE = "—"


class _Loader(UniqueLoader):
    """UniqueLoader that keeps dates as strings, so the schema checks them."""


_Loader.yaml_implicit_resolvers = {
    first: [(tag, rx) for tag, rx in resolvers if tag != "tag:yaml.org,2002:timestamp"]
    for first, resolvers in UniqueLoader.yaml_implicit_resolvers.items()
}


@dataclass(frozen=True)
class Contract:
    """The devkit config contract a file is written against."""

    major: int
    minor: int

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}"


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
    vocabulary: vocabulary.Vocabulary
    ownership: Ownership
    milestones: tuple[Milestone, ...]
    now: dict[str, Any]
    adrs: tuple[Adr, ...]
    warnings: tuple[str, ...]


def _read_yaml(source: WorkTree | GitRef, path: str) -> Any:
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


def _schema(name: str, major: int) -> dict[str, Any]:
    resource = files("vig_utils.harness") / "schemas" / f"{name}.v{major}.schema.json"
    return json.loads(resource.read_text(encoding="utf-8"))


def _json_path(error: Any) -> str:
    return "$" + "".join(
        f"[{part}]" if isinstance(part, int) else f".{part}"
        for part in error.absolute_path
    )


def _schema_errors(path: str, doc: Any, schema: dict[str, Any]) -> list[str]:
    validator = Draft202012Validator(
        schema, format_checker=Draft202012Validator.FORMAT_CHECKER
    )
    messages = []
    for error in validator.iter_errors(doc):
        where, message = _json_path(error), error.message
        if error.validator == "additionalProperties":
            message = _unknown_keys(error.instance, error.schema)
            if re.fullmatch(r"\$\.tracking\.vocabulary\.\w+", where):
                message += "; contract 1 cannot remove or rename a default name"
        messages.append(f"{path}: {where}: {message}")
    return sorted(messages)


def _unknown_keys(instance: dict[str, Any], schema: dict[str, Any]) -> str:
    """One wording for unknown keys, with or without ``x-*`` patterns."""
    patterns = schema.get("patternProperties", {})
    unknown = [
        repr(key)
        for key in instance
        if key not in schema.get("properties", {})
        and not any(re.search(pattern, key) for pattern in patterns)
    ]
    verb = "was" if len(unknown) == 1 else "were"
    return f"Additional properties are not allowed ({', '.join(unknown)} {verb} unexpected)"


def _deref(schema: dict[str, Any], root: dict[str, Any]) -> dict[str, Any] | None:
    ref = schema.get("$ref")
    return root["$defs"][ref.rsplit("/", 1)[-1]] if ref else None


def _fill_defaults(schema: dict[str, Any], value: Any, root: dict[str, Any]) -> None:
    """Fill absent keys from ``default`` keywords, recursing into present mappings."""
    target = _deref(schema, root)
    if target is not None:
        _fill_defaults(target, value, root)
    if not isinstance(value, dict):
        return
    for key, sub in schema.get("properties", {}).items():
        if key not in value and "default" in sub:
            value[key] = copy.deepcopy(sub["default"])
        if key in value:
            _fill_defaults(sub, value[key], root)


def _validated(path: str, doc: Any, name: str, major: int) -> Any:
    schema = _schema(name, major)
    errors = _schema_errors(path, doc, schema)
    if errors:
        raise ConfigError(errors)
    if isinstance(doc, list):
        for item in doc:
            _fill_defaults(schema["items"], item, schema)
    else:
        _fill_defaults(schema, doc, schema)
    return doc


def _parse_contract(value: Any) -> Contract:
    spelled = f"{HARNESS_PATH}: contract: {value!r}"
    if isinstance(value, float):
        raise ConfigError([f'{spelled} is a YAML float; quote it as "{value}"'])
    text = (
        str(value) if isinstance(value, int) and not isinstance(value, bool) else value
    )
    match = _CONTRACT.fullmatch(text) if isinstance(text, str) else None
    if match is None:
        raise ConfigError(
            [f'{spelled} is not an integer major or a quoted "major.minor"']
        )
    return Contract(int(match[1]), int(match[2] or 0))


def _contract_warnings(contract: Contract, spelled: str) -> list[str]:
    """Apply the N and N-1 reading rules (§2); return deprecation warnings."""
    current = max(NEWEST_MINOR)
    reads = f"up to {current}.{NEWEST_MINOR[current]}"
    if contract.major > current or contract.minor > NEWEST_MINOR.get(contract.major, 0):
        raise ConfigError(
            [
                f"{HARNESS_PATH}: contract {spelled} is newer than this devkit (it "
                f"reads {reads}); upgrade devkit"
            ]
        )
    if contract.major not in NEWEST_MINOR:
        majors = ", ".join(str(major) for major in sorted(NEWEST_MINOR))
        raise ConfigError(
            [
                f"{HARNESS_PATH}: contract {spelled} is not read by this devkit (it "
                f"reads {majors})"
            ]
        )
    if contract.major < current:
        return [
            f"{HARNESS_PATH}: contract {contract.major} is deprecated; this devkit "
            f"reads contract {current} and drops {contract.major} in its next major"
        ]
    return []


def _harness_rules(harness: dict[str, Any]) -> list[str]:
    """Cross-key rules the schema cannot state."""
    errors = []
    refcheck = harness["refcheck"]
    for rule, key in (("R5", "probe_index"), ("R8", "settings")):
        if rule in refcheck["rules"] and refcheck[key] is None:
            errors.append(f"refcheck.rules lists {rule} but {key} is not configured")
    try:
        groups = re.compile(harness["adr"]["name_pattern"]).groups
        if groups < 1:
            errors.append("adr.name_pattern: needs a group capturing the ADR number")
    except re.error as error:
        errors.append(f"adr.name_pattern: invalid regex: {error}")
    triage = harness["triage"]
    errors += [
        f"triage.urgency must contain {name!r}"
        for name in vocabulary.RESERVED_URGENCIES
        if name not in triage["urgency"]
    ]
    for concern, urgency in triage["floor"].items():
        if concern not in triage["concerns"]:
            errors.append(
                f"triage.floor: concern {concern!r} is not in triage.concerns"
            )
        if urgency not in triage["urgency"]:
            errors.append(f"triage.floor: urgency {urgency!r} is not in triage.urgency")
    return errors


@dataclass(frozen=True)
class _Harness:
    contract: Contract
    settings: dict[str, Any]
    vocabulary: vocabulary.Vocabulary
    warnings: list[str]


def _load_harness(source: WorkTree | GitRef) -> _Harness:
    doc = _read_yaml(source, HARNESS_PATH)
    if not isinstance(doc, dict) or "contract" not in doc:
        schema = _schema("harness", max(NEWEST_MINOR))
        raise ConfigError(_schema_errors(HARNESS_PATH, doc, schema))
    contract = _parse_contract(doc["contract"])
    warnings = _contract_warnings(contract, str(doc["contract"]))
    harness = _validated(HARNESS_PATH, doc, "harness", contract.major)
    errors = _harness_rules(harness)
    merged = None
    try:
        merged = vocabulary.merge(
            harness["tracking"]["vocabulary"], harness["triage"]["urgency"]
        )
    except ConfigError as error:
        errors += error.errors
    if errors:
        raise ConfigError([f"{HARNESS_PATH}: {message}" for message in errors])
    return _Harness(contract, harness, merged, warnings)


def _load_ownership(source: WorkTree | GitRef, major: int) -> Ownership:
    doc = _validated(
        OWNERSHIP_PATH, _read_yaml(source, OWNERSHIP_PATH), "ownership", major
    )
    unknown = [area for area in doc["area_paths"] if area not in doc["areas"]]
    if unknown:
        raise ConfigError(
            [
                f"{OWNERSHIP_PATH}: area_paths: area {area!r} is not in areas"
                for area in unknown
            ]
        )
    return Ownership(
        areas=tuple(doc["areas"]),
        area_paths={area: tuple(globs) for area, globs in doc["area_paths"].items()},
        **{
            key: tuple(doc[key])
            for key in ("always_allowed", "shared", "paired_tests", "surface")
        },
    )


def _load_milestones(
    source: WorkTree | GitRef, path: str, major: int
) -> tuple[Milestone, ...]:
    doc = _validated(path, _read_yaml(source, path), "milestones", major)
    milestones = tuple(Milestone(m["id"], m["title"], m["backlog"]) for m in doc)
    ids = [m.id for m in milestones]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise ConfigError([f"{path}: duplicate milestone id {i!r}" for i in duplicates])
    return milestones


def _load_now(
    source, path: str, major: int, milestones_path: str, ids: set[str]
) -> dict:
    now = _validated(path, _read_yaml(source, path), "now", major)
    if "milestone" in now and now["milestone"] not in ids:
        raise ConfigError(
            [f"{path}: milestone {now['milestone']!r} is not in {milestones_path}"]
        )
    return now


def parse_adr(path: str, text: str, number: str) -> Adr:
    """Parse the header: the title, then ``- Key: value`` lines up to a blank line.

    Blank lines directly after the title are skipped, so a Markdown-linted file
    whose title is followed by a blank line still has its header read.
    """
    lines = text.splitlines()[1:]
    while lines and not lines[0].strip():
        lines.pop(0)
    header = {}
    for line in lines:
        match = _BULLET.fullmatch(line.rstrip())
        if match is None:
            break
        header[match[1]] = match[2].strip()

    def listed(key: str, values: list[str]) -> tuple[str, ...]:
        return () if header.get(key, _NONE) == _NONE else tuple(values)

    scope = listed("Scope", re.findall(r"`([^`]+)`", header.get("Scope", "")))
    names = re.split(r"[,\s]+", header.get("Areas", "").replace("`", ""))
    areas = listed("Areas", [name for name in names if name])
    return Adr(path, number, header.get("Status", ""), scope, areas)


def _load_adrs(source: WorkTree | GitRef, adr: dict[str, Any]) -> tuple[Adr, ...]:
    pattern = re.compile(adr["name_pattern"])
    adrs = []
    for path in source.list_files(adr["dir"]):
        match = pattern.fullmatch(path.rsplit("/", 1)[-1])
        if match:
            adrs.append(parse_adr(path, source.read(path) or "", match[1]))
    return tuple(adrs)


def load_config(source: WorkTree | GitRef) -> Config:
    """Read and validate every config file from ``source``; fail closed on any error."""
    errors: list[str] = []
    harness = ownership = None
    try:
        harness = _load_harness(source)
    except ConfigError as error:
        errors += error.errors
    try:
        major = harness.contract.major if harness else max(NEWEST_MINOR)
        ownership = _load_ownership(source, major)
    except ConfigError as error:
        errors += error.errors
    if harness is None:
        raise ConfigError(errors)
    contract, tracking = harness.contract, harness.settings["tracking"]
    milestones_path = f"{tracking['dir']}/milestones.yaml"
    milestones = now = adrs = None
    try:
        milestones = _load_milestones(source, milestones_path, contract.major)
        ids = {milestone.id for milestone in milestones}
        now = _load_now(
            source, tracking["now_source"], contract.major, milestones_path, ids
        )
    except ConfigError as error:
        errors += error.errors
    try:
        adrs = _load_adrs(source, harness.settings["adr"])
    except ConfigError as error:
        errors += error.errors
    if errors:
        raise ConfigError(errors)
    return Config(
        contract=contract,
        version=harness.settings["version"],
        harness=harness.settings,
        vocabulary=harness.vocabulary,
        ownership=ownership,
        milestones=milestones,
        now=now,
        adrs=adrs,
        warnings=tuple(harness.warnings),
    )
