---
type: issue
state: open
created: 2026-10-14T19:40:23Z
updated: 2026-12-06T00:04:56Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/1889
comments: 1
labels: feature, area:workspace, effort:small
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-06T10:09:46.695Z
---

# [Issue 1889]: [[FEATURE] Rust: opt-in sccache for the dev shell (persistent dir, never inside crane derivations)](https://github.com/vig-os/devkit/issues/1889)

### Description

devkit has no compile-cache story for the Rust dev loop. Crane's `buildDepsOnly` caches dependencies at Nix granularity for `nix flake check` and packages, but local `cargo` in the dev shell (and in every worktree) recompiles the same dependency graph again and again.

### Problem Statement

- Every worktree and every clean rebuilds identical dependency crates.
- Downstream repos that want sccache end up hand-rolling it: wrapper scripts, `RUSTC_WRAPPER` in the shellHook, server lifetime and temp-dir fixes. Each reinvents the same pitfalls: a server endpoint or temp dir under a per-shell `TMPDIR` that disappears, cache size limits, and running inside builds where it can't work.

### Proposed Solution

An opt-in rust-module knob, e.g. `DEVKIT_RUST_SCCACHE=1` in `.vig-os` / `modules.rust.sccache = true`:

1. **Dev shell only.** Set `RUSTC_WRAPPER = sccache`, a persistent per-user `SCCACHE_DIR` (default `~/.cache/sccache`, not a per-shell temp dir) and `SCCACHE_CACHE_SIZE` with a sane default. Optional remote backend via the standard env vars (S3/WebDAV/Redis/GHA) for teams.
2. **Explicitly not inside crane derivations.** The Nix sandbox blocks it, and exposing it (`extra-sandbox-paths`, `__impure`) trades away reproducibility. Crane's `cargoArtifacts` is the cache for Nix builds. Say so in the docs, so nobody tries.
3. **Document the incremental interaction.** sccache skips incremental compilations, and cargo only compiles workspace members incrementally. Dependencies, the bulk, are cached, while the local crate keeps its incremental speed. No `CARGO_INCREMENTAL=0` is needed in the dev loop. CI is different: setting it there is a separate decision.
4. A `just cache-stats` recipe (`sccache --show-stats`) so users can see whether it's earning its keep.

### Alternatives Considered

- `Swatinem/rust-cache` in CI only: helps CI, not the local or worktree loop.
- Shared target dirs: lock contention (see #1888).

### Impact

Opt-in; no behaviour change unless enabled.

### Changelog Category

Added

---

# [Comment #1]() by [gerchowl]()

_Posted on December 6, 2026 at 12:04 AM_

Context from epic #2115: this issue **stays**. Shared/CI sccache is out (unsigned, shared-write, useless inside the sandbox), but dev-shell-only, host-local sccache is the right tool for one case: many fresh worktrees per host. Each starts with an empty `target/` and would otherwise compile every dependency.

One adjustment: read `SCCACHE_DIR` from the environment when the host provides one, the convention from #2108, and fall back to the persistent per-user dir otherwise. The host then decides where the cache lives and how large it may grow.

Open question to measure, not assume: sccache cache keys include absolute paths, and every worktree has a different path, so hit rates across worktrees need checking.


