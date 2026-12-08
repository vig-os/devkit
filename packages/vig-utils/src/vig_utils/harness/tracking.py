"""Tracking items: the model, ``harness validate`` and the triage invariant.

ADR-harness §2 defines the item model. Every ``*.yaml`` file directly in
``tracking.dir``, except ``milestones.yaml`` and the now source, is a list of
items, schema-checked against ``schemas/items.v<major>.schema.json``. The loader
then checks what a schema cannot:

- keys and aliases are unique together, so every ``[[name]]`` resolves to one item;
- ``kind``, ``status``, ``severity`` and verify ``method`` are in the merged
  vocabulary, ``concern`` is in ``triage.concerns``, ``milestone`` is a
  milestone id and every area is in ``ownership.yaml: areas``;
- every ``source`` path lies under a ``refcheck.source_roots`` root (whole path
  segments). Whether it exists is refcheck R3's question, not this one;
- ``depends_on`` and a ``[[key]]`` ``found_in`` resolve, and ``depends_on`` has
  no cycle;
- the edge fields appear only on kinds with the ``edge`` role;
- the now source's ``focus`` and ``waiting`` keys resolve, and ``waiting.on`` is
  ``owner``, ``external`` or an item.

:func:`triage_failures` is the conformance invariant "every filed edge item
passes triage" (§8), which ``harness check`` runs: an edge item names a concern,
and its urgency is not below that concern's ``triage.floor``. The rest of the
filing rules (``found_in`` and ``repro`` required, the repro file and marker, the
per-PR cap and the surface) are prcheck's ``edge_items`` rule.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING, Any

from vig_utils.harness.config import read_yaml
from vig_utils.harness.contract import validate_document
from vig_utils.harness.errors import ConfigError

if TYPE_CHECKING:
    from vig_utils.harness.config import Config, Source
    from vig_utils.harness.vocabulary import Vocabulary

EDGE_FIELDS = ("severity", "concern", "found_in", "repro")
WAITING_ON = ("owner", "external")


@dataclass(frozen=True)
class Verify:
    """One verification: a vocabulary ``method`` and what it points at."""

    method: str
    ref: str


@dataclass(frozen=True)
class Item:
    """One tracking item. ``severity`` is filled with the default on edge kinds."""

    path: str
    key: str
    title: str
    kind: str
    milestone: str
    areas: tuple[str, ...]
    status: str
    summary: str
    source: tuple[str, ...]
    verify: tuple[Verify, ...]
    aliases: tuple[str, ...]
    depends_on: tuple[str, ...]
    severity: str | None
    concern: str | None
    found_in: str | None
    repro: str | None


@dataclass(frozen=True)
class Tracking:
    """Every item, in file order (files sorted by path)."""

    items: tuple[Item, ...]

    @cached_property
    def _names(self) -> dict[str, Item]:
        names = {}
        for item in self.items:
            for name in (item.key, *item.aliases):
                names.setdefault(name, item)
        return names

    def resolve(self, name: str) -> Item | None:
        """The item a key or alias names, or None."""
        return self._names.get(name)

    @staticmethod
    def is_open(item: Item, vocabulary: Vocabulary) -> bool:
        """Every status without the ``closed`` role is open."""
        return item.status not in vocabulary.closed_statuses


def item_paths(source: Source, config: Config) -> list[str]:
    """The item files of ``tracking.dir``, sorted."""
    tracking = config.harness["tracking"]
    skip = {f"{tracking['dir']}/milestones.yaml", tracking["now_source"]}
    return [
        path
        for path in source.list_files(tracking["dir"])
        if path.endswith(".yaml") and path not in skip
    ]


def _build(path: str, raw: dict[str, Any], vocabulary: Vocabulary) -> Item:
    """Build an item from a schema-valid mapping.

    Raises KeyError or TypeError only if the schema no longer guarantees a
    field; :func:`load_tracking` turns either into a :class:`ConfigError`.
    """
    severity = raw.get("severity")
    if severity is None and raw["kind"] in vocabulary.edge_kinds:
        severity = vocabulary.default_severity
    return Item(
        path=path,
        verify=tuple(Verify(v["method"], v["ref"]) for v in raw["verify"]),
        severity=severity,
        **{key: raw.get(key) for key in ("concern", "found_in", "repro")},
        **{key: raw[key] for key in ("key", "title", "kind", "milestone")},
        **{key: raw[key] for key in ("status", "summary")},
        # aliases and depends_on are optional; the schema's `default: []` fill
        # (contract.validate_document) guarantees both keys are present here.
        **{key: tuple(raw[key]) for key in ("areas", "source", "aliases")},
        depends_on=tuple(raw["depends_on"]),
    )


def is_under(path: str, roots: list[str]) -> bool:
    """Whether ``path`` is one of ``roots`` or inside one, by whole segment."""
    return any(path == root or path.startswith(f"{root}/") for root in roots)


def _vocabulary_errors(item: Item, config: Config) -> list[str]:
    vocabulary = config.vocabulary
    named = [("kind", "kinds", item.kind), ("status", "statuses", item.status)]
    named += [("verify method", "methods", v.method) for v in item.verify]
    if item.severity is not None:
        named.append(("severity", "severities", item.severity))
    errors = [
        f"{label} {name!r} is not in the vocabulary"
        for label, axis, name in named
        if name not in vocabulary.names(axis)
    ]
    concerns = config.harness["triage"]["concerns"]
    if item.concern is not None and item.concern not in concerns:
        errors.append(f"concern {item.concern!r} is not in triage.concerns")
    if item.kind not in vocabulary.edge_kinds:
        errors += [
            f"edge field {field!r} on kind {item.kind!r}"
            for field in EDGE_FIELDS
            if getattr(item, field) is not None
        ]
    return errors


def _item_errors(item: Item, config: Config, tracking: Tracking) -> list[str]:
    milestones = config.harness["tracking"]["dir"] + "/milestones.yaml"
    roots = config.harness["refcheck"]["source_roots"]
    errors = _vocabulary_errors(item, config)
    if item.milestone not in {m.id for m in config.milestones}:
        errors.append(f"milestone {item.milestone!r} is not in {milestones}")
    errors += [
        f"area {area!r} is not in docs/process/ownership.yaml areas"
        for area in item.areas
        if area not in config.ownership.areas
    ]
    errors += [
        f"source {path!r} is not under a refcheck.source_roots root {roots}"
        for path in item.source
        if not is_under(path, roots)
    ]
    errors += [
        f"depends_on {name!r} is not an item"
        for name in item.depends_on
        if tracking.resolve(name) is None
    ]
    found_in = item.found_in or ""
    if found_in.startswith("[[") and tracking.resolve(found_in[2:-2]) is None:
        errors.append(f"found_in {found_in!r} is not an item")
    return [f"{item.path}: {item.key}: {message}" for message in errors]


def _duplicate_errors(tracking: Tracking) -> list[str]:
    seen: dict[str, Item] = {}
    errors = []
    for item in tracking.items:
        for name in (item.key, *item.aliases):
            if name in seen:
                errors.append(
                    f"{item.path}: {item.key}: duplicate key or alias {name!r} "
                    f"(also {seen[name].key} in {seen[name].path})"
                )
            seen.setdefault(name, item)
    return errors


def _cycle_errors(tracking: Tracking) -> list[str]:
    """Report each ``depends_on`` cycle once, by iterative depth-first search.

    Iterative, so a long chain never hits the interpreter's recursion limit.
    """
    graph = {
        item.key: [d.key for n in item.depends_on if (d := tracking.resolve(n))]
        for item in tracking.items
    }
    errors: list[str] = []
    on_trail, done = set(), set()
    for start in graph:
        if start in done:
            continue
        trail, stack = [start], [iter(graph[start])]
        on_trail.add(start)
        while stack:
            nxt = next(stack[-1], None)
            if nxt is None:
                stack.pop()
                done.add(trail[-1])
                on_trail.discard(trail.pop())
            elif nxt in on_trail:
                cycle = [*trail[trail.index(nxt) :], nxt]
                path = tracking.resolve(nxt).path
                errors.append(f"{path}: depends_on cycle: {' -> '.join(cycle)}")
            elif nxt not in done:
                trail.append(nxt)
                stack.append(iter(graph[nxt]))
                on_trail.add(nxt)
    return errors


def _now_errors(config: Config, tracking: Tracking) -> list[str]:
    path, now = config.harness["tracking"]["now_source"], config.now
    errors = [
        f"{path}: {field} {key!r} is not an item"
        for field, key in [
            *(("focus", key) for key in now["focus"]),
            *(("waiting", wait["key"]) for wait in now["waiting"]),
        ]
        if tracking.resolve(key) is None
    ]
    errors += [
        f"{path}: waiting on {wait['on']!r} is not owner, external or an item"
        for wait in now["waiting"]
        if wait["on"] not in WAITING_ON and tracking.resolve(wait["on"]) is None
    ]
    return errors


def load_tracking(source: Source, config: Config) -> Tracking:
    """Read and validate every item file from ``source``; fail closed on any error."""
    errors: list[str] = []
    items: list[Item] = []
    for path in item_paths(source, config):
        try:
            doc = validate_document(
                "items", read_yaml(source, path), path, config.contract.major
            )
        except ConfigError as error:
            errors += error.errors
            continue
        for index, raw in enumerate(doc, 1):
            try:
                items.append(_build(path, raw, config.vocabulary))
            except KeyError as error:
                errors.append(f"{path}: item {index}: missing field {error.args[0]!r}")
            except (TypeError, AttributeError) as error:
                errors.append(f"{path}: item {index}: malformed field: {error}")
    if errors:
        raise ConfigError(errors)
    tracking = Tracking(tuple(items))
    errors = _duplicate_errors(tracking)
    for item in tracking.items:
        errors += _item_errors(item, config, tracking)
    errors += _cycle_errors(tracking) + _now_errors(config, tracking)
    if errors:
        raise ConfigError(errors)
    return tracking


def floor_failure(item: Item, config: Config) -> str | None:
    """Why an edge item with a concern is filed below that concern's floor, or None.

    The urgency is the severity's (§5): ``derived`` reads ``backlog`` in a
    backlog milestone and ``next`` otherwise.
    """
    floor = config.harness["triage"]["floor"].get(item.concern)
    backlog = item.milestone in {m.id for m in config.milestones if m.backlog}
    urgency = config.vocabulary.urgency(item.severity, backlog_milestone=backlog)
    if floor is None or config.vocabulary.meets(urgency, floor):
        return None
    return (
        f"{item.path}: {item.key}: urgency {urgency!r} is below the triage floor "
        f"{floor!r} of concern {item.concern!r}"
    )


def triage_failures(config: Config, tracking: Tracking) -> list[str]:
    """Edge items with no concern, or filed below their concern's floor (§5)."""
    failures = []
    for item in tracking.items:
        if item.kind not in config.vocabulary.edge_kinds:
            continue
        if item.concern is None:
            failures.append(f"{item.path}: {item.key}: edge item has no concern")
        elif (failure := floor_failure(item, config)) is not None:
            failures.append(failure)
    return failures
