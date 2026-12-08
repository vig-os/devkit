---
type: issue
state: open
created: 2026-12-08T06:07:17Z
updated: 2026-12-08T06:07:17Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2181
comments: 0
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-08T13:01:32.327Z
---

# [Issue 2181]: [Flaky harness tests depend on git's loose-object storage](https://github.com/vig-os/devkit/issues/2181)

Seen in #2180's CI (run 47996951956, attempt 1, mutation shard 3, stats pass). `test_harness_prcheck_base.py::test_a_bad_base_or_an_unreadable_diff_fails_closed` failed with `FileNotFoundError`: the blob's loose object was missing, presumably already packed. The other 4 shards ran the same pass and passed, and so did the re-run. The same "delete the loose object" trick appears in `test_harness_refcheck_base.py:60` and `:72`.

The tests simulate an unreadable object by removing `.git/objects/xx/yyyy`, which assumes git stored it loose. If the object has been packed, that path doesn't exist.

Fix: make these tests independent of object storage. Options:
- disable auto-gc and packing in the fixture repo (`gc.auto=0`, `maintenance.auto=false`, `pack.*`), and assert the object is loose before deleting it;
- simulate the unreadable diff through the source abstraction rather than corrupting `.git`.

Root-cause it first, since default auto-maintenance thresholds shouldn't pack a tiny repo. A flaky test in the mutation stats pass can fail the Floor job. Blocks 2.0.0, as part of #2121. Refs #2121
