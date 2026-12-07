---
type: issue
state: open
created: 2026-12-07T17:31:49Z
updated: 2026-12-07T17:32:03Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2145
comments: 0
labels: feature
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-07T17:55:49.756Z
---

# [Issue 2145]: [[FEATURE] Data lane: add a 'data-release latest' subcommand with numeric CalVer resolution](https://github.com/vig-os/devkit/issues/2145)

### Description
Add `data-release latest [--repo R] [--tag-prefix P]`. It prints the newest published data release (`version=`, `tag=`), resolved from the data tag namespace with numeric CalVer ordering. Only non-draft releases count.

### Problem Statement
`docs/DATA_RELEASE.md` tells consumers to hand-roll `gh api …/matching-refs/tags/data- | sort -t.`. The spike for #1754 found two real clients that get this wrong:
- nucl-parquet's `_resolve_latest_data_tag` scans a single page of 100 releases, so the newest data release drops off once enough code releases are cut between data refreshes.
- `/releases/latest` returns a code release, not a data release.

Every consumer reimplements the same thing, and each copy can carry these bugs.

### Proposed Solution
- Use the git matching-refs API, paginated, and keep only tags that parse as prefix + CalVer.
- Order versions numerically.
- Confirm the matching release exists and is published. A tag whose release isn't published counts as not yet landed, so skip it with a notice.
- Exit codes: 0 ok, 1 no release, 2 undetermined.

### Acceptance Criteria
- [ ] `2026.10.0` sorts above `2026.9.3`, and results are correct across more than 100 refs (pagination).
- [ ] Tags whose releases are drafts or missing are skipped.
- [ ] `docs/DATA_RELEASE.md` uses the command instead of the hand-rolled pipeline.

Refs: #1754

