---
type: issue
state: open
created: 2026-12-06T00:04:02Z
updated: 2026-12-06T00:04:29Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2108
comments: 0
labels: feature, priority:high, area:workspace, effort:medium
assignees: none
milestone: Backlog
projects: none
parent: none
children: none
synced: 2026-12-06T10:09:45.809Z
---

# [Issue 2108]: [[FEATURE] Nix: ci.publish output, reproducible-build defaults and host cache env for mkRustProject](https://github.com/vig-os/devkit/issues/2108)

### Description

Make every `mkRustProject` consumer cache-friendly by default: a well-known flake output that lists what is worth caching, reproducibility defaults inside derivations, and an env-var convention so a host can lend the dev shell its cache directories.

### Problem Statement

A Rust project built with `mkRustProject` produces a crane dependency derivation (`cargoArtifacts`), packages, checks and a dev shell. Nothing tells an external publisher (CI, a fleet build host, a release job) **which** of those outputs are worth pushing to a binary cache. Each consumer would have to hand-write the list, and it would drift.

Without a publisher, every fresh runner and every fresh worktree compiles the full dependency set from scratch. A downstream measurement on two consumers (a crane + pnpm app with ~650 derivations, and a uv2nix app with ~110) found:
- a source-only change adds 3–4 derivations: the dependency layer is reused when it is present
- nothing was in any binary cache, so a cold runner always pays the full build

Host-specific settings also break cross-host reuse silently. Examples: `target-cpu=native`, host `RUSTFLAGS`, or `CARGO_INCREMENTAL` left on inside derivations.

### Proposed Solution

1. **`ci.publish.<system>`**, a flake output emitted by `mkRustProject` and exported by the template. It lists the store paths worth caching: the crane dependency derivation (`cargoArtifacts`), the dev shell, the toolchain and the default package. A publisher runs `nix build .#ci.publish.<system>` and pushes the closure. That is the whole contract, with zero per-repo knowledge.
2. **Reproducibility defaults in derivations:**
   - `CARGO_INCREMENTAL=0`
   - the toolchain only from the pinned input
   - no host CPU flags
   - all overridable, but overriding them is gated (gated by #2109)
3. **Host cache env convention for the dev shell.** If the host sets them, the dev shell uses them; otherwise it changes nothing and never fails:
   - `SCCACHE_DIR` (with #1889)
   - `UV_CACHE_DIR`
   - the pnpm store dir
4. **Docs:** one section in `docs/NIX.md` describing the contract.

### Alternatives Considered

- Each consumer lists its own cache set: this drifts, and the publisher needs per-repo knowledge.
- Push everything (`checks` included): it bloats the cache with check outputs nobody substitutes.

### Additional Context

- Builds on #1784, whose push step should consume `ci.publish`.
- #1889 owns the sccache half of item 3.
- #1894 explains the stack.

### Impact

Any devkit Rust repo becomes substitutable by any publisher without per-repo setup.

### Changelog Category

Added

