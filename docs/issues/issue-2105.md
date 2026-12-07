---
type: issue
state: closed
created: 2026-12-03T04:35:34Z
updated: 2026-12-07T09:33:59Z
author: github-actions[bot]
author_url: https://github.com/github-actions[bot]
url: https://github.com/vig-os/devkit/issues/2105
comments: 1
labels: security, security-scan
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-07T11:17:36.114Z
---

# [Issue 2105]: [Security exception register (dev): exceptions expire 2026-12-09](https://github.com/vig-os/devkit/issues/2105)

The following security exceptions on `dev` expire on **2026-12-09** — within 7 days. They are still valid; `check-expirations` starts failing every branch, both nightly lanes and the release train the day *after* that date.

- `CVE-2026-119373@sqlite@3.53.3` — `.vulnixignore` (6 day(s) left)
- `CVE-2026-119374@sqlite@3.53.3` — `.vulnixignore` (6 day(s) left)
- `CVE-2026-119379@sqlite@3.53.3` — `.vulnixignore` (6 day(s) left)
- `CVE-2026-119586@sqlite@3.53.3` — `.vulnixignore` (6 day(s) left)

- **Scanned ref:** `dev`
- **Expiry date:** 2026-12-09
- **Workflow run:** https://github.com/vig-os/devkit/actions/runs/47036280532

**A renewal is a re-verification, not a date bump.** Before touching any date:

1. Read the latest nightly findings delta for this ref (the `nix-image-cve-scan-dev` artifact on the most recent run) against the current closure.
2. **Delete** every entry the pin advance has cleared — the expiry grid exists so entries die rather than roll forward.
3. Renew only what is still genuinely accepted, re-stating the rationale, and snap the new date onto the Wednesday grid.

See `docs/CONTAINER_SECURITY.md` (*Exception registers* / *Expiry dates land on a Wednesday*). Close this issue once the register has been reconciled.
---

# [Comment #1]() by [gerchowl]()

_Posted on December 7, 2026 at 09:33 AM_

Resolved on dev by #2126 (de28bd9e): every entry is re-verified and renewed. The next expiry is 2026-12-16. Main gets it in the next release.

