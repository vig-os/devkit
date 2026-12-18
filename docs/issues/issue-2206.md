---
type: issue
state: open
created: 2026-12-17T17:04:48Z
updated: 2026-12-17T17:04:48Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2206
comments: 0
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-18T07:58:17.436Z
---

# [Issue 2206]: [[FEATURE] Site-provided language caches (PyPI / npm / cargo) as a devkit profile, fail-open](https://github.com/vig-os/devkit/issues/2206)

## Problem

Self-hosted sites often run language package caches next to their runners: a PyPI index mirror (devpi-style), an npm pull-through proxy, and a cargo sparse-index proxy. devkit has no way to consume them. CI and dev shells fetch every wheel, tarball and crate from the internet, on every ephemeral runner.

Companion to #1891 (Nix substituters) and #2075 (uncached setup time on ephemeral pods).

## Proposal

Add a `.vig-os` / site-env driven profile, e.g. `DEVKIT_LANG_CACHES=auto|site|none`.

- **Discovery from the site, not the repo.** The runner or workspace environment advertises endpoints, for example through env vars the site injects. With `auto`, devkit uses them when present and does nothing otherwise.
- **Per-ecosystem wiring that respects project config:**
  - **uv/pip:** set `UV_DEFAULT_INDEX` / `PIP_INDEX_URL` only when the project doesn't pin its own index.
  - **npm:** set the registry only when it's unset, like `:=` semantics.
  - **cargo:** a marker-owned `$CARGO_HOME/config.toml` with source replacement, written only while the proxy answers a real request and removed otherwise. Project `.cargo/config.toml` must win (vendored and private-registry setups), and `cargo +toolchain` must keep working. Lessons learned: cargo ignores `CARGO_SOURCE_*` env for source tables, and `--config` on the command line overrides project config, so use neither.
- **Fail-open everywhere.** Probe with a short timeout against a real endpoint, not just a TCP accept, and fall back to upstream directly.
- **Read-only.** Never publish or push from CI to these caches.
- **`just doctor`** shows which caches are active and whether they answered.

## Acceptance

- With the site env present, `uv sync`, `npm ci` and `cargo fetch` hit the site caches.
- With it absent or dead, they go upstream without errors or long stalls.
- Project-level index/registry config always wins.
- Tests for each ecosystem, against a stub endpoint.
