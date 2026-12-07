"""The tracking vocabulary: contract 1 defaults plus ``tracking.vocabulary.<axis>.add``.

ADR-harness §2 fixes the default names and the reserved roles the guards depend
on; §5 fixes how a severity maps to a triage urgency. Guards read the merged
vocabulary from config and never hold a name list of their own.

Contract 1 cannot remove or rename a default: an axis takes only ``add``, and an
added name may not repeat one already in the vocabulary.

Severities order by urgency (ADR §2): ``triage.urgency`` read least urgent
first, with the reserved ``derived`` directly below ``next`` (``backlog`` <
``derived`` < ``next`` < ``attached`` < ``blocking`` with the defaults), and an
added severity after the defaults of the same urgency.
"""

from __future__ import annotations

from dataclasses import dataclass

from vig_utils.harness.errors import ConfigError

DEFAULTS: dict[str, tuple[str, ...]] = {
    "kinds": (
        *("need", "requirement", "decision", "spike", "story"),
        *("feature", "gap", "bug", "guardrail"),
    ),
    "statuses": ("idea", "evidence", "decided", "in-progress", "done", "rejected"),
    "severities": ("deferred", "attached", "blocking"),
    "methods": ("test", "analysis", "inspection", "demonstration"),
}
DEFAULT_ROLES = {"gap": "edge", "bug": "edge", "done": "closed", "rejected": "closed"}
DEFAULT_URGENCY = {
    "deferred": "derived",
    "attached": "attached",
    "blocking": "blocking",
}
DERIVED = "derived"
# Urgencies the default severities and the derived rule (§5) resolve to.
RESERVED_URGENCIES = ("blocking", "attached", "next", "backlog")


@dataclass(frozen=True)
class Term:
    """One vocabulary name; ``role`` and ``urgency`` are None where they do not apply."""

    name: str
    role: str | None = None
    urgency: str | None = None


@dataclass(frozen=True)
class Vocabulary:
    """The merged vocabulary, each axis in declaration order (defaults first).

    ``urgencies`` is ``triage.urgency``, most urgent first.
    """

    axes: dict[str, tuple[Term, ...]]
    urgencies: tuple[str, ...]

    def names(self, axis: str) -> tuple[str, ...]:
        """All names of one axis, defaults first."""
        return tuple(term.name for term in self.axes[axis])

    def _with_role(self, axis: str, role: str) -> frozenset[str]:
        return frozenset(term.name for term in self.axes[axis] if term.role == role)

    @property
    def edge_kinds(self) -> frozenset[str]:
        """Kinds with the ``edge`` role: edge fields and the filing rules apply."""
        return self._with_role("kinds", "edge")

    @property
    def closed_statuses(self) -> frozenset[str]:
        """Statuses with the ``closed`` role; every other status is open."""
        return self._with_role("statuses", "closed")

    @property
    def default_severity(self) -> str:
        """The severity an edge item has when it names none."""
        return DEFAULTS["severities"][0]

    def urgency(self, severity: str, *, backlog_milestone: bool) -> str:
        """Resolve a severity to its triage urgency (§5); KeyError if unknown."""
        declared = {term.name: term.urgency for term in self.axes["severities"]}[
            severity
        ]
        if declared != DERIVED:
            return declared
        return "backlog" if backlog_milestone else "next"

    def _scale(self) -> list[str]:
        """Urgencies least urgent first, ``derived`` directly below ``next``.

        An urgency a consumer adds between ``next`` and ``backlog`` therefore
        sits below ``derived``: ``[blocking, attached, next, soon, backlog]``
        reads ``backlog`` < ``soon`` < ``derived`` < ``next`` < ...
        """
        scale = list(reversed(self.urgencies))
        scale.insert(scale.index("next"), DERIVED)
        return scale

    def ordered_severities(self) -> tuple[str, ...]:
        """Severities least urgent first; ties keep declaration order."""
        scale = self._scale()
        terms = self.axes["severities"]
        return tuple(
            term.name for term in sorted(terms, key=lambda t: scale.index(t.urgency))
        )

    def meets(self, urgency: str, floor: str) -> bool:
        """Whether ``urgency`` is at least as urgent as ``floor``."""
        scale = self._scale()
        return scale.index(urgency) >= scale.index(floor)


def merge(additions: dict[str, dict], urgencies: list[str]) -> Vocabulary:
    """Merge schema-valid ``tracking.vocabulary`` additions into the defaults."""
    errors: list[str] = []
    axes: dict[str, tuple[Term, ...]] = {}
    for axis, defaults in DEFAULTS.items():
        terms = [
            Term(name, DEFAULT_ROLES.get(name), DEFAULT_URGENCY.get(name))
            for name in defaults
        ]
        seen = set(defaults)
        for raw in additions[axis]["add"]:
            entry = {"name": raw} if isinstance(raw, str) else raw
            name, urgency = entry["name"], entry.get("urgency")
            where = f"tracking.vocabulary.{axis}.add"
            if name in seen:
                errors.append(f"{where}: {name!r} is already in the vocabulary")
            elif urgency is not None and urgency not in [*urgencies, DERIVED]:
                errors.append(
                    f"{where}: severity {name!r} urgency {urgency!r} is not in "
                    "triage.urgency or 'derived'"
                )
            seen.add(name)
            terms.append(Term(name, entry.get("role"), urgency))
        axes[axis] = tuple(terms)
    if errors:
        raise ConfigError(errors)
    return Vocabulary(axes, tuple(urgencies))
