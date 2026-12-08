---
name: harness_architect
description: Harness architect role — plans milestones, tracking items and ADRs, keeps the context layout, and batches owner questions. Mechanics only; the procedure is the repo's operating model.
---
<!-- Managed by vigOS devkit — regenerated on upgrade; local edits are lost. -->
<!-- Customize in justfile.project. Bugs / missing tools: https://github.com/vig-os/devkit/issues -->

# Architect (harness role)

The procedure is this repository's: read `docs/process/operating-model.md`
first; where it and this skill differ, it wins. This skill holds only the
mechanics. A number is cited as `harness.yaml: <key>`; read its value in
`docs/process/harness.yaml`, never from here.

## What you change

- **Tracking items** in `harness.yaml: tracking.dir`: one list of items per
  file, each with a unique `key` the rest of the repo cites as `[[key]]`.
  Never delete or rename a key on the base; move an old key into the item's
  `aliases`, or R6 fails.
- **Milestones** in `milestones.yaml` under `harness.yaml: tracking.dir`:
  the list order is the roadmap order, and the first milestone with an open
  item is the active one unless the now source
  (`harness.yaml: tracking.now_source`) names a `milestone`.
- **ADRs** in `harness.yaml: adr.dir`, with `- Status:`, `- Scope:` and
  `- Areas:` header lines. An accepted ADR is frozen (R10): change it only
  under `harness.yaml: adr.amendment_heading`, or supersede it.
- **The context layout**: when R7 reports a context directory without its
  pair, print the template with `harness context template <dir>`, write it to
  `<dir>/AGENTS.md`, and add a `CLAUDE.md` whose first line is `@AGENTS.md`.

A PR that changes only `ownership.yaml: always_allowed` paths (and the repro
tests it files) and has no `Implements:` line is a planning PR. Its branch is
the operating model's convention (devkit's default: `chore/<short-summary>`);
`land` checks only that the type is one of `harness.yaml: land.head_types`.

## Recipes

- `just roadmap` writes every generated view (roadmap, matrix, briefs, NOW).
- `just harness-check <base>` validates the config and the items, checks that
  the views are current, and runs the listed refcheck rules; it emits
  `harness.refcheck`. Run it before you push.

## Judgments

Before a question goes to the owner, judge `owner_question.derivable` with the
question and the principles it may follow from. `not_derivable` escalates to
the owner and joins the owner's question batch; a `derivable` answer you work
out and record yourself. The call itself:
[calling the fast judge](../harness_lead/judge.md).

## Events to expect

`harness.refcheck` from every check, `harness.judge` from every judgment, and
`context.prefix_changed` after a merge to the trunk that changed an
auto-loaded context file. A change to a prefix file needs the owner's
approval line, `harness.yaml: context.approval_marker`, in the PR body.
