---
type: issue
state: open
created: 2026-12-06T00:04:10Z
updated: 2026-12-06T00:04:31Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2112
comments: 0
labels: feature, priority:medium, area:workspace, effort:small
assignees: none
milestone: Backlog
projects: none
parent: none
children: none
synced: 2026-12-06T10:09:43.794Z
---

# [Issue 2112]: [[FEATURE] Cross-repo dev: a just link helper for path overrides, and workspace-vs-versioned guidance for agents](https://github.com/vig-os/devkit/issues/2112)

### Description

Support developing several standalone repos that depend on each other (e.g. a library and an app consuming it) without churning `Cargo.lock` on every library commit. Add a `just link` / `just unlink` helper and agent-facing guidance.

### Problem Statement

When an app pins a sibling library by git rev or tag, every new library revision changes the app's `Cargo.lock`. crane then rebuilds the app's **whole** dependency derivation, third-party crates included. Tracking a fast-moving sibling this way means constant full rebuilds.

### Proposed Solution

- **`just link <crate> <path>` / `just unlink <crate>`:** write and remove a `[patch]` path override in an **untracked** `.cargo/config.toml`, e.g. `[patch."https://github.com/org/lib"] lib = { path = "../lib" }`. cargo compiles the sibling incrementally in the dev loop, and the lockfile does not move. The `no-committed-patch` gate (#2109) keeps it out of commits.
- **Guidance** in `nix/home/claude/vigos.md` and `docs/NIX.md`:
  - parts that usually change together belong in **one cargo workspace**; crane keeps workspace members out of the dependency derivation, so editing them never rebuilds third-party crates
  - truly standalone parts are **released**, and consumers pin releases and bump them in the weekly batch
  - never point a consumer at a branch
  - extend `mkRustProject` rather than hand-rolling a build

### Alternatives Considered

Committed `[patch]` path deps break CI and other clones, and do not propagate to dependents.

### Impact

Cross-repo development stays incremental. Lockfile changes become deliberate.

### Changelog Category

Added

