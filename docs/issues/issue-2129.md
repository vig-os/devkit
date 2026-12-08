---
type: issue
state: closed
created: 2026-12-07T11:07:19Z
updated: 2026-12-07T23:07:51Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2129
comments: 2
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-08T13:01:35.909Z
---

# [Issue 2129]: [.vulnixignore: drop rsync@3.5.0 exception (fixed by #1821) and renew fzf before 2026-12-16](https://github.com/vig-os/devkit/issues/2129)

The `Expiration: 2026-12-16` blocks in `.vulnixignore` on dev turn `check-expirations` red on 2026-12-17.

- **rsync:** #1821 (merged as 732172f4) moved the nixpkgs pin to 3c1b4aef (2026-12-05), which ships rsync 3.5.2. The entry `CVE-2026-119741@rsync@3.5.0` no longer matches anything in the closure, so it and its rationale can be deleted. The first nightly `security-scan.yml` on dev after the merge confirms this.
- **fzf:** `CVE-2026-53432` and `CVE-2026-53433` are still unfixed at the new pin (fzf 0.72.0). They need fresh evidence and a new date on the Wednesday grid, or a backport. #2083 covers the bare-CVE keying.

Done when, before 2026-12-16, dev has no expired or stale 12-16 entries and the nightly dev scan is green.

Refs #2052, #2083, #1821

---

# [Comment #1]() by [gerchowl]()

_Posted on December 7, 2026 at 03:21 PM_

Fixed by #2130 (merged into dev as 13845aed): the rsync@3.5.0 exception is deleted and the fzf exceptions are renewed to 2027-01-27. It ships to main with the next release (2.0.0). If the first nightly dev scan on the new pin still reports rsync, reopen this issue.

---

# [Comment #2]() by [gerchowl]()

_Posted on December 7, 2026 at 11:07 PM_

Released in [devkit 1.20.0](https://github.com/vig-os/devkit/releases/tag/1.20.0).

