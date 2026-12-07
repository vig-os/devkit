---
type: issue
state: open
created: 2026-12-07T16:45:37Z
updated: 2026-12-07T16:45:37Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2139
comments: 0
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-07T17:55:50.807Z
---

# [Issue 2139]: [install.sh container mode ignores the .vig-os pin, so a 1.x consumer silently crosses to 2.x](https://github.com/vig-os/devkit/issues/2139)

Follow-up A from #2138 (#2135).

**The problem:** when `install.sh` runs in container mode without `--version`, it ignores the existing `.vig-os` pin and scaffolds GHCR `:latest`. Direnv mode honours the pin (#1871). Promote still moves `:latest` to the newest final of any major. So after 2.0.0, a 1.x consumer that re-runs `install.sh --force` without `--version` crosses the major without being told.

**Proposal:** container mode resolves the version the same way `resolve_host_version` does, honouring the pin. Until that lands, MIGRATION.md says to always pass `--version`.

**Also (from the #2138 review):** `assets/workspace/.devcontainer/scripts/version-check.sh:43` reads `releases/latest`. While the Latest ceiling is 1, 1.x devcontainer users get no "update available" notice for 2.x. That is intended, but it should be documented in MIGRATION.md alongside the explicit way to cross a major.

Should land before or with 2.0.0. Refs #2117, #2135
