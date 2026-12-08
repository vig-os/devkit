---
name: harness_consolidate
description: Harness consolidation pass — merges duplicate tracking items, promotes a finding that keeps recurring into a guardrail, and re-renders the views in a planning PR. Mechanics only; the procedure is the repo's operating model.
---
<!-- Managed by vigOS devkit — regenerated on upgrade; local edits are lost. -->
<!-- Customize in justfile.project. Bugs / missing tools: https://github.com/vig-os/devkit/issues -->

# Consolidate (harness pass)

The procedure is this repository's: read `docs/process/operating-model.md`
first; where it and this skill differ, it wins. This skill holds only the
mechanics. A number is cited as `harness.yaml: <key>`; read its value in
`docs/process/harness.yaml`, never from here.

The pass runs every `harness.yaml: passes.consolidation_every_rounds` triage
rounds.

## Steps

1. **Merge duplicates.** Judge `findings.dedupe` over pairs of open items that
   may say the same thing. To merge, keep one item and add the other's key
   to its `aliases`: a key on the base never disappears (R6), and every
   `[[key]]` citation keeps resolving (R1).
2. **Promote a recurrence**, when the operating model calls for it
   (`harness.yaml: passes.rule_of_three`): the promoted rule is one
   `guardrail` item, and the items it covers cite its `[[key]]`.
3. **Close what is done.** Set `status` to `done` or `rejected` on items the
   round settled; only open items can be implemented.
4. **Re-render and check.** `just roadmap`, then `just harness-check <base>`.
5. **Open a planning PR.** It changes only `ownership.yaml: always_allowed`
   paths (and repro tests it files) and has no `Implements:` line, so its
   body must not contain anything that reads like one. Its branch is the
   operating model's convention (devkit's default: `chore/<short-summary>`);
   `land` checks only that the type is one of `harness.yaml: land.head_types`.

The calls themselves: [calling the fast judge](../harness_lead/judge.md).

## Events to expect

`harness.judge` from every call, `harness.refcheck` from the check, and
`harness.prcheck` when the lead checks the planning PR.
