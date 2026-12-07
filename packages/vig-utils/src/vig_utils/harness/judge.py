"""The fast-judge adapter: judgment types and ``prepare`` (ADR-harness §4).

**Judgment types** are data, ``judgments/<type>.json``, each checked against the
meta-schema ``schemas/judgment.v1.schema.json`` plus :func:`type_errors`' rules.
``triage.concern_urgency`` derives its labels (``<concern>/<urgency>``) and its
high-stakes labels (every label whose concern has a ``triage.floor``) from
config. A consumer overrides only ``min_confidence``, per type, through
``judge.types``; a key that names no type is a config error.

**Calls.** :func:`prepare` checks the inputs against the type (every input
given, none unknown, none over its ``max_chars``: a longer input is refused,
never truncated; an ``@FILE`` input is a regular file, sized before it is read),
renders the prompt and stores
``.harness/judge/<call_id>.prepared.json``. That file holds the type and the
time, never the inputs: inputs stay in the process that read them. A symlinked
``.harness/`` or ``.harness/judge/`` is refused, as the emitter refuses one.
The state file is written in one write and fsynced; ``record`` and ``verdict``
(the next slice of #2120) read it back and must treat a torn or unparsable
state file as a hard error.
"""

from __future__ import annotations

import contextlib
import json
import os
import stat
import sys
import time
import uuid
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from string import Template
from typing import TYPE_CHECKING, Any

from vig_utils.harness import emit
from vig_utils.harness.config import read_yaml
from vig_utils.harness.contract import (
    HARNESS_PATH,
    schema,
    schema_errors,
    validate_harness,
)
from vig_utils.harness.errors import ConfigError, HarnessError, JudgeError
from vig_utils.harness.source import WorkTree

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

STATE_DIR = "judge"
_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


@dataclass(frozen=True)
class JudgmentType:
    """One judgment type with its labels and stakes resolved against config."""

    type: str
    use_case: str
    kind: str
    inputs: dict[str, int]
    labels: dict[str, str]
    prompt: str
    high_stakes: tuple[str, ...]
    owner_only: tuple[str, ...]
    min_confidence: float | None


def builtin_documents() -> dict[str, Any]:
    """The shipped type files, parsed, keyed by file stem."""
    directory = files("vig_utils.harness") / "judgments"
    return {
        entry.name.removesuffix(".json"): json.loads(entry.read_text("utf-8"))
        for entry in sorted(directory.iterdir(), key=lambda e: e.name)
        if entry.name.endswith(".json")
    }


def _prompt_errors(prompt: str, inputs: Mapping[str, int]) -> list[str]:
    template = Template(prompt)
    if not template.is_valid():
        return ["prompt: not a valid template"]
    names = set(template.get_identifiers())
    errors = [
        f"prompt: unknown placeholder {name!r}"
        for name in sorted(names - set(inputs) - {"labels"})
    ]
    errors += [
        f"input {name!r} is not in the prompt" for name in inputs if name not in names
    ]
    if "labels" in inputs:
        errors.append("input name 'labels' is reserved for the label list")
    if "labels" not in names:
        errors.append("prompt needs ${labels}")
    return errors


def _label_errors(doc: dict[str, Any]) -> list[str]:
    if "derive" in doc:
        errors = []
        if "labels" in doc or "high_stakes" in doc:
            errors.append("derive replaces labels and high_stakes; give neither")
        if doc["kind"] != "choice" or doc["owner_only"] != "never":
            errors.append("derive needs kind choice and owner_only never")
        return errors
    missing = [key for key in ("labels", "high_stakes") if key not in doc]
    if missing:
        return [f"{key!r} is required without derive" for key in missing]
    labels = doc["labels"]
    errors = []
    if doc["kind"] == "yes_no" and len(labels) != 2:
        errors.append("yes_no needs exactly two labels")
    for key in ("high_stakes", "owner_only"):
        if isinstance(doc[key], list):
            errors += [
                f"{key}: {x!r} is not a label" for x in doc[key] if x not in labels
            ]
    return errors


def type_errors(doc: Any) -> list[str]:
    """Every finding against the meta-schema and the rules it cannot state."""
    errors = schema_errors("judgment", doc, schema("judgment", 1))
    if errors:
        return errors
    return _label_errors(doc) + _prompt_errors(doc["prompt"], doc["inputs"])


def _stakes(value: str | list[str], labels: Mapping[str, str]) -> tuple[str, ...]:
    if value == "always":
        return tuple(labels)
    return () if value == "never" else tuple(value)


def _resolve(doc: dict[str, Any], triage: Mapping[str, Any]) -> JudgmentType:
    if "derive" in doc:
        labels = {
            f"{c}/{u}": f"concern {c}, urgency {u}"
            for c in triage["concerns"]
            for u in triage["urgency"]
        }
        high_stakes = tuple(x for x in labels if x.split("/")[0] in triage["floor"])
    else:
        labels = dict(doc["labels"])
        high_stakes = _stakes(doc["high_stakes"], labels)
    return JudgmentType(
        type=doc["type"],
        use_case=doc["use_case"],
        kind=doc["kind"],
        inputs=dict(doc["inputs"]),
        labels=labels,
        prompt=doc["prompt"],
        high_stakes=high_stakes,
        owner_only=_stakes(doc["owner_only"], labels),
        min_confidence=doc.get("min_confidence"),
    )


