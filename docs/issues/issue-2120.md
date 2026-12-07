---
type: issue
state: open
created: 2026-12-06T21:44:48Z
updated: 2026-12-06T21:44:48Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2120
comments: 0
labels: feature
assignees: none
milestone: none
projects: none
parent: 2117
children: none
synced: 2026-12-07T11:17:34.051Z
---

# [Issue 2120]: [harness: fast-judge adapter (s1 | haiku | self) with per-judgment schemas and escalation](https://github.com/vig-os/devkit/issues/2120)

Part of #2117 (see its addendum). One interface for cheap classifications:
- each judgment type has a schema and a use-case tag;
- providers are tried in order s1 → haiku → self unless one is pinned;
- `min_confidence` and high-stakes types escalate;
- every call emits a harness event.

Refs: #2117
