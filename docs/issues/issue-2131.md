---
type: issue
state: closed
created: 2026-12-07T15:22:12Z
updated: 2026-12-07T23:07:48Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2131
comments: 2
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-08T13:01:35.425Z
---

# [Issue 2131]: [devkit-upgrade: keep scheduled upgrades within the current major; crossing a major needs an explicit dispatch](https://github.com/vig-os/devkit/issues/2131)

Follow-up 1 from ADR-harness (docs/rfcs/ADR-harness.md §6 and §8, wave 0; ADR merged in #2125).

Today devkit-upgrade resolves `releases/latest` and only checks that the current pin is not already at or ahead of it. Nothing checks the major version, so on the day 2.0.0 is published, every consumer would get a scheduled adoption PR for it.

Deliver:
- A scheduled run resolves the newest release **within the consumer's current major**.
- Crossing a major takes a `workflow_dispatch` with an explicit version.
- The change goes in both copies, devkit's own and the scaffolded consumer workflow, with tests.
- A `### Deprecated` CHANGELOG entry announces that the 33 issue-workflow skills and the worktree pipeline retire in 2.0.0, as §6 of the ADR states.

Ships in a 1.x minor (1.20.0) **before** 2.0.0, so consumers have the guard before the major exists.

Refs #2117, #2118
---

# [Comment #1]() by [gerchowl]()

_Posted on December 7, 2026 at 04:10 PM_

Fixed by #2133 (merged into dev as a15892b6). Ships in 1.20.0, before 2.0.0. Wording nit for the #2123 migration docs: state that `DEVKIT_AUTO_UPGRADE=false` goes in `.vig-os` on the base branch (`dev` under gitflow).

---

# [Comment #2]() by [gerchowl]()

_Posted on December 7, 2026 at 11:07 PM_

Released in [devkit 1.20.0](https://github.com/vig-os/devkit/releases/tag/1.20.0).

