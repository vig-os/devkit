---
type: issue
state: open
created: 2026-12-06T00:04:13Z
updated: 2026-12-06T00:04:34Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2114
comments: 0
labels: feature, priority:low, area:workspace, effort:large
assignees: none
milestone: Backlog
projects: none
parent: none
children: none
synced: 2026-12-06T10:09:42.807Z
---

# [Issue 2114]: [[FEATURE] mkPythonProject (uv2nix) and mkNodeProject (pnpm) with the mkRustProject output shape](https://github.com/vig-os/devkit/issues/2114)

### Description

Add `mkPythonProject` (uv2nix / pyproject.nix) and `mkNodeProject` (pnpm) with the same output shape as `mkRustProject`: dev shell, checks, packages and `ci.publish`.

### Problem Statement

Rust has one helper with built-in checks and (with #2108) a publishable dependency layer. Python and JS consumers hand-roll their flakes, so their dependency layers are not published consistently, and the guards cannot target them.

### Proposed Solution

- `mkPythonProject`: uv2nix, following `docs/rfcs/ADR-uv2nix-pyproject-nix.md`. uv2nix already builds one derivation per package, so a `uv.lock` change rebuilds only what changed.
- `mkNodeProject`: pnpm via nixpkgs `fetchPnpmDeps`, which downloads all packages as one fixed-output derivation keyed by the lockfile. It fetches without compiling, unless packages build native code on install. Note: no maintained per-package npm/pnpm tool exists today (npm2nix archived 2017, node2nix unmaintained since 2023, the pnpm2nix forks quiet).
- Both emit `ci.publish` and honour the host cache env convention (`UV_CACHE_DIR`, the pnpm store).

### Impact

One build shape and one publish contract across Rust, Python and JS.

### Changelog Category

Added

