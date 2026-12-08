---
rfc: ADR-harness
date: 2026-12-06
title: The opt-in `harness` feature — config contract, guards and gates, events, fast judge, skills
status: proposed
authors:
  - gerchowl
---

# ADR: The opt-in `harness` feature

**Decision (TL;DR):** `harness` is a **default-off scaffold feature group**,
enabled by a new `.vig-os` key `DEVKIT_FEATURES_ENABLED=harness`. It sits in the
same group registry, prune and preview machinery as the existing opt-out groups
(`DEVKIT_FEATURES_DISABLED`). It is not a capability module, because
`DEVKIT_MODULES` is the dev-shell layer. The mechanism moves into devkit now,
as one `harness` entry point in `vig_utils`:

- the tracking SSOT and its generated views;
- refcheck R1–R10;
- prcheck;
- `ci-local`;
- `land` at the exact head SHA;
- a `deliver` hook point.

Every consumer-specific value comes from a versioned, JSON-Schema-validated
config contract (`docs/process/harness.yaml`, `docs/process/ownership.yaml`,
`docs/tracking/milestones.yaml`, ADR header lines). Nothing is hard-coded.

Every guard, gate and judgment emits an OTel log record of **aggregates only**,
written as **OTLP/JSON Lines** to a git-excluded `.harness/events.jsonl`, in the
same on-disk layout as [vigil](https://github.com/vig-os/vigil), the org's
OpenTelemetry crate. A Collector reads the file and does the export; the
process never pushes. Cheap classifications go through one fast-judge interface
(`s1` | `haiku` | `self`), and that interface runs with zero setup.

**Context layout** is also part of the harness mechanism: AGENTS.md seeds and
CLAUDE.md shims, layout guards, an owner-approval marker for prefix-file edits,
and a `context.prefix_changed` event.

The 33 issue-workflow skills **and the worktree pipeline** retire in the release
that ships harness, with no legacy flag. That release is **devkit 2.0.0**, and
it ships with a migration note.

## Owner decisions

These are decided and are not open questions in this ADR:

| Date | Decision | Where |
|---|---|---|
| 2026-12-06 | The guards and gates are extracted now, as devkit mechanism, behind the off-by-default `harness` group. This overrides the "freezing too early" pitfall of #2117, which deferred extraction until a second consumer ran the harness (rule of three) and limited phase 0 to the event schema and skill skeletons | §1, §5 |
| 2026-12-06 | The 33 issue-workflow skills retire with harness; there is no legacy flag | §6 |
| 2026-12-06 | Context layout is a first-class part of the harness ([#2124](https://github.com/vig-os/devkit/issues/2124)) | §7 |
| 2026-12-07 | Telemetry aligns with vigil: OTLP/JSON Lines files plus a Collector. There is no native OTLP push in v1, and none is planned | §3 |
| 2026-12-07 | The worktree pipeline retires in the same break as the 33 skills | §6 |
| 2026-12-07 | The tracking vocabulary is configurable: contract 1 ships a default set, and a consumer may extend it | §2 |
| 2026-12-07 | Dropping contract major N−1 is a devkit MAJOR; adding N+1 while still reading N is a minor | §2 |
| 2026-12-07 | The first reference consumer switches to devkit's harness in the same release train | §8 |
| 2026-12-07 | The release is 2.0.0 | §6 |
| 2026-12-08 | Contract 1 is first consumable in 2.0.0; schema files shipped earlier without a loader are not a release of the contract, so contract 1 may tighten before 2.0.0 | §2 |

## Problem statement

Consumers that run an agent-driven delivery process switch devkit's skills off
(`DEVKIT_FEATURES_DISABLED=…,skills,worktree,…`) and carry the process
themselves: the tracking YAML, the guards and the gate recipes. Two reference
consumers already do this. The first one ported its tracking tooling from the
second, and the two copies then diverged. That is the copy-and-drift failure
SSOT exists to prevent, and it repeats for every repo that adopts the process
([#2117](https://github.com/vig-os/devkit/issues/2117)).

The reusable part is the **mechanism**: guards that fail first, gates bound to
an exact SHA, generated views, and events. The **procedure** (roles, passes,
the tunable numbers) varies per repo, and in the first reference consumer it
moved from harness 1.0 to 1.4 within days. So the extraction has to freeze the
mechanism and leave the procedure free to move.

## Decisions

### 1. Opt-in mechanism

**Mechanism now.** The owner's decision of 2026-12-06 overrides #2117's
"freezing too early" pitfall: the guards, gates and tracking move into devkit in
this release train, not after a rule-of-three wait, and phase 0 is not limited
to the event schema and the skill skeletons. The rule of three still governs
everything **beyond** the shared mechanism (§8, "Absorbing churn").

**Chosen: one feature-group registry with a default per group, and one new
key.** `VALID_FEATURES` in `assets/init-workspace.sh` gains a default per
group: every existing group is `on` and `harness` is `off`.

- A default-on group is active unless it is listed in `DEVKIT_FEATURES_DISABLED`.
- A default-off group is active only when it is listed in
  `DEVKIT_FEATURES_ENABLED`.
- `feature_disabled` becomes `feature_active`, and every existing consumer of
  `feature_disabled` keeps its meaning.
- `DEVKIT_FEATURES_ENABLED` follows the same rules as the existing key: it is
  comma-separated and whitespace-tolerant, it round-trips on `--force`, it is
  written back only when non-empty, and `--preview` reports it truthfully.
- An unknown name aborts the scaffold.
- Naming a default-on group in `ENABLED`, or a default-off group in `DISABLED`,
  also aborts. Each name has exactly one meaningful key, so a typo can never
  silently do nothing.

From 2.0.0, `skills` and `worktree` are **tombstone** group names (§6): still
accepted, enumerating no paths, printing a notice.

Rejected alternatives:

| Alternative | Why rejected |
|---|---|
| A capability module (`DEVKIT_MODULES=harness`) | Wrong layer. The module contract ([ADR-capability-modules](ADR-capability-modules.md)) is packages, env and shellHook folded into the dev shell. The harness is scaffold shape: files, recipes and seeds. MIGRATION.md already draws this line ("manifest keys govern scaffold shape; `flake.nix` governs the toolchain"). Overloading the key would break the "one name list, two layers" mapping onto `mkProjectShell`. |
| A dedicated `DEVKIT_HARNESS=true` | One boolean key per default-off feature duplicates the group machinery (parse, validate, preview, prune, write-back) for every future opt-in group. |
| Shipping `harness` pre-listed in the template's `DEVKIT_FEATURES_DISABLED` | It breaks the documented invariant "an empty key means every group is scaffolded", and it rewrites every existing consumer's manifest on the next upgrade. |
| A single signed list (`DEVKIT_FEATURES=+harness,-skills`) | It changes the format of a key that every consumer already carries. That is a migration with no benefit. |

**What `harness` scaffolds** (`init-workspace.sh` group paths):

| Path | Class | Notes |
|---|---|---|
| `.claude/skills/harness_*/` | managed | The role and pass skills (§6). The `harness` group enumerates exactly `harness_*`; no other group does. |
| Root `AGENTS.md`, root `CLAUDE.md` shim, `docs/NOW.md` | seeded, preserved-class | Context layout (§7). Written once when absent, never overwritten, never pruned. Per-folder files are **not** scaffolded; §7 says who writes them. |
| `justfile.harness` | managed | Repo root, because direnv and bare consumers have no `.devcontainer/` and the harness must run in them. The managed root `justfile` gains an unconditional `import? 'justfile.harness'`. |
| `.github/workflows/harness-context.yml` | managed | The trunk-push emitter of `context.prefix_changed` (§7). |
| `docs/process/harness.yaml`, `docs/process/ownership.yaml`, `docs/process/operating-model.md`, `docs/tracking/milestones.yaml`, `docs/tracking/now.yaml` | seeded, preserved-class | Written only when absent, never overwritten, never pruned when the group is disabled. The same rule as the `release-extension.yml` seams. |

**The `.harness/` ignore line is unconditional.** It is part of the managed
`.gitignore` template in every install, whether the group is on or off:

- the `vig_utils` CLI that writes `.harness/` ships in every install;
- a line that is in the template is a managed entry, so the #1111 migration
  (`migrate_root_gitignore`) never moves it into `.gitignore.project`;
- a consumer that disables `harness` keeps the line, so a leftover
  `.harness/events.jsonl` never trips the upgrade's untracked-path abort.

The cost is one line in every consumer's `.gitignore` on the 2.0.0 upgrade,
which is a major anyway.
*Rejected:* rendering the line only while the group is active. On disable it
would vanish from the template, the #1111 migration would then read the old
line as consumer-authored and copy it into `.gitignore.project`, and a
consumer-owned file would end up carrying a devkit entry.

The `vig_utils` entry point (`harness`, with subcommands) ships in every devkit
install, whether or not the feature is on. The feature decides only whether the
recipes, skills, workflow and seeds are scaffolded. This keeps the package one
artifact and avoids conditional packaging.

**Never overwritten, never pruned:** the consumer's `docs/process/*.yaml`, its
operating model, its ADRs, its tracking items, its findings log, its context
files and the deliver command it implements (§5). Disabling `harness` prunes
only the managed rows above, with the same left-in-place notice that
preserved-class files get today.

### 2. Consumer config contract

There are two version numbers, and they must never be conflated:

- **`contract:`** (an integer major, plus an optional `.minor`) is the devkit
  config contract the file is written against. devkit owns it. The schema is
  `vig_utils/harness/schemas/<file>.v<major>.schema.json`, validated with
  Draft 2020-12. `glossary.schema.json` is the precedent.
- **`version:`** is the consumer's own harness semver. The consumer owns it and
  bumps it with every change to a file in `harness_files`: major for a new loop,
  metric or role; minor for a new pass, cap or rule; patch for a tuned value or
  wording. devkit only validates that it is semver and stamps it on events.

**Contract evolution** (owner decision 2026-12-07):

- An additive key is a contract minor. It is optional, has a documented default
  and needs no consumer action.
- A new guard rule ships **unlisted**, so it runs only once the consumer lists
  it (see "One switch per rule" below). A devkit upgrade never newly fails a
  consumer's gate.
- A renamed or removed key is a contract major N+1. Adding N+1 while devkit
  still reads N is a devkit **minor**: N−1 files keep validating, with a
  deprecation warning.
- **Dropping N−1 is a devkit MAJOR**, under
  [RELEASE_CYCLE.md § Version Numbering](../RELEASE_CYCLE.md#version-numbering)
  ("MAJOR: breaking changes"). devkit reads N and N−1 for at least one devkit
  minor before that.
- **Contract 1 is first consumable in 2.0.0.** Schema files that shipped
  earlier without a loader don't count as a release of the contract: 1.20.0
  shipped the contract-1 schemas but no `harness` command, config loader, seeds
  or feature group, so no consumer could load a contract-1 config with it.
  Contract 1 may therefore still tighten before 2.0.0, and the rule that a
  devkit upgrade never newly fails a consumer's gate applies from 2.0.0 on
  (ruling on [#2177](https://github.com/vig-os/devkit/issues/2177)).

**Unknown keys fail validation, so a typo is never silently ignored.** The only
exceptions are the two opaque namespaces `deliver.settings` and `x-*`.

**One switch per rule.** A guard rule runs **iff** it is listed in its guard's
`rules` list (`refcheck.rules`, `prcheck.rules`). There is no second way to
turn a rule off:

- an unlisted rule prints `R5: disabled` and is skipped;
- a listed rule whose inputs are not configured is a **config error** from
  `harness check`, not a skip;
- a rule never silently passes.

**`docs/process/harness.yaml`**, sketched (the schema is the authority; every
path below is the default):

```yaml
contract: 1
version: 1.0.0
changelog: ["1.0.0 (YYYY-MM-DD): first versioned harness"]
harness_files: [docs/process/*, AGENTS.md]   # hashed into harness.files_hash on every event
batch:      {pr_max_changed_lines: 400, pr_max_review_rounds: 3, open_prs_max: 2,
             edge_items_max_per_pr: 2, branch_max_age_hours: 24, gate_target_minutes: 10,
             uncounted: ["*.lock", "**/*.lock", "tests/**", "**/test_*.py"]}
passes:     {triage_max_new_items_per_round: 5, consolidation_every_rounds: 3, rule_of_three: 3}
triage:     {concerns: [correctness, security_privacy, data_integrity, usability, performance],
             urgency: [blocking, attached, next, backlog],          # most urgent first
             floor: {security_privacy: next, data_integrity: next}}
budget:     {progress: 0.75, quality: 0.20, exploration: 0.05}
error_budget: {change_failure_rate_max: 0.15, rework_rate_max: 0.20}
tuning:     {window_prs: 20, min_samples: 5}
tracking:   {dir: docs/tracking, now_source: docs/tracking/now.yaml, sync_issues: false,
             views: {roadmap: docs/ROADMAP.md, matrix: docs/tracking/MATRIX.md,
                     briefs: docs/tracking/briefs, now: docs/NOW.md},
             vocabulary: {kinds: {add: []}, statuses: {add: []}, severities: {add: []}, methods: {add: []}}}
adr:        {dir: docs/adr, name_pattern: '^(\d{4})-[a-z0-9-]+\.md$', ref_prefix: "ADR-",
             index: docs/adr/README.md, amendment_heading: "## Amendment"}
refcheck:   {rules: [R1, R2, R3, R4, R6, R9, R10],   # R5, R8: null inputs; §7 says when to list R7
             markdown: {include: ["**/*.md"], exclude: ["CHANGELOG.md"]},
             source_roots: [src, tests, docs],
             probe_index: null,   # {file: docs/probes.md, glob: "probes/**"}; required when R5 is listed
             settings: null}      # {file: config/settings.toml, ref_prefix: "setting:"}; required when R8 is listed
prcheck:    {rules: [scope, edge_items, size_cap, open_pr_cap, context_marker],
             repro_globs: ["tests/**/test_*.py"], repro_markers: [xfail], owners: []}
land:       {head_types: [feature, bugfix, chore]}
context:    {extra_dirs: [], root_max_lines: 90, nested_max_lines: 120, path_max_bytes: null,
             volatile: [docs/NOW.md, docs/tracking/briefs/**], prefix_files: [],
             approval_marker: "Owner-approved-context:"}
events:     {lanes: []}
gate:       {contexts: ["CI Summary"], local_context: harness/ci-local,
             steps: [lint, test, harness-check, precommit], merge_method: squash}
deliver:    {command: null, settings: {}}        # settings: opaque, handed to the hook
judge:      {provider: auto, model: null, min_confidence: 0.85, haiku_samples: 3, types: {}}
```

- Values that describe procedure (`budget`, `error_budget`, `passes`,
  `tuning`) are validated for type and range only. devkit code reads none of
  them except the caps prcheck enforces. They live in the contract so a skill
  can cite `harness.yaml: <key>` instead of restating a number. `tuning` holds
  the inputs of the tuning pass (§6): the window of merged PRs it reads and the
  minimum sample before it proposes a change.
- `x-<name>:` top-level keys are the consumer's escape hatch. They are never
  read by devkit and never validated beyond being a mapping.
- **One home per fact.** The repo slug, the workflow model and the project name
  are **not** repeated here: they are read from `.vig-os` (`DEVKIT_REPO`,
  `DEVKIT_WORKFLOW`, `DEVKIT_PROJECT`). All caps live in `batch`, including
  the per-PR edge-item cap.

**Tracking items.** Every `*.yaml` file in `tracking.dir` (except
`milestones.yaml` and the now source) is a list of items. An item has:

- required: `key` (`^[a-z0-9][a-z0-9-]*$`, unique, the identifier the rest of
  the repo cites as `[[key]]`), `title`, `kind`, `milestone` (an id from
  `milestones.yaml`), `areas` (names from `ownership.yaml: areas`), `status`,
  `summary`, `source` (repo paths, each under a `refcheck.source_roots` root),
  `verify` (a list of `{method, ref}`);
- optional: `aliases` (old keys that still resolve), `depends_on` (keys; cycles
  fail validation);
- edge fields, only on kinds with the `edge` role: `severity`, `concern`,
  `found_in`, `repro`.

**The default vocabulary** (owner decision 2026-12-07: configurable, with a
default set). Contract 1 ships these names, and a consumer extends an axis with
`tracking.vocabulary.<axis>.add`:

| Axis | Default names | Reserved semantics the guards depend on |
|---|---|---|
| `kinds` | `need`, `requirement`, `decision`, `spike`, `story`, `feature`, `gap`, `bug`, `guardrail` | Role **`edge`** = `gap`, `bug`: edge fields and the filing rules apply (§5), and an edge PR may not touch the surface. Render order follows list order. |
| `statuses` | `idea`, `evidence`, `decided`, `in-progress`, `done`, `rejected` | Role **`closed`** = `done`, `rejected`; every other status is open. Only open items can be implemented or used as an escape. |
| `severities` | `deferred`, `attached`, `blocking` | Ordered lowest first. `deferred` is the default. Each severity maps to a triage urgency: `deferred` → *derived* (`backlog` in a backlog milestone, `next` otherwise), `attached` → `attached`, `blocking` → `blocking`. |
| `methods` | `test`, `analysis`, `inspection`, `demonstration` | `test` is the only method whose `ref` must resolve to an existing test path (R3). The MATRIX view has one column per method. |

- An added name is a plain name unless it claims a role:
  `add: [{name: incident, role: edge}]`. Only the roles above exist.
- An added **severity** must declare its urgency, a member of
  `triage.urgency` or `derived`: `add: [{name: critical, urgency: blocking}]`.
  The field is required, so the floor rule (§5) never meets a severity without
  an urgency. Added severities order by their urgency, after the defaults with
  the same urgency. For ordering, `derived` sits between the two urgencies it
  resolves to, lowest first: `backlog` < `derived` < `next` < `attached` <
  `blocking` (ruling on [#2121](https://github.com/vig-os/devkit/issues/2121)).
- Defaults cannot be removed or renamed in contract 1. A consumer that does not
  use a name simply never uses it; removing one would change the meaning of
  items already written against it.
- The guards read the merged vocabulary from config. They never hold a name
  list of their own.

**`docs/tracking/milestones.yaml`** is an ordered list of
`{id, title, backlog?}`. The order is the roadmap order. The first milestone
with an open item is the **active** one. Items in a milestone marked
`backlog: true` read as the `backlog` urgency.

**`docs/tracking/now.yaml`** is the hand-maintained source of the volatile
NOW view: `updated` (a date), optional `milestone` (overrides the active one),
`focus` (keys being worked), `waiting` (a list of `{key, on}`, where `on` is
`owner`, `external` or a key) and `notes` (strings). It is read only by
`harness render`; events never read it.

**Generated views** (`harness render` writes them; `render --check` fails on
drift):

- `views.roadmap`: one table per milestone, spliced between generated-block
  markers into an otherwise hand-written file;
- `views.matrix`: the verification matrix, one row per item and one column per
  method;
- `views.briefs`: one file per open milestone (`<id>.md`), its ready items with
  their source paths and verify refs;
- `views.now`: the volatile page from `now.yaml` plus the active milestone;
- the ADR index (`adr.index`) and the governing-ADRs block of each per-folder
  `AGENTS.md` (§7).

**`docs/process/ownership.yaml`:**

- `areas`: the closed area vocabulary. Every item's `areas` and every ADR's
  `Areas` must be members.
- `area_paths`: area → globs, for paths that no ADR `Scope` covers. An area
  **owns** the `Scope` globs of every live (`proposed` or `accepted`) ADR whose
  `Areas` names it, plus its `area_paths`.
- `always_allowed`: globs any PR may change (the tracking files, the now
  source, the generated views, the findings log). A PR that changes only these
  is a planning PR (§5).
- `shared`: globs any implementation PR may change, such as shared test
  helpers. Unlike `always_allowed`, they do not make a PR a planning PR.
- `paired_tests`: templates with a `{module}` placeholder, such as
  `tests/test_{module}.py`. A `Scope` glob that covers a whole module directory
  also owns the rendered test paths.
- `surface`: globs an edge-item PR must not touch, which is the repo's public
  contract.

Globs use `*` within one path segment and `**` across segments. The schema adds
one cross-file invariant, checked by `harness check`: no glob in
`ownership.yaml` repeats an ADR `Scope` glob, so each path has one owner.

**ADR header lines.** These are the title, then `- Key: value` bullets up to the
first blank line:

- `- Status: proposed|accepted|rejected|superseded by <number>`;
- `- Scope:` backticked globs, or `—`;
- `- Areas:` vocabulary names, or `—`.

An ADR is cited as `adr.ref_prefix` plus the number captured by the first group
of `adr.name_pattern` (default `ADR-0007`).
*Rejected:* YAML front matter, the format devkit's own `docs/rfcs/` uses. It
would force each consumer to rewrite every existing ADR, including the accepted
ones that R10 freezes, so the migration would itself violate the guard it adopts.

### 3. Event schema ([#2119](https://github.com/vig-os/devkit/issues/2119))

**Format and transport: aligned with vigil** (owner decision 2026-12-07). The
emitter writes **OTLP/JSON Lines**, the layout of the
[OTel file-exporter spec](https://opentelemetry.io/docs/specs/otel/protocol/file-exporter/)
that vigil writes:

- each line is one OTLP/JSON `LogsData` document, that is, the JSON encoding of
  a logs export request: `resourceLogs` → `scopeLogs` → `logRecords`;
- the encoding is OTLP/JSON's: lowerCamelCase keys, 64-bit integers as decimal
  strings, integer enums, and attributes as `{key, value: {stringValue |
  intValue | doubleValue | boolValue | kvlistValue}}`;
- one record per line: each line carries exactly one resource, one scope and
  one log record.

```json
{"resourceLogs": [{"resource": {"attributes": [
    {"key": "service.name", "value": {"stringValue": "vigos-harness"}},
    {"key": "repo", "value": {"stringValue": "owner/name"}},
    {"key": "harness.version", "value": {"stringValue": "1.4.0"}},
    {"key": "harness.files_hash", "value": {"stringValue": "sha256:…"}},
    {"key": "harness.contract", "value": {"stringValue": "1"}},
    {"key": "devkit.version", "value": {"stringValue": "2.0.0"}},
    {"key": "role", "value": {"stringValue": "lead"}},
    {"key": "lane", "value": {"stringValue": "lane-a"}}]},
  "scopeLogs": [{"scope": {"name": "vig_utils.harness", "version": "1"},
    "logRecords": [{"timeUnixNano": "1796551200000000000", "observedTimeUnixNano": "1796551200000000000",
      "severityNumber": 9, "severityText": "INFO", "eventName": "harness.land",
      "attributes": [{"key": "pr", "value": {"intValue": "42"}},
                     {"key": "head_sha", "value": {"stringValue": "…"}},
                     {"key": "outcome", "value": {"stringValue": "merged"}},
                     {"key": "gate_wait_ms", "value": {"intValue": "81234"}}]}]}]}]}
```

(Shown wrapped; on disk it is one line.) `body` is always absent: there is no
content. `scope.version` is the event-schema version, kept apart from the config
contract.

**Transport.** A Collector's `otlpjsonfile` receiver reads the file and exports
it. One Collector config can therefore ingest vigil's `logs*.jsonl` and the
harness's `.harness/events.jsonl` alike. There is **no native OTLP push in v1,
and none is planned**: the epic's "or to OTLP when an endpoint is set" is met by
OTLP via files plus a Collector, exactly as vigil does it.
`OTEL_EXPORTER_OTLP_ENDPOINT` is ignored by the emitter. Reasons:

- guards run in hooks and CI and must stay offline and deterministic;
- the `opentelemetry-sdk` dependency would otherwise land in every devkit
  install;
- one transport across the org's Rust and Python emitters means one Collector
  config and one conformance oracle.

**Conformance ([#2119](https://github.com/vig-os/devkit/issues/2119)).**
`packages/vig-utils/tests/harness/test_collector_roundtrip.py` follows the
pattern of vigil's `scripts/conformance.py`:

1. emit a fixture covering every event type across two resources;
2. run the Collector pinned by the dev shell, with an `otlpjsonfile` receiver
   on the fixture and a `file` exporter. devkit's dev shell has no Collector
   today: #2119 adds `opentelemetry-collector-contrib` (which carries the
   `otlpjsonfile` receiver) to it, pinned through `flake.lock` as vigil does;
3. wait for the output to stabilise;
4. compare the records as a multiset (resource, scope and record, including
   nested `kvlistValue` attributes), allowing protobuf default omission and
   integer re-spelling;
5. include empty and garbage lines, which are skipped without losing their
   neighbours.

This ADR names the test; #2119 builds it.

| eventName | Emitter | Attributes (all typed, closed) |
|---|---|---|
| `harness.prcheck` | `harness prcheck` | `pr`, `head_sha`, `outcome`, `failures` (rule id → count), `changed_files`, `counted_lines`, `implements`, `cross_scope`, `new_edge_items`, `duration_ms` |
| `harness.refcheck` | `harness refcheck` | `outcome`, `failures` (R1…R10 → count), `rules_enabled`, `files_checked`, `duration_ms` |
| `harness.ci_local` | `just ci-local` | `pr`, `head_sha`, `outcome`, `steps` (step id → `{outcome, duration_ms}`), `duration_ms` |
| `harness.land` | `just land` | `pr`, `head_sha`, `merge_sha`, `outcome` (`merged`, `gate_red`, `head_moved`, `refused`, `error`), `refusal` (`base`, `head_type`, `release_train`, `fork`, or absent), `base`, `gate_wait_ms` |
| `harness.deliver` | `just deliver` | `sha`, `outcome` (`green`, `red`, `skipped`, `error`), `exit_code`, `duration_ms`, `report` (the hook's numeric fields, §5) |
| `harness.triage` | `harness triage record` | `round`, `findings_in`, `deduped`, `filed`, `notes`, `cells` (concern × urgency → count), `floor_held` |
| `harness.judge` / `harness.judge.verdict` | `harness judge` | see §4 |
| `context.prefix_changed` | `harness-context.yml`, on every push to the trunk (§7) | `merge_sha`, `pr` (absent for a direct push), `files` (context-file id → `{bytes_before, bytes_after}`), `root_changed`, `approved` |

Maps (`failures`, `steps`, `cells`, `files`, `report`) are `kvlistValue`s.
Their keys are closed ids, except `report`, whose keys match
`^[a-z][a-z0-9_]{0,31}$` (at most 32 keys); every value is an integer, a double
or a nested closed map.

**Forbidden, and enforced in code:**

- free text of any kind: titles, bodies, commit messages, branch names, review
  findings, prompts, judge inputs and outputs, rationales;
- **every** file path, inside or outside the repo, absolute or relative. The
  only exception is the context-file id of `context.prefix_changed`: a
  repo-relative path matching `^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+){0,15}$` (at
  most 255 bytes) that is a member of the **measured set** of §7, which is
  derived from config (the auto-loaded files plus `context.prefix_files`). The
  emitter drops any id outside that set. It names structure, not content;
- personal data: user names, logins, emails, hostnames, IPs;
- environment values beyond the allowlisted resource keys.

Each event type has a JSON Schema over its attributes with
`additionalProperties: false`. String attributes are limited to enums, SHAs,
item keys (`[a-z0-9][a-z0-9-]*`), rule ids, step ids and the identifier patterns
of §4. An attribute with no value is **absent**, never `null`.

A devkit test walks every event schema and asserts that:

- every string has an `enum`, a `const` or a `pattern`;
- every `pattern` is anchored (`^…$`) and bounds its length;
- every map is a kvlist whose keys have an `enum` or a bounded pattern and whose
  values are typed;
- no attribute allows `null`.

Item keys and PR numbers are repo identifiers, not content.

**Sink and atomicity.** The emitter appends to `.harness/events.jsonl` at the
repo root (the worktree root, for a linked worktree). `O_APPEND` alone is not
the guarantee: POSIX makes no atomicity promise for concurrent writes to a
regular file, and `PIPE_BUF` governs only pipes and FIFOs. The emitter therefore
uses vigil's locking pattern
([vigil ADR-0002](https://github.com/vig-os/vigil/blob/dev/docs/adr/0002-rotation-and-retention.md),
decision 3):

1. open the `.harness/` directory and take an exclusive `flock` on it;
2. open `events.jsonl` with `O_APPEND`, `write` the complete line, and loop on a
   short write until every byte is written;
3. close the file and release the lock.

The record is serialised before the lock is taken, so the critical section is
one write. The lock is on the directory, not on the file, because a non-empty
directory cannot be unlinked under a waiter. Local filesystems only, as for
vigil; on NFS the order of concurrent records is not guaranteed.

- The file never rotates in v1. The volume is one record of about 1 KiB per
  guard or gate run. A consumer may delete the file once its Collector has
  shipped it; `otlpjsonfile` tracks files by fingerprint, so a recreated file
  is read from the start.
- A failed write prints a warning and never changes a guard's verdict:
  telemetry must not gate.

**Correlation with Claude Code's own export.** The agent launcher sets
`OTEL_RESOURCE_ATTRIBUTES=repo=…,role=…,lane=…` once per agent. Claude Code
attaches these attributes to its token and cost telemetry (with its OTel export
enabled), and the harness emitter reads the same variable for `role` and
`lane`. Both streams then join on (`repo`, `role`, `lane`, time).

- Only the allowlisted keys are copied from the variable.
- Values the harness computes itself (`repo`, `harness.version`,
  `devkit.version`, `harness.files_hash`, `harness.contract`) override the
  variable, so an environment can never mis-stamp them.
  `Stamp.from_config(source)` computes them from the same working tree or git
  ref as the loader:
  `repo` is `.vig-os` `DEVKIT_REPO` and `devkit.version` is `.vig-os`
  `DEVKIT_VERSION`, and a missing or malformed value fails closed.
  `harness.version` and `harness.contract` come from `harness.yaml`.
  `harness.files_hash` is `sha256:<hex>` over `path\0content\0` of every file
  the `harness_files` globs match, sorted by path.
  A glob that matches nothing fails closed.
- `role` is checked against a closed set: `architect`, `lead`, `implementer`,
  `reviewer`, `owner`, `ci`.
- `lane` is checked against the closed enum `events.lanes` from config. Each
  member matches `^[a-z][a-z0-9-]{0,31}$`; the schema enforces that. With an
  empty list, every lane is `unknown`.
- An unset value, or one outside its closed set, is recorded as `unknown`, and
  the emitter prints a warning naming the key, not the value. It never guesses.

Aggregation, dashboards and the ledger live outside devkit, in the consumer's or
the fleet's infrastructure.

### 4. Fast-judge adapter ([#2120](https://github.com/vig-os/devkit/issues/2120))

**Judgment types** are data: `vig_utils/harness/judgments/<type>.json`, each
validated by a meta-schema. Each type defines:

- `type`;
- `use_case`, a stable tag used to compare provider accuracy across scenario
  evals;
- `kind`: `yes_no`, `choice` or `score`;
- `inputs`: name → `max_chars`;
- `labels`: label → meaning, ordered lowest first for `score`;
- a fixed prompt template;
- `high_stakes`: `always`, `never` or a list of labels;
- `owner_only`: `never` or a list of labels;
- an optional `min_confidence` overriding `judge.min_confidence`.

A consumer may override `min_confidence` per type through `judge.types`, and
nothing else; the labels and stakes are devkit's.

**The six v1 types:**

| Type | Kind | Labels | `high_stakes` | `owner_only` | Escalation reason |
|---|---|---|---|---|---|
| `triage.concern_urgency` | `choice` | `<concern>/<urgency>` for every pair of `triage.concerns` × `triage.urgency` | every label whose concern has a `triage.floor` (derived, never listed twice) | `never` | A security or data-integrity finding is never filed on a cheap call alone. |
| `findings.dedupe` | `yes_no` | `duplicate`, `distinct` | `never` | `never` | A wrong merge costs one re-filed finding. |
| `owner_question.derivable` | `yes_no` | `derivable`, `not_derivable` | `never` | `not_derivable` | Only the owner answers a question the principles do not decide; it goes into the owner's question batch. |
| `message.asks_owner` | `yes_no` | `asks`, `no_ask` | `never` | `never` | Routing only. A missed ask is the costly error, so the type's `min_confidence` is 0.95. |
| `gate_log.failed` | `choice` | `failed`, `passed`, `inconclusive` | `passed` | `never` | Claiming green from a log is the dangerous direction; the agent confirms from exit codes. |
| `pr.on_demo_path` | `yes_no` | `on_path`, `off_path` | `never` | `never` | It only selects whether the demo-review pass runs. |

**Provider resolution.** A CLI process cannot see the agent session's MCP
servers, so **only the skill can know whether s1 is available**. The two
callers resolve `auto` differently, and both are explicit:

- **In an agent session**, the skill resolves `judge.provider: auto`: `s1` when
  the session has the s1 MCP tools, else a `haiku` subagent, else `self`. It
  passes the provider it actually used to `harness judge record --provider …`.
- **In a script**, `harness judge run` resolves `auto` as `haiku` (when
  `ANTHROPIC_API_KEY` and `judge.model` are set), else `self`. `self` in a
  script means exit 3 with the request printed, so the calling agent judges it.
- A pinned provider that is unavailable is an error, not a fallback, because a
  pin is a statement. `run` with `provider: s1` is always an error.
- `judge.model` is the Haiku model id for the API path. It has **no devkit
  default**, because a baked-in model id ages silently. A Claude Code subagent
  uses its `haiku` alias.

**Where a confidence comes from:**

| Provider | `confidence` | Source |
|---|---|---|
| `s1` | the probability of the returned label | `p_yes` for `yes_no` (or `1 − p_yes` for the no label), `p` for `choice`, the probability of `most_likely` for `score` |
| `haiku` | the share of `judge.haiku_samples` (default 3) independent samples that agree with the majority label | `record` computes it from `--samples a,a,b`; a caller cannot pass a number. With 3 samples only unanimity reaches 0.85. |
| `self` | absent | Uncalibrated. The attribute is left out of the event; confidence escalation does not apply, and stakes and owner-only escalation still do. |

**Escalation**, applied in this order by `record`:

1. A label in `owner_only` escalates **to the owner**, through the question
   batch the operating model defines.
2. A label in `high_stakes`, or a type marked `always`, escalates to the calling
   agent's own judgment, regardless of confidence.
3. `confidence < min_confidence` escalates to the calling agent's own judgment.
   A result with no confidence (`self`) skips this step.

**Two invocation paths, one decision core.** The schema check, the confidence
computation, the escalation logic and the event live in
`vig_utils.harness.judge` exactly once. Only the transport differs.

- **Agent session** (a skill), in three steps:
  1. `harness judge prepare <type> --input k=@file` prints the request: a
     `call_id`, the rendered prompt and the labels.
  2. The agent calls the provider: the s1 MCP (`s1_decide`, with `kind` mapped
     to `noul`, `choice` or `score` and `use_case` passed through), a Haiku
     subagent with the fixed prompt (sampled `haiku_samples` times), or its own
     judgment.
  3. `harness judge record --call-id … --provider … (--label … [--p …] |
     --samples …) [--provider-call-id …]` validates the labels against the
     type, computes the confidence, applies escalation, emits the event and
     prints `{label, confidence, escalate, to}`.
- **Script:** `harness judge run <type>` performs prepare, the Haiku API calls,
  then record. With no API, `run` exits 3 and prints the request. A script never
  decides silently.

**Events:**

- `harness.judge` carries `type`, `use_case`, `provider`, `model`, `call_id`,
  `provider_call_id`, `latency_ms`, `confidence`, `samples` (for `haiku`),
  `label` (a value of the closed enum), `escalated` and `escalation_reason`
  (`owner_only`, `high_stakes`, `low_confidence`). The identifiers are
  constrained:
  - `call_id`: generated by `prepare`, a UUIDv4,
    `^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$`;
  - `model`: `^[a-z0-9][a-z0-9._-]{0,63}$`, absent for `self`;
  - `provider_call_id`: `^[A-Za-z0-9_-]{1,64}$`, absent when the provider
    returns none;
  - `confidence`: a double in [0, 1], **absent** for `self`.
- When the truth is known, `harness judge verdict <call_id> right|wrong|unsure`
  emits `harness.judge.verdict`. In an agent session with s1, the skill also
  issues `s1_rate` with `provider_call_id`.
- Inputs never leave the process, and nothing about them is written to the event
  file.

**Zero setup.** With no MCP and no key, `auto` resolves to `self`, the sink is
the local file and the types are built in. A fresh consumer gets a working judge
and full events with no MCP, no key and no Collector.

### 5. Mechanism boundary ([#2121](https://github.com/vig-os/devkit/issues/2121), [#2122](https://github.com/vig-os/devkit/issues/2122))

| Generic devkit mechanism (`vig_utils.harness`, `justfile.harness`) | Repo-local (consumer) |
|---|---|
| The config loader and schemas, and `harness check` (validate all config plus the cross-file invariants) | `harness.yaml` values, `ownership.yaml`, `milestones.yaml`, `now.yaml` |
| Tracking: the item model and vocabulary, `validate`, `render [--check]` for every view in §2, and optional `sync` to GitHub issues (`tracking.sync_issues`) | The tracking items, the findings log |
| refcheck R1–R10 | The ADRs, the settings file R8 checks |
| prcheck (below) | `operating-model.md` (the procedure) |
| `ci-local`, `land`, the `deliver` dispatcher, the context emitter, events, judge | The deliver command, conformance tests over its own config |

**refcheck rules** (each runs iff listed in `refcheck.rules`):

| Rule | Checks | Inputs |
|---|---|---|
| R1 | Every `[[key]]` in a checked Markdown file resolves to a key or alias | `tracking.dir`, `refcheck.markdown` |
| R2 | Relative links and anchors resolve | `refcheck.markdown` include and exclude globs |
| R3 | Item `source` paths exist under a source root; `test` verify refs exist | `refcheck.source_roots` |
| R4 | ADR file names, numbers, status values, and one index row per ADR | `adr.*` |
| R5 | The probe index lists every file matching the probe glob, and nothing else | `refcheck.probe_index` |
| R6 | No key or alias on the base disappears | the base ref |
| R7 | Context layout (§7) | `context.*` |
| R8 | Every `refcheck.settings.ref_prefix` reference resolves to a key of the settings file, and every default shown next to one equals the file's value; frozen ADR bodies are skipped, their header lines are not | `refcheck.settings` |
| R9 | Every ADR has `Scope` and `Areas` | `adr.*` |
| R10 | Accepted ADRs are frozen against the base: only header lines, a supersession note and sections appended under `adr.amendment_heading` may change | `adr.amendment_heading` |

The checked Markdown files exclude the paths listed in `.vig-os.managed`, the
managed-path list `init-workspace.sh` rewrites on every scaffold or upgrade,
read at the base like the config (the consumer does not own those files, and
devkit's own CI checks them as source); without that list, as in devkit itself,
every file is checked and refcheck says so once (ruling on
[#2164](https://github.com/vig-os/devkit/issues/2164)).

R10's supersession note is exactly one line directly under the H1 title,
`> Superseded by ADR-NNNN` (`adr.ref_prefix` plus the number, optionally
followed by a link), added together with `Status: superseded by NNNN`; any other
changed body line fails R10 and is reported with its line (ruling on
[#2121](https://github.com/vig-os/devkit/issues/2121)). `Status: superseded by N`
is valid only when the same change adds the note naming N and ADR N exists at
the head. Only the header keys the ADR parser reads (`Status`, `Scope`,
`Areas`) may change; any other or repeated header bullet counts as a body
change. An appended section's heading is `adr.amendment_heading` exactly, or
followed by `:`, whitespace or the end of the line (follow-up ruling on
[#2121](https://github.com/vig-os/devkit/issues/2121)). `adr.amendment_heading`
itself must be one unindented ATX heading line, 1 to 6 `#`, one space, then
text (`^#{1,6} \S.*$`, with no character `str.splitlines()` breaks at); the
config contract rejects anything else, including an indented heading, since
no amendment line could ever match it (ruling on
[#2177](https://github.com/vig-os/devkit/issues/2177)).

R8's settings file is TOML only (`refcheck.settings.file` ends in `.toml`). A
reference is an inline code span whose whole content is `<ref_prefix><dotted.key>`,
a dot-separated path of bare TOML keys through nested tables; quoted keys are
unsupported and say so. A shown default is ``(default `VALUE`)`` right after
the span in the same paragraph; `VALUE` is parsed as a TOML value and must equal
the file's value, and a `VALUE` that does not parse fails R8 (ruling on
[#2121](https://github.com/vig-os/devkit/issues/2121)). Any text starting
`(default` right after a reference must be that exact form (a line break there
reads as one space), so prose such as `(default behaviour applies)` fails R8
rather than passing unchecked. R8 reads the settings file from the working
tree, not the base, as it does every checked file.

**prcheck** (each check runs iff listed in `prcheck.rules`; the PR body is
cleaned of HTML comments, fenced code and quoted lines before parsing):

- `scope`:
  - **`Implements:`** is a line, optionally indented and bulleted with `-` or
    `*`, starting with the case-sensitive keyword `Implements:`. After the
    colon the line holds only `[[key]]` references, separated by commas,
    whitespace or both; any other text on the line is an error, so a typo fails
    instead of silently dropping a key. Several `Implements:` lines merge into
    one set, and a key named twice counts once. Each key must be an **open item
    on the base**. Items minted by the PR itself, and closed items, confer no
    scope.
  - The PR may change the globs owned by the areas of its implemented items,
    plus `always_allowed`, `shared` and the repro tests it files.
  - **`Cross-scope:`** is one line per escape:
    `Cross-scope: [[key]] <reason>` or `Cross-scope: <adr.ref_prefix><number>
    <reason>`. The reason must be non-empty. The ADR number must be written
    exactly as the file name spells it (`ADR-0007`, not `ADR-7`); a short form
    fails with a hint naming the full one. A key must be open on the base and
    not implemented by this PR, and it unlocks only its item's area globs. An
    ADR must exist on the base and be live, and it unlocks only its `Scope` plus
    the paired tests.
  - **Planning PR:** no `Implements:` line, and every changed file is in
    `always_allowed` (or is a repro test the PR files). It needs no
    `Implements:`; the escape, filing and cap rules still apply. Any text in
    the raw body that reads like an Implements declaration
    (`implements\W{0,4}:`, any case) revokes the exemption. Detection is looser
    than parsing, so it fails closed.
- `edge_items`, the edge-case filing rules for every item whose kind has the
  `edge` role:
  - `severity` (default `deferred`), `concern` (a member of
    `triage.concerns`), `found_in` (`#<pr>` or `[[key]]`) and `repro` are
    required, and edge fields on any other kind fail;
  - `repro` is a test file matching `prcheck.repro_globs`. While the item is
    open, that file exists and carries a `prcheck.repro_markers` marker citing
    `[[key]]` on one line;
  - **floor:** a concern with a `triage.floor` is never filed below that
    urgency. The urgency is the severity for `attached` and `blocking`,
    `backlog` in a backlog milestone, and `next` otherwise;
  - **cap:** at most `batch.edge_items_max_per_pr` new edge items per PR,
    counted by unique key, so aliases never double-count;
  - **surface:** a PR that implements any edge item must not touch
    `ownership.yaml: surface`, even if it also implements a feature.
- `size_cap`: changed lines ≤ `batch.pr_max_changed_lines`. Lines in
  `batch.uncounted` globs, wholly generated views and spliced generated blocks
  are not counted.
- `open_pr_cap`: at most `batch.open_prs_max` open implementation PRs (PRs with
  an `Implements:` line), including this one. Two kinds of PR neither count nor
  are held:
  - a **planning PR** (above);
  - an **owner PR**: its author's GitHub login is in `prcheck.owners`, read at
    the base. There is no label or body marker, which anyone could add. An
    owner PR with an `Implements:` line still gets every other prcheck rule;
    only the cap skips it. With `owners: []` there are no owner PRs.

  The check needs `gh` and fails closed without it. The logins stay in config
  and are never written to an event.
- `context_marker`: §7.

**Invariants**, carried over from the reference consumers:

- a PR is judged by the rules of its **base**, never by config it changes
  itself. The config, ownership, items and ADRs are all read at the base;
- a guard that cannot read its inputs (a bad base, an unreadable diff, `gh`
  missing for the open-PR cap) **fails closed**;
- changed-file parsing handles spaces, Unicode and renames.

**The just surface** is `justfile.harness`, managed and present in every mode.
It holds these thin recipes over the CLI:

- `harness-check`: config, tracking validate, `render --check`, refcheck;
- `roadmap`: render;
- `prcheck`;
- `ci-local <pr>`;
- `land <pr>`;
- `deliver <sha>`.

It is separate from `.devcontainer/justfile.gh`, which holds GitHub and release
helpers, exists only in container modes, and has its release recipes excised by
the `release` group. A consumer's `justfile.project` (preserved) may wrap the
recipes but must not redefine them: just rejects duplicate recipes, and the
adoption migration deletes the local copies (§8). The CI-contract recipes
(`lint`, `test`, `precommit`, …) stay in `justfile.project`, and `ci-local`
calls them through `gate.steps`.

**`ci-local <pr>`:**

1. Resolves the head SHA.
2. Creates a clean detached worktree at that SHA, in a temp dir outside the
   repo.
3. Runs `gate.steps` in **that worktree's own dev shell** (`nix develop <wt>
   -c …`), so the hook config and the toolchain come from the tree under test
   rather than from the caller's checkout.
4. Posts `gate.local_context` as a commit status at that SHA: pending, then
   success or failure.
5. Removes the worktree on exit.

It needs a flake, so it runs in the `direnv` and `both` modes. In
`devcontainer` and `bare` mode it refuses with that reason, and the gate must
then be hosted contexts. This is a documented limit. The status context carries
no host name (site-agnostic).

**Known limit: the trust boundary** (slice 4 of
[#2122](https://github.com/vig-os/devkit/issues/2122)). `ci-local`, and `land`,
which runs it, execute the recipes, hooks and flake of the PR's head with the
caller's full environment, credentials included. Reading the gate at the base
protects only the list of steps, not what the head's recipes do. Run them only
on PRs whose code you would run anyway, never on an untrusted fork PR. As a
cheap guard, both refuse a PR whose head is in another repository (GitHub's
`isCrossRepository`): `ci-local` exits 2, and `land` refuses with `fork`. A
branch pushed to the base repository is trusted as far as its pusher is.
`deliver` likewise runs `deliver.command` from the delivered commit with the
caller's full environment, credentials included: deliver only trunk commits.
`land`'s gate matches contexts by name across all apps, and among check runs
of one name the newest wins (slice-4 ruling b), so a same-repo head could add
a newer job of the same name that passes. That is inside this trust boundary
(the head's author can already change what its jobs do), and GitHub's required
status checks and rulesets on the base still apply to the merge.

The rulings on [#2122](https://github.com/vig-os/devkit/issues/2122) (slice 3)
fill in the rest of `ci-local`:

- **PR context.** `ci-local` exports `HARNESS_PR` (the number), `HARNESS_BASE`
  (the PR's base as `origin/<base>`) and `HARNESS_HEAD_SHA` into every step.
  The `justfile.harness` recipes default to them
  (`harness-check base=env("HARNESS_BASE", "")`, and the `prcheck` recipe), so
  the seeded gate is green on a correct PR. Outside a PR context the variables
  are unset, and the rules that need a base fail closed and say so; they never
  pass silently.
- **Exit codes**, as `harness judge`: 0 = pass; 1 = a step failed or errored,
  or the run errored; 2 = refused, or a usage error.
- **`batch.gate_target_minutes`** is procedure (§2) and is not enforced. A run
  over the target prints a notice that never gates, and the event records the
  duration.
- **Step outcome.** A step that exits 1 is `fail`. Any other non-zero exit is
  `error`, and so is a dev shell that cannot start, which ends the run before
  any step. The steps run in order and the run stops at the first step that does
  not pass. The event records each step that ran and the run's outcome.
- The gate (`gate.*`, `batch.gate_target_minutes`) and `DEVKIT_MODE` are read at
  the base, as every guard's config is (Invariants, above).

**The trunk.** In this ADR the **trunk** is the branch `land` merges topic PRs
into: `main` under `DEVKIT_WORKFLOW=trunk`, and `dev` under `gitflow`. Under
gitflow `main` is the release branch, reached only by the release train.

**`land <pr>` eligibility.** `land` reads `DEVKIT_WORKFLOW` from `.vig-os` at
run time, so the branch literals live in tested Python, not in a scaffold-time
render. It decides by **base and head-branch type together**:

| Model | Lands | Refuses (`refusal`) |
|---|---|---|
| `trunk` | a head whose type is in `land.head_types` (default `feature`, `bugfix`, `chore`) into base `main` | any other base (`base`); head `release/*` or `chore/sync-main-to-dev-*` (`release_train`); any other head type (`head_type`) |
| `gitflow` | a head whose type is in `land.head_types` into base `dev` | any other base, including `main` and `release/*` (`base`); head `release/*` (the regular train and the hotfix lane, which both cut `release/X.Y.Z`) or `chore/sync-main-to-dev-*` (`release_train`); any other head type (`head_type`) |

- The default head types are the topic types of
  [RELEASE_CYCLE.md](../RELEASE_CYCLE.md#topic-branch-naming-and-workflow),
  which merge `feature/`, `bugfix/` and `chore/` branches to the trunk.
- The `release_train` refusals are hard-coded and win over `land.head_types`:
  `release` is not accepted in that list, and `chore/sync-main-to-dev-*` is
  refused even though `chore` is listed.
- A **fork** PR (its head in another repository) is refused with `fork` in
  both models, before any other check (the trust boundary above).
- **Planning PRs** (§5 prcheck) use `chore/<short-summary>` branches. They
  implement no item, so they need no issue-tied type, and `land` accepts them
  under the default head types.

Release-train PRs are **never** landed by `land`: they keep the train's human
approval and its own merge ([RELEASE_CYCLE.md](../RELEASE_CYCLE.md)). The
head-type check matters because base alone cannot tell a topic PR into `main`
from a trunk-mode release PR into `main`, or a topic PR into `dev` from the
`main`→`dev` sync PR.

**`land <pr>` steps:**

1. Checks eligibility (above).
2. Checks every `gate.contexts` status at the exact head SHA, running
   `ci-local` first when the local context is listed.
3. Re-reads the head; if it moved, refuses with `head_moved`.
4. Merges with `gh pr merge --match-head-commit <sha> --<gate.merge_method>`.
5. Runs `deliver <merge sha>`.

**Merge method and ancestry.** `gate.merge_method` (`squash`, `rebase` or
`merge`) applies only to the topic PRs above, whose branches are throwaway and
carry no ancestry that anything depends on. The two merges whose ancestry
matters, release into `main` and the `main`→`dev` sync, are train merges.
`land` refuses them, so they keep the train's merge commit and the shared
freeze commit that keeps `main` and `dev` mergeable.

A red delivery never undoes a merge. Under gitflow, `deliver` builds the `dev`
integration head. Release artifacts remain the release train's.

**Deliver hook contract:**

- `deliver.command` is invoked as `<command> <sha>`, with `HARNESS_PR` and
  `HARNESS_DELIVER_REPORT` (a path) in the environment.
- Exit 0 is green, 1 is red (an unexpected artifact diff), and anything else is
  an error.
- The command may write a JSON object of **numeric** fields to the report path.
  The fields are validated against the `report` key pattern (§3) and written
  as the event's `report` kvlist; a non-numeric value or a bad key drops the
  report with a warning and leaves the delivery verdict unchanged.
- `deliver.settings` is passed to the command as JSON, uninterpreted.
- With `command: null`, the recipe prints that no hook is configured and emits
  `outcome: skipped`. It is visible, not silent.

The rulings on [#2122](https://github.com/vig-os/devkit/issues/2122) (slice 4)
fill in the rest of `land`:

- **`error` outcome.** A failed `gh pr merge` ends `land` with
  `outcome: error`, and so does a config or `gh` failure, or a merge whose
  commit `gh` does not confirm (the PR may then be merged: check it). Nothing is
  delivered after an `error`.
- **(a) No waiting.** `land` does not wait for hosted CI. The gate must have
  passed for the exact head SHA, and a `ci-local` run that does not exit 0 is
  `gate_red`, whatever the statuses say. A pending context is not a pass: the
  outcome stays `gate_red` (the closed enum has no separate value), and the
  message says the gate is still running and to re-run `land` when it settles,
  so it is not mistaken for a red gate. `gate_wait_ms` is the time spent in
  step 2.
- **(b) Both sources.** A context passes as a commit status whose latest state
  is `success`, or as a check run whose newest run is `completed` with
  conclusion `success`; a context present as both must pass as both. Missing,
  neutral and skipped contexts are not passes.
- **(c) `DEVKIT_WORKFLOW`** is read at the base; unset or empty is `gitflow`
  (the default of [MIGRATION.md](../MIGRATION.md#workflow-models)), and any
  other value than `gitflow` or `trunk` is an `error`.
- **(d) Exit codes.** `land` exits 2 when refused; 1 on `gate_red`,
  `head_moved` and `error`; and after `merged`, with `deliver`'s exit code: 0
  when green or skipped, 1 when red or an error. A red delivery never undoes
  the merge. `land` fetches the base before it delivers, so the merge commit is
  local.
- **(e) Forks.** A fork PR is refused with `fork`, a member of the closed
  `harness.land` refusal enum.

The rulings on [#2122](https://github.com/vig-os/devkit/issues/2122) (slice 4)
fill in the rest of `deliver`:

1. **Settings.** `deliver.settings` is passed to the command as JSON on
   standard input.
2. **Read at `<sha>`.** `deliver.*` and the event stamp are read at `<sha>`,
   the delivered trunk commit, so the commit must be local.
3. **Checkout.** The command is split as a shell would split it and run
   without a shell, with its working directory set to a clean detached checkout
   of `<sha>` (the `ci-local` worktree helper), which is removed afterwards. A
   relative command is therefore the script at `<sha>`, never the working
   tree's.
4. **`HARNESS_PR`.** Without `--pr`, `HARNESS_PR` is removed from the
   environment; it is set only when the PR is known (`land`, or
   `deliver --pr`).
5. **The SHA.** The CLI accepts only a full, lowercase commit SHA: 40-hex
   (SHA-1) or 64-hex (SHA-256).
6. **A bad report** is dropped whole, as the contract above says, with a
   warning; the outcome stands and the event is still recorded.
7. **Bounds.** Report integers are bounded to the event schema's signed 64-bit
   range, and the report file to 64 KiB.
- **Exit codes.** `deliver` exits 0 when green or skipped, 1 when red or an
  error (a command that cannot start included), and 2 on a usage error.

**Hooks and hosted CI.** The gate invokes the guards directly, so it never
depends on hook wiring. The `harness-check` hook entry is added in #2121 to both
hook surfaces (the scaffolded config and `nix/hooks.nix`), in lockstep. Hosted CI
runs the guards through the preserved `ci-extension.yml` seam; `ci.yml` stays
atomic, as the feature-group v1 scope already states.

### 6. Skills and retirement ([#2123](https://github.com/vig-os/devkit/issues/2123))

The harness skill set is one directory per role or pass under
`.claude/skills/harness_*`:

- roles: `harness_architect`, `harness_lead`, `harness_implementer`;
- passes: `harness_triage`, `harness_consolidate`, `harness_demo-review`,
  `harness_premortem`, `harness_postmortem`, `harness_tuning`.

Each skill:

- is on demand. None is imported into the root `AGENTS.md` or `CLAUDE.md`:
  auto-loaded context is paid in cache per agent;
- opens by deferring to the consumer's `docs/process/operating-model.md` and
  cites numbers as `harness.yaml: <key>`, never restating them;
- holds only the mechanics: the recipe to run, the judge type to call (and how
  to resolve its provider, §4), the event to expect.

The skill names pass `check-skill-names`.

#### Owner decisions: the 33 skills and the worktree pipeline retire in 2.0.0

The 33 issue-workflow skills (owner decision 2026-12-06) and the worktree
pipeline (owner decision 2026-12-07) retire in the release that ships
`harness`. **No legacy flag** replaces them. A consumer that wants them pins the
last 1.x devkit.

**What retires:**

- every directory in `.claude/skills/` and its scaffold mirror:
  - `issue_*`, `pr_*`, `worktree_*`, `inception_*`, `code_*`, `ci_*`,
    `design_*`;
  - `git_commit` and `solve-and-pr`;
  - the rule skills `branch-naming`, `tdd` and `subagent-delegation`;
- the worktree pipeline: the `worktree-start` recipe and every recipe in
  `.devcontainer/justfile.worktree`, `.claude/agent-models.toml`,
  `.claude/worktrees.json`, and the managed root `justfile`'s
  `import? '.devcontainer/justfile.worktree'` line.

**Semver: 2.0.0** (owner decision 2026-12-07). This is a **breaking change**
for every consumer that still receives the skills or runs `just
worktree-start`, which is every consumer that does not list both `skills` and
`worktree` in `DEVKIT_FEATURES_DISABLED`.
[RELEASE_CYCLE.md § Version Numbering](../RELEASE_CYCLE.md#version-numbering)
says "MAJOR: breaking changes", and **that rule applies this time**. 1.8.0 is not
a precedent to follow: it removed the `devc-upgrade` recipe
([#1421](https://github.com/vig-os/devkit/issues/1421)), marked **Breaking** in
its CHANGELOG entry, as a minor.

**What a consumer's upgrade does:**

- **The retired skill and worktree paths are not plain `retired_paths()`
  entries.** `retired_prune_paths()` deletes a retired path whenever the
  previous pin predates the retirement, the path exists and the template no
  longer ships it. It never asks whether the path's feature group was active.
  A consumer that listed `skills` or `worktree` in `DEVKIT_FEATURES_DISABLED`
  was never shipped those paths at its previous pin, so a
  `.claude/skills/<name>/` or `.devcontainer/justfile.worktree` in its tree is
  the consumer's own file, even when the name matches a retired one. A plain
  entry would delete it.
- They therefore go into a **dedicated, group-guarded block**, the same
  precedent as the mode-guarded `.devcontainer/justfile.base` block:
  - one list, written once in #2123 and not hand-typed 33 times, of
    `2.0.0 <group> <path>` rows: every retired skill directory under group
    `skills` or `worktree` (the `worktree_*` directories are `worktree`), plus
    `.devcontainer/justfile.worktree` under `worktree`;
  - a row is pruned only when the previous pin predates 2.0.0 **and its group
    was active at that pin**, that is, absent from the
    `DEVKIT_FEATURES_DISABLED` value in the tree's `.vig-os` before the upgrade
    rewrites it. A tree with no readable pre-upgrade manifest prunes nothing;
  - `.devcontainer/justfile.worktree` is additionally mode-guarded like
    `justfile.base`: pruned in container modes only, so a direnv or bare
    consumer's own `.devcontainer/` is never touched;
  - `--preview` reports the block's deletions from the same function as the
    prune, so the report cannot differ from the run.
- `.claude/agent-models.toml` and `.claude/worktrees.json` belong to no
  feature group (every consumer was shipped them), so they are plain
  `2.0.0 <path>` entries in `retired_paths()`.
- **Test #2123 must add**, in `tests/test_scaffold_retired_paths.py`: from a
  1.x pin, a consumer with `skills` and `worktree` disabled that holds its own
  files at retired skill paths and at `.devcontainer/justfile.worktree` keeps
  every one of them after the 2.0.0 upgrade (and `--preview` lists none), while
  a consumer with both groups active has the same paths pruned. The test must
  fail against a plain `retired_paths()` entry.
- With the guard, the prune deletes only files devkit shipped to that tree as
  managed files. It never deletes a file the consumer wrote itself, including
  one whose name matches a retired path.
- The managed root `justfile` is regenerated without the import line.
- `skills` and `worktree` **stay valid group names, as tombstones**: they
  enumerate no paths and print a notice. Removing the names would make every
  manifest that lists them, including both reference consumers', abort the
  scaffold, because unknown names abort. The `skills` enumeration excludes
  `harness_*` explicitly, so even a future non-harness skill could never pull
  the harness set into `skills`.

**Version skew in devkit-upgrade.** The scaffolded `devkit-upgrade.yml`
resolves its scheduled target from `releases/latest` and only checks that the
current pin is not already at or ahead of it. It has **no major-version check**,
so on the 2.0.0 release every 1.x consumer with the schedule on gets a 2.0.0
adoption PR. Two options:

- tell consumers who stay on 1.x to set `DEVKIT_AUTO_UPGRADE=false`;
- add a major-version guard to devkit-upgrade: a scheduled run resolves the
  newest release **within the current major**, and crossing a major takes a
  `workflow_dispatch` with an explicit version.

**Recommended: the guard**, as a follow-up the architect files. It must ship in
a **1.x minor before 2.0.0**: a consumer's workflow is the copy from its pinned
release, so a guard that ships in 2.0.0 itself protects nobody. The opt-out is a
manual step per consumer, which is the thing the scheduled adoption exists to
avoid. The migration note still names `DEVKIT_AUTO_UPGRADE=false` for a consumer
whose pin predates the guard.

**What retirement touches in devkit itself**, all in #2123:

- the 33 directories in `.claude/skills/` (the sync source) and in
  `assets/workspace/.claude/skills/`. The sync source then holds the
  `harness_*` set;
- `.claude/agent-models.toml`, `.claude/worktrees.json` and their
  `scripts/manifest.toml` sync entries;
- devkit's own root `justfile.worktree` and its `import 'justfile.worktree'`,
  the template's `.devcontainer/justfile.worktree` and its `import?` line;
- the `CLAUDE.md` command table, which becomes the `harness_*` list;
- the always-apply references to `branch-naming`, `tdd` and
  `subagent-delegation` in `CLAUDE.md`. The rules they name move inline into
  devkit's `CLAUDE.md` (they are short) and into the consumer-side
  `harness_implementer` skill and the operating-model seed, so no reference
  dangles. The same applies to the `RELEASE_CYCLE.md` link to the branch-naming
  skill;
- `docs/SKILL_PIPELINE.md`, its template and `load_skills` in `docs/generate.py`;
- the `scripts/manifest.toml` skill transforms;
- `render_workflow_model`'s edit of the branch-naming skill, which is deleted
  together with the skill;
- the drift, scaffold-lint and workflow-model tests that pin these files.

**Draft CHANGELOG entry (`### Removed`, in 2.0.0):**

> - **Issue-workflow agent skills and the worktree pipeline retired**
>   ([#2123](https://github.com/vig-os/devkit/issues/2123))
>   - The 33 `.claude/skills` (`issue_*`, `pr_*`, `worktree_*`, …),
>     `just worktree-start` with `.devcontainer/justfile.worktree`,
>     `.claude/agent-models.toml` and `.claude/worktrees.json` are no longer
>     scaffolded and are pruned on upgrade wherever devkit shipped them;
>     files in a group you had disabled are yours and are kept. **Breaking.**
>     `DEVKIT_FEATURES_DISABLED=skills,worktree` stays valid as a no-op.
>     Enable `harness` for the role and pass skills, or pin the last 1.x
>     devkit to keep the old set.

If a 1.x release ships before 2.0.0 (it must, for the devkit-upgrade guard), its
CHANGELOG carries a `### Deprecated` entry that announces the retirement.

**Draft MIGRATION note** (in the 2.0.0 section):

> 2.0.0 removes the issue-workflow skills and the worktree pipeline
> (`just worktree-start`, `.devcontainer/justfile.worktree`,
> `.claude/agent-models.toml`, `.claude/worktrees.json`). Your upgrade prunes
> them where devkit shipped them; if you had disabled `skills` or `worktree`,
> files of yours at those paths are kept. If you used them, either adopt `harness` (see "Adopting the harness") or
> stay on 1.x: pin `DEVKIT_VERSION` to the last 1.x release and do not merge the
> 2.0.0 adoption PR. A 1.x pin at or after the release that ships the
> devkit-upgrade major guard never gets a scheduled 2.0.0 PR; an older pin
> needs `DEVKIT_AUTO_UPGRADE=false` until you upgrade within 1.x. You can leave
> `skills` and `worktree` in `DEVKIT_FEATURES_DISABLED`; they are harmless there.
> Scripts that called `just worktree-start` have no replacement recipe; the
> harness roles run as agent sessions that use `just land`.

Whether devkit's own repo adopts the full harness (its tracking, gates and so
on) is out of scope here and is a follow-up for the owner.

### 7. Context layout ([#2124](https://github.com/vig-os/devkit/issues/2124))

Folders plus `AGENTS.md` files give each agent focused context behind a stable,
cached prefix. The layout is harness mechanism, configured under `context.*`.

**No conflict with devkit's managed files.** devkit scaffolds no `AGENTS.md` or
`CLAUDE.md` today: devkit's own root `CLAUDE.md` is not in `scripts/manifest.toml`,
and the template "has no CLAUDE.md". The harness seeds are therefore the only
scaffold writer, and the root files stay the owner's.

**Who writes which file:**

| File | Written by | When |
|---|---|---|
| Root `AGENTS.md` | the scaffold, as a seed | once, when absent; never overwritten or pruned |
| Root `CLAUDE.md` shim (`@AGENTS.md`) | the scaffold, as a seed | once, when no root `CLAUDE.md` exists |
| `docs/NOW.md` | the scaffold seeds it; `harness render` rewrites it | it is a generated view of `now.yaml` |
| Per-folder `AGENTS.md` and shim | the consumer, by hand, from the template `harness context template <dir>` prints | when R7 reports the folder missing; no tool ever writes one |
| The governing-ADRs block inside a per-folder `AGENTS.md` | `harness render` | on every render, only between its markers |

A per-folder file is not written by a tool because a new auto-loaded file is a
context decision with a cache cost, and its rules are the folder's own. R7
fails with the exact command to print the template, so the gap is never silent.

**The templates:**

- **Root `AGENTS.md`:** stable and short. It holds a folder map, the
  always-rules and the principles. It has no volatile state and no generated
  block.
- **Per-folder `AGENTS.md`:** the folder's rules plus one generated
  "governing ADRs" block, derived from the ADR `Scope` lines.
- **`CLAUDE.md` shim:** its only content is `@AGENTS.md`.
- **`docs/NOW.md`:** the generated volatile state, read on demand and **never
  imported**.

**A consumer whose root `CLAUDE.md` is not a shim.** The seed never overwrites
it. R7 requires every `CLAUDE.md` in the auto-loaded set to **import**
`@AGENTS.md` as its first non-blank line; other content may follow, and it
counts towards the same line budget as the `AGENTS.md` beside it. A `CLAUDE.md`
without the import fails R7 with the migration step: move its content into
`AGENTS.md` and leave the shim, or add the import line.

**R7 is not in the seeded `refcheck.rules`.** Enabling `harness` must never
fail a consumer's gate at once, and the seed cannot know whether an existing
root `CLAUDE.md` is a shim, whether the root `AGENTS.md` fits its budget, or
whether every context directory has its files. So the seed lists every rule
except R5, R7 and R8 (R5 and R8 need inputs that are null by default), and the
seeded `harness.yaml` names R7 in a comment. Listing R7 is
the last step of the context layout in the MIGRATION "Adopting the harness"
section, after the root files are converted and the folder files exist. A fresh
consumer whose seeds were all written can list it in the adoption PR itself.

**Which files are auto-loaded:** the root `AGENTS.md` and `CLAUDE.md`, plus
every `AGENTS.md` and `CLAUDE.md` in each **context directory**. The context
directories are the union of:

- every directory that an ownership area or an ADR `Scope` glob roots at;
- `context.extra_dirs`.

Prefix files are the root pair plus `context.prefix_files`, for example a
shared skill list. The **measured set** is the auto-loaded files, every file
their `@` imports reach (transitively, each once, with R7's rules: a symlink, a
path through a symlinked directory or one outside the repository is not
followed), plus `context.prefix_files`: every file whose change costs cache,
whether or not its name is `AGENTS.md` or `CLAUDE.md`. An imported file is
loaded into the cached prefix like the file that imports it, as the budgets
already count it (ruling on [#2185](https://github.com/vig-os/devkit/issues/2185)).
A file imported under a `context.volatile` name is refused by R7 and is not
added to the measured set. Imports inside `context.prefix_files` entries are
not followed: those files are measured as listed (rulings on
[#2124](https://github.com/vig-os/devkit/issues/2124)).
`context.prefix_changed` reports changes to any member of it.

**Guards** extend R7, which owns agent docs, so no new rule number is needed.
They are mutation-tested like the other guards (§8). R7 checks that:

1. every context directory has an `AGENTS.md` and a `CLAUDE.md` that imports it;
2. the root and nested files stay within `context.root_max_lines` and
   `context.nested_max_lines`;
3. generated blocks appear **only** in nested files;
4. no auto-loaded file imports (`@…`) or embeds a `context.volatile` file
   (NOW, briefs, ledgers);
5. when `context.path_max_bytes` is set, the total auto-loaded bytes along any
   root-to-directory path stays within it.

The rulings on [#2124](https://github.com/vig-os/devkit/issues/2124) define the
terms the guards use:

- **Context directories.** A glob "roots at" its directory prefix before the
  first segment containing `*`; a glob without `*` names one file and roots at
  its directory. "Ownership area" means the `area_paths` globs in
  `ownership.yaml`. Only **live** ADRs (`proposed` or `accepted`, not
  superseded or rejected) count, the same filter as ownership. The **root** is
  a context directory too.
- **Nested files** are the auto-loaded files other than the root pair.
- **Symlinks.** A symlinked context file fails R7 and is not read.
- **Budget.** A directory's budget counts its `AGENTS.md`, its `CLAUDE.md`'s
  lines other than the import line, and every file they import (transitively,
  each file once), because an imported file is loaded too.
- **Generated block.** It is any pair of lines `<!-- harness:<name>:begin -->`
  and `<!-- harness:<name>:end -->`, where `<name>` matches `[a-z][a-z0-9-]*`.
  That is the family the roadmap view already uses (`harness:roadmap`); the
  governing-ADRs block is `harness:governing-adrs`. Guard 3 matches raw,
  stripped lines and ignores code fences, so it fails closed, the same way
  render splices raw lines:
  - any such line in the root `AGENTS.md` or `CLAUDE.md` fails;
  - in a nested file, an unpaired, misordered or nested marker fails.
- **Imports** are Claude Code `@path` tokens at the start of a line or after
  whitespace, outside code spans and fences, resolved relative to the importing
  file. `@~/` paths, absolute paths and paths that leave the repository point
  outside it and are ignored. An imported file is loaded too, so guard 4
  follows imports **transitively**, with cycle protection, bounded by the
  tracked files.
- **Symlinked imports.** An import whose target, or any directory on its path,
  is a symlink fails R7 ("imports a symlink; import the file itself") and is
  not followed. This fails closed, like a symlinked context file, and stops
  NOW being laundered through a link.
- **Symlinked embeds.** Likewise, an embed `![..](target)` whose target, or
  any directory on its path, is a symlink fails R7 ("embeds a symlink; embed
  the file itself").
- **Embeds** are CommonMark image syntax `![..](target)` whose target resolves
  (like a refcheck link) to a match of a `context.volatile` glob. A plain link
  such as `[x](docs/NOW.md)` stays allowed: NOW is read on demand, and a link
  is how an agent is pointed at it.
- **`path_max_bytes`** is checked for every context directory: the sum of the
  auto-loaded bytes in the root plus in every context directory that is an
  ancestor of it, itself included, with the bytes of the files they import
  (each file once along the path).
- **Case.** R7 compares the import and embed paths it resolves against the
  `context.volatile` globs case-insensitively. A case-insensitive file system
  (macOS) loads `docs/now.md` as `docs/NOW.md`; the comparison fails closed,
  and a false positive costs only a rename.

`harness context template <dir>` prints an `AGENTS.md` for the consumer to
write; a nested one holds the empty governing-ADRs block, and the root's holds
no generated block.

**Change discipline.** A PR that changes a prefix file flushes every agent's
cache, so the `context_marker` prcheck rule requires a line starting with
`context.approval_marker` (default `Owner-approved-context:`) in the PR body.

- The marker is checked against the **base** rules, like every other prcheck
  rule.
- It is evidence that the owner approved the change, not a technical lock:
  merge permission still lives with branch protection.
- Nested files need no marker. The guidance doc asks for their edits to be
  batched.

**Measurement.** `context.prefix_changed` is emitted by one emitter for every
change that reaches the trunk, whoever merged it: the managed
`.github/workflows/harness-context.yml`.

- It triggers on `push` to `main` and `dev`. The job reads `DEVKIT_WORKFLOW`
  and exits 0 at once when the pushed branch is not the trunk (§5), so no
  branch literal is rendered at scaffold time.
- It runs `harness context diff <before> <after>`, which derives the measured
  set from the config at each side and compares the **content** of every file
  of the union, not its byte size, so an edit of equal length counts (ruling on
  [#2185](https://github.com/vig-os/devkit/issues/2185)). The event reports
  the byte sizes of each changed file. It emits one event when any of those
  files changed, so a change to a `context.prefix_files` entry or to an
  imported file is measured like a change to the root pair.
- `pr` and `approved` come from the PR associated with the pushed commit
  (`approved` is whether its body carries the marker). A direct push has no `pr`
  and `approved: false`.
- The job uploads its `.harness/events.jsonl` as the workflow artifact
  `harness-events`, which the consumer's Collector or ledger collects.
- `land` does not emit this event, so a merge made by `land` is counted once.

*Rejected:* emitting from `land` only (it misses merges made in the web UI or by
the release train), and a local git `post-merge` hook (it fires once per clone,
so the same merge is counted by every agent's checkout).

Cache hits and cache creation per lane come from Claude Code's own OTel export,
joined through `OTEL_RESOURCE_ATTRIBUTES`. The ledger outside devkit correlates
drops in the hit ratio with these events.

**Guidance doc.** A devkit `docs/HARNESS_CONTEXT.md`, linked from the
MIGRATION adoption section, covers:

- stability ordering: shared prefix → folder rules and ADRs → volatile tail
  read on demand;
- forks vs fresh agents: forks reuse the cache, fresh agents give independence;
- compaction only at landing boundaries;
- batching nested `AGENTS.md` edits;
- converting a non-shim root `CLAUDE.md`.

Slice B of [#2124](https://github.com/vig-os/devkit/issues/2124) fills in what
the text above leaves open. These are that PR's choices, not rulings on the
issue:

- **Governing ADRs.** A folder's block lists the live ADRs with a `Scope` glob
  rooting at that folder, by number, as `- [ADR-NNNN](relative path): Title
  (status)`, or `- None.`. An ADR rooting at an ancestor is listed in the
  ancestor's file, which loads along the same path; one rooting at the root is
  listed nowhere, since the root pair carries no generated block. Render
  touches only a per-folder `AGENTS.md` of a context directory that already
  holds a marker; unpaired markers are an error, as for the roadmap.
- **What changed.** `harness context diff` compares the content of each file
  of the union, so an edit that keeps the size is still a change; the event
  carries both sizes. A side without `harness.yaml` (the push that enables the
  harness) measures nothing, and the marker for `approved` is read from the
  base side.
- **The PR.** The workflow takes the merged PR from GitHub's commit-to-PR
  association of the pushed commit, so a squash or merge commit finds its PR
  and a direct push finds none.

### 8. Rollout, migration and acceptance

**Landing order.** Each row is **one or more PRs, each at most about 900
changed lines**; rows in the same wave run in parallel, and the slices of a row
land in the order listed below the table.

| Wave | Issue | Delivers | Depends on |
|---|---|---|---|
| 0 | #2118 | This ADR, accepted | — |
| 0 | follow-up (below) | The devkit-upgrade major guard and the `### Deprecated` entry, released as a 1.x minor | — |
| 1 | #2121 (part 1) | Config schemas, the vocabulary, the loader, `harness check` | ADR |
| 2 | #2119 | Event schemas, the OTLP/JSON Lines emitter with the directory lock, the resource and `OTEL_RESOURCE_ATTRIBUTES` merge, the no-free-string test, the Collector round-trip test | wave 1 |
| 2 | #2121 (part 2) | Tracking, refcheck and prcheck ported, with the test port below | wave 1 |
| 3 | #2120 | Judgment types, `judge prepare/record/run/verdict` | #2119 |
| 3 | #2122 | The group registry and `DEVKIT_FEATURES_ENABLED`, `justfile.harness`, seeds, the unconditional `.harness/` line, `ci-local`/`land`/`deliver` | #2119, #2121 |
| 4 | #2124 | Context seeds, the R7 layout guards, the `context_marker` rule, `harness-context.yml` and `harness context diff`, `docs/HARNESS_CONTEXT.md` | #2119, #2121, #2122 (seeds go through its group paths) |
| 4 | #2123 | `harness_*` skills, retirement of the 33 and the worktree pipeline (§6), the MIGRATION "Adopting the harness" section and the 2.0.0 note, the key-table row | #2122; in the same wave as #2124, landing order free |

**Slice plan** (one PR per slice, same wave order as the table):

| Row | Slices, in landing order |
|---|---|
| #2121 part 1 | one PR (schemas, vocabulary, loader, `harness check`); split schemas from the loader if it is over the limit |
| #2119 | (1) event schemas and the no-free-string test; (2) the emitter, directory lock and resource merge; (3) the Collector in the dev shell and the round-trip test |
| #2121 part 2 | (1) tracking: items, validate and the views; (2) refcheck R1–R5; (3) refcheck R6–R10; (4) prcheck; (5) the mutation-testing CI job and its baseline |
| #2120 | (1) the judgment types, meta-schema and `prepare`/`record`/`verdict`; (2) `run` and the Haiku API path |
| #2122 | (1) the group registry and `DEVKIT_FEATURES_ENABLED`; (2) seeds, `justfile.harness` and the `.harness/` ignore line; (3) `ci-local`; (4) `land` and `deliver` |
| #2124 | one PR if it fits; otherwise (1) seeds, R7 guards and the marker, (2) `harness-context.yml`, `harness context diff` and the guidance doc |
| #2123 | (1) the role and pass skills; (2) retirement of the 33 and the worktree pipeline, with the group-guarded prune and its test (§6); (3) the MIGRATION "Adopting the harness" section and the 2.0.0 note |

A slice that would still exceed the limit is split again by its implementer,
along the same seams, before review.

Waves 1–4 ship in **2.0.0**, because #2123 removes the 33 and harness must not
ship without its skills. The skill drafts for #2123 can be written from wave 1
onwards, because they reference only the CLI surface this ADR fixes.

**Test port (mutation-sensitive).** The reference consumer's guard corpus
records, case by case, a confirmed bypass or false positive. It splits into two
groups.

**Mechanism cases** are ported to `packages/vig-utils/tests/harness/` against
**synthetic fixture config** in a temp git repo. Each case keeps a docstring
naming the bypass it kills. The categories are:

1. **scope:** in-scope changes pass and out-of-scope ones fail; `*` never
   crosses `/`; paired tests follow whole-module scopes only; `shared` helpers
   never widen module tests;
2. **`Implements:` parsing:** a missing line fails; a mention is not a
   declaration; items minted by the PR and closed items confer no scope;
3. **escapes:** a keyed escape unlocks only its area and an ADR escape only its
   scope and paired tests; bulleted lines are recognised; invalid and superseded
   escapes fail;
4. **planning and filing PRs:** the exemption holds only without any
   Implements-like text, including hidden, quoted or comment-residue forms; the
   escape, filing and cap rules still apply;
5. **edge items:** the required fields, the repro file and its one-line marker,
   edge fields on non-edge kinds, the triage concern and floor, and the cap
   counted by unique key;
6. **surface:** an edge PR may not touch it, even when mixed with a feature;
7. **caps:** the counted lines (locks, tests, generated views and blocks); the
   open-PR cap, including planning PRs, owner PRs and the fail-closed path
   without `gh`;
8. **base-ref invariants:** the rules come from the base; a bad base or an
   unreadable diff fails closed; file names with spaces, Unicode and renames;
9. **freezing:** R8 skips frozen bodies but still checks headers and shown
   defaults; a proposed ADR quoting an accepted status line is still checked;
   R10's allowed and forbidden changes;
10. **context:** each R7 guard of §7, the `CLAUDE.md` import rule and the
    approval marker;
11. **vocabulary:** an added name, an added role, and the rejection of a
    removed default.

**Conformance cases** run against a consumer's real config ("every ADR area is
in the vocabulary", "ownership never repeats an ADR scope", "every filed edge
item passes triage"). They become `harness check` invariants, so every consumer
runs them in its gate and none is lost.

Mutation testing over the guard modules (prcheck, refcheck, tracking validate,
the R7 guards) runs as a CI job on changes under `vig_utils/harness/`. It is too
expensive for a per-commit hook. #2121 records the baseline kill rate, which
acts as a floor that only moves up. A surviving mutant is a missing case, so it
is fixed with a test, never accepted by lowering the floor. The floor is raised
by hand, in the PR that improves the rate, to the value the job prints; a
recorded floor never decreases, and the job fails a PR that lowers it.

**Migrating a consumer from its own copy** happens in one adoption PR per
consumer:

1. **Map the config:**
   - a hard-coded milestone table goes to `milestones.yaml`;
   - a hard-coded repo slug is deleted (`DEVKIT_REPO`);
   - hard-coded vocabularies are compared with the defaults, and any extra name
     goes to `tracking.vocabulary.<axis>.add`;
   - the agent-directory list, the doc caps, the ADR paths, the view paths and
     the settings file R8 checks go to `harness.yaml: context`, `adr`,
     `tracking.views` and `refcheck.settings`;
   - a per-PR edge-item cap kept in the ownership file moves to
     `batch.edge_items_max_per_pr`;
   - the delivery settings go to `deliver.settings`, and the script itself to
     `deliver.command`;
   - `contract: 1` is added, and the consumer's harness version is bumped.
2. **Prove equivalence before deleting anything.** Replay the local guards and
   devkit's guards over the last 50 merged PRs (or all of them, if there are
   fewer) plus the bypass corpus. The verdicts must match. Every difference is
   either a devkit bug, fixed before adoption, or a documented contract
   difference.
3. **Switch** in the same PR:
   - enable `harness`;
   - delete the local tracking and refcheck scripts and the `ci-local`/`land`
     recipes;
   - point `harness_files` at the config;
   - point the remaining repo-local tests at `vig_utils.harness`.

   The consumer's suite stays green throughout.

**The first reference consumer switches in the same release train as 2.0.0**
(owner decision 2026-12-07), so the fork never outlives the release. The second
follows next.

**Acceptance:** both reference consumers run the devkit `harness`, with only
their own repo config differing, and no copy of tracking, refcheck or the gate
recipes remains in either repo.

**Absorbing churn.** The reference harness is still moving (1.0 → 1.4 in its
first days). The design absorbs this in four ways:

- **numbers and procedures** live in the consumer's config and operating model,
  so a tuned value or a new pass is a consumer harness bump with zero devkit
  change;
- **new rules** ship unlisted and are enabled by listing them, so a devkit
  upgrade never newly fails a consumer;
- **the contract is versioned**, separately from both devkit and the consumer's
  harness version;
- **skills hold mechanics only** and defer to the operating model, so a
  procedure change never forces a skill change.

What is frozen is only what both consumers already share. Anything a single
consumer needs waits for the rule of three.

## Follow-up issues the architect files

1. **devkit-upgrade major-version guard** (§6): scheduled runs stay within the
   current major; crossing one takes a dispatch with an explicit version. Ships
   in a 1.x minor before 2.0.0, with the `### Deprecated` entry for the
   retirement.
2. **Whether devkit's own repo adopts the full harness** (§6): an owner
   decision, outside this ADR.

Nothing else is deferred. The Collector round-trip test is part of #2119, and
native OTLP push is decided against, not deferred.

## Consequences

- devkit 2.0.0 is a **major**. Consumers still on the 33 skills or the worktree
  pipeline either adopt `harness` or stay on 1.x (§6).
- A consumer's process now **depends on devkit's release cadence**. The escape
  hatches are `x-*` config and preserved `justfile.project` wrappers. A
  mechanism fix reaches consumers through the normal adoption PRs.
- devkit gains its first scaffold group that is **off** by default. The registry
  default makes the next such group a single row.
- `vig_utils` gains a `harness` subpackage that has no new runtime dependency:
  PyYAML and jsonschema are already present, and the emitter writes OTLP/JSON
  by hand rather than through `opentelemetry-sdk`.
- The harness and vigil share one telemetry layout and one Collector config.
- Every consumer's managed `.gitignore` gains `.harness/` on the 2.0.0 upgrade.
- Known limits: `ci-local` needs a flake (direnv or both mode); the event file
  needs a local filesystem; the judge's s1 path exists only in agent sessions;
  vocabulary defaults cannot be removed in contract 1.

## References

[#2117](https://github.com/vig-os/devkit/issues/2117) (epic and owner addendum),
[#2118](https://github.com/vig-os/devkit/issues/2118) (this ADR),
[#2119](https://github.com/vig-os/devkit/issues/2119)–[#2124](https://github.com/vig-os/devkit/issues/2124);
[MIGRATION.md — Scaffold feature opt-outs](../MIGRATION.md#scaffold-feature-opt-outs)
and the [`.vig-os` manifest](../MIGRATION.md#the-vig-os-project-manifest);
[ADR-capability-modules](ADR-capability-modules.md) (the layer this does not use),
[ADR-workflow-model](ADR-workflow-model.md) (gitflow and trunk),
[ADR-site-agnostic-projects](ADR-site-agnostic-projects.md) (no site names in
scaffolded config); [RELEASE_CYCLE.md](../RELEASE_CYCLE.md) (versioning, release
train); [vigil](https://github.com/vig-os/vigil) (the OTLP/JSON Lines layout,
its conformance script and ADR-0002 on multi-process appends); the
[OTel file-exporter spec](https://opentelemetry.io/docs/specs/otel/protocol/file-exporter/).