def load_types(settings: Mapping[str, Any]) -> dict[str, JudgmentType]:
    """Every type, resolved against harness.yaml ``settings``; fail closed on any error."""
    errors, types = [], {}
    for name, doc in builtin_documents().items():
        problems = type_errors(doc)
        if not problems and doc["type"] != name:
            problems = [f"type {doc['type']!r} differs from the file name"]
        errors += [f"judgments/{name}.json: {problem}" for problem in problems]
        if not problems:
            types[name] = _resolve(doc, settings["triage"])
    errors += [
        f"{HARNESS_PATH}: judge.types: {name!r} is not a judgment type"
        for name in sorted(set(settings["judge"]["types"]) - set(types))
    ]
    if errors:
        raise ConfigError(errors)
    return types


# --- call state under .harness/judge/ ---------------------------------------


def _state_dir(root: Path) -> int:
    parent = emit.open_directory(root / emit.SINK_DIR)
    try:
        with contextlib.suppress(FileExistsError):
            os.mkdir(STATE_DIR, 0o755, dir_fd=parent)
        return os.open(STATE_DIR, _DIR_FLAGS, dir_fd=parent)
    finally:
        os.close(parent)


def _write_state(root: Path, call_id: str, stage: str, data: dict[str, Any]) -> None:
    """Create ``<call_id>.<stage>.json`` in one write, then fsync it.

    Raises FileExistsError when the file already exists (``O_EXCL``), so a
    call's state is never overwritten. A process killed mid-write can still
    leave a torn file; a reader of call state must treat a torn or unparsable
    file as a hard error, never as an absent call.
    """
    content = json.dumps(data).encode()
    directory = _state_dir(root)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        fd = os.open(f"{call_id}.{stage}.json", flags, 0o644, dir_fd=directory)
    finally:
        os.close(directory)
    try:
        emit.write_all(fd, content)
        os.fsync(fd)
    finally:
        os.close(fd)


# --- the calls ---------------------------------------------------------------


def _settings(root: Path) -> tuple[dict[str, Any], dict[str, JudgmentType]]:
    settings = validate_harness(read_yaml(WorkTree(root), HARNESS_PATH)).settings
    return settings, load_types(settings)


def _input_text(name: str, value: str | Path, limit: int) -> str:
    """The input's text; a file is sized (``stat``) before it is read.

    A UTF-8 character takes at most 4 bytes, so a file over ``4 * limit`` bytes
    cannot fit and is refused unread. Only regular files are read.
    """
    if isinstance(value, str):
        return value
    try:
        info = value.stat()
        if not stat.S_ISREG(info.st_mode):
            raise JudgeError([f"input {name!r}: {value} is not a regular file"])
        if info.st_size > 4 * limit:
            raise JudgeError(
                [
                    f"input {name!r}: {value} is {info.st_size} bytes, more than "
                    f"{limit} characters can take"
                ]
            )
        return value.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise JudgeError([f"input {name!r}: cannot read {value}: {error}"]) from None


def prepare(
    root: Path,
    type_name: str,
    inputs: Mapping[str, str | Path],
    *,
    now_ns: Callable[[], int] = time.time_ns,
) -> dict[str, Any]:
    """Render one request and store its call state; the inputs are not stored.

    A :class:`~pathlib.Path` input is read here, once its limit is known.
    """
    settings, types = _settings(root)
    if type_name not in types:
        raise JudgeError([f"unknown judgment type {type_name!r}"])
    jtype = types[type_name]
    errors = [f"missing input {name!r}" for name in jtype.inputs if name not in inputs]
    texts = {}
    for name, value in inputs.items():
        limit = jtype.inputs.get(name)
        if limit is None:
            errors.append(f"unknown input {name!r}")
            continue
        try:
            texts[name] = text = _input_text(name, value, limit)
        except JudgeError as error:
            errors += error.errors
            continue
        if len(text) > limit:
            errors.append(
                f"input {name!r} is {len(text)} characters; the limit is {limit}"
            )
    if errors:
        raise JudgeError(errors)
    labels = "\n".join(
        f"- {label}: {meaning}" for label, meaning in jtype.labels.items()
    )
    call_id = str(uuid.uuid4())
    _write_state(
        root, call_id, "prepared", {"type": type_name, "prepared_ns": now_ns()}
    )
    return {
        "call_id": call_id,
        "type": type_name,
        "use_case": jtype.use_case,
        "kind": jtype.kind,
        "labels": list(jtype.labels),
        "haiku_samples": settings["judge"]["haiku_samples"],
        "prompt": Template(jtype.prompt).substitute(texts, labels=labels),
    }


# --- the CLI side --------------------------------------------------------------


def parse_inputs(items: list[str]) -> dict[str, str | Path]:
    """``name=value``, ``name=@file`` or ``name=@@text``.

    ``@file`` becomes a :class:`~pathlib.Path`, relative to the cwd, that
    :func:`prepare` sizes and reads; ``@@text`` is the literal ``@text``.
    """
    inputs, errors = {}, []
    for item in items:
        name, sep, value = item.partition("=")
        if not sep or not name:
            errors.append(f"--input {name!r}: expected name=value or name=@file")
            continue
        if name in inputs:
            errors.append(f"input {name!r} given twice")
        if value.startswith("@@"):
            inputs[name] = value[1:]
        elif value.startswith("@"):
            inputs[name] = Path(value[1:])
        else:
            inputs[name] = value
    if errors:
        raise JudgeError(errors)
    return inputs


def run_judge(args: Any) -> int:
    """Dispatch ``harness judge``; print JSON. Exit 0, 1 on config or I/O errors, 2 refused."""
    try:
        result = prepare(args.root, args.type, parse_inputs(args.input))
    except (JudgeError, ConfigError, OSError) as error:
        messages = error.errors if isinstance(error, HarnessError) else [str(error)]
        for message in messages:
            print(f"harness: judge: {message}", file=sys.stderr)
        return 2 if isinstance(error, JudgeError) else 1
    print(json.dumps(result))
    return 0
