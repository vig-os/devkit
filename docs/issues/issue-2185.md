---
type: issue
state: open
created: 2026-12-08T07:18:39Z
updated: 2026-12-08T07:18:39Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2185
comments: 0
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-08T13:01:31.718Z
---

# [Issue 2185]: [harness context: measure imported files in the cached prefix, and close #2175's review leftovers](https://github.com/vig-os/devkit/issues/2185)

Follow-ups from the review of #2175 (#2124 slice B, merged). Architect rulings, filling §7/§3 gaps:

1. **The measured set includes files reached by `@` imports** from the auto-loaded files (transitively, with the same symlink and out-of-repo rules as R7). An imported file is loaded into the cached prefix too, which matches the #2124 imported-bytes ruling for budgets. Today an edit to an imported file changes the prefix without emitting `context.prefix_changed`. Fix it in `context.measured` (a guard module, so it is mutation-tested), with tests.
2. **Content comparison, not byte size, is the ruling.** `harness context diff` compares file content (stricter than §7's byte-size wording). Write it into ADR §7 as a ruling.
3. **Pin the workflow token.** Add a test asserting that `harness-context.yml` uses `GH_TOKEN: ${{ github.token }}`. A probe that swapped it for a PAT survived.
4. **Type hint:** `context.governing` returns `list[Adr]`.
5. **Stale comment:** `assets/workspace/.vig-os:183` still says "`harness` … scaffolds no files yet". Fix it.

Blocks 2.0.0. Refs #2124
