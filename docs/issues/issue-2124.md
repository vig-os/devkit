---
type: issue
state: open
created: 2026-12-06T21:50:30Z
updated: 2026-12-08T08:08:49Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2124
comments: 7
labels: feature
assignees: none
milestone: none
projects: none
parent: 2117
children: none
synced: 2026-12-08T13:01:36.562Z
---

# [Issue 2124]: [harness: context layout as mechanism (AGENTS.md scaffold, layout guards, prefix-change discipline and telemetry)](https://github.com/vig-os/devkit/issues/2124)

Part of #2117. This makes context layout a first-class part of the harness: folders plus AGENTS.md give each agent focused context behind a stable cached prefix.

1. **Scaffold** (a harness init/upgrade step):
   - a root AGENTS.md template: stable and short; a folder map, the always-rules and the principles; no volatile state or generated lists;
   - a per-folder AGENTS.md template: the folder's rules plus a generated "governing ADRs" block from the ADR `Scope` lines;
   - a CLAUDE.md shim (`@AGENTS.md`) next to each;
   - a generated volatile-state file (NOW.md), read on demand and never imported.
2. **Guards** (mutation-tested):
   - every ownership-area or ADR-Scope directory has an AGENTS.md plus a shim;
   - line budgets for the root and nested files come from consumer config;
   - generated blocks appear only in nested files;
   - no auto-loaded file imports a volatile file (NOW, briefs, ledgers);
   - an optional total budget on the auto-loaded bytes along any directory path.
3. **Change discipline:**
   - a PR editing the root AGENTS.md or any other prefix file needs an owner-approval marker in the PR body, enforced by prcheck, because it flushes every agent's cache;
   - guidance on batching nested AGENTS.md edits.
4. **Measurement:**
   - a `context.prefix_changed` event (the files and bytes) when an auto-loaded file changes on the trunk;
   - the cache hit and cache-creation per lane from Claude Code's OTel export;
   - the ledger correlates hit-ratio drops with prefix changes.
5. **Guidance doc:**
   - stability ordering: shared prefix → folder rules and ADRs → volatile tail on demand;
   - fork vs fresh agents for cache reuse;
   - compaction only at landing boundaries.

Depends on #2118 (ADR), #2119 (events) and #2121 (refcheck/prcheck).

Refs: #2117
---

# [Comment #1]() by [gerchowl]()

_Posted on December 7, 2026 at 03:22 PM_

