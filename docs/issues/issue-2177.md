---
type: issue
state: open
created: 2026-12-08T05:00:30Z
updated: 2026-12-08T07:20:18Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2177
comments: 2
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-08T13:01:33.312Z
---

# [Issue 2177]: [harness: a non-ATX adr.amendment_heading is schema-valid but R10 can never be satisfied](https://github.com/vig-os/devkit/issues/2177)

Found while killing refcheck mutants (#2176, #2121 slice 5b). R10 accepts amendments only as sections appended under `adr.amendment_heading`, and matches that heading as an ATX heading line. A configured value that isn't an ATX heading (for example plain text without `#`) passes the config schema, but no change to an accepted ADR can ever match it. Every amendment then fails R10, and the error doesn't point at the config.

Fix: the `harness.v1` schema (or contract validation) rejects an `adr.amendment_heading` that isn't a single ATX heading (`^#{1,6} \S.*$`). Test it, and state it in ADR §5's R10 ruling.

Blocks 2.0.0, as part of #2121. Refs #2121
---

# [Comment #1]() by [gerchowl]()

_Posted on December 8, 2026 at 05:04 AM_

Another case for tightening the schema here, found in #2176's review: **indented ATX headings**.

`refcheck._appended` takes the heading level from `_ATX = re.compile(r"(#{1,6})\s")`, matched at the start of `adr.amendment_heading`. An amendment heading with 1–3 leading spaces, such as `' ###### Amendment'`, is a valid CommonMark ATX heading (depth 6), but `_ATX` does not match it, so `_appended` falls back to level 6.

- That fallback happens to equal the real depth for `######`, so such an amendment is accepted today. `test_r10_an_indented_atx_amendment_heading_is_accepted` pins this.
- For a shallower indented heading, such as `' ## Amendment'`, the fallback level 6 is not the heading's real depth (2). `_appended` requires the first appended line to be a heading at depth `min(depth, 6)` = 6, so every amendment is rejected. This is the same can-never-be-satisfied problem as the non-ATX case.

So when the schema is tightened, it should decide whether indentation is allowed: either reject leading spaces, or have `_appended` read the level after stripping up to three spaces of indentation.


---

# [Comment #2]() by [gerchowl]()

_Posted on December 8, 2026 at 07:20 AM_

Architect ruling, from the review of #2184. Tightening `adr.amendment_heading` inside contract 1 is **allowed**. Checked against the `1.20.0` tag: it shipped only `vig_utils/harness/{contract,vocabulary,errors}.py` and the schema files. It had no `harness` CLI entry point, no config loader, no scaffolded seeds and no `harness` feature group, so no consumer could ever load or validate a contract-1 config with 1.20.0. **2.0.0 is the first release where contract 1 can be used**, so contract-1 changes before 2.0.0 are not a consumer-visible tightening.

Record this in ADR §2 ("contract 1 is first consumable in 2.0.0; schema files that shipped earlier without a loader don't count as a release of the contract") and in the CHANGELOG entry. The ADR §5 rule that a devkit upgrade never newly fails a consumer's gate applies from 2.0.0 on.

