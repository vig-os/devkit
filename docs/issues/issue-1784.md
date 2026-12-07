---
type: issue
state: open
created: 2026-09-29T15:45:33Z
updated: 2026-12-06T00:04:55Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/1784
comments: 3
labels: feature, area:workspace, area:workflow, semver:minor
assignees: none
milestone: none
projects: none
parent: 1776
children: none
synced: 2026-12-06T10:09:47.484Z
---

# [Issue 1784]: [[FEATURE] Nix: seeded CI cache + opt-in trusted release-cache push](https://github.com/vig-os/devkit/issues/1784)

### Description

Implementation of the Nix lane for the publish-lane spike #1769 (review on #1776). Per that review it is **CI infrastructure, not a `DEVKIT_PUBLISH` channel**: a seeded CI cache plus an opt-in trusted release-cache push.

### Problem Statement

Consumer flakes that export packages have no binary cache, so users rebuild from source and CI caching is ad hoc. devkit's own two-tier setup (the trusted blocking Cachix push in `release.yml`, plus `nix-cachix.yml`) is not available to consumers.

### Proposed Solution

- **Seeded CI cache:** `nix-community/cache-nix-action` with GC settings (per repo, untrusted).
- **Managed release-cache push** (opt-in `.vig-os` flag): an idempotent `cachix push` of the release closure in the **pre-publish window**, written only by the tag-protected trusted job, with per-repo write tokens.
- **Seeded:** a `nixConfig.extra-substituters` / `extra-trusted-public-keys` block in the flake template; document `accept-flake-config`.
- **Not adopted:** FlakeHub flake publishing (lock-in; `github:` refs against train tags suffice), and Magic Nix Cache (deprecated 2025-02-01).

### Alternatives Considered

FlakeHub Cache (OIDC, but paid per member and no ad-hoc push); attic (self-hosted, still labelled a prototype).

### Additional Context

Cachix has no OIDC as of Sep 2026, so a token is unavoidable. Same-repo PRs can poison a shared writable cache, so separate the CI and release caches. The 5 GiB OSS tier needs pinning and GC.

### Impact

Nix consumers get substitutable releases and faster CI.

### Changelog Category

Added

Refs: #1769, #1776

---

# [Comment #1]() by [DerDennisOP]()

_Posted on October 1, 2026 at 01:57 AM_

Hey! You might want to look into Gradient: https://wavelens.github.io/gradient/ :)

---

# [Comment #2]() by [gerchowl]()

_Posted on October 14, 2026 at 07:40 PM_

Two points for this design, from running crane-based Rust repos with self-hosted runners:

1. **Push the crane intermediates, not just the dev shell.** The expensive, reusable paths are `cargoArtifacts` (the `buildDepsOnly` output) and the check derivations. If only the dev-shell closure reaches the cache, every runner still rebuilds the dependency graph. Pushing `buildDepsOnly` outputs from trusted branches (main/dev) gives PR builds a warm start without ever giving them a token, which fits #1881.
2. **Leave room for a self-hosted backend.** Teams with their own build hosts often run Attic, with server-side signing and LRU GC. If the push step is written against a small interface (substituter URL + public key + a push command from secrets), a non-Cachix backend becomes configuration rather than a fork. One operational note on Attic: with the default SQLite backend, highly parallel pushes contend on the write lock. Push with low parallelism (`-j 2`) or use Postgres.


---

# [Comment #3]() by [gerchowl]()

_Posted on December 6, 2026 at 12:04 AM_

Scope note from epic #2115. Two adjustments would let this issue serve any cache, not only Cachix:

- **Pusher-agnostic.** The trusted push step should call a pusher the consumer configures (a `cachix push`, an `attic push` or any other command), with the token supplied by the consumer's secrets. devkit should not hard-code Cachix or describe attic as the alternative to avoid. Self-hosted consumers already run attic.
- **What to push = `ci.publish`** (#2108): the dependency derivation, dev shell and toolchain, not just the release closure. Those are what make CI and fresh worktrees warm.

The release-cache vs CI-cache split in this issue stays exactly as proposed. Same-repo PRs must never write to the cache that releases and other consumers trust.


