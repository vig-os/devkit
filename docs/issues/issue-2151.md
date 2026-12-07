---
type: issue
state: open
created: 2026-12-07T17:31:58Z
updated: 2026-12-07T17:32:13Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2151
comments: 0
labels: feature
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-07T17:55:46.323Z
---

# [Issue 2151]: [[FEATURE] Data lane: opt-in tessera (.tsra) package provider](https://github.com/vig-os/devkit/issues/2151)

### Description
Add `vig-os/tessera` (`.tsra`, with payload files stored as opaque blob blocks) as an opt-in data-lane package provider. This introduces the provider seam alongside the default `archive+manifest`.

### Problem Statement
The #1754 spike wanted tessera as the package format but deferred it after a pre-mortem against the released alpha.9:
- alpha.9 refuses signed files from alpha.1–5, and there is no migration path;
- `blob-series` drops directory paths;
- the file's sha256 is not reproducible;
- `aux/` is unauthenticated;
- the signature binds no release identity;
- the release binary has no OCI support.

The seal, per-block blake3 and offline verification held up.

### Blocked by
- vig-os/tessera#1189: format freeze and read-compatibility promise
- vig-os/tessera#1190: blob-series relative paths and streaming
- vig-os/tessera#1191: sealed release identity and per-member sha256
- vig-os/tessera#1192: cloud-enabled release binaries; crate-name clash
- vig-os/tessera#824: reproducible file bytes

### Proposed Solution
- A provider declared by `DEVKIT_DATA_PACKAGE_FORMAT=tessera`, with ops pack, members, root-digest and verify. A `provides:` set says what the format already guarantees, so the lane doesn't duplicate it.
- The lane never re-signs a `.tsra`. It checks `verify-sig --pubkey … --require-signer … --expect-release <tag>` and attests the final file's sha256.
- Pin the tessera binary from its GitHub release by version and sha256, never by crate name.
- Ship plain files alongside the `.tsra` while the format is young.

### Acceptance Criteria
- [ ] The provider seam exists; `archive+manifest` remains the default and is unchanged.
- [ ] A tessera release packages, verifies (online and offline) and reconciles.
- [ ] The release-identity replay test fails closed.

Refs: #1754

