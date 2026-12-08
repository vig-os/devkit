<!-- Seeded by vigOS devkit — yours to edit; upgrades never overwrite this file. -->
<!-- Bugs / missing tools: https://github.com/vig-os/devkit/issues -->

# Operating model

This file is the **procedure** of this repository's harness: the roles, the
passes, when each runs and what it may decide. devkit's `harness` CLI is the
**mechanism** (the guards, gates, generated views and events); it never reads
this file. See [ADR-harness](https://github.com/vig-os/devkit/blob/main/docs/rfcs/ADR-harness.md)
§5 for where the line between the two runs.

The tunable numbers live in [`harness.yaml`](harness.yaml), not here: cite them
as `harness.yaml: <key>` (for example `harness.yaml: batch.open_prs_max`) so a
tuned value never has to be restated. This file is in the default
`harness_files`, so any change to it is a change to the harness: bump
`version:` in `harness.yaml`.

## Roles

Who plans, implements, reviews and lands, and what each may decide.

## Passes

The recurring passes (triage, consolidation, tuning) and when each runs.

## Gates

What must be green before `land` merges a PR (`harness.yaml: gate`).

## Branches and commits

devkit's defaults; change them here. `land` checks only that a head branch's
type is one of `harness.yaml: land.head_types`.

- A topic branch is `<type>/<issue>-<short-summary>`; a planning PR's is
  `chore/<short-summary>`.
- Test first: commit the failing test, then the code that passes it, then any
  refactor, each as its own commit. Skip it only for a change with no testable
  behavior, and say why.
