---
type: issue
state: open
created: 2026-11-06T01:15:46Z
updated: 2026-12-07T23:07:55Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2052
comments: 6
labels: area:image, security
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-08T13:01:39.805Z
---

# [Issue 2052]: [vulnix: new HIGH sqlite 3.53.3 and rsync 3.5.0 CVEs block the release gate (no nixpkgs fix yet)](https://github.com/vig-os/devkit/issues/2052)

The `release.yml` Vulnix CVE Gate failed for 1.19.0-rc4 (run 42140837792) on five findings published 2026-10-30 and 2026-11-03:

| CVE | Package | CVSS | Summary |
|---|---|---|---|
| CVE-2026-119373 | sqlite 3.53.3 | 7.8 AV:L/UI:R | FTS5 heap overflow, `fts5MergeRowidLists` |
| CVE-2026-119374 | sqlite 3.53.3 | 7.8 AV:L/UI:R | FTS5 heap overflow, `fts5DoSecureDelete`; needs a crafted DB file |
| CVE-2026-119379 | sqlite 3.53.3 | 7.8 AV:L/UI:R | session extension, `sqlite3changeset_apply` |
| CVE-2026-119586 | sqlite 3.53.3 | 7.8 AV:L/UI:R | CLI `.recover` dot-command injection |
| CVE-2026-119741 | rsync 3.5.0 | 7.5 AV:N | DoS in a public rsync daemon's delta-transfer sender |

Fixed upstream in sqlite 3.54.0/3.54.2 and rsync 3.5.2. **Not yet in nixpkgs**: the pinned rev, `nixos-26.05` and `nixpkgs-unstable` all carry sqlite 3.53.3 and rsync 3.5.0, with no CVE patches (checked 2026-11-06). The pin advance cannot fix this yet.

**Plan:** time-boxed exact-scope `awaiting-upstream` exceptions in `.vulnixignore`, expiring 2026-11-18 (Wednesday grid), each with a risk note. Then remove them through the weekly nixpkgs advance once the fixed versions land.
---

# [Comment #1]() by [gerchowl]()

_Posted on November 6, 2026 at 01:54 AM_

Exceptions landed in release/1.19.0 via #2053 (expire 2026-11-18). Follow-up note from review: NVD lists CVE-2026-119586 and CVE-2026-119741 without an upper version bound (versionEndExcluding null), although the descriptions say 'through 3.54.1' / 'before 3.5.2'. vulnix may therefore still flag sqlite 3.54.2 and rsync 3.5.2 after the pin advance, until NVD corrects the data. Expect a version-mismatch triage then, not a clean delete.

---

# [Comment #2]() by [gerchowl]()

_Posted on November 17, 2026 at 07:35 PM_

Reconciled on 2026-11-17, the day before the 2026-11-18 expiry, in #2081 (into `dev`). Nothing is fixed at the pin, so nothing is deleted. Each entry was re-verified and re-dated by its lever:

