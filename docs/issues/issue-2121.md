---
type: issue
state: open
created: 2026-12-06T21:44:49Z
updated: 2026-12-08T01:56:10Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2121
comments: 8
labels: feature
assignees: none
milestone: none
projects: none
parent: 2117
children: none
synced: 2026-12-08T13:01:38.164Z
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

---

# [Comment #3]() by [gerchowl]()

_Posted on December 7, 2026 at 06:11 PM_

Slice 1 of part 2 is complete: #2142 (tracking items, validate and triage) and #2144 (render and the views) are merged into dev. Nit from #2144's review, for the next slice (refcheck R1–R5): the view-path rule in `check.py:83-108` should also refuse view paths that are `*.yaml` under `tracking.dir`, which would otherwise be loaded as items, and paths listed in `harness_files`. The briefs-under-file-view check should also run in both directions.

---

# [Comment #4]() by [gerchowl]()

_Posted on December 7, 2026 at 08:39 PM_

Design rulings for part 2, slice 3 (R6–R10). The architect fills these gaps in ADR §5; nothing decided changes. The slice that implements each ruling adds it to ADR §5 as one or two sentences.

**Scope.** ADR §8's landing table puts **the R7 guards in #2124** (wave 4). R7 is therefore not part of #2121; its marker and "embeds" questions are settled with #2124.

**R8 (settings references).**
- The settings file is **TOML only**: `refcheck.settings.file` must end in `.toml`, and it is read with `tomllib`.
- A reference is an inline code span whose whole content is `<ref_prefix><dotted.key>`, for example ``setting:batch.open_prs_max``. The key path is dot-separated bare TOML keys through nested tables; quoted keys are unsupported and say so.
- A shown default is the inline text right after that span, in the same paragraph, of the form ` (default `VALUE`)`. `VALUE` is parsed as a TOML value (`tomllib.loads("v = " + VALUE)`) and compared for equality with the file's value. A `VALUE` that doesn't parse is an R8 failure, never a silent pass.
- For accepted (frozen) ADRs, R8 skips the body but checks the header lines (as parsed by `parse_adr`).

**R10 (frozen accepted ADRs).** Against the base, an accepted ADR may change only in these ways:
1. its header lines;
2. a **supersession note**: exactly one line, directly under the H1 title, matching `> Superseded by ADR-NNNN` (optionally followed by a link), added together with `Status` moving to `Superseded`;
3. sections appended at the end under `adr.amendment_heading`.

Any other changed line fails R10, and is reported with its line.

**Slices.** (a) R6 + R9 + R10; (b) R8 + the `harness.refcheck` event wiring.

---

# [Comment #5]() by [gerchowl]()

_Posted on December 7, 2026 at 09:07 PM_

R10 follow-up ruling, from the review of #2158. Implemented in slice 3b, with the ADR §5 sentence:
- **Status.** An accepted ADR's `Status` may change only to `superseded by <N>`. That change is valid only if the same diff adds the supersession note under the H1 naming the same N, and ADR N exists at the head. Otherwise R10 fails. This closes the supersede-without-note path, where a dangling Status would unfreeze the body on the next PR.
- **Header lines.** R10 allows changes only to the header keys the ADR defines (the ones `parse_adr` knows). A new or unknown `- Key: value` bullet counts as a body change.
- **Amendment heading.** It must match `adr.amendment_heading` exactly, or that text followed by `:` / whitespace / end of line. A prefix match is not enough.

---

# [Comment #6]() by [gerchowl]()

_Posted on December 7, 2026 at 11:07 PM_

The groundwork merged so far shipped inert in [devkit 1.20.0](https://github.com/vig-os/devkit/releases/tag/1.20.0). The full feature ships in 2.0.0, and this issue closes with that release link.

---

# [Comment #7]() by [gerchowl]()

_Posted on December 7, 2026 at 11:38 PM_

prcheck is complete on dev: #2162 (body parser), #2165 (runner and scope) and #2167 (edge items and caps). Slice 5 (the mutation-testing CI job) takes these nits from #2167's review:
1. A surviving mutant: the `GH_LIMIT` fail-closed in `prcheck._open_prs` is untested. Make the fake `gh` return 1000 rows.
2. The `gh` subprocess call has no timeout. Add one, and turn `TimeoutExpired` into a `ConfigError`.
3. The `counted_lines` generated-view exemption checks only `stat.new`. A rename onto a view path would skip the source's deleted lines, so check both paths.
Its baseline kill rate is then measured with these in place.

---

# [Comment #8]() by [gerchowl]()

_Posted on December 8, 2026 at 01:56 AM_

For the mutation job (#2172 and the survivor PRs): once #2173 (#2124 A1) lands, add the R7 guards module `vig_utils/harness/context.py` to the job's module list, as ADR §8 requires ("the R7 guards"). The survivor PR that follows A1's merge covers its survivors.

