"""Validate harness config documents against the config contract (ADR-harness §2).

This module works on parsed documents and does no I/O; the loader that reads the
files from the working tree or a git ref builds on it.

- Only ``harness.yaml`` carries ``contract:``. Its major selects the schema of
  every config file (``schemas/<file>.v<major>.schema.json``): ``milestones.yaml``
  is a bare list and the other files declare no such key.
- A contract is an integer major or a quoted ``"major.minor"`` string. YAML reads
  an unquoted ``1.10`` as the float 1.1, so a float is rejected, not guessed.
- devkit reads contract major N and N-1; N-1 validates with a deprecation
  warning. A newer major or minor than this devkit knows is an error.
- Unknown keys fail, except top-level ``x-*`` mappings and ``deliver.settings``.
- Absent keys take the schemas' ``default`` keywords, the one place defaults are
  written down. Every finding is collected into one :class:`ConfigError`.
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator

from vig_utils.harness import vocabulary
from vig_utils.harness.errors import ConfigError

HARNESS_PATH = "docs/process/harness.yaml"
# Contract major this devkit reads -> newest minor it knows. It reads the current
# major N and N-1; dropping N-1 is a devkit major (§2).
NEWEST_MINOR = {1: 0}
_CONTRACT = re.compile(r"(0|[1-9][0-9]*)(?:\.(0|[1-9][0-9]*))?")


@dataclass(frozen=True)
class Contract:
    """The devkit config contract a file is written against."""

    major: int
    minor: int

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}"


@dataclass(frozen=True)
class Harness:
    """A valid harness.yaml: ``settings`` has every default filled in."""

    contract: Contract
    version: str
    settings: dict[str, Any]
    vocabulary: vocabulary.Vocabulary
    warnings: tuple[str, ...]


def schema(name: str, major: int) -> dict[str, Any]:
    """Return the packaged schema of one config file at one contract major."""
    resource = files("vig_utils.harness") / "schemas" / f"{name}.v{major}.schema.json"
    return json.loads(resource.read_text(encoding="utf-8"))


def _json_path(error: Any) -> str:
    return "$" + "".join(
        f"[{part}]" if isinstance(part, int) else f".{part}"
        for part in error.absolute_path
    )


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


def schema_errors(path: str, doc: Any, schema: dict[str, Any]) -> list[str]:
    """Every finding of ``doc`` against ``schema``, sorted, each prefixed with ``path``."""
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


def _fill_defaults(schema: dict[str, Any], value: Any, root: dict[str, Any]) -> None:
    """Fill absent keys from ``default`` keywords, recursing into present mappings."""
    ref = schema.get("$ref")
    if ref:
        _fill_defaults(root["$defs"][ref.rsplit("/", 1)[-1]], value, root)
    if not isinstance(value, dict):
        return
    for key, sub in schema.get("properties", {}).items():
        if key not in value and "default" in sub:
            value[key] = copy.deepcopy(sub["default"])
        if key in value:
            _fill_defaults(sub, value[key], root)


def _validated(path: str, doc: Any, name: str, major: int) -> Any:
    """Schema-validate ``doc``; return a copy with its defaults filled in."""
    file_schema = schema(name, major)
    errors = schema_errors(path, doc, file_schema)
    if errors:
        raise ConfigError(errors)
    doc = copy.deepcopy(doc)
    for item in doc if isinstance(doc, list) else [doc]:
        root = file_schema["items"] if isinstance(doc, list) else file_schema
        _fill_defaults(root, item, file_schema)
    return doc


def parse_contract(value: Any, path: str = HARNESS_PATH) -> Contract:
    """Parse ``contract:`` as written: an int major or a quoted "major.minor"."""
    spelled = f"{path}: contract: {value!r}"
    if isinstance(value, float):
        raise ConfigError([f'{spelled} is a YAML float; quote it as "{value}"'])
    if isinstance(value, int) and not isinstance(value, bool):
        value = str(value)
    match = _CONTRACT.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        raise ConfigError(
            [f'{spelled} is not an integer major or a quoted "major.minor"']
        )
    return Contract(int(match[1]), int(match[2] or 0))


def contract_warnings(
    contract: Contract, spelled: str, path: str = HARNESS_PATH
) -> list[str]:
    """Apply the N and N-1 reading rules (§2); return deprecation warnings."""
    current = max(NEWEST_MINOR)
    newer = (
        f"{path}: contract {spelled} is newer than this devkit (it reads up to "
        f"{current}.{NEWEST_MINOR[current]}); upgrade devkit"
    )
    if contract.major > current:
        raise ConfigError([newer])
    if contract.major not in NEWEST_MINOR:
        majors = ", ".join(str(major) for major in sorted(NEWEST_MINOR))
        raise ConfigError(
            [
                f"{path}: contract {spelled} is not read by this devkit (it reads {majors})"
            ]
        )
    if contract.minor > NEWEST_MINOR[contract.major]:
        raise ConfigError([newer])
    if contract.major < current:
        return [
            f"{path}: contract {contract.major} is deprecated; this devkit reads "
            f"contract {current} and drops {contract.major} in its next major"
        ]
    return []


def _harness_rules(settings: dict[str, Any]) -> list[str]:
    """Cross-key rules of harness.yaml that the schema cannot state."""
    errors = []
    refcheck = settings["refcheck"]
    for rule, key in (("R5", "probe_index"), ("R8", "settings")):
        if rule in refcheck["rules"] and refcheck[key] is None:
            errors.append(f"refcheck.rules lists {rule} but {key} is not configured")
    if refcheck["settings"] and not refcheck["settings"]["file"].endswith(".toml"):
        errors.append("refcheck.settings.file must be a .toml file")
    try:
        if re.compile(settings["adr"]["name_pattern"]).groups < 1:
            errors.append("adr.name_pattern: needs a group capturing the ADR number")
    except re.error as error:
        errors.append(f"adr.name_pattern: invalid regex: {error}")
    triage = settings["triage"]
    errors += [
        f"triage.urgency must contain {name!r}"
        for name in vocabulary.RESERVED_URGENCIES
        if name not in triage["urgency"]
    ]
    reserved = [u for u in triage["urgency"] if u in vocabulary.RESERVED_URGENCIES]
    if reserved and reserved != [
        u for u in vocabulary.RESERVED_URGENCIES if u in triage["urgency"]
    ]:
        errors.append(
            "triage.urgency must list blocking, attached, next, backlog in that order"
        )
    if vocabulary.DERIVED in triage["urgency"]:
        errors.append(
            f"triage.urgency: {vocabulary.DERIVED!r} is reserved for severities "
            "whose urgency follows the milestone"
        )
    for concern, urgency in triage["floor"].items():
        if concern not in triage["concerns"]:
            errors.append(
                f"triage.floor: concern {concern!r} is not in triage.concerns"
            )
        if urgency not in triage["urgency"]:
            errors.append(f"triage.floor: urgency {urgency!r} is not in triage.urgency")
    return errors


def validate_harness(doc: Any, path: str = HARNESS_PATH) -> Harness:
    """Validate a parsed harness.yaml and merge its tracking vocabulary."""
    if not isinstance(doc, dict) or "contract" not in doc:
        raise ConfigError(
            schema_errors(path, doc, schema("harness", max(NEWEST_MINOR)))
        )
    contract = parse_contract(doc["contract"], path)
    warnings = contract_warnings(contract, str(doc["contract"]), path)
    settings = _validated(path, doc, "harness", contract.major)
    errors = _harness_rules(settings)
    merged = None
    try:
        merged = vocabulary.merge(
            settings["tracking"]["vocabulary"], settings["triage"]["urgency"]
        )
    except ConfigError as error:
        errors += error.errors
    if errors:
        raise ConfigError([f"{path}: {message}" for message in errors])
    return Harness(contract, settings["version"], settings, merged, tuple(warnings))


def _file_rules(name: str, doc: Any) -> list[str]:
    """Per-file rules of ownership.yaml and milestones.yaml beyond the schema."""
    if name == "ownership":
        return [
            f"area_paths: area {area!r} is not in areas"
            for area in doc["area_paths"]
            if area not in doc["areas"]
        ]
    if name == "milestones":
        ids = [milestone["id"] for milestone in doc]
        return [
            f"duplicate milestone id {i!r}"
            for i in sorted({i for i in ids if ids.count(i) > 1})
        ]
    return []


def validate_document(name: str, doc: Any, path: str, major: int) -> Any:
    """Validate ``ownership``, ``milestones`` or ``now`` at a contract major.

    Returns the document with its defaults filled in. Cross-file rules (such as
    ``now.milestone`` naming a milestone) belong to the loader.
    """
    doc = _validated(path, doc, name, major)
    errors = _file_rules(name, doc)
    if errors:
        raise ConfigError([f"{path}: {message}" for message in errors])
    return doc
