---
type: issue
state: open
created: 2026-12-06T00:04:08Z
updated: 2026-12-06T00:04:08Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2111
comments: 0
labels: feature, priority:medium, area:workflow, effort:medium
assignees: none
milestone: Backlog
projects: none
parent: none
children: none
synced: 2026-12-06T10:09:44.243Z
---

# [Issue 2111]: [[FEATURE] Release policy: separate build-pin releases from tooling releases, expose a buildPin output, pre-build window](https://github.com/vig-os/devkit/issues/2111)

### Description

Mark devkit releases that change the **build pin** (nixpkgs, Rust toolchain, crane) as a separate kind, and expose the pin as a flake output. A publisher can then pre-build every consumer's dependency layer on the new pin before consumers bump.

### Problem Statement

Consumers follow devkit's nixpkgs (`nixpkgs.follows = "vigos/nixpkgs"`). A devkit release that moves nixpkgs or the toolchain therefore invalidates every compiled artifact in every consumer, and no tool can avoid that. Most devkit releases do not move the pin (gates, hooks, helpers, docs), yet consumers cannot tell the two apart. So:
- every devkit bump is treated as risky
- pin bumps arrive unannounced and hit a cold cache everywhere at once

### Proposed Solution

- **Two release kinds:**
  - *tooling* releases leave the build pin untouched
  - *pin* releases move nixpkgs, the toolchain or crane; they are rare and scheduled (e.g. monthly) and flagged in the changelog with a dedicated label
- **A `buildPin` flake output:** a small attrset (nixpkgs rev, toolchain version, crane rev) plus a hash. Consumers and publishers can then detect a pin change without diffing locks.
- **Pre-build window:** a pin release is tagged, and consumers' Renovate picks it up only after a short delay (e.g. 24 h, via Renovate `minimumReleaseAge` on the devkit input). During that delay a publisher builds every consumer's `ci.publish` on the new pin, so the bump PRs land on a warm cache.

### Alternatives Considered

Decouple consumers from devkit's nixpkgs entirely (#1832 direction): this loses dev-shell/image parity and multiplies the toolchains to cache.

### Additional Context

Relates to #441 (the release train) and #1832.

### Impact

Pin changes become planned, rare and pre-warmed. Tooling releases become free to adopt.

### Changelog Category

Added

