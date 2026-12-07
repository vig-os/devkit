---
type: issue
state: open
created: 2026-12-07T17:31:54Z
updated: 2026-12-07T17:32:08Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2148
comments: 0
labels: feature
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-07T17:55:48.068Z
---

# [Issue 2148]: [[FEATURE] Data lane: ship HF/OCI/Zenodo mirror recipes with per-target landing probes](https://github.com/vig-os/devkit/issues/2148)

### Description
Ship the data-lane mirror recipes as code (Hugging Face dataset, OCI/ghcr via `oras`, Zenodo), with a landing probe per enabled target.

### Problem Statement
The lane calls the consumer-owned `data-release-mirror.yml` seam. It is a no-op, and the recipes exist only as prose in `docs/DATA_RELEASE.md`. nucl-parquet's hand-maintained HF mirror once published a wrong licence (nucl-parquet#234) and once stayed green while pushing nothing (#283). Copy-paste mirrors drift.

### Proposed Solution
- Mirror composites managed by devkit, called from the seed:
  - **HF:** real files plus the signed manifest at a pinned revision, never a container. The dataset card is generated from the repo's licence record.
  - **OCI:** `oras push` of the archive(s), manifest and signature.
  - **Zenodo:** API upload of the release assets. The GitHub–Zenodo integration archives the source tree, not release assets, so it isn't usable here.
- Each target is enabled by a repository variable. If the variable is set but its secret is missing, the job fails.
- A per-target landing probe using the least authority a consumer would have:
  - HF: revision resolves and LFS sha256 equals the manifest.
  - OCI: digest by tag.
  - Zenodo: checksums.
- Document the retirement path.

### Acceptance Criteria
- [ ] Each recipe is enabled by its variable and fails loudly when the secret is missing.
- [ ] A landing probe runs per enabled target.
- [ ] Mirror metadata is generated, never hand-written.

Refs: #1754

