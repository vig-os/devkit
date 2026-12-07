---
type: issue
state: open
created: 2026-12-07T17:31:57Z
updated: 2026-12-07T17:32:11Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2150
comments: 0
labels: feature
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-07T17:55:46.926Z
---

# [Issue 2150]: [[FEATURE] Data lane: support the many-small-files regime and a probe-target recipe](https://github.com/vig-os/devkit/issues/2150)

### Description
Support the many-small-files regime in the data lane (tens of thousands of files per release, e.g. morepet/mat-vis at about 28k files), plus a `probe-target` recipe that measures a target's real limits before a layout is fixed.

### Problem Statement
The MVP packs one archive and lists every file in `MANIFEST.json`. At 28k+ files:
- the manifest is several MB;
- HF's tree API caps at 1000 entries per page, with directories counted as entries (mat-vis#238);
- per-commit and commit-rate limits matter.

mat-vis reversed its container decision twice, two days apart, after measuring. The #1754 spike comments describe this regime in detail.

### Proposed Solution
- Measure first with `just data-release-probe-target`: a throwaway-branch probe of per-commit latency, directory and file ceilings, and commit-rate headroom.
- Then decide the manifest layout (single file vs. sharded index) and the mirror layout.
- Confirmation must never enumerate files through a paginated tree API. Read the committed manifest at a pinned revision instead.

### Acceptance Criteria
- [ ] Probe recipe exists and is documented as a pre-layout step.
- [ ] A 30k-file fixture packages, verifies and reconciles within a stated time and memory budget.

Refs: #1754

