---
type: issue
state: open
created: 2026-12-08T12:23:56Z
updated: 2026-12-08T12:23:56Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2197
comments: 0
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-08T13:01:28.928Z
---

# [Issue 2197]: [.vig-os.managed lists consumer-owned files, so scaffold drift fails on the 2.0.0-rc1 smoke test](https://github.com/vig-os/devkit/issues/2197)

Found by the 2.0.0-rc1 cross-repo smoke test. In devkit-smoke-test, CI run 48058037481 fails Scaffold Drift. The committed `.vig-os.managed` (written by the rc1 deploy/upgrade) lists `.github/workflows/direnv-smoke.yml` and `.github/workflows/repository-dispatch.yml`. Those are the smoke repo's own workflows. The clean re-scaffold the drift check runs doesn't list them, so the two differ.

`.vig-os.managed` (#2164/#2169) must contain exactly the files devkit's template manages for that consumer, never extra files present in the working tree. Root-cause where the upgrade path picks them up: for example, listing written destinations including files a consumer overlay or preserve step touched, or reading the tree instead of the template. Then make the list a pure function of the template, the mode, the feature groups and the preserve/exclude rules, identical between a fresh scaffold and an upgrade. Add a test where a consumer-owned workflow exists in `.github/workflows` and is NOT listed, both on a fresh scaffold and on an upgrade, so the drift check passes.

Blocks the 2.0.0 release. The fix lands on `release/2.0.0` via a bugfix PR (docs/RELEASE_CYCLE.md), then reaches dev through the sync. Refs #2164