| Entry | Status, 2026-11-17 | New expiry |
|---|---|---|
| rsync CVE-2026-119741 | Fixed on `nixos-26.05` head `b349185b`: nixpkgs `190957f1` (rsync 3.5.0 -> 3.5.2, NixOS/nixpkgs#584501, carried by staging-next iteration 10, NixOS/nixpkgs#584522). The pin `08d3a975` and #1821's `f1e5c356` both predate it. **Exit: the next pin advance to a rev at or after `190957f1`; delete it then.** | 2026-12-02 |
| sqlite CVE-2026-119373 / -119374 / -119379 | Fixed in upstream 3.54.0 only; the fix commits are not in `version-3.53.4`. In nixpkgs, 3.54.0 is staging/unstable only (NixOS/nixpkgs#572495). Every 26.05 branch ships 3.53.3, and no backport PR is open. | 2026-12-09 |
| sqlite CVE-2026-119586 | **Correction:** sqlite 3.54.2 does not exist (the latest release is 3.54.1), and upstream rejects the CVE as "not a bug in the core SQLite library", with `--safe` as the mitigation. No version fixes it. It is now classed not-exploitable, and its exact `@3.53.3` key re-gates it at the sqlite bump. | 2026-12-09 |
| fzf CVE-2026-53432 / -53433 | Still 0.72.0 on every 26.05 branch. The only backport, NixOS/nixpkgs#572684, was closed unmerged; none is open. | 2026-12-16 |

On the review note above: NVD now gives every range an upper bound (`sqlite` < 3.54.0, or <= 3.54.1 for 119586; `rsync` <= 3.5.1). rsync 3.5.2 should therefore drop out cleanly; it should not need a version-mismatch triage. 119586 will need re-keying when sqlite moves to 3.54.x.

Verification:
- All seven are still live in the dev lane of nightly run 44099322680, and NVD shows no new HIGH CVE for these packages.
- With today set to 2026-11-19, `check-expirations` and `vulnix-gate` against that artifact both exited 1 before the change and both exit 0 after it.

Keep this issue open until the pin advance past `b349185b` deletes the rsync entry and a 26.05 sqlite >= 3.54.0 deletes the three FTS5/session entries. The dev-lane notice #2072 is resolved by #2081. The main-lane notice #2073 is resolved when the register reaches `main` through the release-neutral lane.


---

# [Comment #3]() by [gerchowl]()

_Posted on December 7, 2026 at 09:33 AM_

Reconciled again on 2026-12-07 in #2126, because the 2026-12-02 rsync entry
expired and the 2026-12-09 sqlite block was two days out. All five entries are
still live findings (dev lane of nightly run 45643400500, 2026-11-25, the last
scan before the register went red; the pin `08d3a975` has not moved since).

**rsync CVE-2026-119741: renewed once, to 2026-12-16.** The exit has not
changed: the pin advance past nixpkgs `190957f1`. That advance stalled.
#1821 never merged, and its latest CI run (46456042809) is red on the expired
glibc block. #1821's refreshed rev `9aa1957a` (2026-11-29) descends from
`190957f1` and ships rsync 3.5.2, as does nixos-26.05 head `64ac961a`. Once
#2126 lands, #1821 (or its 12-07 refresh) can go green. Merge it, then delete
the entry after the first nightly scan on the new pin. A second expiry means
the advance itself is broken.

**sqlite: renewed to 2027-01-06.**
- 119373 / 119374 / 119379: no change. Every 26.05 branch (nixos-26.05
  `64ac961a`, release `0cc73136`, staging `738fe424`, staging-next `6faa7aab`)
  and #1821's `9aa1957a` ship 3.53.3 with no CVE-named patches. No 26.05 PR
  for 3.54.x is open. nixpkgs-unstable `0239e853` ships 3.54.0.
- 119586: **correction to the 2026-11-17 note.** That note said "no version
  lever exists". Upstream has since committed CLI hardening on trunk (check-ins
  d684ccc9ec4e41d8, f2be7c2a98f2dc65, d486e997908bbd1b, 8981033053d69c0a),
  which is not in a release yet (3.54.1 is still the latest). nixpkgs carries
  them as CVE-named patches on staging (NixOS/nixpkgs#591125, merged
  2026-11-24). The 26.05 backport NixOS/nixpkgs#592796 is open with changes
  requested. vulnix credits CVE-named patches, so the pin advance that carries
  #592796 clears 119586 at 3.53.3.

Watch NixOS/nixpkgs#592796. It is the first sqlite lever that can move before
2027-01-06.

---

# [Comment #4]() by [gerchowl]()

_Posted on December 7, 2026 at 11:07 AM_

rsync: the nixpkgs pin advance #1821 (merged as 732172f4) brings in rsync 3.5.2, so the rsync@3.5.0 exception is now stale. It will be removed before its 2026-12-16 expiry. sqlite 3.53.3 is unchanged at the new pin.

---

# [Comment #5]() by [gerchowl]()

_Posted on December 7, 2026 at 03:21 PM_

The rsync half is done. #1821 merged as 732172f4 and moved the pin 08d3a975 -> 3c1b4aef (nixos-26.05 head, 2026-12-05). That rev descends from 190957f1 and ships rsync 3.5.2. The image env's derivation closure at the new pin has rsync-3.5.2 and no rsync-3.5.0, so #2130 (merged as 13845aed) deletes `CVE-2026-119741@rsync@3.5.0` and leaves a tombstone (#2129).

The sqlite half is unchanged. The new pin still ships sqlite 3.53.3, and all four `@sqlite@3.53.3` entries still expire on 2027-01-06 (#2126). Exits: a 26.05 sqlite >= 3.54.0 for 119373/119374/119379, and the backport NixOS/nixpkgs#592796 for 119586. Keep this issue open for sqlite.

---

# [Comment #6]() by [gerchowl]()

_Posted on December 7, 2026 at 11:07 PM_

The rsync half is released: the pin advance #1821 and the register cleanup #2130 shipped in [devkit 1.20.0](https://github.com/vig-os/devkit/releases/tag/1.20.0). sqlite stays open here (expiry 2027-01-06).

