---
type: issue
state: open
created: 2026-12-06T00:04:06Z
updated: 2026-12-06T00:04:30Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2110
comments: 0
labels: feature, priority:high, effort:small, dependencies
assignees: none
milestone: Backlog
projects: none
parent: none
children: none
synced: 2026-12-06T10:09:44.926Z
---

# [Issue 2110]: [[FEATURE] Renovate template: group cargo minor/patch and lockfile maintenance into one weekly Cargo.lock change](https://github.com/vig-os/devkit/issues/2110)

### Description

Change the template Renovate defaults so each repo changes `Cargo.lock` about once a week, not once per updated crate.

### Problem Statement

`assets/workspace/.github/renovate-default.json` schedules Renovate weekly and groups minor/patch updates for GitHub Actions, Python and npm, but **not cargo**. So every crate update is its own PR, and the weekly `lockFileMaintenance` run adds yet another lockfile change.

With crane, every `Cargo.lock` change rebuilds the entire dependency derivation in CI:
- one downstream consumer changed `Cargo.lock` 65 times in 90 days
- another changed it 29 times
- each change is a full cold dependency build

### Proposed Solution

- A cargo `packageRules` entry grouping minor/patch into one weekly PR, `"cargo (minor and patch)"`. Majors stay separate.
- `lockFileMaintenance` folded into the same Monday window (same group, if Renovate allows), so the week ends up with one lockfile change.
- The same grouping for `nix` flake inputs.
- Vulnerability PRs keep bypassing the schedule. Security beats cache.

### Alternatives Considered

Monthly grouping: fewer rebuilds, but security-adjacent minor updates wait too long.

### Additional Context

#2109 and #2108 make the one weekly bump cheap for everyone except the builder that publishes it.

### Impact

Roughly 5× fewer full dependency rebuilds on active Rust repos.

### Changelog Category

Changed

