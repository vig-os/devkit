"""The fast-judge adapter's decision core: ``prepare``, ``record``, ``verdict`` (ADR-harness §4).

**Judgment types** are data, ``judgments/<type>.json``, each checked against the
meta-schema ``schemas/judgment.v1.schema.json`` plus :func:`type_errors`' rules.
``triage.concern_urgency`` derives its labels (``<concern>/<urgency>``) and its
high-stakes labels (every label whose concern has a ``triage.floor``) from
config. A consumer overrides only ``min_confidence``, per type, through
``judge.types``; a key that names no type is a config error.

**Calls.** :func:`prepare` checks the inputs against the type (every input
given, none unknown, none over its ``max_chars``: a longer input is refused,
never truncated; an ``@FILE`` input is a regular file, read for at most
``4 * max_chars + 1`` bytes),
renders the prompt and stores
``.harness/judge/<call_id>.prepared.json``. That file holds the type and the
time, never the inputs: inputs stay in the process that read them. A symlinked
``.harness/`` or ``.harness/judge/`` is refused, as the emitter refuses one.
The state file is written in one write and fsynced. :func:`record` reads it
back, so a call_id that ``prepare`` never issued is refused, and a torn or
unparsable state file, or one of the wrong shape, is a hard error (exit 1),
never an absent call. It claims
``<call_id>.recorded.json`` with ``O_EXCL``, so a call is recorded once.
:func:`verdict` reads the recorded outcome.

**The script path.** :func:`run` composes :func:`prepare`, the Haiku API
samples (:mod:`vig_utils.harness.haiku`) and :func:`record`. It resolves the
provider as ADR §4 says a script must: ``auto`` is ``haiku`` when
``ANTHROPIC_API_KEY`` and ``judge.model`` are both set, else ``self``; ``self``
raises :class:`Deferred` (exit 3, the request printed) so the calling agent
judges it. ``ANTHROPIC_API_KEY``, when set, must be one printable ASCII token,
else it is a config error that never quotes it. ``judge.model`` is lowercased
once, so the id sent is the id recorded. A ``haiku`` pin without the key or the
model, and an ``s1`` pin
(s1 exists only in agent sessions), are config errors before anything is
prepared. A failed sample under ``auto`` is the same deferral; under a
``haiku`` pin it is an error naming the call, which stays prepared and
unrecorded. ``run`` records no provider call id: one id cannot stand for
``judge.haiku_samples`` requests.

**Confidence** is always computed, never passed in:

- ``s1``: ``--p`` is the probability s1 returned: ``p_yes`` for ``yes_no`` (the
  confidence is ``p_yes`` for the first, yes, label and ``1 - p_yes`` for the
  other), ``p`` for ``choice``, the probability of ``most_likely`` for ``score``;
- ``haiku``: ``--samples`` lists exactly ``judge.haiku_samples`` labels; the
  label is the most frequent one, the confidence its share. A tie for most
  frequent has no majority: the first-sampled tied label is recorded and the
  call escalates as ``low_confidence`` whatever the threshold;
- ``self``: no confidence (and no model or provider call id).

**Escalation**, in order: an ``owner_only`` label goes to the owner; a
``high_stakes`` label (every label for ``always``) goes to the calling agent;
then ``confidence < min_confidence`` goes to the agent (skipped for ``self``).
``min_confidence`` is ``judge.types.<type>.min_confidence``, else the type's
own, else ``judge.min_confidence``.

**Model names** are lowercased before they are checked and recorded: System One
names are capitalised (``Clef``), the event pattern is
``^[a-z0-9][a-z0-9._-]{0,63}$``.

**Events.** ``record`` emits ``harness.judge`` and ``verdict`` emits
``harness.judge.verdict`` through :func:`vig_utils.harness.emit.emit`.
``latency_ms`` is the wall time from ``prepare`` to ``record``, so it includes the
caller's own overhead, and is left out if the clock went backwards. Telemetry
never gates: a stamp or sink failure is a warning, and the decision stands.
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import re
import stat
import sys
import time
import uuid
from collections import Counter
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from string import Template
from typing import TYPE_CHECKING, Any

from vig_utils.harness import emit, haiku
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

PROVIDERS = ("s1", "haiku", "self")

VERDICTS = ("right", "wrong", "unsure")

STATE_DIR = "judge"

_CALL_ID = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"
)

_MODEL = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")

_PROVIDER_CALL_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")

KEY_ENV = "ANTHROPIC_API_KEY"
# A key is one printable ASCII token: no whitespace, no control characters.
_API_KEY = re.compile(r"[\x21-\x7e]+")

_TO = {"owner_only": "owner", "high_stakes": "agent", "low_confidence": "agent"}
# The exact shape of each call-state file; bool is not an int here.
_STATE_SHAPES = {
    "prepared": {"type": str, "prepared_ns": int},
    "recorded": {"type": str, "label": str},
}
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


def min_confidence(jtype: JudgmentType, judge: Mapping[str, Any]) -> float:
    """The consumer's per-type override, else the type's own, else judge.min_confidence."""
    override = judge["types"].get(jtype.type, {}).get("min_confidence")
    for value in (override, jtype.min_confidence):
        if value is not None:
            return value
    return judge["min_confidence"]


def majority(samples: list[str]) -> tuple[str, float, bool]:
    """The most frequent label (first sampled on a tie), its share, and whether it tied."""
    counts = Counter(samples)
    top = max(counts.values())
    label = next(sample for sample in samples if counts[sample] == top)
    tied = sum(count == top for count in counts.values()) > 1
    return label, top / len(samples), tied


def escalation_reason(
    jtype: JudgmentType, label: str, confidence: float | None, threshold: float
) -> str | None:
    """ADR §4's escalation, in order; None when the call stands. NaN never reaches here."""
    if label in jtype.owner_only:
        return "owner_only"
    if label in jtype.high_stakes:
        return "high_stakes"
    if confidence is not None and confidence < threshold:
        return "low_confidence"
    return None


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


