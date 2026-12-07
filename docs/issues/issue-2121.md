---
type: issue
state: open
created: 2026-12-06T21:44:49Z
updated: 2026-12-07T16:25:01Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2121
comments: 2
labels: feature
assignees: none
milestone: none
projects: none
parent: 2117
children: none
synced: 2026-12-07T17:55:55.233Z
---

# [Issue 2121]: [harness: tracking SSOT, generated views, refcheck and prcheck as devkit mechanism](https://github.com/vig-os/devkit/issues/2121)

Part of #2117. Generic tracking items YAML with generated ROADMAP/MATRIX/briefs/NOW views, refcheck R1–R10 (including frozen accepted ADRs), and prcheck (scope from ADR Scope/Areas plus ownership.yaml, batch caps from harness.yaml). All repo-specific values come from consumer config; nothing is hard-coded. Emits harness events.

Refs: #2117
---

# [Comment #1]() by [gerchowl]()

_Posted on December 7, 2026 at 03:51 PM_

Design ruling for #2121 part 2 (the ordering of added severities). It fills a gap in ADR §2 L269–278 and doesn't change anything the ADR decided.

`derived` resolves to `next` (milestone is not a backlog milestone) or `backlog` (milestone is a backlog milestone). For ordering, it therefore sits **between** them. Lowest to most urgent: `backlog` < `derived` < `next` < `attached` < `blocking`. An added severity orders by its declared urgency on that scale, after any default that has the same urgency.

Part 2 adds this sentence to ADR §2 in the same PR, so the ADR stays the source of truth.

---

# [Comment #2]() by [gerchowl]()

_Posted on December 7, 2026 at 04:25 PM_

Part 1 is complete: #2134 (schemas, contract and vocabulary) and #2136 (loader, `harness check` and CLI) are merged into dev. Part 2 picks up these nits from #2136's review:
- `source.py:30`: catch `OSError` in `WorkTree.read` and raise `ConfigError`.
- `source.py:61`: pass `--literal-pathspecs` to git so `GitRef` and `WorkTree` agree on `:/x` paths.
- `config.py:46`: `_BULLET` should accept an empty header value (`:\s*(.*)`) so R9 reports the correct cause.
- `WorkTree` and `GitRef` handle symlinks differently; make them consistent.
- Part 2 also covers the edge-item triage invariant and the harness-check hook entry.

