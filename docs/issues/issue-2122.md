---
type: issue
state: open
created: 2026-12-06T21:44:51Z
updated: 2026-12-08T01:31:58Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2122
comments: 4
labels: feature
assignees: none
milestone: none
projects: none
parent: 2117
children: none
synced: 2026-12-08T13:01:37.641Z
---

# [Issue 2122]: [harness: gate recipes ci-local / land (gate at exact head SHA) / deliver hook](https://github.com/vig-os/devkit/issues/2122)

Part of #2117. Scaffolded just recipes behind the `harness` feature:
- `ci-local`;
- `land`, which gates at the exact head SHA, then merges, then runs deliver;
- a `deliver` hook that the consumer implements (its own artifact build and diff).

Emits harness events.

Refs: #2117
---

# [Comment #1]() by [gerchowl]()

_Posted on December 7, 2026 at 03:22 PM_

ADR-harness is accepted (merged in #2125). The fresh review raised a nit about this issue that the ADR leaves open. The implementing PR resolves it and states its choice in the PR body.

- §5: add an `error` outcome to the `harness.land` event for a failed `gh pr merge`, and cover it with a test.

---

# [Comment #2]() by [gerchowl]()

_Posted on December 7, 2026 at 11:13 PM_

Design rulings for slice 3 (`ci-local`). The architect fills these gaps in ADR §5; nothing decided changes. The slice-3 PR adds them to §5.

1. **PR context.** `ci-local` exports `HARNESS_PR` (number), `HARNESS_BASE` (the PR's base as `origin/<base>`) and `HARNESS_HEAD_SHA` into every `gate.steps` step. The `justfile.harness` recipes default to them (`harness-check base=env("HARNESS_BASE", "")` and a `prcheck` recipe), so the seeded gate is green on a correct PR. Outside a PR context the variables are empty, and the base-needing rules fail closed with a clear "no base" message, never a silent pass.
2. **Exit codes.** 0 = pass; 1 = a step failed or errored; 2 = refused or usage. This matches `harness judge`.
3. **`batch.gate_target_minutes`.** This is procedure, as §2 says, so it is not enforced. A run over the target prints a non-gating notice and records the duration in the event.
4. **Step outcome.** A step that exits 1 is `fail`. Any other non-zero exit, or a dev shell that can't start, is `error`. The `ci-local` event records both.

---

# [Comment #3]() by [gerchowl]()

_Posted on December 8, 2026 at 12:31 AM_

Rulings for slice 4: the implementer's design choices, confirmed. Each one is consistent with ADR §5 and fails closed. The PRs that implement them write them into §5 as rulings.

**`deliver` (#2170):**
1. `deliver.settings` is passed on stdin.
2. Config and the stamp are read at `<sha>`.
3. The hook runs with its cwd set to a clean checkout of `<sha>`, which is removed afterwards.
4. Without `--pr`, `HARNESS_PR` is removed from the environment.
5. The CLI accepts only a full, lowercase 40-hex SHA.
6. A bad report is dropped whole, as §5 says, and the event is still recorded.
7. Integers are bounded to int64, and the report file to 64 KiB.

**`land` (slice 4b):**

a. `land` doesn't wait for hosted CI. A pending gate is refused as not green. The message must say *pending* ("gate still running; re-run land when it settles") so it isn't mistaken for a red gate. If the `harness.land` refusal enum has no separate value, keep `gate_red` and make the distinction in the text.

b. A context that appears both as a commit status and as a check run must pass both; among check runs, the newest wins.

c. An unset or empty `DEVKIT_WORKFLOW` means `gitflow` (the documented default).

d. After the merge, `land` exits with `deliver`'s exit code.

e. A fork PR is refused with the value `fork`. That value must be in the closed `harness.land` refusal enum of the event schema (`events.v1.schema.json`), with the walker test still passing.

---

# [Comment #4]() by [gerchowl]()

_Posted on December 8, 2026 at 01:31 AM_

All slices are on dev: #2161 (registry), #2163 (seeds), #2168 (ci-local), #2170 (deliver) and #2171 (land, merged as 1f755089). Ships in 2.0.0, and this issue closes with the release link.