def _check_state(data: Any, stage: str, types: Mapping[str, Any], where: str) -> None:
    """Raise OSError unless ``data`` has exactly the keys and value types of ``stage``."""
    shape = _STATE_SHAPES[stage]
    if not (
        isinstance(data, dict)
        and set(data) == set(shape)
        and all(type(data[key]) is kind for key, kind in shape.items())
    ):
        keys = ", ".join(f"{key} ({kind.__name__})" for key, kind in shape.items())
        raise OSError(f"{where}: not a {stage} call state; expected exactly {keys}")
    if data["type"] not in types:
        raise OSError(f"{where}: unknown judgment type {data['type']!r}")


def _read_state(
    root: Path, call_id: str, stage: str, types: Mapping[str, Any]
) -> dict[str, Any] | None:
    """The call state of ``stage``, or None when the call never reached it.

    The file is opened non-blocking and must be a regular file, so a FIFO
    cannot hang the caller. A torn, unparsable or wrongly shaped file, or one
    naming an unknown type, is a hard error (OSError, exit 1), never an absent
    call.
    """
    where = f"{STATE_DIR}/{call_id}.{stage}.json"
    directory = _state_dir(root)
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    try:
        fd = os.open(f"{call_id}.{stage}.json", flags, dir_fd=directory)
    except FileNotFoundError:
        return None
    finally:
        os.close(directory)
    with os.fdopen(fd, encoding="utf-8") as file:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(f"{where}: not a regular file")
        try:
            data = json.load(file)
        except ValueError:
            raise OSError(f"{where}: not valid JSON") from None
    _check_state(data, stage, types, where)
    return data


# --- the calls ---------------------------------------------------------------


def _settings(root: Path) -> tuple[dict[str, Any], dict[str, JudgmentType]]:
    settings = validate_harness(read_yaml(WorkTree(root), HARNESS_PATH)).settings
    return settings, load_types(settings)


