---
rfc: ADR-harness
date: 2026-12-06
title: The opt-in `harness` feature — config contract, guards and gates, events, fast judge, skills
status: proposed
authors:
  - Lars Gerchow (gerchowl)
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

Every guard, gate and judgment emits an OTel-log-shaped JSONL record of
**aggregates only** to a git-excluded `.harness/events.jsonl`. OTLP export is a
documented extension point, not v1 code. Cheap classifications go through one
fast-judge interface (`s1` | `haiku` | `self`), and that interface runs with
zero setup.

**Context layout** is also part of the harness mechanism: AGENTS.md seeds and
CLAUDE.md shims, layout guards, an owner-approval marker for prefix-file edits,
and a `context.prefix_changed` event.

The owner's decision (2026-12-06) is that the 33 issue-workflow skills
**retire in the release that ships harness, with no legacy flag**. That
release is therefore a semver **major**, and it ships with a migration note.

## Problem statement

Consumers that run an agent-driven delivery process switch devkit's skills off
(`DEVKIT_FEATURES_DISABLED=…,skills,worktree,…`) and carry the process
themselves: the tracking YAML, the guards and the gate recipes. Two reference
consumers already do this. The second one ported the first one's tracking
tooling, and the two copies then diverged. That is the copy-and-drift failure
SSOT exists to prevent, and it repeats for every repo that adopts the process
([#2117](https://github.com/vig-os/devkit/issues/2117)).

The reusable part is the **mechanism**: guards that fail first, gates bound to
an exact SHA, generated views, and events. The **procedure** (roles, passes,
the tunable numbers) varies per repo, and in the reference consumer it changed
from harness 1.0 to 1.3 in a single day. So the extraction has to freeze the
mechanism and leave the procedure free to move.

## Decisions

### 1. Opt-in mechanism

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

The 33 issue-workflow skills retire in the same release (§6). From then on,
`skills` and `worktree` are tombstone group names that are still accepted, so
two skill sets that describe two processes can never meet in one agent's
context.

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
| `.claude/skills/harness_*/` | managed | The role and pass skills (§6). |
| Root `AGENTS.md`, `CLAUDE.md` shim, per-folder `AGENTS.md` and shims, `docs/NOW.md` | seeded, preserved-class (the generated blocks are rewritten by `harness render`, never by the scaffold) | Context layout (§7) |
| `justfile.harness` | managed | Repo root, because direnv and bare consumers have no `.devcontainer/` and the harness must run in them. The managed root `justfile` gains an unconditional `import? 'justfile.harness'` (same precedent as `justfile.worktree`). |
| `.harness/` line in the managed `.gitignore` | managed | Rendered only while the group is active, so the off path stays byte-identical. |
| `docs/process/harness.yaml`, `docs/process/ownership.yaml`, `docs/process/operating-model.md`, `docs/tracking/milestones.yaml` | seeded, preserved-class | Written only when absent, never overwritten, never pruned when the group is disabled. The same rule as the `release-extension.yml` seams. |

The `vig_utils` entry point (`harness`, with subcommands) ships in every devkit
install, whether or not the feature is on. The feature decides only whether the
recipes, skills and seeds are scaffolded. This keeps the package one artifact
and avoids conditional packaging.

**Never overwritten, never pruned:** the consumer's `docs/process/*.yaml`, its
operating model, its ADRs, its tracking items, its findings log, and the
deliver command it implements (§5). Disabling `harness` prunes only the managed
rows above, with the same left-in-place notice that preserved-class files get
today.

### 2. Consumer config contract

There are two version numbers, and they must never be conflated:

- **`contract:`** (an integer major, plus an optional `.minor`) is the devkit
  config contract the file is written against. devkit owns it. The schema is
  `vig_utils/harness/schemas/<file>.v<major>.schema.json`, validated with
  Draft 2020-12. `glossary.schema.json` is the precedent.
- **`version:`** is the consumer's own harness semver. The consumer owns it and
  bumps it with every change to a file in `harness_files`. Its meaning is as the
  reference consumer uses it: major means a new loop, metric or role; minor means
  a new pass, cap or rule; patch means a tuned value or wording. devkit only
  validates that it is semver and stamps it on events.

**Contract evolution:**

- An additive key is a contract minor. It is optional, has a documented default
  and needs no consumer action.
- A new guard rule ships **disabled by default** and is enabled by config. So a
  devkit upgrade never newly fails a consumer's gate.
- A renamed or removed key is a contract major. devkit then reads majors N and
  N−1 for at least one devkit minor and warns on N−1. Dropping N−1 is a devkit
  major (§6).

**Unknown keys fail validation, so a typo is never silently ignored.** The only
exceptions are the two opaque namespaces below: `deliver.settings` and `x-*`.

**`docs/process/harness.yaml`**, sketched (the schema is the authority):

```yaml
contract: 1
version: 1.0.0
changelog: ["1.0.0 (YYYY-MM-DD): first versioned harness"]
harness_files: [docs/process/*, AGENTS.md]   # hashed into harness.files_hash on every event
batch:      {pr_max_changed_lines: 400, pr_max_review_rounds: 3, open_prs_max: 2,
             max_new_edge_cases_per_pr: 2, branch_max_age_hours: 24, gate_target_minutes: 10}
passes:     {triage_max_new_items_per_round: 5, consolidation_every_rounds: 3, rule_of_three: 3}
triage:     {concerns: [...], urgency: {...}, floor: {security_privacy: next}}
budget:     {progress: 0.75, quality: 0.20, exploration: 0.05}
error_budget: {change_failure_rate_max: 0.15, rework_rate_max: 0.20}
tracking:   {dir: docs/tracking, views: {roadmap: docs/ROADMAP.md, now: docs/NOW.md}, sync_issues: false}
adr:        {dir: docs/adr, name_pattern: '^(\d{4})-[a-z0-9-]+\.md$', index: docs/adr/README.md}
refcheck:   {rules: [R1, R2, R3, R4, R6, R7, R9, R10],
             config: {file: config/defaults.toml, ref_prefix: "cfg:"}}
context:    {extra_dirs: [], root_max_lines: 90, nested_max_lines: 120, path_max_bytes: null,
             volatile: [docs/NOW.md, docs/tracking/briefs/**], prefix_files: [], approval_marker: "Owner-approved-context:"}
gate:       {contexts: ["CI Summary"], local_context: harness/ci-local,
             steps: [lint, test, harness-check, precommit], merge_method: squash}
deliver:    {command: null, settings: {}}        # settings: opaque, handed to the hook
judge:      {provider: auto, model: null, min_confidence: 0.85, high_stakes: [...]}
```

- Values that describe procedure (`budget`, `error_budget`, `passes`,
  `tuning`) are validated for type and range only. devkit code reads none of
  them except the caps that prcheck enforces. They live in the contract so a
  skill can cite `harness.yaml: <key>` instead of restating a number.
- `x-<name>:` top-level keys are the consumer's escape hatch. They are never
  read by devkit and never validated beyond being a mapping.
- **One home per fact.** The repo slug, the workflow model and the project name
  are **not** repeated here: they are read from `.vig-os` (`DEVKIT_REPO`,
  `DEVKIT_WORKFLOW`, `DEVKIT_PROJECT`).
- The batch cap `max_new_edge_cases_per_pr` moves from `ownership.yaml` into
  `batch`, so all caps have one home (migration mapping, §8).

**`docs/process/ownership.yaml`** has these keys, with their reference-consumer
semantics:

- `areas`: the closed area vocabulary;
- `area_paths`: area to globs, for paths no ADR scope covers;
- `always_allowed`;
- `shared`;
- `paired_tests`: templates with a `{module}` placeholder;
- `surface`: paths an edge-case-only PR must not touch.

Its schema adds one cross-file invariant, checked by `harness check`: no glob
here repeats an ADR `Scope` glob.

**`docs/tracking/milestones.yaml`** is an ordered list of `{id, title}`. It
replaces the milestone constant hard-coded in the reference script.

**ADR header lines.** These are the title, then `- Key: value` bullets up to the
first blank line:

- `- Status: proposed|accepted|rejected|superseded by NNNN`;
- `- Scope:` backticked globs, or `—`;
- `- Areas:` vocabulary names, or `—`.

The ADR directory and the file-name pattern are configurable (`adr.*`).
*Rejected:* YAML front matter, the format devkit's own `docs/rfcs/` uses. It
would force each consumer to rewrite every existing ADR, including the accepted
ones that R10 freezes, so the migration would itself violate the guard it adopts.

**Item vocabulary** (kinds, statuses, severities, verification methods) is
fixed in contract 1, exactly as the reference consumer uses it. Making it
configurable waits for a consumer whose vocabulary differs (rule of three, not
speculation).

### 3. Event schema ([#2119](https://github.com/vig-os/devkit/issues/2119))

There is one record per line, using the field names of the
[OTel log data model](https://opentelemetry.io/docs/specs/otel/logs/data-model/).
An OTel Collector `filelog` receiver with a JSON parser can therefore ship the
file unchanged.

```json
{"Timestamp": "2026-12-06T10:00:00.000000000Z", "SeverityText": "INFO", "SeverityNumber": 9,
 "EventName": "harness.land",
 "Resource": {"service.name": "vigos-harness", "repo": "owner/name", "harness.version": "1.3.0",
              "harness.files_hash": "sha256:…", "harness.contract": "1", "devkit.version": "1.20.0",
              "role": "lead", "lane": "parser"},
 "InstrumentationScope": {"name": "vig_utils.harness", "version": "1"},
 "Attributes": {"pr": 42, "head_sha": "…", "merge_sha": "…", "outcome": "merged", "base": "main",
                "gate_wait_ms": 81234}}
```

`Body` is always absent: there is no content. `InstrumentationScope.version`
is the event-schema version, kept apart from the config contract.

| EventName | Emitter | Attributes (all typed, closed) |
|---|---|---|
| `harness.prcheck` | `harness prcheck` | `pr`, `head_sha`, `outcome`, `failures` (rule id → count), `changed_files`, `counted_lines`, `implements`, `cross_scope`, `new_edge_items`, `duration_ms` |
| `harness.refcheck` | `harness refcheck` | `outcome`, `failures` (R1…R10 → count), `rules_enabled`, `files_checked`, `duration_ms` |
| `harness.ci_local` | `just ci-local` | `pr`, `head_sha`, `outcome`, `steps` (step id → `{outcome, duration_ms}`), `duration_ms` |
| `harness.land` | `just land` | `pr`, `head_sha`, `merge_sha`, `outcome` (`merged`, `gate_red`, `head_moved`, `base_refused`), `base`, `gate_wait_ms` |
| `harness.deliver` | `just deliver` | `sha`, `outcome` (`green`, `red`, `skipped`, `error`), `exit_code`, `duration_ms`, plus numeric fields from the hook report (§5) |
| `harness.triage` | `harness triage record` | `round`, `findings_in`, `deduped`, `filed`, `notes`, `cells` (concern × urgency → count), `floor_held` |
| `harness.judge` / `harness.judge.verdict` | `harness judge` | see §4 |
| `context.prefix_changed` | `just land`, after a merge that changes an auto-loaded file (§7) | `merge_sha`, `files` (context-file id → `{bytes_before, bytes_after}`), `root_changed`, `approved` |

**Forbidden, and enforced in code:**

- free text of any kind: titles, bodies, commit messages, branch names, review
  findings, prompts, judge inputs and outputs, rationales;
- **every** file path, inside or outside the repo, absolute or relative. The
  only exception is the context-file id of `context.prefix_changed`. It is a
  repo-relative path that matches `^([a-z0-9._-]+/)*(AGENTS|CLAUDE)\.md$`, and it
  must be a member of the auto-loaded set that §7 derives from config. It names
  structure, not content;
- personal data: user names, logins, emails, hostnames, IPs;
- environment values beyond the allowlisted resource keys.

Each event type has a JSON Schema with `additionalProperties: false`. String
attributes are limited to enums, SHAs, item keys (`[a-z0-9][a-z0-9-]*`), rule ids
and step ids. A devkit test asserts that **no** event schema contains an
unconstrained string. Item keys and PR numbers are repo identifiers, not
content.

**Sinks.** The emitter appends to `.harness/events.jsonl` at the repo root, using
`O_APPEND` with a single `write` per record (under `PIPE_BUF`) so that
concurrent emitters cannot interleave records. A failed write prints a warning
and never changes a guard's verdict: telemetry must not gate.

*OTLP is a documented extension point, not v1 code.* When
`OTEL_EXPORTER_OTLP_ENDPOINT` is set, v1 does not push. The documented path is
a collector tailing the file. Reasons:

- guards run in hooks and CI and must stay offline and deterministic;
- the `opentelemetry-sdk` dependency would land in every devkit install;
- the record is already OTLP-shaped, so a native exporter added later changes
  no schema.

Native push is a follow-up issue, filed by the architect.

**Correlation with Claude Code's own export.** The agent launcher sets
`OTEL_RESOURCE_ATTRIBUTES=repo=…,role=…,lane=…` once per agent. Claude Code
attaches these attributes to its token and cost telemetry (with its OTel export
enabled), and the harness emitter reads the same variable for `role` and
`lane`. Both streams then join on (`repo`, `role`, `lane`, time).

- Only the allowlisted keys are copied from the variable.
- Values the harness computes itself (`repo`, `harness.version`,
  `devkit.version`, `harness.files_hash`) override the variable, so an
  environment can never mis-stamp them.
- `role` is checked against a closed set: `architect`, `lead`, `implementer`,
  `reviewer`, `owner`, `ci`.
- When `role` or `lane` is unset, its value is `unknown`. The emitter never
  guesses.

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
- `high_stakes`: `always`, `never` or a list of labels.

v1 types:

- `triage.concern_urgency`;
- `findings.dedupe`;
- `owner_question.derivable`;
- `message.asks_owner`;
- `gate_log.failed`;
- `pr.on_demo_path`.

**Provider resolution:**

- `judge.provider: auto` (the default) tries `s1`, then `haiku`, then `self`,
  and takes the first one available.
- A pinned provider that is unavailable is an error, not a fallback, because a
  pin is a statement.
- `judge.model` is the Haiku model id for the API path. It has **no devkit
  default**, because a baked-in model id ages silently. A Claude Code subagent
  uses its `haiku` alias.

**Escalation:**

- A result with `confidence < min_confidence` escalates to the calling agent's
  own judgment. `min_confidence` can be overridden per type.
- A label listed in `high_stakes`, or a type marked `always`, escalates
  regardless of confidence. Owner-only types (for example a non-derivable owner
  question) escalate **to the owner**, through the question batch the operating
  model defines.
- `triage.concern_urgency` derives its high-stakes labels from `triage.floor`
  (the security and data-integrity concerns). The list is never kept twice.
- `self` has no calibrated confidence. Its result is final for the calling
  agent, but `always` and owner-only types still escalate to the owner.

**Two invocation paths, one decision core.** The schema check, the escalation
logic and the event live in `vig_utils.harness.judge` exactly once. Only the
transport differs between the two paths.

- **Agent session** (a skill), in three steps:
  1. `harness judge prepare <type> --input k=@file` prints the request: a
     `call_id`, the rendered prompt and the labels.
  2. The agent calls the provider: the s1 MCP (`s1_decide`, with `kind` mapped
     to `noul`, `choice` or `score` and `use_case` passed through), a Haiku
     subagent with the fixed prompt, or its own judgment.
  3. `harness judge record --call-id … --provider … --label … [--confidence …]
     [--provider-call-id …]` validates the label against the type, applies
     escalation, emits the event and prints `{label, escalate, to}`.
- **Script:** `harness judge run <type>` performs prepare, then a Haiku API call
  (only with `ANTHROPIC_API_KEY` and `judge.model` set), then record. **s1 is
  never reachable from a script**, because it is an MCP that only an agent
  session holds. With no API, `run` exits 3 and prints the request, so the
  calling agent judges it. A script never decides silently.

**Events:**

- `harness.judge` carries `type`, `use_case`, `provider`, `model`, `call_id`,
  `provider_call_id`, `latency_ms`, `confidence` (null for `self`), `label`
  (a value of the closed enum), `escalated` and `escalation_reason`
  (`low_confidence`, `high_stakes`, `owner_only`).
- When the truth is known, `harness judge verdict <call_id> right|wrong|unsure`
  emits `harness.judge.verdict`. In an agent session with s1, the skill also
  issues `s1_rate` with `provider_call_id`.
- Inputs never leave the process, and nothing about them is written to the event
  file.

**Zero setup.** `provider: auto` resolves to `self` when neither s1 nor Haiku is
available, the sink is the local file, and the types are built in. A fresh
consumer gets a working judge and full events with no MCP, no key and no
collector.

### 5. Mechanism boundary ([#2121](https://github.com/vig-os/devkit/issues/2121), [#2122](https://github.com/vig-os/devkit/issues/2122))

| Generic devkit mechanism (`vig_utils.harness`, `justfile.harness`) | Repo-local (consumer) |
|---|---|
| The config loader and schemas, and `harness check` (validate all config plus the cross-file invariants) | `harness.yaml` values, `ownership.yaml`, `milestones.yaml` |
| Tracking: the item model, `validate`, `render [--check]` for the ROADMAP/MATRIX/brief/NOW views, the ADR index and governing-ADR blocks, and optional `sync` to GitHub issues (`tracking.sync_issues`) | The tracking items, `now.yaml`, the findings log |
| refcheck R1–R10 | The ADRs, the product config file that R8 checks |
| prcheck: `Implements:`/`Cross-scope:` scope from ADR `Scope`/`Areas` plus `ownership.yaml`, edge-case filing rules, batch and open-PR caps | `operating-model.md` (the procedure) |
| `ci-local`, `land`, the `deliver` dispatcher, events, judge | The deliver command, conformance tests over its own config |

**Parameterisation.** Every rule reads its inputs from config. A rule whose
inputs are not configured prints `R5: not configured` and is skipped; it never
silently passes.

| Rule | Checks | Inputs |
|---|---|---|
| R1 | Every `[[key]]` resolves to a key or alias | `tracking.dir` |
| R2 | Relative links and anchors resolve | `refcheck.markdown` include and exclude globs |
| R3 | Tracking `source` paths exist | `refcheck.source_roots` |
| R4 | ADR names, numbers, status, index row | `adr.*` |
| R5 | The probe index lists every probe | `refcheck.probe_index` (optional) |
| R6 | Keys on the base never disappear | the base ref |
| R7 | Context layout (§7) | `context.*` |
| R8 | Config refs resolve, shown defaults equal the file | `refcheck.config.{file, ref_prefix}`; frozen ADR bodies skipped |
| R9 | Every ADR has `Scope` and `Areas` | `adr.*` |
| R10 | Accepted ADRs are frozen against the base: only header lines, supersession notes and appended amendment sections may change | `adr.amendment_heading` |

Two rules of the reference consumer carry over as **invariants**:

- a PR is judged by the rules of its **base**, never by config it changes
  itself;
- a guard that cannot read its inputs (a bad base, an unreadable diff, `gh`
  missing for the open-PR cap) **fails closed**.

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

**`land <pr>`:**

1. Reads `DEVKIT_WORKFLOW` from `.vig-os` at run time, so there is no
   scaffold-time render and the branch literal lives in tested Python. Under
   `trunk` it lands only PRs whose base is `main`. Under `gitflow` it lands only
   topic PRs whose base is `dev`.
2. Refuses every other base (`base_refused`). Under gitflow that covers
   `release/*` into `main` and the hotfix lane: they stay on the release train
   and its human approval ([RELEASE_CYCLE.md](../RELEASE_CYCLE.md)). `land`
   never bypasses that train.
3. Checks every `gate.contexts` status at the exact head SHA, running
   `ci-local` first when the local context is listed.
4. Re-reads the head; if it moved, refuses with `head_moved`.
5. Merges with `gh pr merge --match-head-commit <sha> --<gate.merge_method>`.
6. Runs `deliver <merge sha>`.

A red delivery never undoes a merge. Under gitflow, `deliver` builds the `dev`
integration head. Release artifacts remain the release train's.

**Deliver hook contract:**

- `deliver.command` is invoked as `<command> <sha>`, with `HARNESS_PR` and
  `HARNESS_DELIVER_REPORT` (a path) in the environment.
- Exit 0 is green, 1 is red (an unexpected artifact diff), and anything else is
  an error.
- The command may write a JSON object of **numeric** fields to the report path.
  The fields are validated and merged into the `harness.deliver` event.
- `deliver.settings` is passed to the command as JSON, uninterpreted.
- With `command: null`, the recipe prints that no hook is configured and emits
  `outcome: skipped`. It is visible, not silent.

**Hooks and hosted CI.** The gate invokes the guards directly, so it never
depends on hook wiring. The `harness-check` hook entry is added in #2121 to both
hook surfaces (the scaffolded config and `nix/hooks.nix`), in lockstep. Hosted CI
runs the guards through the preserved `ci-extension.yml` seam; `ci.yml` stays
atomic, as the feature-group v1 scope already states.

### 6. Skills ([#2123](https://github.com/vig-os/devkit/issues/2123))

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
- holds only the mechanics: the recipe to run, the judge type to call, the
  event to expect.

The skill names pass `check-skill-names`.

#### Owner decision (2026-12-06): the 33 issue-workflow skills retire with harness

The 33 skills retire in the release that ships `harness`, and **no legacy
flag** replaces them. A consumer that wants the old set pins the last devkit
release that ships it. This decision supersedes the owner's earlier "keep the
33, flag later" answer.

**Which skills retire:** every directory in `.claude/skills/` and its scaffold
mirror:

- `issue_*`, `pr_*`, `worktree_*`, `inception_*`, `code_*`, `ci_*`, `design_*`;
- `git_commit` and `solve-and-pr`;
- the rule skills `branch-naming`, `tdd` and `subagent-delegation`.

**Semver impact.** This is a **breaking change** for every consumer that still
receives the 33, which is every consumer that does not list `skills` and
`worktree` in `DEVKIT_FEATURES_DISABLED`. Under
[RELEASE_CYCLE.md § Version Numbering](../RELEASE_CYCLE.md#version-numbering)
("MAJOR: breaking changes"), the release that ships harness is therefore a
**major** (the next one being 2.0.0). It carries a migration note.

- If a release ships before harness does, its CHANGELOG gets a
  `### Deprecated` entry that announces the retirement.
- If no release ships before harness, the Removed entry and the migration note
  stand alone.

**What a consumer's upgrade does:**

- The 33 paths enter `retired_paths()` at the major, so the upgrade prunes
  them. They are managed files, so nothing the consumer was promised to keep is
  lost.
- `skills` and `worktree` **stay valid group names, as tombstones** (a no-op
  plus a notice). Removing the names would make every manifest that lists them,
  including both reference consumers', abort the scaffold, because unknown names
  abort.
- The `skills` group has no content left, so `harness_*` is owned only by the
  `harness` group.

**What retirement touches in devkit itself**, all in #2123:

- the 33 directories in `.claude/skills/` (the sync source) and in
  `assets/workspace/.claude/skills/`. The sync source then holds the
  `harness_*` set.
- the `CLAUDE.md` command table, which becomes the `harness_*` list.
- the always-apply references to `branch-naming`, `tdd` and
  `subagent-delegation` in `CLAUDE.md`. The rules they name move inline into
  devkit's `CLAUDE.md` (they are short) and into the consumer-side
  `harness_implementer` skill and the operating-model seed, so no reference
  dangles. The same applies to the `RELEASE_CYCLE.md` link to the branch-naming
  skill.
- `docs/SKILL_PIPELINE.md`, its template and `load_skills` in `docs/generate.py`.
- the `scripts/manifest.toml` skill transforms.
- `render_workflow_model`'s edit of the branch-naming skill, which is deleted
  together with the skill.
- `.devcontainer/justfile.worktree`, `worktree-start`, `agent-models.toml` and
  `worktrees.json`.
- the drift, scaffold-lint and workflow-model tests that pin these files.

Whether devkit's own repo adopts the full harness (its tracking, gates and so
on) is out of scope here and is a follow-up for the owner.

**Draft CHANGELOG entry (`### Removed`, in the harness release):**

> - **Issue-workflow agent skills retired**
>   ([#2123](https://github.com/vig-os/devkit/issues/2123))
>   - The 33 `.claude/skills` (`issue_*`, `pr_*`, `worktree_*`, …) are no
>     longer scaffolded and are pruned on upgrade;
>     `DEVKIT_FEATURES_DISABLED=skills,worktree` stays valid as a no-op.
>     Enable `harness` for the role and pass skills, or pin the last 1.x
>     devkit to keep the old set.

**Draft MIGRATION note** (in that release's section):

> The issue-workflow skills are gone, and your upgrade prunes them. If you used
> them, either adopt `harness` (see "Adopting the harness") or pin
> `DEVKIT_VERSION` to the last 1.x release. You can leave `skills` and
> `worktree` in `DEVKIT_FEATURES_DISABLED`; they are harmless there.

### 7. Context layout ([#2124](https://github.com/vig-os/devkit/issues/2124))

Folders plus `AGENTS.md` files give each agent focused context behind a stable,
cached prefix. The layout is harness mechanism, configured under `context.*`.

**No conflict with devkit's managed files.** devkit scaffolds no `AGENTS.md` or
`CLAUDE.md` today: devkit's own root `CLAUDE.md` is not in `scripts/manifest.toml`,
and the template "has no CLAUDE.md". The harness seeds are therefore the only
writer.

- They are **seeded and preserved-class**: written when absent, never
  overwritten, never pruned.
- The only automated writer afterwards is `harness render`, and it touches only
  its marked generated blocks.
- The root `AGENTS.md` stays the owner's file.

**What is scaffolded:**

- **Root `AGENTS.md`** template: stable and short. It holds a folder map, the
  always-rules and the principles. It has no volatile state and no generated
  block.
- **Per-folder `AGENTS.md`** template: the folder's rules plus one generated
  "governing ADRs" block, derived from the ADR `Scope` lines.
- **A `CLAUDE.md` shim** next to each, whose only content is `@AGENTS.md`.
- **`docs/NOW.md`**: the generated volatile state, read on demand and **never
  imported**.

The template seeds the root and `docs/` files. Folders get theirs when they
first appear: `harness render` reports a missing folder file as an R7 failure
with the exact template to copy. It never writes one itself, because that file
would change the prefix.

**Which files are auto-loaded:** the root `AGENTS.md` and `CLAUDE.md`, plus
every `AGENTS.md` and `CLAUDE.md` in each **context directory**. The context
directories are the union of:

- every directory that an ownership area or an ADR `Scope` glob roots at;
- `context.extra_dirs`.

Prefix files are the root pair plus `context.prefix_files`, for example a
shared skill list.

**Guards** extend R7, which already owns agent docs, so no new rule number is
needed. They are mutation-tested like the other guards (§8). R7 checks that:

1. every context directory has an `AGENTS.md` and its shim;
2. the root and nested files stay within their line budgets,
   `context.root_max_lines` and `context.nested_max_lines`;
3. generated blocks appear **only** in nested files;
4. no auto-loaded file imports (`@…`) or embeds a `context.volatile` file
   (NOW, briefs, ledgers);
5. when `context.path_max_bytes` is set, the total auto-loaded bytes along any
   root-to-directory path stays within it.

**Change discipline.** A PR that changes a prefix file flushes every agent's
cache, so prcheck requires a line starting with `context.approval_marker`
(default `Owner-approved-context:`) in the PR body.

- The marker is checked against the **base** rules, like every other prcheck
  rule.
- It is evidence that the owner approved the change, not a technical lock:
  merge permission still lives with branch protection.
- Nested files need no marker. The guidance below asks for their edits to be
  batched.

**Measurement.** `land` compares the auto-loaded set before and after each
merge to the trunk, and emits `context.prefix_changed` when any of those files
changed (§3). Cache hits and cache creation per lane come from Claude Code's
own OTel export, joined through `OTEL_RESOURCE_ATTRIBUTES`. The ledger outside
devkit correlates drops in the hit ratio with these events.

**Guidance doc.** A devkit `docs/HARNESS_CONTEXT.md`, linked from the
MIGRATION adoption section, covers:

- stability ordering: shared prefix → folder rules and ADRs → volatile tail
  read on demand;
- forks vs fresh agents: forks reuse the cache, fresh agents give independence;
- compaction only at landing boundaries;
- batching nested `AGENTS.md` edits.

### 8. Rollout, migration and acceptance

**Landing order** (one PR per row; rows in the same wave run in parallel):

| Wave | Issue | Delivers | Depends on |
|---|---|---|---|
| 0 | #2118 | This ADR, accepted | — |
| 1 | #2121 (part 1) | Config schemas, the loader, `harness check` | ADR |
| 2 | #2119 | Event schemas, the emitter, the resource and `OTEL_RESOURCE_ATTRIBUTES` merge, the no-free-string test | wave 1 |
| 2 | #2121 (part 2) | Tracking, refcheck and prcheck ported, with the test port below | wave 1 |
| 3 | #2120 | Judgment types, `judge prepare/record/run/verdict` | #2119 |
| 3 | #2122 | The group registry and `DEVKIT_FEATURES_ENABLED`, `justfile.harness`, seeds, `ci-local`/`land`/`deliver` | #2119, #2121 |
| 4 | #2124 | Context seeds, the R7 layout guards, the prcheck approval marker, `context.prefix_changed`, `docs/HARNESS_CONTEXT.md` | #2119, #2121, #2122 (seeds go through its group paths) |
| 4 | #2123 | `harness_*` skills, retirement of the 33 (§6), the MIGRATION "Adopting the harness" section and the 2.0.0 note, the key-table row | #2122; in the same wave as #2124, landing order free |

Waves 1–4 ship in a single major release, because #2123 removes the 33 and
harness must not ship without its skills. The skill drafts for #2123 can be
written from wave 1 onwards, because they reference only the CLI surface this
ADR fixes.

**Test port (mutation-sensitive).** The reference consumer's roughly 100 guard
cases each record a confirmed bypass or false positive. They split into two
groups:

- **Mechanism cases** (scope, escapes, planning and filing PRs, caps, R8/R10
  freezing, fail-closed, and the context guards and approval marker of §7) are
  ported to `packages/vig-utils/tests/harness/`
  against **synthetic fixture config** in a temp git repo. Each case keeps its
  "which bypass this kills" docstring.
- **Conformance cases** run against the consumer's real config ("every ADR area
  is in the vocabulary", "ownership never repeats an ADR scope", "every filed
  edge item passes triage"). They become `harness check` invariants, so every
  consumer runs them in its gate and none is lost.

Mutation testing over the guard modules (prcheck, refcheck, tracking validate)
runs as a CI job on changes under `vig_utils/harness/`. It is too expensive for
a per-commit hook. #2121 records the baseline kill rate, which acts as a floor
that only moves up. A surviving mutant is a missing case, so it is fixed with a
test, never accepted by lowering the floor.

**Migrating a consumer from its own copy** happens in one adoption PR per
consumer:

1. **Map the config:**
   - the milestone constant goes to `milestones.yaml`;
   - the repo-slug constant is deleted (`DEVKIT_REPO`);
   - the agent-dir list, the doc caps, the ADR paths and the R8 config file go
     to `harness.yaml: refcheck`/`adr`;
   - `max_new_edge_cases_per_pr` moves to `batch`;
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

The first reference consumer switches in the **same release train** that ships
the feature, so the fork never outlives the release. The second follows next.

**Acceptance:** both reference consumers run the devkit `harness`, with only
their own repo config differing, and no copy of tracking, refcheck or the gate
recipes remains in either repo.

**Absorbing churn.** Harness v1 is still moving (1.0 → 1.3 in its first day).
The design absorbs this in four ways:

- **numbers and procedures** live in the consumer's config and operating model,
  so a tuned value or a new pass is a consumer harness bump with zero devkit
  change;
- **new rules** ship disabled by default and are enabled by config, so a devkit
  upgrade never newly fails a consumer;
- **the contract is versioned**, separately from both devkit and the consumer's
  harness version;
- **skills hold mechanics only** and defer to the operating model, so a
  procedure change never forces a skill change.

What is frozen is only what both consumers already share. Anything a single
consumer needs waits for the rule of three.

## Consequences

- The harness release is a **major**. Consumers still on the 33 skills either
  adopt `harness` or pin 1.x (§6).
- A consumer's process now **depends on devkit's release cadence**. The escape
  hatches are `x-*` config and preserved `justfile.project` wrappers. A
  mechanism fix reaches consumers through the normal adoption PRs.
- devkit gains its first scaffold group that is **off** by default. The registry
  default makes the next such group a single row.
- `vig_utils` gains a `harness` subpackage that has no new runtime dependency:
  PyYAML and jsonschema are already present.
- Known limits: `ci-local` needs a flake (direnv or both mode); OTLP push is
  not built; the item vocabulary is fixed in contract 1; the judge's s1 path
  exists only in agent sessions.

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
train).
