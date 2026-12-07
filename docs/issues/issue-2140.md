---
type: issue
state: open
created: 2026-12-07T16:45:39Z
updated: 2026-12-07T16:45:39Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2140
comments: 0
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-07T17:55:50.301Z
---

# [Issue 2140]: [Decide the 1.x maintenance line after 2.0.0 (per-major backwards guard and :latest)](https://github.com/vig-os/devkit/issues/2140)

Follow-up B from #2138 (#2135). **Needs an owner decision.**

Once 2.0.0 is published, the promote backwards guard (#1626) refuses any 1.x patch, because it compares against the highest published final of any major. `prepare-hotfix` cuts from `main`, which will be on 2.x by then. The CHANGELOG entry for #2131 implies 1.x keeps receiving patches, but today the release flow can't produce a 1.x patch after 2.0.0. It also means `releases/latest` stays frozen on the last 1.x until the Latest ceiling is raised.

Options:
1. **No 1.x maintenance after 2.0.0.** Say so in the #2131 entry, MIGRATION.md and RELEASE_CYCLE.md, and consumers cross when ready.
2. **A bounded 1.x maintenance line:**
   - a per-major backwards guard;
   - a maintenance branch (e.g. `main-1.x`) for `prepare-hotfix`;
   - per-major GHCR tags (`:1`, `:2`);
   - documentation of the window.

RELEASE_CYCLE.md currently records this as a known limit. Refs #2117, #2131, #2135
