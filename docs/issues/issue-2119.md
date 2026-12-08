---
type: issue
state: open
created: 2026-12-06T21:44:47Z
updated: 2026-12-07T23:07:53Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2119
comments: 6
labels: feature
assignees: none
milestone: none
projects: none
parent: 2117
children: none
synced: 2026-12-08T13:01:39.293Z
---

# [Issue 2119]: [harness: telemetry event schema and emitter (.harness/events.jsonl, optional OTLP)](https://github.com/vig-os/devkit/issues/2119)

Part of #2117, implementing the ADR (see the sibling ADR issue). An event schema plus a vig_utils emitter. Resource attributes: repo, harness.version, devkit.version, role, lane. Events go to a git-excluded `.harness/events.jsonl`, or to OTLP when an endpoint is set. Aggregates only: no content, no personal data.

Refs: #2117
---

# [Comment #1]() by [gerchowl]()

_Posted on December 7, 2026 at 03:22 PM_

ADR-harness is accepted (merged in #2125). The fresh review raised a nit about this issue that the ADR leaves open. The implementing PR resolves it and states its choice in the PR body.

- §3 vs §5: the `report` values in `harness.deliver` are numeric only. The "nested closed map" wording in §3 L427 is dropped, and the deliver contract in §5 wins.
- §3: state the types of `samples`, `rules_enabled`, `implements`, `cross_scope` and `notes`. Prefer counts and bounded identifiers. If any must be a list, add `arrayValue` to the allowed value types and to the schema-walker test. `notes` must not be free text.

---

# [Comment #2]() by [gerchowl]()

_Posted on December 7, 2026 at 05:09 PM_

Slice 1 (#2141: event schemas, strict decoder and the no-free-string walk) is merged into dev. Slices 2 and 3 take these nits from its review:
- `record.severityNumber` const 9 also accepts `9.0`. Add `"type": "integer"`; slice 3's Collector round trip must prove it.
- `samples`/`round` reuse `#/$defs/pr` for "minimum 1". Add a `positive` def instead.
- `$defs/version`: bound the prerelease and build segments.
- `TYPED` appears in both `test_harness_event_walk.py` and `test_harness_schema_shape.py`. Share it from one test helper.

---

# [Comment #3]() by [gerchowl]()

_Posted on December 7, 2026 at 05:31 PM_

Design ruling (architect, fills an ADR §3 gap; nothing decided changes): how the harness computes its own resource attributes. Slice 2 (#2143) keeps the emitter taking a caller-supplied `Stamp`. Slice 3 adds `Stamp.from_config(source)`, which takes the same `WorkTree`/`GitRef` source as the loader and computes the attributes:

- `repo`: `DEVKIT_REPO` from `.vig-os`, which is the slug the migration notes already point at. If it is missing or malformed, fail closed.
- `devkit.version`: `DEVKIT_VERSION` from `.vig-os`, the consumer's pinned devkit, not the installed package version.
- `harness.version` and `harness.contract`: from `harness.yaml` (`version`, `contract`).
- `harness.files_hash`: `sha256:<hex>` over the files matched by `harness_files`, read from that source. Each file contributes `path\0content\0`, sorted by path. Each glob must match at least one file, otherwise fail closed. This makes the same ref give the same hash on every host.

Slice 3 also adds these four sentences to ADR §3.

---

# [Comment #4]() by [gerchowl]()

_Posted on December 7, 2026 at 06:12 PM_

Re-review of slice 2 (#2143) gave APPROVE. Slice 3 takes these nits:
1. `emit.py:262` `_open_sink`: open `events.jsonl` with `dir_fd`, the already-checked `.harness` directory fd, to close the race between the directory check and the open.
2. `emit.py:279-281`: wrap the rollback's `ftruncate` in `try/except OSError`, so the original exception (for example KeyboardInterrupt) is re-raised.
3. Make the directory-symlink test assert the refusal, not the warning text.
Slice 3 also implements `Stamp.from_config` per the ruling above.

---

# [Comment #5]() by [gerchowl]()

_Posted on December 7, 2026 at 07:21 PM_

All three slices are on dev: #2141 (schemas), #2143 (emitter) and #2154 (Collector round trip and Stamp, merged as 46905c5c). Ships in 2.0.0, and this issue closes with the release link. Test nits from #2154's review, to pick up when the code is next touched: an EOF-torn tail against the Collector; document that kvlist ordering is normalised; a literal `harness_files` directory entry.

---

# [Comment #6]() by [gerchowl]()

_Posted on December 7, 2026 at 11:07 PM_

The groundwork merged so far shipped inert in [devkit 1.20.0](https://github.com/vig-os/devkit/releases/tag/1.20.0). The full feature ships in 2.0.0, and this issue closes with that release link.

