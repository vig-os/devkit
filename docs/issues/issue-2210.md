---
type: issue
state: open
created: 2026-12-30T12:33:19Z
updated: 2026-12-30T12:33:19Z
author: github-actions[bot]
author_url: https://github.com/github-actions[bot]
url: https://github.com/vig-os/devkit/issues/2210
comments: 0
labels: security, security-scan
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-31T09:10:26.270Z
---

# [Issue 2210]: [Security exception register (main): exceptions expire 2027-01-06](https://github.com/vig-os/devkit/issues/2210)

The following security exceptions on `main` expire on **2027-01-06** — within 7 days. They are still valid; `check-expirations` starts failing every branch, both nightly lanes and the release train the day *after* that date.

- `CVE-2026-119373@sqlite@3.53.3` — `.vulnixignore` (7 day(s) left)
- `CVE-2026-119374@sqlite@3.53.3` — `.vulnixignore` (7 day(s) left)
- `CVE-2026-119379@sqlite@3.53.3` — `.vulnixignore` (7 day(s) left)
- `CVE-2026-119586@sqlite@3.53.3` — `.vulnixignore` (7 day(s) left)

- **Scanned ref:** `main`
- **Expiry date:** 2027-01-06
- **Workflow run:** https://github.com/vig-os/devkit/actions/runs/52750639444

**A renewal is a re-verification, not a date bump.** Before touching any date:

1. Read the latest nightly findings delta for this ref (the `nix-image-cve-scan-main` artifact on the most recent run) against the current closure.
2. **Delete** every entry the pin advance has cleared — the expiry grid exists so entries die rather than roll forward.
3. Renew only what is still genuinely accepted, re-stating the rationale, and snap the new date onto the Wednesday grid.

See `docs/CONTAINER_SECURITY.md` (*Exception registers* / *Expiry dates land on a Wednesday*). Close this issue once the register has been reconciled.
