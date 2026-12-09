---
type: issue
state: open
created: 2026-12-09T10:57:30Z
updated: 2026-12-09T10:57:30Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2202
comments: 0
labels: docs, priority:medium, area:docs, effort:medium
assignees: none
milestone: Backlog
projects: none
parent: none
children: none
synced: 2026-12-09T14:36:07.155Z
---

# [Issue 2202]: [[DOCS] RFC/ADR: Python project builds, plain uv for development and uv2nix only for artifacts from the same uv.lock](https://github.com/vig-os/devkit/issues/2202)

### Description

Write the ADR that scopes `mkPythonProject` (#2114) for **consumer projects**, alongside the accepted `ADR-uv2nix-pyproject-nix.md`. That ADR deferred uv2nix for devkit's own `pythonEnv` and the image, partly to protect the live `uv` dev loop.

### Proposed decision: uv for development, uv2nix for artifacts

- **`uv.lock` is the single source of truth.**
- **Development uses plain uv**, in the dev shell, with a host-provided `UV_CACHE_DIR` (#2108).
  - `uv add` / `uv sync` stay sub-second, editable installs work, and upstream wheels run as published.
  - Python dependencies are mostly prebuilt wheels, so the repeated work is download and unpack, which uv's own cache already deduplicates across projects and worktrees.
- **uv2nix builds only the packaged output, from that same `uv.lock`:** packages, container images, closures for machines without uv or network, and hermetic CI checks. uv2nix builds one derivation per package, so a lock change rebuilds only what changed.
- Projects that need only a dev loop (scripts, tools, libraries nobody packages) skip uv2nix.

### Why this does not contradict the accepted ADR

It leaves devkit's own `pythonEnv` and image untouched, and it does not regress the dev loop, because uv2nix never enters it.

### Open points for the ADR

- `nix-ld` vs devkit's shims for manylinux wheels in the dev shell on NixOS
- per-package overrides for sdists with build dependencies
- large binary packages (CUDA)

Part of epic #2115.

### Changelog Category

Added

