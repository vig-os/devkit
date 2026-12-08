---
type: issue
state: closed
created: 2026-12-07T16:00:10Z
updated: 2026-12-07T23:07:49Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2135
comments: 2
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-08T13:01:34.946Z
---

# [Issue 2135]: [Publish 2.x releases with make_latest=false until pre-guard devkit-upgrade copies are gone](https://github.com/vig-os/devkit/issues/2135)

Found in the review of #2133 (#2131).

The devkit-upgrade major guard lives in the consumer's workflow. Scheduled runs use the copy on the consumer's **default branch** (`main`), but under gitflow the adoption PRs land on `dev`. A gitflow consumer therefore keeps the old copy, which resolves `releases/latest`, until its own next dev→main release.

If 2.0.0 is marked GitHub "Latest", every consumer whose `main` still has a pre-guard copy gets a scheduled 2.0.0 adoption PR. That is exactly what #2131 is meant to prevent.

Proposal:
- Publish 2.x releases with `make_latest=false`, so `releases/latest` keeps resolving to the newest 1.x, until the pre-guard copies are gone.
- Define the exit criterion, for example a date, or N weeks after 1.20.0.
- Check what else reads `releases/latest` (install scripts, docs, badges) and confirm each one is fine with 1.x staying "Latest".
- Add the flag to the release workflow (`release.yml` / `promote-release.yml`), with a test, and document it in docs/RELEASE_CYCLE.md.

This must land before the 2.0.0 train. Refs #2117, #2131
---

# [Comment #1]() by [gerchowl]()

_Posted on December 7, 2026 at 04:45 PM_

Fixed by #2138 (merged into dev as 068a4006). Starting with 2.0.0, promote marks a release Latest only when its major is at or below `LATEST_MAJOR_CEILING` (1). docs/RELEASE_CYCLE.md describes the exit criterion.

---

# [Comment #2]() by [gerchowl]()

_Posted on December 7, 2026 at 11:07 PM_

Released in [devkit 1.20.0](https://github.com/vig-os/devkit/releases/tag/1.20.0).

