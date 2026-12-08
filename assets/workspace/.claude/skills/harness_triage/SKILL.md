---
name: harness_triage
description: Harness triage pass — dedupes a round of findings against the tracking items, classifies each by concern and urgency, and files the survivors as edge items. Mechanics only; the procedure is the repo's operating model.
---
<!-- Managed by vigOS devkit — regenerated on upgrade; local edits are lost. -->
<!-- Customize in justfile.project. Bugs / missing tools: https://github.com/vig-os/devkit/issues -->

# Triage (harness pass)

The procedure is this repository's: read `docs/process/operating-model.md`
first; where it and this skill differ, it wins. This skill holds only the
mechanics. A number is cited as `harness.yaml: <key>`; read its value in
`docs/process/harness.yaml`, never from here.

## Input

One round of findings: review comments, gate failures, postmortem and demo
notes. Each finding is a short text in its own file, for the judge inputs.

## Steps

1. **Dedupe.** For each finding and each open item it may repeat, judge
   `findings.dedupe` (inputs `finding` and `candidate`). A `duplicate` is
   noted on the existing item, not filed again.
2. **Classify.** Judge `triage.concern_urgency` (input `finding`). Its labels
   are `<concern>/<urgency>` over `harness.yaml: triage.concerns` and
   `harness.yaml: triage.urgency`. A label whose concern has a
   `harness.yaml: triage.floor` always escalates to you: such a finding is
   never filed on a cheap call alone, and never below its floor.
3. **File.** At most `harness.yaml: passes.triage_max_new_items_per_round`
   new items per round; the operating model says what becomes of the rest.
   A filed finding is
   an edge item (kind `gap` or `bug`) with `severity`, `concern`, `found_in`
   (`#<pr>` or `[[key]]`) and a `repro` test that carries a
   `harness.yaml: prcheck.repro_markers` marker citing its `[[key]]`. The
   severity follows the urgency: a `blocking` or `attached` finding gets the
   severity of the same name, a `next` or `backlog` one is `deferred` (which
   reads as `backlog` in a backlog milestone and as `next` otherwise).
4. **Check.** `just roadmap`, then `just harness-check <base>`. `harness
   check` also verifies that every filed edge item passes triage.

The calls themselves: [calling the fast judge](../harness_lead/judge.md).

## Events to expect

`harness.judge` from every call, and `harness.refcheck` from the check. The
round's own `harness.triage` event (ADR-harness §3) has no recorder in the
`harness` CLI yet, so a triage round emits none.
