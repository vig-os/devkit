---
name: harness_implementer
description: Harness implementer role — implements tracking items in scope, test first, and opens a PR that declares its scope. Mechanics only; the procedure is the repo's operating model.
---
<!-- Managed by vigOS devkit — regenerated on upgrade; local edits are lost. -->
<!-- Customize in justfile.project. Bugs / missing tools: https://github.com/vig-os/devkit/issues -->

# Implementer (harness role)

The procedure is this repository's: read `docs/process/operating-model.md`
first; where it and this skill differ, it wins. This skill holds only the
mechanics. A number is cited as `harness.yaml: <key>`; read its value in
`docs/process/harness.yaml`, never from here.

## Branch and commits

- `land` refuses a PR whose head branch is not `<type>/...` with `<type>`
  one of `harness.yaml: land.head_types`; that is all it checks. The rest of
  the name is the repo's convention, in your operating model (devkit's
  default: `<type>/<issue>-<short-summary>`).
- How you commit is the operating model's too. Its default is test first:
  the failing test, then the code that passes it, then any refactor, each as
  its own commit. Your `docs/process` overrides it.

## Scope

- The PR body declares what it implements with one line per set of keys:
  `Implements: [[key]], [[other-key]]`. Only those keys follow the colon;
  any other text on the line fails prcheck. Each key must be an open item on
  the base.
- You may change the paths owned by those items' areas, plus
  `ownership.yaml: always_allowed` and `ownership.yaml: shared`.
- An unavoidable change elsewhere needs one escape line per reason:
  `Cross-scope: [[key]] <reason>` or `Cross-scope: <prefix><number>
  <reason>`, the prefix being `harness.yaml: adr.ref_prefix` and the number
  spelled as the ADR's file name spells it.
- An edge item (a `gap` or `bug` found on the way) is filed with `severity`,
  `concern`, `found_in` and `repro`. The repro is a test matching
  `harness.yaml: prcheck.repro_globs` that carries a
  `harness.yaml: prcheck.repro_markers` marker citing `[[key]]` on one line.
  At most `harness.yaml: batch.edge_items_max_per_pr` new edge items per PR,
  and a PR that implements one never touches `ownership.yaml: surface`.
- The diff stays within `harness.yaml: batch.pr_max_changed_lines`, counting
  no `harness.yaml: batch.uncounted` path.
- A PR that changes an auto-loaded context file carries the owner's approval
  line, `harness.yaml: context.approval_marker`.

## Before you push, and after

- `just harness-check <base>`, as in `just harness-check origin/dev`; it emits
  `harness.refcheck`.
- `just prcheck <base> <pr>` once the PR exists, from your branch's checkout
  at the pushed head: the recipe checks `<base>..HEAD` unless given a head.
  It emits `harness.prcheck`.

You never merge: the lead lands the PR with `just land <pr>`.

## Judgments

`gate_log.failed` on a log you read instead of an exit code; `passed` always
escalates to you, so confirm it from the exit code. The call itself:
[calling the fast judge](../harness_lead/judge.md).
