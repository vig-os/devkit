---
type: issue
state: open
created: 2026-12-09T10:57:25Z
updated: 2026-12-09T10:57:25Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2200
comments: 0
labels: docs, priority:high, area:docs, effort:medium
assignees: none
milestone: Backlog
projects: none
parent: none
children: none
synced: 2026-12-09T14:36:08.478Z
---

# [Issue 2200]: [[DOCS] RFC/ADR: cache-friendly builds by default (crane as the single Rust builder, ci.publish contract, gates, release kinds)](https://github.com/vig-os/devkit/issues/2200)

### Description

Write the RFC/ADR (`docs/rfcs/ADR-cache-friendly-builds.md`) that epic #2115 rests on, for maintainer sign-off **before** #2108–#2112 are implemented.

### Decisions to record

1. **crane is the single Rust builder** behind `mkRustProject`.
   - It runs real cargo and ships the checks (clippy, nextest, doctest, doc, fmt, deny, audit).
   - Rejected:
     - crate2nix (re-implements cargo's build; needs a checked-in `Cargo.nix` and per-crate overrides in every repo). It stays a fallback that only a measured cost after #2110 and #2113 can reopen.
     - cargo2nix (barely maintained)
     - naersk and `buildRustPackage` (no advantage)
     - dynamic-derivation tools such as cargo-dyndrv (experimental in Nix, removed from Lix)
2. **The `ci.publish.<system>` contract** (#2108): what a publisher builds and pushes. devkit never names a cache, host or token.
3. **The host cache env convention** (`SCCACHE_DIR`, `UV_CACHE_DIR`, the pnpm store): used when the host sets it, a no-op otherwise.
4. **No shared or CI sccache.** It is unsigned, shared-write and useless inside the sandbox. Dev-shell host-local sccache (#1889) stays.
5. **Gates** (#2109) run as hooks and as flake checks (consistent with ADR-flake-checks-tier0). Exceptions use `guardrails-ok`.
6. **One grouped weekly lockfile change** per repo (#2110).
7. **Build-pin vs tooling releases** and the `buildPin` output (#2111).
8. **Shared libraries are released and pinned**, never tracked by branch. Parts that change together share one workspace (#2112).

### Evidence to cite

- A downstream measurement (a crane + pnpm consumer and a uv2nix consumer): a source-only change reuses the dependency layer (+3–4 derivations), but a cold runner always pays the full build because nothing is published.
- Downstream `Cargo.lock` churn of 29–65 changes per 90 days, ungrouped.
- The dated tooling matrix from #1894.

### Changelog Category

Added

