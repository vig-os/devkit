"""The opt-in harness mechanism (docs/rfcs/ADR-harness.md).

So far: the config contract (the schemas under ``schemas/`` and
:mod:`vig_utils.harness.contract`), the tracking vocabulary
(:mod:`vig_utils.harness.vocabulary`), the loader
(:mod:`vig_utils.harness.config`, reading the working tree or a git ref),
the tracking items with ``harness validate`` (:mod:`vig_utils.harness.tracking`),
the ``harness check`` command (:mod:`vig_utils.harness.check`), event schema 1
and its strict validator (:mod:`vig_utils.harness.events`), and the OTLP/JSON
Lines emitter that appends to ``.harness/events.jsonl``
(:mod:`vig_utils.harness.emit`), with the resource stamp it computes from
config (:mod:`vig_utils.harness.stamp`).
"""
