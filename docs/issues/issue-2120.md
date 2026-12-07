---
type: issue
state: open
created: 2026-12-06T21:44:48Z
updated: 2026-12-07T15:22:25Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2120
comments: 1
labels: feature
assignees: none
milestone: none
projects: none
parent: 2117
children: none
synced: 2026-12-07T17:55:55.792Z
---

# [Issue 2120]: [harness: fast-judge adapter (s1 | haiku | self) with per-judgment schemas and escalation](https://github.com/vig-os/devkit/issues/2120)

Part of #2117 (see its addendum). One interface for cheap classifications:
- each judgment type has a schema and a use-case tag;
- providers are tried in order s1 → haiku → self unless one is pinned;
- `min_confidence` and high-stakes types escalate;
- every call emits a harness event.

Refs: #2117
---

# [Comment #1]() by [gerchowl]()

_Posted on December 7, 2026 at 03:22 PM_

ADR-harness is accepted (merged in #2125). The fresh review raised a nit about this issue that the ADR leaves open. The implementing PR resolves it and states its choice in the PR body.

- §4: the `model` pattern is lowercase only, but System One model names are capitalised. Either `record` normalises them to lowercase (and the docs say so) or the pattern is widened. Pick one and test it.

