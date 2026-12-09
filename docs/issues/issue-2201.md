---
type: issue
state: open
created: 2026-12-09T10:57:27Z
updated: 2026-12-09T10:57:28Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2201
comments: 0
labels: docs, priority:medium, effort:small, area:docs
assignees: none
milestone: Backlog
projects: none
parent: none
children: none
synced: 2026-12-09T14:36:07.871Z
---

# [Issue 2201]: [[DOCS] Amend ADR-publish-lanes: pusher-agnostic Nix cache lane that pushes ci.publish](https://github.com/vig-os/devkit/issues/2201)

### Description

Amend `docs/rfcs/ADR-publish-lanes.md`: its Nix row ("CI infra: trusted release-cache push, CI cache, `nixConfig` substituters") should state two things:
- **The push step is pusher-agnostic.** The consumer configures the push command and token (Cachix, attic or anything else); devkit does not prescribe a vendor.
- **What gets pushed is `ci.publish`** (#2108): the dependency derivations, dev shell and toolchain, not only the release closure.

The release-cache vs CI-cache separation stays as written.

Implements the decision side of #1784 (see its scope comment). Part of epic #2115.

### Changelog Category

Changed

