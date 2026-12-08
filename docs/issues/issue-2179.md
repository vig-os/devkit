---
type: issue
state: open
created: 2026-12-08T05:39:00Z
updated: 2026-12-08T05:39:00Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2179
comments: 0
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-08T13:01:32.828Z
---

# [Issue 2179]: [prcheck accepts colliding tracking.views paths that harness check and render reject](https://github.com/vig-os/devkit/issues/2179)

Found in the review of #2178 (#2121 slice 5c).

`harness check` and `harness render` both reject view paths that collide (`check.py` `view_path_failures`), but the config loader prcheck uses accepts them. The case that matters is `views.matrix == views.roadmap`. The roadmap then counts as a wholly generated view in `counted_lines` before the roadmap splice runs, so its hand-written lines escape `size_cap`. The config is read at the base, so this takes a merged bad config. It hits consumers whose CI runs prcheck without `harness check`.

Fix: prcheck applies `view_path_failures` when it loads its config and fails closed. Also update `test_a_rename_between_two_generated_views_counts_nothing` (#2178), which relies on the invalid `matrix == now` config. Use the valid case instead: zero milestones and distinct paths, so the generated set is `{matrix, now}`. Keep the `<=`→`<` mutant killed.

Blocks 2.0.0, as part of #2121. Refs #2121
