---
type: issue
state: open
created: 2026-12-06T00:04:35Z
updated: 2026-12-09T10:57:46Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2115
comments: 0
labels: feature, priority:high, area:workspace, effort:large
assignees: none
milestone: Backlog
projects: none
parent: none
children: none
synced: 2026-12-09T14:36:09.774Z
---

# [Issue 2115]: [[EPIC] Cache-friendly Nix builds by default: one build per lockfile, publishable, guarded](https://github.com/vig-os/devkit/issues/2115)

### Description

Epic: every devkit project builds **once per lockfile**, its results are publishable to any binary cache, and the setup is the default that is hard to leave by accident.

### Problem Statement

A self-hosted consumer measured that a source-only change already reuses the dependency layer. But nothing is published, every runner and every fresh worktree builds cold, and each `Cargo.lock` change rebuilds all dependencies (up to ~5 changes a week on active repos). The fix splits cleanly:
- **devkit** defines what to build and cache, and guards it
- **the host infrastructure** provides builders, caches and cache directories

devkit stays generic: it never names a cache, host or token.

### Children

- [ ] #2200 ADR: cache-friendly builds by default (lands **before** #2108–#2112)
- [ ] #2201 ADR-publish-lanes amendment (decision side of #1784)
- [ ] #2202 ADR: plain uv for development, uv2nix only for artifacts (scopes #2114)
- [ ] #2108 `ci.publish` output, reproducible-build defaults, host cache env convention
- [ ] #2109 guard gates (hooks + flake checks, `guardrails-ok` exceptions)
- [ ] #2110 Renovate: one grouped weekly `Cargo.lock` change
- [ ] #2111 release policy: build-pin vs tooling releases, `buildPin` output, pre-build window
- [ ] #2112 cross-repo dev: `just link` path overrides, workspace-vs-versioned guidance
- [ ] #2113 prototype: seed branch deps from the default branch's `cargoArtifacts`
- [ ] #2114 `mkPythonProject` / `mkNodeProject` with the same shape
- [ ] #1784 (existing): push step becomes pusher-agnostic and consumes `ci.publish`
- [ ] #1889 (existing): dev-shell sccache reads a host-provided `SCCACHE_DIR`

### Decisions behind it

- **crane stays the one Rust builder.** It runs real cargo and ships the checks (clippy, nextest, doctest, doc, fmt, deny, audit). crate2nix re-implements cargo and needs a checked-in `Cargo.nix` and per-crate overrides in every repo; it stays a fallback, used only if #2113 and grouping still leave a measured cost.
- **No shared sccache in CI or derivations.** It is unsigned and shared-write, and does not work in the sandbox. Dev-shell-only, host-local sccache (#1889) stays.
- **Shared libraries are released and pinned**, not tracked at a branch.

### Changelog Category

Added


