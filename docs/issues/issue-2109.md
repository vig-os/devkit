---
type: issue
state: open
created: 2026-12-06T00:04:04Z
updated: 2026-12-06T00:04:04Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2109
comments: 0
labels: feature, priority:high, area:workspace, effort:large
assignees: none
milestone: Backlog
projects: none
parent: none
children: none
synced: 2026-12-06T10:09:45.408Z
---

# [Issue 2109]: [[FEATURE] Guardrails: gates that keep consumers on the cache-friendly build (builder, shared pin, repro flags, lockfile, git-dep pins, no committed [patch])](https://github.com/vig-os/devkit/issues/2109)

### Description

Guard the cache-friendly defaults with gates. Each gate runs both as a pre-commit hook and as a `checks.pre-commit` flake check (via `nix/hooks.nix`), so skipping the local hook does not skip CI. Exceptions use the existing `guardrails-ok: <reason>` annotation, so they show up in review.

### Problem Statement

The defaults are only worth something if a consumer, or an agent working in one, cannot quietly route around them. Each of the following silently costs a full rebuild somewhere, or breaks cache reuse across hosts:
- a hand-rolled Rust derivation
- a nixpkgs that is not devkit's
- a committed `RUSTC_WRAPPER`
- a `branch =` git dependency

### Proposed Solution

| Gate | Fails on |
|---|---|
| `rust-builder` | a Rust package built outside `mkRustProject`: `buildRustPackage`, naersk, crate2nix or a raw `cargo build` derivation in the consumer flake |
| `shared-pin` | the consumer's locked nixpkgs (and Rust toolchain) differing from devkit's, without a declared exception |
| `rust-repro` | `target-cpu=native`, host `RUSTFLAGS`/`RUSTC_WRAPPER` in committed `.cargo/config.toml` or the flake |
| `cargo-lock` | a missing or out-of-sync `Cargo.lock`; build recipes without `--locked` |
| `no-cache-config` | a hard-coded substituter, public key or cache token in a consumer flake (that belongs to the host) |
| `git-dep-pin` | a git dependency with `branch =` (must be `tag =` or `rev =`) |
| `no-committed-patch` | a committed `[patch]` path override; and, in a library crate, a `[patch]` that dependents will not inherit |

The last row has a live example: vig-os/tessera#758, where a workspace `[patch]` on a fork means dependents silently build the upstream crate.

### Alternatives Considered

- Docs only: agents and humans ignore them, and nothing fails.
- CI-only gates: slower feedback, and the local hook is free.

### Additional Context

- `shared-pin` interacts with #1832 (inverting the template's `follows`). Whichever direction #1832 picks, the gate checks that the effective nixpkgs is the one the cache was built for.
- A required check only blocks merges if branch protection lists it. The consuming org's onboarding must set that; devkit cannot.

### Impact

The cache-friendly setup becomes the default that is hard to leave by accident.

### Changelog Category

Added

