---
type: issue
state: open
created: 2026-10-30T00:32:40Z
updated: 2026-12-07T09:33:46Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/1977
comments: 1
labels: bug, security
assignees: none
milestone: 1.19.0
projects: none
parent: none
children: none
synced: 2026-12-07T11:17:38.484Z
---

# [Issue 1977]: [CVE-2026-111497 (CVSS 9.8) in brotli 1.2.0 fails the release vulnix gate](https://github.com/vig-os/devkit/issues/1977)

Found by the 1.18.1 candidate run (https://github.com/vig-os/devkit/actions/runs/40979727177), job "Vulnix CVE Gate":

```
1 unexcepted HIGH/CRITICAL or unscored vulnix finding(s) (CVSS >= 7.0 or no score):
  - CVE-2026-111497 (CVSS 9.8) in brotli 1.2.0
```

It's not in `.vulnixignore` on dev or on `release/1.18.1`. Triage is needed: which closure paths pull brotli in, whether a fixed brotli is in the locked or a newer nixpkgs, and whether the finding applies to how devkit uses brotli. Resolve it by a dependency fix, or by an evidence-based register entry with a short expiry. Never a blanket exception.
---

# [Comment #1]() by [gerchowl]()

_Posted on December 7, 2026 at 09:33 AM_

Re-verified on 2026-12-07 in #2126. The entry expired on 2026-12-02 and is
renewed to 2027-01-13. NVD re-analysed the CVE on 2026-12-03, and the
collision is unchanged: the `google:brotli` ranges still end below 1.2.1, and
`cpe:2.3:a:andybalholm:brotli:*:*:*:*:*:go:*:*` still lists versions below
1.2.7, which vulnix (with no vendor matching) applies to Google's native
1.2.1. The pin, #1821, nixos-26.05 head and nixpkgs-unstable head all ship
Google's 1.2.1, so no pin advance can clear it. The only exit is an NVD
correction of the Go-port CPE, or vendor-aware matching in vulnix. That is
worth reporting to NVD, if nobody has yet.

