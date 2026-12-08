---
type: issue
state: open
created: 2026-12-06T21:44:48Z
updated: 2026-12-07T23:07:54Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2120
comments: 3
labels: feature
assignees: none
milestone: none
projects: none
parent: 2117
children: none
synced: 2026-12-08T13:01:38.791Z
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

---

# [Comment #2]() by [gerchowl]()

_Posted on December 7, 2026 at 09:33 PM_

Both slices are on dev: #2156 (types and prepare), #2157 (record and verdict) and #2159 (run and the Haiku path, merged as 8f7a1c39). Ships in 2.0.0, and this issue closes with the release link. Nits from #2159's re-review, to pick up when the code is next touched: the `ValueError` label in `haiku._post` should match the stage that failed, and `BAD_KEYS` should also cover tab, NUL, whitespace-only and empty keys.

---

# [Comment #3]() by [gerchowl]()

_Posted on December 7, 2026 at 11:07 PM_

The groundwork merged so far shipped inert in [devkit 1.20.0](https://github.com/vig-os/devkit/releases/tag/1.20.0). The full feature ships in 2.0.0, and this issue closes with that release link.

