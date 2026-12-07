---
type: issue
state: open
created: 2026-12-07T17:31:51Z
updated: 2026-12-07T17:32:05Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2146
comments: 0
labels: feature
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-07T17:55:49.199Z
---

# [Issue 2146]: [[FEATURE] Data lane: make reconcile O(1) in artefact size via server-side digests](https://github.com/vig-os/devkit/issues/2146)

### Description
Make `data-release reconcile`'s weekly check cost O(1) in artefact size.

### Problem Statement
`reconcile` currently downloads `MANIFEST.json` twice and every archive in full, every week. For a ~1 GB dataset (nucl-parquet) that is gigabytes of egress and minutes of CI per run. The spike (#1754 §8) warned that a confirmation that slows releases or burns egress tends to get disabled quietly.

### Proposed Solution
In this order:
1. Verify `MANIFEST.json` against its minisign signature (a few KB).
2. Compare each archive asset's server-side `.digest` (`sha256:…`, computed by GitHub at upload) and `size` with the signed manifest.
3. Optionally, sample a range request (`Range: bytes=0-63`) to confirm the asset is served and its format magic is correct.

Keep the full download for `verify <tag>` and for an explicit `reconcile --deep`. A null `.digest` (assets uploaded before GitHub exposed digests) stays a warning, and `--deep` resolves it.

### Acceptance Criteria
- [ ] The default reconcile transfers O(KB) regardless of archive size, and a test asserts no archive download happens.
- [ ] A digest or size mismatch is a violation (exit 1).
- [ ] `--deep` keeps today's behaviour.

Refs: #1754