def _call_id(call_id: str) -> str:
    if not _CALL_ID.fullmatch(call_id):
        raise JudgeError([f"call_id {call_id!r} is not a UUIDv4"])
    return call_id


def _read_at_most(fd: int, size: int) -> bytes:
    """Read until ``size`` bytes or end of file, whichever comes first."""
    chunks, left = [], size
    while left:
        chunk = os.read(fd, left)
        if not chunk:
            break
        chunks.append(chunk)
        left -= len(chunk)
    return b"".join(chunks)


def _input_text(name: str, value: str | Path, limit: int) -> str:
    """The input's text; a file is read through one bounded handle.

    A UTF-8 character takes at most 4 bytes, so a file over ``4 * limit`` bytes
    cannot fit. The file is opened once (non-blocking, so a FIFO cannot hang
    it), checked to be a regular file with ``fstat`` on that handle, and read
    for at most ``4 * limit + 1`` bytes: a file that grows after it was opened
    is still refused without being read whole.
    """
    if isinstance(value, str):
        return value
    cap = 4 * limit
    try:
        fd = os.open(value, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise JudgeError([f"input {name!r}: {value} is not a regular file"])
            data = _read_at_most(fd, cap + 1)
        finally:
            os.close(fd)
        if len(data) > cap:
            raise JudgeError(
                [
                    f"input {name!r}: {value} is more than {cap} bytes, more than "
                    f"{limit} characters can take"
                ]
            )
        return data.decode("utf-8")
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


def _confidence(  # noqa: PLR0913 - one argument per record flag
    jtype: JudgmentType,
    provider: str,
    label: str | None,
    p: float | None,
    samples: list[str] | None,
    haiku_samples: int,
) -> tuple[str, float | None, bool]:
    """The label, its computed confidence and whether the haiku samples tied."""
    given = {"--label": label, "--p": p, "--samples": samples}
    wanted = {"s1": ("--label", "--p"), "haiku": ("--samples",), "self": ("--label",)}
    errors = [
        f"provider {provider} {'needs' if flag in wanted[provider] else 'takes no'} {flag}"
        for flag, value in given.items()
        if (value is None) == (flag in wanted[provider])
    ]
    if p is not None and not (math.isfinite(p) and 0 <= p <= 1):
        errors.append("--p must be a probability in [0, 1]")
    if samples is not None and len(samples) != haiku_samples:
        errors.append(
            f"--samples needs exactly judge.haiku_samples ({haiku_samples}) labels"
        )
    named = [label] if label is not None else samples or []
    errors += [
        f"{x!r} is not a label of {jtype.type}" for x in named if x not in jtype.labels
    ]
    if errors:
        raise JudgeError(errors)
    if provider == "haiku":
        return majority(samples)
    if provider == "self":
        return label, None, False
    no_label = jtype.kind == "yes_no" and label != next(iter(jtype.labels))
    return label, 1 - p if no_label else p, False


def _model_error(model: str, name: str) -> str | None:
    """Why ``model``, lowercased, cannot be recorded; None when it can."""
    if _MODEL.fullmatch(model.lower()):
        return None
    return f"{name} must match {_MODEL.pattern} once lowercased"


def _identifiers(
    provider: str, model: str | None, provider_call_id: str | None
) -> dict[str, str | None]:
    if provider == "self" and (model or provider_call_id):
        raise JudgeError(["provider self takes no --model or --provider-call-id"])
    errors = []
    if model is not None:
        error = _model_error(model, "--model")
        model = model.lower()
        if error:
            errors.append(error)
    if provider_call_id is not None and not _PROVIDER_CALL_ID.fullmatch(
        provider_call_id
    ):
        errors.append(f"--provider-call-id must match {_PROVIDER_CALL_ID.pattern}")
    if errors:
        raise JudgeError(errors)
    return {"model": model, "provider_call_id": provider_call_id}


def _emit(root: Path, settings: Mapping[str, Any], name: str, attributes: dict) -> None:
    """Emit one event; a stamp failure only warns, because telemetry never gates."""
    try:
        stamp = emit.Stamp.from_config(WorkTree(root))
    except ConfigError as error:
        for message in error.errors:
            emit.print_warning(f"{name} not recorded: {message}")
        return
    emit.emit(root, name, attributes, stamp, settings["events"]["lanes"])


def record(  # noqa: PLR0913 - the record flags of ADR §4
    root: Path,
    call_id: str,
    provider: str,
    *,
    label: str | None = None,
    p: float | None = None,
    samples: list[str] | None = None,
    model: str | None = None,
    provider_call_id: str | None = None,
    now_ns: Callable[[], int] = time.time_ns,
) -> dict[str, Any]:
    """Validate, compute the confidence, escalate, emit; return the decision."""
    settings, types = _settings(root)
    judge = settings["judge"]
    if judge["provider"] not in ("auto", provider):
        raise JudgeError([f"judge.provider pins {judge['provider']}; not {provider}"])
    prepared = _read_state(root, _call_id(call_id), "prepared", types)
    if prepared is None:
        raise JudgeError([f"call {call_id} was not prepared"])
    jtype = types[prepared["type"]]
    label, confidence, tied = _confidence(
        jtype, provider, label, p, samples, judge["haiku_samples"]
    )
    ids = _identifiers(provider, model, provider_call_id)
    reason = escalation_reason(jtype, label, confidence, min_confidence(jtype, judge))
    if reason is None and tied:
        reason = "low_confidence"
    try:
        _write_state(root, call_id, "recorded", {"type": jtype.type, "label": label})
    except FileExistsError:
        raise JudgeError([f"call {call_id} is already recorded"]) from None
    latency_ms = (now_ns() - prepared["prepared_ns"]) // 1_000_000
    attributes = {
        "type": jtype.type,
        "use_case": jtype.use_case,
        "provider": provider,
        "call_id": call_id,
        **ids,
        "latency_ms": latency_ms if latency_ms >= 0 else None,
        "confidence": confidence,
        "samples": len(samples) if samples is not None else None,
        "label": label,
        "escalated": reason is not None,
        "escalation_reason": reason,
    }
    _emit(root, settings, "harness.judge", attributes)
    return {
        "label": label,
        "confidence": confidence,
        "escalate": reason is not None,
        "to": _TO.get(reason),
    }


def verdict(root: Path, call_id: str, outcome: str) -> dict[str, str]:
    """Emit ``harness.judge.verdict`` for a recorded call; return the call and verdict."""
    settings, types = _settings(root)
    recorded = _read_state(root, _call_id(call_id), "recorded", types)
    if recorded is None:
        raise JudgeError([f"call {call_id} was not recorded"])
    _emit(
        root,
        settings,
        "harness.judge.verdict",
        {"call_id": call_id, "verdict": outcome},
    )
    return {
        "call_id": call_id,
        "type": recorded["type"],
        "label": recorded["label"],
        "verdict": outcome,
    }


class Deferred(Exception):  # noqa: N818 - a hand-back, not a failure
    """``run`` hands the prepared ``request`` back to the calling agent (exit 3)."""

    def __init__(self, request: dict[str, Any], reason: str) -> None:
        super().__init__(reason)
        self.request = request
        self.reason = reason


def script_provider(judge: Mapping[str, Any], env: Mapping[str, str]) -> str:
    """ADR §4's resolution for a script: ``haiku`` or ``self``; a pin it cannot serve raises."""
    pinned = judge["provider"]
    if pinned == "s1":
        raise ConfigError(
            [
                f"{HARNESS_PATH}: judge.provider s1 exists only in agent sessions; "
                "harness judge run cannot call it"
            ]
        )
    if pinned == "self":
        return "self"
    key = env.get(KEY_ENV)
    if key and not _API_KEY.fullmatch(key):
        # Never quote the value: a CR from a CRLF .env would carry it to a log.
        raise ConfigError([f"{KEY_ENV} is not a valid API key"])
    missing = [
        name
        for name, value in (
            (KEY_ENV, key),
            ("judge.model", judge["model"]),
        )
        if not value
    ]
    if pinned == "haiku" and missing:
        raise ConfigError(
            [f"{HARNESS_PATH}: judge.provider haiku needs {' and '.join(missing)}"]
        )
    if judge["model"] is not None:
        error = _model_error(judge["model"], "judge.model")
        if error:
            raise ConfigError([f"{HARNESS_PATH}: {error}"])
    return "self" if missing else "haiku"


def run(
    root: Path,
    type_name: str,
    inputs: Mapping[str, str | Path],
    *,
    env: Mapping[str, str] = os.environ,
) -> dict[str, Any]:
    """prepare, sample Haiku ``judge.haiku_samples`` times, record; or raise Deferred.

    Returns record's decision with the ``call_id``, which ``verdict`` needs.
    """
    settings, _ = _settings(root)
    judge = settings["judge"]
    provider = script_provider(judge, env)
    request = prepare(root, type_name, inputs)
    if provider == "self":
        why = (
            "judge.provider pins self"
            if judge["provider"] == "self"
            else f"set {KEY_ENV} and judge.model to use haiku"
        )
        raise Deferred(request, f"provider self: {why}; judge the request")
    model = judge["model"].lower()  # the id sent is the id record stores
    try:
        labels = haiku.samples(
            request["prompt"],
            model,
            env[KEY_ENV],
            request["labels"],
            judge["haiku_samples"],
        )
    except haiku.HaikuError as error:
        reason = f"haiku failed for call {request['call_id']}: {error}"
        if judge["provider"] == "haiku":
            raise OSError(reason) from None
        raise Deferred(request, f"{reason}; provider self") from None
    decision = record(root, request["call_id"], "haiku", samples=labels, model=model)
    return {"call_id": request["call_id"], **decision}


# --- the CLI side --------------------------------------------------------------


def parse_inputs(items: list[str]) -> dict[str, str | Path]:
    """``name=value``, ``name=@file`` or ``name=@@text``.

    ``@file`` becomes a :class:`~pathlib.Path`, relative to the cwd, that
    :func:`prepare` reads with a bound; ``@@text`` is the literal ``@text``. A
    repeated name is an error naming it; the first value is never overwritten.
    """
    inputs, errors = {}, []
    for item in items:
        name, sep, value = item.partition("=")
        if not sep or not name:
            errors.append(f"--input {name!r}: expected name=value or name=@file")
            continue
        if name in inputs:
            errors.append(f"input {name!r} given twice")
            continue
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
    """Dispatch ``harness judge``; print JSON.

    Exit 0, 1 on config or I/O errors, 2 refused, 3 when ``run`` hands the
    request back to the calling agent.
    """
    try:
        if args.judge_command == "run":
            result = run(args.root, args.type, parse_inputs(args.input))
        elif args.judge_command == "prepare":
            result = prepare(args.root, args.type, parse_inputs(args.input))
        elif args.judge_command == "record":
            result = record(
                args.root,
                args.call_id,
                args.provider,
                label=args.label,
                p=args.p,
                samples=args.samples.split(",") if args.samples is not None else None,
                model=args.model,
                provider_call_id=args.provider_call_id,
            )
        else:
            result = verdict(args.root, args.call_id, args.verdict)
    except (JudgeError, ConfigError, OSError) as error:
        for message in (
            error.errors if isinstance(error, HarnessError) else [str(error)]
        ):
            print(f"harness: judge: {message}", file=sys.stderr)
        return 2 if isinstance(error, JudgeError) else 1
    except Deferred as deferred:
        print(f"harness: judge: {deferred.reason}", file=sys.stderr)
        print(json.dumps(deferred.request))
        return 3
    print(json.dumps(result))
    return 0
