---
type: issue
state: open
created: 2026-12-08T10:36:41Z
updated: 2026-12-08T10:36:41Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2191
comments: 0
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-08T13:01:30.570Z
---

# [Issue 2191]: [derive-branch-summary and resolve-branch read retired files by default (breaks in 2.0.0)](https://github.com/vig-os/devkit/issues/2191)

Found while retiring the legacy skills (#2190, #2123 slice 2). The `vig-utils` CLIs `derive-branch-summary` and `resolve-branch` read, by default, the branch-naming skill and `agent-models.toml`, both of which 2.0.0 retires. A consumer, or devkit's own hooks and workflows, still calling them after upgrading would fail or silently change behaviour.

To do:
- Find every caller: hooks, justfiles, workflows, scaffolded assets, docs.
- Decide per caller, against ADR §6. Either retire the CLI with the pipeline it served (the worktree pipeline used it), or give it a default that doesn't depend on a retired file.
- A CLI that stays must fail with a clear message when its input is missing, never with a traceback.
- Add tests, and a CHANGELOG `### Removed` or `### Changed` entry.

Blocks 2.0.0. Refs #2123
