---
type: issue
state: open
created: 2026-12-07T17:31:55Z
updated: 2026-12-07T17:32:10Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2149
comments: 0
labels: feature
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-07T17:55:47.505Z
---

# [Issue 2149]: [[FEATURE] Data lane: publish a signed data-releases.json index as a stable latest pointer](https://github.com/vig-os/devkit/issues/2149)

### Description
Publish a signed `data-releases.json` index, a stable, verifiable "latest" pointer for data releases.

### Problem Statement
Clients currently need either API access with pagination (see the `data-release latest` follow-up) or knowledge of the tag namespace. Air-gapped and offline consumers, and simple `curl` clients, want one signed document that lists every data release with its manifest digest.

### Proposed Solution
- After `landed`, the lane regenerates `data-releases.json`. It lists `{tag, version, commit, manifest_sha256, published_at}` for every data release, sorted numerically, and is signed with the same minisign key.
- Publish it at a stable URL, for example as an asset on a dedicated, non-immutable `data-index` release or on GitHub Pages. Pick one in the design.
- Move it only after the release has landed on every enabled target.

### Acceptance Criteria
- [ ] Index verifiable offline with the pinned key.
- [ ] `data-release latest --index URL` reads it.
- [ ] Reconcile checks that the index agrees with the published releases.

Refs: #1754