ADR-harness is accepted (merged in #2125). The fresh review raised a nit about this issue that the ADR leaves open. The implementing PR resolves it and states its choice in the PR body.

- §7 L1018: the seeded `refcheck.rules` list every rule except **R5, R7 and R8** (R5 and R8 need inputs that are null by default). Fix the wording when implementing.
- Cross-links with #2123: whichever lands second adds the links (see the comment on #2123).

---

# [Comment #2]() by [gerchowl]()

_Posted on December 8, 2026 at 01:35 AM_

Design rulings for #2124. The architect fills these §7 gaps; nothing decided changes. The PRs add them to ADR §7.

**Q1: what counts as a generated block.** It is any pair of lines `<!-- harness:<name>:begin -->` / `<!-- harness:<name>:end -->`, where `<name>` matches `[a-z][a-z0-9-]*`. That is the family `views` already uses for `harness:roadmap`. The governing-ADRs block is `harness:governing-adrs`. Guard 3 matches raw stripped lines, ignoring code fences (fail closed, the same way render splices raw lines):
- any such line in the root `AGENTS.md`/`CLAUDE.md` fails;
- in a nested file, an unpaired or misordered marker fails.

**Q2: imports and embeds.**
- *Imports* are Claude Code `@path` tokens at the start of a line or after whitespace, outside code spans and fences, resolved relative to the importing file. `@~/` and absolute paths point outside the repo and are ignored.
- *Embeds* are CommonMark image/embed syntax `![..](target)` whose target resolves (`refcheck.resolve`) to a match of a `context.volatile` glob.
- A plain link `[x](docs/NOW.md)` stays allowed: §7 wants NOW read on demand, and a link is how an agent is pointed at it.

**Derived readings, confirmed:**
- "roots at" means the glob's directory prefix before the first segment containing `*`.
- "ownership area" means the `area_paths` globs in `ownership.yaml`.
- "nested files" means the auto-loaded files other than the root pair.
- `path_max_bytes` is the sum of the auto-loaded bytes in the root plus in every context-directory ancestor along the path.

**Split, accepted:**
- **A1:** R7 (shared context derivation, guards 1–5, the CLAUDE.md import rule, `harness context template`, category-10 tests).
- **A2:** seeds (root AGENTS.md, the CLAUDE.md shim, NOW.md), the seed wording fix, prcheck's `context_marker` and the scaffold tests.
- **B:** `harness context diff` with `context.prefix_changed`, `harness-context.yml`, `docs/HARNESS_CONTEXT.md`, and the hook for the #2123 cross-link. B's PR body says `Closes #2124`.

---

# [Comment #3]() by [gerchowl]()

_Posted on December 8, 2026 at 01:56 AM_

Gap found by A1 (#2173): ADR §7 L1125/L1137 says `harness render` maintains the governing-ADRs block (`<!-- harness:governing-adrs:begin/end -->`) inside each per-folder `AGENTS.md`, built from the ADR `Scope` lines and written only between its markers. No slice implemented it. **Assigned to slice B** of #2124, which extends `views`/`render` and reuses the marker-splice code `harness:roadmap` uses. `render --check` must detect a stale block.

---

# [Comment #4]() by [gerchowl]()

_Posted on December 8, 2026 at 02:01 AM_

More rulings for #2124, confirming the A1 readings (#2173) so the ADR can list them as rulings:
- Only **live** ADRs (not superseded or rejected) define context directories, using the same filter as ownership.
- The **root** is a context directory too.
- `@` imports are followed **transitively**, with cycle protection, bounded by the tracked files.
- Import paths that leave the repo are ignored, per Q2.
- A generated block nested inside another fails.
- **Symlinks (new, from the review):** an import whose target, or any directory on its path, is a symlink fails R7 ("imports a symlink; import the file itself"). This fails closed, consistent with the symlinked-context-file rule, and stops NOW being laundered through a link.
- **Budgets:** `path_max_bytes` and the budgets also count the bytes of files reached by imports, because an imported file is loaded too (guard 4).

---

# [Comment #5]() by [gerchowl]()

_Posted on December 8, 2026 at 02:15 AM_

The symlink ruling also covers **embeds**: an embed (`![..](target)`) whose target, or any directory on its path, is a symlink fails R7 the same way an import does. Same reason: it fails closed, and no volatile file can be laundered through a link.

---

# [Comment #6]() by [gerchowl]()

_Posted on December 8, 2026 at 02:39 AM_

A1 (#2173) is merged. One open edge from its re-review: on case-insensitive filesystems (macOS), `@docs/now.md` loads `docs/NOW.md`, but the `context.volatile` glob match is case-sensitive. **Ruling:** R7 compares the import and embed paths it resolves against the volatile globs case-insensitively. That fails closed, and a fail-closed false positive costs only a rename. Implemented in A2, with a test.

---

# [Comment #7]() by [gerchowl]()

_Posted on December 8, 2026 at 08:08 AM_

Rulings confirmed from the review of #2187 (#2185, merged). Both follow "the same rules as R7":
- A file imported under a `context.volatile` name is refused by R7 and is **not** added to the measured set.
- Imports inside `context.prefix_files` entries are **not** followed. prefix_files are measured as listed, because they're named explicitly.

Add these two sentences to ADR §7 the next time the harness docs are touched (#2123 slice 3).

