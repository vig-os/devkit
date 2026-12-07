---
type: issue
state: open
created: 2026-12-06T00:04:12Z
updated: 2026-12-06T00:04:32Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2113
comments: 0
labels: feature, discussion, priority:medium, effort:medium
assignees: none
milestone: Backlog
projects: none
parent: none
children: none
synced: 2026-12-06T10:09:43.311Z
---

# [Issue 2113]: [[FEATURE] Prototype: seed a branch's crane deps from the default branch's cargoArtifacts and measure](https://github.com/vig-os/devkit/issues/2113)

### Description

Prototype and measure seeding a branch's crane dependency derivation from the default branch's already-built dependency artifacts. A one-crate `Cargo.lock` change would then recompile only that crate and the crates that depend on it, instead of the whole dependency set.

### Problem Statement

crane's `buildDepsOnly` is one derivation keyed by the whole `Cargo.lock`. A PR that adds or bumps one crate pays a full cold dependency build in CI: minutes for a mid-size repo, around an hour for a large one. Grouped Renovate PRs (#2110) reduce how often this happens, but a hand-added dependency still pays it.

### Proposed Solution

- Pass the default branch's published `cargoArtifacts` as the starting `cargoArtifacts` of the branch's `buildDepsOnly`, opt-in via a `mkRustProject` option.
- Measure on a real repo, with a single-crate bump: compile count and wall time, with and without seeding.
- Verify that cargo's fingerprints actually match across the two vendor directories (unverified today: fingerprints and dep-info carry paths).
- Verify the derivation stays pure (it gains an input, the base artifacts) and that the result is reproducible enough to cache.

### Alternatives Considered

- crate2nix (per-crate derivations, checked-in `Cargo.nix`): it re-implements cargo's build and loses crane's checks. Keep it only as a measured fallback.
- Dynamic derivations: experimental in Nix, removed from Lix.

### Impact

If it works, a lockfile change costs only what changed, with no second build system.

### Changelog Category

Added

