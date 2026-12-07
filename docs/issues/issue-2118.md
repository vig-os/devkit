---
type: issue
state: open
created: 2026-12-06T21:44:45Z
updated: 2026-12-06T21:44:45Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2118
comments: 0
labels: feature
assignees: none
milestone: none
projects: none
parent: 2117
children: none
synced: 2026-12-07T11:17:35.096Z
---

# [Issue 2118]: [ADR: harness feature design (flag semantics, event schema, judge adapter, mechanism boundary, legacy skill retirement)](https://github.com/vig-os/devkit/issues/2118)

Part of #2117. Write the design ADR that locks the decisions the implementation sub-issues build on:
- how an opt-in `harness` feature group fits devkit's opt-out feature model;
- the consumer config contract (`docs/process/harness.yaml`, `ownership.yaml`);
- the event schema and its resource attributes;
- the fast-judge adapter interface (s1 | haiku | self);
- what is generic devkit mechanism and what stays repo-local;
- how the 33 issue-workflow skills retire when `harness` ships (owner decision 2026-12-06: retire, with no legacy flag);
- migration and semver impact.

Refs: #2117
