---
type: issue
state: open
created: 2026-12-06T21:50:30Z
updated: 2026-12-07T15:22:28Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2124
comments: 1
labels: feature
assignees: none
milestone: none
projects: none
parent: 2117
children: none
synced: 2026-12-07T17:55:53.575Z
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

