---
type: issue
state: open
created: 2026-12-06T21:44:51Z
updated: 2026-12-06T21:44:51Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2122
comments: 0
labels: feature
assignees: none
milestone: none
projects: none
parent: 2117
children: none
synced: 2026-12-07T11:17:32.986Z
---

# [Issue 2122]: [harness: gate recipes ci-local / land (gate at exact head SHA) / deliver hook](https://github.com/vig-os/devkit/issues/2122)

Part of #2117. Scaffolded just recipes behind the `harness` feature:
- `ci-local`;
- `land`, which gates at the exact head SHA, then merges, then runs deliver;
- a `deliver` hook that the consumer implements (its own artifact build and diff).

Emits harness events.

Refs: #2117
