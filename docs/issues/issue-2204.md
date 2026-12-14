---
type: issue
state: open
created: 2026-12-14T08:22:22Z
updated: 2026-12-14T08:22:22Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2204
comments: 0
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-14T17:08:38.471Z
---

# [Issue 2204]: [Rust toolchain source: rust-overlay (or nixpkgs) instead of fenix fromToolchainFile?](https://github.com/vig-os/devkit/issues/2204)

Consumers that pin a Rust toolchain through fenix's `fromToolchainFile` get an **eval-time** manifest fetch. Keeping that pure needs a hash, and the hash has to be refreshed on every toolchain bump.

One downstream fleet wraps this in a small hash-pinned flake shim that its devkit-based inputs reach via `inputs.fenix.follows`. Kept as a relative `path:` input, that shim cannot be fetched by Lix 2.95, which has no relative-path flake input support, so evaluation diverges between Nix and Lix.

#1894's nixifier matrix already records the trade-off: fenix `fromToolchainFile` needs a hash refresh per bump, rust-overlay is hash-free.

**Question:** should devkit's Rust toolchain source move to oxalica/rust-overlay (or nixpkgs rust where its version suffices), so consumers need no eval-time fetch or shim? Related: #1440 (whether crane + fenix should be devkit inputs at all).

Acceptance if adopted: `mkRustProject` builds the pinned `rust-toolchain.toml` toolchain with no eval-time network fetch and no per-bump hash; migration notes for consumers; #1894's matrix updated.
