---
type: issue
state: open
created: 2026-12-06T21:44:51Z
updated: 2026-12-07T15:22:26Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2122
comments: 1
labels: feature
assignees: none
milestone: none
projects: none
parent: 2117
children: none
synced: 2026-12-07T17:55:54.639Z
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

