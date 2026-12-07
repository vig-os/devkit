---
type: issue
state: open
created: 2026-12-07T17:31:52Z
updated: 2026-12-07T17:32:07Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2147
comments: 0
labels: feature
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-07T17:55:48.617Z
---

# [Issue 2147]: [[FEATURE] Data lane: shard data archives above GitHub's 2 GiB per-asset limit](https://github.com/vig-os/devkit/issues/2147)

### Description
Support data releases larger than GitHub's 2 GiB per-asset limit by sharding the archive.

### Problem Statement
`data-release package` refuses an archive over 2 GiB (exit 1, "sharding is not supported yet"). `MANIFEST.json` already carries an `archives` list, so the format allows several archives, but the packer only writes one.

### Proposed Solution
- Split the payload into several archives (`<name>-data-<v>.partNN.tar.zst`), each under a configurable ceiling (default 1.9 GiB).
- Assign files to shards deterministically (sorted relpaths, greedy fill), and never split a single file across shards. A single file over the ceiling stays a hard error with a clear message.
- `verify` and `reconcile` already iterate over `archives`. Extend the set-equality gate to the union of all shards.

### Acceptance Criteria
- [ ] Sharding is deterministic: the same payload gives byte-identical shards.
- [ ] The union of all shards' members equals the manifest; a file appearing in two shards is refused.
- [ ] The workflow uploads every shard, deriving the list from `MANIFEST.json`.
- [ ] `docs/DATA_RELEASE.md` drops the 2 GiB limitation.

Refs: #1754

