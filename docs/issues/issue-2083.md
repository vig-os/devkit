---
type: issue
state: open
created: 2026-11-17T19:35:24Z
updated: 2026-12-07T15:21:33Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2083
comments: 2
labels: bug
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-07T17:55:57.609Z
---

# [Issue 2083]: [.vulnixignore: fzf exceptions use bare CVE keys, so an fzf bump won't re-gate them](https://github.com/vig-os/devkit/issues/2083)

The two fzf entries in `.vulnixignore` (`CVE-2026-53432`, `CVE-2026-53433`) are bare CVE ids. Every other awaiting-upstream entry uses the exact `CVE@pname@version` form, so that a build of the package at another version is gated afresh. These two would stay excepted at any fzf version until their expiry, 2026-12-16 since #2081.

Ask: re-key them as `CVE-2026-53432@fzf@0.72.0` and `CVE-2026-53433@fzf@0.72.0`, using the exact pname and version strings the gate prints. Check whether any other entries use the bare form, and whether the policy in docs/CONTAINER_SECURITY.md should forbid it for new entries.

Found in the review of #2081. Related: #2052.
---

# [Comment #1]() by [gerchowl]()

_Posted on December 7, 2026 at 09:33 AM_

Heads-up from #2126: the rsync entry CVE-2026-119741@rsync@3.5.0 was renewed
to **2026-12-16**, the same Wednesday as the fzf block, so three entries expire
that day. The fzf block itself was not touched or re-keyed; that stays with
this issue. If the fzf reconcile lands after the pin advance (#1821), check
whether the rsync entry can be deleted in the same pass.

---

# [Comment #2]() by [gerchowl]()

_Posted on December 7, 2026 at 03:21 PM_

#2130 (merged as 13845aed) (#2129) renews the fzf block to 2027-01-27 with fresh evidence (pin 3c1b4aef and every 26.05 branch ship fzf 0.72.0; no backport open; NVD < 0.73.1 unchanged). It deliberately keeps the bare keys `CVE-2026-53432` / `CVE-2026-53433`, so this issue is still open: re-key them as `CVE-2026-53432@fzf@0.72.0` / `CVE-2026-53433@fzf@0.72.0`. Do it from the first nightly dev scan on the new pin, using the pname/version strings the gate prints. The new expiry date leaves room to do that before the block is reviewed again.

