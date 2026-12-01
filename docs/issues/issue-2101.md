---
type: issue
state: open
created: 2026-12-01T17:36:23Z
updated: 2026-12-01T17:36:23Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2101
comments: 0
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-01T19:00:38.203Z
---

# [Issue 2101]: [Rust pack: feature-powerset and MSRV checks; seed rust-version from the toolchain source](https://github.com/vig-os/devkit/issues/2101)

## Problem

The Rust pack has lint, deny, fmt, doc, doctest and nextest checks. It has no **feature-powerset** check and no **MSRV** check. Without them, two promises go untested:

- **Feature combinations:** a crate with features (`export`, `cases`, …) is only built with defaults or `--all-features`. A feature that silently needs another one turned on is never caught.
- **The workspace's `rust-version`:** it's never tested, and devkit seeds `1.95`. On NixOS fleet runners rustc comes from nixpkgs (1.98.1 today), and nixpkgs keeps one `rust_1_<minor>` per release, so `1.95` can't be built there at all. Nothing tells the adopter.

Found while adopting devkit 1.19.2's Rust pack in a private multi-crate workspace (2026-12-01).

## Proposal

1. **A powerset check** in `mkRustProject`'s check suite, plus a `just rust-powerset` recipe: `cargo hack --feature-powerset check --workspace --all-targets`. It's opt-out per crate for crates with large feature sets, e.g. `--depth`.
2. **An MSRV check:**
   - read `rust-version` from `[workspace.package]`, the one place it's written;
   - use the toolchain already on PATH if it's exactly that minor; otherwise use nixpkgs' `rust_1_<minor>`; otherwise fail and name the toolchain to install;
   - run `cargo check --workspace --all-targets --all-features --locked`, then the tests.

   The adopter's working version is a ~40-line script. Happy to contribute it.
3. **Seed `rust-version` from what the toolchain source can actually build:** the oldest `rust_1_<minor>` that nixpkgs still carries, not a fixed `1.95`. Document that dropping a release from nixpkgs means raising `rust-version`.

## Acceptance

- A repo whose optional feature needs another feature fails the powerset check.
- A repo whose code uses an API newer than `rust-version` fails the MSRV check.
- The scaffolded `rust-version` builds on the fleet's nixpkgs toolchain.

Related: #1887 (nextest config), #1833 (cold Rust adoption tracking).

