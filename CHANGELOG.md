# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Unreleased

### Added

### Changed

### Deprecated

### Removed

### Fixed

### Security

## [2.0.0] - TBD

### Added

- **harness: the role and pass skills** ([#2123](https://github.com/vig-os/devkit/issues/2123))
  - Enabling `harness` scaffolds `.claude/skills/harness_*`: the roles `harness_architect`, `harness_lead` and `harness_implementer`, and the passes `harness_triage`, `harness_consolidate`, `harness_demo-review`, `harness_premortem`, `harness_postmortem` and `harness_tuning`, plus a shared reference on calling the fast judge
  - Each skill defers to the repo's `docs/process/operating-model.md`, cites numbers as `harness.yaml: <key>`, and holds only the mechanics: the recipe, the judgment type and the event to expect
  - The `skills` group no longer enumerates `harness_*`, so disabling `skills` keeps the harness skills; clearing `harness` from `DEVKIT_FEATURES_ENABLED` prunes a skill directory only when its `SKILL.md` carries the managed banner right after its front matter

- **harness: context measurement, the governing-ADRs block and the context guide** ([#2124](https://github.com/vig-os/devkit/issues/2124))
  - New `harness context diff <before> <after>` compares the measured set (the auto-loaded `AGENTS.md`/`CLAUDE.md` files plus `context.prefix_files`, from each side's config) and records one `context.prefix_changed` event when any of its files changed, with the PR and whether its body carries the approval marker
  - Enabling `harness` now also scaffolds the managed `.github/workflows/harness-context.yml`: on every push to the trunk of `DEVKIT_WORKFLOW` it runs the diff for the merged PR and uploads the events as the `harness-events` artifact
  - `harness render` keeps the governing-ADRs block (`<!-- harness:governing-adrs:begin -->` … `end -->`) of each per-folder `AGENTS.md` current from the ADR `Scope` lines, and `render --check` reports a stale one
  - New `docs/HARNESS_CONTEXT.md`: stability ordering, approving and batching context edits, forks versus fresh agents, compaction, converting a root `CLAUDE.md`, and when to list R7

- **harness: context seeds and prcheck `context_marker`** ([#2124](https://github.com/vig-os/devkit/issues/2124))
  - Enabling `harness` now also seeds the root `AGENTS.md`, a root `CLAUDE.md` holding only `@AGENTS.md`, and `docs/NOW.md`; like the other seeds they are written once when absent, so an existing root `CLAUDE.md` is never overwritten, and disabling the group never prunes them
  - `harness prcheck` runs `context_marker` when listed: a PR that changes the root `AGENTS.md` or `CLAUDE.md` or a `context.prefix_files` path needs a body line starting with `context.approval_marker` (default `Owner-approved-context:`), both read from the base; renames count by both paths, and `context.prefix_files` entries must be normalised paths (`./x` or `x/` is rejected)
  - R7 compares resolved import and embed paths against `context.volatile` case-insensitively, so `@docs/now.md` fails like `@docs/NOW.md`
  - The seeded `refcheck.rules` comment now says why R5, R7 and R8 are unlisted

- **harness: refcheck R7, the context layout guards** ([#2124](https://github.com/vig-os/devkit/issues/2124))
  - `harness refcheck` now runs R7 when it is listed in `refcheck.rules`: the root and every context directory (where a live ADR `Scope` glob, an `ownership.yaml` `area_paths` glob or `context.extra_dirs` roots) must hold an `AGENTS.md` and a `CLAUDE.md` whose first non-blank line is `@AGENTS.md`
  - The pair, with the files it imports, stays within `context.root_max_lines` at the root and `context.nested_max_lines` elsewhere; generated blocks (`<!-- harness:<name>:begin -->` … `end -->`) appear only in nested files and pair up there; no auto-loaded file imports (`@path`, followed through imported files) or embeds (`![..](path)`) a `context.volatile` file or a symlink; and with `context.path_max_bytes` set, the loaded bytes along each root-to-directory path, imports included, stay within it
  - New `harness context template <dir>` prints an `AGENTS.md` template for a context directory, the command R7 names when one is missing
- **Default-off scaffold feature groups and `DEVKIT_FEATURES_ENABLED`** ([#2122](https://github.com/vig-os/devkit/issues/2122))
  - The scaffold feature groups now form one registry with a default per group: the nine existing groups are default-on (opt out with `DEVKIT_FEATURES_DISABLED`, unchanged), and the new `.vig-os` key `DEVKIT_FEATURES_ENABLED` opts in to default-off groups
  - `harness` is registered as the first default-off group; what enabling it scaffolds is described in the harness seeds entry below
  - A default-on group in `DEVKIT_FEATURES_ENABLED`, a default-off group in `DEVKIT_FEATURES_DISABLED`, a group in both keys, or an unknown name aborts the scaffold with a message naming the right key
  - `DEVKIT_FEATURES_ENABLED` round-trips on `--force` and `--preview` names the enabled set; with neither key set the scaffold is unchanged
- **harness: seeds, `justfile.harness` and the `.harness/` ignore line** ([#2122](https://github.com/vig-os/devkit/issues/2122))
  - Enabling `harness` (`DEVKIT_FEATURES_ENABLED=harness`) scaffolds the managed `justfile.harness` with `just harness-check [base]` (config, tracking validate, `render --check`, refcheck) and `just roadmap` (render)
  - It also seeds `docs/process/harness.yaml` (the ADR-harness §2 defaults), `docs/process/ownership.yaml`, `docs/process/operating-model.md`, `docs/tracking/milestones.yaml` and `docs/tracking/now.yaml` (its `updated` date stamped with the scaffold date); they are written once, never overwritten and never pruned, and the seeds pass `harness check`
  - Every consumer, enabled or not, gets two unconditional lines: `import? 'justfile.harness'` in the managed root `justfile` and `.harness/` in the managed `.gitignore`
  - Disabling `harness` prunes only `justfile.harness`; a file at a harness path that devkit never wrote (no devkit banner) is neither pruned nor reported
- **harness: `land`** ([#2122](https://github.com/vig-os/devkit/issues/2122))
  - `harness land <pr>` (`just land <pr>`) merges a topic PR (`land.head_types`, default `feature`, `bugfix`, `chore`) into the trunk of `DEVKIT_WORKFLOW` (`dev` under gitflow, `main` under trunk) with `gh pr merge --match-head-commit <sha>` and `gate.merge_method`, once every `gate.contexts` context passed at that exact head; a listed `gate.local_context` runs `ci-local` first, then it runs `harness deliver <merge sha>`
  - It refuses (exit 2) any other base, any other head type, release-train PRs (`release/*`, `chore/sync-main-to-dev-*`) and fork PRs; a red or incomplete gate, a moved head and a failed merge exit 1, and a gate still pending is reported as still running (re-run `land` when it settles) rather than red; a red delivery exits 1 and never undoes the merge
  - Each run records a `harness.land` event; event schema 1 gains the `error` outcome (a failed merge) and the `fork` refusal
- **harness: `deliver`, and the `ci-local` trust boundary** ([#2122](https://github.com/vig-os/devkit/issues/2122))
  - `harness deliver <sha>` (`just deliver <sha>`) runs `deliver.command <sha>`, read at that commit, in a clean checkout of that commit, with `HARNESS_DELIVER_REPORT`, `HARNESS_PR` (with `--pr`) and `deliver.settings` as JSON on standard input; exit 0 is green, 1 red, anything else an error, and a missing hook is a visible `skipped`
  - The hook's numeric report fields (at most 32, int64 or finite numbers, 64 KiB) go into the `harness.deliver` event; an invalid report is dropped with a warning, the outcome stands and the event is still recorded
  - `ci-local` now refuses a fork PR (exit 2), rejects a `gh pr view` answer that is not the expected JSON, and fails before posting any status when `DEVKIT_REPO` is unset at the base
  - `ci-local` documents its trust boundary: it runs the PR head's code with your credentials, so run it only on PRs you would run anyway
- **harness: `ci-local`, the local gate** ([#2122](https://github.com/vig-os/devkit/issues/2122))
  - `harness ci-local <pr>` (`just ci-local <pr>`) resolves the PR's head SHA, reads the gate at the PR's base, posts `gate.local_context` as a pending commit status, runs each `gate.steps` step as `just <step>` in the dev shell of a clean detached worktree at that SHA, then posts success or failure and removes the worktree
  - Steps run in order and the gate stops at the first that does not pass: exit 1 is `fail`, any other non-zero exit or a dev shell that cannot start is `error`; the command exits 0 on pass, 1 on fail or error, and 2 when it refuses (`DEVKIT_MODE` `devcontainer` or `bare`, which have no flake)
  - Every step gets `HARNESS_PR`, `HARNESS_BASE` (`origin/<base>`) and `HARNESS_HEAD_SHA`; `just harness-check` now defaults its base to `HARNESS_BASE`, and the new `just prcheck [base] [pr]` runs `harness prcheck` on the PR's body and fails closed without a base or PR number
  - A run over `batch.gate_target_minutes` prints a notice and never fails; each run records a `harness.ci_local` event with the per-step outcomes and durations
- **harness: config loader and `harness check`** ([#2121](https://github.com/vig-os/devkit/issues/2121))
  - New `harness` command in `vig-utils`; `harness check [--root PATH] [--ref REF]` reads the harness config from the working tree or a git ref, validates it against config contract 1 and fails closed (exit 1) on any error
  - Runs the conformance invariants "every ADR area is in the vocabulary" and "ownership never repeats an ADR scope"
- **harness: event schemas** ([#2119](https://github.com/vig-os/devkit/issues/2119))
  - `vig_utils.harness` ships event schema 1 (`events.v1.schema.json`): one OTLP/JSON Lines log record per line, with a closed, typed attribute set for each of the nine event types (`harness.prcheck`, `harness.refcheck`, `harness.ci_local`, `harness.land`, `harness.deliver`, `harness.triage`, `harness.judge`, `harness.judge.verdict`, `context.prefix_changed`)
  - `vig_utils.harness.events.validate` decodes a line and rejects unknown attributes, `null`, repeated keys and any string without an enum or a bounded pattern; a schema walk test fails on any free string
- **harness: tracking items and `harness validate`** ([#2121](https://github.com/vig-os/devkit/issues/2121))
  - `harness validate [--root PATH] [--ref REF]` loads the tracking items of `tracking.dir` and checks them against config contract 1: unique keys and aliases, vocabulary names, milestones, areas, source roots, `depends_on` cycles, edge-only fields and the now source's references
  - `harness check` adds the invariant "every filed edge item passes triage": an edge item names a concern and is not filed below its `triage.floor`
  - Severities order by urgency, with `derived` between `backlog` and `next`; `triage.urgency` must keep the reserved urgencies in order
  - Config files read YAML 1.2 booleans, so the now source's `waiting: [{key: x, on: owner}]` reads `on` as a string
- **harness: generated tracking views and `harness render`** ([#2121](https://github.com/vig-os/devkit/issues/2121))
  - `harness render [--root PATH] [--check]` writes the roadmap tables (spliced between generated-block markers), the verification matrix, one brief per open milestone and the NOW page; `--check` writes nothing and fails on drift
  - Render never overwrites a matrix without its generated line, plans everything before writing, and reports unreadable views and write failures as errors
  - `harness check` adds the rule that the `tracking.views` paths are distinct and never a harness config file or under `docs/process/`
- **harness: OTLP/JSON Lines event emitter** ([#2119](https://github.com/vig-os/devkit/issues/2119))
  - `vig_utils.harness.emit.emit` appends one validated OTLP/JSON `LogsData` line per event to `.harness/events.jsonl` at the repository root, for a Collector's `otlpjsonfile` receiver to ship; there is no network export and the file never rotates
  - Concurrent harness processes append under an exclusive `flock` on `.harness/`, with short writes retried and a failed or interrupted write truncated back, so concurrent records never interleave (local filesystems only); a fragment left by a killed process gets its own line, so the next record is never glued to it
  - `role` and `lane` are read from `OTEL_RESOURCE_ATTRIBUTES` (parsed per the OTel spec; a malformed value is discarded) and checked against their closed sets; anything unset or unlisted is recorded as `unknown` with a warning naming the key, and the harness-computed resource values always win
  - A record that cannot be written only warns, including when `.harness/` or `events.jsonl` is a symlink, which is refused: telemetry never changes a guard's verdict
  - Event schema 1 now rejects a float `severityNumber`, bounds the version prerelease and build segments, and gives `round`/`samples` their own `positive` definition
- **harness: computed resource stamp and the Collector round trip** ([#2119](https://github.com/vig-os/devkit/issues/2119))
  - `Stamp.from_config(source)` computes the resource values from the working tree or a git ref: `repo` and `devkit.version` from `.vig-os` (`DEVKIT_REPO`, `DEVKIT_VERSION`), the harness version and contract from `harness.yaml`, and `harness.files_hash` as a sha256 over the files `harness_files` matches; a missing or malformed value, or a glob that matches no file, fails closed
  - devkit's own dev shell ships `otelcol-contrib` (OpenTelemetry Collector contrib 0.151.0, pinned through `flake.lock`); consumer shells and the image do not
  - A `collector`-marked conformance test runs every event type through the Collector's `otlpjsonfile` receiver and checks that every record comes out unchanged, including past garbage and torn lines; CI runs it with `HARNESS_COLLECTOR_REQUIRED=1`, so it never skips there
  - The emitter opens `events.jsonl` relative to the locked `.harness/` directory, and a failed rollback no longer replaces the original exception
- **harness: judgment types and `harness judge prepare`** ([#2120](https://github.com/vig-os/devkit/issues/2120))
  - `vig_utils.harness` ships the six fast-judge judgment types of contract 1 as data (`judgments/<type>.json`), each validated by the meta-schema `judgment.v1.schema.json`; `triage.concern_urgency` derives its labels and high-stakes labels from the `triage` config
  - `harness judge prepare <type> --input NAME=VALUE|NAME=@FILE` checks the inputs against the type (an `@FILE` is a regular file, sized before it is read; `@@text` passes a literal `@text`), prints a UUIDv4 `call_id`, the rendered prompt and the labels, and stores the call's type (never its inputs) under `.harness/judge/`
  - A `judge.types` override that names no judgment type is a config error
- **harness: `harness refcheck` with rules R1–R5** ([#2121](https://github.com/vig-os/devkit/issues/2121))
  - `harness refcheck [--root PATH] [--base REF]` runs each rule listed in `refcheck.rules`, prints `Rn: disabled` for the others and fails (exit 1) on a listed rule this devkit does not implement yet
  - R1 `[[key]]` references resolve to an item key or alias; R2 relative links and their heading anchors resolve; R3 item sources and `test` verify refs exist; R4 ADR file names, unique numbers, status values and one index row per ADR; R5 the probe index lists exactly the files matching the probe glob
  - With `--base`, the rules and their inputs are read at that ref and the working tree's files are judged by them; a bad base or an unreadable file fails closed. The checked files are those git tracks or would track, so file names with spaces or Unicode and renames are seen as they are
  - Markdown is parsed as CommonMark (new `vig-utils` dependency `markdown-it-py`): references and links are read from rendered prose only, never from code or raw HTML, and a code fence or HTML block (`<!--`, `<pre>`, `<script>`, …) that is never closed fails R1 and R2 instead of hiding the rest of the file
  - The `tracking.views` path rule also refuses a `*.yaml` view under `tracking.dir`, a view file matching `harness_files`, and a briefs directory inside a file view
- **harness: `harness judge record` and `verdict`** ([#2120](https://github.com/vig-os/devkit/issues/2120))
  - `harness judge record` validates the provider's answer against the prepared call's type, computes the confidence (s1's probability, or the haiku majority share over `judge.haiku_samples` samples; none for `self`), applies the owner-only, high-stakes and low-confidence escalation and emits `harness.judge`; a caller can never pass a confidence
  - Model names are lowercased before they are recorded (`Clef` becomes `clef`); a call is recorded once, only after `prepare`, and a provider other than a pinned `judge.provider` is refused
  - `harness judge verdict <call_id> right|wrong|unsure` emits `harness.judge.verdict` for a recorded call
  - A torn, unparsable, wrongly shaped or non-regular call-state file under `.harness/judge/` fails `record` and `verdict` closed (exit 1)
  - `harness judge prepare` reads an `@FILE` input through one open handle, for at most 4 bytes per allowed character plus one, so a file that grows after it was opened is still refused unread; the call state is written whole before it is fsynced
- **harness: refcheck rules R6, R9 and R10** ([#2121](https://github.com/vig-os/devkit/issues/2121))
  - R6: no item key or alias on the `--base` ref disappears; R9: every ADR has a `Scope` line (`—` or backticked globs) and an `Areas` line
  - R10: an ADR accepted on the base may change only in its header lines, by one `> Superseded by ADR-NNNN` note under its title (with `Status: superseded by NNNN`) and by sections appended under `adr.amendment_heading`; any other changed line fails with its line number, and so do deleting, renaming or un-accepting it
  - R6 and R10 need `--base`, and fail closed without it or when git cannot produce the diff; the diff is read NUL-separated, so renames and names with spaces or Unicode are reported as they are
  - R10: `Status: superseded by N` needs the note naming N added in the same change and ADR N at the head, and N is never the ADR's own number; only the `Status`, `Scope` and `Areas` header lines may change; an amendment heading must be `adr.amendment_heading` exactly or followed by `:` or whitespace
- **harness: `harness judge run` and the Haiku API path** ([#2120](https://github.com/vig-os/devkit/issues/2120))
  - `harness judge run <type> --input …` prepares the call, asks the Anthropic Messages API `judge.haiku_samples` independent times and records the samples as a `haiku` call, so the confidence and escalation are `record`'s; it prints the decision with its `call_id`
  - `auto` resolves to `haiku` when `ANTHROPIC_API_KEY` and `judge.model` are set, else to `self`, which prints the request and exits 3 for the calling agent to judge; a `haiku` pin without them, an `s1` pin, or a `judge.model` the event cannot carry is a config error
  - A timeout, network error, non-2xx status or a reply that is not a label stops the sampling with no retry: under `auto` the request is handed back (exit 3), under a `haiku` pin it is an error; nothing is decided or emitted. The key is read from the environment only, sent only over verified TLS, and never printed or stored; a key with whitespace, control or non-ASCII characters is a config error that never quotes it
- **harness: refcheck rule R8 and the `harness.refcheck` event** ([#2121](https://github.com/vig-os/devkit/issues/2121))
  - R8: every inline code span `<refcheck.settings.ref_prefix><dotted.key>` resolves to a key of the TOML settings file, and a shown default ``(default `VALUE`)`` right after it (a line break before it reads as one space) equals the file's value, type included; an unparsable or malformed default, or other text starting `(default`, fails. The bodies of accepted ADRs are skipped, their header lines are not
  - `refcheck.settings.file` must be a `.toml` file
  - Every `harness refcheck` run appends one `harness.refcheck` event (outcome, failures per rule, enabled rules, files checked, duration) to `.harness/events.jsonl`, stamped from the same source as the config; `outcome` is `error` when the config or a rule's inputs cannot be read. A failed record is a warning and never changes the verdict
- **harness: the `harness prcheck` PR body parser** ([#2121](https://github.com/vig-os/devkit/issues/2121))
  - `vig_utils.harness.prbody` parses a PR body as CommonMark (the parser refcheck uses) and reads declarations only from plain prose lines: paragraphs at top level or in `-`/`*` bullet items, outside blockquotes, holding only text. Nothing in a comment or other raw HTML, a code span, a fenced or indented code block, a heading, an ordered or `+` list, or a blockquote (lazy continuation lines included) is ever a declaration
  - `Implements:` lines hold only `[[key]]` references separated by commas or whitespace (any other text or no key is an error; lines merge and a key counts once); `Cross-scope: [[key]] <reason>` and `Cross-scope: <adr.ref_prefix>NNNN <reason>` are escapes
  - Implements-like text anywhere in the raw body (`implements\W{0,4}:`, any case, after NFKC, removal of Unicode format characters and mapping of Cyrillic and Greek look-alike letters) is reported separately, so hidden and look-alike forms revoke the planning-PR exemption
  - `vig_utils.harness.markdown.prose_lines` exposes those prose lines with their source line numbers
- **harness: `harness prcheck` with the `scope` rule** ([#2121](https://github.com/vig-os/devkit/issues/2121))
  - `harness prcheck --base REF --body-file FILE [--head REF] [--pr N]` judges the diff from the merge base of base and head to head by the config, ownership, ADRs and items read at the base; listed rules not shipped yet (`edge_items`, `size_cap`, `open_pr_cap`, `context_marker`) fail with `listed but not implemented yet`
  - `scope`: `Implements:` keys must be open items on the base; every changed path (both paths of a rename) must be owned by an implemented item's areas (live ADR `Scope` globs, whole-module paired tests, `area_paths`), `always_allowed`, `shared`, a valid `Cross-scope:` escape (`[[key]]`, or `ADR-NNNN` spelled as its file name, with a reason) or a repro test the PR files. A PR changing only `always_allowed` paths with no Implements-like text is a planning PR
  - Implements-like text confers no scope on its own, and an `Implements:` line that carries markup (a link from a `[key]: url` definition, code, HTML, emphasis) is an error; the loose detector now decodes HTML entities first (`Impl&#101;ments:`)
  - Every run appends one `harness.prcheck` event, stamped from the base; a bad ref, an unreadable diff, body or item file fails closed
- **harness: prcheck rules `edge_items`, `size_cap` and `open_pr_cap`** ([#2121](https://github.com/vig-os/devkit/issues/2121))
  - `edge_items`: every edge item names a concern, `found_in` and a repro test matching `prcheck.repro_globs` that, while the item is open, carries a `prcheck.repro_markers` marker citing `[[key]]` on one line; the triage floor holds; at most `batch.edge_items_max_per_pr` new edge items, counted by item (aliases and renames never count, reclassifying an item as an edge kind does); a PR implementing an edge item touches no `surface` path
  - `size_cap` counts added and deleted lines outside `batch.uncounted`, the generated views and the roadmap's generated block, at most `batch.pr_max_changed_lines`; a file git calls binary is counted from its text diff, never as zero lines; the `harness.prcheck` event records `counted_lines`
  - A repro test the PR files is a new file: a new edge item cannot name an existing test of another area as its repro to edit it
  - `open_pr_cap` counts open implementation PRs through `gh` against `batch.open_prs_max` and fails closed without it; planning PRs and owner PRs (`prcheck.owners`, read at the base, never written to an event) are not held, and another PR's hidden Implements-like text counts it
  - A `harness prcheck` or `harness refcheck` run that errors still records the base config's `events.lanes`, never lane `unknown` by default; malformed `git diff --numstat` output fails closed

- **harness: mutation testing of the guard modules** ([#2121](https://github.com/vig-os/devkit/issues/2121))
  - New CI jobs `Harness Mutation` and `Harness Mutation Floor`: mutmut 3.10 mutates `prbody`, `prcheck`, `refcheck`, `tracking` and the R7 guards in `context` and runs the guard tests covering each mutant, split over five parallel shards, on pull requests that change the harness package, its tests or the jobs' config (ADR-harness §8)
  - `scripts/harness_mutation.py` holds the kill rate to the floor in `packages/vig-utils/tests/harness/mutation-floor.json`, recorded at the 92.84% baseline; the floor only moves up, and a surviving mutant is killed with a test, never by lowering it
  - `harness prcheck`: `gh pr list` times out after 60 s and fails closed, and a file renamed onto a generated view now counts its changed lines in `size_cap`
  - refcheck's surviving mutants are killed by new R4, R5, R8, R9, R10 and runner cases (54 of 72; the other 18 are equivalent), and the floor rises to 95.17%
  - prcheck's surviving mutants are killed by new scope, size_cap, edge_items, open_pr_cap and runner cases (37 of 45; the other 8 are equivalent), and the floor rises to 96.76%
  - the R7 context guards', tracking's and prbody's surviving mutants are killed by new cases (46 of 49; the other 3 are equivalent), and the floor rises to 98.75%; every remaining mutant is a documented equivalent
  - `prcheck.load_pr` loses its unused `root` parameter, whose mutant was an equivalent survivor, and the floor rises to 98.80%

### Changed

- **MIGRATION: adopting the harness and upgrading to 2.0.0** ([#2123](https://github.com/vig-os/devkit/issues/2123))
  - "Adopting the harness" gives the adoption order: enable the group, config contract 1, the first green check, the context layout with R7 listed last, the gate and land recipes with their trust boundary, and how to migrate from your own copy of the harness
  - "Upgrading to 2.0.0" says what 2.0.0 removes, that the prune keeps your files and why `DEVKIT_FEATURES_DISABLED=skills,worktree` stays until the adoption merges, how to cross the major, where `DEVKIT_AUTO_UPGRADE=false` goes, and that the release flow cannot publish a 1.x release once 2.0.0 exists
- **2.x releases are published without the GitHub "Latest" mark** ([#2135](https://github.com/vig-os/devkit/issues/2135))
  - `promote-release.yml` marks a release "Latest" only when its major is at or below the latest-major ceiling, currently 1. `releases/latest` stays on the newest 1.x, so `devkit-upgrade.yml` copies older than the major guard of 1.20.0 never propose 2.0.0 as a scheduled adoption PR.
  - Crossing to 2.x stays explicit: dispatch `devkit-upgrade.yml` with `version`, or run `install.sh --version`. See [MIGRATION.md](https://github.com/vig-os/devkit/blob/main/docs/MIGRATION.md#scheduled-upgrades-stay-within-your-major).
  - The ceiling is raised once the pre-guard copies are gone; the exit criterion is in [RELEASE_CYCLE.md](https://github.com/vig-os/devkit/blob/main/docs/RELEASE_CYCLE.md#github-latest-and-the-latest-major-ceiling).

### Removed

- **`resolve-branch` and `derive-branch-summary` retired with the worktree pipeline** ([#2191](https://github.com/vig-os/devkit/issues/2191))
  - The two `vig-utils` helper CLIs served only `just worktree-start`, and `derive-branch-summary` read the retired branch-naming skill and `.claude/agent-models.toml` by default; they are no longer installed in the image or the dev shell. **Breaking.**
  - No replacement CLI; `gh issue develop --list <issue> | head -1 | cut -f1` prints what `resolve-branch` printed
- **BREAKING: issue-workflow agent skills and the worktree pipeline retired** ([#2123](https://github.com/vig-os/devkit/issues/2123))
  - The 33 `.claude/skills` (`issue_*`, `pr_*`, `worktree_*`, `inception_*`, `code_*`, `ci_*`, `design_*`, `git_commit`, `solve-and-pr`, `branch-naming`, `tdd`, `subagent-delegation`), `just worktree-start` with `.devcontainer/justfile.worktree`, `.claude/agent-models.toml` and `.claude/worktrees.json` are no longer scaffolded, and an upgrade from a 1.x pin prunes them wherever devkit shipped them. Files in a group you had disabled (`skills`, `worktree`) are yours and are kept; in an active group only the files devkit shipped go, and a file you added in a retired skill dir stays with its dir; `.devcontainer/justfile.worktree` is pruned in the container modes only. **Breaking**, hence 2.0.0
  - `DEVKIT_FEATURES_DISABLED=skills,worktree` stays valid and prints a notice: keep it until the 2.0.0 adoption merges (it protects your same-named files), and from a 2.x pin it is a no-op you may drop
  - Enable `harness` for the role and pass skills, or pin the last 1.x devkit to keep the old set
  - devkit's own copies, its `justfile.worktree`, `docs/SKILL_PIPELINE.md` and its generator are removed; the branch-naming and TDD rules are inline in `CLAUDE.md`, and the seeded `docs/process/operating-model.md` carries them as defaults

### Fixed

- **The retired-group notice without a readable devkit pin** ([#2123](https://github.com/vig-os/devkit/issues/2123))
  - It no longer says `DEVKIT_FEATURES_DISABLED=skills,worktree` protects your files: without a readable pin nothing is pruned, so the key may be dropped
- **harness: config sources read the working tree and a git ref alike** ([#2121](https://github.com/vig-os/devkit/issues/2121))
  - An unreadable config file is a config error instead of a traceback
  - Git reads paths literally (`--literal-pathspecs`), so pathspec magic such as `:/x` is never interpreted at a ref
  - A symlink, as the file or a directory on its path, is refused on disk and at a git ref alike
  - An ADR header line with an empty value (`- Scope:`) no longer ends the header
- **harness: refcheck skips devkit-managed files and reads fence closers as CommonMark does** ([#2164](https://github.com/vig-os/devkit/issues/2164))
  - Every scaffold or upgrade writes `.vig-os.managed`, the sorted list of the files devkit manages in the repo (preserved seeds excluded); refcheck skips exactly those, so a scaffolded harness consumer passes with the default config
  - With `--base` the list is read at the base, like the config, so a change never exempts its own files
  - Without the list, as in devkit itself, refcheck checks every file and says so once
  - A fence closer indented 4 or more spaces no longer closes a fence, so an unclosed fence can no longer hide the rest of a file
- **`.vig-os.managed` no longer lists the smoke-test overlay, so a smoke deploy passes Scaffold Drift** ([#2197](https://github.com/vig-os/devkit/issues/2197))
  - The list comes from the template, mode, feature groups, workflow model and preserve/exclude rules only, so a fresh scaffold and an upgrade write the same list and Scaffold Drift's re-run reproduces it
  - A `--smoke-test` run listed the overlay's workflows (`direnv-smoke.yml`, `repository-dispatch.yml`), which the drift re-run (without `--smoke-test`) does not, so every smoke deploy failed Scaffold Drift
  - A repo's own file under a managed directory, such as its own workflow in `.github/workflows/`, is never listed
- **harness tests no longer fail when git repacks a fixture repo** ([#2181](https://github.com/vig-os/devkit/issues/2181))
  - From git 2.54 the default "geometric" auto-maintenance repacks once 2 loose objects land in `.git/objects/17/`, which a tiny repo can hit by chance; the tests that delete an object to make it unreadable then found no loose file and failed
  - The prcheck and refcheck fixture repos now turn off `maintenance.auto` and `gc.auto`, and the deletion helper fails with a clear message if the object is not loose
- **harness: prcheck rejects colliding `tracking.views` paths** ([#2179](https://github.com/vig-os/devkit/issues/2179))
  - `harness prcheck` now applies the view-path rule of `harness check` and `harness render` to the base config and fails closed (exit 1, an `error` event) when the paths collide
  - Before, a matrix view on the roadmap's path made the roadmap count as wholly generated, so its hand-written lines escaped `size_cap`
- **harness: `adr.amendment_heading` must be one unindented ATX heading** ([#2177](https://github.com/vig-os/devkit/issues/2177))
  - The config contract rejects an amendment heading that is not 1 to 6 `#`, one space and text on one line (plain text, an indented heading, `#Amendment` or any line break, including the ones `str.splitlines()` splits on), so the error names `harness.yaml` instead of every amendment failing R10
  - This tightens contract 1 without a new contract major: contract 1 is first consumable in 2.0.0 (1.20.0 shipped its schema files but no loader), so no released consumer config can newly fail (ADR-harness §2)
- **harness: `harness context diff` measures imported context files** ([#2185](https://github.com/vig-os/devkit/issues/2185))
  - The measured set now includes every file the auto-loaded `AGENTS.md`/`CLAUDE.md` files reach by `@` imports, transitively, with R7's symlink and out-of-repository rules, so an edit to an imported file records `context.prefix_changed` like an edit to the importing file
  - Files are compared by content, not byte size, which ADR-harness §7 now states as the ruling
  - The managed `harness-context.yml` runs `gh` with the job's own `github.token`, now pinned by a test
  - The `.vig-os` comment on `DEVKIT_FEATURES_ENABLED` lists what `harness` scaffolds instead of saying it scaffolds nothing
- **`install.sh` container modes honour the `.vig-os` version pin** ([#2139](https://github.com/vig-os/devkit/issues/2139))
  - Without `--version`, `install.sh` now re-applies the `DEVKIT_VERSION` pin in `devcontainer` and `both` modes too, as direnv mode already did, so re-running `install.sh --force` never silently moves a 1.x consumer to the GHCR `:latest` image of a newer major; an explicit `--version` still wins, and a repo without a pin still gets `:latest`
  - MIGRATION.md says so, and that the devcontainer's update notice (`version-check.sh`, which reads `releases/latest`) does not announce 2.x while the latest-major ceiling is 1
  - An explicit `--version` (even `latest`) wins over the pin, and one that crosses the pinned major says so; the pin is held to the release-tag charset in every mode, and the preflight guard's suggested `chore/devkit-upgrade-<version>` branch names the pinned release
  - Upgrade commands that relied on no-version-means-latest now pass `--version`: the devcontainer's manual upgrade notice prints `--version <latest>`, and the README upgrade example uses `--version X.Y.Z`

## [1.20.0](https://github.com/vig-os/devkit/releases/tag/1.20.0) - 2026-12-07

### Added

- **harness: config schemas and tracking vocabulary** ([#2121](https://github.com/vig-os/devkit/issues/2121))
  - `vig_utils.harness` ships config contract 1 of the harness ADR: JSON Schemas (Draft 2020-12) for `harness.yaml`, `ownership.yaml`, `milestones.yaml` and `now.yaml`, with every default in the schema and unknown keys rejected outside `x-*` and `deliver.settings`
  - Contract reading rules: integer or quoted `"major.minor"` contract, N and N-1 majors (N-1 with a deprecation warning), newer contracts rejected
  - Default tracking vocabulary with `tracking.vocabulary.<axis>.add`; defaults cannot be removed or renamed, and an added severity declares its triage urgency

### Changed

- **Scheduled devkit upgrades stay within the pinned major** ([#2131](https://github.com/vig-os/devkit/issues/2131))
  - The weekly `devkit-upgrade.yml` run now lists devkit's releases and adopts the newest final release whose major matches your `DEVKIT_VERSION` pin, instead of `releases/latest`. A 1.x repo keeps receiving 1.x releases after 2.0.0 ships, and never gets a scheduled 2.0.0 adoption PR.
  - Crossing a major takes a `workflow_dispatch` with an explicit `version`. The run logs the crossing and the adoption PR body flags it. See [MIGRATION.md](https://github.com/vig-os/devkit/blob/main/docs/MIGRATION.md#scheduled-upgrades-stay-within-your-major).
  - The version decision moved into the managed `.github/scripts/devkit-upgrade-target.sh` helper, part of the `devkit-upgrade` feature group. Malformed pins, dispatch versions and release lists fail the run; malformed release tags are never selected.
  - Scheduled runs use the default branch's copy of the workflow, so the guard takes effect from the first scheduled run whose default-branch workflow contains it: under trunk on adoption, under gitflow after your next release from `dev` to `main`. To stay on 1.x until then, keep or set `DEVKIT_AUTO_UPGRADE=false`. As a backstop for copies without the guard, devkit plans to publish 2.x releases without marking them "latest" for a transition period ([#2135](https://github.com/vig-os/devkit/issues/2135)).

### Deprecated

- **Issue-workflow agent skills and the worktree pipeline retire in devkit 2.0.0** ([#2131](https://github.com/vig-os/devkit/issues/2131))
  - Replaced by the opt-in `harness` feature ([ADR](https://github.com/vig-os/devkit/blob/main/docs/rfcs/ADR-harness.md#6-skills-and-retirement-2123)); there is no legacy flag.
  - Retiring: the 33 `.claude/skills` (`issue_*`, `pr_*`, `worktree_*`, `inception_*`, `code_*`, `ci_*`, `design_*`, `git_commit`, `solve-and-pr`, and the rule skills `branch-naming`, `tdd` and `subagent-delegation`), and the worktree pipeline: `just worktree-start` and every recipe in `.devcontainer/justfile.worktree`, `.claude/agent-models.toml`, `.claude/worktrees.json`, and the managed root `justfile`'s `import? '.devcontainer/justfile.worktree'` line.
  - To keep them, pin the last 1.x devkit. Scheduled upgrades from this release on never cross into 2.0.0 on their own.

### Security

- **Reconcile the Nix image exceptions due on 2026-12-16 after the nixpkgs pin advance** ([#2129](https://github.com/vig-os/devkit/issues/2129))
  - rsync CVE-2026-119741 is removed from the exception register. The weekly pin advance ([#1821](https://github.com/vig-os/devkit/pull/1821)) ships rsync 3.5.2, which fixes it.
  - fzf CVE-2026-53432 and CVE-2026-53433 are re-verified and now expire on 2027-01-27. Every nixos-26.05 branch still ships fzf 0.72.0 and no backport is open; both findings remain availability-only on the 64-bit image.

- **Re-verify the Nix image exceptions that expired on 2026-11-25 and 2026-12-02 or were due on 2026-12-09** ([#2090](https://github.com/vig-os/devkit/issues/2090))
  - All 13 are still live findings, and none is fixed at the pinned nixpkgs rev in a way vulnix can see, so none is deleted. Each is re-dated by its remediation lever, one block per Wednesday.
  - rsync CVE-2026-119741 is fixed by rsync 3.5.2, which the open weekly pin advance already ships. The entry now expires on 2026-12-16 and is deleted after that advance lands.
  - SQLite CVE-2026-119373, CVE-2026-119374 and CVE-2026-119379 still have no 26.05 fix. They now expire on 2027-01-06, together with CVE-2026-119586, whose upstream CLI hardening now has an open 26.05 backport.
  - Brotli CVE-2026-111497 is still a CPE collision with the Go port and now expires on 2027-01-13. The six glibc 2.42 CVEs are fixed by the patch nixpkgs applies at the pin, which vulnix cannot see; they now expire on 2027-01-20.

## [1.19.2](https://github.com/vig-os/devkit/releases/tag/1.19.2) - 2026-11-18

### Fixed

- **Release-lane toolchain setup pulls the consumer cache, is bounded and degrades softly** ([#2010](https://github.com/vig-os/devkit/issues/2010), [#2077](https://github.com/vig-os/devkit/issues/2077))
  - Every scaffolded `setup-devkit-toolchain` call site now passes `cachix-cache: ${{ vars.CACHIX_CACHE }}`, pull-only, so release-lane jobs substitute consumer-only paths instead of building them from source into the job timeout.
  - Nix network bounds (`connect-timeout`, `stalled-download-timeout`, `download-attempts`) on every runner-side Nix config, plus a `realisation-timeout-minutes` wall-clock bound that fails with `toolchain realisation exceeded N min; last nix activity: …` instead of a silent cancel.
  - A failing Configure Cachix step now warns with the reason and continues on the remaining substituters instead of failing every job.
  - Rollback and cleanup jobs pass `minimal: true` and no longer realise the dev-shell they may be rolling back from.

## [1.19.1](https://github.com/vig-os/devkit/releases/tag/1.19.1) - 2026-11-17

### Changed

- **Home and NixOS modules leave the agent CLI to the machine** ([#2076](https://github.com/vig-os/devkit/issues/2076))
  - Upgrade note: machines that got `claude` from `vigos.packages.enable` or `programs.vigos-devtools.enable` must install it themselves or opt back in with `vigos.packages.agentCli.enable = true` (home-manager) or `programs.vigos-devtools.agentCli.enable = true` (NixOS).
  - Without the opt-in, a machine's own `claude` (native install, or a wrapper with its own release channel and credentials) is never shadowed by devkit's pin.
  - `DISABLE_AUTOUPDATER=1` is set only with an opt-in, where Nix owns updates; `vigos.claude` alone no longer disables the native updater.
  - The container image keeps its CLI.

### Security

- **Drop the dead bats-file dependency-review exception** ([#2043](https://github.com/vig-os/devkit/issues/2043))
  - GHSA-wvrr-2x4r-394v expired on 2026-11-11 and failed every PR's Dependency Review; bats-file now comes from nixpkgs and no npm manifest references it, so the entry is removed rather than renewed

- **Re-verify the seven Nix image exceptions that expired on 2026-11-18** ([#2052](https://github.com/vig-os/devkit/issues/2052))
  - None is fixed at the pinned nixpkgs rev, so none is deleted. All seven are still live findings in the 2026-11-17 nightly scan, and NVD still matches each one to the right product and version.
  - rsync CVE-2026-119741 is fixed by rsync 3.5.2, which is on `nixos-26.05` but newer than the pin. The entry now expires on 2026-12-02 and is deleted by the next pin advance.
  - SQLite CVE-2026-119373, CVE-2026-119374 and CVE-2026-119379 are fixed by SQLite 3.54.0, which is not yet backported to 26.05. They now expire on 2026-12-09. fzf CVE-2026-53432 and CVE-2026-53433 have no 26.05 backport; they stay availability-only and now expire on 2026-12-16.
  - Correction: SQLite CVE-2026-119586 has no fixed release. Upstream rejects it as not a core-library bug and points to the CLI's `--safe` option. The earlier "fixed in 3.54.2" note was wrong.

## [1.19.0](https://github.com/vig-os/devkit/releases/tag/1.19.0) - 2026-11-06

### Added

- **Typst plots, glossary and slides** ([#1994](https://github.com/vig-os/devkit/issues/1994))
  - Ship devkit-docs 0.2.0 with licensed, offline lilaq plots, required axis labels and a 7 pt text minimum.
  - Load consumer glossary YAML directly, reject duplicate IDs, and reserve acronym expansion for body occurrences.
  - Keep plot ticks at 9 pt, enforce script and explicit math text minimums, and fit long slide footer titles.
  - Show plain slide footer text with measured grapheme truncation, a fixed line and a 2 mm counter gap, including RTL titles.
  - Extract deeply nested footer content iteratively, skip hidden text, separate cells and math leaves, and preserve term-item text and paired smart quotes.
  - Bound footer extraction and measurement to 400 graphemes, retain apostrophes, and separate cases and vertical spacing.
  - Synthesize readable script glyphs and provide bookmark-safe bound glossary terms with actionable setup errors and non-empty register validation.
  - Add a branded 16:9 slide layout with title, section and content slides, booktabs, captions and revision footers; retain older package imports.

- **Opt-in Typst content guards** ([#1994](https://github.com/vig-os/devkit/issues/1994))
  - Check figure captions, table headers, house-style overrides and SVG text below 7 pt at its placed size, with skip globs and source-line suppression.
  - Retain prior house-style imports and add 0.2.1 guard-only layout measurements without changing normal PDF output.
  - Preserve native image values with a validated plain-compile fallback; resolve source-relative SVGs, Matplotlib DOCTYPEs, fit/height/viewBox sizing, hidden text and local template overrides. Reuse one mirror per run.
  - Resolve Matplotlib font shorthand and CSS importance; warn on unknown sizes and bounded SVG use expansion. Scale nested viewports, ignore zero-size text, and document byte-source images as skipped.
  - Scope instrumentation to document dependencies, preserve generated assets, detect closure templates, and keep repeated-label suppression and logo/body measurements specific to each source placement.
  - Preserve prose and caption markup around inline expressions so content checks retain layout measurements; scope logo attribution to template parameters, warn on unsupported CSS font syntax, cap SVG traversal by visited nodes, and cache dependency-edge tokenization.
  - Track code and markup structurally across else bodies, prose quotes, URLs and escaped hashes; inspect qualified calls once per source. Add runtime page/font bypass checks with document suppression and bounded CSS work.
  - Keep defusedxml in the shared vig-utils runtime, including non-docs consumers, to guarantee the same hardened XML parser in dynamically enabled docs hooks and recipes without a second Python environment. Guard activation remains docs-only.

- **Offline Typst house-style package** ([#1994](https://github.com/vig-os/devkit/issues/1994))
  - Add the versioned, neutral devkit-docs package with document layout, booktabs tables, captions, callouts, revisions, and document references.
  - Share its immutable package registry across docs shells and hooks; vendor licensed diagram dependencies and verify real offline builds.
  - Preserve spanned table layouts and explicit header settings, provide native-table opt-out, paginate table figures, and reject blank captions.
  - Preserve labelled plain-table opt-outs and table overrides, accept visible non-text captions, lock package contents, retain old versions, and share consumer/data-dir registries with stable dependency paths.
  - Preserve dependency paths after failed or terminated compiles, forward SIGHUP, and follow symlinked dependency outputs without replacing the link.
  - Stabilize every dependency output format and flag spelling, forward compiler signals, verify vendored hashes and retained releases, and scope nested table opt-outs.
  - Give the package independent SemVer, preserve built-in names, add short titles, and share font isolation and consumer registries across document tools.

- **Advisory glossary candidate discovery** ([#1994](https://github.com/vig-os/devkit/issues/1994))
  - Add JSON-line candidate reports and a just recipe for terminology review, with measured precision fixtures.
  - Reject dead rules, protect registered words across simple inline markup and partial overlaps, deduplicate overlapping hits, and clarify source diagnostics.
  - Preserve forbidden rules containing registered names; filter candidate markup/code noise, join wrapped names, retain source context, and allow extra stopwords.
  - Cache and prefilter nearest-term comparisons; report measured precision, recall and benchmarks.
  - Preserve code and markup word boundaries; protect exact, sentence-case and title-case names, and bound emphasis scanning.
  - Give explicit casing corrections precedence over derived sentence/title-case protection across the register.
  - Retain joined conjunction names alongside split candidates, honor allow overrides, and filter common sentence-start connectives.

- **Opt-in terminology register checks** ([#1994](https://github.com/vig-os/devkit/issues/1994))
  - Validate glossary YAML and reject forbidden names and unknown part numbers in document sources.
  - Preserve registered names and casing corrections, scan tracked prose across whitespace, and reject ambiguous registers.
  - Include jsonschema and its runtime dependencies in all images/toolchains via vig-utils, sharing the editor and hook schema validator; docs hooks remain opt-in.

- **Opt-in Typst guards and reproducible builds** ([#1994](https://github.com/vig-os/devkit/issues/1994))
  - Enable module-gated formatting, warning-free compilation, package pins, and generated-PDF guards, with reversible scaffold reconciliation.
  - Add stamped/canonical just recipes, dependency lists, toolchain probing, and built-in-font deterministic builds.
  - Validate reversible hook edits across YAML layouts, retain hand-written hooks, and keep committed-config shell entry free of generated-hook installation.
  - Support explicit project branding fonts, flexible entry markers, resolved tool identities, and case-insensitive generated-PDF guards.
  - Preserve four-space indentation and file inodes; isolate managed docs recipe imports, report preview changes, and give safe edit-recovery advice.
  - Share preserved-hook reconciliation primitives, retain consumer recipe files and managed-block edits, and restore exclusions by repository/hook identity.

- **Release N runner migration matrix** ([#1935](https://github.com/vig-os/devkit/issues/1935))
  - Gate key-only, variables-only, and gitflow adoption with dev ahead of main; verify managed workflow runner wiring, fork isolation, and the full migration warning through isolated pre-N workflow steps and the installer.

- **Safe CI runner migration during devkit upgrades** ([#1929](https://github.com/vig-os/devkit/issues/1929))
  - Remove the legacy runner key only when visible variables cover every required class; preserve local and older-workflow installs with actionable migration text.
  - Reconcile stock seeded release-hook runner lines and report customised content for review.

- **Site leak-check hook** ([#1932](https://github.com/vig-os/devkit/issues/1932))
  - Enable private gitleaks rules for staged and working-tree scans, with silent
    success when no site patterns exist and redacted finding diagnostics.
  - Prevent repository ignore/config bypasses, scan force-added site bindings,
    and reject present pattern files without usable rules.
  - Stream raw index snapshots, including type changes, through one Git batch
    reader despite Git attributes; share S4's safe pattern validation.
  - Block option-looking filename bypasses, clean private snapshots on termination,
    and report filesystem failures with paths and OS reasons without file contents.
  - Scan symlink link text without reading targets and finish snapshot cleanup
    despite repeated termination signals.

- **Env-only endpoint lint** ([#1931](https://github.com/vig-os/devkit/issues/1931))
  - Enable the ADR §10 endpoint and credential assignment checks by default in
    devkit and consumer hooks.

- **Per-lane CI runner size overrides** ([#1927](https://github.com/vig-os/devkit/issues/1927))
  - Add `DEVKIT_CI_LANE_SIZES` for project lanes opting into LARGE or XLARGE;
    validate entries and duplicate lanes in CI and at scaffold time, and preserve
    overrides across forced upgrades. Every lane defaults to SMALL.

- **Actionable CI runner diagnostics** ([#1926](https://github.com/vig-os/devkit/issues/1926))
  - Warn about legacy runner settings, whitespace-only variables and missing opted-in classes; report private-repository configuration gaps and class sources without printing labels

- **GitHub App organization secrets and Nix entry point** ([#1915](https://github.com/vig-os/devkit/issues/1915))
  - Store App credentials as organization secrets with selected-repository visibility using `--org-secret --repos`
  - Run provisioning through `nix run .#app-provision` and document masked App tokens appended to existing Nix configuration
  - Show a terminal-state page for callbacks after a rejected or failed provisioning attempt

- **Fork-safe CI runner classes** ([#1925](https://github.com/vig-os/devkit/issues/1925))
  - Resolve independent runner variables and route CI lanes through validated class outputs.

- **Per-clone site bindings and initializer hook** ([#1930](https://github.com/vig-os/devkit/issues/1930))
  - Validate site configuration and initialize bindings from PATH or an unbound template.
  - Discover only external initializers, validate supported location forms, and accept gitleaks pattern definitions separately from site bindings.
  - Anchor site operations to the git worktree, reject unsafe locations and reserved names, inspect recursive writes, and share self-contained pattern validation with the leak checker.

- **GitHub App provisioning CLI** ([#1909](https://github.com/vig-os/devkit/issues/1909))
  - Add `gh-app-provision` to create an App through GitHub’s manifest flow and store repository secrets, with a network-free `--dry-run`, reverse-proxy `--base-url`, exclusive private-key `--pem-out`, and `--no-secrets`
  - Add the [GitHub App provisioning guide](docs/GITHUB_APP_PROVISIONING.md), linked from `docs/WORKFLOW_SECURITY.md`, and the `/devkit:app-provision` agent skill

- **Release train honours `DEVKIT_CI_RUNNER`** ([#1863](https://github.com/vig-os/devkit/issues/1863))
  - `prepare-release`, `prepare-hotfix`, `release`, `release-core`, `release-publish`, `promote-release`, `abandon-release` and `sync-main-to-dev` route their jobs through resolve-toolchain's `runner-json`, defaulting to hosted `ubuntu-26.04`
  - The seeded extension hooks (`prepare-release-extension`, `release-extension`, `publish-release-extension`) run on `DEVKIT_CI_RESOLVE_RUNNER`; callers pass them no new input, so existing consumer-owned copies keep working unchanged

- **Rust cold adoption: a Cargo repo gets a working Rust setup from the scaffold**
  ([#1496](https://github.com/vig-os/devkit/issues/1496))
  - The first scaffold of a repo with a `Cargo.toml` seeds a cargo
    `justfile.project`: `just lint` runs `cargo fmt --check` and clippy with
    warnings denied, and `just test` runs `cargo test --workspace`. It used to
    get the Python recipes, which skip without a `pyproject.toml`, so CI went
    green without compiling anything
  - A fresh direnv scaffold of a Rust repo gets a `flake.nix` on
    `vigos.lib.mkRustProject` instead of `mkProjectShell`: one call wires the
    dev shell, the `nix flake check` suite (fmt, clippy, nextest, doctests,
    rustdoc, cargo-deny, the package builds) and `packages`, and forwards the
    `.vig-os` hook settings
  - Base `rustfmt.toml`, `clippy.toml` and `deny.toml` are seeded when the
    scaffold adopts Rust (never on an existing Rust consumer's upgrade, where a
    new `deny.toml` would switch on a check nobody asked for), and never beside
    an equivalent such as `.rustfmt.toml` or `.cargo/deny.toml`; they are
    consumer-owned from then on and never overwritten
  - New `nix flake init -t github:vig-os/devkit#rust` starter crate that passes
    the pack's whole check suite as shipped
  - The consumer matrix's `rust` cell now passes, and a new `rust-flake` cell
    runs the whole direnv path (`nix flake check`, hooks, `just lint`/`just
    test` in the flake's shell) on every PR

- **`mkRustProject` `sandboxExcludes` for tests the Nix sandbox cannot run**
  ([#1834](https://github.com/vig-os/devkit/issues/1834))
  - A list of nextest filterset expressions (e.g. `[ "test(pty_)" "binary(supervisor)" ]`)
    that `checks.nextest` skips, for suites that need a PTY, process groups,
    signals or the network
  - The excluded tests stay in `just test` and CI; only the sandboxed flake
    check skips them, so a repo no longer has to choose between
    `nextest = false` and a red `nix flake check`

### Changed

- **Unstable Typst toolchain** ([#1993](https://github.com/vig-os/devkit/issues/1993))
  - Take typst 0.15.1, typstyle 0.15.2, and tinymist 0.15.10 from the locked nixpkgs-unstable input via fastMovers; add tinymist diagnostics and preview to the docs module.
  - Migration affects `docs` module and `overlays.default` consumers, plus anyone formatting with the image's typstyle (0.14.4 → 0.15.2), which can reformat `.typ` files.
  - Rendered output changes: canonical PDF hashes compared against issued documents will drift. Regenerate `generated/` deliberately in its own commit and re-issue documents where the process requires it.
  - Documents relying on Typst 0.14 behaviour may fail to compile; review the breaking changes in the [upstream Typst 0.15 changelog](https://typst.app/docs/changelog/0.15.0/) before migrating.
  - For stability, pin a devkit release tag and set `DEVKIT_FLAKE_PIN_ADVANCE=false` to hold it; `devkit-upgrade` opens adoption PRs on a schedule.
  - Typst tools now move with the weekly nixpkgs-unstable bump; patch releases can change rendered output between devkit releases.

- **Rewrite the self-hosted CI runner migration guide** ([#1933](https://github.com/vig-os/devkit/issues/1933))
  - `docs/MIGRATION.md`'s "Run CI on self-hosted runners" section now documents the shipped `CI_RUNNER_SMALL`/`LARGE`/`XLARGE` variables, the per-lane `DEVKIT_CI_LANE_SIZES` override, fork safety (including the private-fork remedy) and the full N/N+1/N+2 deprecation timeline, replacing the stale description of the deprecated `DEVKIT_CI_RUNNER`-only mechanism
  - Add "CI never starts on a private repo" and whitespace-only `CI_RUNNER_SMALL` symptom entries, and scrub the site-specific example label from the section and the manifest key table

- **Fork-safe runners across scaffolded workflows** ([#1928](https://github.com/vig-os/devkit/issues/1928))
  - Route release, sync, upgrade and new seeded hook jobs through runner variables
    with fork protection; managed release reusables consume runner classes and lanes.

- **Documented, tested stanza for flakes that consume a devkit project's packages**
  ([#1832](https://github.com/vig-os/devkit/issues/1832))
  - New `docs/MIGRATION.md` section "Projects that ship packages to other
    flakes": the consuming flake builds the package with its own nixpkgs and
    drops the devkit inputs a package build never reads (`follows = ""`), so
    its lock shrinks from devkit's whole input tree to `nixpkgs`, `crane`,
    `fenix` and `flake-utils`
  - CI builds a Rust project's package through that exact block, and fails if
    devkit adds an input the stanza does not cover or starts reading one it
    drops. The scaffolded `flake.nix` keeps following devkit's nixpkgs, and
    points at the section

- **Rust adopters are pointed at the Rust pack, not a bare compiler**
  ([#1831](https://github.com/vig-os/devkit/issues/1831))
  - `docs/MIGRATION.md` no longer calls `rust` an unshipped candidate module or
    recommends `extraPackages = [ pkgs.cargo pkgs.rustc ]`; a new "Rust projects:
    the Rust pack" section covers the new-repo path, porting a repo scaffolded
    before it was Rust, toolchain pinning, `sandboxExcludes` and the base tool
    configs. `README.md` and `docs/SOLO_ADOPTION.md` link to it
  - The scaffold prints a notice when a Rust repo keeps a preserved `flake.nix`
    that does not use `mkRustProject`, or a `justfile.project` that never runs
    cargo, naming the doc section that fixes it

### Deprecated

- **Legacy CI runner settings** ([#1934](https://github.com/vig-os/devkit/issues/1934))
  - The `.vig-os` `DEVKIT_CI_RUNNER` key and `DEVKIT_CI_RESOLVE_RUNNER` variable
    remain supported in releases N and N+1 with per-run warnings; migrate to
    `CI_RUNNER_SMALL`/`LARGE`/`XLARGE`.
  - At N+2, the key stops selecting runners and the resolver's `runner-json` output is removed.
    A key still needed by any required class produces `::error::`; an inert key or a
    foreign run only warns. The `DEVKIT_CI_RESOLVE_RUNNER` term stays permanently
    before the hosted default in resolve jobs: on non-foreign runs it produces
    `::error::` when set without `CI_RUNNER_SMALL`, and only warns when SMALL is set.
  - See the [deprecation timeline](https://github.com/vig-os/devkit/blob/dev/docs/MIGRATION.md#deprecation-timeline) and
    [seeded hook migration](https://github.com/vig-os/devkit/blob/dev/docs/MIGRATION.md#seeded-hook-runner-migration).

### Fixed

- **Container-mode consumers opt in to `CI_RUNNER_*` runners** ([#2045](https://github.com/vig-os/devkit/issues/2045))
  - New `.vig-os` key `DEVKIT_CI_CONTAINER_RUNNERS` (`true` | `false`, default `false`). In `devcontainer`/`both` mode, every lane stays on hosted `ubuntu-26.04`, as in 1.18.x, unless it is `true`; organization-level `CI_RUNNER_*` variables no longer move container lanes onto pools without a container runtime.
  - `resolve-toolchain` prints a notice naming the key when it ignores a visible variable, and rejects any other value; `direnv`/`bare` and fork PRs are unchanged.
  - `devkit-upgrade` resolves its installer runner through the same gate, and keeps a legacy `DEVKIT_CI_RUNNER` key until a container-mode repo opts in.

- **Realise direnv scaffold sources on Nix 2.35** ([#2039](https://github.com/vig-os/devkit/issues/2039))
  - Fetch installer and Scaffold Drift sources with `nix flake prefetch` so their assets exist before copying; show the same command in the installer dry-run plan.

- **Offline, probe-free installer dry runs** ([#2021](https://github.com/vig-os/devkit/issues/2021))
  - Defer remote branch checks, latest release resolution and runtime health probes until execution.
  - Keep local version pins and explicit runtime choices in the plan; discover runtimes through PATH only.
  - Label unresolved releases as placeholders and explain runtime fallback and preview verification.

- **Record checkout SHAs without git in container jobs** ([#2055](https://github.com/vig-os/devkit/issues/2055))
  - Take the API commit base from `actions/checkout`'s `commit` output, so Prepare Release, Prepare Hotfix, Release and Sync Issues no longer fail with "dubious ownership" (exit 128) in `devcontainer`/`both` mode.
  - Fail closed when the checkout reports no commit; a static guard rejects any container job that runs git before its `safe.directory` setup.

- **Protect workflow file commits from concurrent branch updates** ([#2028](https://github.com/vig-os/devkit/issues/2028))
  - Pin API commits to the checkout SHA in devkit and consumer workflows; fail closed when capture fails or the target advances.
  - Restore failed prepare freezes only when dev still matches the freeze action’s confirmed commit; preserve concurrent changes when the freeze was rejected.
  - Export the exact consumer freeze commit and reject empty commit bases at runtime before every API file commit.

- **Restore abandoned release changelogs** ([#2003](https://github.com/vig-os/devkit/issues/2003))
  - Fold pending release entries back into Unreleased when abandoning a regular release train.
  - Pin restoration commits to their checkout SHA and refuse unsupported content without losing entries or line endings.

- **Clean consumer changelog seed** ([#2025](https://github.com/vig-os/devkit/issues/2025))
  - Restore the empty workspace changelog skeleton and guard it against devkit release entries.
  - Document the root changelog, generated mirror and first-deploy seed responsibilities.

- **Upgrade hook runner migration follow-ups** ([#1955](https://github.com/vig-os/devkit/issues/1955))
  - Fold hosted-only and quoted stock runners, skip reusable-workflow calls,
    preserve custom runners with review advice, and restore precise retired-hook instructions.
  - Clarify runner precedence and foreign-run tombstones in migration documentation.

- **Typst docs guard reconciliation** ([#2011](https://github.com/vig-os/devkit/issues/2011))
  - Namespace document recipes under `devkit-docs::`, skip conflicting consumer names,
    leave docs-OFF consumer exclusions untouched, and correct preview ownership reports,
    and retain configs with recovery advice after missing managed state or interrupted writes.

- **Recover promotion after a manually merged release PR** ([#1990](https://github.com/vig-os/devkit/issues/1990))
  - Verify approval and main ancestry, skip the completed merge, and allow recovery from main or dev after branch deletion.

- **Typst formatter documentation** ([#1993](https://github.com/vig-os/devkit/issues/1993))
  - Describe typstyle as the Typst formatter and document the docs module version source and language server.

- **Harden GitHub App provisioning callbacks and inputs** ([#1919](https://github.com/vig-os/devkit/issues/1919))
  - Accept callbacks only once, including concurrent requests, and preserve the original result on replay
  - Validate reverse-proxy URLs and reject combining `--host` with `--base-url`; cover exchange timeout and malformed JSON errors without exposing secrets
  - Check the chosen secret prefix before the provisioning skill creates another App

- **Preserve runner Nix configuration in the toolchain action** ([#1907](https://github.com/vig-os/devkit/issues/1907))
  - With preinstalled host Nix in direnv mode, preserve valid ambient `NIX_CONFIG`, including runner caches and CPU limits, and add devkit's features and cache settings; `extra-experimental-features` extends the host `nix.conf` feature list instead of replacing it
  - Mask ambient access tokens and URL values containing userinfo or queries before export so later step environment headers do not expose credentials
  - Validate with the command supported by host Nix (including `show-config` before Nix 2.20); fail explicitly if neither command is available. Drop malformed ambient configuration with a warning that redacts diagnostic values; keep the exported configuration valid and the environment delimiter collision-safe

- **Managed security and commit documentation follows the consumer manifest** ([#1910](https://github.com/vig-os/devkit/issues/1910))
  - Disabling `scanning` removes CodeQL and Scorecard claims and accepted findings from `SECURITY.md`; disabling `renovate` removes its monitoring claim
  - The commit standard describes the resolved Refs policy, including custom exempt types; re-scaffolding remains drift-free without local edits or disabling Scaffold Drift
  - Known gaps tracked separately: `SECURITY.md` dependency-review claim for private repos ([#1913](https://github.com/vig-os/devkit/issues/1913)); approved-types table for custom `DEVKIT_COMMIT_TYPES` ([#1914](https://github.com/vig-os/devkit/issues/1914))

- **install.sh and devkit-upgrade no longer need Docker in direnv mode** ([#1871](https://github.com/vig-os/devkit/issues/1871))
  - With `DEVKIT_MODE=direnv` (persisted, or `--mode direnv`), `install.sh` skips container-runtime detection and runs `init-workspace.sh` on the host from the pinned devkit flake source (`nix flake metadata` -> `assets/`, image bake steps replayed), so scaffold and `--force` upgrade need only nix, jq and rsync; the version defaults to the `.vig-os` `DEVKIT_VERSION` pin (upgrade) or the newest `X.Y.Z` release tag (fresh install), and the scaffold runs inside the release's own dev-shell with a clean environment so macOS hosts (BSD sed, bash 3.2) work; `--docker`/`--podman` are ignored with a warning
  - `devkit-upgrade.yml` and the direnv smoke lane (which now installs Nix before the scaffold) drop `--docker` for direnv repos; devcontainer, both and bare modes keep the image path unchanged
  - A repo's upgrade picks this up once its target release ships the new `install.sh` (the installer comes from the target tag)

- **Scaffold Drift no longer needs Docker in direnv mode** ([#1861](https://github.com/vig-os/devkit/issues/1861))
  - With `DEVKIT_MODE=direnv`, ci.yml's `scaffold-drift` job runs the pinned scaffold from the devkit flake source via nix in a scratch clone under `RUNNER_TEMP` (removed afterwards) instead of `docker login/pull/run`; devcontainer, both and bare modes keep the container path
  - `rsync` joins the dev-shell tools, which the host-side scaffold needs
  - Still container-dependent in direnv mode: `devkit-upgrade.yml` (runs `install.sh --docker`; not changed here)

- **resolve-toolchain sparse checkout no longer poisons a persistent runner's workspace** ([#1860](https://github.com/vig-os/devkit/issues/1860))
  - The sparse `actions/checkout` in every managed `resolve-toolchain` job now uses `path: .devkit-resolve`, so later jobs sharing `_work/<repo>/<repo>` get a fully materialized tree
  - `resolve-toolchain` action gains a `working-directory` input (default `.`); `ci.yml` gate steps run from the new path
  - Existing root clones that already carry skip-worktree state from older runs are not healed by this change; persistent-runner operators may need to clear them once

- **Untracked build output no longer blocks the upgrade that ignores it**
  ([#1826](https://github.com/vig-os/devkit/issues/1826))
  - The `install.sh --force` preflight refused any untracked file, so a repo
    that had just gained a language (a Rust repo with `target/`) could not take
    the very upgrade that adds its `.gitignore` fragment. Untracked paths are
    now matched against the `.gitignore` the upgrade will write; covered ones
    are named and left in place, any other one still refuses, by name
  - New `--allow-untracked` flag runs the upgrade with untracked files present;
    tracked changes still refuse

- **`mkRustProject` forwards the `.vig-os` hook settings**
  ([#1810](https://github.com/vig-os/devkit/issues/1810))
  - `lib.mkRustProject` accepts `branchTypes`, `commitTypes`, `refsPolicy` and
    `refsOptionalTypes` and passes them to `mkProjectShell`, so a Rust repo's
    `DEVKIT_BRANCH_TYPES` / `DEVKIT_COMMIT_TYPES` / `DEVKIT_REFS_POLICY` /
    `DEVKIT_REFS_OPTIONAL_TYPES` reach the flake-generated branch guard and
    commit-message hook instead of being silently ignored
  - A Rust flake no longer has to drop or `# deadnix: skip` the manifest
    bindings it reads, which made the first commit touching `flake.nix` fail
    deadnix

### Security

- **Accept five SQLite and rsync CVEs until 2026-11-18 pending nixpkgs** ([#2052](https://github.com/vig-os/devkit/issues/2052))
  - SQLite 3.53.3: CVE-2026-119373, CVE-2026-119374 and CVE-2026-119379 (fixed in 3.54.0) and CVE-2026-119586 (fixed in 3.54.2). Each needs the user to open a crafted database or changeset locally.
  - rsync 3.5.0: CVE-2026-119741 (fixed in 3.5.2), a CPU denial of service in a public rsync daemon's sender. The image never runs an rsync daemon.
  - nixpkgs has none of these fixes yet, so `.vulnixignore` accepts the five as exact package/version exceptions. They are removed once a nixpkgs pin advance ships the fixed versions.

## [1.18.2](https://github.com/vig-os/devkit/releases/tag/1.18.2) - 2026-11-03

### Changed

- **Default lockstep pin advancement** ([#1856](https://github.com/vig-os/devkit/issues/1856)): lockstep release pins advance unless `DEVKIT_FLAKE_PIN_ADVANCE=false`.

### Fixed

- **Advance lockstep release pins during upgrades** ([#1856](https://github.com/vig-os/devkit/issues/1856))
  - The target installer advances release pins matching the pre-upgrade version by default, keeping the scaffold and dev shell aligned even through older upgrade workflows.
  - Recognize qualified release refs, preserve `refs/tags/`, and report removal of a leading `v` to use published bare tags.
  - Preserve explicit pin-advance settings; report every retained-pin mismatch, including failed updates and missing Nix, with manual-alignment advice that honors an explicit opt-out.
  - Migration: affected direnv/both consumers can set `DEVKIT_FLAKE_PIN_ADVANCE=false` to opt out and align pins manually; see [the migration note](docs/MIGRATION.md#lockstep-flake-pins-during-upgrades).

- **Promote releases on plan-limited private repositories** ([#1851](https://github.com/vig-os/devkit/issues/1851))
  - Stop retrying only rulesets plan-limit HTTP 403 responses and require one approval by default in both promote gates.
  - Count distinct current-head approvals from each reviewer's latest APPROVED, CHANGES_REQUESTED, or DISMISSED review, ignoring COMMENTED and PENDING and excluding the PR author; keep host retry diagnostics out of API responses.
  - Add `DEVKIT_RELEASE_REQUIRED_APPROVALS` for the 403 fallback; solo consumers can set 0, while real ruleset requirements retain precedence.

## [1.18.1](https://github.com/vig-os/devkit/releases/tag/1.18.1) - 2026-11-02

### Changed

- **Project shells leave the agent CLI to the machine** ([#1967](https://github.com/vig-os/devkit/issues/1967))
  - Repositories relying on the dev-shell's `claude` must install it machine-wide (or via the home module), or set `withAgentCli = true`; consumers of devkit's own `devShells` output can select `#with-agent-cli`.
  - Opting in shadows any system `claude` wrapper. Home modules and the container image retain the CLI.

- **Upgrade uv 0.12.17 → 0.13.4 with the security input advance** ([#1847](https://github.com/vig-os/devkit/issues/1847))
  - The nixpkgs-unstable bump carries uv 0.13; see the [uv 0.13.0 migration notes](https://github.com/astral-sh/uv/releases/tag/0.13.0) for breaking changes
  - `--constraint`, `--override`, `--exclude` and `--build-constraint` values no longer split on spaces; repeat the option for multiple paths
  - Included constraints files now honor `--require-hashes` and reject editable requirements; supply missing hashes and move editables to requirements files or `--editable`
  - Stricter tar validation can reject previously accepted archives; `uv_build` sdist bytes and hashes may change. If `[build-system]` caps `uv_build<0.13`, raise that bound to allow 0.13 (e.g. `uv_build>=0.13.0,<0.14`)
  - The new default Python 3.15 does not affect the devkit image: `UV_PYTHON` pins its interpreter and `UV_PYTHON_DOWNLOADS=never` disables downloads

### Fixed

- **Restore managed Python downloads with uv 0.13** ([#1976](https://github.com/vig-os/devkit/issues/1976))
  - Derive the metadata URL's crate path from the packaged uv version so both CI setup actions use the correct layout, including arm64 release builds.

### Security

- **Fix Brotli decoder CVE-2026-111497** ([#1977](https://github.com/vig-os/devkit/issues/1977))
  - The stable input ships Google Brotli 1.2.1; register the remaining Vulnix CPE false positive with evidence and an exact package/version exception that leaves 1.2.0 blocking.
  - Remove the two SQLite exceptions fixed by SQLite 3.53.3; see [Nix dependency policy](docs/NIX.md#brotli-security-fix-in-1181).

- **Reconcile expired Nix image exceptions against rebuilt closures** ([#1847](https://github.com/vig-os/devkit/issues/1847))
  - Advance the stable and unstable Nix inputs to ship available security fixes, including libmicrohttpd 1.0.10 and Unbound 1.26.1; remove their five cleared exceptions
  - Re-verify all six glibc exceptions against the applied nixpkgs backports, replace deployment assumptions with per-CVE fix links, and schedule the next review for Wednesday 2026-11-25

## [1.18.0](https://github.com/vig-os/devkit/releases/tag/1.18.0) - 2026-10-05

### Added

- **`DEVKIT_CI_RESOLVE_RUNNER` variable for the `resolve-toolchain` jobs**
  ([#1796](https://github.com/vig-os/devkit/issues/1796))
  - The `resolve-toolchain` job in all seven scaffolded workflows that declare it
    takes its runner from the repository or organization variable
    `DEVKIT_CI_RESOLVE_RUNNER` (one runner label), so a private consumer stops
    paying a billed hosted minute per workflow run for it
  - Unset => the hosted `ubuntu-26.04` default, unchanged for every existing
    consumer; an unmatched label queues rather than failing, as documented in
    `docs/MIGRATION.md`

- **Consumer matrix in devkit PR CI**
  ([#1762](https://github.com/vig-os/devkit/issues/1762))
  - New `Consumer Matrix` job renders consumer variants with the PR's own
    `init-workspace.sh` and runs each rendered consumer's own gates
    (`just lint`, `just precommit`, the commit-stage hooks over the staged
    first commit, actionlint, zizmor, the declared-language guard). Cells: `direnv`, `devcontainer` and `bare` modes, trunk, every
    feature disabled, a custom `DEVKIT_CI_RUNNER`, `DEVKIT_TAG_PREFIX=v`, and a
    declared language with no marker file that must fail the guard
  - `scripts/consumer-matrix/render-cell.sh` holds the cell list and runs any
    cell locally, as the RC validation recipe
  - Language cells for python, node and rust adopt a zero-dependency hello
    world (`tests/fixtures/consumer/`) and run `just sync` and `just test`; the
    fixture test must prove it ran, so a `just test` that silently skips fails
  - The `rust` cell is a strict expected-fail on
    [#1496](https://github.com/vig-os/devkit/issues/1496): it passes only while
    `just test` silently skips the Rust suite, and fails once that is fixed so
    the marker gets removed
  - A `direnv-flake` cell runs `nix flake check` on the rendered flake against
    the PR's own devkit and runs the direnv cell's gates inside its dev shell,
    so the flake-generated hooks are exercised too
  - Devkit CI only: nothing changes in what consumers receive
- **`packages.<system>.guardrails`: the vendored gates without a `mkProjectShell` migration**
  ([#1572](https://github.com/vig-os/devkit/issues/1572))
  - The guardrails gates derivation (previously reachable only through
    `mkProjectShell`'s `modules = [ "guardrails" ]`) is now exposed directly
    as `packages.<system>.guardrails`, for a consumer that owns its own dev
    shell and pre-commit/prek config and only wants the hermetic gate
    binaries. Composes with #1492: the consumer's hook config stays
    consumer-owned
  - Documented in `docs/NIX.md`: `$out/share/guardrails/gates/test-gates.sh`
    is the supported way for a consumer to assert gate execution in its own
    flake
- **`validate-branch-name`: one branch-name rule for every enforcement point**
  ([#1760](https://github.com/vig-os/devkit/issues/1760))
  - New vig-utils entry point `validate-branch-name` (`--branch`, `--types`,
    `--issueless-types`, `--workflow`; pure arguments, no `.vig-os` reads). It
    accepts `main`, `dev` (gitflow), `<issueless-type>/<summary>`,
    `<type>/<issue>-<summary>`, `worktree/<issue>`, `renovate/*` and
    `release/X.Y.Z`; a detached HEAD passes with a note
  - The scaffolded and devkit CI `Validate branch name` steps now call it
    instead of hand-kept bash alternations, so the local and CI gates can no
    longer disagree on shape
- **CI extension seam so consumer jobs gate CI Summary**
  ([#1761](https://github.com/vig-os/devkit/issues/1761))
  - New preserved stub `.github/workflows/ci-extension.yml`, called
    unconditionally from the managed `ci.yml` as the `extension` job — no
    opt-in knob, so a consumer's own CI jobs can never be silently skipped.
    `summary` (`CI Summary`) lists it in `needs:` and fails on `failure` or
    `cancelled`, exactly like every other lane
  - Every `workflow_call` input (`mode`, `image`, `image-tag`, `runner-json`)
    is `required: false`; the stub's `runs-on` resolves from
    `fromJSON(inputs.runner-json)` rather than a literal label
  - The smoke-test deploy overlay ships a real, non-empty extension so the
    seam is live-proven by the release train
- **Issue-less branch form for every Refs-optional commit type**
  ([#1767](https://github.com/vig-os/devkit/issues/1767))
  - Every type in the resolved `DEVKIT_REFS_OPTIONAL_TYPES` set now gets a
    `<type>/<summary>` branch form, as `chore` already did. With
    `DEVKIT_REFS_OPTIONAL_TYPES=chore,docs`, `docs/<summary>` is accepted next
    to `docs/<issue>-<summary>`. There is no new key: a branch may skip the
    issue only where its commits may
  - Applies to the scaffolded branch guard, the flake-generated guard and CI's
    branch-name gate (new `issueless-branch-types` output of
    `resolve-toolchain`). `chore/<summary>` stays allowed under every policy,
    `required` included, so the default pattern is unchanged
  - Consumers on `DEVKIT_REFS_POLICY=optional` exempt every approved type, so
    every type now gets the issue-less form (e.g. `feat/<summary>`)
- **DEVKIT_FLAKE_PIN_ADVANCE: advance a pinned devkit flake input on upgrade**
  ([#1752](https://github.com/vig-os/devkit/issues/1752), [#1756](https://github.com/vig-os/devkit/issues/1756))
  - New `.vig-os` key `DEVKIT_FLAKE_PIN_ADVANCE`. With `true`, an
    `install.sh --force` upgrade in direnv or `both` mode rewrites a pinned
    release ref (`?ref=X` or `/X`, form kept) to the new `DEVKIT_VERSION` and
    runs `nix flake update <input>` in the same step. If the lock update fails,
    `flake.nix` and `flake.lock` are both restored. Empty or `false` (default)
    leaves a pin untouched, and the `flake-bump:` line now names the key
  - The scaffolded `ci.yml` fails its `resolve-toolchain` job when a pinned
    release ref differs from `DEVKIT_VERSION`, so an adoption PR can no longer
    wire hooks the pinned toolchain cannot run. Floating inputs, non-release
    pins, `bare` and `devcontainer` modes are not gated
  - Pinned consumers: the adoption PR that ships this gate is red once. Fix it
    in one commit on that branch (bump the pin, `nix flake update <input>`, set
    the key) and merge it before the next weekly upgrade run replaces the
    branch; see `docs/MIGRATION.md`
- **Release train: pluggable pre-release format, draft-Release-first owner
  contract, and a standalone publish seam**
  ([#1746](https://github.com/vig-os/devkit/issues/1746))
  - Candidates can be tagged in any SemVer pre-release format, e.g. `alpha.{N}`
    for `v0.1.0-alpha.1` (`{N}` counter, `{YYYYMMDD}` date). Precedence:
    `release.yml` input `pre-release-format` > `.vig-os`
    `DEVKIT_PRERELEASE_FORMAT` > `rc{N}`, which keeps today's `X.Y.Z-rcN` tags
    byte-identical. A format switch that would sort below an existing tag of
    the same `X.Y.Z` is refused. Computed by the new `release-version`
    vig-utils CLI
  - Candidate discovery now lists every `X.Y.Z-*` tag, not only `-rc*`, so a
    stray pre-release tag that sorts above the next `rcN` (e.g. `1.2.3-test`)
    now stops a candidate for that version. Delete the stray tag, or release
    the next version
  - `release-publish.yml` now creates the draft GitHub Release before the tag
    ref, so tag-triggered asset workflows always find it (the "pre-publish
    assets window"); a failed tag push discards the orphan draft.
    `promote-release.yml` stays the only place a draft is published
  - New preserved, default no-op seam `publish-release-extension.yml` on
    `release: published` (plus a `workflow_dispatch` tag retry) for
    irreversible publishes such as crates.io or PyPI. It is standalone so
    Trusted Publishing binds to its own path
  - `docs/DOWNSTREAM_RELEASE.md` documents the contract and a cargo-dist
    recipe: cargo-dist builds the assets and a tag-push workflow uploads them
    into the train's draft, because `create-release = false` makes cargo-dist
    publish the draft itself
- **`devkit` Claude Code plugin -- state-lookup-first operator skills**
  ([#1744](https://github.com/vig-os/devkit/issues/1744))
  - New `plugins/devkit/` plugin with eleven skills covering adoption
    (`/devkit:adopt`), the read-only state report (`/devkit:status`), every
    release-train pathway (`/devkit:release-prepare`, `-candidate`,
    `-finalize`, `-promote`, `-abandon`, `-hotfix`, `-neutral`), consumer
    upgrades (`/devkit:upgrade`) and the Rust pack audit
    (`/devkit:pack-rust`).
  - Every skill starts with a read-only state lookup and carries an explicit
    refusal table for the states that would foot-gun the verb it wraps --
    another train in flight ([#1627](https://github.com/vig-os/devkit/issues/1627)),
    a floating tag that would move backwards
    ([#1626](https://github.com/vig-os/devkit/issues/1626)), a published
    Release whose deletion tombstones the tag name
    ([#1301](https://github.com/vig-os/devkit/issues/1301)), a dirty tree,
    `dev` behind `main`. Skills wrap the canonical `just` recipes and workflow
    dispatches; they never re-implement release logic.
  - Read-only skills are model-invocable; every mutating skill sets
    `disable-model-invocation: true`, so an agent cannot infer its way into
    dispatching a release verb.
  - The plugin is versioned with devkit: `plugin.json`'s version equals
    `DEVKIT_VERSION`, and `release.yml`'s finalize step bumps and verifies
    both, so every release tag carries skills matching that release's verbs.
  - Distributed through a marketplace in this repository, not vendored into
    the consumer scaffold -- the per-repo copy is the drift model
    [#927](https://github.com/vig-os/devkit/issues/927) exists to retire.
    Pin the marketplace to your `DEVKIT_VERSION`
    (`/plugin marketplace add vig-os/devkit@X.Y.Z --sparse .claude-plugin plugins`
    then `/plugin install devkit@vigos-devkit`): an unpinned marketplace
    tracks devkit's default branch, so the skills would be the newest
    release's whatever the scaffold pins. `/devkit:status` reports the
    mismatch. Moving to a new version is remove-then-add; a repeat add is a
    no-op and `marketplace update` keeps the ref it was added with.
  - Skills that fetch the installer validate the version against
    `^[0-9]+\.[0-9]+\.[0-9]+$` in the same snippet, before the fetch, and
    resolve it as `refs/tags/<version>`. The version is read from the
    inspected repo's manifest and interpolated into a URL that is piped to
    a shell, and `curl` collapses `..` before sending, so an unvalidated
    value would reach an arbitrary repository.
  - `tests/test_devkit_plugin.py` fails when a skill names a `just` recipe or
    a workflow file that does not exist in devkit or in the scaffold.
- **Creation runbook for the `vigos-devkit-upgrade` GitHub App**
  ([#1739](https://github.com/vig-os/devkit/issues/1739))
  - New `docs/runbooks/devkit-upgrade-app.md` documents the App's grant, its
    public visibility (linking to the recorded decision in
    `vig-os/org-config`), its install targets, which org secrets carry its
    credentials, and the key-rotation procedure, including the mandatory
    `GET /app/installations` inventory sweep for a public App with no webhook
  - The scaffolded `devkit-upgrade.yml` grant header now links to the runbook
    instead of restating the permission set inline

### Changed

- **Promote-release cleanup matches the configured pre-release format**
  ([#1749](https://github.com/vig-os/devkit/issues/1749))
  - The scaffolded `promote-release.yml` cleanup job used to prune only
    `-rc*` candidate tags, so a repo on a non-default
    `DEVKIT_PRERELEASE_FORMAT` (e.g. `alpha.{N}`, #1746) never got its
    candidate tags cleaned up. The match is now derived from the resolved
    format via the new `release-version --list-pattern` CLI mode
    (`PreReleaseFormat.list_pattern` in vig-utils), reusing the format's
    existing `re.escape`/placeholder machinery rather than a second parser
  - A tag from a *previously* configured format (a mid-series switch) is
    intentionally left alone; the existing "no GitHub Release" guard is
    unchanged
  - Scope: the scaffold copy only. Devkit's own
    `.github/workflows/promote-release.yml` stays on literal `rc{N}` -- it
    sets no pre-release format and its cleanup also prunes per-arch GHCR
    `-rcN-<arch>` tags, which a format-generic matcher would not cover
- **The local branch guard is the `validate-branch-name` hook**
  ([#1760](https://github.com/vig-os/devkit/issues/1760))
  - The scaffolded `.pre-commit-config.yaml` and the flake-generated hook set
    replace pre-commit-hooks' `no-commit-to-branch` regex with a `repo: local`
    `validate-branch-name` hook; `DEVKIT_BRANCH_TYPES`, the Refs-optional set
    and `DEVKIT_WORKFLOW` now render its `--types`, `--issueless-types` and
    `--workflow` args. `release/X.Y.Z` branches now pass locally, as they did
    in CI
  - The upgrade folds every rendered shape of the old hook in a preserved
    config into the new one, reported as
    `preserved-hook-fold: no-commit-to-branch-pre-1760`. A hand-edited
    pattern is left in place and reported as
    `preserved-hook-drift: no-commit-to-branch-pre-1760`

#### Dependencies

- Update `anchore/sbom-action` from `v0.24.2` to `v0.24.3` ([#1812](https://github.com/vig-os/devkit/pull/1812))
- Update `aquasecurity/trivy` from `v0.74.0` to `v0.75.0` ([#1812](https://github.com/vig-os/devkit/pull/1812))
- Update `vig-os/sync-issues-action` from `v0.5.0` to `v0.5.1` ([#1812](https://github.com/vig-os/devkit/pull/1812))
- Lock file maintenance (pip) ([#1813](https://github.com/vig-os/devkit/pull/1813), [#1814](https://github.com/vig-os/devkit/pull/1814))

### Removed

- **Numeric `DEVKIT_UPGRADE_APP_ID` fallback in `devkit-upgrade.yml`**
  ([#1366](https://github.com/vig-os/devkit/issues/1366))
  - The workflow now reads only `DEVKIT_UPGRADE_APP_CLIENT_ID`; the legacy
    numeric secret is no longer read at all, and its deprecation warning is
    gone. Every consumer org already carries the Client-ID secret (#1365), so
    no consumer loses its App identity. The org secret can be retired in
    org-config once this release is adopted

### Fixed

- **Actionlint opt-out left a double blank line that failed yamllint**
  ([#1800](https://github.com/vig-os/devkit/issues/1800))
  - `DEVKIT_FEATURES_DISABLED=actionlint` excised the `# >>> devkit:actionlint`
    … `# <<< devkit:actionlint` block from a rendered `.pre-commit-config.yaml`
    but left the blank lines flanking it, so the two ends met as two adjacent
    blank lines — `too many blank lines (2 > 1)` under the scaffold's own
    `.yamllint` (`empty-lines: max: 1`). The excision now also drops the blank
    line immediately before the block, scoped to that one seam
  - A consumer who already hit the bug on a prior render is not repaired by a
    later upgrade: the excision is sentinel-gated and the sentinels are
    already gone from an already-excised file, so there is nothing new to
    trigger on. Fixing the double blank line by hand (or re-adding the hook
    and re-running the opt-out) clears it
- **Fresh scaffold's first commit failed `check-added-large-files` on `.devcontainer/CHANGELOG.md`**
  ([#1801](https://github.com/vig-os/devkit/issues/1801))
  - The scaffold copies devkit's own, growing `CHANGELOG.md` into
    `.devcontainer/CHANGELOG.md` (528 KB+ on `dev`), which crossed the hook's
    500 KB default. `check-added-large-files` now excludes that path; devkit's
    own repo has no `.devcontainer/` directory, so the exclude is an inert
    no-op on devkit's own commits
- **`sync-issues.yml`'s `sync` job ignored `DEVKIT_CI_RUNNER`**
  ([#1795](https://github.com/vig-os/devkit/issues/1795))
  - `resolve-toolchain` now re-exports `runner-json`, and the `sync` job routes
    `runs-on` through it (`${{ fromJSON(needs.resolve-toolchain.outputs.runner-json) }}`),
    matching `ci.yml`. A self-hosted consumer's own runner now also carries
    this daily-cron job instead of paying for it on the hosted default every
    day regardless of activity. `resolve-toolchain`'s own `runs-on` is
    unchanged (hosted default, per #1173)
- **Smoke listener's deploy job unbound from the commit-App environment**
  ([#1793](https://github.com/vig-os/devkit/issues/1793))
  - `repository-dispatch.yml`'s `deploy` job mints the commit App token but was
    missing from `render_commit_app_environment`'s render list, so a
    `--smoke-test` scaffold with `DEVKIT_COMMIT_APP_ENVIRONMENT` set left it
    reading `COMMIT_APP_CLIENT_ID`/`COMMIT_APP_PRIVATE_KEY` from org/repo
    secrets instead of the environment. It is now bound alongside the other
    token-minting jobs.
- **Sync watermark advanced past a failed push**
  ([#1757](https://github.com/vig-os/devkit/issues/1757))
  - `sync-issues.yml` saved its incremental cutoff with `if: always()`, so a
    failed `Commit and push` step still advanced it and the next run never
    regenerated the unpushed issues and PRs. The save now runs only when the
    sync succeeded and the push did not fail; a skipped push (nothing changed)
    still saves
- **Mirror mode without a release feature froze the trunk's archive silently**
  ([#1758](https://github.com/vig-os/devkit/issues/1758))
  - The `DEVKIT_SYNC_TARGET` mirror's only fold-back is the release train, so
    with `release` in `DEVKIT_FEATURES_DISABLED` it was never merged back and
    the trunk's `docs/issues/` stopped updating, with no output. The scaffold
    now prints a notice for that combination (it still proceeds)
  - The `.vig-os` and migration docs no longer claim each sync regenerates full
    state: the sync is incremental, and only `force-update` rebuilds
- **Stacked PRs ran no CI or CodeQL**
  ([#1759](https://github.com/vig-os/devkit/issues/1759))
  - `ci.yml` and `codeql.yml` filtered `pull_request` to `dev`,
    `release/**` and `main`, so a PR onto a topic branch showed no checks at
    all. Both now accept any base (`'**'`); `codeql.yml` gains the same
    concurrency group as `ci.yml`, cancelling superseded runs except on push
- **Release train deadlocked on its own Dist Check**
  ([#1745](https://github.com/vig-os/devkit/issues/1745))
  - A repo with a `bundle` recipe now rebuilds its committed `dist/` when the
    release is prepared, and the refreshed bundle rides the CHANGELOG freeze
    commit, so the release PR opens with a fresh artifact instead of failing
    Dist Check before the candidate can run. Finalize still rebuilds it. The
    detect-and-build logic moved into a shared managed action,
    `.github/actions/build-bundle`, which the `release` feature group prunes
- **`vigos.multiplexer` re-attached a window to an on-screen session**
  ([#1753](https://github.com/vig-os/devkit/issues/1753))
  - `detach-on-destroy` is now `no-detached`: killing a session switches the
    client to a detached session if one exists and otherwise closes the
    window, instead of showing a project already attached elsewhere
- **SHA-anchored release-PR check-wait in the smoke gate**
  ([#1737](https://github.com/vig-os/devkit/issues/1737))
  - The smoke listener's `wait-release-pr-ci` job could observe a complete,
    green required-check set for the release PR's *pre-push* head SHA and let
    `trigger-promote-release` dispatch `promote-release.yml` while
    `finalize`'s `sync-issues` push was still re-triggering that PR's CI --
    a timing race, not a content defect (live on the 1.17.0 train).
  - The wait now requires both a quiet release branch (no `queued`/
    `in_progress` workflow run) and a required-check read anchored by a
    `headRefOid` snapshot taken immediately before and after the query; a
    head move discards the observation instead of judging it.
  - The confirmed SHA is exposed as a job output and consumed by a new
    last-mile guard in `trigger-promote-release` that re-checks the PR head
    immediately before dispatch and fails with an explicit message on a
    mismatch, instead of a confusing downstream "checks still in progress"
    refusal.
- **Renovate vulnerability-fix coverage for smoke-test Python and Rust
  consumers** ([#1763](https://github.com/vig-os/devkit/issues/1763))
  - Renovate is the vulnerability-fix channel, but its alert rules only fire
    for dependencies an enabled manager extracts. The smoke-test overlay
    enabled `github-actions` only, and every smoke deploy overwrote a hand
    fix; it now also enables `pep621`.
  - The workspace `renovate.json` template now enables `cargo`, and the preset
    carries a `cargo` rule (`build(cargo)`) so Cargo PRs pass the commit gate.
    `renovate.json` is preserved on upgrade: existing Rust consumers add
    `cargo` by hand (see `docs/MIGRATION.md`).
  - The preset now configures `vulnerabilityAlerts` explicitly and labels
    vulnerability PRs `security`.

## [1.17.0](https://github.com/vig-os/devkit/releases/tag/1.17.0) - 2026-09-28

### Added

- **Opt-in environment binding for the commit-App token-minting jobs**
  ([#1710](https://github.com/vig-os/devkit/issues/1710))
  - The scaffolded workflows mint the commit App token from
    `COMMIT_APP_CLIENT_ID` / `COMMIT_APP_PRIVATE_KEY`, which as organization or
    repository secrets are readable by a workflow job on **any** branch. The
    commit App normally holds a branch-protection bypass, so that surface let any
    account with write access push a branch, mint the token there and write
    straight past the default branch's protection — no PR, no required checks
  - The new `.vig-os` knob `DEVKIT_COMMIT_APP_ENVIRONMENT` renders
    `environment: '<name>'` onto exactly those jobs — `sync-issues.yml` (`sync`),
    `prepare-release.yml` and `prepare-hotfix.yml` (`prepare`, `rollback`),
    `release.yml` (`rollback`), `sync-main-to-dev.yml` (`sync`), mirror mode's
    rendered `reset-sync-mirror` job — and on the reusable **callee**
    `release-core.yml`'s `finalize` job, whose two `COMMIT_APP_*`
    `workflow_call` declarations are flipped to `required: false` because an
    environment secret cannot arrive through the caller's `secrets: inherit`.
    Empty (the default) renders today's bytes exactly; the value round-trips
    across upgrades
  - Consumer prerequisites: create the environment **before** upgrading (a bound
    job auto-creates an unprotected one), give it a deployment branch policy
    admitting `main`, `release/*` and — under gitflow — `dev`, add **no required
    reviewers** (a second approval would stall the single-approval train), then
    move the secrets. `prepare-release-extension.yml` is yours: if your extension
    mints the token, add the key there yourself

- **Release-neutral lane: change `main` without cutting a release**
  ([#1676](https://github.com/vig-os/devkit/issues/1676))
  - `main` could only be written by a release, so a change that alters nothing a
    consumer receives — devkit's own `.github/workflows/**`, `tests/**`, most of
    `docs/**`, the scan-time registers — either waited for the next train or
    inflated the version for a no-op that handed every consumer an adoption PR
  - `release-neutral-open.yml` opens the PR **as the release App** (`main`
    requires one approving review and GitHub forbids authors approving their own
    PRs, so a human-authored PR there is unapprovable), and
    `release-neutral-guard.yml` proves the change is release-neutral
  - The contract is **derivation identity**: `devShells.default`,
    `devkitImage` and `devkitImageEnv` `.drv` paths must equal `main`'s, which
    proves the published artifacts cannot differ whatever the diff touched. It
    covers `direnv`/`bare` consumers too, who never pull the image
  - The comparison is **normalized**: `CHANGELOG.md` and its scaffold mirror are
    reverted to the base's copy before evaluating, so a release note — which is
    baked into the image and would move the derivation on its own — no longer
    disqualifies a change from the lane. The verdict comment reports that drift
    explicitly rather than tolerating it silently
  - Also gated: no release content in the diff (`.vig-os`, which carries
    `DEVKIT_VERSION`), the `assets/` scaffold untouched, and no release train in
    flight. A verdict comment lists the files carried
  - Supersedes [#590](https://github.com/vig-os/devkit/issues/590)'s invariant:
    `main` may now carry changes that have landed but are not yet shipped, and
    its `## Unreleased` section describes them. `sync-main-to-dev.yml` triggers
    on `push: [main]`, so those entries reach `dev` before the next freeze
  - When a lane PR touches `.vulnixignore` the guard additionally replays
    `main`'s own nightly gate, since a pin advance on `dev` clears exceptions
    that `main`'s older closure may still need

- **`prepare-release` refuses to cut a train while `dev` is behind `main`**
  ([#1680](https://github.com/vig-os/devkit/issues/1680))
  - The cut freezes `dev`'s `## Unreleased`, but `main` can carry commits `dev`
    has not received yet. Cutting while the open `chore/sync-main-to-dev-*` PR
    is still unmerged silently left those entries out of the frozen section, so
    the release shipped without describing changes it contained — invisible
    until someone went looking. Validation now refuses and names the remedy:
    merge the sync PR, then re-dispatch.
  - The guard uses the same `git rev-list --count origin/main ^origin/dev`
    comparison `sync-main-to-dev.yml` uses to decide whether to open that PR, so
    the lane that carries the commits and the lane that demands them agree by
    construction rather than by coincidence.
  - Trunk consumers are unaffected: releases cut from `main` there and
    `sync-main-to-dev.yml` is copy-excluded, so the scaffold render drops the
    step instead of shipping a comparison against a branch that does not exist.

- **Composite-action `run:` bodies are shellchecked**
  ([#1704](https://github.com/vig-os/devkit/issues/1704))
  - `actionlint` refuses a composite action outright (`unexpected key "runs" for
    "workflow" section`) and has no composite mode, so every `run:` body that
    moved out of a workflow and into `.github/actions/*/action.yml` silently lost
    its shellcheck pass — locally and in CI
  - The new `shellcheck-composite-actions` hook reproduces actionlint's own
    recipe over those bodies: each `${{ … }}` blanked to same-length underscores
    (so findings still point at the real line and column), GitHub's shell prelude
    prepended, and actionlint's exclude list passed verbatim — one lint, not two
    dialects of one. Inline `# shellcheck disable=` directives keep working
  - Scaffolded: new scaffolds and flake-hooks consumers gate their own
    composites from this release; a consumer with a preserved
    `.pre-commit-config.yaml` receives the hook on the release that adds its
    insert row. Findings are reported in `action.yml` coordinates. The first
    pass caught one real defect: an unquoted `$(id -u)` in the podman socket
    URI of `test-integration`

### Changed

- **BATS suite runs under `bats --jobs`, and a scaffold forks 65% less**
  ([#1687](https://github.com/vig-os/devkit/issues/1687))
  - `bats tests/bats/` was 6m14s of the 11m28s `Project Checks` job — the only
    job on CI's critical path — and ran serially. `init-workspace.bats` alone
    was 80% of it, so the per-file GNU-parallel branch in `just test-bats`
    (dead anyway: `parallel` was never on PATH) was the wrong axis
  - A parallel runner now rides with the bats wrapper in `nix/bats.nix` — bats
    is its only consumer and it lands on nobody's PATH — and both entry points,
    `just test-bats` and the `test-project` composite action, run
    `bats -j "$(nproc)"`. `worktree.bats` first opted out of within-file jobs,
    because its tests drove real tmux sessions against the repository's own
    sibling worktrees directory; it now drives an isolated per-test fixture repo
    instead, so it runs under `-j` and in CI like every other file
    ([#1694](https://github.com/vig-os/devkit/issues/1694))
  - `init-workspace.sh` batches its two per-file fork loops — the `chmod u+w`
    scaffold sweep, which is on the production path, and the host-side
    placeholder-substitution pass — into one `xargs` each. Rendered trees
    are byte- and permission-identical; a scaffold drops from ~680 ms to
    ~270 ms
  - `init-workspace.bats` clones `setup_file`-rendered fixtures
    (`_clone_shared`) instead of re-rendering a stock scaffold per test: 343 →
    250 script invocations per run, 300 tests unchanged

- **Placeholder substitution is scoped to the paths devkit ships**
  ([#1693](https://github.com/vig-os/devkit/issues/1693))
  - `init-workspace.sh` had two substitution paths: an image-only fast path
    reading a manifest baked into the image, and a runtime fallback that greped
    the workspace. There is now one routine, and its candidate set is the
    template-shipped paths mapped into the workspace — built the same way as the
    `chmod u+w` scaffold sweep builds its own — plus the smoke overlay's when one
    was applied
  - **A file at a path devkit does not ship is no longer rewritten.** The
    retired fallback walked the whole workspace, which in the container is the
    mounted repo — `.venv` and `node_modules` included — so any file holding a
    literal `{{ SHORT_NAME }}`, `{{ ORG_NAME }}` or `{{ GITHUB_REPOSITORY }}`
    token was substituted in place on a scaffold and again on every upgrade.
    Only paths devkit ships are reachable now. (Those three tokens are spelled
    with inner spaces throughout this entry so that the scaffolded copy of this
    changelog is not itself rewritten by the pass it describes.)
  - Reach is **unchanged** for the paths devkit does ship. A consumer file
    living at one of them that an upgrade preserves rather than overwrites —
    `README.md`, `.typos.toml`, `.pre-commit-config.yaml`, `renovate.json`, a
    consumer `flake.nix`, `.devcontainer/*` under `direnv`/`bare` — still has
    those tokens resolved, exactly as the retired manifest path resolved them
    and exactly as the `chmod u+w` sweep still reaches them. This is not a
    regression and not a change; it is the boundary being stated
  - The image no longer ships `/root/assets/.placeholder-manifest.txt` and the
    flake step that generated it is gone, together with the
    `Using build-time manifest (N files)` and
    `Warning: Manifest not found, searching at runtime (slower)` lines a
    scaffold used to print
  - Rendered output is byte- and permission-identical in all four delivery
    modes, under `--smoke-test`, and for a Node scaffold with
    `DEVKIT_LICENSE=proprietary`. A template file the consumer deleted, or one a
    mode prunes, is skipped silently

#### Dependencies

- Update `github/codeql-action` from `1c5b675` to `2892aa5` ([#1730](https://github.com/vig-os/devkit/pull/1730))
- Lock file maintenance (pip) ([#1731](https://github.com/vig-os/devkit/pull/1731))

### Fixed

- **Preserved-config hook inserts survive a disabled anchor and keep their
  rationale** ([#1725](https://github.com/vig-os/devkit/issues/1725))
  - A new scaffolded hook was inserted into a preserved `.pre-commit-config.yaml`
    after the single hook the template places immediately before it, so a consumer
    pinned below 1.17.0 with `DEVKIT_FEATURES_DISABLED=actionlint` had no anchor
    for `shellcheck-composite-actions` and lost the hook to a warning on every
    upgrade, forever — while a *fresh* scaffold with the same opt-out does ship it.
    The insert now walks every predecessor the template declares, nearest first,
    and anchors on the first one the file carries (here `shellcheck`); the warning
    is reached only when the file carries not one of them. A present anchor still
    wins, and still contributes its **sentinel** range where it has one, so an
    insert after a bracketed block lands past its closing sentinel rather than
    inside the range a feature excision deletes
  - An un-sentinelled template entry was extracted from its `- repo:` line down,
    so the prose above it — why the hook exists, what it deliberately does not
    cover — stayed in the template and the consumer's copy arrived as an
    unexplained `entry:`. The structural extraction now takes the run of
    whole-line comments directly above the entry too, stopping at a blank line, a
    non-comment line or a `# >>> devkit:` / `# <<< devkit:` sentinel, so no copy
    can swallow the previous block's text or half a sentinel pair
  - The retired-block **fold** reads the same extraction, so a replacement block
    now arrives with the template's rationale as well — which is what you want when
    a hook's form changed under you. Your own comment above the retired block is
    yours and is untouched, so an adoption PR shows the two comment blocks stacked

- **A hung release-neutral guard no longer leaves its last positive verdict
  standing** ([#1712](https://github.com/vig-os/devkit/issues/1712))
  - The job's `timeout-minutes` expiry *cancels* the job, so gate 6 — which runs
    on `!cancelled()` — was skipped: a run that proved nothing left the previous
    "This change is release-neutral" comment as the pull request's only verdict,
    and a label-event run cannot even be superseded, so nothing else would
    rewrite it. The toolchain set-up, gate 2 and the `.vulnixignore` extra now
    carry their own step budgets (10, 10 and 60 minutes, summing to less than the
    job's 90), so a hang expires a *step's* budget first and the job survives to
    report it.
  - Which raises the opposite hazard, since the runner reports a step that
    exhausted its own budget as `failure` — indistinguishable from a gate
    refusing the change, and gate 6 would have called it "**gate 2** refused it".
    A refusal is now something a gate **declares**: each of the five gates writes
    `refused=true` where it states its refusal, and gate 6 words a refusal only
    where one was declared. Every other non-green outcome — a failure with no
    declaration, a cancellation, an unrecognised value — is reported as
    infrastructure, naming the step and asking for a rerun. The outcome scan also
    no longer selects on the literal `failure`, so an unexpected outcome can no
    longer fall through to the positive verdict.

- **The release-neutral guard rewrites its verdict comment when the proof fails**
  ([#1705](https://github.com/vig-os/devkit/issues/1705))
  - Gate 6 posted the verdict under a bare `if: env.ACTIVE == 'true'`, whose
    implicit `success()` skipped it after any gate failure and on the `unlabeled`
    event. Since the verdict became a single sticky comment, the last *positive*
    verdict then stood as the pull request's only — and permanent — verdict: a
    reviewer read "This change is release-neutral" after a gate-2 refusal, or
    after the label had been pulled. The guard is not a required check, so
    nothing else contradicted it.
  - The step now runs on `!cancelled()` — never `always()`, since a run cancelled
    by a superseding head reached no conclusion — and writes one of three bodies:
    the unchanged verdict, a refusal naming the first failing step and saying
    whether that was a gate refusal or an infrastructure failure, or an
    "inactive" stub when the lane label is removed. Every gated step carries an
    `id` so gate 6 can read its outcome, the checkout and the toolchain set-up
    included: a failure there skips the gates, and `skipped` is not `failure`.
  - Deactivation is expressed by a third discriminator read from
    `github.event.label`, because the `unlabeled` payload has already dropped the
    label from the pull request's label set. It only ever *edits* an existing
    verdict, so a pull request labelled and unlabelled without being judged gets
    no comment at all; and neither non-green body reads the worktree, which after
    a failed gate 2 is still parked on the base ref.

- **The release-neutral guard no longer cancels its own in-flight run on a label
  event** ([#1698](https://github.com/vig-os/devkit/issues/1698))
  - `release-neutral-guard.yml` triggers on `labeled`/`unlabeled` as well as the
    code events, and carried one `cancel-in-progress` concurrency lane per pull
    request, undiscriminated by event. Every label event cancelled whatever run
    was in flight, including the `opened`/`synchronize` run the label had nothing
    to do with; `gh pr create --label a --label b` emits two `labeled` events
    within a second, so a pull request opened with two labels left `cancelled`
    guard runs on its head beside the eventual success.
  - Label events now get a concurrency lane of their own, keyed on
    `github.run_id`, while code events keep superseding each other. Not a single
    lane with a conditional `cancel-in-progress`: `false` queues a label event
    *behind* the in-flight run — up to a 90-minute vulnix extra — and the label
    event is precisely the one whose verdict must not be stale.
  - The trade: label runs neither cancel nor are cancelled, so a burst of
    activating label events runs the gates more than once, concurrently, instead
    of superseding — three concurrent runs is the *normal* case, since the opener
    emits `opened` plus the two `labeled` events GitHub sends for one
    `gh pr create --label`. Affordable because the gates are eval-only seconds;
    only a pull request touching `.vulnixignore` pays the vulnix extra per run.
    Accepted in exchange for never leaving a `cancelled` run behind, which every
    cancellation-based alternative reintroduces.
  - `env.ACTIVE` additionally scopes the label actions to the lane's own
    `release-neutral` label, so an unrelated relabel is a cheap
    all-steps-skipped success rather than a full gate run in a fresh lane. The
    label *set* is still read from the pull request, so an `unlabeled` event
    removing the lane label deactivates the gates as before.
  - The gate-6 verdict is now one sticky comment, found by an HTML marker and
    patched in place, instead of a fresh comment per run — a stale verdict names
    files and a changelog diff that no longer exist. It also **converges**: after
    upserting, the step deletes every marked comment but the newest, so however
    many concurrent runs posted one, the last to finish leaves exactly one
    verdict.
  - The scope report gained its missing third state. With the label-name gate, a
    relabel for something else is inactive on a pull request that *does* carry
    the lane label, where the old two-branch report claimed there was no
    `release-neutral` label at all.

- **The hotfix lane freezes `main`'s unshipped entries instead of refusing to
  start** ([#1679](https://github.com/vig-os/devkit/issues/1679))
  - `prepare-hotfix` refused to run whenever `main`'s `## Unreleased` had
    content, resting on #590's invariant that it never does. #1676 supersedes
    that invariant — `main` may now carry changes that have landed but are not
    yet shipped — and this refusal was its only mechanical blocker: the lane
    that exists for urgent security incidents would have refused every time the
    release-neutral lane had been used.
  - `validate` now classifies the section instead of refusing it and publishes
    the verdict as a `changelog_mode` job output. `prepare` freezes `main`'s
    carried entries into `## [X.Y.Z] - TBD` (`prepare-changelog prepare`) when
    there are any, and seeds an empty section (`prepare-changelog seed`) exactly
    as before when there are not. A hotfix cuts from `main`'s head, so it ships
    those changes and their entries belong in its own version section.
  - The write still lands on the **release branch only**, never on `main`, so
    rollback remains "delete the branch"; `main`'s `## Unreleased` self-clears
    when the release branch merges back, re-establishing the empty shape after
    every hotfix.
  - `release.yml`'s publish-time gate is deliberately unchanged: no empty
    sections at release time, an empty section is acceptable at
    `prepare-hotfix` time. Carried entries can therefore satisfy that gate
    without the hotfix's own fix being described — accepted, with no
    compensating check.
  - Both copies of the lane are updated: devkit's own workflow and the consumer
    scaffold's.

- **`prepare-changelog prepare` no longer deletes entries it cannot freeze**
  ([#1689](https://github.com/vig-os/devkit/issues/1689))
  - `validate` counted any line starting with `-` under `## Unreleased` as
    content, while `prepare` only moved bullets sitting under a recognised
    `### <section>` heading. A bullet written straight under `## Unreleased`
    therefore passed `validate`, and `prepare` then wrote an **empty**
    `## [X.Y.Z] - TBD`, reset `## Unreleased`, dropped the bullet and exited
    **0** with a warning. #1682's classifier picks its mode by calling
    `validate`, so it selected `prepare` on exactly the input `prepare` could
    not freeze.
  - A bare `## Unreleased` (no `###` headings at all) was worse: the body
    capture was bounded by `\n## [`, a lookahead that cannot fire when the
    separating newline is already consumed by the heading match, so the capture
    ran to end of file and **the previous release's entries were read as
    unreleased content** — `validate` reported content and `prepare`
    duplicated that release into the new version section.
  - Both commands now read one body bounded at the next `##` heading and share
    one notion of content: "has content" means "`prepare` can freeze this".
    Bullets outside a recognised `###` subsection are refused by `validate`,
    `prepare` and `seed` alike, naming every offending line and leaving the file
    untouched; `prepare` refuses when there is nothing to freeze instead of
    writing an empty section. The hotfix lane needs no change — `validate`
    exits 1, the classifier picks `seed`, and `seed` refuses the same input, so
    the lane fails closed instead of losing the entry.
  - The same guard now runs over the `## [X.Y.Z]` block `prepare` folds back in
    on a reused release branch, closing the twin of the bug: a bullet written
    straight under the version heading — the shape the hotfix runbook asks
    authors to fill in — was dropped just as silently. `validate --version`,
    the release-time gate in `release.yml` and the scaffold's
    `release-core.yml`, reads content the same way, so it no longer blesses a
    section `prepare` would empty on the next cycle.
  - A **repeated** standard heading (`### Added` twice, the normal result of a
    hand-resolved merge conflict) is refused as well. Only the first block of
    each heading was ever read, so the rest was deleted at exit 0. It refuses
    rather than merging the blocks: a repeated heading means an edit went
    wrong, and quietly stitching it back together would hide that.

- **`bats --jobs` runs on rush, keeping perl out of the image**
  ([#1708](https://github.com/vig-os/devkit/issues/1708))
  - The parallel runner that arrived with `bats -j`
    ([#1687](https://github.com/vig-os/devkit/issues/1687)) was GNU parallel,
    which is a perl script. The bats wrapper ships in the image env, so perl
    5.42.0 re-entered the image's runtime closure —
    [#1108](https://github.com/vig-os/devkit/issues/1108) had evicted it
    precisely so its CVE exception batch could be retired — carrying three
    findings the register holds no exception for (CVE-2026-4176 9.8,
    CVE-2026-13221 9.1, CVE-2026-57432 8.4). The nightly vulnix gate on `dev`
    caught it; no release carried it.
  - The runner is now [shenwei356/rush](https://github.com/shenwei356/rush),
    which bats supports natively via `BATS_PARALLEL_BINARY_NAME` (the wrapper
    sets it, so `bats -j` still needs nothing from the caller). rush is Go: no
    interpreter behind it, and the image's runtime closure drops 47 MiB.
  - A negative image test pins the eviction, which nothing had: no perl on PATH
    **and** no perl derivation anywhere in the image's store. The second half is
    the one that matters — perl was never on PATH even while it sat in the
    closure, which is where the vulnix scan looks.

### Security

- **Except the second unbound 1.26.1 CVE batch in the vulnix register**
  ([#1668](https://github.com/vig-os/devkit/issues/1668),
  [#1669](https://github.com/vig-os/devkit/issues/1669))
  - The 2026-09-24 nightly went red on both lanes on the same package as the
    day before, with two CVEs the 2026-09-23 exception did not carry:
    `CVE-2026-82717` (9.8) and `CVE-2026-81634` (7.5)
  - Not new upstream work and not a closure change: all three unbound CVEs
    were published 2026-09-16 and are fixed by the same 1.26.1 release. They
    arrived a day apart because vulnix matches on CPE and NVD analysed the
    two additions at `2026-09-23T19:50Z`/`19:51Z` — after that day's scan ran
  - Both are resolver paths (RRSet canonicalisation; CNAME synthesis on an
    upstream response), so the existing reachability finding covers them
    unchanged: the closure carries `libunbound` only, with no daemon and no
    `unbound` binary
  - Added to the existing `2026-11-04` block rather than a new one — all three
    share one death condition, the pin advance that ships unbound 1.26.1, and
    must be deleted together. The date is deliberately unchanged
  - The remediation lever shortened in the meantime: the `staging-26.05`
    backport has merged, leaving the fix one `staging` -> `nixos-26.05` cycle
    from the pinned channel rather than two branch hops

## [1.16.0](https://github.com/vig-os/devkit/releases/tag/1.16.0) - 2026-09-23

### Added

- **A preserved `.pre-commit-config.yaml` is reconciled on upgrade**
  ([#1654](https://github.com/vig-os/devkit/issues/1654))
  - #1652 made two divergences of a preserved hook config visible; this repairs
    them, with a separate evidence gate per case and nothing else in the file
    touched — global and per-hook `exclude:` patterns, ordering and comments all
    survive.
  - **Fold.** A block the template retired *because it breaks* is replaced by the
    current template's hook, gated on a **byte-identical** match against the
    historical template text. That is what proves the bytes being overwritten are
    devkit's own output: one edited byte — an extended `exclude:`, a
    Renovate-bumped `rev:` — and the fold declines, leaving the #1652 warning.
    First entry: the pre-#1170 `jackdewinter/pymarkdown` block, which breaks the
    `devkit-upgrade` commit step itself, so those repos never reach a PR where
    the warning could be read.
  - **Insert.** A hook an older tree never received is added at its template
    position, gated the way `retired_paths()` gates a prune (#1348): only when
    `DEVKIT_VERSION` predates the release that first shipped the hook, so the
    consumer never had the chance to decline it. It fires at most once per repo,
    which keeps a later hand-deletion durable (#1651), and
    `DEVKIT_FEATURES_DISABLED` is honoured first. First entry: `actionlint`
    (#1660), which reached new scaffolds only.
  - Both print a machine-readable `preserved-hook-fold:` /
    `preserved-hook-insert:` line that `devkit-upgrade.yml` lifts into the run
    summary and a dedicated adoption-PR section, and `--preview` reports the
    planned rewrite before anything is touched.
- **Consumers get the `actionlint` workflow linter, hook and label config**
  ([#1660](https://github.com/vig-os/devkit/issues/1660))
  - `actionlint` has shipped in the toolchain since #995, but the hook that runs
    it was devkit-only — so a consumer's GitHub Actions workflows were linted by
    nothing. The scaffold now carries the hook, in the same `language: system`
    form as `shellcheck` (both resolve from the flake toolchain, so both work in
    every mode).
  - New `.github/actionlint.yaml` declares the runner labels actionlint's
    built-in list does not know. It ships with the `ubuntu-26.04` /
    `ubuntu-26.04-arm` baseline: real hosted runners that actionlint 1.7.12 —
    the latest release — predates. Labels reaching `runs-on` through an
    expression (`DEVKIT_CI_RUNNER` via `fromJSON`) are invisible to actionlint
    and need no entry.
  - The config is **yours to edit**: it joins the preserve list beside
    `.yamllint` / `.pymarkdown` / `.typos.toml`, so a repo can declare its own
    literal self-hosted label and keep it across upgrades.
  - New `actionlint` group for `DEVKIT_FEATURES_DISABLED` opts out of both
    halves at once; an existing config is preserved-class and left in place.
  - Existing repos keep their preserved `.pre-commit-config.yaml` untouched: the
    new hook surfaces through the #878 template diff on upgrade, to fold in by
    hand.
- **Scan a preserved `.pre-commit-config.yaml` for retired hook blocks**
  ([#1652](https://github.com/vig-os/devkit/issues/1652))
  - A preserved file never receives template evolution (#878), so a hook *fix*
    never reaches the consumers that carry the broken block. The scaffold now
    scans preserved files against a table of blocks the template retired
    because they break, and warns with `file:line` plus a remedy.
  - First entry: the pre-#1170 `jackdewinter/pymarkdown` hook, whose
    `language: python` venv skews against the flake toolchain's interpreter and
    breaks `just precommit`, markdown commits and the `devkit-upgrade` commit
    step alike.
  - Each hit also prints one machine-readable `preserved-hook-drift:` line,
    which `devkit-upgrade.yml` lifts into the run summary and the adoption PR
    body (the `flake-bump:` channel, #1497); `--preview` reports it before
    anything is touched.
  - `docs/MIGRATION.md` carries the fold instructions for the #1170 hook.
- **`DEVKIT_LICENSE`: choose the license the scaffold ships**
  ([#1651](https://github.com/vig-os/devkit/issues/1651))
  - New `.vig-os` key: `apache-2.0` (default/empty, unchanged) | `proprietary`
    | `none`. A private repo no longer has to carry an Apache-2.0 notice that
    mislabels confidential material as openly licensed.
  - `proprietary` renders an all-rights-reserved notice, but only over an
    absent or still-untouched Apache scaffold copy — a hand-edited `LICENSE` is
    left in place with a notice, and a re-render is a silent no-op.
  - `none` manages no `LICENSE` at all, so deleting it finally sticks across
    `--force` upgrades. Neither value ever deletes an existing license file.
  - An unknown value aborts the scaffold loudly; the key round-trips like every
    other manifest knob.

### Changed

- **The `release` feature group now covers the root `CHANGELOG.md`**
  ([#1651](https://github.com/vig-os/devkit/issues/1651))
  - Only the release workflows read it, so a repo with
    `DEVKIT_FEATURES_DISABLED=release` is no longer handed a changelog it never
    writes — and a deletion is durable instead of undone by the next upgrade.
  - An existing changelog is preserved-class: left in place with a notice,
    never pruned. Devkit's own `.devcontainer/CHANGELOG.md` mirror is
    unaffected (the exclude is root-anchored).
  - The scaffolded changelog skeleton no longer carries a templated
    `## Unreleased` entry referencing an upstream devkit issue.
- **The `release` feature group now covers the release `just` recipes too**
  ([#1656](https://github.com/vig-os/devkit/issues/1656))
  - The managed `.devcontainer/justfile.gh` kept shipping its
    `[group('release')]` recipes to a repo whose release workflows the same
    group had pruned, so `just prepare-release` (and every sibling) could only
    fail at dispatch time — and after #1651 `just reset-changelog` failed even
    earlier, on a `CHANGELOG.md` the group deliberately withholds.
  - `changelog-preview`, `prepare-release`, `prepare-hotfix`,
    `finalize-release`, `promote-release`, `publish-candidate`,
    `abandon-release` and `reset-changelog` are now excised from the scaffolded
    file when `release` is disabled, so `just --list` offers only what the repo
    can actually run. The `gh-issues` / `gh-log` / `gh-branch` helpers stay.
  - The file is managed, so the excision costs nothing when the feature is on
    and clearing the key restores the recipes on the next `--force`.

#### Dependencies

- Update `github/codeql-action` from `b96794f` to `1c5b675` ([#1657](https://github.com/vig-os/devkit/pull/1657))
- Update `ubuntu` from `24.04` to `26.04-arm` ([#1658](https://github.com/vig-os/devkit/pull/1658))
- Update `astral-sh/setup-uv` from `v10.1.0` to `v10.2.0` ([#1671](https://github.com/vig-os/devkit/pull/1671))
- Lock file maintenance (pip) ([#1659](https://github.com/vig-os/devkit/pull/1659))

### Security

- **Reconcile the 2026-09-30 exception block after online re-verification**
  ([#1666](https://github.com/vig-os/devkit/issues/1666),
  [#1667](https://github.com/vig-os/devkit/issues/1667))
  - The T-7 expiry notice forced the re-verification it is designed to force.
    All five entries were accepted in the 2026-06-23 baseline triage with
    "specifics unverified offline"; this time NVD's CPE configurations,
    per-source CVSS and the nixpkgs branch contents were all checked
  - `CVE-2026-27820` is **not this product**: it is a buffer overflow in the
    Ruby `zlib` gem, whose only NVD CPE is `ruby-lang:zlib` with
    `target_sw=ruby`. vulnix matched the C zlib 1.3.2 only because 1.3.2 sorts
    below the gem's 3.0.1. It was the 9.8 of the set and is now a definitive
    false positive in the Class 1 CPE-mismatch block, on the yearly re-check
  - The remaining four are real matches and stay, but no longer share a date.
    The libmicrohttpd pair (one defect double-assigned, pure availability
    impact, and an embedded server this image never starts) expires
    `2026-10-21` because its 1.0.10 bump is already one branch hop away; the
    sqlite FTS5 pair (local vector, needs a crafted database opened and
    MATCH-queried) expires `2026-11-11` because `nixos-26.05` still ships
    3.51.2 with no 26.05 backport open
  - Every per-entry note is rewritten to the verified vector, so the register
    no longer carries a 9.8 justified by a guess

- **Drop the 18 exceptions cleared by the four-package pin advance**
  ([#1666](https://github.com/vig-os/devkit/issues/1666),
  [#1667](https://github.com/vig-os/devkit/issues/1667))
  - The weekly pin advance `21a67dc4` -> `6d663c05` ships curl 8.22.0, openssl
    3.6.4, libxml2 2.15.4 and pcre2 10.48, so the curl + openssl batch, the
    libxml2 entry and the pcre2 entry are all gone from the `dev` closure
  - All three blocks named the same exit condition and rode one lever: the
    `staging-next-26.05` iteration-7 PR, which reached `release-26.05` on
    2026-09-19 and the pinned `nixos-26.05` two days later — the one branch hop
    plus one weekly advance the 2026-09-16 re-date predicted
  - Deleted rather than renewed, four to six weeks before their `2026-10-21`,
    `2026-10-28` and `2026-11-04` expiries: the expiry grid exists so entries
    die on remediation instead of rolling forward
  - The register drops 18 entries to 15 and `vulnix-gate` stays green on `dev`.
    `main` keeps the blocks until the next release train carries the pin and
    the register over together

- **Except the unbound DNSSEC-validator advisory in the vulnix register**
  ([#1668](https://github.com/vig-os/devkit/issues/1668),
  [#1669](https://github.com/vig-os/devkit/issues/1669))
  - The NVD feed published `CVE-2026-81642` (9.8 CRITICAL) against
    `unbound-1.26.0` overnight, taking both nightly scan lanes and the release
    train's `vulnix-gate` red on a single package
  - A feed event, not a closure change: the previous night's scan was green on
    the same closures — the 2026-09-21 pin advance had already merged and been
    scanned — and the findings delta is 1 added / 0 removed / one package per
    ref, with no exception expired
  - Advancing the pin cannot clear it today: `nixos-26.05`, `staging-26.05` and
    `master` all still ship 1.26.0 with no CVE-named patch. The fix is upstream
    in 1.26.1 and its `staging-26.05` backport is still open, two branch hops
    from the pinned channel
  - Expires `2026-11-04` on its own Wednesday. The closure carries `libunbound`
    only — verified with `nix why-depends` against the built runtime closure,
    reached via podman -> gpgme -> gnupg -> gnutls, with `libgnutls-dane.so`
    its sole consumer — so there is no resolver daemon and no `unbound` binary
    for the advisory's vector to run against

## [1.15.1](https://github.com/vig-os/devkit/releases/tag/1.15.1) - 2026-09-17

### Security

- **Except the pcre2 JIT incorrect-free (CVE-2026-89161) in the vulnix
  register** ([#1645](https://github.com/vig-os/devkit/issues/1645))
  - The nightly image gate went red on both refs on 2026-09-17 from an NVD
    feed event, not a closure change: the pin is unchanged and the 2026-09-16
    scan reported no advisory at all against pcre2.
  - Only `CVE-2026-89161` crosses the gate's 7.0 threshold (7.4 MITRE / 7.8
    NIST analyst, both local-vector); the five sub-threshold siblings in the
    same batch are deliberately left out of the register.
  - pcre2 reaches the image transitively through ripgrep alone, and the fix
    (10.48) sits on `staging-next-26.05` while `release-26.05` still ships
    10.46 — the same lever the curl, openssl and libxml2 blocks wait on.
    Time-boxed to 2026-11-04; all four blocks die on that advance.

## [1.15.0](https://github.com/vig-os/devkit/releases/tag/1.15.0) - 2026-09-17

### Added

- **`DEVKIT_REFS_OPTIONAL_TYPES`: exempt a named set of commit types from the
  `Refs:` requirement** ([#1633](https://github.com/vig-os/devkit/issues/1633))
  - New `.vig-os` key — a comma-separated (whitespace-tolerant) FULL
    REPLACEMENT list of the commit types whose `Refs:` line is optional. It
    generalizes `DEVKIT_REFS_POLICY`, whose "some types exempt" case was
    hardcoded to the literal `chore`, so a repo that adds a custom type via
    `DEVKIT_COMMIT_TYPES` can now exempt exactly that type instead of
    exempting every type or none
  - Resolved identically by all three renderers — the scaffolded
    `.pre-commit-config.yaml`, the flake-generated consumer hook
    (`mkProjectShell`'s new `refsOptionalTypes` argument, read from the
    manifest by the scaffolded `flake.nix`), and CI's `resolve-toolchain`
    `refs-optional-types` output — so local and CI cannot disagree
  - Entries must be lowercase alphanumerics AND a subset of the resolved
    `DEVKIT_COMMIT_TYPES`; the scaffold and `mkProjectShell` refuse loudly,
    and CI warns and clamps to the NARROWEST exemption rather than failing
    the job — an invalid exemption list must never relax the Refs gate. The
    narrower key WINS over `DEVKIT_REFS_POLICY` (the scaffold prints a
    notice when both are set); `DEVKIT_REFS_POLICY=required` still means
    "exempt nothing"
  - Backward compatible: an absent or blank key resolves to `chore`, a
    byte-identical render for devkit and every existing consumer

- **Hotfix release lane: cut `release/X.Y.Z` from `main` without going through
  `dev`** ([#1621](https://github.com/vig-os/devkit/issues/1621))
  - New `prepare-hotfix.yml` workflow (`just prepare-hotfix X.Y.Z`): validates
    that the version is the next patch of the latest stable tag on `main` and
    that no other `release/*` train is in flight, forks the release branch at
    `main`'s head, seeds an empty `## [X.Y.Z] - TBD` section on the branch
    (never `main`, never `dev`), re-syncs the workspace mirror through the
    existing `prepare-release-extension.yml` hook and opens the draft PR to
    `main`. Rollback deletes the partial branch and nothing else. The fix
    lands via a `bugfix/N-*` PR into the release branch; candidate, final,
    promote and abandon run unchanged
  - `prepare-changelog seed X.Y.Z` inserts the empty section under an empty
    Unreleased and refuses anything else; `prepare-changelog validate
    --version X.Y.Z` checks the pending section carries content, and
    `release.yml` now gates on it so a seeded-but-unfilled section cannot
    ship. That gate reaches hotfix trains only once it has shipped through a
    normal train, since `release.yml` runs from `main`'s copy for a hotfix
  - Accepted cost: the post-promote `sync-main-to-dev` PR conflicts on
    `CHANGELOG.md` whenever `dev` is ahead; the resolution recipe and the
    runbook rules live in `docs/RELEASE_CYCLE.md` (Hotfix lane). The
    `assets/workspace/` port ships in the same release
    ([#1625](https://github.com/vig-os/devkit/issues/1625))
- **prepare-release refuses while another release branch is in flight**
  ([#1627](https://github.com/vig-os/devkit/issues/1627))
  - The `validate` job of `prepare-release.yml` (devkit and scaffold copies,
    trunk render included) now fails, listing the offenders, when any other
    `release/*` branch exists on the remote: the symmetric counterpart of the
    hotfix lane's refusal, so a regular train can no longer be cut over a
    hotfix and later reintroduce the regression or walk `:latest` backwards.
    Promote or abandon the other train first
- **promote-release refuses to move `:latest` backwards**
  ([#1626](https://github.com/vig-os/devkit/issues/1626))
  - Devkit's `promote-release.yml` `validate` job now compares the version
    against the highest published final GitHub Release (the version `:latest`
    follows) and fails before the irreversible publish when it is lower.
    No override: abandon the stale train and re-cut the fix as the next
    patch of the published line
  - The scaffold copy carries the same guard for the opt-in git floating
    tags, active only when `DEVKIT_FLOATING_TAGS` is set; release tags are
    compared after the tag prefix is stripped, and consumers without
    floating tags keep the freedom to publish a patch for an older line
- **Hotfix release lane in the consumer scaffold**
  ([#1625](https://github.com/vig-os/devkit/issues/1625))
  - `assets/workspace/.github/workflows/prepare-hotfix.yml` (Phase 2 of
    [#1621](https://github.com/vig-os/devkit/issues/1621)): the same lane in the scaffold dialect — every job runs
    on the mode-aware devkit toolchain (`resolve-toolchain` +
    `setup-devkit-toolchain`, no `uv run`), the latest-tag lookup and the
    collision check honour `DEVKIT_TAG_PREFIX`, and every checkout drops its
    git credential. `just prepare-hotfix X.Y.Z` now reaches consumers too
  - Gitflow only: copy-excluded under `DEVKIT_WORKFLOW=trunk` and pruned on a
    gitflow → trunk upgrade exactly like `sync-main-to-dev.yml` (the two now
    share one `TRUNK_EXCLUDED_WORKFLOWS` list in `init-workspace.sh`), with
    the recipe dropped from the trunk `justfile.gh`; part of the `release`
    feature group
  - The scaffold `release-core.yml` now gates on `prepare-changelog validate
    --version` (content, not just the `## [X.Y.Z] - TBD` heading), so a
    seeded-but-unfilled hotfix section cannot ship downstream
  - `zizmor.yml` baselines the managed basename for `github-app`,
    `secrets-inherit` and `unpinned-images` only; consumer runbook in
    `docs/DOWNSTREAM_RELEASE.md` (Hotfix lane)

### Fixed

- **Switching `trunk` back to `gitflow` restores the dev-branch guard**
  ([#1642](https://github.com/vig-os/devkit/issues/1642))
  - `render_workflow_model` applied the `gitflow -> trunk` retarget one way. For
    every managed file it touches that is harmless — the template overwrite
    restores the gitflow shape on the next upgrade — but `.pre-commit-config.yaml`
    is preserved, so a consumer switching back kept the trunk edits and lost the
    `(?!dev$)` clause: `no-commit-to-branch` silently stopped blocking direct
    commits to `dev` on a repo whose manifest said `gitflow`
  - The dev clause now renders from the resolved model in BOTH directions, in a
    new `render_branch_guard_model` that runs for either model and goes through
    the `precommit_render_target` resolver. Each direction's anchors stop
    matching once applied, so a re-run is a no-op and a default gitflow scaffold
    stays byte-identical to the template
  - Flake-hooks consumers were never affected: their guard comes from
    `mkProjectShell`, which reads `DEVKIT_WORKFLOW` at eval time and was already
    correct in both directions
- **Clearing a scaffold knob now restores the default render**
  ([#1640](https://github.com/vig-os/devkit/issues/1640))
  - `.pre-commit-config.yaml` is preserved across upgrades, so it accumulates
    past renders. `render_commit_types`, `render_branch_types` and
    `render_refs_policy` early-returned on an empty manifest key, which meant
    "don't touch it" rather than "restore the default": a consumer who set
    `DEVKIT_COMMIT_TYPES`, `DEVKIT_BRANCH_TYPES`, `DEVKIT_REFS_OPTIONAL_TYPES`
    or `DEVKIT_REFS_POLICY` and later CLEARED it kept the previous render
    locally while CI, which re-derives from `.vig-os` on every run, resolved
    the default — the local hook and `validate-commit-range` then disagreed.
    The scaffold-drift gate could not catch it either: it re-runs the scaffold
    and hits the same early return, so the stale file reproduces identically
  - All three renders are now unconditional and idempotent, writing the
    resolved value every run. An unset knob rewrites exactly what the template
    already ships, so a default scaffold stays byte-identical
  - `render_branch_types` gained a generic anchor. It was anchored on the
    literal stock alternation, which by construction stops matching once a
    custom set has been rendered, so the stock set could never be restored
  - New `precommit_render_target` helper refuses a **symlinked**
    `.pre-commit-config.yaml` for every in-place render, `render_workflow_model`
    included. A flake-hooks consumer's config is a `/nix/store` symlink that
    `[[ -f ]]` accepts and `sed -i` would replace with a regular file, shadowing
    the generated config with a frozen copy. Skipping costs that consumer
    nothing: their knobs reach the hook through `mkProjectShell`, which reads
    the same keys at eval time

### Security

- **Except the libxml2 2.15.4 advisory batch in the vulnix register**
  ([#1636](https://github.com/vig-os/devkit/issues/1636))
  - The 2026-09-16 nightly went red on both refs from a feed event, not a
    closure change: 8 CVEs added against libxml2 2.15.3 and nothing removed,
    on the same pin the previous night's green scan ran on. Only
    `CVE-2026-86140` crosses the gate's 7.0 threshold and takes an entry; the
    other seven score 2.9-6.9 and are deliberately left out
  - The defect is a `strcat` stack overflow in `xmlSnprintfElements`, reachable
    only while formatting a validity error for a DTD-validated document, and
    scored local-vector by both NVD (8.0) and the NIST analyst (7.8). libxml2
    is a transitive dependency here and nothing validates untrusted XML
    against a DTD
- **Re-date the curl + openssl exception block off the 2026-09-23 cliff**
  ([#1634](https://github.com/vig-os/devkit/issues/1634))
  - All 16 entries were re-verified against the 2026-09-16 scan and remain
    live findings, so none was deletable. The block moves to 2026-10-21
    because its remediation lever did not arrive on the schedule the original
    note assumed: curl 8.22.0, openssl 3.6.4 and libxml2 2.15.4 all ride the
    same still-open `staging-next-26.05` iteration, whose merge cadence
    projects past the 2026-09-21 pin advance
  - Holding the original date would most likely have lapsed the block on
    09-24, and `check-expirations` runs in `ci.yml` as well as the nightly
    lanes, so a lapse takes every open PR red. All three blocks now share one
    exit condition and should be deleted together on the advance that ships
    the fixed versions

## [1.14.1](https://github.com/vig-os/devkit/releases/tag/1.14.1) - 2026-09-14

### Changed

#### Dependencies

- Update `github/codeql-action` from `cdf488f` to `b96794f` ([#1616](https://github.com/vig-os/devkit/pull/1616))
- Update `astral-sh/setup-uv` from `v10.0.1` to `v10.1.0` ([#1617](https://github.com/vig-os/devkit/pull/1617))
- Lock file maintenance (pip) ([#1618](https://github.com/vig-os/devkit/pull/1618))

### Security

- **Except the curl 8.21.0 and openssl 3.6.3 advisory batches in the vulnix
  register** ([#1614](https://github.com/vig-os/devkit/issues/1614),
  [#1615](https://github.com/vig-os/devkit/issues/1615))
  - The NVD feed picked up both projects' fix-release advisory batches in the
    2026-09-11 → 2026-09-12 window, taking both nightly scan lanes and the
    release train's `vulnix-gate` red: 16 findings score >= 7.0 and are now
    excepted (9 curl, 7 openssl), one falls below the gate's threshold
  - A feed event, not a closure change: the previous night's scan was green on
    the same pin, and the findings diff is 16 added across exactly two
    packages / 0 removed, with no expired exception involved
  - Advancing the pin cannot clear them today — all 16 are fixed in curl
    8.22.0 / openssl 3.6.4, both merged to `staging-26.05` and riding the open
    `staging-next-26.05` iteration-7 PR toward `release-26.05`, not yet in the
    pinned `nixos-26.05`
  - Every entry was verified online against the upstream security pages: all
    are real product+version matches, rated Low/Moderate by curl and openssl
    themselves against NVD's 7.4–9.8; all nine curl defects are client-side
    (two not even compiled into the nixpkgs build), and the openssl set is
    CMP/CMS/DTLS/QUIC surface the image never exercises
  - Expires `2026-09-23`, taking the early-slot Wednesday the rsync block
    freed on the staggered grid, because this block's lever moves soonest: the
    review lands the Wednesday after the 2026-09-21 weekly pin advance, so the
    block should die on remediation rather than be renewed

## [1.14.0](https://github.com/vig-os/devkit/releases/tag/1.14.0) - 2026-09-07

### Added

- **`DEVKIT_DEV_PROFILE_PATH`: keep the CI dev-shell gcroot across ephemeral
  self-hosted jobs** ([#1601](https://github.com/vig-os/devkit/issues/1601))
  - In `direnv` mode, `setup-devkit-toolchain` realises the repo's dev-shell
    into a Nix profile under `$RUNNER_TEMP` — a gcroot that dies with the job.
    Correct on a hosted runner, wrong on an ephemeral self-hosted one, whose
    `/nix/store` persists: nothing roots the closure between jobs, so the host's
    `nix.gc` collects it and every run re-realises the dev-shell. Measured on a
    heavy dev-shell: a 26 s toolchain step becoming 180–237 s, in each of the
    three lanes that run per CI run
  - The new optional `.vig-os` key names an absolute, persistent, runner-writable
    path for that profile. `resolve-toolchain` reads and vets it and emits a
    `dev-profile-path` output; the `lint`, `test` and `commit-checks` lanes —
    the ones `DEVKIT_CI_RUNNER` can move onto your runner — plumb it into the
    toolchain action's new `dev-profile-path` input
  - A value that could never persist (relative, or inside the runner's
    `_work`/`_temp` tree) is refused at resolve time, before any lane realises a
    dev-shell; a path the host cannot create or write fails the toolchain step
    itself. Neither falls back silently — a job-scoped gcroot is
    indistinguishable from the bug
  - Absent or empty (the shipped default) keeps `$RUNNER_TEMP/devkit-dev-profile`
    byte for byte, so hosted and self-hosted consumers alike are unchanged. The
    key round-trips a `--force` upgrade like the other manifest knobs. See
    [Keep the dev-shell gcroot across ephemeral self-hosted jobs](docs/MIGRATION.md#keep-the-dev-shell-gcroot-across-ephemeral-self-hosted-jobs)

- **`vigos.multiplexer`: org tmux keybindings and terminal defaults**
  ([#1605](https://github.com/vig-os/devkit/issues/1605))
  - The module set five options and no keybindings, so every consumer
    re-derived the same `extraConfig` — and a host running it bare (a shared
    remote development guest, a devcontainer) got none of it. `prefix + X`,
    kill the current session, is the concrete case: unbound in stock tmux, so
    a habit built on one machine silently did nothing on the next
  - `programs.tmux.terminal` now defaults to `tmux-256color`; home-manager's
    default is `screen`, which advertises 8 colors and no italics. Everything
    the org ships that draws color — starship, neovim, delta, lazygit,
    `gh-dash` — was rendering degraded the moment it ran inside tmux, on every
    host. A `terminal-overrides` line adds truecolor on top
  - New bindings: `prefix + X` kills the session behind a confirm prompt;
    splits and new windows inherit the pane's cwd; `v`/`y` in copy mode match
    the module's own vi `keyMode`; `h`/`j`/`k`/`l` select panes. New settings:
    `renumber-windows`, `focus-events`, `set-clipboard` (OSC 52 — a yank on a
    remote host reaches the local clipboard with no X forwarding),
    `detach-on-destroy off`, and per-session terminal titles
  - Two behaviour changes for a host already enabling the module: `prefix + l`
    is now `select-pane -R` rather than `last-window`, and a client whose
    session is destroyed switches to another live session instead of dropping
    to a shell (it still detaches if that was the last session). Everything
    else is additive or a `mkDefault` a bare assignment overrides
  - The block lands before any `lib.mkAfter` definition and tmux takes the
    *last* binding of a key, so a consumer takes a key back through
    `programs.tmux.extraConfig = lib.mkAfter …` — the same seam `vigos.sesh`
    already uses for `bind o`

### Changed

- **CI cancels superseded runs instead of letting them burn runner slots**
  ([#1602](https://github.com/vig-os/devkit/issues/1602))
  - `ci.yml` carried no `concurrency` block, so a force-push or a rapid
    follow-up push left the previous run's every lane — lint, test,
    commit-checks, scaffold-drift, summary — running to completion for a commit
    that no longer matters. Wasted billed minutes on a hosted runner; worse on a
    self-hosted consumer with a small fixed slot pool, where the stale run holds
    the slots and the replacement run queues behind its own predecessor
  - Runs are now grouped per workflow and per ref, so a superseded
    `pull_request` or `workflow_dispatch` run is cancelled while distinct refs
    (other PRs, dispatches on other branches) stay independent. Consumers pick
    this up through the normal adoption PR; a hand-added block was never an
    option, since `ci.yml` is a managed file and the edit failed `scaffold-drift`
  - The cancel is conditioned on the event not being `push`: neither trigger is
    `push` today, but a deploy gating on the exact-commit CI run stays
    satisfiable if one is ever added
  - Existing gate semantics are unchanged: a cancelled run cannot green the
    required check (the summary job already trips on `cancelled`), and the
    release-PR CI gate evaluates only the latest run per check name, so a
    superseded run cannot refuse a branch that is green

#### Dependencies

- Update `cachix/cachix-action` from `5f2d7c5` to `38b0826` ([#1607](https://github.com/vig-os/devkit/pull/1607))
- Update `vig-os/commit-action` from `v0.3.2` to `v0.3.3` ([#1608](https://github.com/vig-os/devkit/pull/1608))

### Fixed

- **The scaffolded upgrade workflow now trusts your flake's own `nixConfig`**
  ([#1599](https://github.com/vig-os/devkit/issues/1599))
  - `devkit-upgrade.yml` installed Nix with only `experimental-features`, so a
    repo whose `flake.nix` declares `nixConfig.extra-substituters` had them
    ignored on both Nix legs of the job — `install.sh`'s `nix flake update` and
    the `nix develop` commit — each printing a `warning: ignoring untrusted
    flake configuration setting` pair and resolving the dev-shell against
    `cache.nixos.org` alone
  - The installer step now carries the same four settings
    `setup-devkit-toolchain` has always passed (`accept-flake-config` plus the
    vig-os Cachix substituter and its public key), so the two Nix entry points
    a consumer repo has behave identically
  - Unchanged: the image's baked `nix.conf` still does not set
    `accept-flake-config`. That
    ([#773](https://github.com/vig-os/devkit/issues/773)) was about trusting a
    *foreign* flake run inside the container; this is a per-runner setting in a
    job that evaluates the consumer's own repo flake and nothing else
  - Consumers pick this up on their next adoption PR; no repo-side edit is
    needed

### Security

- **Exception register reconciled against the 2026-09-07 pin advance — the
  rsync block deleted, nothing renewed**
  ([#1592](https://github.com/vig-os/devkit/issues/1592),
  [#1593](https://github.com/vig-os/devkit/issues/1593))
  - The weekly pin advance `c5c4a43b` → `c25784012c`
    ([#1609](https://github.com/vig-os/devkit/pull/1609)) ships rsync 3.5.0, so
    every one of the 17 advisories from the 2026-09-01 batch — the 8 excepted
    in `.vulnixignore` and the 9 below the gate's CVSS 7.0 threshold — is gone
    from the image closure. The block is deleted (tombstoned) 16 days before
    its 2026-09-23 expiry: the "dies on remediation" exit its own note asked
    for, and the reason it was placed earliest on the staggered grid
  - Verified against the first scan on the new closure (run 34108767776, dev
    lane): 17 findings removed, 0 added, no other package touched. The
    remaining 14 entries each still match a live finding and stand unchanged on
    their staggered Wednesdays — none renewed, none re-dated

- **`.trivyignore` retired to an empty register — the last three Debian-era
  exceptions removed** ([#512](https://github.com/vig-os/devkit/issues/512),
  [#564](https://github.com/vig-os/devkit/issues/564),
  [#805](https://github.com/vig-os/devkit/issues/805))
  - All three surviving blocks — the `gh` Go-stdlib `CVE-2026-42504`, the
    `jwt-token` secret-scan false positive and the Debian jq pair
    `CVE-2026-32316`/`CVE-2026-40164` — were written against the Debian
    `:latest` image, whose Trivy job left with the Debian path
    ([#642](https://github.com/vig-os/devkit/issues/642)). The Nix image
    inherited the file but none of the findings
  - Confirmed by scanning the current image with **no ignore file** (trivy
    0.72.0, `vuln,secret`, HIGH/CRITICAL/MEDIUM, closure built from the
    `c25784012c` pin): 63 unique vulnerabilities, zero secret findings, none of
    the three excepted IDs among them. The Nix image's Go binaries are built on
    stdlib 1.26.7 (past the 1.26.4 the block awaited), it ships jq 1.8.2 with
    no dpkg DB to match Debian's 1.6, and it has no `/opt/pre-commit-cache`
  - The file itself stays as the seam for genuine Nix-image Trivy findings and
    secret false positives; with no entries there is nothing left to expire

## [1.13.0](https://github.com/vig-os/devkit/releases/tag/1.13.0) - 2026-09-01

### Added

- **A `vigos.sesh` project can now open with its own window layout**
  ([#1583](https://github.com/vig-os/devkit/issues/1583))
  - `layout.windows` chose *which* windows a session got, but the choice was
    global: every seed in `sessions` opened identically, so a repo with no
    pull-request workflow still started a dashboard window on a permanently
    empty view, and a docs repo still got a git TUI it had no use for. The only
    escape was disabling the module and hand-writing `sesh.toml`, discarding the
    whole layout mechanism to change one window
  - `vigos.sesh.layout.profiles` takes named window sets and a session's new
    `layout` field selects one; `default` remains `layout.windows` and cannot be
    redefined, so there is one home for the default set rather than two that can
    disagree
  - Delivery is sesh's own config rather than a new mechanism: a session with a
    profile emits `startup_command = "sesh-layout <profile>"`, which sesh
    resolves ahead of `[default_session]`, so a session naming no profile stays
    bare and inherits the default. `sesh-layout` takes the profile as an
    argument and stays a single binary — consumers probe for it by name to
    detect a provisioned host
  - A session naming an undefined profile fails at eval, listing the valid
    names, rather than producing a `sesh.toml` whose sessions die at connect
    time far from the definition that caused it
  - Backward compatible: with `profiles` empty and no session setting `layout`,
    the generated `sesh.toml` and layout script are unchanged
- **`vigos.sesh` can now open projects on remote hosts**
  ([#1585](https://github.com/vig-os/devkit/issues/1585))
  - `vigos.sesh.remotes` declares a project × host × path inventory (`host` is
    an `~/.ssh/config` alias — no connection details in the module); it renders
    to `remotes.tsv` beside `sesh.toml` only when populated, so the empty
    default is a bit-for-bit no-op
  - The picker gains a runner stage that appears only when a project has more
    than one location; the last-used runner is remembered and pre-selected, so
    `Enter Enter` reconnects wherever the session was left running
  - New `sesh-remote-connect` attach-or-creates over SSH (`tmux new -A`),
    probing capability in the same round trip: `sesh-layout` on the remote
    PATH gives the full standard layout, bare tmux a persistent blank session,
    and neither a plain login shell after an explicit warning — no per-host
    capability flags to go stale
  - `vigos.sesh.remoteTerminal` opens the ssh client in its own terminal
    window when picking a remote from inside tmux (a remote tmux must not nest
    in the local popup); the null default uses a local tmux window instead, so
    no personal terminal is baked into the module
- **`vigos.ghdash` now follows the project you are in and takes per-project
  section profiles** ([#1586](https://github.com/vig-os/devkit/issues/1586))
  - New `gh-dash-repo [profile]` launches the dashboard scoped to the repo of
    the launch directory (derived from `origin` — nothing is declared per
    project and no file lands in project repos); outside a GitHub repo it
    falls back to the `repoFilters` scope, so it is always valid
  - `vigos.ghdash.profiles` names alternative section sets (a team repo wants
    review queues a solo repo has no use for); filters are written scope-free
    and the module appends the launch-time scope, so a profile cannot silently
    ship unscoped. A `vigos.sesh` layout profile can point its dashboard
    window at `gh-dash-repo <name>`, so selection rides the session entry that
    already identifies the project
  - Backward compatible: `programs.gh-dash.settings` is unchanged, bare
    `gh-dash` keeps the `repoFilters` scope, and a per-repo scope is cheaper
    than the widened filter it replaces
- **A `vigos.ghdash` profile can now filter its issues view separately**
  ([#1595](https://github.com/vig-os/devkit/issues/1595))
  - A profile named one section list and the wrapper wrote it to both views,
    but PR and issue queues are not filtered alike: the qualifiers that make a
    PR profile useful (`review-requested:@me`, `draft:false`) either do not
    apply to issues or mean something else, so a profile written for pull
    requests landed a permanently empty section under Issues — the only escape
    was writing the profile down to what both views understand
  - A profile may now be `{ prSections; issuesSections; }` instead of a bare
    list, with `issuesSections = [ ]` leaving the issues view empty rather
    than wrong; issue filters are scope-free and get the launch-time scope
    exactly as PR ones do
  - The `default` profile keeps a consumer-set
    `programs.gh-dash.settings.issuesSections` instead of overwriting it —
    those sections carry the scope their author chose, and one that wants to
    follow the launch repo writes the `__GH_DASH_SCOPE__` placeholder itself.
    Since the `prs` window of a `vigos.sesh` layout runs `gh-dash-repo`, that
    was the launch path where the setting silently disappeared
  - Backward compatible: a bare list still means both views, so every profile
    written against #1586 renders byte-identically
- **CI now guards `homeManagerModules` on home-manager master + nixos-unstable**
  ([#1589](https://github.com/vig-os/devkit/issues/1589))
  - The `vigos.*` home modules are exported as paths and evaluated against
    whatever nixpkgs and home-manager the consumer supplies, but devkit only
    tested the stable side of that contract — an option rename on home-manager
    `master`, or an unstable nixpkgs change under a module default, surfaced as
    a consumer eval break after a lock bump, downstream
  - A new eval-only `nixosConfigurations.ci-hm-unstable` wires the full module
    set (every `enable` on) through the NixOS-module tier —
    `home-manager.users.<name>`, the wiring the production consumer runs — on
    home-manager `master` + `nixpkgs-unstable`, and a blocking Tier-0 test
    forces its toplevel drvPath; nothing is built
  - The weekly `update-nixpkgs-unstable` cron now bumps the new
    `home-manager-unstable` input alongside `nixpkgs-unstable`, so a
    master-side break surfaces on that PR's CI, inside devkit's release gate,
    before any consumer lock bump

### Changed

#### Dependencies

- Update `@devcontainers/cli` from `0.88.0` to `0.89.0` ([#1582](https://github.com/vig-os/devkit/pull/1582))

### Security

- **Except the rsync 3.5.0 advisory batch in the vulnix register**
  ([#1592](https://github.com/vig-os/devkit/issues/1592),
  [#1593](https://github.com/vig-os/devkit/issues/1593))
  - The NVD feed published 17 new CVEs against `rsync-3.4.4` overnight, taking
    both nightly scan lanes and the release train's `vulnix-gate` red; 8 score
    >= 7.0 and are now excepted, the other 9 fall below the gate's threshold
  - A feed event, not a closure change: the previous night's scan was green on
    the same pin and the findings diff is 17 added / 0 removed / no other
    package touched, so no exception had expired and nothing in this repo
    caused it
  - Advancing the pin cannot clear them today — all 17 are fixed in rsync
    3.5.0, whose 26.05 backport reached `staging-next-26.05` on 2026-08-29 but
    not yet `release-26.05` or the pinned `nixos-26.05`
  - Expires `2026-09-23`, its own early slot on the staggered grid because this
    block's lever moves soonest: it should die on the pin advance that ships
    3.5.0 rather than be renewed. Six of the eight defects are `rsyncd`
    daemon-only and this image never starts a daemon; the remaining two need
    the user to point rsync at a hostile peer

## [1.12.0](https://github.com/vig-os/devkit/releases/tag/1.12.0) - 2026-08-31

### Added

- **`poppler-utils` joins the `docs` capability module**
  ([#1573](https://github.com/vig-os/devkit/issues/1573))
  - `modules = [ "docs" ]` shipped `typst`/`typstyle` — the *writing* side only;
    with no `pdftotext`/`pdftoppm` on PATH there was no CLI path from a PDF to
    text, and an agent's file reader (which shells out to `pdftoppm` to render a
    page) could not open a PDF at all, in repos whose corpus is largely vendor
    PDFs
  - the module now also carries `poppler-utils` (~140 MB closure); OCR stays
    deliberately out — `tesseract` (1.11 GB) and `ocrmypdf` (1.68 GB) would
    charge every `docs` consumer an order of magnitude more for a capability
    most never use
  - `modules = [ ]` consumers are unaffected, per the zero-cost-when-unused
    property

### Changed

#### Dependencies

- Update `anchore/sbom-action` from `v0.24.0` to `v0.24.2` ([#1576](https://github.com/vig-os/devkit/pull/1576))
- Update `github/codeql-action` from `db488dd` to `cdf488f` ([#1575](https://github.com/vig-os/devkit/pull/1575))
- Lock file maintenance (pip) ([#1577](https://github.com/vig-os/devkit/pull/1577))

### Fixed

- **The `pymarkdown` hook no longer rewrites document meaning in `fix` mode**
  ([#1574](https://github.com/vig-os/devkit/issues/1574))
  - the generated hook runs `pymarkdown -c .pymarkdown fix`, so an enabled rule
    is permission to rewrite the file; three fixers are unsafe on the ordinary
    idiom of a fenced code block indented inside an ordered list item — `md031`
    dumps the second of two consecutive in-list fences to column 0 and still
    exits "success", `md029` renumbers deliberate continuation numbering (and
    collides with `md031` into a `BadPluginFixError` that aborts the whole run),
    and `md046` deletes fence markers along with their language tags
  - `pyml` pragmas gate `scan` but not `fix`, so there was no per-site opt-out,
    and the hook's modify-and-fail loop makes re-add + re-commit the reflex that
    lands such a rewrite as an unreviewed "lint fix"
  - the scaffolded `.pymarkdown` now ships `md029`, `md031` and `md046`
    disabled, with the rationale in `.pymarkdown.config.md`, the trap recorded
    in the `nix/hooks.nix` hook comment, and the adoption note in
    `docs/MIGRATION.md` (`.pymarkdown` is preserved, so an existing consumer
    adds the three entries by hand)
  - all three reproduce on the pinned 0.9.23 and on upstream 0.9.39
    (jackdewinter/pymarkdown#1672/#1673/#1674), so a pin bump is not the remedy:
    `tests/test_pymarkdown_fix_safety.py` re-runs the reproducers against
    whatever version the flake pins

## [1.11.1](https://github.com/vig-os/devkit/releases/tag/1.11.1) - 2026-08-26

### Changed

#### Dependencies

- Update `github/codeql-action` from `ff2f1c6` to `db488dd` ([#1559](https://github.com/vig-os/devkit/pull/1559))
- Lock file maintenance (pip) ([#1560](https://github.com/vig-os/devkit/pull/1560))

### Fixed

- **The pinned `nixpkgs` rev now advances automatically every week**
  ([#1565](https://github.com/vig-os/devkit/issues/1565))
  - Renovate's `nix` manager — the documented mechanism — never opened a
    `flake.lock` PR (beta manager, detects no flake inputs here, lock-file
    maintenance needs a `nix` binary the hosted app does not run), so the pin
    only ever advanced by hand and expiring security exceptions were re-reviewed
    against an unchanged closure
  - a new scheduled workflow (`update-nixpkgs.yml`, Mondays 04:30 UTC +
    `workflow_dispatch`) runs `nix flake update nixpkgs` and opens a PR to
    `dev`, mirroring the proven `update-nixpkgs-unstable` pattern; full PR CI
    (closure rebuild included) remains the merge gate
  - `docs/CONTAINER_SECURITY.md` (§1, §4 and the Wednesday expiry-grid
    derivation) now describes the mechanism that actually runs
- **Scaffolded repos no longer emit Claude Code session-link attribution**
  ([#1562](https://github.com/vig-os/devkit/issues/1562))
  - cloud sessions (claude.ai/code, remote agents) read only committed repo
    settings, and `attribution.sessionUrl` defaults to `true` — a separate gate
    from `includeCoAuthoredBy` — so commits and PR bodies leaked
    `claude.ai/code/session_…` links even in repos that already suppressed the
    Co-Authored-By trailer
  - the workspace template now ships a managed `.claude/settings.json`
    (regenerated on upgrade) with `attribution` emptied, `sessionUrl: false`
    and `includeCoAuthoredBy: false`; devkit's own repo settings carry the
    identical block, drift-gated by test

### Security

- **Security exception register reconciled against the advanced nixpkgs pin —
  14 entries deleted, none renewed**
  ([#1563](https://github.com/vig-os/devkit/issues/1563),
  [#1564](https://github.com/vig-os/devkit/issues/1564))
  - the pin advance `531670d8` → `f4f69867`
    ([#1568](https://github.com/vig-os/devkit/pull/1568)) cleared four whole
    `.vulnixignore` blocks ahead of the 2026-09-02 anchor expiry: podman
    `CVE-2026-57231` (5.8.6 ships the fix), the five unbound 1.25.1 CVEs
    (1.26.0), and both libssh2 blocks (`CVE-2026-58050` + the four 6603x CVEs,
    now patched in-derivation); the NVD CPE correction also retired the three
    git Jenkins-plugin false positives
  - every deletion verified against the first scan on the new closure
    (run 32969211536, both refs green); remaining blocks
    (glibc, fzf, lower-reachability, shellcheck) stand unchanged on their
    staggered Wednesdays

## [1.11.0](https://github.com/vig-os/devkit/releases/tag/1.11.0) - 2026-08-20

### Added

- **A security exception now gives seven days' notice before it fails
  everything** ([#1552](https://github.com/vig-os/devkit/issues/1552))
  - `check-expirations` runs in all PR CI, in pre-commit, in both nightly scan
    lanes and in the release train, so one lapsed block reds every open branch
    at once — three times in two months
    ([#1260](https://github.com/vig-os/devkit/issues/1260),
    [#1481](https://github.com/vig-os/devkit/issues/1481),
    [#1547](https://github.com/vig-os/devkit/issues/1547)) — with no prior
    signal, even though every date had been chosen deliberately weeks earlier
  - `check-expirations` gains `--warn-days N` (emit `::warning::` annotations
    for entries falling due within N days, exit code untouched) and `--json`
    (emit the `expired`/`expiring` classification on stdout). The flags compose,
    and they keep the utility the single parser of the `Expiration:` grammar —
    no caller re-implements it
  - The nightly `security-scan` gains a third, non-failing issue class: one
    deduplicated notice per scanned ref per distinct upcoming expiry date,
    titled `Security exception register (<ref>): exceptions expire <date>`,
    covering `.vulnixignore`, `.trivyignore` **and**
    `.github/dependency-review-allow.txt`
  - The step runs *before* the blocking validation step, so an already-red
    register still reports what is coming next, and it is `continue-on-error`
    so a missed notice can never turn a green scan red
  - Seven days is one expiry-grid period: dates land on a Wednesday, so the
    notice does too, one full Renovate cycle ahead of the red. The issue body
    spells out that a renewal is a re-verification, not a date bump — read the
    findings delta, delete what the pin advance cleared — because the notice
    deliberately arrives before that data exists
  - Default behaviour is unchanged: no existing call site, exit code or output
    moves

- **A failed `devkit-upgrade` now leaves a tracking issue in the consumer repo**
  ([#1530](https://github.com/vig-os/devkit/issues/1530))
  - The adoption branch only reaches the remote in the publish step, so a
    failure before it (version resolve, scaffold run, in-shell commit) was
    visible only as a red scheduled run — and the consumer's `DEVKIT_VERSION`
    then stopped moving, silently, week after week
  - A new `report` job files **one** issue per repo carrying the run URL, the
    failing step (read off the run's own job records) and the pinned vs target
    version; every repeat failure comments on that same issue, and the next
    fully green run closes it with a link to the green run
  - Not a revert of [#1405](https://github.com/vig-os/devkit/issues/1405): that
    dropped the per-adoption issue on the **success** path, where the bot PR is
    the artifact. This one exists only where there is no artifact
  - Reporting is best-effort by design: the `issues: write` grant is minted as
    a **separate**, `continue-on-error` token, so an App installation that
    never received it degrades to a warning instead of turning a working
    upgrade red. Grant `issues: write` to the devkit-upgrade App to switch
    reporting on

### Changed

- **Security-exception expiries are staggered across distinct Wednesdays**
  ([#1553](https://github.com/vig-os/devkit/issues/1553))
  - 29 of the 33 live exception entries expired on the same day, `2026-09-02`:
    24 in `.vulnixignore` (7 blocks), 4 in `.trivyignore` (3 blocks) and the
    one `.github/dependency-review-allow.txt` entry. One stalled review on that
    date would have taken every open PR's CI, both nightly `security-scan`
    lanes and the release train red at once — the cliff that
    `docs/CONTAINER_SECURITY.md` already warns about ("stagger across weeks,
    not weekdays")
  - Each block now owns a distinct Wednesday, spread by week-multiples and
    ordered by how soon its remediation lever can move: podman keeps
    `2026-09-02` as the anchor (weekly re-check, backport open), then unbound
    `09-09`, the libssh2 6603x batch `09-16`, libssh2 `CVE-2026-58050` `09-23`,
    the lower-reachability batch `09-30`, fzf `10-07` and glibc `10-14` (no
    rev-advance lever exists, so it takes the longest window). The
    `.trivyignore` blocks follow at `10-21`/`10-28`/`11-04` and the
    dependency-review allow-list at `11-11`, keeping that register's review off
    the vulnix weeks
  - The Class-1 CPE-mismatch block keeps its yearly `2027-06-23`
  - Scheduling only: no risk assessment was re-opened and no entry was added or
    removed. Every re-dated block records the move and its justification in the
    register's own note style

#### Dependencies

- Update `github/codeql-action` from `5595cca` to `ff2f1c6` ([#1524](https://github.com/vig-os/devkit/pull/1524))
- Update `aquasecurity/trivy` from `v0.73.0` to `v0.74.0` ([#1525](https://github.com/vig-os/devkit/pull/1525))
- Update `cachix/install-nix-action` from `v31.11.0` to `v31.11.1` ([#1525](https://github.com/vig-os/devkit/pull/1525))
- Update `astral-sh/setup-uv` from `v9.0.0` to `v10.0.1` ([#1526](https://github.com/vig-os/devkit/pull/1526))
- Lock file maintenance (pip) ([#1527](https://github.com/vig-os/devkit/pull/1527), [#1556](https://github.com/vig-os/devkit/pull/1556))

### Fixed

- **`just doctor` no longer calls a tilde signing-key path incomplete**
  ([#1546](https://github.com/vig-os/devkit/issues/1546))
  - `user.signingkey = ~/.ssh/<key>.pub` is a working SSH-signing setup — git
    expands the leading `~/` when it consumes the value — but the readability
    guard tested it with `test -r`, which performs no tilde expansion, so a
    correctly configured host was told its signing was `incomplete`
  - The guard now expands a leading `~/` against `$HOME` before the test, in
    both the devkit `justfile` and the scaffolded `assets/workspace/justfile`.
    The `PASS` line still reports the raw value, so it keeps mirroring
    `git config`

- **A nightly security scan that fails before the gate now files a tracking
  issue too** ([#1548](https://github.com/vig-os/devkit/issues/1548))
  - The issue-opening step was guarded on `steps.vulnix-gate.outcome ==
    'failure'` — an outcome that is *empty* whenever an earlier step fails. An
    expired `.vulnixignore` register, a failed closure build or a vulnix crash
    therefore produced a red run and nothing else, on a workflow whose whole
    point is that a scheduled run has no other signal
  - It fired for real on 2026-08-20: an expired block failed the job's first
    step on both lanes and surfaced nowhere
    ([#1547](https://github.com/vig-os/devkit/issues/1547))
  - The guard is now `failure()` alone, and the two failure classes carry
    distinct titles that dedup independently per ref: a red gate keeps its
    existing title, while a pre-gate failure files *run failed before the vulnix
    gate* and names the failing step, read off the run's own job records
    (`actions: read`). A pre-gate failure means the closure went **unscanned**,
    not clean — the body says so
- **Release CI gate now counts only the latest run of each check**
  ([#1522](https://github.com/vig-os/devkit/issues/1522))
  - The gate counted **every** FAILURE entry in the release PR head SHA's
    `statusCheckRollup`. A superseded workflow run leaves its check runs
    attached to that same SHA, so the gate refused a branch `gh pr checks` —
    which keeps only the latest run per name — reported green. During the
    1.10.0 train that forced deleting the superseded run to proceed
    ([#1516](https://github.com/vig-os/devkit/issues/1516))
  - All six copies of the gate now group the rollup by check name and evaluate
    the most recent run of each: devkit's `release.yml` and `promote-release.yml`
    (validate and merge), and the consumer `release-core.yml` and
    `promote-release.yml` (validate and merge). A re-run still in flight is the
    latest, so it holds the gate open as before, and a genuinely failing latest
    run still blocks
- **Release CI gate now reads commit-status results**
  ([#1538](https://github.com/vig-os/devkit/issues/1538))
  - The gate classified every `statusCheckRollup` entry by `.conclusion`, a
    field only Checks-API entries carry. A commit status reports `state`
    instead, so it always landed in the pending bucket and held the gate open
    **forever**: a red status could never block, a green one never stop
    counting as pending
  - All six copies now classify each entry on a normalized verdict that falls
    back from `.conclusion` to `.state`: `FAILURE`/`ERROR` block,
    `PENDING`/`EXPECTED` wait, `SUCCESS` counts as a passing check. Checks-API
    entries are unaffected — an in-progress one still resolves to null and
    counts as pending
  - Latent today (nothing in the org publishes commit statuses); it becomes
    live the day a consumer adopts a tool that reports through the status API
- **`just gh-issues` CI column now shows the live re-run, not the failure it
  supersedes**
  ([#1539](https://github.com/vig-os/devkit/issues/1539))
  - The PR table's latest-per-name check dedup keyed recency on `completedAt`,
    which is null while a re-run is in flight: the live run ranked as the
    *oldest* run of its name, so the column reported the superseded FAILURE
    during exactly the window someone watches a re-run
  - Recency is now keyed on `startedAt` (set at creation, never null) with a
    `createdAt` fallback for commit statuses, matching the release CI gates
    ([#1522](https://github.com/vig-os/devkit/issues/1522)). Display-only — the
    table is not a gate
- **`just gh-issues` CI column now reads commit-status results**
  ([#1544](https://github.com/vig-os/devkit/issues/1544))
  - The PR table grouped the rollup by `name` and classified each entry by
    `conclusion`, both fields only Checks-API entries carry. Every commit
    status on a PR collapsed into a single `"?"` bucket, and whatever survived
    rendered as pending: a red status never showed as failed, a green one never
    counted toward the pass tally
  - Grouping now keys on name-or-context and each entry is classified on a
    normalized verdict that falls back from `conclusion` to `state`, so the
    table reads a rollup exactly as the release CI gates do
    ([#1522](https://github.com/vig-os/devkit/issues/1522),
    [#1538](https://github.com/vig-os/devkit/issues/1538)). Checks-API entries
    render as before. Display-only — the table is not a gate
- **Describing a bot-identity bug no longer trips the agent-fingerprint check**
  ([#1521](https://github.com/vig-os/devkit/issues/1521))
  - The `emails` blocklist was matched as a bare substring over the whole
    content, while `names` had carried an attribution-context guard since
    [#274](https://github.com/vig-os/devkit/issues/274). A changelog entry that
    quoted a CI bot identity in an inline code span therefore blocked its own
    release PR, because `prepare-release` renders the changelog section into the
    PR body — exactly what stalled the 1.10.0 train
    ([#1516](https://github.com/vig-os/devkit/issues/1516))
  - `contains_agent_fingerprint` now strips inline code spans before matching
    `emails`, so a quoted identity reads as prose. Matching stays
    case-insensitive, `names` and trailer rules are untouched, and a plain-text
    attribution — a `Co-authored-by` trailer, a sign-off, an author line —
    still fails
- **Generated mirror-fold comment now lints under the stock consumer typos
  seed** ([#1529](https://github.com/vig-os/devkit/issues/1529))
  - A comment the `DEVKIT_SYNC_TARGET` block renders into the managed
    `release-core.yml` used a token that only devkit's own `.typos.toml`
    allowlists, so every mirror-mode consumer whose seeded `.typos.toml`
    predates that entry failed its `devkit-upgrade` at the commit step —
    `.typos.toml` is seeded once and never overwritten, so the consumer could
    not receive the entry. Reworded; the tree the scaffold generates is now
    typo-clean with no allowlist at all
  - Pinned by a new bats fixture that renders a mirror-mode workspace in both
    workflow models and runs `typos` (no allowlist) plus `actionlint` over it
    ([#1531](https://github.com/vig-os/devkit/issues/1531)) — the fold block
    has one consumer in the org, so nothing else linted it
- **Synced devkit changelog no longer leans on a typos allowlist entry the
  consumer may not have**
  ([#1534](https://github.com/vig-os/devkit/issues/1534))
  - `assets/workspace/.devcontainer/CHANGELOG.md` is a manifest-synced copy of
    the root changelog, and devcontainer-mode consumers **git-track** it — so
    their own typos hook lints it against a `.typos.toml` that is seeded once
    and never overwritten. The released 1.10.0 entry carries two hyphenated
    compounds that lint only under
    [#1488](https://github.com/vig-os/devkit/issues/1488)'s allowlist entry, so
    a consumer seeded before that release would fail its upgrade at the commit
    step, exactly as org-config did in
    [#1529](https://github.com/vig-os/devkit/issues/1529) — and neither of the
    two config files that could fix it is ever overwritten
  - Released changelog text is immutable, so the manifest de-hyphenates those
    two spellings in the generated **dest** only: the root file keeps its
    released bytes and the mirror is clean under `typos --isolated`, with no
    allowlist at all
  - A new devkit-only `check-unreleased-typos` hook lints the `## Unreleased`
    section with no allowlist before it can be committed, so no future release
    can freeze another seed-dependent word into immutable text — catching one
    after the release is useless. Released sections keep their allowlisted
    tokens and are out of scope
  - The [#1531](https://github.com/vig-os/devkit/issues/1531) render lint gains
    a devcontainer-mode leg: that tracked tree — synced changelog and
    `version-check.sh` included — must need no allowlist entry newer than the
    grandfathered words every live consumer's seed predates

### Security

- **`devkit-upgrade` fetches `install.sh` from the target release tag, not
  `main`** ([#1532](https://github.com/vig-os/devkit/issues/1532))
  - The managed workflow ran a `main`-tip installer while scaffolding a pinned
    `$TARGET` payload — an untested pairing, and the one every *scheduled*
    consumer run got whenever `main` was ahead of the latest release. It also
    meant any push to devkit `main` immediately changed code executing with
    `contents: write` in every consumer repo, with no review gate
  - The fetch is now `refs/tags/${TARGET}/install.sh`, so installer and payload
    move together and only a published release can change what runs. No `main`
    fallback is needed: the resolve step admits only `X.Y.Z[-prerelease]`
    versions, and every devkit tag of that shape carries a root-level
    `install.sh`
  - Scorecard's `Pinned-Dependencies` finding on the consumer copy is expected
    to remain — it wants a commit SHA, and SHA-pinning a self-upgrading
    installer is circular by construction; dismiss it consumer-side
- **Renew the fzf exception block in the vulnix register**
  ([#1547](https://github.com/vig-os/devkit/issues/1547))
  - The block expired 2026-08-19, failing `check-expirations` on every branch
    (the hook runs inside the flake's `pre-commit` check) and on both lanes of
    the nightly security scan, which aborts before vulnix ever runs
  - Re-verified against the current pin before renewing: both CVEs are still
    live findings against `fzf-0.72.0`, and `nixos-26.05`, `release-26.05` and
    `staging-26.05` all still ship 0.72.0 with no backport PR open, so
    advancing the pin cannot clear them either
  - Renewed onto the shared `2026-09-02` grid date, so the whole register comes
    up for review in one pass. The risk assessment is unchanged: both findings
    are availability-only and unreachable on this image (32-bit-only overflow;
    opt-in `--listen` server)

## [1.10.0](https://github.com/vig-os/devkit/releases/tag/1.10.0) - 2026-08-14

### Added

- **`just abandon-release X.Y.Z` — first-class rejection path at promote time**
  ([#1504](https://github.com/vig-os/devkit/issues/1504))
  - Dispatches the new `abandon-release.yml`, which (as the Release App, the
    same tag-ruleset-bypass machinery as promote's RC prune) deletes the
    **draft** GitHub Release by id, deletes the `X.Y.Z` tag, closes the
    release PR with an audit comment, and deletes `release/X.Y.Z` —
    idempotent and re-runnable, with a fail-closed verification pass
  - Hard-refuses a **published** release: deleting one tombstones its tag
    name permanently (the 1.5.0 ghost); fix forward instead

- **Consumer abandon-release: the scaffold ships the workflow the recipe
  dispatches** ([#1511](https://github.com/vig-os/devkit/issues/1511))
  - `.github/workflows/abandon-release.yml` joins the scaffolded release set:
    the same draft-only server-side guards as devkit's, with the tag composed
    as `<DEVKIT_TAG_PREFIX>X.Y.Z` via a leading `resolve-toolchain` job and
    the consumer `publish-release` concurrency lane
  - The `just abandon-release` recipe now syncs into the consumer
    `justfile.gh` (the devkit-only `RemoveBlock` is dropped), and the
    workflow is part of the `release` feature group
  - Documented in `docs/DOWNSTREAM_RELEASE.md` as the guarded exception to
    the no-tag-deletion rollback policy

### Changed

- **Release train: the single human approval is collected at promote, not
  before finalize** ([#1504](https://github.com/vig-os/devkit/issues/1504))
  - `release.yml`'s validate job (and the consumer `release-core.yml`) no
    longer asserts review state for finals — the draft and CI gates stay;
    candidates are unchanged ([#902](https://github.com/vig-os/devkit/issues/902))
  - The promote-side gates ([#1487](https://github.com/vig-os/devkit/issues/1487))
    are unchanged and become the cycle's only approval, landing on the release
    content exactly as it ships — finalize commits included. Supersedes the
    two-approval flow of [#1474](https://github.com/vig-os/devkit/issues/1474)
    under its own stated revisit condition

- **Smoke-test gate: the human approval of the smoke release PR is gone**
  ([#1506](https://github.com/vig-os/devkit/issues/1506))
  - The listener's `Gate final release on human approval of release PR` poll
    is removed: the smoke PR is entirely bot-authored, its Main protection
    requires no approving reviews
    ([org-config#167](https://github.com/vig-os/org-config/issues/167)), and
    the operative controls are green smoke CI plus devkit's
    published-smoke-release validation at promote. Resolves the
    [#1391](https://github.com/vig-os/devkit/issues/1391) workaround by
    removal rather than by auto-approval
  - The consumer `promote-release.yml` approval gates (validate + merge) are
    now protection-aware: when the base branch's rules require zero approving
    reviews, the approval assertion is skipped — explicitly, logged — instead
    of falling into the [#438](https://github.com/vig-os/devkit/issues/438)
    fallback and failing a PR the platform itself would merge. Repos whose
    rules require reviews are unchanged; devkit's own promote gates are
    untouched
  - Sequencing with the ruleset change is recorded in
    `docs/CROSS_REPO_RELEASE_GATE.md` (either half alone breaks the final leg)

### Fixed

- **Upgrade staleness is observable on both axes**
  ([#1497](https://github.com/vig-os/devkit/issues/1497))
  - The flake auto-bump is name-agnostic: any input at the floating
    `github:vig-os/devkit` URL is advanced, whatever the consumer named it;
    pinned refs (`?ref=X` or the `/X` path form) are never auto-bumped but
    the skip is reported — every `install.sh --force` run prints one
    `flake-bump:` outcome line, and `devkit-upgrade.yml` carries it into the
    adoption PR body and the step summary
  - The #1093 pin-skew warning is likewise name-agnostic and now recognizes
    the `/X` path-ref form
  - New warn-only `devkit-staleness` job in the scaffolded `ci.yml`: compares
    `DEVKIT_VERSION` against the latest devkit release and annotates PRs with
    "N release(s) behind" — cheap API query, not gated on
    `DEVKIT_DRIFT_CHECK`, never fails the build, and deliberately outside the
    summary gate

- **`install.sh --force` no longer wipes `.vig-os` on a mid-run failure**
  ([#1480](https://github.com/vig-os/devkit/issues/1480))
  - `.vig-os` and the root `.gitignore` are snapshotted before the template
    copy and restored byte-for-byte on any failing exit inside the refill
    window, with a loud message naming what was restored and warning that
    other scaffold files may be half-applied
  - The `u+w` permission sweep is scoped to template-derived paths (keyed on
    the template tree, like the #1195 `+x` sweep) — it no longer walks the
    consumer's `.git`, `target/`, or `node_modules`, the surface of the
    transient walk failure that aborted the field run destructively

- **Smoke listener: a partially-created deploy PR is recoverable again**
  ([#1499](https://github.com/vig-os/devkit/issues/1499))
  - `gh pr create --label` labels in a second mutation. When that mutation hit
    a transient GraphQL 500 on the 1.9.0 rc1 train, the step failed *after*
    creating the PR: `pr_url` never reached `GITHUB_OUTPUT` (so every
    downstream job skipped) and an unlabelled deploy PR was left open, which
    the label-only stale-PR cleanup could not see. The documented recovery —
    re-run the failed jobs — then deadlocked on "a pull request already
    exists" until a human labelled the PR by hand
  - Stale deploy PRs are now reclaimed by head branch (`chore/deploy-*`) as
    well as by label; the branch name is pushed before the PR exists, so no
    partial failure can lose it
  - The deploy step adopts an open PR already on the deploy branch instead of
    failing on it, and records `pr_url` before any labelling; labelling moved
    to its own retrying, non-fatal step
  - `notify-failure` retries the upstream incident issue, which died to the
    same transient 20 s later and filed nothing at all

- **Mirror-mode release: the archive fold committed nothing, silently**
  ([#1502](https://github.com/vig-os/devkit/issues/1502))
  - The fold passed its path list to `commit-action` newline-separated, but
    the action parses `FILE_PATHS` as comma-separated. The whole blob resolved
    to one nonexistent path, so the action logged `No files to commit` and
    returned **success**: the job announced "Folding 92 mirror archive
    path(s)" and the release branch never moved, taking the issue/PR snapshots
    out of `main`. Single-file callers could never expose it
  - The list is now comma-joined from `git diff --cached -z`, which also fixes
    two latent mis-parses in the old `git status --porcelain | awk '{print $2}'`
    (C-quoted paths containing spaces, and `R old -> new` renames), and fails
    loudly on a path containing a comma rather than mis-splitting it
  - The re-pull step now **verifies the post-condition**: if the release branch
    does not carry the mirror's archive after the fold, the leg fails instead
    of reporting success

- **Mirror-mode promote: the mirror reset 403'd, and would have deleted the
  archive if it had succeeded**
  ([#1503](https://github.com/vig-os/devkit/issues/1503))
  - `promote-release.yml`'s `reset-sync-mirror` embedded the Commit App token
    in the push URL, but `actions/checkout` persists its own credentials as
    `http.<host>.extraheader`, which outranks URL userinfo. The force-push
    therefore ran as the default GitHub Actions identity under `contents: read`
    and failed with a 403 on every mirror-mode consumer — after the release was already
    published, so the red run misrepresented an otherwise healthy promote.
    The job now generates the App token *before* checkout and checks out with
    it, and `contents: read` stays deliberately in place
  - **A new guard makes the reset non-destructive by construction.** The step
    force-pushes `main` onto the mirror on the assumption that main carries the
    folded archive; with the fold broken ([#1502](https://github.com/vig-os/devkit/issues/1502))
    that assumption was false and the push would have destroyed the only copy
    of the snapshots. The push is now gated on verifying that main holds every
    archive path the mirror carries, and skips with a `::warning::` otherwise —
    a stale mirror self-heals at the next nightly sync; deleted snapshots do not

- **Floating tags: the promote-time push ran under the wrong identity**
  ([#1508](https://github.com/vig-os/devkit/issues/1508))
  - `promote-release.yml`'s `floating-tags` job embedded the Release App token
    in the push URL, but `actions/checkout` persists its own credentials as
    `http.<host>.extraheader`, which outranks URL userinfo. The push therefore
    authenticated as the Actions identity — which the job denies
    (`contents: read`) and the Tag ruleset does not bypass — so the token the
    step went out of its way to plumb through was never used
  - The App token is now generated **before** checkout and passed to it, so the
    shallow tag fetch and the force-push both carry the App identity;
    `contents: read` stays, deliberately
  - This affected the `git push` form introduced in 1.7.0
    ([#1377](https://github.com/vig-os/devkit/issues/1377)). No consumer had
    adopted it — the only two repos that set `DEVKIT_FLOATING_TAGS` are still on
    1.6.0, where the move went through `gh api` — so **no released floating tag
    was ever wrong**; the path had simply never executed
  - The move script is now covered by tests that run its real bash against a
    throwaway `file://` remote: create (the first release of a level, the
    `#1157` case), move, idempotent skip, annotated-tag peel, and a refused push
    still failing loud with its remediation annotation

## [1.9.0](https://github.com/vig-os/devkit/releases/tag/1.9.0) - 2026-08-13

### Added

- **`guardrails` capability module — the org's semantic gates, now devkit-owned**
  ([#1488](https://github.com/vig-os/devkit/issues/1488),
  [#1492](https://github.com/vig-os/devkit/issues/1492))
  - devkit shipped 26 hooks to consumers and every one was syntactic. These 15
    gates are the semantic half: no fake implementations, no hardcoded magic
    values, no commented-out code, generated docs matching their source
    command, no debug prints, trunk protection, ADR/feature-matrix coherence
  - Vendored from `gerchowl/guardrails` under Apache-2.0 (the same licence and
    holder as devkit, so the copies need no separate attribution). devkit is
    now the source of truth; the upstream personal repo is being retired, so
    the org's semantic enforcement no longer depends on one person's account
  - **The module contributes `packages` only — no contract change.** Hook
    ENTRIES are a scaffold concern, not a shell one: `.pre-commit-config.yaml`
    is read by the runner from a bare git tree, by CI containers that never
    enter `nix develop`, and by humans reading a diff. #1492 records why this
    resolves the opposite way to `checks` (#1427) despite looking similar
  - New `checks.guardrails-canary`: every gate is fed a known-bad fixture and
    must reject it, and a known-good one and must stay quiet. This is the
    assurance half — "protected" means *the gate rejected a known-bad input*,
    not *the entry is in the config*, because four of this org's eight
    recorded gate failures were "listed, did not run"
  - New `checks.guardrails-shellcheck` at error+warning over the vendored
    shell; the repo-wide hook (which runs at `style`) skips that tree rather
    than force a rewrite of 3,000 lines of working, fixture-covered script

- **Rust performance tooling: `@perf` tool groups + a deterministic ratchet**
  ([#1400](https://github.com/vig-os/devkit/issues/1400),
  [#1440](https://github.com/vig-os/devkit/issues/1440))
  - The `rust` module's `tools` list now accepts GROUPS: `@perf` (samply,
    cargo-flamegraph, hyperfine, cargo-criterion, cargo-bloat,
    cargo-llvm-lines, cargo-show-asm, plus heaptrack/valgrind/poop on Linux),
    `@perf-async` (samply, tokio-console, hyperfine) and `@api`
    (cargo-semver-checks, cargo-expand). A group skips members the current
    platform lacks; an EXPLICITLY named tool still throws, because naming one
    is a request that can only be met or refused
  - New `checks.perf-ratchet` in `lib.mkRustProject`, auto-enabled when
    `.repo/perf-baseline.toml` exists (same rule as `deny`). It measures only
    things that are deterministic given a locked toolchain and lockfile —
    shipped binary size per binary, and dependency-graph size from Cargo.lock
    — and deliberately times NOTHING: wall-clock benchmarks on shared CI
    runners are noise, and a gate that fires on noise teaches `--no-verify`.
    Growth past the tolerance (default 5%) fails; a measured shrink is
    reported so the win can be banked. Needs no benchmark to be authored,
    which is what makes it a ratchet that is actually in place
  - New `packages.perf-seal`, which emits the baseline file itself so sealing
    is never hand-transcribed
  - `fenix.inputs.rust-analyzer-src` now `follows` nixpkgs: it fed only
    fenix's *nightly* rust-analyzer derivation, which the pack never builds
    (`fromToolchainFile` takes components from the release-channel manifest).
    Lock nodes 15 -> 14, fetched source ~33 MB -> ~5 MB, `rust-analyzer` still
    present in the built toolchain
- **Rust language pack: `rust` capability module + `lib.mkRustProject`** ([#1400](https://github.com/vig-os/devkit/issues/1400), [#1427](https://github.com/vig-os/devkit/issues/1427))
  - New `rust` capability module (`nix/modules/rust.nix`): a v1-contract
    contribution that puts a Rust toolchain and the curated cargo tooling
    (nextest, cargo-deny, cargo-auditable, cargo-audit, cargo-about,
    cargo-shear by default; extensible via `tools`) on the dev-shell PATH,
    with `mold` picked up on Linux. The `checks` option is MANDATORY and has
    no default — a hand-written `modules = [ "rust" ]` fails at EVAL with a
    message that names the fix (`mkRustProject`) and the deliberate opt-out
    (`{ name = "rust"; checks = "none"; }`), because a v1 module cannot
    contribute `checks.<system>.*` and a silently toolchain-only Rust shell
    is exactly the failure the pack exists to prevent
  - New `lib.mkRustProject` composed entry point (`nix/mk-rust-project.nix`):
    ONE call returns `{ devShell, checks, packages, craneLib, cargoArtifacts,
    commonArgs, toolchain, src }`, wiring the shell + the check suite (fmt,
    clippy with `--deny warnings`, nextest, cargo-doc, cargo-deny when a
    deny.toml exists) + per-crate builds together. Folds well-known root tool
    configs (rustfmt.toml, clippy.toml, deny.toml, about.*, `.cargo/`,
    rust-toolchain.toml) into the crane fileset unconditionally — their
    absence from a build sandbox is silent and turns the checks into a rules-
    nobody-wrote green
  - New flake inputs `crane` and `fenix` (three leaf lock entries, including
    fenix's `rust-analyzer-src`). Every consumer — including Python-only ones
    — pays for them in lock size and in fetch-at-eval. The alternative — each
    Rust repo pinning its own fenix — is per-repo drift on exactly the axis
    devkit exists to hold still; `mkRustProject` takes `crane`/`fenix`
    overrides so the inputs can move back out later without a consumer-
    visible change
  - New `nix/modules/check-entries.nix` (internal plumbing, not consumer
    surface): a per-name override for how the generated `module-<name>` smoke
    check instantiates a module whose options are mandatory. `rust` maps to
    the toolchain-only opt-out form
  - The ADR (`docs/rfcs/ADR-capability-modules.md`) records the #1427
    decision: the v1 contract is NOT extended with a `checks` field, on the
    reasoning that a field a contract can accept without touching what it
    composes is not part of that contract. The bar for revisiting is a
    SECOND, non-Rust capability module that independently needs to
    contribute checks
  - Zero-module invariant preserved: `devShells.<system>.default.drvPath` is
    byte-identical to before the pack shipped, pinned by a new parity test
  - Consumer hardening from the second consumer, a single-crate feature-gated
    library ([#1450](https://github.com/vig-os/devkit/issues/1450)):
    `mkRustProject` now refuses a `pkgs` built without `overlays.default`
    (previously `undefined variable 'vig-utils'` from inside `devtools.nix`,
    and only on the dev shell — `checks` and `packages` evaluated fine, so a
    repo could have a green `nix flake check` and a shell that had never
    evaluated); a source tree with no `Cargo.lock` is named as such, on
    `cleanSrc` so `fmt` fails with the rest instead of passing alone; new
    `checks.doctest` runs `cargo test --doc`, which nextest cannot and
    `cargoDoc` does not, so adopting the pack no longer silently drops a
    consumer's doctests; and new `cargoExtraArgs` reaches every derivation so
    the checks can build non-default features — composed with `-p <crate>`
    rather than overwriting it, so a workspace's per-crate builds cannot end
    up with a different feature set from the checks that ran against them

### Changed

- **`sync-manifest` and `check-agent-identity` run once per commit, at
  `pre-commit`** ([#1491](https://github.com/vig-os/devkit/issues/1491))
  - Both hooks carried neither `stages:` nor a file filter, so each ran at
    *every* hook stage — three `uv run` invocations per commit for one useful
    result. Neither was broken by it (unlike `typos`,
    [#1489](https://github.com/vig-os/devkit/issues/1489), which received a
    filename and rejected rebases); this is the waste that trap left behind
  - For `check-agent-identity` the pin also settles a real disagreement between
    surfaces: flake-generated (direnv) consumers have always run it at
    `pre-commit` only, because git-hooks.nix defaults it there, while the
    committed configs ran it at all three. **Consumers are affected**: the hook
    is scaffolded, so adopting this release aligns a scaffolded repo with what
    its direnv counterpart already did
  - The message stages were not wanted: git exports the same
    `GIT_AUTHOR_NAME`/`GIT_AUTHOR_EMAIL` to all three stages of an ordinary
    commit, including under `git commit --author=…` — the case this hook exists
    to catch — so the `commit-msg` round only re-read what `pre-commit` had
    already rejected on. The one path where the message stages fire alone is
    `git merge`, where git exports no author at all and the hook fell back to
    `git config user.*`, the persistent identity that fails the committer's very
    next ordinary commit
  - No coverage is lost elsewhere: `prek run --all-files` and the CI lint lane
    both run the `pre-commit` stage
- **CI fails when a declared language's project file disappears**
  ([#1478](https://github.com/vig-os/devkit/issues/1478))
  - New `.vig-os` key `DEVKIT_LANGUAGES` — a comma-separated subset of
    `python,node,rust,nix` recording the languages a repo DECLARES. It is a
    declaration, not a detection cache: the scaffold seeds it from the marker
    files it detects, ADDS a newly detected language on a later upgrade, and
    never removes one. Dropping a language is a deliberate hand-edit; the
    scaffold prints a loud notice when a declared language's marker is absent,
    and an unknown name fails the scaffold. The key ships empty, so a
    language-neutral repo and every consumer adopting from an older devkit are
    unaffected (the value is seeded on the adoption scaffold)
  - New early gate in the scaffolded `ci.yml`: `resolve-toolchain` emits the
    declared list as a `languages` output and one step fails the run when a
    declared language's marker file (`pyproject.toml` / `package.json` /
    `Cargo.toml`) is missing. It runs in the job every toolchain job already
    `needs:`, so lint/test never start on a repo whose project is gone —
    closing the blind spot that let a deleted Python suite report a green
    `Tests` check ([#1466](https://github.com/vig-os/devkit/issues/1466)).
    `nix` is declared but not gated (no single marker file)
  - The scaffolded `justfile.project` recipes now REPORT the skip
    (`no pyproject.toml — skipping`) instead of no-oping in silence, and
    `test` / `test-cov` only swallow pytest's exit 5 ("no tests collected")
    while the repo has no `tests/` directory — once one exists, zero collected
    propagates as a failure
- **Release docs: the release PR must be re-approved before promote**
  ([#1474](https://github.com/vig-os/devkit/issues/1474))
  - A final `release.yml` run's `finalize` job pushes to `release/X.Y.Z` (the
    CHANGELOG date stamp and the `sync-issues` commit), which dismisses the PR
    approval that same run required wherever stale-review dismissal is enabled.
    `promote-release.yml` re-checks approvals before merging, so re-approving is
    a mandatory step between the final and the promote dispatch
  - `docs/RELEASE_CYCLE.md` now says so in Phase 2 step 7, the Phase 3
    prerequisites, the release lifecycle diagram, and the `release.yml`
    reference, and carries the re-approval commands as an explicit Phase 5 step
    before the promote dispatch; `docs/DOWNSTREAM_RELEASE.md` mirrors the
    operator step for consumers
  - Documentation only — no workflow or behaviour change. Both approval gates
    are kept: each guards a different irreversible act (burning the immutable
    `X.Y.Z` tag; moving `:latest` and merging to `main`)

### Fixed

- **The promote gate checks the release PR before publishing, not after**
  ([#1487](https://github.com/vig-os/devkit/issues/1487))
  - Devkit's own `promote-release.yml` verified the release PR's draft status,
    approvals and CI **only in the `merge` job** — which runs after `promote`
    has already moved GHCR `:latest` and published the draft GitHub Release. An
    unapproved PR therefore failed the promote *from an already-published
    state*, leaving the release public while `main` lacked the release commit,
    and published releases are immutable org-wide. The check now also runs in
    `validate`, so the promote refuses before anything is published
  - The trigger was the default state of every final release, not an edge case:
    a final `release.yml` run's `finalize` job always pushes to the release
    branch, which always dismisses the approval under the org-wide stale-review
    dismissal ([#1474](https://github.com/vig-os/devkit/issues/1474)). Only
    operator discipline had kept it latent
  - The `validate` copy mirrors the scaffold template's, so it also brings the
    mergeability gate ([#1132](https://github.com/vig-os/devkit/issues/1132)) —
    BEHIND / BLOCKED / DIRTY — which the upstream workflow had never carried in
    either job. The `merge` copy is kept: PR state can change between the jobs
- **`typos` no longer lints the commit-message buffer, so a rebase can commit**
  ([#1489](https://github.com/vig-os/devkit/issues/1489))
  - The hook carried no `stages:`, so it ran at *every* hook stage — and since
    it passes filenames, the `commit-msg` round handed it `COMMIT_EDITMSG`.
    `typos` reads short letter runs inside abbreviated git SHAs as misspelled
    words, and `git rebase --continue` writes the rebase todo into that buffer
    as comment lines, so a legitimate rebase was refused over a *comment* that
    never enters the commit message. It now runs at `pre-commit` only, which is
    what a source typo checker is for
  - **Consumers are affected too**: the hook is scaffolded, so every scaffolded
    repo shipped the same trap. Adopting this release fixes it. Flake-generated
    (direnv) consumers were never affected — git-hooks.nix already defaults the
    hook to the `pre-commit` stage
  - No coverage is lost: `prek run --all-files` and the CI lint lane both run
    the `pre-commit` stage
- **Trunk release preparation: the release PR is no longer empty, and the freeze
  never pushes to the trunk**
  ([#1479](https://github.com/vig-os/devkit/issues/1479))
  - `prepare-release.yml` now creates `release/X.Y.Z` **before** the changelog
    freeze and fast-forwards it onto the freeze commit afterwards. Under
    `DEVKIT_WORKFLOW=trunk` the freeze targets the release branch instead of
    `main`, so the draft release PR carries exactly one commit — it previously
    froze onto `main` and cut the branch from that same post-freeze SHA, and
    `gh pr create` failed with *"No commits between main and release/X.Y.Z"*
  - A trunk consumer's Commit App therefore needs **no bypass on the `main`
    ruleset**: the prepare phase only ever writes to `release/*`. `main` gets
    the frozen changelog when the release PR merges at promote time
  - New same-SHA guard in `open-pr`: head and base are resolved and compared
    before the PR is created, so a collapsed topology fails with a named cause
    instead of an opaque GitHub refusal
  - The `gitflow` leg is behaviour-identical: the freeze still lands on `dev`
    and the release branch still ends up at the freeze commit
- **Smoke listener waits now bind to the run they dispatched**
  ([#1477](https://github.com/vig-os/devkit/issues/1477))
  - The listener's three "trigger a workflow, then wait for it" sites
    (prepare-release, release, promote-release) accepted any run that was
    `completed` and newer than a pre-dispatch id baseline. The dispatched run
    takes a moment to appear in the API, so the first poll could return a
    PREVIOUS run — already completed, still newer than a stale baseline — and
    the wait exited success having observed nothing. On the 1.8.0 final the
    release wait passed 1.5 s after starting, matching the rc4 run from 47
    minutes earlier, and promote-release was then dispatched against a repo
    with no `1.8.0` release
  - Each trigger step now stamps a `DISPATCH_TS` immediately before
    `gh workflow run` (backdated 60 s against runner/server clock skew) and the
    wait accepts only a run created at or after that stamp AND newer than the
    baseline. The first such run is locked on, so a later run cannot hijack the
    wait, and its id and URL are logged for diagnosis
  - Baseline capture and poll now use identical `--workflow` / `--branch` /
    `--event workflow_dispatch` filters, so the baseline describes the
    population being polled. Without a bound run the wait keeps polling to its
    timeout and fails loudly — it can no longer report success on a run it
    never observed
  - The listener runs from `vig-os/devkit-smoke-test`'s DEFAULT branch, so this
    asset change needs the usual manual redeploy there to be live

### Security

- **Renew the glibc exception block in the vulnix register**
  ([#1481](https://github.com/vig-os/devkit/issues/1481))
  - The block expired 2026-08-12, failing `check-expirations` on every branch
    (the hook runs inside the flake's `pre-commit` check) and on the nightly
    security scan
  - Re-verified against the current pin before renewing: all six CVEs are still
    live findings against `glibc-2.42-67`, so none could be dropped the way the
    gawk block was after its rev advance; the advisories cover glibc through
    2.43, so advancing the pin cannot clear them either
  - Renewed onto the shared `2026-09-02` grid date, and each entry now records
    its CVSS and the advisory's required vector in place of the previous
    "specifics unverified offline" placeholder

## [1.8.0](https://github.com/vig-os/devkit/releases/tag/1.8.0) - 2026-08-12

### Added

- **`just doctor` now ships on the consumer surface** ([#1448](https://github.com/vig-os/devkit/issues/1448))
  - The host preflight added in
    [#1418](https://github.com/vig-os/devkit/issues/1418) /
    [#1430](https://github.com/vig-os/devkit/issues/1430) existed only in
    devkit's own justfile, so a scaffolded repo had none. The managed root
    `justfile` now carries the same diagnostic — git identity, commit signing,
    `core.hooksPath`, ssh-agent, `gh` auth — reported as `PASS`/`WARN` lines,
    always exiting 0
  - The `core.hooksPath` remediation hint is delivery-mode aware, read from
    `.vig-os` `DEVKIT_MODE`: the universal
    `git config core.hooksPath .githooks` in every mode, plus the entry point
    that normally wires it (reopen the devcontainer, or `direnv allow` for the
    dev-shell hook from [#1112](https://github.com/vig-os/devkit/issues/1112)).
    `bare` and ad-hoc checkouts, where nothing wires it, get the direct command
    only — never devkit's own `./scripts/init.sh`, which no consumer has
  - Lives in the managed root `justfile`, the only justfile layer present in
    every delivery mode, so upgrades deliver it; `justfile.project` is
    preserved on upgrade and would never reach an existing consumer
- **`just doctor` reports whether the git hooks are actually wired** ([#1430](https://github.com/vig-os/devkit/issues/1430))
  - New `core.hooksPath` diagnostic: `PASS` when it points at `.githooks`,
    `WARN` otherwise, distinguishing "not set" (a fresh clone, where the
    tracked `.githooks/` shims are on disk but inert) from "set to something
    else", both with a `./scripts/init.sh` remediation hint
  - Closes the last gap in #1430: an un-initialised clone now has a local
    signal it can read before its first commit lands, complementing the CI
    branch-name and `Refs:` gates that hold regardless of local git config
  - `doctor` remains diagnostics-only and still always exits 0
- **Branch-types knob (`DEVKIT_BRANCH_TYPES`) + CI branch-name gate** ([#1432](https://github.com/vig-os/devkit/issues/1432))
  - New `.vig-os` key: a comma-separated full replacement of the
    issue-numbered `<type>/<issue>-<summary>` branch-type set, rendered into
    the scaffolded `no-commit-to-branch` pattern, the flake-generated
    consumer surface (new `mkProjectShell` `branchTypes` argument; the
    template `flake.nix` reads the key at eval time), and CI — one key, every
    gate; the `chore/`, `renovate/`, `worktree/` clauses stay fixed
  - New CI branch-name gate ([#1430](https://github.com/vig-os/devkit/issues/1430)):
    the commit-checks lane now validates the PR head ref against the resolved
    type set plus automation allowances (`release/X.Y.Z`, `renovate/*`,
    `worktree/<n>`, bot `chore/` branches, `main`/`dev`) — enforcement that
    survives a fresh clone whose local hooks are not yet wired
    (`core.hooksPath`), also added to devkit's own CI
  - Empty key keeps every render byte-identical; the value round-trips across
    `--force` upgrades; out-of-charset values fail the scaffold (and
    `nix develop`) loudly while CI falls back to the stock set with a
    warning; dropping `release` prints a notice
- **Scaffold-time commit-types knob (`DEVKIT_COMMIT_TYPES`)** ([#1431](https://github.com/vig-os/devkit/issues/1431))
  - New `.vig-os` key: a comma-separated full replacement of the approved
    commit types, rendered into the `validate-commit-msg` hook's `--types`
    arg at scaffold time and driving CI's `validate-commit-range` via
    resolve-toolchain's new `commit-types` output — one key, both gates
  - `DEVKIT_REFS_POLICY=optional` now mirrors the resolved list (custom or
    stock), so the two knobs compose; empty key keeps the default scaffold
    byte-identical
  - The value round-trips across `--force` upgrades; out-of-charset values
    fail the scaffold loudly (CI falls back to the stock list with a
    warning), and dropping the bot types (`chore`/`build`) prints a notice
- **`just doctor` host diagnostics + audit coverage gaps closed** ([#1418](https://github.com/vig-os/devkit/issues/1418))
  - New `just doctor` recipe reports host prerequisites (git identity, commit
    signing, ssh-agent, gh auth) as PASS/WARN diagnostics and always exits 0
  - New tests for previously uncovered behavior: `docs/generate.py` skill
    parsing/grouping units, image coverage for nvim/actionlint and locale
    archive resolution, read-only token-ceiling pins for the scaffolded
    release jobs, and stub-driven behavioral tests for the scaffolded
    `devc-upgrade` recipe
- **Changelog entries for devkit adoption PRs** ([#1404](https://github.com/vig-os/devkit/issues/1404))
  - The scaffolded `renovate-changelog-build.yml` now also accepts PRs opened
    by the devkit-upgrade App (`vigos-devkit-upgrade[bot]`), so an adoption PR
    gets an `Adopt vigOS devkit X.Y.Z` entry under `## Unreleased` →
    `### Changed`, linking the PR and the devkit release notes — the same
    pipeline Renovate PRs already use
  - `renovate-changelog-pr` branches on the PR title
    (`chore: adopt devkit X.Y.Z[-rcN]`) and skips the Renovate dependency
    parser for adoption PRs; it also no-ops instead of crashing when the
    consumer has no `CHANGELOG.md`
  - The privileged commit message is generalized to
    `docs(changelog): add unreleased entry for PR N`

### Changed

- **Allow `renovate/*` branches in the branch guard** ([#1433](https://github.com/vig-os/devkit/issues/1433))
  - The `no-commit-to-branch` pattern (committed hook config, scaffold
    template, and flake-generated consumer surface) now admits Renovate's
    tool-owned branch namespace, so maintainer fix-up commits on Renovate PRs
    (changelog conflict merges, `dist/` rebuilds) no longer need the
    commit-on-a-compliant-branch-then-`git push HEAD:renovate/…` workaround
- **Mirror-mode consumers integrate the issue archive via the release train** ([#1424](https://github.com/vig-os/devkit/issues/1424))
  - With `DEVKIT_SYNC_TARGET` set, the scaffolded `release-core.yml` final leg
    now dispatches sync-issues onto the **mirror** (the only branch that may
    advance the shared incremental-sync cutoff) and then folds the mirror's
    `docs/issues/` + `docs/pull-requests/` into the release branch, so the
    full archive reaches `main` through the human-approved release PR —
    previously the mirror diverged forever and `main` never carried the
    archive
  - The scaffolded `promote-release.yml` gains a rendered `reset-sync-mirror`
    job that force-resets the mirror onto `main` after the release PR merges,
    bounding its divergence to post-release snapshot commits
  - Unset knob renders byte-identical templates; no change for non-mirror
    consumers
- **Bot changelog entries are synthesized at release time** ([#1423](https://github.com/vig-os/devkit/issues/1423))
  - New `synthesize-bot-changelog` (vig-utils) enumerates merged bot PRs
    (Renovate, devkit adoptions) since the last stable tag and regenerates a
    `#### Dependencies` block under `### Changed`, coalesced to the net delta
    per dependency with every contributing PR cited; lock-file-maintenance
    PRs — previously skipped entirely — roll up per ecosystem, and adoption
    PRs coalesce to the shipped devkit version
  - Runs at the two dispatch points that own changelog mutation: release cut
    (`prepare-release.yml`, before the content gate and freeze) and the final
    finalize pass (`release.yml` / scaffolded `release-core.yml`, before the
    date stamp) — a bot PR merged into the release branch mid-train is picked
    up at finalize; candidates stay changelog-neutral
  - The per-PR `renovate-changelog-build.yml` + `renovate-changelog-commit.yml`
    pipeline is deleted from devkit and the scaffold (retired paths, pruned on
    consumer upgrade): bot PR branches no longer receive changelog commits, so
    concurrent Renovate PRs stop conflicting on `## Unreleased`, Renovate's own
    conflict rebase works again, and the double CI run per bot PR disappears
  - The scaffolded prepare-release content gate moves from the host-only
    validate job into the toolchain-capable prepare job so a train whose only
    content is bot PRs still cuts
  - New `just changelog-preview` prints the pending block read-only

- **Refresh `CLAUDE.md` and add the green-CI dispatch rule** ([#1411](https://github.com/vig-os/devkit/issues/1411))
  - `CLAUDE.md`: correct the project title to `vig-os/devkit`, add the missing
    `/solve-and-pr` command row, and add a lean "Release Operations" section
    pointing at the release doc set plus the agent-behavioral hard rules
    (green-CI-before-dispatch, immutable-release forward-fix, automated
    consumer adoption — no per-consumer lane dispatch)
  - `docs/RELEASE_CYCLE.md` Phase 2: state the hard rule that `release.yml`
    must never be dispatched until the release-branch PR CI is fully green —
    the release PR opening is not the go-signal

- **Document the smoke-test final-release human-approval gate** ([#1409](https://github.com/vig-os/devkit/issues/1409))
  - `docs/CROSS_REPO_RELEASE_GATE.md` now describes the approval gate shipped
    in 1.7.0 (candidates leave the smoke release PR unapproved; the final
    dispatch polls `reviewDecision` for a human approval, 30-minute window)
    and its two contract dependencies: required reviews on smoke-test `main`
    (org-config-owned) and default-branch listener execution (asset SSoT,
    hotfix-main + mirror procedure)
  - `docs/RELEASE_CYCLE.md` Phase 5 gains the explicit operator step: approve
    the freshly created smoke-test release PR while the final dispatch is
    paused at the gate, with timeout recovery (approve, then re-run failed
    jobs)

- **`devkit-upgrade` no longer opens a per-train adoption issue** ([#1405](https://github.com/vig-os/devkit/issues/1405))
  - Adoption PRs are bot PRs like Renovate's: the PR is the traceable
    artifact and the changelog entry ([#1404](https://github.com/vig-os/devkit/issues/1404))
    links it. On gitflow consumers the dev-targeted `Closes #N` never
    auto-closed anyway, stranding an open issue every train
  - The upgrade branch becomes `chore/devkit-<train>` (the guard-legal
    issue-less shape), the staging commit drops its `Refs:` line (`chore` is
    exempt), and the PR body links the devkit release notes
  - The #1347 no-diff cleanup step and the token's `issues: write` grant are
    removed — a no-diff run now strands nothing by construction
  - One-time migration: close any adoption issues left open by earlier
    trains on the consumers

### Removed

- **Dead `git_user_name` / `git_user_email` plumbing dropped from the scaffolded release workflows** ([#1470](https://github.com/vig-os/devkit/issues/1470))
  - The Git Data API rollback ([#1462](https://github.com/vig-os/devkit/issues/1462))
    removed the last consumer of the git identity threaded through the release
    train, so the `release.yml` dispatch inputs (`git-user-name` /
    `git-user-email`), the `release-core.yml` `workflow_call` declarations, and
    the `prepare-release.yml` dispatch inputs plus their forwarding into the
    `prepare-release-extension.yml` hook contract are all gone
  - Orchestrator and core ship together via the scaffold, so caller and callee
    change in lockstep — no consumer action is needed beyond the normal
    upgrade. Preserved consumer copies of `prepare-release-extension.yml` that
    still declare the optional pair remain valid and simply fall back to their
    own declared defaults

- **`devc-upgrade` recipe removed from the scaffold** ([#1421](https://github.com/vig-os/devkit/issues/1421))
  - Upgrades are driven by the `devkit-upgrade` workflow's adoption PRs; the
    local recipe wrapped `install.sh --force` and steered users around the
    reviewed flow. The `version-check.sh` notification now points
    automation-wired repos at the adoption PR and falls back to the
    `install.sh --force` one-liner for repos without the workflow. **Breaking**
    for consumers scripting `just devc-upgrade` — use the one-liner instead

### Fixed

- **Smoke deploys no longer delete consumer-owned files** ([#1466](https://github.com/vig-os/devkit/issues/1466))
  - The smoke-mode scaffold copy ran `rsync --delete`, removing every tracked
    path the template does not ship — the smoke repo's own `pyproject.toml`,
    `uv.lock`, `src/` and `tests/` among them. Harmless while the deploy
    commit was built additively; once
    [#1443](https://github.com/vig-os/devkit/issues/1443) started publishing
    the installer's deletions, the deploy committed them and the repo lost its
    Python project, which in turn made the scaffold-drift gate re-render
    CodeQL and `.gitignore` language-neutral and aborted the release gate
  - Retiring a path is the
    [#1348](https://github.com/vig-os/devkit/issues/1348) manifest's job, and
    the drift gate re-scaffolds in normal mode, which never deletes — so smoke
    mode now copies without `--delete` and the two modes agree by construction
- **Release rollback no longer resets the branch to a stale run-start snapshot** ([#1462](https://github.com/vig-os/devkit/issues/1462))
  - The `release.yml` rollback job rebuilt the branch tree at `PRE_SHA`
    (captured when `validate` started) whenever a failed run's tip had moved,
    silently destroying commits merged mid-run — twice on `release/1.8.0`
    ([#1459](https://github.com/vig-os/devkit/issues/1459) /
    [#1460](https://github.com/vig-os/devkit/issues/1460)), both times with
    `finalize` skipped and nothing to roll back
  - The rollback now no-ops when `finalize` never ran (and on candidates,
    which are branch-neutral), and otherwise refuses loudly unless the tip is
    exactly the commit(s) this run wrote — the finalize commit, optionally
    with the sync-issues commit on top, parented on the snapshot — which
    `finalize` now exports as job outputs; only then is the tree revert
    performed, making it equivalent to reverting the run's own commits
  - The scaffolded consumer `release.yml` rollback carried the same exposure
    as a `git reset --hard` + force push; it now runs the identical guarded
    Git Data API revert (no history rewrite, no release-branch checkout), and
    `release-core.yml` exposes `finalize_result` / `finalize_commit_sha` to
    the caller. The devkit PR-body restore step likewise skips when
    `finalize` never rewrote the PR body
- **`just worktree-start` no longer unsets `core.hooksPath` repo-wide** ([#1463](https://github.com/vig-os/devkit/issues/1463))
  - `core.hooksPath` is shared repo config, so unsetting it from inside the
    new linked worktree silently disarmed the main checkout's tracked
    `.githooks` shims — the
    [#1430](https://github.com/vig-os/devkit/issues/1430) failure mode,
    self-inflicted by a primary devkit workflow
  - A relative `core.hooksPath` resolves against each worktree's root and
    `.githooks` is tracked, so when it is set the tracked shims already cover
    every hook stage in the new worktree: `worktree-start` now leaves the
    config untouched and skips the `prek install`, falling back to the old
    install-into-shared-`.git/hooks` path only when no hooks path is
    configured at all
  - Fixed in both copies (devkit's `justfile.worktree` and the scaffolded
    `.devcontainer/justfile.worktree`), pinned by bats tests driving the real
    recipe in a sandbox repo
- **`just doctor` no longer calls the git hooks inert inside a linked worktree** ([#1454](https://github.com/vig-os/devkit/issues/1454))
  - `just worktree-start` unsets `core.hooksPath` in the worktree on purpose —
    prek refuses to install its shims while it is set — and installs those
    shims instead; `hooks` is one of git's shared paths, so they land in the
    common git dir and git runs them from inside the worktree. Both `doctor`
    recipes read that intended state as the fresh-clone failure and reported
    `WARN git hooks: … tracked but inert`, whose remediation would have undone
    the worktree setup
  - A linked worktree with an installed, executable `hooks/pre-commit` now
    reports `PASS git hooks: linked worktree, installed at <path>`. A linked
    worktree with no installed shim is genuinely inert and still warns, as do
    all the other unset and set-elsewhere cases
  - Fixed in devkit's own `justfile` and the scaffolded
    `assets/workspace/justfile` in the same change, keeping the two recipes in
    step for the [#1448](https://github.com/vig-os/devkit/issues/1448) drift
    guard
- **`check-expirations` resolves from the devkit pin in generated consumer hooks** ([#1447](https://github.com/vig-os/devkit/issues/1447))
  - It was the last vig-utils hook whose flake-generated consumer fragment
    shelled out to `uv run`, i.e. to the *consumer's* project venv — which
    carries no `vig-utils`, and which many consumers do not have at all (no
    `pyproject.toml`). The entry now resolves a `nix/vig-utils.nix` store
    path, like the three hooks fixed in
    [#1434](https://github.com/vig-os/devkit/issues/1434) and every other
    tool-naming consumer fragment, so the hook follows the devkit pin the
    consumer bumps with `nix flake update vigos`
  - The committed `.pre-commit-config.yaml` renders are unchanged: only the
    consumer surface moves off `uv run`, and a new class-wide test rejects any
    future consumer fragment that names a vig-utils console script without a
    store path
- **Smoke deploy now publishes installer deletions to the deploy branch** ([#1443](https://github.com/vig-os/devkit/issues/1443))
  - The smoke-test dispatch deploy committed via `commit-action`, which builds
    its tree additively from working-tree contents and cannot express file
    deletions — so paths the installer removed (retired scaffold paths, #1348)
    silently survived on the deploy branch and the scaffold-drift gate rejected
    the deploy PR (its second live catch, after
    [#1344](https://github.com/vig-os/devkit/issues/1344)); caught on the
    1.8.0-rc1 dispatch, where the per-PR renovate-changelog workflows retired
    by [#1423](https://github.com/vig-os/devkit/issues/1423) rode along
  - The deploy job now publishes `git ls-files --deleted` as a follow-up
    verified API commit of null-sha tree entries — the same tree-API pattern
    the scaffolded `devkit-upgrade.yml` already uses for adoption PRs (which
    were never affected)
- **Smoke dispatch template deploy branch is now dot-free** ([#1444](https://github.com/vig-os/devkit/issues/1444))
  - The template still generated `chore/deploy-<tag>` with dots, which the
    scaffolded CI branch-name gate
    ([#1432](https://github.com/vig-os/devkit/issues/1432)) rejects
    (`^chore/[a-z0-9]+(-[a-z0-9]+)*$`). The live listener was hand-fixed
    (devkit-smoke-test#354) but every deploy overlays the template back over
    it, re-arming the regression for the next train. Dots now map to dashes
    in the template SSoT, matching the live listener
- **Flake-generated hooks now carry the commit-message and agent-identity guards** ([#1434](https://github.com/vig-os/devkit/issues/1434))
  - A direnv consumer on flake-generated hooks had **no local commit-message
    or agent-identity enforcement at all**: `validate-commit-msg`,
    `prepare-commit-msg-strip-trailers` and `check-agent-identity` carried no
    consumer fragment, so the scaffolded `.githooks/commit-msg` shim ran an
    empty stage and exited 0, and `git commit --author="Claude <…>"` passed
    locally. All three now render into `mkProjectShell`'s generated config,
    resolving the vig-utils console scripts from the pinned devkit rather
    than the project venv
  - `mkProjectShell` gains `commitTypes` and `refsPolicy` arguments so
    `DEVKIT_COMMIT_TYPES` ([#1431](https://github.com/vig-os/devkit/issues/1431))
    and `DEVKIT_REFS_POLICY` ([#1282](https://github.com/vig-os/devkit/issues/1282))
    steer the generated hook exactly as they steer the scaffolded YAML and
    CI — same defaults, same charset guard, same
    `optional`-mirrors-the-resolved-types composition, same `required`
    sentinel. The template `flake.nix` reads both keys from `.vig-os`;
    consumers whose `flake.nix` predates this hand-port the reader
    (`docs/MIGRATION.md`)
  - Unset knobs keep the generated config byte-identical to the previous
    render, and a consumer that never opts into hooks is untouched
- **Scaffolded CI summary gate now fails on cancelled required checks** ([#1414](https://github.com/vig-os/devkit/issues/1414))
  - The consumer `ci.yml` summary treated a cancelled `lint`, `test`,
    `commit-checks`, `scaffold-drift`, or `dependency-review` job as green
    (only `resolve-toolchain` had the cancelled leg), so a PR whose CI run was
    cancelled could still merge — the #1371 doctrine now applies to every
    needed job in both the devkit and scaffolded copies, pinned by a
    parametrized shape test
- **Automated main→dev sync PR no longer opens conflicted on every release** ([#1403](https://github.com/vig-os/devkit/issues/1403))
  - `sync-main-to-dev` now auto-resolves add/add conflicts on generated
    `docs/issues/` / `docs/pull-requests/` snapshots: a GitHub-signed
    commit-action commit aligns the sync branch with dev's copies (the
    signed-commits ruleset forbids a runner merge commit; dev self-heals at
    the next nightly sync-issues run), the merge is re-verified with
    `git merge-tree`, and only then is auto-merge enabled. Any other
    conflict keeps the manual `merge-conflict` path. Applied to both the
    canonical workflow and the workspace template.
  - Smoke deploys preserve the consumer's root `CHANGELOG.md` (root-anchored
    rsync exclude; the scaffold skeleton is bootstrapped only when absent)
    instead of overwriting it with devkit's release history — the old copy
    rewrote the consumer's frozen `## [X.Y.Z] - TBD` heading with devkit's
    dated release line, guaranteeing a sync conflict at every smoke release.
  - The smoke-test deploy-entry seeding awk is bounded at the next release
    heading and synthesizes `### Changed` when `## Unreleased` lacks one.
- **Smoke-test failure-notify job can mint its upstream App token again** ([#1396](https://github.com/vig-os/devkit/issues/1396))
  - The listener's notify job requested an installation token for the
    pre-rename `vig-os/devcontainer` repository, so the mint failed with 404
    and no upstream failure issue was ever filed. It now targets
    `vig-os/devkit`.

## [1.7.0](https://github.com/vig-os/devkit/releases/tag/1.7.0) - 2026-08-07

### Added

- **`CODE_OF_CONDUCT.md`** ([#1372](https://github.com/vig-os/devkit/issues/1372))
  - Contributor Covenant 2.1 at the repository root. Enforcement reports go
    through the same [GitHub Private Vulnerability Reporting](https://github.com/vig-os/devkit/security/advisories/new)
    channel `SECURITY.md` already designates, so there is one private route to
    the maintainers rather than two.

### Changed

- **Stamped workflows authenticate with App Client IDs — new org secret required** ([#1365](https://github.com/vig-os/devkit/issues/1365))
  - **Action required before upgrading:** create a `DEVKIT_UPGRADE_APP_CLIENT_ID`
    secret (org or repo) holding the upgrade App's Client ID (`Iv23li…`).
    **Create the secret first, then upgrade** — config-first, always. For this
    release the legacy numeric `DEVKIT_UPGRADE_APP_ID` still works as a
    fallback (with a deprecation warning), so an upgrade that races the secret
    is not bricked; the fallback is removed in a future release
    ([#1366](https://github.com/vig-os/devkit/issues/1366)).
  - `sync-issues.yml` now passes `COMMIT_APP_CLIENT_ID` through the `client-id`
    input added in `vig-os/sync-issues-action` v0.5.0 — the numeric
    `COMMIT_APP_ID` secret is no longer read anywhere and can be retired once
    every consumer is on this release.
  - `devkit-upgrade.yml` prefers `DEVKIT_UPGRADE_APP_CLIENT_ID` in its
    preflight gate and `create-github-app-token` mint.
  - Nothing in the auth path is numerically load-bearing: GitHub accepts either
    the App ID or the Client ID as the App JWT issuer.
- **`CONTRIBUTE.md` renamed to `CONTRIBUTING.md`** ([#1372](https://github.com/vig-os/devkit/issues/1372))
  - GitHub's community profile only recognises `CONTRIBUTING.md`, so the guide
    was invisible to it and no "Contributing guidelines" link appeared on new
    issues and pull requests.
  - The file is generated, so the rename covers the whole chain:
    `docs/templates/CONTRIBUTE.md.j2` -> `docs/templates/CONTRIBUTING.md.j2`,
    `docs/generate.py`, the pymarkdown exclude in `.pre-commit-config.yaml`, the
    `expected_doc` guard in `release.yml`, the `README.md` link (and its
    template), `docs/NIX.md`, and the `docs.yml` issue template. Historical
    records — released changelog entries, `docs/issues/`, `docs/pull-requests/`
    — keep the old name.
- **Renovate: update `github/codeql-action` from `d1ba80a` to `5595cca`** ([#1367](https://github.com/vig-os/devkit/pull/1367))
- **Renovate dependency update** ([#1368](https://github.com/vig-os/devkit/pull/1368))
  - Update `actions/attest` from `v4.2.1` to `v4.2.2`
  - Update `actions/attest-build-provenance` from `v4.1.1` to `v4.2.2`
  - Update `vig-os/commit-action` from `v0.3.1` to `v0.3.2`
  - Update `vig-os/sync-issues-action` from `v0.4.0` to `v0.5.0`

### Fixed

- **Floating tags move via `git push` — first release of a new level no longer fails** ([#1377](https://github.com/vig-os/devkit/issues/1377))
  - The scaffolded `promote-release.yml` created brand-new floating levels via
    `POST /git/refs`, the one ref-mutation path where GitHub does not honor the
    Release App's Integration ruleset bypass for the `creation` rule — so the
    first release of every new `<prefix>X` / `<prefix>X.Y` level died with the
    opaque `Reference does not exist` (HTTP 422) despite the App holding an
    `always` bypass on the whole Tag ruleset (hit on `commit-action` 0.3.1 and
    `sync-issues-action` 0.5.0).
  - `move_tag()` now force-pushes `TARGET_SHA:refs/tags/<name>` over git with
    the App installation token plumbed explicitly into the push URL (checkout's
    persisted credentials are the default `github.token`, which has no bypass)
    — the exact path `release-publish.yml` already uses to create release tags,
    empirically bypassed fine. Create and move collapse into one branch-free
    path; the idempotence read-and-skip guard and the loud `::error` +
    MIGRATION.md fallback from #1158 stay, with the moot "grant a creation
    bypass" remediation rewritten (the bypass already exists — the REST create
    path simply ignores it).
- **Flake pymarkdown excludes follow the `CONTRIBUTING.md` rename** ([#1380](https://github.com/vig-os/devkit/issues/1380))
  - `nix/hooks.nix` (runner, check, and consumer profiles) and the scaffold
    template `assets/workspace/.pre-commit-config.yaml` still excluded the
    removed `CONTRIBUTE.md`, drifting from the root `.pre-commit-config.yaml`
    updated in [#1372](https://github.com/vig-os/devkit/issues/1372); the
    renamed contributing guide was no longer excluded from pymarkdown.
- **A no-diff devkit upgrade no longer strands its adoption issue** ([#1347](https://github.com/vig-os/devkit/issues/1347))
  - The scaffolded `devkit-upgrade.yml` opens the adoption issue *before*
    `install.sh --force` runs (the branch name embeds its number and the
    in-shell commit needs the `Refs:` line), so a `workflow_dispatch` against an
    already-current consumer created an issue, found zero diff, skipped publish
    and PR, and exited green — leaving an issue open with no PR ever attached.
    Every credential probe or repair run against a current consumer left one
    behind.
  - The find-or-create step now reports which branch it took, and a final
    cleanup step on the no-diff path **closes an issue this run created** (with
    a "no diff at `<version>`" comment) while **leaving a reused one open** — a
    mid-train `rc1 → rc2 → final` issue can legitimately see a no-op bump, and
    auto-closing it would be wrong. Comment only in that case.
- **Upgrades prune scaffold paths retired since the consumer's pin** ([#1348](https://github.com/vig-os/devkit/issues/1348))
  - `install.sh --force` regenerated what the *current* scaffold manages and
    pruned what the current mode / workflow model / feature set excludes — but a
    path an **old** devkit shipped and a later one **retired** was claimed by
    neither and rode along through every upgrade. Going 0.3.4 → 1.6.0 preserved
    `.cursor/`, `.github/actions/resolve-image/`,
    `.github/workflows/renovate-changelog.yml` and `.hadolint.yaml`. The
    workflow file is the sharp one: left in place it is live, duplicates the
    `renovate-changelog-build`/`-commit` pair that replaced it, and calls the
    pruned `resolve-image` action — so it breaks at its next trigger rather
    than at upgrade time.
  - A cumulative retired-paths manifest (version → paths that version stopped
    shipping) is now consulted against the pin `.vig-os` carried **before** the
    run — the legacy `DEVCONTAINER_VERSION` key included, since repos still on
    it are precisely the oldest. Each prune is announced on stdout and listed
    under `DELETED` in the `--force --preview` report.
  - The prune is gated on that pin: a repo pinned at or past the retiring
    version was never shipped the path, so an identically named `.cursor/` or
    `.hadolint.yaml` there is the consumer's own and is left untouched. A repo
    that already upgraded past a retirement before this fix keeps its
    leftovers — a one-time manual cleanup, documented in `docs/MIGRATION.md`.
- **Preserved-file diffs show template content, not a symlink typechange** ([#1349](https://github.com/vig-os/devkit/issues/1349))
  - A `--force` upgrade prints the divergence between each preserved consumer
    file and the incoming template so the consumer can fold in template
    evolution deliberately. In the shipped image the devkit assets are
    `/nix/store` symlinks, so `git diff --no-index` compared the *link* against
    the consumer's regular file and rendered a typechange — "symlink deleted /
    file added", with the store path as its only line — instead of the content
    diff. Seen on the `vig-os/scitadel` 0.3.3 → 1.6.0 migration.
  - The template side is now dereferenced before the comparison, so the hunk
    shows the actual template changes. A template symlink whose target does not
    resolve is still treated as a missing template (no diff, no error), and the
    diff header keeps naming the file rather than an opaque store path.
- **CI dev-shell PATH keeps its priority order** ([#1351](https://github.com/vig-os/devkit/issues/1351))
  - The direnv-mode `setup-devkit-toolchain` wrote the dev-shell's `/nix/store`
    bin dirs to `GITHUB_PATH` highest-priority-first, but the runner *prepends*
    every line in file order — so the following steps ran with the dev-shell
    PATH exactly reversed. The dirs are now written reversed, and the per-line
    prepend rebuilds the dev-shell order verbatim.
  - Only multi-store-path toolchains were affected: with one tool per store
    path the order is unobservable. A stdenv toolchain is not — the raw `gcc`
    shadowed `gcc-wrapper` (likewise `binutils`) and C builds failed with the
    unwrapped-compiler signature `ld.bfd: cannot find Scrt1.o` /
    `cannot find -lc`, while the same build stayed green locally under
    `nix develop` (first hit: `vig-os/h5v`'s vendored HDF5 build).
- **shellHook env forward no longer ships `UV_PYTHON` to CI** ([#1353](https://github.com/vig-os/devkit/issues/1353))
  - Two correct mechanisms in the direnv-mode `setup-devkit-toolchain` cancelled
    out. The step drops the bare Nix CPython from the exported `PATH` and
    forwards `UV_PYTHON_DOWNLOADS_JSON_URL` so `uv sync` builds the runner venv
    from a downloaded manylinux CPython (#698/#703/#729) — but the shellHook env
    forward (#1180) diffs the dev-shell env against the ambient one and shipped
    every added var, `mkProjectShell`'s `UV_PYTHON` store-path pin included.
    `UV_PYTHON` beats PATH resolution, so the venv was built on the Nix
    interpreter regardless and any C-extension wheel then failed under the Nix
    loader on Ubuntu with `ImportError: libstdc++.so.6: cannot open shared
    object file`. Existing direnv Python consumers were green only because their
    test dependencies are pure-Python; first live hit
    `exo-pet/playground-carlos#9` (numpy 2.4.4).
  - `UV_PYTHON` and `UV_PYTHON_DOWNLOADS` are now denied by name in that
    forward's denylist. Both are Nix-host-only by construction, and the second
    is required for the first: on its own, a forwarded
    `UV_PYTHON_DOWNLOADS=never` would forbid the very managed-CPython download
    the `_JSON_URL` forward exists to enable, turning the wheel `ImportError`
    into "no interpreter found". The patterns are exact, so the deliberate
    `UV_PYTHON_DOWNLOADS_JSON_URL` forward is untouched — now pinned by a test.
  - Audit of the other vars `mkProjectShell` puts in the dev-shell env: kept
    `BATS_LIB_PATH` (a store path, but the store is realized on the runner and
    `bats` runs from the dev-shell `PATH` there), `NVIM_APPNAME` (portable
    config) and `UV_PYTHON_DOWNLOADS_JSON_URL`. `LD_LIBRARY_PATH` is exported
    only behind the shellHook's own `/etc/NIXOS` guard, so it never reaches a
    hosted runner and is the correct value on a NixOS self-hosted one — left
    forwardable. Nothing else the builder sets is host-specific.
- **shellHook env forward stops leaking Nix-host state** ([#1358](https://github.com/vig-os/devkit/issues/1358))
  - `PYTHONPATH` is now forwarded **component-wise**: the direnv-mode preamble
    splits it on `:`, drops every `/nix/store` entry and forwards what remains,
    skipping the var when nothing is left. With `python` in the dev-shell
    `packages` the nixpkgs setup hook fills `PYTHONPATH` with store
    site-packages dirs; forwarded whole, those Nix-built `cp3xx` packages joined
    the `sys.path` of the *downloaded* manylinux CPython — same ABI tag,
    importable, the same mixed-loader shape as #1353's
    `ImportError: libstdc++.so.6`. A blanket deny was not an option: a
    `shellHook` exporting `PYTHONPATH=$PWD/src` is a legitimate #1180 use case
    and still arrives on CI intact.
  - The denylist gained the stdenv machinery it was still missing —
    `_PYTHON_HOST_PLATFORM`, `_PYTHON_SYSCONFIGDATA_NAME`, `DETERMINISTIC_BUILD`,
    `CONFIG_SHELL`, the `do[A-Z]*` build flags (`doCheck`, `doInstallCheck`,
    `doDist`; the symmetric partner of the already-denied `dont*`) — and the
    stdenv cc/binutils hook names `AR AS CC CXX LD NM OBJCOPY OBJDUMP RANLIB
    READELF SIZE STRINGS STRIP`. stdenv sets those toolchain names in **every**
    dev shell as bare commands (`CC=gcc`), so every direnv consumer was shipping
    them to its whole CI job. Inside dev-shell context the wrapped toolchain
    already wins via `PATH` after #1351; for a step that runs outside it
    (`setup-python` plus `pip` building a C extension) a forwarded `CC`
    resolving to the Nix wrapper recreates the #1353 mixed-toolchain hazard.
    This deliberately supersedes the `shellHook` `CC`/`CXX` forward that
    vig-os/h5v used pre-#1351 — #1351 removed the need for it. The `native`
    module's generic `CC=cc`/`CXX=c++` exports likewise no longer reach CI; they
    exist so build backends fall back to `PATH` discovery (#879/#893), which the
    forwarded dev-shell `PATH` still provides. A CI step that needs a specific
    compiler should set it in the workflow. Patterns are case-sensitive, so
    `DOCKER_*`/`DO_SOMETHING` are unaffected.
  - `IN_NIX_SHELL` is denied too: forwarding `IN_NIX_SHELL=impure` made every
    subsequent CI step claim to be running inside a nix shell.
  - The related NixOS-self-hosted-runner gap in the CPython `PATH` filter is
    tracked separately in
    [#1360](https://github.com/vig-os/devkit/issues/1360).
- **Python consumers work on NixOS self-hosted runners** ([#1360](https://github.com/vig-os/devkit/issues/1360))
  - The direnv-mode preamble dropped the bare Nix CPython from the exported
    `PATH` whenever `pyproject.toml` was present — unconditionally. That is
    right on a hosted FHS runner, where `uv` downloads a managed manylinux
    CPython (#698/#703/#729), and wrong by construction on a **NixOS**
    self-hosted runner, where such a download cannot execute at all. #1353 made
    the gap reachable: the `UV_PYTHON` pin it stopped forwarding was what had
    accidentally masked it. No consumer matched the combination yet (the one
    NixOS-runner consumer has no `pyproject.toml`), so this was a latent
    landmine rather than a live break.
  - The step now probes the runner's own OS via `/etc/NIXOS` — the same marker
    `mkProjectShell`'s `shellHook` uses to gate `LD_LIBRARY_PATH` — and takes
    the matching branch. On a NixOS runner the `pyproject.toml`-gated CPython
    exclusion is skipped, so the store interpreter stays on `PATH`, **and**
    `mkProjectShell`'s `UV_PYTHON` / `UV_PYTHON_DOWNLOADS=never` pins are
    forwarded instead of denied. Both halves are needed: `PATH` alone leaves
    `uv`'s python-preference free to prefer a managed download, and the pins
    are what make it use the Nix interpreter deterministically. The podman
    exclusion stays unconditional, and `UV_PYTHON_DOWNLOADS_JSON_URL` is still
    forwarded (harmless once the pin wins).
  - On every non-NixOS runner the behavior is byte-identical to before,
    #1353's denial of the same two pins included.
- **Prefixed-tag releases publish their changelog notes** ([#1355](https://github.com/vig-os/devkit/issues/1355))
  - In a consumer that sets `DEVKIT_TAG_PREFIX`, the release pipeline wrote one
    changelog heading and read back another. `release-core.yml` finalizes with
    `prepare-changelog finalize … --tag-prefix "$TAG_PREFIX"`, which composes the
    prefix into the heading (`## [v1.0.0](…/releases/tag/v1.0.0) - …`), while
    `release-publish.yml` extracted the notes by matching `## [$VERSION]` on the
    *bare* semver — a match that can never land on a prefixed heading.
  - It failed soft: the empty extraction hit the fallback path, so the release
    was published with the literal body `No changelog notes found for X.Y.Z`.
    The tag and the release object were both correct and nothing went red, which
    is why it survived (observed releasing `vig-os/org-config` `v1.0.0`).
  - The extraction step now takes `tag_prefix` and accepts the composed tag
    `## [${TAG_PREFIX}${VERSION}]` alongside the bare one. Both are needed: a
    candidate publishes *before* the finalize step (which is gated on a final
    `release_kind`), so its heading is still the unprefixed `## [X.Y.Z] - TBD` that
    `prepare` wrote — matching only the composed tag would have moved the empty
    notes onto the candidate path. Only prefixed repos were affected; an empty
    prefix makes the two forms the same string.
- **MIGRATION.md env-forward denylist prose replaced by an SSoT pointer** ([#1362](https://github.com/vig-os/devkit/issues/1362))
  - The "direnv mode: `shellHook` environment forwarding" section enumerated the
    denylist by hand and had fallen behind the shipped action: it predated the
    `UV_PYTHON`/`UV_PYTHON_DOWNLOADS` denial (#1353), the stdenv additions and
    the cc/binutils hook names (#1358), and the NixOS-runner exception that
    forwards those uv pins after all (#1360) — and its two-bullet shape could
    not express the `PYTHONPATH` store-component strip, which is a transform
    rather than a deny.
  - The enumeration is replaced by a description of the denied *categories* with
    representative examples, the `PYTHONPATH` transform, and a pointer to the
    `devkit_env_denied` function in the consumer's own
    `.github/actions/setup-devkit-toolchain/action.yml` as the single source of
    truth. The surrounding narrative is unchanged.
- **A cancelled CI job no longer leaves `Test Summary` green** ([#1371](https://github.com/vig-os/devkit/issues/1371))
  - `Test Summary` is the only required status check on `dev`, and it flagged a
    needed job only on `result == "failure"`. A job that was **cancelled** — job
    timeout, concurrency cancel, runner eviction, a manual "Cancel workflow" —
    produced no verdict at all, yet the aggregate printed "All executed test
    suites passed" and exited 0, so a pull request whose CI never finished was
    mergeable.
  - All eight needed jobs now trip the gate on `cancelled` as well as `failure`.
    `skipped` stays tolerated by design: `workflow_dispatch` takes a
    `test-suite` subset input that every job is gated on, and
    `commit-checks`/`dependency-review` are pull-request only.

### Security

- **Release tags are lightweight refs, so no unsigned object remains in the release chain** ([#1370](https://github.com/vig-os/devkit/issues/1370))
  - `release.yml` created the tag with `git tag -a` under
    `vigOS Release Bot <release@vig-os.local>`, producing an **annotated tag
    object** whose tagger was permanently unverifiable — live tag `1.6.0`
    reports `verification.reason: "unsigned"`. Signing it was never reachable:
    the tag is written under the Release **App** installation token and a GitHub
    App has no registrable GPG/SSH key, while the server-side `POST /git/tags`
    route stores the payload verbatim without signing it either.
  - The publish job now creates the tag as a plain `refs/tags/<version>` ref at
    the release commit (`POST /git/refs`). A lightweight tag has no tagger and
    no payload, so there is nothing left that can report `unsigned`, and the
    commit the ref resolves to is the GitHub-verified release commit. The
    candidate-collision guard and the "already tagged at the finalize SHA"
    skip are unchanged; the now-unused `git-user-name` / `git-user-email`
    dispatch inputs are removed from `release.yml` (`prepare-release.yml`, which
    actually writes commits, keeps its own).
- **Consumer release tags are lightweight refs too — the scaffold stops publishing unsigned tag objects** ([#1378](https://github.com/vig-os/devkit/issues/1378))
  - The scaffold's `release-publish.yml` still created every consumer's
    `X.Y.Z` tag with `git tag -a` under a GitHub App identity — an **annotated
    tag object** reporting `verification.reason: "unsigned"` forever, for the
    same unreachable-signature reasons as [#1370](https://github.com/vig-os/devkit/issues/1370).
    The scaffold was internally inconsistent: `promote-release.yml` already
    creates the *floating* tags (`vX`, `vX.Y`) as lightweight refs, while the
    version tag — the one users pin and audit — was an unsigned object.
  - The publish step now POSTs `refs/tags/<prefix><version>` straight at the
    release commit (`POST /git/refs`). Preserved behaviours: the
    `tag_already_exists` skip, the create-race verification (a lost race is
    accepted only when the existing ref already resolves to the release
    commit), `TAG_PREFIX` composition ([#1044](https://github.com/vig-os/devkit/issues/1044)),
    and the tombstone diagnosis ([#1319](https://github.com/vig-os/devkit/issues/1319))
    — its signature match re-derived against the `POST /git/refs` HTTP 422
    rule-violation error shape.
  - The dead `git_user_name` / `git_user_email` `workflow_call` inputs are
    removed from `release-publish.yml` and their pass-throughs from the
    scaffold `release.yml` publish call; the scaffold's `git-user-name` /
    `git-user-email` **dispatch** inputs stay — the rollback job still writes
    commits with that identity.
  - `promote-release.yml` and `docs/MIGRATION.md` keep the annotated-tag peel
    as backward compatibility for tags published by older scaffolds, with
    corrected wording. Existing annotated tags are left as they are
    (forward-fix policy); the change reaches consumers on their next devkit
    upgrade.
- **Smoke-test orchestration gates the final release on a human approval instead of self-approving** ([#1391](https://github.com/vig-os/devkit/issues/1391))
  - The dispatch listener approved its own release PR with the workflow token,
    which the org now forbids (vig-os/org-config#122 sets
    `can_approve_pull_request_reviews: false` org-wide) — the 1.7.0-rc3 smoke
    chain died at that step.
  - The approve step is replaced by a kind-aware gate: candidate dispatches
    leave the PR unapproved (approval gates the final release only, matching
    the deferred-approval model of [#902](https://github.com/vig-os/devkit/issues/902)),
    while the final dispatch polls up to 30 minutes for a human to approve the
    freshly created release PR before triggering the final release workflow,
    and fails with re-run guidance if nobody does. Every dispatch still
    recreates the smoke release branch and PR from scratch, by design.
- **vulnix register: except CVE-2026-66032, completing the libssh2 malicious-server batch** ([#1386](https://github.com/vig-os/devkit/issues/1386))
  - The 1.7.0-rc1 Vulnix CVE Gate blocked on CVE-2026-66032 (CVSS 8.8, a
    double-free in libssh2's `sftp_open()`), the fourth member of the upstream
    batch whose siblings CVE-2026-66033/66034/66035 were already excepted in
    the 2026-09-02 block ([#1327](https://github.com/vig-os/devkit/issues/1327)) —
    it was absent from the findings when that block was triaged on 2026-08-04
    and surfaced in the feed later.
  - Same closure provenance and reachability as its siblings: libssh2 enters
    the image only as curl's scp/sftp backend, and the flaw requires an
    authenticated SFTP session against a malicious SSH server. Excepted in the
    same 2026-09-02 block; the whole block drops on a nixpkgs rev-advance once
    the merged upstream patches (NixOS/nixpkgs#547491) reach the pinned
    nixos-26.05 channel via the still-open staging-26.05 backport.

## [1.6.0](https://github.com/vig-os/devkit/releases/tag/1.6.0) - 2026-08-04

### Added

- **Tombstoned tag names fail with the real cause** ([#1319](https://github.com/vig-os/devkit/issues/1319))
  - The downstream `release-publish.yml` template now recognizes the `GH013`
    "creations restricted" signature on tag push and release creation — the mark
    of a tag name permanently retired because its published release was deleted
    under org-enforced immutability — and fails with a "version burned — re-cut
    required" diagnosis instead of a generic push/create error.
  - Devkit's `promote-release.yml` cross-repo gate no longer only advises
    "wait and retry" when no downstream release exists: it names the tombstone
    as a possible cause and points at the point-of-no-return runbook.

### Changed

- **Security exception expiries land on a Wednesday** ([#1337](https://github.com/vig-os/devkit/issues/1337))
  - `docs/CONTAINER_SECURITY.md` now documents an expiry grid for the exception
    registers: every `Expiration:` date is picked on a Wednesday, so an entry
    turns red on the Thursday *after* the week's Renovate `nixpkgs` bump has
    merged and the first nightly scan has produced a findings delta against the
    new closure — the point at which a review can delete entries instead of
    blindly extending them. Earlier weekdays force that blind extension (or, on
    a Sunday, take unrelated PRs red before the week's Renovate PRs even open);
    later ones lapse over an unattended weekend, blocking every commit.
  - All 12 non-conforming dates across `.vulnixignore`, `.trivyignore` and
    `.github/dependency-review-allow.txt` were snapped onto the grid (shift
    ≤ 3 days each). This is a scheduling change only — no risk assessment was
    re-opened or altered. Notably the glibc block no longer expires on a
    Saturday, where it would have turned red unattended on Sunday 2026-08-16.
  - Convention enforced by review, not by `check-expirations`: the validator is
    unchanged, since it is scaffolded into consumer repos whose release cadence
    may differ.
- **Consumer Renovate ignores devkit-managed workflows and actions** ([#1332](https://github.com/vig-os/devkit/issues/1332))
  - The shipped preset (`.github/renovate-default.json`) now disables Renovate
    for the managed workflow set and the two managed composite actions
    (`setup-devkit-toolchain`, `resolve-toolchain`) via a trailing
    `enabled: false` packageRule. Their SHA-pinned action digests advance
    upstream in devkit and ship with each release, so downstream Renovate no
    longer opens duplicate pin-bump PRs that the next `devkit-upgrade` clobbers.
  - The rule is last, so a consumer can opt a specific managed file back in from
    their preserved `renovate.json` (later rules win). Devkit's own root
    `renovate.json` re-enables its root workflows/actions so devkit keeps
    advancing the pins it owns.
- **Renovate: update `github/codeql-action` from `f205ea1` to `d1ba80a`** ([#1330](https://github.com/vig-os/devkit/pull/1330))
- **Renovate: update `aquasecurity/trivy` from `v0.72.0` to `v0.73.0`** ([#1331](https://github.com/vig-os/devkit/pull/1331))
- **Renovate: update `github-backup` from `==0.65.0` to `==0.65.1`** ([#1324](https://github.com/vig-os/devkit/pull/1324))
- **Release runbook: restart point of no return** ([#1318](https://github.com/vig-os/devkit/issues/1318))
  - `docs/RELEASE_CYCLE.md` now documents that deleting a **published** GitHub
    Release under org-enforced immutability permanently tombstones its tag name
    (`GH013`), and adds a recovery-procedures subsection: finalize restarts are
    free only while every release object in the pipeline (devkit **and**
    `devkit-smoke-test`) is still a draft; once smoke-test publishes its final,
    the version is committed and a restart means burning it (re-cut as the next
    patch). Lesson from the 1.5.0 ghost.

### Fixed

- **Upgrades no longer skip same-size template changes on previously scaffolded consumers** ([#1344](https://github.com/vig-os/devkit/issues/1344))
  - The scaffold's template copy (`rsync -avL`) relied on rsync's size+mtime
    quick-check. The dereferenced template files carry the Nix store's canonical
    epoch+1 mtime, and `-a` (`-t`) stamps that same mtime onto the workspace
    copies — so a later template change that keeps the byte count identical (a
    digest-for-digest action bump, like #1330's `codeql-action` update in
    `scorecard.yml`) matched the consumer file on both size and mtime and was
    silently never delivered by host-side upgrades of previously nix-scaffolded
    consumers. CI paths were unaffected (fresh checkouts have current mtimes),
    which is how the scaffold-drift gate (#1295) caught the divergence on its
    first live exercise: four of five 1.6.0-rc1 consumer lanes went red on a
    scaffold the upgrade itself had produced.
  - All three template `rsync` invocations (consumer upgrade, smoke clean
    deploy, smoke overlay) now pass `--checksum`, so delivery is decided by
    content, not size+mtime coincidence.
- **The nightly scan keeps its SBOM when the vulnix gate goes red** ([#1342](https://github.com/vig-os/devkit/issues/1342))
  - `security-scan.yml` generated the CycloneDX SBOM and ran the Trivy
    defence-in-depth view *after* the blocking `vulnix-gate` step, with no `if:`
    condition, so a red gate ended the job before they ran. The uploaded
    artifact was complete on green runs and stripped on red ones — the inverse
    of what triage needs (17 kB on the red 2026-08-03 dev run vs ~466 kB on the
    green 2026-07-30 one).
  - The SBOM steps now run before the gate, which stays last, blocking and
    unchanged — so it remains the job's verdict and the tracking-issue
    automation that keys on its outcome is unaffected.
- **Trunk consumers' Renovate preset now targets `main`** ([#1336](https://github.com/vig-os/devkit/issues/1336))
  - The trunk render (`render_workflow_model`) retargets `baseBranchPatterns`
    from `["dev"]` to `["main"]` in the scaffolded `.github/renovate-default.json`.
    Previously a `DEVKIT_WORKFLOW=trunk` consumer kept `["dev"]` while having no
    `dev` branch, leaving Renovate with nothing to operate on — effectively
    inert. Existing trunk repos self-heal on their next `devkit-upgrade`.

### Security

- **Advance the nixpkgs pin and drop the gawk exception block** ([#1328](https://github.com/vig-os/devkit/issues/1328))
  - Advanced the pinned `nixpkgs` rev (`flake.lock`) from nixos-26.05
    @ `8623c4c2` (2026-07-26) to @ `531670d8` (2026-08-03), which is the first
    pinned-channel rev to ship **gawk 5.4.1**. The rebuilt closure confirms it.
  - Removed the gawk 5.4.0 CERT-PL block (CVE-2026-40467, -40468, -40469,
    -40553) instead of renewing it a third time. It had been extended at #1240
    and again at the #1273 pin advance only because the fix sat in nixpkgs
    `staging` as a stdenv mass-rebuild, leaving the "advance the rev" lever with
    nowhere to land.
  - The before/after `vulnix` closure diff is exactly those four CVEs
    (59 → 55 unique advisories) with nothing new appearing, and the gate passes
    on 27 exceptions (down from 31).
  - The rest of the register was re-verified against the new rev and nothing
    else became droppable: fzf (0.72.0), libssh2 (1.11.1, still carrying no
    6603x patch), unbound (1.25.1) and podman (5.8.2) are all unchanged, so
    those blocks are retained with a 2026-08-04 re-verification note.
- **vulnix register: except the libssh2 malicious-server batch, prune five dead exceptions** ([#1327](https://github.com/vig-os/devkit/issues/1327), [#1322](https://github.com/vig-os/devkit/issues/1322), [#1323](https://github.com/vig-os/devkit/issues/1323))
  - New time-boxed `.vulnixignore` block (expires 2026-08-31) for the three
    HIGH libssh2 1.11.1 CVEs disclosed 2026-07-24 (CVE-2026-66033, -66034,
    -66035) that turned the nightly security scan red on both refs from
    2026-07-31. All three are client-side flaws requiring a connection to a
    malicious SSH server; libssh2 enters the closure only as curl's scp/sftp
    backend. Upstream has published no release since 1.11.1 and the nixpkgs
    patches (NixOS/nixpkgs#547491) are still on `staging`, so no rev-advance is
    available.
  - Five exceptions removed as dead — each already fixed at the pinned rev by
    the #1273 pin advance, which the register was never reconciled against:
    libssh2 CVE-2026-55200, gzip CVE-2026-41992 and libxml2 CVE-2026-11979
    (CVE-named nixpkgs patches, which vulnix credits), plus socat
    CVE-2026-56123 (1.8.1.3) and ldns CVE-2026-10846 (1.9.2). Two of them had
    lapsed on 2026-08-03, failing `check-expirations` on every branch.
  - podman CVE-2026-57231 renewed to 2026-08-31 (re-verified: `nixos-26.05`
    still ships 5.8.2 and the release-26.05 backport is still a draft).

## [1.5.1](https://github.com/vig-os/devkit/releases/tag/1.5.1) - 2026-07-30

### Added

- **Self-polling devkit-upgrade workflow** ([#1296](https://github.com/vig-os/devkit/issues/1296))
  - New managed `devkit-upgrade.yml` scaffolded into every consumer: a weekly
    schedule (Monday, aligned with the Renovate window) polls devkit's public
    `releases/latest` and, when this repo's `DEVKIT_VERSION` is behind, runs the
    full-fidelity `install.sh --force` upgrade — the `.vig-os` pin, the
    `flake.lock` `vigos` node and the whole scaffold move together, committed
    inside the project shell so consumer hooks run — then opens the adoption PR.
    `workflow_dispatch` takes an explicit `version` (final or rc) for the
    release-train / lane-re-bump path.
  - The version check is prerelease-aware: a consumer on an rc of a newer train
    is never downgraded (no-op when current **or ahead**). Within a train the
    adoption issue, branch and PR are reused across rc→rc→final, force-updated to
    the latest bump.
  - Two `.vig-os` knobs: `DEVKIT_AUTO_UPGRADE=false` disables the schedule only
    (manual dispatch still works); `DEVKIT_UPGRADE_EXCLUDE` lists paths reset
    before the adoption commit. The whole file opts out via the new
    `devkit-upgrade` feature group (`DEVKIT_FEATURES_DISABLED`).
  - Requires a dedicated GitHub App identity
    ([#1302](https://github.com/vig-os/devkit/issues/1302)): the
    `DEVKIT_UPGRADE_APP_ID` and `DEVKIT_UPGRADE_APP_PRIVATE_KEY` secrets feed a
    per-run installation token minted in-workflow (the default `GITHUB_TOKEN`
    cannot open a PR that triggers CI, and a static PAT is not supported —
    user-bound, expiring, single-owner). The workflow fails fast with a clear
    message when the secrets are absent, and the commit identity is configurable
    and kept off the agent blocklist.
  - The published adoption commit is **GitHub-signed**
    ([#1308](https://github.com/vig-os/devkit/issues/1308)): the in-shell commit
    stays a staging artifact (hooks run, message validated) and its tree is
    replayed through the git-data API with the App token — blobs → tree (with
    explicit per-entry modes, so executable bits survive) → commit → ref, with
    deletions as null-sha entries and a force-updated branch ref for the
    within-train reuse semantics. Consumers' Signed-commits rulesets stay fully
    enforced; no bypass actors are needed anywhere.
- **Scaffold-drift CI gate (DEVKIT_DRIFT_CHECK)** ([#1295](https://github.com/vig-os/devkit/issues/1295))
  - The scaffolded `ci.yml` gains a `scaffold-drift` job that re-runs the pinned
    devkit version's scaffold over the checkout and fails a PR whose managed
    files diverge from it — `DEVKIT_VERSION` bumped without re-scaffolding, or a
    managed file hand-edited. A pin-only bump otherwise merges green. `*.project`
    files and persisted `.vig-os` values are exempt by construction (the scaffold
    never overwrites them), and `.gitignore`d files (e.g. `*.local`) are ignored.
  - Mechanism: re-scaffold + `git diff` (the `install.sh --preview` report
    classifies OVERWRITTEN by path existence, not content, so it cannot tell
    drift from an up-to-date file). The job `docker run`s the in-image scaffold on
    the host so a direnv/bare consumer (which resolves an empty container image)
    is covered too; `resolve-toolchain` emits the all-modes image ref.
  - Opt-out via the new `.vig-os` key `DEVKIT_DRIFT_CHECK` (`true` default,
    `false` disables). It is a runtime gate — CI reads it through
    `resolve-toolchain`'s `drift-check` output, so flipping it needs no
    re-scaffold — and the value round-trips across `--force` upgrades. Runs on
    PRs only (the ~1.5 GiB image pull); an invalid value fails the scaffold.

- **Solo/private-repo adoption profile** ([#1285](https://github.com/vig-os/devkit/issues/1285))
  - New `docs/SOLO_ADOPTION.md`: the one document a single-user, private repo
    follows to adopt devkit without the team/traceability layer, expressed as a
    combination of existing `.vig-os` knobs (`--mode`/`--workflow`,
    `DEVKIT_FEATURES_DISABLED`, `DEVKIT_REFS_POLICY`). States what is kept (hook
    stack, commit-msg validation, agent-identity enforcement, managed upgrade
    path, justfiles, dev environment) as clearly as what is dropped, calls out
    the `renovate` judgment call and forward-drift on upgrades, and cross-links
    the adoption notes that trip solo adopters (#1280, #1281, #1283). Linked
    from the README install section and `docs/MIGRATION.md`.

- **Scaffold-time Refs policy knob (DEVKIT_REFS_POLICY)** ([#1282](https://github.com/vig-os/devkit/issues/1282))
  - A new `.vig-os` manifest key drives the `Refs:`-line enforcement of both the
    `validate-commit-msg` pre-commit hook and CI's `validate-commit-range` from a
    single value: `chore-optional` (default — only `chore` may omit `Refs:`,
    today's behavior), `optional` (any approved type may omit it), and `required`
    (every type, `chore` included, must carry a `Refs:` line). Absent key => a
    byte-identical scaffold; the value round-trips across `--force` upgrades.

- **Preflight abort on non-main default branches** ([#1283](https://github.com/vig-os/devkit/issues/1283))
  - Scaffolding assumes the default branch is `main` (the branch-name hook,
    `ci.yml` and its workflow triggers all key off it). On a legacy `master`
    repo the scaffold used to succeed silently, then block every subsequent
    commit with a confusing hook error. `install.sh` now detects a non-`main`
    default branch (via `origin/HEAD`, a best-effort `gh api` lookup, or the
    local branch) and refuses **before** writing anything, printing the rename
    recipe. A topic/`dev` branch of a repo that already has `main` proceeds
    unchanged; `--preview` warns without aborting; `--skip-preflight` bypasses.

- **Manifest-driven scaffold feature opt-outs (DEVKIT_FEATURES_DISABLED)** ([#1284](https://github.com/vig-os/devkit/issues/1284))
  - New `.vig-os` key: a comma-separated, whitespace-tolerant list of scaffold
    feature groups a repo opts out of. Disabled groups are never scaffolded,
    pruned if a prior scaffold left them, reported by `--preview`, and stable
    across `--force` upgrades; clearing the key re-ships them. Absent/empty
    scaffolds identically to before; an unknown name aborts loudly.
  - Seven groups: `release` (the release/prepare/promote workflows + downstream
    docs), `renovate` (renovate config + changelog workflows), `sync-issues`
    (the sync workflow + label taxonomy), `scanning` (CodeQL + Scorecard),
    `gh-templates` (issue templates + PR template), `skills` (every
    `.claude/skills/` dir except `worktree_*`), and `worktree` (the
    `worktree_*` skills + `justfile.worktree`).
  - Consumer-owned extension seams (`release-extension.yml`,
    `prepare-release-extension.yml`) and `renovate.json` are never pruned when
    their feature is disabled — they are left in place with a notice.

### Fixed

- **`install.sh` prefers a responsive docker over podman in runtime auto-detection** ([#1305](https://github.com/vig-os/devkit/issues/1305))
  - With both runtimes on PATH (GitHub `ubuntu-latest` runners), auto-detection
    picked the preinstalled podman, whose stale system crun rejects podman ≥ 5's
    OCI configs (`crun: unknown version specified`) — the first live
    `devkit-upgrade` dispatch died at the install step on exactly this.
    Detection now prefers docker when its daemon responds and falls back to
    podman: podman-only hosts are unchanged, a dead docker daemon still yields
    podman, and explicit `--docker`/`--podman` keep overriding. The
    `devkit-upgrade.yml` template also passes `--docker` explicitly, so the
    choice rides in the scaffold independent of the fetched installer.

- **`just test` no longer fails a Python repo with zero collected tests** ([#1281](https://github.com/vig-os/devkit/issues/1281))
  - The scaffolded `justfile.project` `test`/`test-cov` recipes gate on
    `pyproject.toml` presence, so a consumer with a `pyproject.toml` but no test
    suite ran `uv run pytest` → exit 5 ("no tests collected") → red `just test`
    and red CI out of the box. Both recipes now treat pytest's exit 5 as a green
    no-op — "nothing to test" is not a failure, matching how non-Python
    consumers silently skip — while every other nonzero exit still fails. This
    is a template-only change; preserved consumer copies of `justfile.project`
    keep their own recipes (the #877 repair only appends missing ones).

- **Undotted `typos.toml` no longer collides with the template `.typos.toml`** ([#1280](https://github.com/vig-os/devkit/issues/1280))
  - The `typos` tool reads config from `.typos.toml`, `_typos.toml`, or the
    undotted `typos.toml`. The scaffold guarded the first two (a preserved
    `.typos.toml` via the preserve list; a legacy `_typos.toml` via a copy-time
    exclude) but not the undotted spelling, so a consumer carrying `typos.toml`
    also received the template `.typos.toml` — two active configs, the curated
    allowlist silently shadowed. An undotted `typos.toml` (with no `.typos.toml`)
    is now treated exactly like the legacy `_typos.toml` case: the consumer file
    stays the single active config, the template copy is not shipped, and the
    skip is mirrored in `--preview` and named in the scaffold surface message.

- **sync-issues cache cleanup no longer silently skips on early job failure** ([#1278](https://github.com/vig-os/devkit/issues/1278))
  - The `if: always()` "Delete old cache" step calls the `retry` shim, which
    only exists after toolchain setup. When the job died beforehand the shim
    was absent and the `retry ... | head -1` assignment masked the
    `command not found`, so the step took the "No cache found" branch. A
    one-shot fallback shim now runs a single unretried attempt when `retry` is
    missing; healthy runs still use the real wrapper.

### Security

- **Route the sync-issues bootstrap step's target input through env, not inline** ([#1279](https://github.com/vig-os/devkit/issues/1279))
  - The scaffolded `sync-issues.yml` "Bootstrap sync target branch if absent"
    step (rendered only when `DEVKIT_SYNC_TARGET` is set) interpolated the
    `workflow_dispatch` `target-branch` input straight into its `run:` block,
    which `zizmor` flags as a template-injection (High). The input is now
    forwarded via a `TARGET_INPUT` env var and referenced as a shell parameter
    expansion (`TARGET="${TARGET_INPUT:-<target>}"`), matching the template's
    existing `TARGET_BRANCH` pattern; the allowlist-validated scaffold default
    stays the safe literal fallback. First consumer hit: vig-os/org-config#80,
    which carried a local forward-port of this fix until the template shipped it.

- **Advance the nixpkgs pin and drop the propagated vulnix exception blocks** ([#1273](https://github.com/vig-os/devkit/issues/1273))
  - Advanced the pinned `nixpkgs` rev (`flake.lock`) from nixos-26.05
    @ `34268251` (2026-06-22) to @ `8623c4c2` (2026-07-26). The before/after
    `vulnix` closure diff cut the reported CVE surface from 112 to 56 unique
    advisories with no new HIGH/CRITICAL (CVSS ≥ 7.0) findings.
  - Dropped four `.vulnixignore` blocks whose fixes reached the pinned channel:
    openssl 3.6.2 → 3.6.3 (10 CVEs), curl 8.20.0 → 8.21.0 (17 CVEs),
    openssh 10.3p1 → 10.4p1 (CVE-2026-60002), and the jq CVE-2026-49839 entry
    (jq 1.8.1 → 1.8.2). jq 1.8.2 surfaces three unrelated sub-7.0 advisories
    (CVE-2026-33948, -39979, -44777) that are awareness-only and do not gate.
  - Retained the unbound (1.25.1), gawk (5.4.0), podman (5.8.2), fzf (0.72.0)
    and libssh2 (1.11.1) blocks — the rebuilt closure confirms those fixes have
    still not propagated to the pinned channel; their re-verification notes were
    refreshed to 2026-07-28 with the new pin context.

## [1.4.2](https://github.com/vig-os/devkit/releases/tag/1.4.2) - 2026-07-26

### Changed

- **Renovate: update `github-backup` from `==0.64.2` to `==0.65.0`** ([#1314](https://github.com/vig-os/devkit/pull/1314))
- **Renovate dependency update** ([#1313](https://github.com/vig-os/devkit/pull/1313))
  - Update `actions/attest` from `v4.2.0` to `v4.2.1`
  - Update `docker/login-action` from `v4.5.1` to `v4.6.0`
- **Renovate: update `github/codeql-action` from `e4fba86` to `f205ea1`** ([#1312](https://github.com/vig-os/devkit/pull/1312))
- **Renovate: update `testcontainers` from `==4.14.2` to `==4.15.0`** ([#1269](https://github.com/vig-os/devkit/pull/1269))
- **Renovate: update `@devcontainers/cli` from `0.87.0` to `0.88.0`** ([#1268](https://github.com/vig-os/devkit/pull/1268))
- **Renovate: update `astral-sh/setup-uv` from `v8.3.2` to `v9.0.0`** ([#1270](https://github.com/vig-os/devkit/pull/1270))
- **Renovate dependency update** ([#1267](https://github.com/vig-os/devkit/pull/1267))
  - Update `actions/checkout` from `v7.0.0` to `v7.0.1`
  - Update `docker/login-action` from `v4.4.0` to `v4.5.1`
  - Update `ossf/scorecard-action` from `v2.4.3` to `v2.4.4`
- **Renovate: update `github/codeql-action` from `7188fc3` to `e4fba86`** ([#1266](https://github.com/vig-os/devkit/pull/1266))

### Fixed

- **Consumer adoption no longer strands the dev-shell toolchain a release behind** ([#1263](https://github.com/vig-os/devkit/issues/1263))
  - A `--force` upgrade of a direnv/`both` consumer with a floating `vigos`
    flake input now runs `nix flake update vigos` host-side after the scaffold,
    so `flake.lock` (which governs the dev shell: `vig-utils`, hook sets,
    `mkProjectShell`) advances together with the `.vig-os` `DEVKIT_VERSION`
    pin. Non-fatal when `nix` is missing or offline — the manual step is
    printed instead. Pinned (`?ref=`) inputs keep the existing #1093 warning.
  - `mkProjectShell` gains a shell-entry version-skew guard: the shellHook
    compares the flake's own release (the devkit `.vig-os` at the locked input
    rev) against the workspace `.vig-os` pin and warns with the
    `nix flake update vigos` remedy on every entry until the lock is advanced.
    Silent for matching versions, prerelease (`-rc*`) pins, and bare
    `mkProjectShell` consumers without a manifest.
  - `docs/MIGRATION.md` documents the lock-advance step in the upgrade
    checklist and corrects the claim that a floating input needs no manual
    bump — it skews via `flake.lock` instead.

### Security

- **vulnix register: except the unbound 1.25.2 CVE batch, extend the openssl block** ([#1264](https://github.com/vig-os/devkit/issues/1264), [#1265](https://github.com/vig-os/devkit/issues/1265))
  - New time-boxed `.vulnixignore` block (expires 2026-08-31) for the five
    HIGH/CRITICAL unbound 1.25.1 CVEs disclosed 2026-07-22 (CVE-2026-50252,
    -32665, -40691, -44690, -55973) that turned the nightly security scan red
    on both refs. All are daemon/resolver-context flaws; the image only links
    libunbound via podman → systemd → gnutls and never runs an unbound daemon.
    Fixed upstream in unbound 1.25.2; the nixpkgs bump has only reached
    staging-26.05, so a rev-advance is not yet available.
  - openssl block re-verified online (was "unverified offline" per #762):
    all ten CVEs fixed in openssl 3.6.3, which has now reached nixos-26.05 —
    expiry extended to 2026-08-15; the block is dropped entirely at the next
    nixpkgs pin advance ([#1273](https://github.com/vig-os/devkit/issues/1273)).

## [1.4.1](https://github.com/vig-os/devkit/releases/tag/1.4.1) - 2026-07-23

### Added

- **`setup-labels`: repo-local taxonomy extension file** ([#1254](https://github.com/vig-os/devkit/issues/1254))
  - Optional, non-devkit-managed `.github/label-taxonomy.local.toml` (same
    `[[labels]]` schema) lets a consuming repo declare repo-specific labels
    that survive devkit upgrades.
  - `setup-labels` treats the union of both files as the effective taxonomy:
    extension labels are created/updated in the normal reconciliation pass, and
    `--prune` only deletes labels absent from both files.
  - Local-wins collision policy: an extension entry with the same `name`
    overrides the canonical color/description.

- **Scheduled security scan now covers `dev` as well as `main`** ([#1237](https://github.com/vig-os/devkit/issues/1237))
  - `security-scan.yml` gains a `ref` matrix (`main`, `dev`) so the nightly
    vulnix gate scans the `dev` image closure alongside the default-branch one.
    A weekly `nixpkgs` bump or an expiring `.vulnixignore` exception on `dev` now
    surfaces as an ordinary tracking issue days early, instead of first tripping
    the gate mid-release-train. Each leg reuses the existing machinery unchanged
    (`check-expirations`, `devkitImageEnv` closure build, vulnix via the
    nvd-mirror, `vulnix-gate`, deduplicated tracking issue) through its checkout
    `ref`, files a ref-distinct tracking issue so the lanes never collide on
    dedup, and runs with `fail-fast: false` so one lane never cancels the other.
- **`sync-issues` target-branch and schedule knobs** ([#1228](https://github.com/vig-os/devkit/issues/1228))
  - New optional `.vig-os` key `DEVKIT_SYNC_TARGET` overrides the branch the
    scaffolded sync-issues job commits to. Default stays workflow-model-aware
    (`dev` gitflow / `main` trunk), so existing consumers are unchanged.
  - A `trunk` repo whose `main` carries a require-PR ruleset (which refuses the
    sync job's direct API push, [#1227](https://github.com/vig-os/devkit/issues/1227))
    sets an unprotected mirror branch, e.g. `sync/issue-mirror`; the job
    bootstraps it from the default branch head if absent. No ruleset bypass for
    the commit App is added (rejected for security).
  - New optional `.vig-os` key `DEVKIT_SYNC_SCHEDULE` overrides the sync schedule
    trigger's cron (default `0 2 * * *`). Both keys are validated loudly at
    scaffold time (git ref-format for the branch, a 5-field cron check) and
    persisted across re-scaffolds.

### Fixed

- **Upgrade no longer deploys the template `.pre-commit-config.yaml` over flake-generated hooks** ([#1255](https://github.com/vig-os/devkit/issues/1255))
  - On a flake-hooks consumer ([#1167](https://github.com/vig-os/devkit/issues/1167))
    the generated config is a gitignored `/nix/store` symlink that only
    materializes on shell entry, so a fresh checkout/worktree has no file for
    the preserve list to protect — an `install.sh --force` upgrade then
    deployed the scaffold template YAML, which silently shadowed the generated
    config (git-hooks.nix refuses to overwrite an existing file) and dropped
    the consumer's `hooks`/`hooksExcludes` customizations. Pre-existing since
    1.4.0; gitignored, so CI and PRs were unaffected.
  - The upgrade now detects the opt-in from the preserved `flake.nix` itself
    (an active `hooks`/`hooksExcludes` argument — exactly `mkProjectShell`'s
    generation trigger), skips the template YAML in both the copy and the
    `--preview` report, and still seeds the `.pre-commit-config.yaml` gitignore
    entry so the regenerated root `.gitignore` stays correct.
- **`mkProjectShell`: `extraPackages` Python env no longer silently shadowed** ([#1230](https://github.com/vig-os/devkit/issues/1230))
  - A `pythonXX.withPackages` env passed through `extraPackages` — the
    documented way to add Python libraries to a project shell — was shadowed on
    `PATH` by `vig-utils`'s propagated pinned 3.14 interpreter, so the consumer
    got the bare interpreter with none of their libraries and only hit a
    `ModuleNotFoundError` later. The builder now prepends any such env in the
    shellHook (the same PATH-order mechanism the `python` override uses), so the
    consumer's interpreter and its `site-packages` own `python3`/`python`.
- **Trunk render scrubs `sync-main-to-dev` prose from `promote-release.yml`** ([#1233](https://github.com/vig-os/devkit/issues/1233))
  - Follow-up to [#1226](https://github.com/vig-os/devkit/issues/1226) for a file
    `render_workflow_model` did not touch: the `promote-release.yml` header step
    list and the Summary echo each named `sync-main-to-dev`, a workflow that is
    copy-excluded in `trunk`. The trunk render now drops both parentheticals, so
    a `trunk` consumer no longer ships comments referencing a workflow absent
    from its repo. Comments only — no functional change; gitflow is unaffected.
- **`nix-dev` discovery image no longer drifts stale on baked-content pushes** ([#1236](https://github.com/vig-os/devkit/issues/1236))
  - The `nix-image.yml` `dev` push trigger only watched `flake.nix`,
    `flake.lock`, and the workflow file, but the image bakes broader repo content
    at build time (the `assets/` scaffold tree, `docs/MIGRATION.md`, the
    `packages/vig-utils` console scripts, the `nix/home` environment, `scripts/`).
    A `dev` push touching only baked content left the mutable `nix-dev` tag stale
    with no rebuild. Dropped the fragile `paths:` allowlist so every push to
    `dev` (or the epic branch) rebuilds, tests, and repushes the tag; Cachix/eval
    caching keeps no-op rebuilds cheap.
- **Trunk render scrubs residual `dev` prose from scaffolded workflows** ([#1226](https://github.com/vig-os/devkit/issues/1226))
  - `render_workflow_model` now retargets the inert `dev` mentions in comments
    and input descriptions as well as the functional literals, so a `trunk`
    consumer no longer ships slightly-lying comments: the `ci.yml` and
    `codeql.yml` trigger-header comments, the `origin/dev` commit-gate rationale
    in `ci.yml`, and the `sync-issues.yml` `target-branch` example description
    all read `main` instead of `dev`. Comments/descriptions only — no functional
    change; gitflow is unaffected.
- **Flake-generated pre-commit branch guard follows the workflow model** ([#1224](https://github.com/vig-os/devkit/issues/1224))
  - `render_workflow_model` drops the `(?!dev$)` clause from the scaffolded
    `.pre-commit-config.yaml` for `DEVKIT_WORKFLOW=trunk`, but a direnv consumer
    on flake-generated hooks (#1167) gets its branch guard from `mkProjectShell`,
    which was not workflow-aware — after switching to trunk it kept
    `^(?!main$)(?!dev$)…`, guarding a `dev` branch a trunk repo does not have.
  - `mkProjectShell` now takes a `workflow` argument (gitflow default | trunk)
    threaded into the `nix/hooks.nix` consumer render, which drops the
    `(?!dev$)` clause for trunk — mirroring the scaffold render exactly. The
    scaffolded `flake.nix` reads `DEVKIT_WORKFLOW` from `.vig-os` and forwards
    it, so a trunk direnv consumer's generated guard follows the model out of
    the box. gitflow is a no-op, leaving existing consumers unchanged.
  - The template forwards `workflow` only when the resolved builder accepts it
    ([#1249](https://github.com/vig-os/devkit/issues/1249)): the `vigos` input
    deliberately floats on the default branch, so a fresh scaffold can resolve
    a devkit `main` that predates the argument — unconditional forwarding then
    failed eval on first shell entry (`called with unexpected argument
    'workflow'`). The call site now gates `inherit workflow;` behind a
    `builtins.functionArgs … ? workflow` check, so older builders fall back to
    their gitflow default instead of breaking the scaffold.
- **`install.sh --docker` restores scaffold ownership before the git phase, keyed on the observed post-scaffold state** ([#1235](https://github.com/vig-os/devkit/issues/1235), [#1248](https://github.com/vig-os/devkit/issues/1248))
  - Under real docker the scaffold container runs as root, so its bind-mounted
    output landed root-owned on the host and the host-side git phase
    (`setup_git_repo`, warn-not-fail by design) could not write to it — the
    installer "succeeded" but left a root-owned, git-less tree that every docker
    caller had to repair by hand. `install.sh` now reuses the image in a
    throwaway container to `chown` the tree back to the invoking user before the
    git phase, so the git setup succeeds normally.
  - The repair is conditioned on the observed post-scaffold ownership, not the
    runtime CLI name: it runs only when the scaffolded tree contains files not
    owned by the invoking user. Rootless podman — in any flavor, including a
    `docker` compat shim — maps container-root to the invoking user, so its
    output is already correctly owned and an unconditional in-container `chown`
    would have flipped the tree to an unmapped subuid, breaking the git phase.

### Security

- **Extend gawk 5.4.0 CVE exception expiry to 2026-08-18** ([#1240](https://github.com/vig-os/devkit/issues/1240))
  - The `.vulnixignore` exception for the gawk 5.4.0 CERT-PL batch
    (`CVE-2026-40467`/`-40468`/`-40469`/`-40553`, from [#1071](https://github.com/vig-os/devkit/issues/1071))
    is extended from 2026-07-28 to 2026-08-18. The upstream fix (gawk 5.4.1) is
    still only on nixpkgs `staging` and has not reached the pinned `nixos-26.05`
    channel, so the planned rev-advance remains unavailable.

- **Renew lapsed curl + openssh `.vulnixignore` exceptions** ([#1257](https://github.com/vig-os/devkit/issues/1257))
  - The curl 8.20.0 advisory batch (18 CVEs, from [#941](https://github.com/vig-os/devkit/issues/941))
    and the openssh `CVE-2026-60002` client use-after-free (from [#963](https://github.com/vig-os/devkit/issues/963))
    exceptions are extended to 2026-08-15 after the curl block lapsed on
    2026-07-22 and reddened the nightly scan. The fixes (curl 8.21.0, openssh
    10.4p1) exist upstream but have not reached the pinned `nixos-26.05` channel
    (still curl 8.20.0 / openssh 10.3p1), so the planned rev-advance remains
    unavailable.

## [1.4.0](https://github.com/vig-os/devkit/releases/tag/1.4.0) - 2026-07-20

### Added

- **Per-consumer workflow model: `DEVKIT_WORKFLOW` (gitflow | trunk)** ([#1205](https://github.com/vig-os/devkit/issues/1205))
  - New optional `.vig-os` key `DEVKIT_WORKFLOW` (and matching `install.sh` /
    `init-workspace.sh` `--workflow` flag) selects a consumer's branching model.
    Empty/absent resolves to the unchanged `gitflow` default (long-lived `dev` +
    `main` with `sync-main-to-dev.yml`); `trunk` opts into a trunk-based flow:
    feature/bugfix/chore branches merge straight to `main`, releases fork
    `release/X.Y.Z` from `main` and merge back into `main`, and the `dev` branch
    and `sync-main-to-dev.yml` disappear ([#1207](https://github.com/vig-os/devkit/issues/1207), [#1208](https://github.com/vig-os/devkit/issues/1208), [#1209](https://github.com/vig-os/devkit/issues/1209)).
  - Realized entirely at scaffold time (mirroring `DEVKIT_MODE`): an anchored
    `dev -> main` render of the scaffolded workflows (`prepare-release`, `ci`,
    `codeql`, `sync-issues`), the branch-naming skill and the pre-commit branch
    guard, plus a `sync-main-to-dev.yml` copy-exclude and upgrade prune. No
    resolve-toolchain runtime wiring and no workflow twin. gitflow is a provable
    byte-for-byte no-op, so existing consumers and their `.vig-os` are unchanged
    (the key is written back only for `trunk`).
  - Loud enum and contradiction guards refuse an unknown model or an implicit
    workflow switch (an explicit `--workflow` that contradicts the persisted
    value), mirroring the `DEVKIT_MODE` guards; `--preview` shows the would-be
    switch first.
- **`docs` capability module — typst document toolchain** ([#1178](https://github.com/vig-os/devkit/issues/1178))
  - New opt-in `docs` capability module puts `typst` (the document compiler) and
    `typstyle` (its formatter) on the dev-shell PATH, so document-oriented
    consumers (exo-pet/vault, the future `qms` app, EXOMA presentations/grants)
    declare `mkProjectShell { modules = [ "docs" ]; }` instead of pinning `typst`
    via PyPI. It stays out of the base `devTools` and the published image, so
    non-doc consumers and the slimmed image are unaffected (opt-in only,
    backward compatible). No version option in v1 — nixpkgs carries a single
    typst per pin and the module tracks that toolchain pin. Deliberate v1
    exclusions (documented in `docs/NIX.md`): pandoc/LaTeX (ask-gated), headless
    drawio/excalidraw export (electron-shaped, repo-owned), and Python
    doc-processing libraries (`pymupdf4llm`, `openpyxl`) which belong in the
    consumer's own `pyproject.toml` via uv.
- **Route scaffolded CI jobs to self-hosted runners via `.vig-os`** ([#1173](https://github.com/vig-os/devkit/issues/1173))
  - New optional `.vig-os` key `DEVKIT_CI_RUNNER` (comma-separated runner label
    list, e.g. `self-hosted,linux,x64,meatgrinder`) lets a self-hosted consumer
    route the scaffold-managed `ci.yml` onto its own runners without hand-editing
    a managed file (hand-edits are clobbered on upgrade). `resolve-toolchain`
    reads the key and emits a `runner-json` output — a JSON array of labels,
    defaulting to `["ubuntu-24.04"]` when the key is absent — which the toolchain
    jobs (`lint`, `test`, `commit-checks`) and the `summary` gate consume via
    `runs-on: ${{ fromJSON(needs.resolve-toolchain.outputs.runner-json) }}`. The
    `resolve-toolchain` job itself stays on the hosted default (it produces the
    output), and `dependency-review` stays hosted (public-repo-only,
    toolchain-free). Absent key => unchanged behavior for every existing
    consumer; the value is persisted across re-scaffolds like the other manifest
    keys. Documented in `docs/MIGRATION.md`.
- **Opt-in `gitleaks` secret-scanning hook** ([#1172](https://github.com/vig-os/devkit/issues/1172))
  - `gitleaks` joins the shared toolchain (`nix/devtools.nix` → dev-shell,
    image, and `vigos.packages`) and is defined as a `language: system`
    pre-commit hook resolved from the pinned nixpkgs binary — no upstream
    pre-commit repo clone, works offline. It is **default-disabled** and lives
    only on the `mkProjectShell` consumer generation surface: absent from
    devkit's own committed `.pre-commit-config.yaml`, the scaffold copy, and the
    sandbox `checks.pre-commit` gate, so no devkit lane runs it. A secret-bearing
    consumer opts in with `mkProjectShell { hooks = { gitleaks.enable = true; }; }`;
    the hook runs `gitleaks git --pre-commit --staged --redact --verbose` and a
    repo-root `.gitleaks.toml` is honored automatically. Off by default because
    false-positive tuning is repo-specific (`docs/NIX.md`). Backward compatible:
    zero behavior change for consumers that do not enable it.
- **Nix as a first-class consumer language** ([#1171](https://github.com/vig-os/devkit/issues/1171))
  - Language detection: a repo is nix-oriented when it carries `*.nix` files
    **beyond** the scaffold-managed `./flake.nix` (excluding `.git/`,
    `.direnv/`, `.worktrees/`) — `flake.nix` alone would false-positive on
    every direnv consumer at re-scaffold time, so the beyond-flake.nix rule is
    deterministic and re-scaffold-safe.
  - New `nix` gitignore fragment (`result`, `result-*` build symlinks),
    appended to the managed root `.gitignore` on detection and feeding the
    never-migrate managed set like every other fragment.
  - `statix` and `deadnix` join the **flake-generated consumer hook surface**
    (`mkProjectShell` hooks) as `language: system` hooks. They are NOT injected
    into the committed hand-managed `.pre-commit-config.yaml`, so existing
    container-mode consumers see zero change until they opt into flake hooks.
    `deadnix` runs with `--no-lambda-arg --no-lambda-pattern-names` so the
    scaffolded consumer `flake.nix` (idiomatic `{ self, … }` pattern,
    `extraPackages = pkgs: [ ]` seed) passes out of the box; devkit's own
    stricter internal `nix flake check` gates are unchanged.
  - CodeQL is untouched: nix is not a CodeQL language, so the rendered matrix
    and push paths omit it (same treatment as rust).
- **Package pymarkdown in the flake and promote it to a system hook** ([#1170](https://github.com/vig-os/devkit/issues/1170))
  - `pymarkdownlnt` is now packaged as a Nix derivation (`nix/pymarkdown.nix`,
    with its two PyPI-only pure-Python deps `application-properties` and
    `columnar`; `pyjson5` comes from nixpkgs) and added to the toolchain SSoT
    (`nix/devtools.nix`), so it ships in the dev-shell, the image, and the
    `vigos.packages` home module.
  - The `pymarkdown` hook is promoted from a runner-only remote-repo hook to a
    `language: system` hook resolved from PATH — like `shellcheck`/`typos` — in
    **all three** hook artifacts: the committed runner + scaffold YAML, the
    sandbox `checks.pre-commit` gate, and the consumer generation surface. Same
    `-c .pymarkdown fix` command and README/CONTRIBUTE/TESTING excludes as before.
  - This retires the last runner-only residual of the single-SSoT hook system
    (#883): **every** `direnv`/`bare` consumer regains (or gains) markdown lint
    from the shared flake hook set, and the container/both lanes converge on the
    same system hook.
- **Document enabling the dependency graph on new public consumers** ([#1166](https://github.com/vig-os/devkit/issues/1166))
  - The scaffolded `ci.yml` Dependency Review gate reads GitHub's dependency
    graph, which the `vig-os` org leaves **disabled** on new repos
    (`dependency_graph_enabled_for_new_repositories: false`) — so a fresh public
    consumer's first run `403`s until it is enabled. `docs/MIGRATION.md` gains an
    "Enable the dependency graph on new public consumers" step (idempotent
    `gh api -X PUT repos/<owner>/<repo>/vulnerability-alerts`, one-time per repo,
    mode-agnostic), and the scaffolded `ci.yml` `dependency-review` job carries a
    pointer comment at the failure site. Private consumers are unaffected (the
    gate is neutral there).

### Changed

- **Renovate: update `github-backup` from `==0.64.0` to `==0.64.2`** ([#1213](https://github.com/vig-os/devkit/pull/1213))
- **direnv scaffolds default to flake-generated pre-commit hooks** ([#1167](https://github.com/vig-os/devkit/issues/1167))
  - The direnv CI lane runs on the bare host runner (`resolve-toolchain` emits an
    empty container image), which lacks the devkit image's FHS loader and C++
    runtime that the hand-managed `.pre-commit-config.yaml`'s `pymarkdown` hook
    (native `pyjson5`) needs — so it fails with `ImportError: libstdc++.so.6`
    there, and every direnv consumer had to switch to flake-generated hooks by
    hand. A fresh `direnv` scaffold now activates an empty `hooks = { }` in
    `flake.nix` and drops the hand-managed YAML, so the shared flake hook set
    generates `.pre-commit-config.yaml` (a gitignored `/nix/store` symlink,
    dropping `pymarkdown`) and runs host-side. A consumer's own preserved
    `flake.nix` or committed config is never rewritten; `container`/`both` keep
    the hand-managed YAML (they run inside the image where `pymarkdown` works);
    `bare` is unaffected (it ships no flake and owns its own toolchain).

### Fixed

- **Detect host Nix probe scrubs the ambient `NIX_CONFIG`** ([#1216](https://github.com/vig-os/devkit/issues/1216))
  - The direnv-mode "Detect host Nix" step captured `nix --version 2>&1` (#1198)
    with the runner's ambient `NIX_CONFIG` still in effect. On a self-hosted
    runner whose service environment carries a malformed `NIX_CONFIG` (observed
    on exo-fleet's meatgrinder), nix rejects the config before printing the
    version, so the detect log recorded a `syntax error in configuration` parse
    error instead of the version string the diagnostic aims to capture. The probe
    now runs `env -u NIX_CONFIG nix --version 2>&1`, keeping the `2>&1` fold for
    other failure shapes, so the log shows the real version even when the
    runner's environment is broken. Non-fatal before the fix (the "Configure host
    Nix" step rewrites a clean `NIX_CONFIG`), diagnostic-only impact.
- **uvx tools with native wheels load libstdc++ in direnv-mode CI** ([#1181](https://github.com/vig-os/devkit/issues/1181))
  - On a non-Python direnv-mode consumer the CI preamble keeps the Nix CPython
    on `PATH`, whose loader does not search `/usr/lib`, so a `uvx`-run tool's
    manylinux native wheel (e.g. otterdog's `rjsonnet`) aborted with
    `libstdc++.so.6: cannot open shared object file` — the same failure class as
    the dropped `pymarkdown`/`pyjson5` hook. The root `justfile` now ships a base
    `with-native-libs` recipe that wraps one command with a command-scoped
    `LD_LIBRARY_PATH` sourced from `$VIGOS_STDCPP_LIB` or derived from the
    on-`PATH` `cc` wrapper, so a `justfile.project` recipe can run such a tool
    (`just with-native-libs uvx …`) without the wheel failing to import. It
    degrades to a no-op when neither source resolves the library.
- **direnv CI: forward the flake `shellHook` environment** ([#1180](https://github.com/vig-os/devkit/issues/1180))
  - The direnv-mode `setup-devkit-toolchain` preamble exported the dev-shell
    store bin dirs to `GITHUB_PATH` but dropped every environment variable a
    project's flake `shellHook` exports, so env defaults present in every local
    `nix develop`/direnv session silently vanished on CI — surfacing as unrelated
    tool errors (vig-os/org-config#40: a shellHook-seeded `OTTERDOG_TOKEN`
    placeholder worked locally, failed on CI). The preamble now diffs the ambient
    environment against the dev-shell environment (the `shellHook` has run inside
    `nix develop`) and forwards the vars the dev-shell adds or changes to
    `GITHUB_ENV`, minus a denylist of shell session state (`PATH`, `HOME`,
    `SHLVL`, `TMPDIR`, …) and Nix/stdenv build machinery (`NIX_*`, `buildInputs`,
    `stdenv`, `shellHook`, `*Phase`, …). The ambient diff keeps host secrets out
    of `GITHUB_ENV`; a random heredoc delimiter keeps multi-line values intact.
    Local-vs-CI parity is now the default in direnv mode, no consumer change.
- **`just` no longer leaks a git `fatal:` in a foreign-git worktree cwd** ([#1203](https://github.com/vig-os/devkit/issues/1203))
  - The `justfile.worktree` `_wt_repo` variable is a top-level backtick that
    `just` evaluates eagerly on every invocation, so its `git rev-parse
    --show-toplevel` ran for any recipe (`just sync`, `just lint`, …). In a git
    worktree whose `.git` file points at a gitdir outside a bind mount (the
    bare-`podman` scaffold context), git couldn't resolve the repo and printed
    `fatal: not a git repository: (null)` to stderr on every `just` call. The
    substitution now falls back to `pwd` (`git rev-parse --show-toplevel
    2>/dev/null || pwd`), matching the existing `setup-labels.sh` idiom —
    cosmetic only, the worktree recipes are unaffected.

### Security

- **Audit and baseline the managed GitHub Actions workflows (zizmor)** ([#1182](https://github.com/vig-os/devkit/issues/1182))
  - `zizmor` over the 14 devkit-managed workflows previously surfaced 73 findings
    (40 high / 32 medium) that every consumer had to baseline against code it does
    not own. Devkit now audits its own output: 8 findings fixed upstream and the
    intentional remainder shipped as a devkit-owned baseline so consumer baselines
    shrink to zero.
  - **Fixed (8):** `persist-credentials: false` on the read-only checkouts that
    never push or fetch (CI lint/test/resolve-toolchain/dependency-review,
    `codeql.yml`, and the `renovate-changelog-build`/`sync-issues` toolchain
    checkouts) — 7 `artipacked` findings; and the `sync-main-to-dev` cleanup step's
    release-app token moved into `env:` — 1 `template-injection` finding. All
    behavior-preserving.
  - **Baseline shipped:** a maintained `zizmor.yml` (scaffolded/managed, registered
    in `scripts/manifest.toml`) suppresses the 65 residual findings that cannot be
    fixed without changing release/CI behavior (`unpinned-images` for the
    runtime-resolved toolchain image, broadly-scoped `github-app` release tokens,
    `secrets: inherit` release fan-out, the renovate-changelog `dangerous-triggers`,
    and credential-persisting push checkouts). Every exemption is scoped to a
    managed-workflow basename, so a consumer-authored workflow never inherits one.
  - **Gate added:** devkit CI (`ci.yml` `project-checks`) lints the managed set
    against the shipped baseline, so a regression or a new audit fails devkit CI
    instead of reaching consumers. Policy documented in `docs/WORKFLOW_SECURITY.md`.

## [1.3.1](https://github.com/vig-os/devkit/releases/tag/1.3.1) - 2026-07-17

### Added

- **Document the first-release manual promote runbook** ([#1151](https://github.com/vig-os/devkit/issues/1151))
  - `promote-release.yml` is dispatched via `workflow_dispatch`, which GitHub
    only registers for workflows present on the **default branch** — and the
    release-PR merge that puts it there is what promote itself performs, so a
    consumer's *first* promote 404s (chicken-and-egg). `docs/MIGRATION.md` gains
    a "First release after migrating to devkit" section with the end-to-end
    manual promote sequence (undraft the Release → merge the release PR → RC
    cleanup), a note that the manual path cannot be resumed by the workflow
    once the draft/PR preconditions are consumed, and a pointer to the
    floating-tag handling. Every subsequent release promotes normally.
- **Document the first-release floating-tag ruleset bypass** ([#1152](https://github.com/vig-os/devkit/issues/1152))
  - The imported Tag ruleset bypasses only the Release App (Integration) — right
    for steady state, where `promote-release.yml` moves `<prefix>X` /
    `<prefix>X.Y` with the app token — but on a first release the promote
    workflow is not dispatchable and no human (not even an admin) can move the
    floating tags (`422 Cannot update this protected ref`), so the release
    publishes with `<prefix>X` stale and `<prefix>X.Y` missing, silently
    breaking the `uses: owner/repo@<prefix>X` pin. `docs/MIGRATION.md` gains a
    "First-release floating tags" subsection: temporarily add a
    `RepositoryRole: admin` bypass to the Tag ruleset, move the tags to the
    peeled release commit (the same `move_tag` semantics as
    `promote-release.yml`), then revert the ruleset.

### Changed

- **Renovate dependency update** ([#1161](https://github.com/vig-os/devkit/pull/1161))
  - Update `actions/attest` from `v4.1.1` to `v4.2.0`
  - Update `vig-os/commit-action` from `v0.3.0` to `v0.3.1`
  - Update `vig-os/sync-issues-action` from `v0.2.2` to `v0.4.0`
- **Renovate: update `github/codeql-action` from `99df26d` to `7188fc3`** ([#1160](https://github.com/vig-os/devkit/pull/1160))
- **Release extension seam gains a documented token ceiling** ([#1144](https://github.com/vig-os/devkit/issues/1144))
  - The `extension` caller job in the scaffolded `release.yml` now grants the
    `release-extension.yml` seam a ceiling of `contents: read`, `packages: write`,
    `id-token: write`, `attestations: write`. A called reusable workflow can only
    *downgrade* the caller's `GITHUB_TOKEN`, never elevate it, so with no caller
    grant the seam was capped read-only and write-scoped extensions
    (`actions/attest-build-provenance`, GHCR publish) were silently denied. This
    is a ceiling, not a grant: the shipped default no-op stays read-only and a
    consumer opts a job in by declaring the scopes it needs, up to the ceiling.
    Scopes beyond it (e.g. `contents: write`) still belong in a consumer-owned
    tag-push workflow. Documented in `docs/DOWNSTREAM_RELEASE.md`.

### Fixed

- **Commit only the non-ignored `dist/` on release finalize** ([#1159](https://github.com/vig-os/devkit/issues/1159))
  - The finalize step passed the whole `dist` directory to `commit-action`
    (`FILE_PATHS: CHANGELOG.md,dist`). `commit-action` walks a directory path on
    disk and force-adds **every** file it finds — it never consults
    `.gitignore` — so the gitignored tsc/ncc byproducts (`dist/src/**`,
    `*.tsbuildinfo`) were re-committed on every final release, re-tracking them on
    `main`, on `dev` (via `sync-main-to-dev`), and in the tag tree, and making the
    sanctioned `git rm --cached` cleanup impossible to persist (it re-bit as a
    release-PR `Dist Check` failure after an ncc/tsc-affecting dep bump). The
    build step now computes the tracked-plus-untracked-but-not-ignored set with
    `git ls-files -co --exclude-standard -- dist` (i.e. `git add`/`.gitignore`
    semantics) and the finalize commit ships only those explicit files, so the
    real bundle (`dist/index.js`, `dist/licenses.txt`) is committed without the
    gitignored emit.
- **Fail loud with remediation when a first-time floating-tag create is denied** ([#1157](https://github.com/vig-os/devkit/issues/1157))
  - `promote-release.yml` force-**updates** an existing `<prefix>X` /
    `<prefix>X.Y` via `PATCH`, but the first release of a **new** floating level
    must **create** the ref (`POST /git/refs`). When the Tag ruleset restricts
    tag creation and the Release App is not a bypass actor for its `creation`
    rule, the create is denied as the opaque `Reference does not exist`
    (HTTP 422); `retry` then hammered the permanent denial and the job exited 1
    with no actionable signal — even though publish + merge had already
    succeeded, leaving the advertised `@<prefix>X.Y` pin silently missing. The
    move step now guards the create and emits a `::error::` annotation naming the
    tag, target commit, ruleset root cause, and the one-off remediation
    (`docs/MIGRATION.md#first-release-floating-tags`, extended to cover a new
    level introduced in steady state) instead of a bare `gh` error.
- **Skip trunk-reachable history in release-PR commit validation** ([#1149](https://github.com/vig-os/devkit/issues/1149))
  - On a freshly migrated consumer's first release PR (`release/X.Y.Z` →
    `main`), the `Commit Messages` job validated `merge-base(base, head)..head`,
    which spans the entire pre-migration history since the last release —
    commits merged before the commit gate existed. A single non-compliant
    historical commit permanently blocked the first release train (immutable
    shared history, neither a merge nor bot-authored, so no exemption applied).
    `validate-commit-range` gains a repeatable `--exclude-reachable REF` option,
    and the scaffolded `ci.yml` now passes `--exclude-reachable origin/dev` on
    non-dev PRs: commits already reachable from the trunk branch were gated (or
    grandfathered) on their way into trunk and are no longer re-litigated. The
    exclusion is a no-op on a dev PR (whose base *is* dev), so it only tightens
    release/main PR ranges.
- **Pin the release finalize sync-issues dispatch to the release branch** ([#1150](https://github.com/vig-os/devkit/issues/1150))
  - The `finalize` job in `release-core.yml` dispatched `sync-issues.yml` with
    no `--ref`, so GitHub resolved the workflow on the **default branch** — the
    pre-devkit workflow until the first devkit release merges — and both
    `gh run list` polls omitted `--branch`, so a concurrent scheduled run could
    be mistaken for the dispatched one. On a consumer's first final release this
    timed out at finalize and triggered the automatic rollback. The dispatch now
    passes `--ref "release/$VERSION"`, both polls filter `--branch
    "release/$VERSION"`, and the wait ceiling is raised from 120 s to 600 s
    (the first release-branch sync has no cutoff cache and self-heals up to
    14 days of history).
- **Render CodeQL push `paths:` filter per detected language** ([#1142](https://github.com/vig-os/devkit/issues/1142))
  - The scaffolded `codeql.yml` hardcoded the push-to-main trigger's `paths:`
    filter to `**.py`, so on a Node consumer a push touching only TS/JS never
    fired the post-merge CodeQL scan (only the unfiltered PR trigger caught it).
    `init-workspace.sh` now renders the filter from the same language detection
    as the matrix: python → `**.py`; node → `**.ts`/`**.js`/`**.mjs`/`**.cjs`;
    rust adds no source globs; the `.github/workflows/**` catch-all is always
    kept. Because `codeql.yml` is a managed file, consumer hand-fixes are no
    longer reverted on every devkit upgrade.
- **Never migrate scaffold-committed or template gitignore lines** ([#1145](https://github.com/vig-os/devkit/issues/1145))
  - The [#1111](https://github.com/vig-os/devkit/issues/1111) gitignore
    migration copied entries that shadow scaffold-COMMITTED files: the old
    Python-template `.gitignore` shipped `.envrc`, and migrating that entry
    into `.gitignore.project` silently kept the scaffolded `.envrc`
    ([#640](https://github.com/vig-os/devkit/issues/640)) untracked, breaking
    direnv onboarding on every clone (observed live on the sync-issues-action
    1.3.0 deploy, vig-os/sync-issues-action#106). Scaffold-committed file
    names (`.envrc`, `.gitignore.project`, `flake.nix`, `flake.lock`,
    `justfile`, `justfile.project`, `.vig-os`) now never migrate.
  - It also treated stale devkit language-template lines as consumer-authored:
    the managed set was built from the DETECTED languages' fragments only, so
    a repo that switched language templates (e.g. old Python-flavored managed
    `.gitignore`, now a Node repo) got ~90 lines of `__pycache__/`-style junk
    dumped into its consumer-owned file. The managed set is now built from ALL
    `gitignore.d/` fragments — any line found in any devkit fragment is
    template material, never migrated.

## [1.3.0](https://github.com/vig-os/devkit/releases/tag/1.3.0) - 2026-07-15

### Added

- **Scaffold CI dependency-review gate** ([#1140](https://github.com/vig-os/devkit/issues/1140))
  - Consumer `ci.yml` now runs a standalone `dependency-review` job
    (`actions/dependency-review-action` v5, `fail-on-severity: high`) that
    blocks PRs introducing known-vulnerable dependencies off GitHub's
    dependency graph — no toolchain or container required.
  - Guarded to public-repo pull requests (the action only diffs base/head on
    PRs, and the dependency-graph API is unavailable on Free-plan private
    repos), so private repos get a skipped-neutral run and auto-activate when
    flipped public (#1039 pattern); `CI Summary` requires it without going red
    on push/dispatch/private-repo skips.

### Changed

- **Renovate dependency update** ([#1134](https://github.com/vig-os/devkit/pull/1134))
  - Update `actions/setup-node` from `v6.4.0` to `v6.5.0`
  - Update `cachix/install-nix-action` from `v31.10.7` to `v31.11.0`
  - Update `vig-os/commit-action` from `v0.2.0` to `v0.3.0`
- **Renovate: update `actions/setup-node` from `v6.4.0` to `v7.0.0`** ([#1135](https://github.com/vig-os/devkit/pull/1135))
- **Evict perl from the image (neovim without wl-clipboard)** ([#1108](https://github.com/vig-os/devkit/issues/1108))
  - perl 5.42.0 and its module stack (libwww-perl, XML-Twig, File-MimeInfo,
    X11-Protocol, …) had one remaining anchor after
    [#1107](https://github.com/vig-os/devkit/issues/1107) swapped full `git` for
    `gitMinimal`: `neovim → wl-clipboard → xdg-utils → perl`. The nixpkgs neovim
    wrapper suffixes `wl-clipboard` onto the wrapped binary's PATH as the Wayland
    clipboard provider (`waylandSupport`, on by default on Linux), and
    wl-clipboard drags xdg-utils, which drags perl.
  - In a headless container this provider is dead code — there is no Wayland
    socket, so `wl-copy`/`wl-paste` never run. The clipboard path that actually
    works over VS Code remote / SSH is OSC52, which nvim >= 0.10 uses natively
    when no display clipboard tool is on PATH.
  - The image now re-wraps `neovim-unwrapped` with `wrapNeovimUnstable`
    (replicating the stock legacy wrap — empty rc, providers disabled — but with
    `waylandSupport = false`), evicting the wl-clipboard → xdg-utils → perl
    subtree. Measured **~108 MiB** off the uncompressed closure
    (1,758,754,952 → 1,645,235,648 bytes).
  - Dev-shell behavior is unchanged: `devTools` still ships the stock wrapped
    neovim (which keeps wl-clipboard for real Wayland hosts); the swap is scoped
    to the image only.
- **Restrict image locales to en_US.UTF-8** ([#1104](https://github.com/vig-os/devkit/issues/1104))
  - The image shipped the full 222 MiB upstream `glibcLocales` archive but only
    ever uses `en_US.UTF-8`. The `imageTools` entry and the `LOCALE_ARCHIVE`
    OCI-config env now share one overridden derivation
    (`allLocales = false; locales = [ "en_US.UTF-8/UTF-8" ]`), so exactly one
    small (~3 MiB) locale path lands in the closure — a ~220 MiB uncompressed
    reduction with zero functional change.
- **Drop vestigial baked bandit from the image** ([#1105](https://github.com/vig-os/devkit/issues/1105))
  - Hooks already run the venv bandit via `uv run` (pinned `bandit[toml]==1.9.4`); the baked copy was unused.
  - Removes ~74 MiB from the image closure — a stray CPython 3.13 package stack (nixpkgs builds `bandit` on 3.13 while the image toolchain is 3.14) plus a duplicate `git-minimal` pulled in via gitpython.
- **Evict the redundant CPython 3.13 interpreter from the image** ([#1107](https://github.com/vig-os/devkit/issues/1107))
  - The image carried a second CPython interpreter (`python3-3.13.13`, 127 MiB)
    that the chosen toolchain (`python3.14`, `UV_PYTHON`, `vig-utils`) never
    uses. It was held by four independent anchors, all of which had to fall:
    `bandit` ([#1105](https://github.com/vig-os/devkit/issues/1105)), `criu` via
    the podman runtime ([#1106](https://github.com/vig-os/devkit/issues/1106)),
    full `git` (git-p4/python helpers), and `actionlint` (its optional
    `python3.13-pyflakes` lint wrapper) — the last two removed here.
  - The image now ships `gitMinimal` (`perlSupport`/`pythonSupport`/
    `guiSupport`/`withManual` all off) instead of full `git`, and an
    `overrideAttrs`'d `actionlint` whose wrapper drops `pyflakes` (keeping
    `shellcheck`). Together this evicts the 3.13 interpreter and full git's
    `git-doc`, measuring **~149 MiB** off the uncompressed closure beyond the
    bandit/criu cuts.
  - Contract (declared non-contract in
    [#1103](https://github.com/vig-os/devkit/issues/1103), `semver:minor`): the
    image loses `git send-email`/`svn`/`p4`/`gitk`/`git gui` and built-in
    `git help <cmd>` man pages, and actionlint's inline-python lint on workflow
    `run:` steps. Builtin-C porcelain (`log`, `commit`, `rebase -i`, `add -p`,
    worktrees) and SSH commit signing are unaffected; `gettext` stays (still
    linked by gitMinimal for i18n).
  - Dev-shell behavior is unchanged: `devTools` still ships full `git` and stock
    `actionlint`; the swaps are scoped to the image only.
- **Replace in-image podman runtime with DooD-only client** ([#1106](https://github.com/vig-os/devkit/issues/1106))
  - The image now ships a client-only podman: its local-runtime helpers
    (`crun`, `criu`, `conmon`, `netavark`, `passt`, `libkrun`/`libkrunfw`,
    `aardvark-dns`, `fuse-overlayfs`, `runc`) are `.override`n with an empty
    stub, dropping ~67 MiB of uncompressed image closure. The epic's ~254 MiB
    estimate assumed removing podman entirely; retaining the client binary
    (~54 MiB) and `systemd` (rpath-linked into it; `systemdMinimal` breaks
    `podman logs` per the nixpkgs pin) reduces the net saving to ~67 MiB.
  - In-container isolated (nested) container execution is removed — the retired
    podman-in-podman sidecar model, declared non-contract in
    [#1103](https://github.com/vig-os/devkit/issues/1103).
  - Docker-out-of-Docker against the host's rootless podman socket (the
    consumer scaffold's existing `DOCKER_HOST` wiring) is unchanged.
  - The `docker -> podman` shim is retained and now execs the client-only
    podman.
  - Dev-shell behavior is unchanged: `devTools` still ships the full podman
    runtime for daemonless `podman run` on a real host; the swap is scoped to
    the image only.

### Fixed

- **Gate promote on release-PR mergeability before the irreversible publish** ([#1132](https://github.com/vig-os/devkit/issues/1132))
  - `promote-release.yml`'s `validate` job verified the release PR was
    non-draft, approved, and CI-green but never checked whether it was actually
    *mergeable*. Because the sequence is `validate → promote (undraft, one-way
    under immutable releases) → merge`, a PR that was `BEHIND` `main` (or
    `BLOCKED`/`DIRTY`) passed validation, the GitHub Release was published, and
    only then did the merge fail — leaving a half-promoted release whose PR
    never reached `main` and which cannot be re-run to recover.
  - The `validate` PR check now fetches `mergeable`/`mergeStateStatus` and
    fails fast unless the PR is mergeable, re-querying while GitHub is still
    computing the state (`UNKNOWN`). Keeps the invariant: never start the
    irreversible publish unless the merge can succeed.

- **Migrate hand-added root `.gitignore` lines into `.gitignore.project` on upgrade** ([#1111](https://github.com/vig-os/devkit/issues/1111))
  - The [#1092](https://github.com/vig-os/devkit/issues/1092) fix made
    `.gitignore.project` the durable home for repo-root ignores, but the upgrade
    that introduces it seeds it empty — so any ignores a consumer had hand-added
    directly to the managed (regenerated) root `.gitignore` (`.DS_Store`,
    editor/OS cruft, project paths) were silently dropped when `render_gitignore`
    rebuilt root `.gitignore` from the template.
  - `init-workspace.sh` now snapshots the pre-overwrite root `.gitignore` and
    migrates its consumer-added entries (non-blank, non-comment lines that are
    not provided by the template base, an active language fragment, or the #1092
    seed, and not already present) into `.gitignore.project`, from where they
    flow back into the regenerated root `.gitignore`. The migration is
    append-only and deduplicated, so it never reorders the consumer's existing
    entries and a second upgrade re-adds nothing (idempotent); it prints the
    count and list of migrated lines.

- **Install project deps before building the release artifact** ([#1130](https://github.com/vig-os/devkit/issues/1130))
  - The `Build release artifact` step in `release-core.yml` ran `just bundle`
    without a preceding `just sync`, so a JS-Action consumer's bundler (`ncc`, a
    devDependency) was absent from PATH — the finalization step exited 127 and
    the `final` release rolled back. Only surfaced on a real `final` release (the
    step is gated on `release_kind == 'final'` and a detected `bundle` recipe).
  - The step now runs `just sync` (language-neutral: `npm ci` / `uv sync`) before
    `just bundle`, matching every other build job. No-op for consumers without a
    bundle recipe.

- **Wire `core.hooksPath` for direnv consumers** ([#1112](https://github.com/vig-os/devkit/issues/1112))
  - In direnv / `nix develop` mode the dev-shell never set `core.hooksPath`, so
    commit-time hooks (pre-commit / commit-msg via prek) were silently inactive
    until the consumer set it by hand — a local commit could bypass the gate with
    only CI catching it later. Devcontainer mode already wired it in setup.
  - `mkProjectShell`'s shellHook now sets `core.hooksPath` → `.githooks` on shell
    entry, mirroring the devcontainer and reinforcing the `.githooks` entry-point
    invariant (never installing into `.git/hooks`, never unsetting it).
  - Guarded to a scaffold-shaped repo (a `.githooks/` directory at the git
    toplevel) and to the main worktree, so it leaves non-scaffold consumers
    untouched and never fights the worktree flow (which deliberately unsets
    `core.hooksPath` and installs prek hooks directly); idempotent on re-entry.
- **Post-scaffold dependency sync is mode-aware and no longer aborts a successful upgrade** ([#1118](https://github.com/vig-os/devkit/issues/1118))
  - In `direnv` and `bare` modes the container-side `just sync` is now skipped
    entirely: the consumer's host nix/direnv shell owns dependency install, and a
    container-side `npm ci`/`uv sync` would write wrong-platform, wrong-owner
    artifacts into the bind-mounted workspace. An informational line notes the skip.
  - In `devcontainer`/`both` modes the sync still runs but is non-fatal — a failure
    (e.g. `npm error Exit handler never called!`) now warns and continues instead of
    aborting init with a misleading "Failed to initialize workspace", since the
    scaffold itself is already complete.
- **Preserve a flake-hooks `.pre-commit-config.yaml` store symlink on upgrade** ([#1117](https://github.com/vig-os/devkit/issues/1117))
  - In direnv mode a flake with `hooks = { }` generates `.pre-commit-config.yaml`
    as a symlink into the host `/nix/store`, which is not mounted inside the image
    where `init-workspace.sh` runs — so the symlink is dangling from the
    container's view. The preserve/exclude and report gates tested presence with
    `-e`/`-f`, which follow the link and reported it absent, so `rsync -avL`
    overwrote the symlink with the ~6 KB template config and the
    [#1092](https://github.com/vig-os/devkit/issues/1092) ignore auto-seed never
    fired — leaving a committed, non-ignored template shadowing the generated
    config (observed on `commit-action` 1.2.0→1.2.1).
  - A new `path_present` helper treats a symlink of any kind (including a dangling
    one) as present at all three gates — the rsync exclude builder, the
    add/preserve report classification (`--preview` now lists it as PRESERVED),
    and the `PRECOMMIT_CONFIG_PREEXISTED` divergence guard — so the symlink
    survives untouched and the ignore seed still runs.
- **Preserve tag-scheme keys across `--force` upgrades** ([#1116](https://github.com/vig-os/devkit/issues/1116))
  - `init-workspace.sh` read back `DEVKIT_MODE`/identity/`DEVKIT_MODULES` before
    the managed-template overwrite of `.vig-os`, but not `DEVKIT_TAG_PREFIX` or
    `DEVKIT_FLOATING_TAGS`, so an upgrade silently reset a consumer's release
    tag scheme to the empty template defaults (observed cutting bare tags and
    stalling floating tags on the commit-action 1.2.0 → 1.2.1 upgrade).
  - Both keys are now read before the overwrite and written back (bare, matching
    the template's unquoted form) when the consumer set them.
- **Post-promote sync-main-to-dev no longer conflicts on the workspace changelog mirror** ([#1115](https://github.com/vig-os/devkit/issues/1115))
  - The prepare extension's sibling-commit reconcile left the mirror's merge base
    at pre-freeze content, so `assets/workspace/.devcontainer/CHANGELOG.md`
    conflicted in the post-promote sync-main-to-dev merge every release cycle
    ([#1091](https://github.com/vig-os/devkit/issues/1091),
    [#1114](https://github.com/vig-os/devkit/issues/1114)).
  - The extension now fast-forwards dev to the release branch's mirror-sync
    commit (a non-force app ref update, taken only while dev still sits on the
    freeze commit) so the mirror rewrite is shared ancestry — the same property
    that keeps the root changelog conflict-free.
  - A dev-advanced race (or any ref-update failure) falls back to the previous
    sibling-commit reconcile, exactly the status quo.

### Security

- **Drop vestigial job-level `GITHUB_TOKEN` write grants from workflow templates** ([#1136](https://github.com/vig-os/devkit/issues/1136))
  - An OpenSSF Scorecard TokenPermissions audit traced every job-level
    `contents: write` / `actions: write` grant in the rendered release/sync
    workflows to the token that performs the write: each git push, tag push,
    `gh release`, `gh pr`, `gh api` mutation and `gh workflow run` rides a
    COMMIT_APP / RELEASE_APP installation token, not the job's `GITHUB_TOKEN`.
  - Those grants are now reduced to `read` across `prepare-release.yml` (prepare,
    rollback), `promote-release.yml` (validate, promote, merge, cleanup,
    floating-tags), `release.yml` (core + publish caller blocks, rollback),
    `release-core.yml` (finalize), `release-publish.yml` (publish),
    `sync-issues.yml` (sync) and `sync-main-to-dev.yml` (sync), shrinking the
    blast radius of a compromised step to a read-only `GITHUB_TOKEN`.
  - `promote-release.yml`'s *Verify draft GitHub Release exists* step now reads
    drafts with the RELEASE_APP token (GitHub only returns drafts to a token with
    push access), so the `validate` job can drop to `contents: read` without
    hiding the draft. `sync-issues.yml`'s `sync` job keeps `actions: write` — its
    cache-deletion step calls `gh api ... -X DELETE` on `github.token`.
- **Retire the perl 5.42.0 CVE exception batch** ([#1108](https://github.com/vig-os/devkit/issues/1108))
  - With perl gone from the image closure (neovim no longer anchors it via
    wl-clipboard → xdg-utils), the perl 5.42.0 CVE exceptions in `.vulnixignore`
    are **deleted** rather than maintained: CVE-2026-4176, and the CPANSec batch
    CVE-2026-13221 / CVE-2026-57432 (accepted "pending upstream stable fix" in
    [#1097](https://github.com/vig-os/devkit/issues/1097)/[#1098](https://github.com/vig-os/devkit/issues/1098),
    fixed only in the perl 5.43.x development series). Fewer packages, fewer
    exceptions to babysit; the nightly vulnix scan no longer needs them.

## [1.2.1](https://github.com/vig-os/devkit/releases/tag/1.2.1) - 2026-07-15

### Added

- **Durable committed home for repo-root ignores (`.gitignore.project`)** ([#1092](https://github.com/vig-os/devkit/issues/1092))
  - New preserved, consumer-owned `.gitignore.project` (mirroring `justfile.project`): the only committed place git honors for repo-ROOT ignores, since git reads root ignores solely from the managed root `.gitignore` that devkit regenerates on every upgrade. `init-workspace.sh` appends its contents to the regenerated `.gitignore` after the per-language fragments, so root-level consumer ignores survive every upgrade. The base `.gitignore` header and the `flake.nix` opt-in note now point here instead of advising an edit the upgrade destroys.
- **Warn on flake pin / `DEVKIT_VERSION` skew** ([#1093](https://github.com/vig-os/devkit/issues/1093))
  - A `--force` direnv/both upgrade that advances the scaffold now warns when the
    consumer's pinned `vigos` flake `ref` lags the `DEVKIT_VERSION` being
    written — the two ship coupled halves of the same change (e.g. #1053's JSONC
    banner + its `check-json` exclude) and must move together, else strict hooks
    reject files the new scaffold wrote.
  - Non-fatal; a floating (unpinned) input or a matching pin stays silent.
  - The pinned ref is read from the real `vigos.url` input line only, not the
    `?ref=<tag>` doc-comment example that ships above it in the standard-layout
    `flake.nix`; previously the extractor matched the comment first, reported the
    literal `<tag>`, and false-fired even on an aligned pin ([#1110](https://github.com/vig-os/devkit/issues/1110)).

### Fixed

- **Managed `.gitignore` rewrite no longer drops consumer-required ignores** ([#1092](https://github.com/vig-os/devkit/issues/1092))
  - When the flake-hooks opt-in installs `.pre-commit-config.yaml` as a `/nix/store` symlink, the ignore for it is now seeded automatically on every (re)scaffold — gated strictly on the store-symlink condition, so a hand-managed consumer that commits a real `.pre-commit-config.yaml` file is never affected.
  - The Node fragment now ignores the `tsc`/`ncc` declaration byproducts under `dist/src/` (`.d.ts` / `.d.ts.map` files embed absolute `file://` paths regenerated per checkout) while keeping the committed bundle `dist/index.js` and `dist/package.json` tracked — no blanket `dist/` ignore.
- **Preserve customized lint configs `.pymarkdown` / `.yamllint` on upgrade** ([#1099](https://github.com/vig-os/devkit/issues/1099))
  - Promoted the markdown-lint config `.pymarkdown` (the JSON pymarkdown reads),
    the `.yamllint` config, and the `.pymarkdown.config.md` doc companion to
    `PRESERVE_FILES`, so repo-specific `ignore:` globs and rule disables survive
    `install.sh --force` instead of being silently overwritten (same class as
    `.pre-commit-config.yaml` #878 and `.typos.toml` #913).
  - The upgrade now prints a template diff against each preserved file so
    lint-rule evolution stays visible. The comment-capable `.yamllint` /
    `.pymarkdown.config.md` templates render the preserved provenance banner;
    `.pymarkdown` is strict JSON and stays un-bannered, like `renovate.json`.
- **Candidate releases no longer fail the draft/approval gate** ([#1095](https://github.com/vig-os/devkit/issues/1095))
  - The scaffolded `release-core.yml` "Find and verify PR" step applied the draft + approval gate to every release kind, so a `release_kind=candidate` dispatch failed against a still-draft PR (`ERROR: PR #N is still in draft`). This was template drift: the #902 fix landed in devkit's own `release.yml` but was never mirrored into the scaffolded template consumers receive. The draft + approval checks are now guarded behind `release_kind=final`; candidates gate on CI only, consistent with `RELEASE_CYCLE.md`.

## [1.2.0](https://github.com/vig-os/devkit/releases/tag/1.2.0) - 2026-07-14

### Added

- **Prepare-release extension hook (`prepare-release-extension.yml`)** ([#1059](https://github.com/vig-os/devkit/issues/1059))
  - New scaffolded reusable workflow (`on: workflow_call`, default no-op) — the *mutating* counterpart to `release-extension.yml`. `prepare-release.yml` calls it after the `release/X.Y.Z` branch is created and before the draft PR to `main` opens, so any commits a consumer's extension pushes to the fresh release branch are in the PR diff from the start. It is a preserved, consumer-owned file (upgrades never clobber it) and receives `version`, `release_branch`, `branch_sha`, `dry_run`, and the git user name/email, with `secrets: inherit` so it can mint the `COMMIT_APP` token to push to the write-protected release branch.
  - The prepare phase is split into jobs (`prepare` → `extension` → `open-pr`) with a single `rollback` job across all of them; an extension failure deletes the partial release branch (erasing its commits) and restores `CHANGELOG.md` on `dev`, reusing the existing rollback logic. The hook contract, dry-run, and rollback semantics are documented in [`docs/DOWNSTREAM_RELEASE.md`](https://github.com/vig-os/devkit/blob/main/docs/DOWNSTREAM_RELEASE.md).
  - Devkit dogfoods the hook: its own `prepare-release-extension.yml` runs the workspace-manifest sync that was a hardcoded divergence in `prepare-release.yml`, making the prepare workflow scaffold-shaped again. It also reconciles the changelog mirror (`assets/workspace/.devcontainer/CHANGELOG.md`) on `dev` after the root-only freeze — as its last step, so every failure path leaves dev's root and mirror consistent — keeping the `sync-manifest` hook green on dev PRs during the release window.
- **Provenance banners on the JSONC scaffold files** ([#1053](https://github.com/vig-os/devkit/issues/1053))
  - `.devcontainer/devcontainer.json`, `.vscode/settings.json`, and `.devcontainer/workspace.code-workspace.example` now carry the two-line provenance banner as `//` (JSONC) comments — the same managed/preserved mechanism as every other scaffolded file, closing the gap left open in #1036. A new `jsonc` comment style was added to the `Banner` transform and the three paths were removed from the banner skip-list.
  - The strict `check-json` pre-commit hook is given an `exclude` for exactly these three paths in `nix/hooks.nix` (the SSoT; both committed `.pre-commit-config.yaml` files follow, drift-gated). Strict-JSON files (`renovate.json` and friends) remain banner-free and strictly checked.
- **Provenance banner in scaffolded assets** ([#1036](https://github.com/vig-os/devkit/issues/1036))
  - Every comment-capable file scaffolded into a downstream repo now carries a two-line banner stating that devkit manages the file, whether an upgrade overwrites it, and where to file bugs / missing tools. The banner comes in two variants — **managed** (regenerated on upgrade) and **preserved** (seeded once, yours to edit) — chosen automatically from `PRESERVE_FILES` (the SSoT in `init-workspace.sh`) by a new `Banner` transform wired into `sync_manifest.py`, so the classification cannot drift from a hand-typed copy. The `sync-manifest` pre-commit hook regenerates the banners on every commit and fails on any hand-edited or missing one.
  - The banner carries **no version string** (`.vig-os` remains the version SSoT), so it stays byte-stable across releases and never floods upgrade diffs. Strict-JSON files (`renovate.json`, `.github/renovate-default.json`, `.claude/worktrees.json`, `.pymarkdown`) and a small documented set of other files (JSONC under the strict `check-json` hook, the render-gated `.pre-commit-config.yaml`, changelogs, `.vig-os`, `LICENSE`) are explicitly skipped; coverage is knowingly partial.
  - The stale `justfile.devc` banner — which pointed at the root `justfile` that an upgrade overwrites — is corrected to point at `justfile.project`.
- **Opt-in floating major/minor tags at promote (`DEVKIT_FLOATING_TAGS`)** ([#1045](https://github.com/vig-os/devkit/issues/1045))
  - New optional `.vig-os` key (comma-separated subset of `major,minor`; empty =
    off) makes the scaffolded `promote-release.yml` force-move `<prefix>X` and/or
    `<prefix>X.Y` to the promoted final-release commit, giving Action consumers the
    standard `uses: owner/repo@v0` pinning contract with promote-gated moves.
  - A new `floating-tags` job runs only after the Release is published and the
    release PR is merged (the post-acceptance gate); it is idempotent (skips when a
    tag already points at the release commit), final-only, composes with
    `DEVKIT_TAG_PREFIX`, and pushes with the RELEASE_APP token so a tag ruleset can
    make floating-tag moves app-exclusive. Off by default — no change for devkit or
    existing consumers.
- **Per-repo release tag prefix (`DEVKIT_TAG_PREFIX`)** ([#1044](https://github.com/vig-os/devkit/issues/1044))
  - New optional `.vig-os` key threads a tag prefix through the scaffolded release
    pipeline, applied **only at the publishing edge** — the pushed git tag name and
    the changelog release link. Absent/empty reproduces today's bare `X.Y.Z` tags
    byte-for-byte (no change for devkit or existing consumers); Action-publishing
    repos set `v` for the `actions/checkout@v5` ecosystem convention.
  - `resolve-toolchain` reads the key and emits a `tag-prefix` output; `release.yml`
    threads it into `release-core.yml`/`release-publish.yml`, and it composes into
    the RC-discovery pattern, publish tag, `tag_state` check, `gh release create`,
    the `prepare-release` tag-existence guard, and the `promote-release` release/RC
    validation and cleanup. The `version` input, `release/X.Y.Z` branch name, and
    `## [X.Y.Z]` freeze heading stay bare everywhere.
  - `prepare-changelog finalize` gains `--tag-prefix`, prefixing both the release
    link URL and the displayed heading (`## [v0.3.0](…/tag/v0.3.0) - DATE`); an
    empty prefix is byte-identical to prior output.
- **Scaffolded security-scan workflows skip on private repos** ([#1039](https://github.com/vig-os/devkit/issues/1039))
  - `codeql.yml` and `scorecard.yml` now guard their analysis job with
    `if: ${{ !github.event.repository.private }}`. Neither scan can ever succeed
    on a private repo — CodeQL needs GitHub Advanced Security (unavailable on
    Free-plan private repos) and OpenSSF Scorecard is public-only — so a private
    consumer previously scaffolded two permanently red workflows. Private repos
    now get a skipped (neutral) run; a repo later flipped public starts scanning
    automatically with no re-scaffold. Public consumers are unaffected. The guard
    is valid on every declared trigger (`pull_request`, `push`, `schedule`).
- **`mkProjectShell` accepts an overridable Python interpreter** ([#1038](https://github.com/vig-os/devkit/issues/1038))
  - New opt-in `python ? pkgs.python314` argument: `UV_PYTHON` and the bare
    `python`/`python3` on PATH now follow the override, so a consumer whose
    nixpkgs C-extension dependency is built against a different CPython ABI
    (e.g. `pkgs.freecad`, built against the nixpkgs default 3.13) can align the
    interpreter `uv` pins — `mkProjectShell { python = pkgs.python313; extraPackages = [ pkgs.freecad ]; }`.
    Omitting the argument is byte-identical to the pinned-3.14 default.
- **`node` capability module with selectable Node version** ([#1027](https://github.com/vig-os/devkit/issues/1027))
  - `mkProjectShell` gains a `node` capability module: `modules = [ "node" ]`
    puts `nodejs` (which bundles `npm`) in the dev-shell, replacing the
    hand-wired `extraPackages = [ pkgs.nodejs ]` every TS-action consumer copied.
  - Lands the per-module-options mechanism the capability-modules ADR deferred:
    a `modules` entry may now be an attrset `{ name = "node"; version = 22; }`
    (selecting `pkgs.nodejs_<major>`) alongside the plain `"node"` string;
    unknown option keys and unavailable/insecure majors fail at eval time. A
    pinned version is prepended on PATH so it wins over the `nodejs` the
    toolchain SSoT already ships. `modules = [ ]` is byte-identical to before.
  - Node-detected repos get npm-mapped `justfile.project` recipes seeded at
    their first scaffold (`sync` = `npm ci`, plus `lint`/`test`/`build`/`bundle`)
    instead of the uv template, so `just sync` / `just test` work under Node; an
    existing `justfile.project` is never touched. The module ships shell packages
    only — eslint/prettier hooks and the codeql language stay out of scope.
- **Opt-in release artifact/bundle step for repos that ship a committed build** ([#1029](https://github.com/vig-os/devkit/issues/1029))
  - `release-core.yml` now detects a `bundle` just recipe via `just --summary` in the finalize job; when present it runs `just bundle` and commits `dist/` alongside `CHANGELOG.md` in the finalization commit, so a JS Action (or any repo shipping a committed `@vercel/ncc` artifact) tags a fresh bundle instead of a stale one. Repos without a `bundle` recipe (e.g. a pure-Python consumer) are unaffected — no new config surface, the recipe's presence is the flag.
- **Commit messages are validated in CI** ([#1019](https://github.com/vig-os/devkit/issues/1019))
  - New `commit-checks` job (devkit and scaffolded repos) runs `validate-commit-range` over every commit a pull request adds, plus the **pull request title** — which becomes the merge commit's subject under `--no-ff`. `validate-commit-msg` is a `commit-msg`-stage hook, so `prek run --all-files` never ran it: until now the standard was enforced only by a local hook, and only on a machine whose `core.hooksPath` was intact.
  - Merge commits and bot-authored commits (`…[bot]`) are exempt. Renovate and Dependabot emit `build(pip): …` / `ci(actions): …` with no `Refs:` line, so without the exemption the new gate would fail every dependency PR. The exemption is keyed on the author — the same message from a human is still rejected.
- **Scaffolded repos can enforce the commit standard** ([#1019](https://github.com/vig-os/devkit/issues/1019))
  - `validate-commit-msg` and `prepare-commit-msg-strip-trailers` now reach the consumer pre-commit config. Scaffolded repos already shipped a `.githooks/commit-msg` shim and a `COMMIT_MESSAGE_STANDARD.md`, but had no `commit-msg`-stage hooks for the shim to run — the documented standard was unenforceable in every consumer repo.
- **Scaffold lint for unshipped references and foreign-ref local actions** ([#1057](https://github.com/vig-os/devkit/issues/1057))
  - A new `tests/test_scaffold_lint.py` pins two structural invariants in `Project Checks`, no new hook. Rule 1 walks the scaffold and fails if a workflow header comment or a shipped `docs/*.md` cross-link points at a repo path the scaffold does not ship (the #1046/#1056 dangling-reference class). Rule 2 parses every scaffold and devkit workflow and fails if a job checks out a ref foreign to its trigger while invoking a local `uses: ./...` action (the #1034 bootstrap-deadlock shape), with the pre-#1034 pattern covered by a constructed regression fixture.

### Changed

- **`perf` is now an approved commit type** ([#1030](https://github.com/vig-os/devkit/issues/1030))
  - `perf` joins the approved commit-type allowlist in `nix/hooks.nix` (both rendered `.pre-commit-config.yaml` files), `DEFAULT_APPROVED_TYPES` (the default CI's `validate-commit-range` uses), and `docs/COMMIT_MESSAGE_STANDARD.md`. It is a standard [Conventional Commits](https://www.conventionalcommits.org/) type and was already used once in history; before this the live `commit-checks` job would reject the next `perf(...)` commit.
- **Commit scopes are free-form** ([#1019](https://github.com/vig-os/devkit/issues/1019))
  - The `validate-commit-msg` hook no longer pins an allowlist of commit scopes. The previous five-scope list (`agent,ci,setup,image,vigutils`) rejected 594 of the 1206 scoped commits in history (~49%), including the scopes used by our own bots, and contradicted `docs/COMMIT_MESSAGE_STANDARD.md`, which defines a scope as free-form "alphanumeric and hyphens only". The commit **type**, the `Refs:` line and the agent blocklist remain enforced; only the scope vocabulary is open.
- **`strip_banner` requires an explicit comment style** ([#1076](https://github.com/vig-os/devkit/issues/1076))
  - The helper in `scripts/transforms.py` defaulted `style` to `"html"`, so a future caller stripping a hash-style file that forgot the kwarg would get the wrong header split (no shebang / YAML doc-start handling) and could corrupt the file. The default is removed — omitting `style` now raises `TypeError` — and all callers pass it explicitly.
- **Friendlier eval error for an invalid `node` module version** ([#1080](https://github.com/vig-os/devkit/issues/1080))
  - The `node` capability module now validates that the `version` option is an integer (`builtins.isInt`) before interpolating it into `pkgs.nodejs_<major>`, so a string, path, derivation or other non-int fails eval with the module-scoped message `node module: invalid Node version of type '…' (the 'version' option must be an integer major, e.g. 22)` instead of Nix's generic "cannot coerce to string" (or, for strings, being silently accepted) — consistent with the module's existing throws for unknown option keys and unavailable majors.
- **`prepare-release`'s `open-pr` job runs on a bare checkout** ([#1079](https://github.com/vig-os/devkit/issues/1079))
  - The job's only real work is `gh pr create` (gh is preinstalled on GitHub-hosted runners), yet it stood up the full `setup-env` composite (Nix + `uv sync`) on the release critical path just to reach the `uv run retry` wrapper. It now uses a bare shallow checkout and sources the canonical bash `retry()` helper (`.github/scripts/retry.sh`) instead, keeping the same retry semantics while shaving minutes off every prepare run.

### Fixed

- **Renovate preset's references resolve for consumers** ([#1041](https://github.com/vig-os/devkit/issues/1041))
  - The shared preset's `lockFileMaintenance.description` — which Renovate renders into every consumer's Dependency Dashboard issue — cited the upstream blocker as `renovatebot/renovate#41825`. That is a GitHub *Discussion*, not an issue, so the shorthand resolved to nothing; it now uses the full `https://github.com/renovatebot/renovate/discussions/41825` URL and is described as the open idea thread it is. The trailing `Refs #1041` was likewise a bare reference that GitHub autolinked to the *consumer's* issue 1041, and is now the absolute devkit URL — the same dangling-reference class as [#1062](https://github.com/vig-os/devkit/issues/1062), but rendered rather than in a comment.
- **Remaining scaffolded references resolve to absolute docs** ([#1062](https://github.com/vig-os/devkit/issues/1062))
  - The #1056/#1057 lint was scoped conservatively and left further instances of the #1046 dangling-reference class unreached: the composite actions (`resolve-toolchain`, `setup-devkit-toolchain`), `flake.nix`, the `docs.yml` issue template, `docs/container-ci-quirks.md`, and seven agent skills all pointed at devkit-only docs (`docs/rfcs/ADR-conditional-container-toolchain.md`, `docs/MIGRATION.md`, `docs/NIX.md`, `docs/RELEASE_CYCLE.md`, `docs/templates/{CONTRIBUTE.md.j2,DESIGN.md,RFC.md}`, and repo-root `CLAUDE.md`) the scaffold never ships. All now use absolute `https://github.com/vig-os/devkit/blob/main/...` URLs; the skill and issue-template fixes were made in the `.claude/skills/` and `.github/ISSUE_TEMPLATE/` SSoT and re-synced.
  - The #1057 scaffold lint (`tests/test_scaffold_lint.py`) is extended file-type by file-type to cover composite-action and `flake.nix` comments, `ISSUE_TEMPLATE` body text, shipped-doc prose (inline code spans stripped), and skill Markdown links (resolved against the scaffold tree). The immutable `.devcontainer/CHANGELOG.md` mirror stays out of the walk by construction; the zero-false-positive bar and empty `RULE1_ALLOWLIST` hold.
- **CI runs the lightweight shape-test suites** ([#1061](https://github.com/vig-os/devkit/issues/1061))
  - The `Project Checks` job (`test-project` action, suite `all`) ran an explicit two-item list — `tests/test_utils.py` plus the vig-utils package tests — so every dependency-light shape-test file added since (`test_transforms.py`, `test_workflow_*`, `test_release_tag_prefix.py`, `test_floating_tags.py`, `test_scaffold_downstream_release_doc.py`, `test_workflow_pr_agent_fingerprints.py`) ran only on developer laptops, never in CI. The job now runs all of `tests/` minus an explicit, slow-changing deny-list of the heavy modules that need Nix (`flake*`, `downstream_flake`) or a built image + podman (`image`, `install_script`, `integration`) — each already covered by its own targeted job. New shape-test files are picked up automatically, with no action-file edit required.
- **`test_scaffold_doc_matches_root_sssot` is banner-aware** ([#1060](https://github.com/vig-os/devkit/issues/1060))
  - The DOWNSTREAM_RELEASE.md identity test asserted byte-identity between the root SSoT and the scaffold copy, but #1043's provenance banner stamps three lines onto the managed scaffold copy, so the test has failed since that merge (unnoticed because it never ran in CI — see #1061). The assertion now strips the banner from the scaffold copy with the `Banner` transform's own helper (`strip_banner` in `scripts/transforms.py`) before comparing, so it still guards real content drift without re-encoding the banner shape.
- **`justfile.local` is now preserved on upgrade** ([#1054](https://github.com/vig-os/devkit/issues/1054))
  - The scaffolded `justfile.local` (personal, gitignored recipes) shipped a header claiming it was preserved during upgrades, but it was absent from `PRESERVE_FILES` — so a re-scaffold silently overwrote personal recipes (same silent-clobber class as #878/#913). It is now in `PRESERVE_FILES`, receives the **preserved** banner variant, and its hand-written header no longer restates the provenance claim the banner owns.
- **Node `justfile.project` seed carries the preserved banner** ([#1055](https://github.com/vig-os/devkit/issues/1055))
  - The npm recipe seed (`assets/justfile.d/node.justfile.project`) lives outside `assets/workspace/`, so the #1036 banner pass never touched it and a Node consumer's first-scaffold `justfile.project` lacked the preserved banner the uv template it replaces already carries. The banner pass now stamps seed inputs too, via an explicit map that derives each seed's variant from the `PRESERVE_FILES` target it feeds (no hand-typed banner). The gitignore fragments in `assets/gitignore.d/` need no banner: they append into the managed `.gitignore`, which already opens with one.
- **Scaffolded references resolve to shipped or absolute docs** ([#1056](https://github.com/vig-os/devkit/issues/1056))
  - Two more instances of the #1046 dangling-reference class: the scaffolded `ci.yml` header pointed at `docs/rfcs/ADR-conditional-container-toolchain.md`, and the synced `docs/DOWNSTREAM_RELEASE.md` cross-linked `docs/RELEASE_CYCLE.md`, `docs/CROSS_REPO_RELEASE_GATE.md`, `docs/MIGRATION.md`, and the same ADR — none of which the scaffold ships, so every consumer carried dead pointers. These now use absolute `https://github.com/vig-os/devkit/blob/main/docs/...` URLs (rewritten in the root `DOWNSTREAM_RELEASE.md` SSoT, which resolve from both devkit and a consumer checkout); links that resolve within the scaffold stay relative. Structurally guarded by the #1057 scaffold lint.
- **Scaffold ships `docs/DOWNSTREAM_RELEASE.md`** ([#1046](https://github.com/vig-os/devkit/issues/1046))
  - The scaffolded `promote-release.yml` header points at `docs/DOWNSTREAM_RELEASE.md` — the consumer's primary release-process documentation — but the scaffold never shipped it, leaving every consumer with a dangling reference. The doc is now a manifest-synced managed file (root copy is the SSoT), so the reference resolves inside consumer repos and refreshes on scaffold upgrades.
- **Interim transitive npm vulnerability coverage via weekly lockfile maintenance** ([#1041](https://github.com/vig-os/devkit/issues/1041))
  - The Renovate preset never touched transitive npm dependencies, so vulnerabilities in packages only reachable through a parent (12 of 21 alerts in the `commit-action` pilot, including the only critical) were neither reported nor remediated. The preset now enables `lockFileMaintenance` (weekly, same Monday cadence), which regenerates the lockfile and picks up in-range fixes for indirect dependencies. This is an **interim** mechanism, not a full fix: alert-driven transitive remediation is unimplemented upstream ([renovatebot/renovate#41825](https://github.com/renovatebot/renovate/discussions/41825)) and the former `transitiveRemediation` option was removed from Renovate. devkit's own `renovate.json` drops its now-duplicated `lockFileMaintenance` block and inherits it from the preset.

- **Renovate preset groups npm updates instead of one PR per package** ([#1047](https://github.com/vig-os/devkit/issues/1047))
  - The scaffolded `renovate-default.json` gave `github-actions` and `pep621` a `groupName` but left `npm` ungrouped, so npm consumers got one PR per package — each touching `package-lock.json` and `CHANGELOG.md`, so they conflicted pairwise and were effectively unlandable serially. npm now gets two grouping rules matching the other managers' style: `devDependencies` group across all update types ("npm dev dependencies"), and runtime `dependencies` minor/patch ("npm (minor and patch)") with majors staying as individual PRs. The existing `build(npm)` semantic-commit rule still applies to every npm PR (Renovate merges matching `packageRules` in order).

- **`sync-main-to-dev` no longer deadlocks on new local actions** ([#1034](https://github.com/vig-os/devkit/issues/1034))
  - The `sync` job checked out `ref: dev` and then invoked a local `uses: ./.github/actions/...` composite, which GitHub resolves against the checked-out workspace. When `main` added or renamed a local action absent from `dev`, the job died on its first run — and the only PR that would carry the action onto `dev` was the very sync PR the job could no longer open. Dropping `ref: dev` builds against the triggering `main` SHA, where the action is guaranteed to exist; every downstream step already operates on `origin/main`/`origin/dev` or the API, so behavior is otherwise unchanged.
- **`setup-devkit-toolchain` no longer forces Python/uv env on non-Python consumers** ([#1028](https://github.com/vig-os/devkit/issues/1028))
  - The scaffolded CI toolchain composite applied `UV_PROJECT_ENVIRONMENT`, forwarded `UV_PYTHON_DOWNLOADS_JSON_URL`, and filtered the Nix CPython out of `$GITHUB_PATH` unconditionally. These are now gated on the consumer being Python (a `pyproject.toml` at the repo root), so the composite is a no-op for those steps on a Node/TS repo and keeps the Nix python on PATH there.
- **Neutral release/CI step labels** ([#1029](https://github.com/vig-os/devkit/issues/1029))
  - The release sync step is renamed "Sync Python dependencies" -> "Sync dependencies" and the `ci.yml` job comment "Pytest" -> "Run tests"; both run language-neutral `just` recipes, so the Python-shaped labels were misleading on a Node/TS consumer.
- **Language-aware scaffold `.gitignore`** ([#1024](https://github.com/vig-os/devkit/issues/1024))
  - `init-workspace.sh` now detects the consumer's language from marker files
    (`pyproject.toml` → Python, `package.json` → Node, `Cargo.toml` → Rust) and
    assembles the managed `.gitignore` as a language-neutral base plus the
    matching per-language fragment on every (re)scaffold, so the correct ignore
    set is upgrade-persistent.
  - Node consumers now ignore `node_modules/`, `*.tsbuildinfo`, `coverage/` and
    `.nyc_output/`, and no longer get a blanket `dist/` ignore (a JS Action
    commits its bundled `dist/index.js`). Python consumers keep their existing
    ignore set.
- **Language-aware scaffold CodeQL matrix** ([#1025](https://github.com/vig-os/devkit/issues/1025))
  - `init-workspace.sh` now rewrites the managed `codeql.yml` language matrix
    from the same language detection (#1024): Python → `python`, Node →
    `javascript-typescript`, Rust omits its leg (no first-class CodeQL Rust
    analyzer); `actions` is always analyzed. This fixes the hardcoded
    `['python', 'actions']` matrix failing the `python` leg on repos with no
    Python.
  - The scaffolded `codeql.yml` and an install-time note now document that this
    advanced config conflicts with GitHub's default code-scanning setup (which
    must be disabled). The installer never changes the code-scanning API setting.
- **`prepare-changelog finalize` names the heading on a tag-prefix mismatch** ([#1073](https://github.com/vig-os/devkit/issues/1073))
  - Re-running `finalize` on a reused release branch with a different `--tag-prefix` than the first run raised the generic "Version section not found" ValueError. It now detects the already-finalized heading, names it and the expected prefix in the error, and states that the tag prefix must be stable across re-runs; the docstring records the invariant (re-run idempotency holds only for an unchanged prefix).
- **`prepare-release` rolls back on workflow cancellation** ([#1078](https://github.com/vig-os/devkit/issues/1078))
  - The `rollback` job's guard only matched `needs.<job>.result == 'failure'` for the `prepare`, `extension` and `open-pr` phases, so cancelling a run after the freeze commit landed skipped the rollback and stranded the partial `release/X.Y.Z` branch plus the freeze commit on `dev`. Each phase guard now also matches `result == 'cancelled'` (the job already used `always()`, which keeps it eligible to run after a cancellation), in both the devkit workflow and the scaffolded consumer copy.

### Security

- **Accept the gawk 5.4.0 CERT-PL CVE batch (CVE-2026-40467/-40468/-40469/-40553) in the vulnix register pending the nixpkgs bump to 5.4.1** ([#1071](https://github.com/vig-os/devkit/issues/1071))
  - The 1.2.0-rc1 publish failed at the blocking vulnix gate on four gawk 5.4.0 findings disclosed by CERT-PL on 2026-07-13: two CVSS 9.1 integer overflows in `builtin.c` (CVE-2026-40468; CVE-2026-40469, 32-bit builds only — this image is 64-bit), a 7.5 use-after-free in `io.c` `do_getline_redir()` (CVE-2026-40467), and a 7.5 stack buffer overflow in the opt-in `readdir` extension (CVE-2026-40553). gawk is a stdenv closure member that only processes developer/CI-chosen awk programs and inputs — no untrusted-input path in the single-user dev model — so this is a time-boxed risk acceptance, not a dismissal.
  - Fixed upstream in gawk 5.4.1; the nixpkgs bump ([NixOS/nixpkgs#540158](https://github.com/NixOS/nixpkgs/pull/540158)) merged to `staging` on 2026-07-12 (stdenv mass-rebuild) and has not reached the pinned `nixos-26.05` (nor `release-26.05`, `staging-26.05`, `master`, or `nixpkgs-unstable` — all still 5.4.0). Added a short-dated `.vulnixignore` exception (expires 2026-07-28) to unblock the gate; the block is dropped and the pin advanced once 5.4.1 lands in `nixos-26.05`.
- **PR body guarded against AI agent fingerprints** ([#1052](https://github.com/vig-os/devkit/issues/1052))
  - The `commit-checks` job (both ci.yml copies) now runs `check-pr-agent-fingerprints`, wiring a previously dead entry point into CI. After [#1026](https://github.com/vig-os/devkit/issues/1026) the job already validated the PR **title** via `validate-commit-range --title`; this closes the remaining gap by greping the PR **body** against `.github/agent-blocklist.toml` ([#163](https://github.com/vig-os/devkit/issues/163)). The body is attacker-controlled text visible in the UI and notifications even though it never enters git history, so title and body reach the guard via `env:` (`PR_TITLE`/`PR_BODY`), never interpolated into the shell command.
- **Scaffolded repos reject AI-authored commits** ([#1031](https://github.com/vig-os/devkit/issues/1031))
  - `check-agent-identity` now reaches the consumer pre-commit config. It is the only hook of the agent-identity pipeline ([#163](https://github.com/vig-os/devkit/issues/163)) that guards the commit **author/committer** — the one that catches `git commit --author="Claude <...>"`. After [#1026](https://github.com/vig-os/devkit/issues/1026) scaffolded repos rejected an AI-attributed commit *message* while accepting an AI-authored *commit*; the `COMMIT_MESSAGE_STANDARD.md` they ship promised the opposite. It runs at the pre-commit stage, so `prek run --all-files` enforces it in the scaffold's lint job too.

## [1.1.0](https://github.com/vig-os/devkit/releases/tag/1.1.0) - 2026-07-13

### Added

- **`actionlint` GitHub Actions workflow linter adopted** ([#995](https://github.com/vig-os/devkit/issues/995))
  - `actionlint` joins the vigOS toolchain (dev-shell, image, and `vigos.packages` home module), so it is available in every consumer environment.
  - The devkit lints its own `.github/workflows/` through a pre-commit hook, and its bats suite runs `actionlint` over the per-mode scaffold output (devcontainer, direnv, bare, both) plus the smoke-test template — a semantically broken rendered workflow now fails in the devkit instead of silently in a consumer repo.
- **Opt-in `--prune-devcontainer` for container → direnv/bare migrations** ([#990](https://github.com/vig-os/devkit/issues/990))
  - Switching a container repo to `direnv`/`bare` keeps a populated pre-existing
    `.devcontainer/` by default (non-destructive, [#738](https://github.com/vig-os/devkit/issues/738)).
    On a real migration that strands the stale container next to the new flake,
    so `install.sh` / `init-workspace.sh` now accept `--prune-devcontainer` to
    remove it. The flag is rejected in `devcontainer`/`both` modes; `--preview`
    lists the `.devcontainer/` under `DELETED` when it is set; and interactive
    runs prompt once (`Prune existing .devcontainer/? (y/N)`, default No) when a
    populated pre-existing `.devcontainer/` is detected in a container-less mode.
    `docs/MIGRATION.md` documents the preview-then-apply cleanup runbook.
- **Mode-aware toolchain composite actions** ([#994](https://github.com/vig-os/devkit/issues/994))
  - New scaffolded `resolve-toolchain` composite action (evolves
    `resolve-image`): reads `.vig-os` and emits `mode`, `image`, and `image-tag`.
    Container-ish modes (`devcontainer`/`both`) get the `ghcr.io/vig-os/devcontainer`
    image and keep the `docker manifest inspect` accessibility probe; the host
    modes (`direnv`/`bare`) get an explicit empty `image` so the downstream job
    runs on the host runner (Option A, `docs/rfcs/ADR-conditional-container-toolchain.md`).
  - New scaffolded `setup-devkit-toolchain` composite action: the single
    step-level toolchain preamble for every mode. Branches on `DEVKIT_MODE` —
    in-container jobs export the image-relative env (`UV_PROJECT_ENVIRONMENT`,
    `PREK_HOME`) + `safe.directory` fix; `direnv` provisions the repo flake
    dev-shell via Nix + Cachix; `bare` installs the pinned toolchain (`just`,
    `prek`, `vig-utils`) with `uv`. Both host modes install a self-contained
    `retry` shim. Preserves the per-mode `prek` version-skew guards (#854).
- **`vig-utils` console scripts available in the dev-shell** ([#993](https://github.com/vig-os/devkit/issues/993))
  - `prepare-changelog`, `renovate-changelog-pr`, and the other
    `packages/vig-utils` console scripts are now on the toolchain SSoT
    (`nix/devtools.nix`), so every `nix develop` shell — the devkit's own and any
    consumer `mkProjectShell` (direnv mode) — exposes them on PATH, matching the
    image. This unblocks mode-aware release workflows for the container-less
    modes.
  - Bare mode (no flake) gets a documented, version-pinned host-native install
    path: `uv tool install "vig-utils @ git+https://github.com/vig-os/devkit@<DEVKIT_VERSION>#subdirectory=packages/vig-utils"`
    (see `docs/MIGRATION.md`).

### Changed

- **Single mode-aware `ci.yml` replaces the per-mode overlays** ([#991](https://github.com/vig-os/devkit/issues/991))
  - The container-based `ci.yml` and the separate `direnv`/`bare` overlay
    variants collapse into one managed workflow. A leading `resolve-toolchain`
    job resolves `DEVKIT_MODE` + image from `.vig-os`; every job runs
    `container: image: ${{ needs.resolve-toolchain.outputs.image }}` (empty ⇒
    host runner, per the Option A ADR) and calls the `setup-devkit-toolchain`
    composite to provision its toolchain, so `just sync|precommit|test` runs
    identically in every mode. The `assets/workspace-direnv/` and
    `assets/workspace-bare/` overlay trees and their `init-workspace.sh`
    deployment blocks are removed.
- **Mode-aware release & automation workflows** ([#991](https://github.com/vig-os/devkit/issues/991))
  - The scaffolded release/automation set (`release.yml` + reusable
    `release-core.yml` / `release-publish.yml`, `prepare-release.yml`,
    `promote-release.yml`, `sync-main-to-dev.yml`, `renovate-changelog-build.yml`,
    `sync-issues.yml`) is converted off the container-only `resolve-image` job
    onto the mode-aware pattern: a leading `resolve-toolchain` job (used inline in
    `prepare-release.yml`'s host `validate` job) selects the image — empty in the
    `direnv`/`bare` modes so jobs run on the runner (ADR Option A) — and every job
    runs the `setup-devkit-toolchain` composite as its toolchain preamble. A
    `direnv`/`bare` consumer no longer needs to delete or disable these workflows.
  - The orchestrator resolves the toolchain **once** and threads it into the
    reusable workflows via new `toolchain_mode` / `toolchain_image` /
    `devkit_version` `workflow_call` inputs; `release-core.yml` /
    `release-publish.yml` no longer run their own resolve jobs. Release
    choreography (step logic, ordering, inputs/outputs, rollback semantics) is
    unchanged.
- **Renovate: update `cachix/install-nix-action` from `v31.10.6` to `v31.10.7`** ([#984](https://github.com/vig-os/devkit/pull/984))
- **`actionlint` shellcheck integration re-enabled; workflow `run:` blocks hardened** ([#1003](https://github.com/vig-os/devkit/issues/1003))
  - The bundled `shellcheck` pass that #995 deferred is now active in both the
    devkit's own `actionlint` pre-commit hook and the bats fixtures that lint the
    per-mode scaffold output. The scaffolded template workflows shipped to
    consumers had their `run:` blocks hardened to pass it — quoting redirect
    targets and shell variables, grouping consecutive `>> "$GITHUB_OUTPUT"`
    writes, and quoting pattern expansions — so a consumer's rendered workflows
    now lint clean under `actionlint`'s shellcheck. A handful of intentional
    patterns (literal Markdown backticks, whitelist substring matches, deliberate
    word-splitting) carry justified `# shellcheck disable` directives.

### Fixed

- **`install.sh` next-steps message is mode-aware** ([#1015](https://github.com/vig-os/devkit/issues/1015))
  - A `direnv` deploy printed *"Open in VS Code — it will detect `.devcontainer/`"*,
    pointing at a directory the direnv scaffold never creates (and that
    `--prune-devcontainer` may have just removed). The message now branches over
    every validated mode: `direnv` points at `direnv allow` (with `nix develop` as
    the hook-free fallback), `both` offers each entrypoint, and `bare`/`devcontainer`
    are unchanged.

- **Scaffolded `workflow_call` workflows declare the secrets they inherit** ([#1016](https://github.com/vig-os/devkit/issues/1016))
  - `release-core.yml` and `release-publish.yml` read `GHCR_PULL_TOKEN`,
    `RELEASE_APP_*` and `COMMIT_APP_*` without declaring them in their
    `workflow_call: secrets:` block. A reusable workflow has a *closed* secrets set,
    so `actionlint` correctly reported each one as undefined and every scaffolded
    consumer inherited a dirty lint run. The secrets are now declared (`required:`
    set from real usage), and the bats suite no longer suppresses the diagnostic —
    it asserts that every referenced secret is declared.

- **Dev-shell entry is warning-free** ([#1017](https://github.com/vig-os/devkit/issues/1017))
  - `nix develop` emitted two upstream rename warnings (`nixfmt-rfc-style` →
    `nixfmt`, and home-manager's `programs.neovim.extraLuaConfig` → `initLua`).
    Both are pure aliases: the dev-shell and home-manager activation derivations
    are byte-identical before and after.

- **A scaffolded consumer's `nix develop` is warning-free too** ([#1021](https://github.com/vig-os/devkit/issues/1021))
  - The shared consumer overlay (`vigos.overlays.default`) still read the
    renamed-away `final.system`, so every consumer that applied it and forced a
    fast-mover package saw the `'system' has been renamed to/replaced by
    'stdenv.hostPlatform.system'` warning that [#1017](https://github.com/vig-os/devkit/issues/1017)
    had already cleared from the devkit's own dev-shell. The overlay now reads
    `final.stdenv.hostPlatform.system`; the resolved derivations are unchanged.

- **Scaffolded flake stub references the renamed `github:vig-os/devkit` input** ([#1009](https://github.com/vig-os/devkit/issues/1009))
  - The preserved `assets/workspace/flake.nix` stub (active input and pin-example
    comment) still pointed at `github:vig-os/devcontainer`, which only resolved
    via GitHub's post-rename redirect; new consumers now scaffold the canonical
    `github:vig-os/devkit`. `docs/MIGRATION.md` documents the by-hand update for
    existing `direnv`/`both` consumers, whose stub is never overwritten on upgrade.

- **direnv/bare scaffolds no longer ship container-only artifacts** ([#989](https://github.com/vig-os/devkit/issues/989))
  - `docs/container-ci-quirks.md` (in-image CI notes) is now mode-filtered like
    `.devcontainer/`: excluded from container-less scaffolds, pruned from a
    previously scaffolded tree on upgrade, and reflected truthfully in the
    `--preview` report. The `resolve-image` action and `container:` workflow
    coupling were already retired by the mode-aware toolchain work
    ([#991](https://github.com/vig-os/devkit/issues/991)).
  - The devkit's own `.vig-os` now declares its delivery mode (`direnv`).

- **Pin `sigstore/cosign-installer` to `v4.1.2` so Renovate can resolve its digest** ([#986](https://github.com/vig-os/devkit/issues/986))
  - The previous pin's `# v4` comment named a floating tag that `sigstore/cosign-installer` never published, so Renovate's digest lookup failed on the dependency dashboard

## [1.0.1](https://github.com/vig-os/devkit/releases/tag/1.0.1) - 2026-07-11

### Changed

- **Repository renamed `vig-os/devcontainer` → `vig-os/devkit`** ([#781](https://github.com/vig-os/devkit/issues/781))
  - The source repository is renamed to `devkit`; GitHub redirects the old URLs.
    All source-repo references now point at `vig-os/devkit`: clone/raw/API URLs,
    the documented `install.sh` one-liners, the `devc-upgrade` recipe, the release
    workflow's cosign signing identity (`--certificate-identity-regexp`), and the
    image's OCI `source` label. The **published image is unchanged** —
    `ghcr.io/vig-os/devcontainer` — so existing pins and `podman pull` commands
    keep working with no change; a re-scaffold only refreshes the source URLs.

### Fixed

- **`sync-issues` no longer full-re-syncs on a cache miss** ([#980](https://github.com/vig-os/devkit/issues/980))
  - The scaffolded `sync-issues` workflow keyed its incremental-state cache by
    repository name, so a repository rename (or the routine 7-day cache eviction)
    orphaned the state and made it re-fetch the **entire** issue/PR history from
    epoch — exhausting the GitHub API rate limit before it could save state, so it
    failed every run. On a cache miss it now falls back to a bounded **14-day
    look-back** (safely covering the eviction gap; older items already live in the
    committed archives), then saves state and self-heals to incremental.
    `force-update` still performs a full rebuild.

## [1.0.0](https://github.com/vig-os/devcontainer/releases/tag/1.0.0) - 2026-07-10

### Added

- **Version-pin parsers accept the renamed `DEVKIT_VERSION` key** ([#781](https://github.com/vig-os/devcontainer/issues/781))
  - As the first step of the `devcontainer` → `devkit` rename, every `.vig-os`
    version-pin reader now prefers a `DEVKIT_VERSION` key and falls back to the
    legacy `DEVCONTAINER_VERSION` when it is absent, so un-migrated consumer pins
    keep resolving (soft cutover). When both keys are present, `DEVKIT_VERSION`
    wins regardless of line order. Covers the `resolve-image` composite action
    (root + scaffold), the scaffold `initialize.sh` / `version-check.sh` scripts,
    and the Nix image build.

### Changed

- **Nix flake image attributes renamed to `devkitImage` / `devkitImageEnv`** ([#781](https://github.com/vig-os/devcontainer/issues/781))
  - As part of the `devcontainer` → `devkit` project rename, the Nix flake output
    attributes are renamed (`devcontainerImage` → `devkitImage`,
    `devcontainerImageEnv` → `devkitImageEnv`). The **published image name is
    unchanged** — it remains `ghcr.io/vig-os/devcontainer`: the artifact is a dev
    container, while `devkit` names the project/repository that builds and ships
    it. Consumers need **no image-ref change** and keep pulling the same image.

- **Scaffolded `.vig-os` pins under `DEVKIT_VERSION`** ([#781](https://github.com/vig-os/devcontainer/issues/781))
  - The scaffold/release writeback now emits the renamed `DEVKIT_VERSION` key:
    the template manifest, `init-workspace.sh`, the `release.yml` finalize step,
    the repo-root `.vig-os`, and the scaffolded `devc-upgrade` recipe. A `--force`
    upgrade migrates a legacy `DEVCONTAINER_VERSION` pin to `DEVKIT_VERSION`
    (the `.vig-os` overwrite drops the stale key). Readers still accept the legacy
    key (soft cutover). The docker-compose `.env` interpolation variable is
    unchanged in this slice.

- **Release dispatch targets the renamed `devkit-smoke-test` repo** ([#781](https://github.com/vig-os/devcontainer/issues/781))
  - The cross-repo smoke-test validation repository was renamed
    `devcontainer-smoke-test` → `devkit-smoke-test`. `release.yml` /
    `promote-release.yml` now target the new name for the `repository_dispatch`,
    the scoped app token, and the downstream published-release gate — GitHub's API
    does not reliably redirect `POST …/dispatches` across a rename. The smoke-test
    template mirror (`assets/smoke-test/`) and the release docs are updated to
    match. The source repository name is unchanged in this slice.

- **Documented `install.sh` one-liners follow redirects (`curl -sSfL`)** ([#781](https://github.com/vig-os/devcontainer/issues/781))
  - Pre-rename hardening: every documented `curl … | bash` install/upgrade
    one-liner (README, `install.sh` help text, `MIGRATION.md`, the smoke-test
    template, and the in-container upgrade hint) now passes `-L` so the fetch
    follows HTTP redirects, keeping the bootstrap working across the upcoming
    `devcontainer` → `devkit` repository rename. Repository and image URLs are
    unchanged in this slice.

## [0.5.1](https://github.com/vig-os/devcontainer/releases/tag/0.5.1) - 2026-07-10

### Changed

- **Renovate: update `github-backup` from `==0.63.0` to `==0.64.0`** ([#960](https://github.com/vig-os/devcontainer/pull/960))
- **Renovate dependency update** ([#866](https://github.com/vig-os/devcontainer/pull/866))
  - Update `aquasecurity/trivy` from `v0.71.2` to `v0.72.0`
  - Update `astral-sh/setup-uv` from `v8.3.1` to `v8.3.2`
  - Update `docker/login-action` from `v4.2.0` to `v4.4.0`

- **Renovate: update `github/codeql-action` from `8aad20d` to `99df26d`** ([#862](https://github.com/vig-os/devcontainer/pull/862))

### Fixed

- **Nested scaffold docs dropped by unanchored preserve excludes** ([#953](https://github.com/vig-os/devcontainer/issues/953))
  - `init-workspace.sh` built its rsync preserve excludes as `--exclude=$name`, so bare `PRESERVE_FILES` entries (`README.md`, `CHANGELOG.md`) matched by basename at every depth and silently dropped devkit-authored nested docs (`.devcontainer/README.md`, `.devcontainer/CHANGELOG.md`, `.claude/skills/*/README.md`) on `--force` upgrades — files the `--preview` report still listed as ADDED. The excludes are now root-anchored (`--exclude=/$name`), matching `is_preserved_file`'s exact-path semantics: root docs stay preserved, nested docs ship.

- **Imageless `--no-prompts` defaulted the org to a bogus `vigOS/devc` literal** ([#954](https://github.com/vig-os/devcontainer/issues/954))
  - With no `ORG_NAME` env and no manifest `DEVKIT_ORG`, the org defaulted to the hardcoded `vigOS/devc` — a `/`-bearing value that sed-substituted into `{{ORG_NAME}}` in generated files (e.g. the LICENSE copyright line). The default now derives from the `GITHUB_REPOSITORY` owner segment (already resolved on this path via `DEVKIT_REPO`), falling back to the literal `vigOS` only when no usable owner/repo is present.

- **Broken links, duplicate sections, and name/title mismatches in agent skills** ([#912](https://github.com/vig-os/devcontainer/issues/912))
  - All `../../rules/*.mdc` links in `.claude/skills/` now point to the correct skill files or `CLAUDE.md` (`.claude/rules/` was removed in #626).
  - `../docs/RELEASE_CYCLE.md` links in `pr_create` and `pr_post-merge` corrected to `../../../docs/RELEASE_CYCLE.md`.
  - Duplicate `## Delegation` sections removed from `ci_check`, `worktree_ci-fix`, and `worktree_verify`.
  - `solve-and-pr` skill now launches `/worktree_solve-and-pr` (underscore, matching the real skill name).
  - `worktree_pr` PR title format aligned with `pr_create`: no manual issue number in title.
  - Obsolete `.claude/commands/` wrappers deleted (superseded by skills providing `/X` directly).

### Security

- **Accept the openssh 10.3p1 client use-after-free (CVE-2026-60002) in the vulnix register pending the nixpkgs bump to 10.4p1** ([#963](https://github.com/vig-os/devcontainer/issues/963))
  - The 2026-07-10 nightly security scan went red at the blocking vulnix gate on CVE-2026-60002 (CVSS 7.7 HIGH per MITRE, 9.4 CRITICAL per NVD): a use-after-free in the OpenSSH **client** (`ssh(1)`, not `sshd`) triggered when a malicious/compromised server changes its host key during key re-exchange. `openssh` is in the image closure and the client is reachable, but exploitation requires connecting out to an attacker-controlled SSH server that mutates its host key mid-rekey — bounded by the single-user dev model — so this is a time-boxed risk acceptance, not a dismissal.
  - Fixed upstream in openssh 10.4p1 (2026-07-06), but the bump has not reached the pinned `nixos-26.05` channel (still 10.3p1, as are `release-26.05`, `staging-26.05`, `master`, `nixpkgs-unstable`); it is merged into the 26.05 staging pipeline (nixpkgs [#539452](https://github.com/NixOS/nixpkgs/pull/539452), backport [#539933](https://github.com/NixOS/nixpkgs/pull/539933)). Added a short-dated `.vulnixignore` exception (expires 2026-07-24) to unblock the gate; the block is dropped and the pin advanced once 10.4p1 lands in `nixos-26.05`.

## [0.5.0](https://github.com/vig-os/devcontainer/releases/tag/0.5.0) - 2026-07-09

### Added

- **Opt-in Python starter flake template** ([#930](https://github.com/vig-os/devcontainer/issues/930))
  - `nix flake init -t github:vig-os/devcontainer#python` restores a Python package layout (`pyproject.toml`, `src/`, `tests/`) onto the now language-neutral scaffold ([#929](https://github.com/vig-os/devcontainer/issues/929)). The template uses a concrete `example_pkg` name the user renames — `nix flake init -t` does no placeholder substitution — and ships a minimal pytest dev group (no `science`/`jupyter` extras).

- **Authenticated GHCR pulls for the shipped container CI** ([#920](https://github.com/vig-os/devcontainer/issues/920))
  - The `resolve-image` action now runs an **authenticated** manifest probe: it logs in to `ghcr.io` before the probe when given a token (new optional `registry-token`/`registry-username` inputs) and no longer swallows the probe's stderr, so failures are classified into actionable `::error::` annotations that distinguish an auth/denied failure ("set the `GHCR_PULL_TOKEN` secret / grant `packages: read`") from a genuinely missing tag. The anonymous path is kept for public images.
  - Every shipped container job (`ci.yml`, `prepare-release.yml`, `promote-release.yml`, `release.yml`, `release-core.yml`, `release-publish.yml`, `sync-issues.yml`, `sync-main-to-dev.yml`, `renovate-changelog-build.yml`) gains an opt-in `credentials:` block (`username: github.actor`, `password: ${{ secrets.GHCR_PULL_TOKEN || github.token }}`) and `packages: read`, so a **private** or rate-limited image pulls without per-repo edits.
  - **Public consumers are unaffected:** with `GHCR_PULL_TOKEN` unset the expression falls back to the automatic `github.token` (never an empty password), which performs an authenticated pull of a public image successfully.
  - `docs/container-ci-quirks.md` re-framed from a "public-image limitation" note into first-class authenticated-pull documentation (secret contract, `github.token` fallback, `packages: read` requirement). Split out of the workflow audit ([#854](https://github.com/vig-os/devcontainer/issues/854)) and rides the devkit rename cycle ([#781](https://github.com/vig-os/devcontainer/issues/781)).

- **Nix-direct CI lane for direnv-mode consumers** ([#854](https://github.com/vig-os/devcontainer/issues/854))
  - `direnv` mode now scaffolds a host-native `ci.yml` overlay (`assets/workspace-direnv/`, applied like the bare overlay and keyed off the persisted `DEVKIT_MODE`): no `resolve-image`, no in-container jobs — the runner installs Nix (with the vig-os Cachix substituter, SHA-pinned `install-nix`/`cachix` actions reused from this repo's own lane) and drives the same `just sync|precommit|test` contract inside the flake dev-shell via `nix develop -c`, dropping the container-only `PREK_HOME`/`UV_PROJECT_ENVIRONMENT` env.
  - Documented boundary in `docs/MIGRATION.md` ("direnv-mode CI"): only `ci.yml` is converted for direnv mode; the other shipped workflows (`prepare-release`, `promote-release`, `release*`, `sync-issues`, `renovate-changelog-build`, `sync-main-to-dev`) stay container-based and devcontainer-mode-only until the full workflow audit rides the devkit rename ([#781](https://github.com/vig-os/devcontainer/issues/781)); the container-independent ones (`codeql`, `scorecard`, `renovate-changelog-commit`, `release-extension`) keep working in every mode.

- **Opt-in capability modules for `mkProjectShell`** ([#884](https://github.com/vig-os/devcontainer/issues/884))
  - `modules = [ "native" ]` composes curated capability modules (packages + env vars + shellHook fragments) onto the project dev-shell; contract recorded in `docs/rfcs/ADR-capability-modules.md`.
  - Zero-module shells are byte-identical to the previous builder and the published image stays base-only; `extraPackages` remains the per-repo escape hatch and wins PATH lookup.
  - `native` module ships first (`stdenv.cc`, `cmake`, `gnumake`, `pkg-config`, generic `CC`/`CXX`) — the long-term [#879](https://github.com/vig-os/devcontainer/issues/879) answer; `geant4`/`rust`/`fortran`/`root` stay ask-gated candidates.
  - Per-module flake checks (`checks.<system>.module-<name>`) plus a uv C-extension sdist smoke test (`tests/test_flake_modules.py`).

- **`.vig-os` project manifest and new `bare` delivery mode** ([#885](https://github.com/vig-os/devcontainer/issues/885))
  - `.vig-os` now persists the delivery mode and identity (`DEVKIT_MODE`, `DEVKIT_PROJECT`, `DEVKIT_ORG`, `DEVKIT_REPO`, reserved `DEVKIT_MODULES`) alongside the version pin — flat `KEY=VALUE` format unchanged, existing parsers byte-for-byte unaffected. Precedence flag/env > `.vig-os` > prompt/default, with resolved values written back, so manifest-bearing repos upgrade with `--force` and no mode/identity flags while keeping shape and names.
  - Legacy (version-only) consumers get their mode inferred conservatively from the tree shape on upgrade (wider mode on ambiguity, inference printed and persisted, never reshaping); an explicit `--mode` contradicting the persisted `DEVKIT_MODE` refuses, pointing at `--preview` and the preflight-guard flow.
  - New `bare` mode ships the standards layer only (justfiles, hooks config, `.github/` CI, `.vig-os`), prunes `.devcontainer/`/`flake.nix`/`.envrc` behind the #738/#859 pre-existence guards, and scaffolds a host-native `ci.yml` (no image resolution, no container jobs — `setup-uv` on the runner drives the same `just sync|precommit|test` contract) with `rust-just`/`prek` pinned to the toolchain versions.
  - The template `.vig-os` ships `DEVKIT_MODE` empty and the resolved mode/identity are persisted immediately after the template copy, so an upgrade aborted mid-scaffold can never persist a delivery mode the repo did not choose.

- **Preflight guard and diff preview for scaffold upgrades** ([#886](https://github.com/vig-os/devcontainer/issues/886))
  - `install.sh --force` upgrades now refuse on `main`/`dev`/`release/*`/detached HEAD and on a dirty tree, so every upgrade lands as a reviewable, revertible diff on a dedicated branch; on a protected branch with a clean tree the installer offers to create and switch to `chore/devkit-upgrade-<version>`, and non-git directories get a warn-and-confirm path. A single `--skip-preflight` flag bypasses the guard; `--smoke-test` runs and fresh installs are exempt.
  - New `--preview` mode prints the add/overwrite/preserve/delete file report (including mode-prune deletions such as the retired `.devcontainer/justfile.base`) and exits without changing any files — unlike `--dry-run`, which only prints the container command.

- **Flake-generated pre-commit hooks: one definition, consumer-extensible** ([#883](https://github.com/vig-os/devcontainer/issues/883))
  - `nix/hooks.nix` now defines the pre-commit hook set once; it renders the sandbox-pure `checks.pre-commit` gate, the committed `.pre-commit-config.yaml` + scaffold copy (drift CI-gated by `tests/test_flake_hooks.py` against `nix eval .#lib.hooksPortable` — the hand-synced triangle and the manifest transform chain are retired), and the consumer surface.
  - `mkProjectShell` gains opt-in `hooks` (toggle base hooks, per-hook `excludes`/overrides, fully custom hooks) and `hooksExcludes` (global excludes): entering the shell installs the rendered config as a repo-root symlink without ever touching `core.hooksPath` — the scaffold's `.githooks` entry point stays in charge; a preserved hand-edited YAML ([#878](https://github.com/vig-os/devcontainer/issues/878)) is never overwritten, and the zero-hooks dev-shell stays byte-identical.
  - Consumer contract and migration steps in `docs/MIGRATION.md`; the `.vig-os` manifest raw-YAML opt-out flag is tracked in [#885](https://github.com/vig-os/devcontainer/issues/885).

### Changed

- **Release-candidate dispatch gates on CI only** ([#902](https://github.com/vig-os/devcontainer/issues/902))
  - `release.yml` no longer requires the release PR to be marked ready-for-review and approved before publishing a candidate — candidate dispatch now gates on CI status only, so RCs are freely dispatchable during verification while the PR stays a draft.
  - The draft + approval gate now applies only to the **final** release (the step that burns the immutable `X.Y.Z` tag); `promote-release.yml`'s merge job still re-enforces approval before merging to `main`, so `main` and `:latest` remain fully protected.
  - Release docs, `justfile`, and `CONTRIBUTE.md` reordered accordingly: publish candidates to verify first, then mark ready and get approval before `finalize-release`.

- **Copied scaffold is language-neutral** ([#929](https://github.com/vig-os/devcontainer/issues/929))
  - The scaffold no longer assumes a Python package: `just lint/format/test/test-cov` are guarded on `pyproject.toml` and no-op (exit 0) when it is absent, mirroring the existing `sync` guard, so a non-Python repo's `just sync|precommit|test` CI contract stays green out of the box.
  - `init-workspace.sh` drops the `src/template_project` → `src/<name>` rename and test-import rewrite; `pyproject.toml` stays in the preserved set, so a consumer that brings its own is never clobbered.

### Removed

- **`pre-commit` compat shim removed from the image** ([#897](https://github.com/vig-os/devcontainer/issues/897))
  - The one-release-cycle `pre-commit → prek` shim shipped in 0.4.x ([#881](https://github.com/vig-os/devcontainer/issues/881)) is gone; `pre-commit` invocations now fail with exit 127.
  - Consumers had the 0.4.x cycle to rename invocations; the upgrade-time scan still warns with `file:line` on preserved surfaces — see `docs/MIGRATION.md` for the rename checklist (justfile recipes, repo-owned `.githooks/`, CI configs → `prek`).

- **Python package starter dropped from the scaffold** ([#929](https://github.com/vig-os/devcontainer/issues/929))
  - `pyproject.toml`, `src/template_project/`, and `tests/` are no longer shipped in `assets/workspace/`; a fresh scaffold is language-neutral. Restore a Python layout on demand with the opt-in `nix flake init -t github:vig-os/devcontainer#python` template ([#930](https://github.com/vig-os/devcontainer/issues/930)).

### Fixed

- **Upgrade preview report follows template symlinks** ([#949](https://github.com/vig-os/devcontainer/issues/949))
  - On the Nix image the baked template is a tree of symlinks into the nix store, so the `--preview`/`--force` classifier's `find … -type f` matched zero files and the OVERWRITTEN/ADDED report was always empty even though the real copy (`rsync -avL`) still overwrote them. The classifier now uses `find -L` to follow symlinks and match the copy semantics.

- **Upgrade preview no longer over-reports the baked `.venv` tree** ([#951](https://github.com/vig-os/devcontainer/issues/951))
  - Follow-up to the [#949](https://github.com/vig-os/devcontainer/issues/949) preview fix: `find -L` also descended the baked `.venv` symlink tree, so the ADDED section listed phantom `.venv/…/site-packages/*` files the real upgrade never writes. The report `find` now mirrors the static excludes the rsync copy applies (`.venv`, `docs/issues/`, `docs/pull-requests/`), so ADDED matches what the upgrade actually does.

- **Autochangelog now records grouped Renovate PRs** ([#936](https://github.com/vig-os/devcontainer/issues/936))
  - `renovate-changelog-pr` parsed the update table only when the change cell used an ASCII `->` arrow, but Renovate renders it with the Unicode arrow `→` (U+2192). Every real Renovate PR body therefore parsed to nothing; a changelog entry only appeared when the PR *title* happened to match (digest bumps, single `update X to Y`), so grouped dependency PRs were silently skipped. The change-cell parser now accepts both arrows.

- **Imageless upgrades stamp the real built tag** ([#921](https://github.com/vig-os/devcontainer/issues/921))
  - The image now bakes an authoritative built-tag record (`/root/assets/VERSION`) distinct from the template `.vig-os` pin: the release `build-image` action runs `nix build --impure` with `VIG_OS_VERSION` set to the true publish tag (RCs included), which the flake reads via `builtins.getEnv`. A plain, pure `nix build` reads `""` and falls back to the checked-in repo pin, so ordinary builds stay bit-reproducible.
  - `init-workspace.sh` reads that record when no `VIG_OS_VERSION` is forwarded, so a bare `podman run … init-workspace.sh` upgrade (no `install.sh`) now pins `.vig-os` to the image's real tag instead of the stale baked template pin ([#916](https://github.com/vig-os/devcontainer/issues/916)); an explicit `VIG_OS_VERSION` still wins, and an absent record leaves the pin untouched.

- **Template `sync` recipe no longer forces `--all-extras`** ([#892](https://github.com/vig-os/devcontainer/issues/892))
  - The shipped `justfile.project` `sync` recipe used `uv sync --all-extras --all-groups`, which forced every optional extra to install. Repos that quarantine platform-limited dependencies (e.g. cp312/cp313-only wheels) in extras got a hard `just sync` failure on the cp314 image.
  - The recipe is now parameterized (`sync *args="--all-groups"`) and defaults to `--all-groups`: dev groups stay synced while extras become opt-in via `just sync --all-extras`. The `update` recipe (which calls `just sync`) uses the new default unchanged.

- **Version-skew hardening for the shipped CI glue** ([#854](https://github.com/vig-os/devcontainer/issues/854))
  - **CI-wired skew guard:** the shipped container `ci.yml` and the new direnv `ci.yml` lint jobs now fail fast with an actionable `::error::` if the toolchain does not provide `prek`, turning an opaque `just precommit` exit 127 (old scaffold vs new image, or an image too old to ship the prek hook runner) into a one-line diagnosis.
  - **`prepare-release.yml` resolver unified:** the scaffold's forked inline-awk image resolver with a silent `latest` fallback is replaced by the shared `resolve-image` action, which hard-fails on a missing/unreadable `DEVCONTAINER_VERSION` pin.
  - **`devc-upgrade` honors the pin:** the recipe read `install.sh` from `main` regardless of the consumer's pin; it now reads `DEVCONTAINER_VERSION` from `.vig-os` and upgrades to that generation (script ref + `--version`), keeping `main`/`latest` only for unpinned repos.
  - **pipefail in every mode:** `set shell := ["bash", "-euo", "pipefail", "-c"]` moved from the devc-only `justfile.devc` to the root `justfile` (the SSoT), so direnv/bare recipes get pipefail too.
  - **`init-precommit.sh` derives its root** from the script location instead of a hard-coded `/workspace/{{SHORT_NAME}}`.
  - **Stale doc fixed:** `docs/container-ci-quirks.md` no longer describes a removed `uv run bandit` `pre-commit` hook; the private-image (unauthenticated `resolve-image` probe + missing `credentials:`) limitation is documented, with the first-class fix tracked in [#920](https://github.com/vig-os/devcontainer/issues/920).

### Security

- **Accept the curl 8.20.0 advisory batch in the vulnix register pending a patched upstream release** ([#941](https://github.com/vig-os/devcontainer/issues/941))
  - The 2026-06-24 curl disclosure added 17 HIGH/CRITICAL CVEs against curl 8.20.0 to the vulnix feed (four CVSS 9.8 — an HTTP/2 stream-dependency-tree UAF, a cross-origin Digest auth-state leak, a SASL double-free, and a stale proxy-password leak — plus a CVSS 9.1 batch and further HIGHs); they surfaced 2026-07-08 and blocked the 0.5.0-rc1 publish at the release vulnix gate. curl is reachable in the image (https/git-over-https, flake fetches, the docker→podman shim), so this is a time-boxed risk acceptance, not a dismissal.
  - No fixed curl exists to advance to: 8.20.0 is the newest release upstream and in both `nixos-26.05` and `nixpkgs-unstable`, so the "advance the rev" lever has nowhere to land. Added a short-dated `.vulnixignore` exception (expires 2026-07-22) to unblock the gate; the block is dropped and the pin advanced once Renovate's `nix` manager surfaces a patched curl.

## [0.4.1](https://github.com/vig-os/devcontainer/releases/tag/0.4.1) - 2026-07-08

### Added

- **ADR: terminal home environment as devkit home-manager modules** ([#815](https://github.com/vig-os/devcontainer/issues/815))
  - Accepted `docs/rfcs/ADR-home-environment-modules.md`: parameterized `vigos.*` home-manager modules as a second product of this repo (epic [#814](https://github.com/vig-os/devcontainer/issues/814)).

- **Home-manager module release/versioning policy** ([#816](https://github.com/vig-os/devcontainer/issues/816))
  - `docs/NIX.md`: modules ride the existing release train (consumers pin tags), `mkRenamedOptionModule` deprecation shims, dogfood-canary exception, and the `#### Modules` changelog sub-heading convention.
  - Workspace scaffold `vigos.url` float is now documented as deliberate, with the pin recipe.

- **Scheduled nixpkgs-unstable lock bump** ([#817](https://github.com/vig-os/devcontainer/issues/817))
  - Weekly workflow refreshing the fast-movers pin (uv, gh, claude-code) via a chore PR to dev, gated by full CI.

- **vigos.* home module set + homeConfigurations matrix** ([#818](https://github.com/vig-os/devcontainer/issues/818), [#819](https://github.com/vig-os/devcontainer/issues/819))
  - `homeManagerModules.{default,packages,shell,multiplexer,cli,direnv,git}` exported as path modules (+ `homeModules` alias); `home-manager` flake input (release-26.05, nixpkgs follows); `ci-{minimal,full}` homeConfigurations across 4 systems built as Tier-0 `hm-*` checks (x86_64-darwin eval-only).

- **Home Matrix CI workflow** ([#820](https://github.com/vig-os/devcontainer/issues/820))
  - Builds the ci homeConfigurations on aarch64-darwin (macos-latest) and aarch64-linux and pushes closures to Cachix; separate non-required workflow (fail-soft by status).

- **vigos.shell module** ([#821](https://github.com/vig-os/devcontainer/issues/821))
  - Bash + zsh, starship, atuin, zoxide under one enable flag; opt-in secretsEnv hook exporting ~/.config/vigos/secrets/<NAME> per the ADR credentials interface.

- **vigos.multiplexer, vigos.cli, vigos.direnv modules** ([#821](https://github.com/vig-os/devcontainer/issues/821))
  - tmux org defaults (vi keys, sane scrollback), modern-unix config (bat/eza/fzf/ripgrep/fd — configuration only, packages stay in vigos.packages), direnv + nix-direnv.

- **vigos.git module** ([#821](https://github.com/vig-os/devcontainer/issues/821))
  - git + delta, gh (ssh protocol), lazygit; identity and per-user-x-host SSH signing are null-default options — nothing is written unless set, so fresh hosts never fail their first commit.

- **templates.personal + homeConfigurations.demo** ([#827](https://github.com/vig-os/devcontainer/issues/827))
  - `nix flake init -t github:vig-os/devcontainer#personal` scaffolds a personal home-manager flake on the vigos.* modules; `demo` is the full-profile reference configuration.

- **Home environment docs** ([#825](https://github.com/vig-os/devcontainer/issues/825), [#826](https://github.com/vig-os/devcontainer/issues/826))
  - docs/home/: bootstrap guide (installer, macOS trusted-users trap, first activation), override cookbook, rollback table, best-effort Intel meaning, credential-hygiene runbook.

- **CLAUDE.md hierarchy templates** ([#828](https://github.com/vig-os/devcontainer/issues/828))
  - docs/home/claude-md/: user-global, workspace-root, and workspace layer templates + the directory-layout convention that makes the cascade work. Guidelines, not enforcement.

- **vigos.claude module + container secrets path** ([#823](https://github.com/vig-os/devcontainer/issues/823), absorbs [#546](https://github.com/vig-os/devcontainer/issues/546))
  - ~/.claude policy per the ADR: settings.json seeded copy-if-absent (org seed pre-authorizes nothing, includeCoAuthoredBy=false), managed vigos.md fragment (checksum-overwrite + .bak), @vigos.md import line seeded into the user-owned CLAUDE.md, DISABLE_AUTOUPDATER via sessionVariables, optional workspace-CLAUDE.md management (empty by default).
  - Devcontainer scaffold mounts ~/.config/vigos/secrets read-only and exports the files as env vars at shell startup — the slim token path replacing setup-claude.sh forwarding.

- **vigos.sesh, vigos.ghdash, vigos.editor modules** ([#824](https://github.com/vig-os/devcontainer/issues/824))
  - sesh project sessions with a parameterized standard tmux layout (sessions + layout.windows options, no hardcoded paths), gh-dash with scoped lean sections via repoFilters, neovim with the claudecode.nvim bridge (plain programs.neovim, no nixvim input).

### Changed

- **Renovate: update `numpy` to `v2.5.1`** ([#865](https://github.com/vig-os/devcontainer/pull/865))

- **MIGRATION.md: formalized the native-build contract** ([#882](https://github.com/vig-os/devcontainer/issues/882))
  - Tiered policy for native Python builds (wheel-only / toolchain from the project flake via `mkProjectShell.extraPackages` / in-container `nix develop -c` middle path), a worked Geant4/ROOT example, and the explicit non-goal of shipping a C/C++ toolchain in the base image. Cross-links [#879](https://github.com/vig-os/devcontainer/issues/879) and [#854](https://github.com/vig-os/devcontainer/issues/854).

#### Modules

- **homeManagerModules.default is now the umbrella** importing every `vigos.*` module, each disabled by default ([#818](https://github.com/vig-os/devcontainer/issues/818)); existing imports keep working unchanged.

### Deprecated

#### Modules

- **`programs.vigos-devtools.enable`** → `vigos.packages.enable` ([#818](https://github.com/vig-os/devcontainer/issues/818)); a `mkRenamedOptionModule` shim keeps the old option working for one release (docs/NIX.md policy).

### Removed

- **Documented Debian fallback retired** ([#642](https://github.com/vig-os/devcontainer/issues/642))
  - The build has been Nix-only since 0.4.0; docs and workflow comments no longer present the Debian image as a rollback path. Pinning the frozen 0.3.9 release remains possible but unsupported.

### Fixed

- **Preserve a customized `.typos.toml` on upgrade** ([#913](https://github.com/vig-os/devcontainer/issues/913))
  - `.typos.toml` joins the preserved-file set so a consumer's spell-check exceptions survive a `--force` upgrade; the upgrade prints the template diff (like `.pre-commit-config.yaml`, [#878](https://github.com/vig-os/devcontainer/issues/878)). Previously the generic template overwrote it and the `typos` hook then "corrected" real content.
  - A consumer carrying the legacy `_typos.toml` no longer also receives the template `.typos.toml`, avoiding two active typos configs.

- **Render preserved-file diff previews with `git diff`** ([#916](https://github.com/vig-os/devcontainer/issues/916))
  - The preserved-file upgrade preview called `diff`, which the image does not ship, printing `command not found` into an empty box; it now uses `git diff --no-index`.

- **Scan preserved CI workflows for the retired `pre-commit` binary** ([#916](https://github.com/vig-os/devcontainer/issues/916))
  - The upgrade reference scan ([#881](https://github.com/vig-os/devcontainer/issues/881)) now also covers preserved `.github/workflows/*.yml`, flagging real `pre-commit` invocations with `file:line` while ignoring comments and step `name:` descriptions.

- **Resolve the GitHub origin before scaffolding the workspace** ([#916](https://github.com/vig-os/devcontainer/issues/916))
  - Under `--no-prompts`, a missing or underivable origin now aborts before any files are copied, instead of leaving a half-scaffolded workspace mid-run.

- **Namespace scaffold `justfile.gh` git helpers to prevent consumer recipe collisions** ([#915](https://github.com/vig-os/devcontainer/issues/915))
  - Renamed the shipped git-helper recipes `log` → `gh-log` and `branch` → `gh-branch` (matching the `gh-issues` convention). A consumer whose preserved `justfile.project` defined its own `log`/`branch` recipes previously hit a hard `just` parse failure (`recipe log … is redefined`) after upgrade, making `just` unusable and silently disabling the [#877](https://github.com/vig-os/devcontainer/issues/877) base-recipe repair.
  - **Migration:** consumers who scripted against the shipped `just log` / `just branch` recipes must switch to `just gh-log` / `just gh-branch`; consumers who defined their own `log`/`branch` now keep them without collision.

- **Renovate changelog template no longer leaks the upstream `assets/workspace` mirror** ([#914](https://github.com/vig-os/devcontainer/issues/914))
  - The synced consumer `renovate-changelog-build.yml`/`-commit.yml` copied the `assets/workspace/.devcontainer/CHANGELOG.md` mirror plumbing verbatim; consumers have no such tree, so the steps hard-failed under `set -euo pipefail` on every Renovate changelog run. Manifest transforms now strip the mirror copies, leaving the template touching only the consumer's own `CHANGELOG.md`.

- **Scaffold upgrade strands base recipes in a preserved `justfile.project`** ([#877](https://github.com/vig-os/devcontainer/issues/877))
  - 0.4.0 moved `lint`/`format`/`precommit`/`test`/`test-cov`/`sync`/`update` into `justfile.project`, which is preserved on upgrade — 0.3.x consumers never received them and the shipped `ci.yml` failed with `justfile does not contain recipe 'sync'`. `init-workspace --force` now appends the missing base recipes from the template into the preserved file (customized recipes always win; idempotent).
  - The retired `.devcontainer/justfile.base` is removed on upgrade where the scaffold manages `.devcontainer/` (never in `direnv` mode, [#738](https://github.com/vig-os/devcontainer/issues/738)), and the installer warns if the root `justfile` lacks the scaffold `import?` block.

- **Renovate changelog artifact drops the workspace mirror; `metadata.env` breaks on parenthesized branches** ([#874](https://github.com/vig-os/devcontainer/issues/874))
  - `upload-artifact` silently excluded the mirror under the hidden `.devcontainer` directory, so the bot commit updated only the root `CHANGELOG.md` and tripped the `sync-manifest` gate; now uploaded with `include-hidden-files: true`.
  - `metadata.env` values are `%q`-quoted so grouped Renovate branch names (e.g. `renovate/python-(minor-and-patch)`) survive being `source`d by the commit workflow.

- **Renovate changelog entries land as plain `### Changed` bullets, not under `#### Modules`** ([#867](https://github.com/vig-os/devcontainer/issues/867))
  - `renovate-changelog-pr` appended entries at the bottom of the `### Changed` block, so with the `#### Modules` sub-heading convention ([#816](https://github.com/vig-os/devcontainer/issues/816)) a dependency bump was filed beneath `#### Modules` and read as a module change. Entries now insert at the top of `### Changed`, above any `####` sub-heading, with Keep-a-Changelog spacing preserved.

- **Image Python advertised the phantom Nix build toolchain (`gcc`/`g++`) in sysconfig** ([#879](https://github.com/vig-os/devcontainer/issues/879))
  - The baked CPython recorded its nixpkgs build compilers in `sysconfig` (`CC`/`CXX`/`LINKCC`/`LDSHARED`/`BLDSHARED`/`LDCXXSHARED`), but the image ships no compiler — PEP 517 backends inherited the phantom names verbatim: scikit-build-core exports `CC`/`CXX`, so CMake hard-failed on the missing `g++` instead of discovering the project-flake toolchain on `PATH`, and setuptools invoked the literal `gcc`.
  - The image build now sanitizes the baked `_sysconfigdata*.py` / `_sysconfig_vars*.json` / config `Makefile` first tokens to the generic POSIX `cc`/`c++`, restoring `PATH` compiler discovery. Implemented as a shadow copy in the final image layer — no CPython rebuild, dev-shell toolchain untouched, and the no-compiler-baked consumer contract stands (documented via [#882](https://github.com/vig-os/devcontainer/issues/882)).

- **Scaffold upgrade replaces `.pre-commit-config.yaml`, silently clobbering repo-specific hook config** ([#878](https://github.com/vig-os/devcontainer/issues/878))
  - The upgrade overwrote the consumer's `.pre-commit-config.yaml` wholesale, dropping the repo-specific global `exclude:` block and per-hook `exclude:` keys — the hook suite then rewrote data files it must never touch and false-flagged PEM marker literals. The file is now preserved on upgrade (like `justfile.project`, [#877](https://github.com/vig-os/devcontainer/issues/877)).
  - Because template hook-stack evolution no longer arrives automatically, `init-workspace --force` prints a diff of the preserved file against the incoming template so consumers can fold changes in deliberately, and warns (non-fatally) when the preserved config does not parse under `prek validate-config` — a config the runner cannot load breaks every commit in the new image.

- **`pre-commit` binary dropped without a compat path — preserved consumer recipes and `.githooks` calling it break** ([#881](https://github.com/vig-os/devcontainer/issues/881))
  - The 0.4.0 image retired the Python `pre-commit` for `prek` ([#778](https://github.com/vig-os/devcontainer/issues/778)), but files preserved on upgrade still invoke it and exit 127 (field-validated on a 0.3.5 → 0.4.0 consumer: the preserved `justfile.project` `precommit` recipe and repo-managed `.githooks` scripts broke every commit). The image now ships a **deprecated one-cycle `pre-commit → prek` shim** (stderr notice, removed in 0.5) so consumer hook scripts keep working while they migrate.
  - `init-workspace --force` scans the post-scaffold `justfile.project`, `.githooks/` scripts and `.pre-commit-config.yaml` for invocation-shaped `pre-commit` references and warns (non-fatally) with `file:line`, pointing at the MIGRATION.md rename checklist — which now also covers the NixOS `#!/bin/bash` shebang gotcha in old-scaffold `.githooks`.

### Security

- **Accept podman `CVE-2026-57231` in the vulnix register pending the nixpkgs 26.05 backport** ([#905](https://github.com/vig-os/devcontainer/issues/905))
  - podman 5.8.2 (affects 5.8.1–5.8.3) leaks matching host environment variables into a container when a malicious image manifest carries malformed `Env` entries (a key with no value, via the `*` glob) — CVSS 7.5, a supply-chain risk only when running untrusted images. The release CVE gate blocked the 0.4.1 RC on this finding.
  - Fixed upstream in 5.8.4/6.0.0, but the pinned `nixpkgs` `release-26.05` still ships 5.8.2 (backport [NixOS/nixpkgs#536367](https://github.com/NixOS/nixpkgs/pull/536367) open), so advancing the rev cannot remediate yet. Added a short-dated `.vulnixignore` exception (expires 2026-08-06, re-check weekly) to unblock the gate; the exception flips to a nixpkgs rev-advance once the backport lands.

## [0.4.0](https://github.com/vig-os/devcontainer/releases/tag/0.4.0) - 2026-07-06

### Added

- **Shared `mkProjectServices` local-services helper (process-compose + services-flake)** ([#795](https://github.com/vig-os/devcontainer/issues/795))
  - New `lib.mkProjectServices` output implementing the local-services axis of [ADR-nix-devenv-strategy](docs/rfcs/ADR-nix-devenv-strategy.md): declared [`services-flake`](https://github.com/juspay/services-flake) modules become a daemonless [`process-compose`](https://github.com/F1bonacc1/process-compose) stack — `nix run .#services` boots native-process services with **no Docker/Podman daemon**, versions from the pinned `nixpkgs` lock (no out-of-lock image tags), and zero extra flake inputs downstream (both service flakes resolve from this flake's lock as dependency-free leaf entries)
  - This flake carries the validating PoC: `nix run .#services` boots **SeaweedFS (S3) + Postgres**, asserted end-to-end (boot, health probes, teardown, no container fixtures) by the new `tests/test_flake_services.py`. The issue named MinIO, but nixpkgs marks `minio` abandoned upstream with unfixed CVEs, so the PoC ships the maintained S3-compatible SeaweedFS instead (recorded in `docs/NIX.md` and on the issue)
  - The flake-parts question is resolved without adopting it: `mkProjectServices` uses `process-compose-flake`'s standalone `evalModules` (services-flake's documented no-flake-parts path), so the flake stays on `flake-utils`. Measured cost recorded in `docs/NIX.md` (~0.8 s eval / ~3 s boot-to-healthy vs devenv's ~165 s IFD)
  - The scaffold opts consumers in but never forces them: the flake stub documents a commented `packages.services` block and `justfile.project` ships a commented `services` recipe — both preserved-on-upgrade files, so existing consumers are untouched
- **Flake checks as CI Tier 0 (nix-fast-build)** ([#779](https://github.com/vig-os/devcontainer/issues/779))
  - The `project-checks` CI job now builds every `checks.<system>` derivation (treefmt formatting, deadnix/statix, dev-shell build, `devShellTools`, and the git-hooks.nix `pre-commit` gate) in parallel with an eval cache via **`nix-fast-build`**, replacing the serial `nix flake check` build step. `nix-fast-build` is exposed as `packages.<system>.nix-fast-build` (a pinned-nixpkgs passthrough) so CI runs it reproducibly via `nix run .#nix-fast-build` without baking a CI-only tool into the dev-shell or the image
  - A new `docs/rfcs/ADR-flake-checks-tier0.md` records the tiering: pure, source-only checks are Tier 0 (nix-driven, cacheable, portable), while effectful jobs (image testinfra, integration, vulnix CVE-DB, multi-arch/publish, the impure pre-commit hooks and repo/git-dependent pytest units) stay GitHub-Actions-orchestrated. It also records the driver decision (nix-fast-build on existing runners now; garnix as a documented future option; Tier-1 self-hosting deferred)
  - The flake output schema `nix-fast-build` does not build (the treefmt `formatter`, the `checks` names, the `install` app, the nixos/homeManager modules) is now validated in CI by `tests/test_flake_checks.py`, preserving what the removed `nix flake check` covered
- **`checks.pre-commit` flake gate via git-hooks.nix + prek** ([#778](https://github.com/vig-os/devcontainer/issues/778))
  - Added the [`cachix/git-hooks.nix`](https://github.com/cachix/git-hooks.nix) input and a `checks.pre-commit` output that runs the **sandbox-pure subset** of the pre-commit hooks under `nix flake check`, driven by the `prek` runner (`package = pkgs.prek`) — no network, no project venv. It reuses the `treefmt` wrapper for the single formatting hook (nixfmt + ruff-format + taplo), the nix-provided pure linters (`ruff`, `shellcheck`, `yamllint`, `typos`, `taplo lint`, `just --fmt --check`), the `pre-commit-hooks` meta hooks, and the `vig-utils`/`bandit` hooks wired to hermetic Nix binaries — so the flake is a Nix-verified guarantee that the committed config's pure hooks stay correct
  - Impure/generator/stage-gated hooks (`generate-docs`, `sync-manifest`, `pip-licenses`, `pymarkdown`, `no-commit-to-branch`, `destroyed-symlinks`, `check-agent-identity`, and the `commit-msg`/`prepare-commit-msg` hooks) stay runner-only in the committed `.pre-commit-config.yaml`; the two-artifact model is documented in `docs/NIX.md`
- **Docs: local Nix image build/iterate loop + downstream `agent-models.toml` customization** ([#717](https://github.com/vig-os/devcontainer/issues/717))
  - `docs/NIX.md` gained a "Building and iterating the image locally" section: when to build locally vs. pull the published image, the `just build` → `just test-image` iterate loop, and that `just build` tags `<repo>:dev` (the tag the default `test`/`test-image`/`test-integration` recipes use and auto-build)
  - `docs/SKILL_PIPELINE.md` gained a "Customizing models downstream" note under **Model Selection** explaining how a consuming project overrides the `[models]` tiers and `[skill-tiers]` assignments in its own committed `.claude/agent-models.toml` — no recipe edits needed
- **Flake polish: treefmt-nix, deadnix/statix gates, NixOS/home-manager modules, `nix run .#install`** ([#777](https://github.com/vig-os/devcontainer/issues/777))
  - `nix fmt` now runs [`treefmt`](https://github.com/numtide/treefmt-nix) across every supported language in one pass (`nixfmt-rfc-style` for `*.nix`, `ruff format` for `*.py`, `taplo` for `*.toml`), wrapping the same formatters the pre-commit hooks already run so the editor, hooks, and CI agree on one formatting
  - Added `checks.deadnix` and `checks.statix` (dead-Nix-code + anti-pattern linters), scoped to the authored `flake.nix`; `deadnix` and `statix` also join `devTools`
  - Added `nixosModules.default` and `homeManagerModules.default` that install the shared `devTools` toolchain into a NixOS / home-manager configuration via `programs.vigos-devtools.enable = true`
  - Added `apps.install` so `nix run github:vig-os/devcontainer#install` bootstraps a consumer project straight from the flake (wrapping `install.sh`, which stays the behavior SSoT)
- **Secrets-management pattern ADR (sops-nix/age + OIDC)** ([#780](https://github.com/vig-os/devcontainer/issues/780))
  - Added `docs/security/ADR-secrets-management.md` recording the storage/delivery pattern for two secret classes — sops-nix + age for runtime/downstream-consumer secrets (each consumer decrypts with their own key, no per-repo GitHub-secret dance) and GitHub OIDC for cloud/registry auth — plus the honest caveat that on hosted runners SOPS relocates the root of trust to one bootstrap key rather than eliminating the GitHub secret, with OIDC as the only true no-stored-secret lever. Classifies each current stored secret (`CACHIX_AUTH_TOKEN`, `RELEASE_APP_*`, `COMMIT_APP_*`) as OIDC / sops / keep, notes GHCR-via-`GITHUB_TOKEN` and keyless cosign are already correct, and ships an inert reference example under `docs/security/examples/sops-nix/`. Complements the agent-behaviour standard in [#786](https://github.com/vig-os/devcontainer/issues/786) (design only; no workflow changed)
- **Nix dev-environment strategy ADR (activation / shell definition / local services)** ([#794](https://github.com/vig-os/devcontainer/issues/794))
  - Added `docs/rfcs/ADR-nix-devenv-strategy.md` recording why the org uses `pkgs.mkShell` (via `mkProjectShell`) + `nix-direnv` and rejects `devenv`/`numtide/devshell` as the shared builder. Reframes the recurring "direnv vs devenv vs devshell vs mkshell" question as three separable axes — activation (`nix-direnv` vs `nix develop`), shell definition (`mkShell` vs `devshell` vs `devenv`), and local services (`devenv up`-style orchestration) — noting devenv couples the latter two, which is the source of the confusion. Ratifies axes 1–2 on the dev-shell↔image parity-SSoT constraint plus devenv's ~165s IFD cold-eval (measured, [exo-pet/exo-fleet#76](https://github.com/exo-pet/exo-fleet/issues/76)), and adopts `process-compose` + `services-flake` for local services, with the shared `mkProjectServices` helper tracked in [#795](https://github.com/vig-os/devcontainer/issues/795). Authoritative for `vig-os`; a recommendation to `exo-pet`/`exoma` siblings. Cross-linked from `docs/NIX.md` (decision record; no code or workflow changed)
- **In-container `.#devShellTools` parity test** ([#754](https://github.com/vig-os/devcontainer/issues/754))
  - `tests/test_image.py` now reads the `devTools` toolchain SSoT straight from the flake (`nix eval --json .#devShellTools.<system>`, never a hardcoded list) and asserts every entry resolves on PATH inside the running image via `command -v`, parametrized per tool. Previously the SSoT was exercised only on the dev-shell side (`tests/test_flake_devshell.py`, skipped where the host lacks nix) while the image had a hand-curated check covering ~10 of the 27 tools — so adding a tool to `devTools` but not shipping it in the image went uncaught. This turns the SSoT into an actual image-side gate
- **Bake `/etc/nix/nix.conf` enabling `nix-command`/`flakes` and on-demand local builds** ([#739](https://github.com/vig-os/devcontainer/issues/739), [#749](https://github.com/vig-os/devcontainer/issues/749))
  - The Nix-built image bundles CppNix but shipped no `nix.conf`, leaving the modern CLI's `nix-command`/`flakes` features disabled by default so ad-hoc on-demand tooling (`nix shell nixpkgs#<x>`, `nix run`, `nix eval`) failed without an explicit `--extra-experimental-features` flag. The `buildLayeredImage` bootstrap layer now writes `/etc/nix/nix.conf` with `experimental-features = nix-command flakes` and an empty `build-users-group =` so the in-image root/single-user/daemonless nix (which has no `nixbld` group) can do on-demand local builds — not just cache substitutions, e.g. a `rust-overlay` toolchain — instead of aborting with "the group 'nixbld' … does not exist" (the explicit `substituters`/`trusted-public-keys` are covered under Security, [#773](https://github.com/vig-os/devcontainer/issues/773))
- **Consolidated `docs/NIX.md` Nix reference** ([#255](https://github.com/vig-os/devcontainer/issues/255))
  - Added a single onboarding/architecture doc for the flake: the `devTools` toolchain SSoT and the dev-shell ↔ image parity guard, the stable/unstable channel split + fast-mover overlay, the Nix-built (`buildLayeredImage`) reproducible multi-arch image, the CppNix-vs-Lix and `pre-commit`-vs-`prek` decisions, the `vig-os` Cachix `direnv allow` flow, how `nixpkgs` bumps flow (Renovate `nix` manager + `vulnix` before/after), and the #639 publish-cutover — cross-linking `CONTRIBUTE.md`, `docs/NIX2CONTAINER.md`, and `docs/CONTAINER_SECURITY.md`
- **In-container Nix runtime smoke test** ([#675](https://github.com/vig-os/devcontainer/issues/675))
  - The `Nix Image (discovery)` workflow now runs a self-contained, network-free smoke script (`scripts/nix_runtime_smoke.sh`) inside the built image to prove the baked Nix toolchain actually *functions* (not merely that it is present, which is all the portable testinfra suite checked): `nix --version`, `direnv version`, a real `nix eval` exercising the evaluator with `nix-command`/`flakes`, and a `direnv allow`/`exec` round-trip — gating the build/test job so a broken in-container `nix`/`direnv` fails CI
- **Nix flake quality gates** ([#674](https://github.com/vig-os/devcontainer/issues/674))
  - Added a `formatter` output (`nixfmt-rfc-style`) so `nix fmt` formats nix files idempotently, a `nixfmt --check` pre-commit hook (nixfmt sourced from the flake dev-shell), lightweight flake `checks` (format check, dev-shell build, `devShellTools` eval), and a `nix flake check --accept-flake-config` step in the CI project-checks job
- **Install/init delivery-mode picker (`--mode devcontainer|direnv|both`)** ([#641](https://github.com/vig-os/devcontainer/issues/641))
  - `install.sh` gained a `--mode devcontainer|direnv|both` flag (accepts both `--mode X` and `--mode=X`), validated up front and passed through to `init-workspace.sh`. Empty means "let init-workspace decide": the one-line install runs non-interactively and defaults to `both` (unchanged behaviour)
  - `init-workspace.sh` gained the same `--mode` flag plus an interactive prompt when the mode is unset and prompts are enabled (default selection `both`); under `--no-prompts`/`--smoke-test` with no `--mode` it defaults to `both`. After the rsync scaffold it prunes to the chosen mode: `devcontainer` removes the `flake.nix` + `.envrc` stub, `direnv` removes the `.devcontainer/` scaffold, and `both` keeps everything (prune is idempotent and scoped to the new workspace)
- **Downstream minimal flake stub (non-overwriting) + `nix2container` production builder** ([#640](https://github.com/vig-os/devcontainer/issues/640))
  - Scaffold `assets/workspace/flake.nix` (a minimal stub consuming the shared toolchain as a flake input — `vigos.url = github:vig-os/devcontainer`, `nixpkgs.follows = vigos/nixpkgs`, `vigos.lib.mkProjectShell` + a placeholder `extraPackages`) and `assets/workspace/.envrc` (`use flake` via nix-direnv). Updating the dev environment is `nix flake update vigos`; it never overwrites user files
  - Added both to the `PRESERVE_FILES` never-overwrite class in `init-workspace.sh` (same guarantee as `justfile.project`) and committed the template `.envrc` (un-ignored in the template `.gitignore`, with `.direnv/`/`.envrc.local` still ignored)
  - Documented the `nix2container` production-image pattern (`docs/NIX2CONTAINER.md`) with a buildable example (`examples/nix2container-production/`) that derives a minimal runtime image from the same pinned `nixpkgs`, plus a note on the future opt-in modular language shells
  - CI now gates the stub: a `nix flake check ./assets/workspace --override-input vigos path:.` step (and a `tests/test_downstream_flake.py` parity test) validates the scaffold against the working-tree toolchain, so an `lib.mkProjectShell`/`overlays.default` API change can't silently break a downstream `direnv allow`
- **`vulnix` + SBOM CVE scanning for the Nix image; re-authored security policy** ([#637](https://github.com/vig-os/devcontainer/issues/637))
  - Added a nightly `scan-nix-image` job that builds the image's package closure (new flake `packages.devcontainerImageEnv`) and runs `vulnix` (the nixpkgs-native CVE scanner) as the primary signal, since a Nix image has no apt/dpkg database for Trivy's OS scanner; Trivy stays on to emit a CycloneDX SBOM and an SBOM-mode vuln view (defence in depth), and both scanners' output is archived as `vulnix`-vs-Trivy overlap evidence
  - Added the `vulnix-gate` utility (`packages/vig-utils`) and the `.vulnixignore` exception register: a HIGH/CRITICAL finding (CVSS v3 ≥ 7.0) blocks only when it is not covered by a non-expired exception. `.vulnixignore` reuses the `.trivyignore` `Expiration:` format and the `check-expirations` validator (pre-commit + CI), and exposes a pinned `packages.vulnix` for reproducible scans. The gate is non-blocking during discovery and becomes the #639 go/no-go gate at cutover
  - Re-authored `docs/CONTAINER_SECURITY.md` for the Nix posture: dropped the `apt --only-upgrade` escape hatch and the "why not `apt-get upgrade`" section, made "advance the pinned `nixpkgs` rev" the primary CVE lever, and documented the dual `.vulnixignore`/`.trivyignore` registers and the residual Debian `:latest` scan until decommission (#642)
- **Multi-arch Nix image (amd64 + arm64) discovery build** ([#636](https://github.com/vig-os/devcontainer/issues/636))
  - The `Nix Image (discovery)` workflow now builds `packages.devcontainerImage` natively on an amd64 (`ubuntu-24.04`) + arm64 (`ubuntu-24.04-arm`) matrix — no QEMU or cross-compilation — pushes per-arch discovery tags (`nix-dev-amd64`, `nix-dev-arm64`), and assembles a top-level multi-arch index (`nix-dev`) with `docker buildx imagetools create`, verifying both platforms via `imagetools inspect`
  - `cachix-action` runs with an auth token on every leg so the arm64 closure is pushed to the `vig-os` Cachix cache; the workflow stays `continue-on-error` and only touches the disposable `nix-dev*` tags — the versioned/`:latest` publish-cutover remains #639
- **Renovate `nix` manager for `flake.lock` maintenance** ([#638](https://github.com/vig-os/devcontainer/issues/638))
  - Enabled the Renovate `nix` manager and weekly `lockFileMaintenance` in `renovate.json` so flake inputs (notably `nixpkgs`) are bumped through the normal PR/CI gate; the existing `pep621`, `npm`, `github-actions`, and `dockerfile` managers are retained
  - Documented the compensating control in `docs/CONTAINER_SECURITY.md`: every `flake.lock`/nixpkgs-bump PR must include a `vulnix` before/after diff, since the `nix` manager reports only the input revision change and not which CVE a bump fixes
- **De-duplicate the flake into the toolchain SSoT** ([#631](https://github.com/vig-os/devcontainer/issues/631))
  - Factored a single `devTools` list in `flake.nix` as the source of truth shared by the dev-shell now and the image later, absorbing the agent-CLI toolkit (`rg`, `fd`, `bat`, `eza`, `delta`, `lazygit`, `zoxide`, `starship`, `freeze`, `expect`, `nvim`) plus `claude` ([#545](https://github.com/vig-os/devcontainer/issues/545))
  - Pinned `nixpkgs` to `nixos-25.05` and added a `nixpkgs-unstable` input overlaid only for fast-movers (`uv`, `gh`, `claude-code`); refreshed `flake.lock`
  - Added reusable flake outputs `lib.mkProjectShell`, `overlays.default`, and a `packages.devcontainerImage` stub for the later image build
  - Added a non-blocking `Nix Cachix` workflow (with `workflow_dispatch`) that builds the dev-shell and pushes its closure to the `vig-os` Cachix cache
  - Added a per-tool `nix develop -c <tool> --version` parity test driven from the flake SSoT to guard against future dev-shell/image drift
- **nix-direnv onboarding fast path** ([#633](https://github.com/vig-os/devcontainer/issues/633))
  - Switched `.envrc` from bare `use flake` to nix-direnv: the dev-shell evaluation is now GC-rooted and cached under `.direnv/`, so re-entering the directory is instant and the closure is never garbage-collected; nix-direnv self-bootstraps on first `direnv allow` and falls back to bare `use flake` when unavailable
  - Documented the clone → `direnv allow` onboarding flow, the `vig-os` Cachix substituter (binary fetch instead of from-source build on first allow), and enabling the `nix-command`/`flakes` experimental features in `CONTRIBUTE.md` ([#255](https://github.com/vig-os/devcontainer/issues/255))
- **Build the devcontainer image with Nix (`buildLayeredImage`, non-publishing)** ([#634](https://github.com/vig-os/devcontainer/issues/634))
  - Fleshed out `packages.devcontainerImage` from a stub into a real, bit-reproducible image assembled by `dockerTools.buildLayeredImage` (not a Dockerfile `FROM`); a `--rebuild` verifies the closure hash is identical
  - Baked the in-container Nix evaluator (upstream CppNix, `pkgs.nix`) plus `direnv`/`nix-direnv` into the closure so `nix`/`direnv` are live inside the container; documented the CppNix-vs-Lix and `pre-commit`-vs-`prek` decisions in the flake
  - Reproduced the Debian bootstrap layers in Nix: locale via `glibcLocales` + `LOCALE_ARCHIVE` (no `locale-gen`), `/root/assets`, pre-commit cache dir, template `.venv` scaffold (`UV_PYTHON_DOWNLOADS=never`, `UV_PYTHON=<nix python3.14>`), the `precommit`/`cc`/`cld` aliases, and `IS_SANDBOX=1`
  - Added `fakeNss` (root uid-0 user database) and a sticky `/tmp` to close the first FHS gaps surfaced by the portable testinfra (fixing `ssh`, `whoami`, and `tmux`)
  - Added a non-publishing `Nix Image (discovery)` workflow (with `workflow_dispatch`) that builds the image and runs the portable testinfra under `continue-on-error: true`

### Changed

- **BREAKING for consumers — this release is the Nix publish-cutover** ([#639](https://github.com/vig-os/devcontainer/issues/639), [#625](https://github.com/vig-os/devcontainer/issues/625))
  - From this release on, the published image (`:latest` and every versioned tag) is the Nix-built image: pure-Nix userland with **no `apt`/`dpkg`**, a `docker → podman` shim (no Docker engine), and uv-managed CPython 3.14 (pin `requires-python` as a range, never an exact patch). See `docs/MIGRATION.md` for the full consumer contract
  - The final Debian-built release is **0.3.9**; it stays pullable indefinitely but frozen (no CVE fixes). Rollback/stay-behind: pin `DEVCONTAINER_VERSION=0.3.9` in the repo-root `.vig-os`
  - Heads-up: the next release cycle renames the project `devcontainer` → `devkit`, moving the image to a new GHCR package `ghcr.io/vig-os/devkit` ([#781](https://github.com/vig-os/devcontainer/issues/781))
- **Scaffolded devcontainer verbs renamed `up`/`down`/… → `devc-up`/`devc-down`/…** ([#795](https://github.com/vig-os/devcontainer/issues/795), completed by [#806](https://github.com/vig-os/devcontainer/issues/806))
  - The managed `.devcontainer/justfile.devc` namespaces its compose-stack verbs — `devc-up`, `devc-down`, `devc-status`, `devc-logs`, `devc-shell`, `devc-restart`, `devc-open` — so generic verb names stay free for project use (the new opt-in `services` recipe was the trigger: `up` was squatted by the devcontainer stack). The file is managed (replaced on upgrade), so consumers pick the rename up automatically on their next upgrade; muscle memory is the only breakage
  - The audit follow-up (#806) completes the namespacing: `check` → `devc-check` and `devcontainer-upgrade` → `devc-upgrade` (recipes, their hint strings, and the `version-check.sh` notification text), freeing the generic `check` name for project use
- **Git-hook runner migrated from `pre-commit` to `prek`** ([#778](https://github.com/vig-os/devcontainer/issues/778), closes [#40](https://github.com/vig-os/devcontainer/issues/40))
  - The Rust [`prek`](https://github.com/j178/prek) (a faster, drop-in `pre-commit` replacement) is now the hook runner and joins the shared `devTools` SSoT, so it ships in both the dev-shell and the image; the standalone Python `pre-commit` is dropped from both — one fewer manylinux/FHS consumer in the image closure
  - The `.githooks` shims, `scripts/init.sh` (`prek prepare-hooks`), `just precommit` (`prek run --all-files`), the worktree setup (`prek install`), and the downstream scaffold now invoke `prek`; the baked hook cache is renamed `PREK_HOME=/opt/prek-cache` and the `precommit` shell alias runs `prek run`. The committed `.pre-commit-config.yaml` (root + scaffold) is unchanged and prek runs it as-is
  - The CI lint gate (`.github/actions/test-project`) now runs the whole committed hook suite via `prek run --all-files` (was `uv run pre-commit run --all-files`), so `prek` — not the Python `pre-commit` — is what CI validates against the impure hooks too; `pre-commit==4.6.0` is removed from `pyproject.toml` + `uv.lock` (and the now-vestigial `pre-commit-` dev-shell PATH exclusion in `setup-env` is dropped), completing the "dropped from both" migration
  - Migration-completeness follow-ups: the committed `check-yaml` hook now passes `--allow-multiple-documents` in both the runner and `checks.pre-commit` so the Nix gate is no longer more lenient than the runner on multi-document YAML; the worktree `prek install` wires all three hook stages (`-t pre-commit -t commit-msg -t prepare-commit-msg`) so commit-msg / prepare-commit-msg hooks run in worktrees; and the downstream scaffold's remaining `pre-commit`/`PRE_COMMIT_HOME` references (CI `env`, `container-ci-quirks.md`, `init-precommit.sh`) are repointed at `prek`/`PREK_HOME`
- **Nix image bakes the build-time placeholder manifest so workspace init takes the fast path** ([#718](https://github.com/vig-os/devcontainer/issues/718))
  - The flake bootstrap layer now generates `/root/assets/.placeholder-manifest.txt` (the file `init-workspace.sh` reads next to itself) by `grep`-listing every workspace asset that carries a `{{SHORT_NAME}}`/`{{ORG_NAME}}`/`{{GITHUB_REPOSITORY}}` token, at its in-image runtime path and sorted for bit-reproducibility. Previously the Nix image shipped without the manifest, so `init-workspace.sh` always fell back to a slow runtime `find`+`grep` over the whole scaffold; the fast substitution path now fires. Output is unchanged (the fallback already produced correct results) — this is a startup-time optimization only
- **CI provisions every job from the Nix flake — the ad-hoc `setup-env` install path (and its hardcoded `uv` pin) is gone** ([#720](https://github.com/vig-os/devcontainer/issues/720))
  - The `setup-env` composite action is now flake-only: it always installs Nix + Cachix and enters the flake dev-shell, so CI and local `nix develop` run the exact same toolchain (uv, Python, just, taplo, BATS, linters). The `provision-via-flake` toggle and the ad-hoc install steps (`astral-sh/setup-uv`, `actions/setup-python`, `taiki-e/install-action` for just, the taplo curl, and `bats-action`) — with their now-removed `install-python`/`python-version`/`install-just`/`install-taplo`/`install-bats` inputs and the unused `uv-version` output — are deleted
  - Resolves the version drift #720 was filed for: the second, hardcoded `uv` pin (`0.11.23`) in `setup-env` is removed, so the provisioned `uv` version now flows from a single source — the flake's overlaid `pkgs.uv.version` in `flake.lock`. The lightweight security and release-orchestration jobs (which previously used the ad-hoc path) now pull the warm `vig-os` Cachix closure instead; `security-scan.yml`'s Nix-image job drops its duplicate direct Nix/Cachix setup in favour of the shared action. Host-integration tools (podman, Node.js, the devcontainer CLI) keep their dedicated steps
- **`nix fmt` and the flake format gate now run treefmt (superseding the nixfmt-only formatter)** ([#777](https://github.com/vig-os/devcontainer/issues/777))
  - The `formatter` output is the treefmt wrapper (was `nixfmt-rfc-style` directly, #674) and the flake `checks.format` gate is replaced by `checks.formatting` (a `treefmt --fail-on-change` check covering nix, python, and toml — superseding the former `nixfmt --check`-over-`*.nix` gate from #774)
- **Image-closure Cachix push is now first-class and blocking on the trusted paths** ([#776](https://github.com/vig-os/devcontainer/issues/776))
  - Published images are now guaranteed **cache-backed**: on the trusted paths (push to `dev` and releases) the built image closure is pushed to the `vig-os` Cachix cache as a **blocking** step (`nix path-info --recursive ./result | cachix push`), so consumers substitute the exact pinned closure instead of rebuilding it from source. Previously the image closure only reached the cache incidentally (a non-blocking, discovery-only side effect of `cachix-action`)
  - `.github/actions/build-image` gained an opt-in `push-image-closure` input (default `false`) that performs the blocking push, guarded on a non-empty auth token — so per-PR CI stays **pull-only** and fork PRs (which lack `CACHIX_AUTH_TOKEN`) never fail. The release `build-and-test` job opts in; the `Nix Image (discovery)` workflow pushes each per-arch image closure on `dev` as the same blocking step (distinct from the still-non-blocking GHCR discovery *tag* push)
  - The release CVE gate (`vulnix-gate`) now also pushes the `devcontainerImageEnv` scan-target closure, so the vulnix scan surface is cache-backed too. Documented the guarantee in `docs/NIX.md` and `docs/CONTAINER_SECURITY.md`
- **Flake cheap-fix batch: darwin-guarded image outputs, single nixpkgs-unstable eval, uv downloads URL derived from version, Renovate wheel-hash rule, nixfmt over all `*.nix`** ([#774](https://github.com/vig-os/devcontainer/issues/774))
  - The Linux-only `packages` (`devcontainerImage` plus its `devcontainerImageEnv`/`vulnix` scan targets) are now exposed only on `*-linux` systems, so `nix flake check --all-systems` no longer aborts during the darwin `dockerTools` evaluation; the dev-shell stays cross-platform
  - `nixpkgs-unstable` is imported once per system and threaded into the fast-mover overlay, instead of being re-imported inside the overlay fixpoint on each application
  - `UV_PYTHON_DOWNLOADS_JSON_URL` is derived from `pkgs.uv.version` rather than a literal version pin, so it can no longer drift from the overlaid (floating) `uv`
  - Added a Renovate custom regex manager that tracks the `pip-licenses` wheel version pinned in `flake.nix` (the sha256/URL hash path is refreshed by hand when the bump PR lands)
  - The flake `checks.format` gate now runs `nixfmt --check` over every `*.nix` in the repo (source filtered to `.nix` files), not just `flake.nix`
- **Resync security-gate docs to reflect the blocking vulnix gate** ([#758](https://github.com/vig-os/devcontainer/issues/758))
  - `docs/NIX.md`, `docs/CONTAINER_SECURITY.md`, and the `security-scan.yml` summary string still described the nightly `vulnix` CVE gate as non-blocking / in a discovery phase, with a stale `builder: debian|nix` selector reference; the gate is now **blocking** (#639) and the build pipeline is Nix-only post-Debian-decommission (#642), so the wording is corrected to match
- **Offline skip-guard for network-dependent image tests** ([#761](https://github.com/vig-os/devcontainer/issues/761))
  - The image tests that fetch over the network — `test_uv_venv_workflow` (`uv add`/`uv sync` from PyPI) and `test_npm_global_install_resolves_on_path` (`npm install -g tsx` from the npm registry) — now `pytest.skip(...)` when the host cannot reach the relevant registry instead of failing on an offline/air-gapped runner. A reusable `_host_can_reach(host, hostname)` probe (generalizing the existing `_pypi_reachable` PyPI check) backs the guards; online runs still execute the tests unchanged
- **Applied the still-relevant Renovate dependency updates** ([#625](https://github.com/vig-os/devcontainer/issues/625))
  - Folded the open Renovate PRs that still apply post-migration onto the epic: `actions/cache` → v6.1.0 (the v6 service, superseding the v5.x bumps), `actions/attest`/`actions/attest-build-provenance` → v4.1.1, `actions/setup-python` and `taiki-e/install-action` (just) digest refreshes, and `pandas` 3.0.3 → 3.0.4 in the workspace template. Stale ones were dropped: the `python:3.14-slim-bookworm` Docker digest (the `Containerfile` is gone) and the `ruff` pip pin (sourced from the flake now, #697); the `uv` 0.11.23 → 0.11.25 bump is deferred to the flake↔setup-env version sync (#720)
- **`SECURITY.md` describes the Nix image security posture** ([#642](https://github.com/vig-os/devcontainer/issues/642))
  - Replaced the stale Debian/`Containerfile` base-image pin, the "Trivy in CI/release" line, the 78 Debian LOW-CVE `.trivyignore` note, and the nine legacy BATS-npm GHSA exceptions (the framework now ships from the flake) with the current `vulnix` + CycloneDX SBOM scanning model and the `.vulnixignore`/`.trivyignore` dual register, mirroring `docs/CONTAINER_SECURITY.md`
- **README now describes the Nix-built image** ([#673](https://github.com/vig-os/devcontainer/issues/673))
  - Replaced the stale `python:3.12-slim-trixie` Debian base-image claim with the actual build: a Nix flake assembled via `dockerTools.buildLayeredImage` (no Debian/Docker base), with CPython 3.14 and the toolchain from a pinned `nixpkgs`, bit-reproducible
- **Make `just init` Nix-first** ([#671](https://github.com/vig-os/devcontainer/issues/671))
  - Rewrote `scripts/init.sh` from a multi-OS package installer into a Nix-first gate + bootstrapper: it requires Nix (and direnv, unless `--no-direnv`) and the dev-shell toolchain, then performs one-time, idempotent project bootstrap (`uv sync --frozen --all-extras`, git hooks path, commit-message template, `pre-commit install-hooks`) with advisory `podman info` / `gh auth status` checks. It no longer installs any tool — the toolchain is the flake's `devTools` — and short-circuits inside the built image (`IN_CONTAINER=true`)
  - Repointed `docs/generate.py` and the `CONTRIBUTE.md.j2` template: the per-OS "Requirements" table is now a "Prerequisites: Nix + direnv + a working host container runtime" section, with the toolchain sourced from `flake.nix`
- **Nix image passes the full testinfra suite (toolchain parity)** ([#666](https://github.com/vig-os/devcontainer/issues/666))
  - Packaged `vig-utils` (and `pip-licenses` from its PyPI wheel, as it is not in nixpkgs) as Nix python packages exposed through a `python314.withPackages` env, and added `ruff`, `bandit`, `cargo-binstall`, `just-lsp`, and `typstyle` from nixpkgs — the Nix image now carries the project Python toolchain hermetically, replacing the Debian image's build-time `uv pip install`
  - Relaxed `requires-python` from `==3.14.6` to `>=3.14,<3.15` across the root, `vig-utils`, and workspace-template pyprojects: `flake.lock` is the reproducibility anchor now, so the exact pin was redundant and unsatisfiable against nixpkgs (3.14.4)
  - Adapted `tests/test_image.py` to the Nix toolchain (version prefixes are nixpkgs-pinned, so fast-movers/mismatched tools are checked for presence/run only; the pre-commit cache dir is asserted present rather than pre-populated, since a hermetic build cannot fetch hook repos), taking the suite to 63/63 — and made the `nix-image.yml` `build-and-test` job gate on it (discovery phase closed)
- **Stage the Nix publish-cutover; advance the nixpkgs baseline to 26.05** ([#639](https://github.com/vig-os/devcontainer/issues/639))
  - Bumped the pinned channel `nixos-25.05` → `nixos-26.05` (the "advance the rev" CVE lever), cutting the vulnix HIGH/CRITICAL surface 83 → 27 and Trivy HIGH 244 → 14 on the image; triaged the residual 27 into `.vulnixignore` (4 CPE-mismatch false positives — VS Code/Jenkins, not the binaries; 23 recent CVEs accepted as low-risk in an interactive dev container with a 3-month re-review)
  - Made the nightly `vulnix-gate` **blocking** (the #639 go/no-go gate) now that it is legitimately green, and archived the `vulnix`-vs-Trivy scan overlap in `docs/security/nix-cutover-scan-overlap.md` (zero overlap — disjoint surfaces, no finding class lost in the Debian→Nix switch)
  - Staged the publish-cutover so the versioned/`:latest` publish stays paused pending a deliberate Nix release: the nightly `vulnix-gate` is the go/no-go signal. The build pipeline became Nix-only once the Debian path was decommissioned (#642), so no `builder` toggle remains — the interim `builder: debian|nix` selector this issue introduced was superseded by that decommission
- **Make `.claude/` the single source of truth for agent rules and skills** ([#626](https://github.com/vig-os/devcontainer/issues/626))
  - Moved the 30 agent skills from `.cursor/skills/` to `.claude/skills/` and rewrote the 29 `.claude/commands/*.md` wrappers to point at the new paths
  - Split the seven `.cursor/rules/*.mdc`: static principles (coding principles, commit messages, changelog, single source of truth) are now consolidated in `CLAUDE.md`; workflow rules (`branch-naming`, `tdd`, `subagent-delegation`) became on-demand `.claude/skills/`
  - Ported `agent-models.toml` and `worktrees.json` to `.claude/`, updated the docs generator, pre-commit hooks, shell entrypoints, and the workspace sync manifest, and deleted the root `.cursor/` directory
- **Drive autonomous worktree pipelines with the `claude` CLI** ([#627](https://github.com/vig-os/devcontainer/issues/627))
  - `just worktree-start`/`worktree-attach` now launch `claude --dangerously-skip-permissions` in the tmux session instead of `cursor-agent` (`agent chat --yolo --approve-mcps`); the cursor-specific directory-trust step and the `tmux send-keys "a"` approval trigger are no longer needed and have been removed
  - Prerequisite, authentication (`claude auth status`/`claude auth login`, `ANTHROPIC_API_KEY`), and `scripts/requirements.yaml` now reference the `claude` CLI rather than the Cursor Agent CLI
- **Migrate the workspace template and editor glue off Cursor (VS Code only)** ([#629](https://github.com/vig-os/devcontainer/issues/629))
  - New workspaces now scaffold `.claude/` (skills, `agent-models.toml`, `worktrees.json`) instead of the removed `.cursor/` template tree; the sync manifest carries the `.claude/` payload accordingly
  - `just open` launches VS Code only (dropped the `command -v cursor` fallback), and `verify-auth.sh` no longer scans the `cursor-remote-ssh` SSH-agent socket
  - `COMMIT_MESSAGE_STANDARD.md` now refers to VS Code rather than "VS Code / Cursor"
- **Make the image testinfra suite portable across Debian and Nix images** ([#635](https://github.com/vig-os/devcontainer/issues/635))
  - Replace dpkg `host.package(...).is_installed` checks (git, curl, openssh-client, nano, tmux, rsync) with path-agnostic `--version`/`-V` runs
  - Resolve `gh`, `just`, `hadolint`, `taplo` and cargo-installed tools via PATH (`command -v`) instead of hardcoded `/usr/local/bin` / `/root/.cargo/bin` / `/root/.local/bin` locations
  - Drop the `DEBIAN_FRONTEND` environment assertion and the apt-sourced version-prefix checks (git, curl, tmux, rsync) from `EXPECTED_VERSIONS`
- **Provision CI build/test tooling from the flake dev-shell** ([#632](https://github.com/vig-os/devcontainer/issues/632))
  - The `setup-env` action gained a `provision-via-flake` mode that installs Nix (SHA-pinned `install-nix-action`) and the `vig-os` Cachix substituter, builds the flake dev-shell, and prepends its tools to `PATH`, replacing the ad-hoc installs of `uv`/Python, `just`, `hadolint`, and `taplo`
  - Enabled the mode in the CI build/test path (`build-image`, `test-image`, `test-integration`, `project-checks`) so jobs run inside the flake shell (the toolchain SSoT); `podman`, Node.js, BATS, and the devcontainer CLI keep their dedicated install paths
  - Set `UV_PYTHON_DOWNLOADS_JSON_URL` in the flake dev-shell so the nixpkgs `uv` (whose embedded Python-download list is stripped) can fetch the project's pinned CPython `3.14.6`, which nixpkgs does not package, letting `uv sync --frozen` succeed under flake provisioning
  - Keep `podman` off the flake-provisioned `PATH` so the runner's rootless-configured host `podman` is used (the nix-store `podman` cannot reach the host's setuid `newuidmap`/`newgidmap`, so `podman info` failed)

### Removed

- **Removed the sidecar / multi-container capability** ([#799](https://github.com/vig-os/devcontainer/issues/799))
  - Dropped the `just sidecar`/`just sidecars` recipes, the `docker-compose.project.yaml` sidecar examples, the sidecar test fixtures (`sidecar.Containerfile`, `test-build.sh`, the fixtures `justfile`, the `test-sidecar` compose service) and `TestSidecarConnectivity`, and `hadolint` from `devTools` (unused since the Containerfile lint hook was dropped in #642; the deleted sidecar Containerfile was its last Dockerfile-like artifact)
  - Migration: use Nix devShells for toolchains and `process-compose`/`services-flake` ([#795](https://github.com/vig-os/devcontainer/issues/795)) for local services; the Docker-out-of-Docker socket for building containers is retained
- **Retire `scripts/requirements.yaml`** ([#671](https://github.com/vig-os/devcontainer/issues/671))
  - Deleted the per-OS dependency manifest and its consumers (the `load_requirements`/`format_requirements_table`/`format_install_commands` helpers in `docs/generate.py` and their tests). `flake.nix` `devTools` is now the single source of truth for the toolchain, ending the dual-SSoT drift
- **Decommission the Debian build path** ([#642](https://github.com/vig-os/devcontainer/issues/642))
  - Deleted the root `Containerfile`, `scripts/prepare-build.sh`, `scripts/build.sh`, and the `.hadolint.yaml` config (plus its synced workspace copy); the image now builds Nix-only
  - Removed the `hadolint` pre-commit hook and its `setup-env`/`test-project` install wiring, the `hadolint` and Containerfile entries from `scripts/requirements.yaml` and `scripts/manifest.toml`, and the `Containerfile`/build-script `CODEOWNERS` entries
  - `build-image`, `release.yml`, and `ci.yml` are now Nix-only
  - Dropped the Debian `scan-latest` nightly Trivy job, the ~78 Debian OS-package CVE entries from `.trivyignore`, and the Renovate `dockerfile` manager; `docs/CONTAINER_SECURITY.md` now reads as Nix-only
- **Remove the `cursor-agent` CLI install from the image** ([#628](https://github.com/vig-os/devcontainer/issues/628))
  - Dropped the unpinned `curl … cursor.com/install` build step and its `/root/.local/bin` PATH entry, leaving an all-nixpkgs toolchain ahead of the Nix migration
  - Removed the coupled `test_cursor_agent_installed` image test

### Fixed

- **vulnix CVE scans survive `nvd.nist.gov` outages via a self-hosted NVD feed mirror** ([#870](https://github.com/vig-os/devcontainer/issues/870))
  - `nvd.nist.gov` is chronically throttled/unstable (upstream `nix-community/vulnix#171`): cold scan runs crawled the full NVD year-feed set for tens of minutes and failed with `ReadTimeoutError`/`IncompleteRead`, blocking both the nightly gate and the release publish gate. A dedicated public mirror, [`vig-os/nvd-mirror`](https://github.com/vig-os/nvd-mirror), now downloads the NVD 2.0 feed files (`nvdcve-2.0-<6 years>.json.gz` + `modified`) with resumable retry, validates them, and serves them on GitHub Pages — the only job that talks to NVD
  - `security-scan.yml` and the `release.yml` `vulnix-gate` now run `vulnix --mirror https://vig-os.github.io/nvd-mirror/`, fetching NVD data from a CDN-backed mirror instead of `nvd.nist.gov`, so an NVD outage can no longer fail a scan or block a release. The mirror also localizes the NVD-format dependency to one place should the feeds ever change
- **Renovate changelog automation no longer self-triggers an empty-commit loop and keeps the workspace mirror in sync** ([#863](https://github.com/vig-os/devcontainer/issues/863))
  - The changelog commit is pushed with a GitHub App token (which re-triggers workflows), but the build gated only on the PR author (permanently `renovate[bot]`) and never the pusher, and `commit-action` has no empty-diff guard — so the bot's own no-op commits fired fresh `synchronize` events without end (#862 accrued 150+ identical empty commits before the build was disabled by hand). The build now skips `synchronize` events raised by the changelog commit bot (`github.event.sender.login`), severing the loop
  - The automation committed only root `CHANGELOG.md`, leaving the `scripts/manifest.toml` mirror `assets/workspace/.devcontainer/CHANGELOG.md` stale so the `sync-manifest` gate failed on every Renovate PR; the build now mirrors the verbatim copy and commits both files
- **rc4 field-validation fix batch: direnv-mode commits, pipe-safe scripts, prune/typos/installer hardening** ([#859](https://github.com/vig-os/devcontainer/issues/859))
  - Scaffolded `.githooks/*` now use `#!/usr/bin/env bash` (hosts without `/bin/bash`, e.g. NixOS, could not run them) and accept the nix dev-shell (`IN_NIX_SHELL`) as a sanctioned commit environment — previously direnv-mode consumers could not commit at all (the guard demanded the container)
  - Restored the `${BASH_SOURCE[0]:-$0}` pipe-safety fallback in the scaffolded lifecycle scripts (`initialize`/`post-create`/`post-attach`/`version-check`) — a regression from the 0.3.x scaffold caught by a consumer's own regression tests
  - `--mode devcontainer` no longer deletes a consumer's **pre-existing** `flake.nix`/`.envrc` (two real repos lost their own nix-direnv setup); the prune now only removes stub files the scaffold itself created, mirroring the #738 guard
  - The installer's final `just sync` is non-fatal when the preserved old-generation `justfile.project` predates the `sync` recipe (warns and points to MIGRATION.md instead of failing an otherwise complete scaffold)
  - The typos hook (repo + scaffold) passes `--force-exclude` so `[files] extend-exclude` applies to explicitly-passed staged files — three consumer repos hit garbage findings on committed binary artifacts (PDFs, SVGs, `.bin` fixtures)
  - `docs/MIGRATION.md` gained the field-validated "Upgrading an existing 0.3.x consumer" checklist (prek recipe migration, recipe renames, typos config precedence/shadowing, artifact excludes, name re-derivation)
- **Shipped consumer `prepare-release.yml` caps its PR body under GitHub's 65,536-char limit** ([#857](https://github.com/vig-os/devcontainer/issues/857))
  - #812 capped the PR body only in this repo's own workflow; the scaffolded consumer copy still interpolated the full frozen changelog section uncapped, so a consumer with a large release (the 0.4.0-rc3 smoke test seeds this repo's ~67k-char section) failed `Create draft PR to main` with `GraphQL: Body is too long`. The shipped workflow now applies the same line-boundary truncation with a pointer to the release branch's full `CHANGELOG.md`
- **Scaffold ships `.typos.toml` so the shipped typos hook passes out of the box** ([#855](https://github.com/vig-os/devcontainer/issues/855))
  - The scaffolded `.pre-commit-config.yaml` runs the `typos` hook, but the exception config stayed repo-local — consumers linted scaffold-shipped content (`version-check.sh`'s `Nd` duration syntax, the synced changelog's "unexcepted" CVE-policy term) with zero exceptions and failed immediately, as the 0.4.0-rc2 smoke test showed. `.typos.toml` now syncs into the workspace template via `scripts/manifest.toml`, same as `.yamllint`/`.pymarkdown`
- **`install.sh --version` now pins the scaffolded `.vig-os` to the requested version** ([#852](https://github.com/vig-os/devcontainer/issues/852))
  - The Nix image bakes the release it was built from into the scaffolded `.vig-os` (correct for finals, where the repo pin is bumped at finalize — but stale for release candidates), and `install.sh` never wrote its `--version` into the scaffold. An RC install therefore pinned the previous release: the 0.4.0-rc1 smoke test scaffolded the new prek-era workspace pinned to the Debian 0.3.9 image and its CI lint failed with `prek: command not found`. `install.sh` now forwards an explicit `--version` as `VIG_OS_VERSION` and `init-workspace.sh` pins it in `.vig-os` post-scaffold; plain `latest` installs keep the baked pin
- **Release-lane Trivy scan aligned with the ratified awareness-only posture** ([#849](https://github.com/vig-os/devcontainer/issues/849))
  - `release.yml`'s build-and-test Trivy step was the last Debian-era blocking scanner (`exit-code: 1` with only `.trivyignore`), failing the candidate on embedded language-ecosystem HIGHs already triaged into `.vulnixignore`. Per the #637 decision the Nix image's blocking CVE control is the vulnix-gate; the step is now non-blocking (`exit-code: 0`, `continue-on-error`) with its table kept in the log as awareness signal, mirroring `security-scan.yml` and `ci.yml`
- **`setup-env` no longer flakes on a SIGPIPE race when listing the provisioned dev-shell PATH** ([#847](https://github.com/vig-os/devcontainer/issues/847))
  - The provisioning step's `grep '^/nix/store' | head -50` summary runs under the runner's `pipefail` shell; once the dev-shell PATH topped 50 nix-store entries, `head` exiting early could SIGPIPE `grep` (exit 2) and fail the step — a scheduling race that killed a release build-and-test leg. `sed -n '1,50p'` consumes the whole stream and prints the same summary
- **Release lane fixed for the Nix stack: current runners + tolerated vulnix findings exit** ([#842](https://github.com/vig-os/devcontainer/issues/842))
  - `release.yml`'s build-and-test matrix still pinned Debian-era `ubuntu-22.04`/`ubuntu-22.04-arm` runners, whose podman 3.4.4 breaks rootless volume UID mapping — `init-workspace.sh`'s in-container rsync failed to chmod the `/workspace` scaffold (`Operation not permitted`), killing the integration tests that pass everywhere else on `ubuntu-24.04` (podman 4.9.3). The matrix now uses the same `ubuntu-24.04`/`ubuntu-24.04-arm` expression as `nix-image.yml`
  - The release `Run vulnix` step missed `security-scan.yml`'s `|| rc=$?` capture, so under the runner's `bash -e` a normal exit 2 (findings present, to be judged against `.vulnixignore`) aborted the step before the vulnix-gate ran. The step now uses the nightly's capture/retry pattern (crashes with exit > 2 or invalid JSON still fail loudly)
- **Release pipeline no longer fails when the release changelog exceeds GitHub's PR-body limit** ([#810](https://github.com/vig-os/devcontainer/issues/810))
  - The `Create draft PR to main` step passed the entire frozen changelog section as the PR body; GitHub caps PR bodies at 65,536 characters, so a large release (e.g. 0.4.0 at ~64k chars) overflowed with `GraphQL: Body is too long` and the release rolled back. The step now caps the body, truncating the changelog at a line boundary and pointing to the full `CHANGELOG.md` on the release branch when it would overflow; small releases still inline the whole changelog unchanged
  - The same uncapped rebuild existed in `release.yml`: the finalize-path `Refresh release PR body from finalized changelog` step (which would have crashed the final release run mid-finalize and triggered rollback) and the rollback-path `Restore release PR body` step. Both now apply the same cap
- **Scaffold justfile audit: worktree recipes reachable, compose docs de-stale'd** ([#806](https://github.com/vig-os/devcontainer/issues/806))
  - The scaffold root `justfile` now imports `.devcontainer/justfile.worktree` (`import?`, so direnv-mode workspaces still parse): the shipped `.claude` worktree skills invoke `just worktree-start`, but nothing imported the recipes, so they were unreachable in consumer repos
  - The shipped `.devcontainer/README.md` no longer documents the long-removed `docker-compose.override.yml(.example)` workflow; it now describes the real layering (`docker-compose.project.yaml` team-shared / `docker-compose.local.yaml` personal) that #799 deliberately kept
  - Dropped a vacuous image-test assertion on a `docker-compose.local.yml` (`.yml`) spelling nothing ships, and aligned the dev-env ADR's illustrative services verb with the shipped `just services` recipe. The audit found no other compose-era leftovers: the repo-root justfiles are clean and the project/local compose layering is intentional
- **Review-nit batch: dry-run/scaffold-guard, summary cancel handling, help/message fixes** ([#759](https://github.com/vig-os/devcontainer/issues/759))
  - `install.sh` `--dry-run` now derives the shown command from the real `CMD` array via `printf '%q'` (no hand-maintained duplicate string), and the automatic "initial project scaffold" commit is guarded so it only runs for a freshly scaffolded (empty) target instead of sweeping a pre-populated directory
  - `release.yml` now treats a `cancelled` required job as not-green (it triggers rollback like a failure), so a cancellation can no longer leave a partial release un-rolled-back
  - `version-check.sh` help text corrected (`And (days)` → `Nd (days)`), and `init.sh` now reports "Pre-commit hook environments installed" (the `install-hooks` step only fetches hook environments)
- **Restore arm64 image-testing coverage post-merge** ([#760](https://github.com/vig-os/devcontainer/issues/760))
  - `nix-image.yml` (the only lane that builds + runs the portable testinfra suite natively on arm64) was push-filtered to the migration epic branch only, so once it merges the arm64 image would no longer be exercised on the integration branch — PR CI (`ci.yml`) builds and tests amd64 only. Added `dev` to the workflow's `push:` branch filter (keeping the existing `flake.nix`/`flake.lock`/workflow `paths:` guard) so the native amd64 + arm64 build/test matrix keeps running on `dev` post-merge
- **release.yml publish retags the loaded Nix image tag** ([#752](https://github.com/vig-os/devcontainer/issues/752))
- **install.sh `--skip-pull` works under docker; ci.yml runs safety via `uv run`** ([#757](https://github.com/vig-os/devcontainer/issues/757))
  - `install.sh` checked for a present local image with the podman-only `$RUNTIME image exists`, which docker lacks, so `--skip-pull` always failed under docker; it now uses `$RUNTIME image inspect`, which works on both runtimes
  - The CI `safety` dependency scan was invoked bare instead of via `uv run`, so it ran outside the uv env (unlike the adjacent `uv run bandit`); it now runs via `uv run safety`
- **Dev-shell exposes `python3` + `pre-commit` (image parity), CI-safely** ([#729](https://github.com/vig-os/devcontainer/issues/729))
  - `mkProjectShell` now ships a bare `python3`/`pre-commit` on PATH so the downstream flake-input/direnv dev-shell matches the image. `setup-env` filters the Nix `python3-<ver>` (and `pre-commit`) out of the forwarded CI runner PATH so `uv` keeps building the project venv from the downloaded managed CPython. No new `LD_LIBRARY_PATH`, so the #703 FHS leak-guard is intact. A `nix develop --ignore-environment` parity test (and the FHS leak-guard) now run in the Project Checks job
- **Nix image runs pre-compiled PyPI (manylinux) wheels at runtime (arch-aware FHS loader + baked `LD_LIBRARY_PATH`)** ([#736](https://github.com/vig-os/devcontainer/issues/736))
  - The bare `dockerTools.buildLayeredImage` shipped neither the FHS dynamic loader (the `PT_INTERP` every manylinux wheel hardcodes) nor the Nix C++/compression runtime on the loader path, so runtime-installed PyPI binaries broke: standalone tools (consumer pre-commit configs pinning PyPI `ruff`/`typos`) aborted with `cannot execute: required file not found`, and C extensions dlopened by the baked CPython (`numpy`/`scipy`, pre-commit `pymarkdown`'s `pyjson5`) failed with `ImportError: libstdc++.so.6`
  - The image now ships an architecture-aware FHS loader (`/lib64/ld-linux-x86-64.so.2` on x86_64, `/lib/ld-linux-aarch64.so.1` on aarch64 — the loader name and FHS dir are derived from the build platform, so the arm64 build passes `test_fhs_loader_exists`) symlinked to the Nix glibc loader (newer glibc runs the old-glibc wheels via backward compatibility), and bakes `LD_LIBRARY_PATH` with `${stdenv.cc.cc.lib}/lib` (libstdc++/libgcc_s) + `${zlib}/lib` (libz) so both standalone wheel executables and C-extension `.so` files dlopened by the store CPython resolve their runtime libs. This is the image-scope analogue of the dev-shell [#698](https://github.com/vig-os/devcontainer/issues/698) fix, but ungated: an all-Nix container has no foreign FHS host binaries to pollute, so the `/etc/NIXOS` ABI gate never applies
- **Nix image bakes the template `/root/assets/workspace/.venv` (renameable prompt)** ([#735](https://github.com/vig-os/devcontainer/issues/735))
  - The image advertised `UV_PROJECT_ENVIRONMENT`/`VIRTUAL_ENV` at `/root/assets/workspace/.venv` but never created it (the Debian image did). The published 0.3.x consumer `post-create.sh` runs `sed -i .../.venv/bin/activate` as its first venv step and aborted under `set -euo pipefail` (`exit 2`) when the file was missing — so git setup, gh auth, pre-commit install, and `just sync` never ran. The flake bootstrap layer now pre-creates the venv from the baked CPython (matching the advertised env vars, hermetic and network-free with no packages — `just sync` populates it), and normalizes the activate `VIRTUAL_ENV_PROMPT` to the quoted `"template-project"` form the consumer `post-create.sh` rename targets (so the prompt rename no longer no-ops)
- **`docker` now resolves in the Nix-built image (podman compatibility shim)** ([#740](https://github.com/vig-os/devcontainer/issues/740))
  - The image shipped `podman` but no `docker` binary, while the consumer `.devcontainer/docker-compose.yml` mounts the socket at `/var/run/docker.sock` and sets `DOCKER_HOST`/`CONTAINER_HOST`. Docker-out-of-Docker worked because podman honors `DOCKER_HOST`, but any recipe/script invoking `docker` literally failed with `command not found`. The bootstrap layer now bakes a tiny `docker -> podman` wrapper at `/usr/local/bin/docker` (already on the baked `PATH`) that execs the baked podman, so `docker`-literal callers get a working binary without pulling in the Docker engine
- **`install.sh --mode direnv --force` no longer clobbers a populated consumer repo** ([#738](https://github.com/vig-os/devcontainer/issues/738))
  - Re-initializing an existing project in `direnv` mode deployed the full workspace template over it: the scaffold `rsync` overwrote a real `pyproject.toml` with the generic template one, and copied the template `.devcontainer/` before the mode prune deleted the directory wholesale — destroying tracked files (`devcontainer.json`, project compose files, …). `pyproject.toml` is now in the never-overwrite `PRESERVE_FILES` class, and `direnv` mode excludes `.devcontainer/` from the copy and skips the prune when a populated `.devcontainer/` predates the (re)scaffold, so real project files survive untouched. `--force` still deploys the Nix/direnv stub (`flake.nix`, `.envrc`, `.vig-os`) onto repos that lack it
  - `install.sh` no longer prints a misleading `User configuration script not found … copy-host-user-conf.sh` warning in `direnv` mode, which scaffolds no `.devcontainer/` and therefore has no host-user-conf step to run
- **`/usr/bin/env` now exists in the Nix-built image** ([#727](https://github.com/vig-os/devcontainer/issues/727))
  - The bare `dockerTools.buildLayeredImage` had no `/usr/bin` at all, so the ubiquitous `#!/usr/bin/env <interp>` shebang failed with `/usr/bin/env: bad interpreter: No such file or directory` — breaking essentially every Node/Python/Ruby CLI (e.g. `node_modules/.bin/tsc`) for image-mode consumers. Added `dockerTools.usrBinEnv` (the FHS shim symlinking `/usr/bin/env` to coreutils `env`) to the image package set, alongside the existing `fakeNss` shim
- **`npm install -g` now lands CLIs on PATH in the Nix image** ([#728](https://github.com/vig-os/devcontainer/issues/728))
  - npm's default global prefix was the read-only `nodejs` nix-store path, whose `bin/` is not on `PATH` — so `npm install -g <tool>` reported success but the binary was unresolvable (`command -v <tool>` failed). The image now bakes `NPM_CONFIG_PREFIX=/usr/local` (already on the baked `PATH`) and creates a writable `/usr/local/bin` in the bootstrap layer, so globally installed CLIs resolve on `PATH`
- **`init-workspace --mode direnv` now produces a loadable `justfile`** ([#641](https://github.com/vig-os/devcontainer/issues/641))
  - The scaffolded root `justfile` hard-imported `.devcontainer/justfile.devc` and `.devcontainer/justfile.gh`, but `direnv` mode prunes `.devcontainer/` — so every `just` command (including init-workspace's own final `just sync`) failed to parse in a direnv-mode workspace. Made the two `.devcontainer/` imports optional (`import?`, matching `justfile.project`/`justfile.local`); the `sync` recipe lives in the preserved `justfile.project`, so `just sync` still works in all modes
- **Worktree recipes read agent config from the `.claude/` SSoT** ([#627](https://github.com/vig-os/devcontainer/issues/627))
  - The Cursor→Claude migration swapped the launch command but left `justfile.worktree` reading the removed `.cursor/` tree: a dead `_read_model` helper pointed at `.cursor/agent-models.toml`, and the branch-naming rule passed to `derive-branch-summary` was `.cursor/rules/branch-naming.mdc`. Removed the unused helper and repointed the rule at `.claude/skills/branch-naming/SKILL.md`; trimmed the stale `.cursor/` wording from the sync-manifest comment. Added `worktree-claude-cli.bats` / `test_claude_ssot.py` guards against entrypoints reading removed `.cursor/` config paths
  - `derive-branch-summary` (invoked by `just worktree-start` to name an unlinked branch) still shelled out to the removed `cursor-agent` binary (`agent --print --yolo --trust`); with no test exercising the non-`BRANCH_SUMMARY_CMD` path it slipped through CI. It now drives `claude --print --dangerously-skip-permissions`, and `agent-models.toml` tiers map to claude model aliases (`haiku`/`sonnet`/`opus`) instead of Cursor names (`composer-1.5`/`sonnet-4.5`/`opus-4.6`) so `--model` resolves
- **Integration tests now exercise the freshly-built image, not the published `DEVCONTAINER_VERSION`** ([#701](https://github.com/vig-os/devcontainer/issues/701))
  - The integration suite scaffolded a workspace from the image under test (`TEST_CONTAINER_TAG`) but then brought the devcontainer up from whatever `DEVCONTAINER_VERSION` resolved to (the published `0.3.9`), so it validated fresh scaffolding running inside a stale image. The `devcontainer_up`/`devcontainer_with_sidecar` fixtures now export `DEVCONTAINER_VERSION=TEST_CONTAINER_TAG`; compose reads the shell environment over `.env`, so the scaffolded `docker-compose.yml` resolves to the build under test (and every `devcontainer exec`, which inherits the environment, agrees). Added `test_devcontainer_runs_image_under_test` asserting the running container's image
- **Dev-shell resolves `pymarkdown`'s `pyjson5` `libstdc++` on NixOS without breaking `just` on FHS hosts** ([#698](https://github.com/vig-os/devcontainer/issues/698), [#703](https://github.com/vig-os/devcontainer/issues/703))
  - The `pymarkdown` hook runs from pre-commit's own manylinux-wheel Python env, whose dependency `pyjson5` is a C extension linked against `libstdc++.so.6`; on a NixOS host that library is off the loader path outside an FHS environment, so the hook aborted with `ImportError: libstdc++.so.6` and forced `--no-verify`. Unlike the standalone binaries in [#697](https://github.com/vig-os/devcontainer/issues/697), `pymarkdown` is not in nixpkgs, so the "add to `devTools` + `language: system`" recipe does not apply
  - `mkProjectShell` now appends the Nix C++ runtime (`${stdenv.cc.cc.lib}/lib`, libstdc++) to `LD_LIBRARY_PATH` **only on NixOS** (`[ -e /etc/NIXOS ]`), where it is both required (libstdc++ is off the default loader path) and ABI-safe (the system glibc *is* the Nix glibc). On an FHS host the system loader resolves `libstdc++` and nothing is exported — avoiding the `GLIBC_ABI_DT_X86_64_PLT not found` breakage an unconditional export caused in host `just`/bash recipes (whose `#!/usr/bin/env bash`, plus anything `/etc/ld.so.preload` forces `libstdc++` into, were dragged onto the Nix C++ runtime built against a newer glibc). The dev-shell parity tests are gated to NixOS and an FHS leak-guard (`test_devshell_no_nix_cxx_runtime_leak_on_fhs_host`) was added
- **pre-commit ruff/ruff-format/typos hooks now run on NixOS hosts (sourced from the flake)** ([#697](https://github.com/vig-os/devcontainer/issues/697))
  - The `ruff`, `ruff-format`, and `typos` hooks pulled compiled tools as generic-linux (manylinux) wheels from `astral-sh/ruff-pre-commit` and `crate-ci/typos`; a NixOS host cannot execute those binaries out of the box (no FHS `ld-linux`), forcing `--no-verify` on every local commit
  - Added `ruff` and `typos` to the flake `devTools` SSoT and converted the three hooks to `repo: local` / `language: system` (`ruff check --fix`, `ruff format`, `typos`), so they resolve their tool from the Nix dev-shell like the other local hooks — no host setup needed inside the dev-shell. Hook versions now track `nixpkgs`/`flake.lock` (Renovate `nix` manager) instead of upstream `rev:` pins, consistent with the #625 toolchain consolidation. The scaffolded `assets/workspace/.pre-commit-config.yaml` is `language: system` as well (no upstream-hook decoupling — downstream workspaces resolve the tools from the toolchain baked into the image)
  - Removed `ruff` from the project's uv dependency groups (`pyproject.toml`/`uv.lock`) and repointed `just lint`/`just format` to the flake `ruff` (dropping `uv run`). Otherwise the venv's `ruff` (a manylinux wheel) shadowed the flake `ruff` under `uv run` — which is how the `.githooks/pre-commit` hook and the `just` recipes invoke it — so `ruff` stayed broken on NixOS; the flake is now the single `ruff` source (its `[tool.ruff]` config is unchanged)
  - Declared `PATH` in the devcontainer image's OCI `config.Env`. `buildLayeredImage` symlinks the toolchain into `/bin` but set no PATH; `podman run` injects a default (so it worked), but `docker-compose` / `devcontainer exec` inherit `config.Env` verbatim, leaving the baked toolchain off PATH so `language: system` hooks could not resolve. Added an image test asserting the OCI config declares a PATH containing `/bin`
- **BATS suite no longer fails locally on the Nix toolchain (helper libraries unresolved)** ([#695](https://github.com/vig-os/devcontainer/issues/695))
  - `tests/bats/test_helper.bash` resolved the BATS helper libraries (`bats-support`/`-assert`/`-file`) from `node_modules` (npm) or the now-removed Debian `/usr/lib` path; on the Nix toolchain neither exists locally, so every `.bats` file errored in `setup()` (`Could not find library 'bats-support'`) and all 246 tests failed
  - Added `bats` wrapped with its helper libraries to the flake `devTools` SSoT and exported `BATS_LIB_PATH` in the dev-shell and image, so `bats_load_library` resolves the helpers from the Nix store; simplified `test_helper.bash` to that single path, switched `just test-bats` to the flake-provided `bats`, and removed the now-unused `bats*` npm dependencies. CI provisions BATS from the flake under `provision-via-flake` (the ad-hoc `bats-action` steps now run only for non-flake callers)
- **Host-executed scripts no longer fail on NixOS (non-portable `#!/bin/bash` shebang)** ([#687](https://github.com/vig-os/devcontainer/issues/687))
  - `install.sh`, `assets/workspace/.devcontainer/scripts/initialize.sh`, and `assets/workspace/.devcontainer/scripts/version-check.sh` hardcoded `#!/bin/bash`, which has no `/bin/bash` on NixOS and similar hosts, so they failed to execute (and `just test` aborted). Switched all three to the portable `#!/usr/bin/env bash` (already used by `scripts/init.sh`), which resolves `bash` via `PATH`
- **`allowed-signers` integration test no longer rejects valid ECDSA / security-key SSH keys** ([#688](https://github.com/vig-os/devcontainer/issues/688))
  - `test_allowed_signers_file_exists` only accepted `ssh-ed25519`/`ssh-rsa`, so a valid ECDSA (or FIDO `sk-*`) signing key spuriously failed; the assertion now accepts the full OpenSSH signing key-type set (mirroring the canonical list already used in `test_git_signing_key_configured`), including the `ecdsa-sha2-nistp*` curves and the `sk-ssh-ed25519@openssh.com` / `sk-ecdsa-sha2-nistp256@openssh.com` security-key variants
- **Install-script test suite no longer trips a pytest-10-removal deprecation (class-scoped fixture as instance method)** ([#691](https://github.com/vig-os/devcontainer/issues/691))
  - `TestInstallScriptIntegration.install_workspace` was a class-scoped fixture defined as an instance method, which pytest 9 flags with `PytestRemovedIn10Warning` and pytest 10 removes — a future `pytest` bump would then error at collection and take out the whole install-script suite. Converted it to a `@staticmethod` (it never used `self`), preserving the class-scope "run `install.sh` once per class" behaviour; verified with `-W error::pytest.PytestRemovedIn10Warning`
- **`just build` no longer fails on dev-shell-only podman hosts (missing containers `policy.json`)** ([#685](https://github.com/vig-os/devcontainer/issues/685))
  - On a NixOS host that gets `podman` purely from the flake dev-shell (no `virtualisation.containers` module), no signature-verification `policy.json` exists at `/etc/containers/policy.json` or `~/.config/containers/policy.json`, so `podman load` (`just build`) failed even though `nix build` and the advisory `podman info` check (`just init`) were green
  - `just init` now ensures the user-level `~/.config/containers/policy.json` with the standard permissive default (`{ "default": [ { "type": "insecureAcceptAnything" } ] }`, the same content `containers-common` / the NixOS module ship); the write is idempotent and never overwrites a system or user policy. Documented in `docs/NIX.md`
- **`just init` no longer fails on NixOS hosts (uv downloaded a CPython NixOS cannot execute)** ([#683](https://github.com/vig-os/devcontainer/issues/683))
  - The flake dev-shell carried no Python and let the nixpkgs `uv` fetch a managed CPython — a generic, dynamically-linked ELF a NixOS host cannot execute out of the box (no FHS `ld-linux`) — so `uv sync` (`just init`) aborted on NixOS hosts while FHS hosts were unaffected
  - `mkProjectShell` now pins a Nix store CPython via `UV_PYTHON` and sets `UV_PYTHON_DOWNLOADS=never`, so the dev-shell builds the venv from a store interpreter (patched to the store loader) that runs on both NixOS and FHS hosts instead of a downloaded one
  - CI keeps its managed-download path (`UV_PYTHON_DOWNLOADS_JSON_URL`) and does **not** receive `UV_PYTHON`: the `provision-via-flake` jobs run outside `nix develop` on an FHS runner, where a Nix store interpreter cannot load pre-commit's manylinux-wheel C extensions (`libstdc++.so.6`)
  - Added dev-shell tests asserting `UV_PYTHON_DOWNLOADS=never` and `UV_PYTHON` pinned to a runnable Nix store CPython 3.14
- **Nix image no longer scaffolds dangling, read-only symlinks into a new workspace** ([#664](https://github.com/vig-os/devcontainer/issues/664))
  - The Nix-built image bakes the workspace template as read-only `/nix/store` symlinks (how `buildLayeredImage` represents the layer); `init-workspace.sh` now rsyncs with `--copy-links` and `chmod -R u+w "$WORKSPACE_DIR"`, so a scaffolded workspace gets real, writable files instead of symlinks that dangle on the host (and the placeholder `sed -i` no longer fails on read-only files). No-op on the Debian image
  - Added a static bats guard (scaffold rsync uses `--copy-links`; workspace made writable) and a behavioural step in `nix-image.yml` that scaffolds via the real Nix image and asserts no dangling symlinks — the install/integration suite otherwise only exercises the Debian image
- **`just wt-start` no longer aborts on its helper-CLI prerequisite check** ([#657](https://github.com/vig-os/devcontainer/issues/657))
  - `derive-branch-summary` now handles `-h`/`--help` (prints usage, exits 0) instead of treating the flag as an issue title and failing; the worktree launcher probes availability with `--help`, so the bug blocked worktree creation entirely
- **CONTRIBUTE prerequisites now document the direnv shell hook** ([#633](https://github.com/vig-os/devcontainer/issues/633))
  - The `direnv` prerequisite promised the dev-shell "loads automatically on `cd`" but never documented installing direnv's shell hook (`eval "$(direnv hook bash)"`), the step that behaviour depends on. Without the hook, `direnv allow` still succeeds yet the flake never activates on `cd` and host tooling (e.g. an old system Node) is used with no warning. Documented the hook in the prerequisites table and as a fast-path note, with `nix develop` as the hook-free fallback
- **Workspace python interpreter pointed at the dead `/opt/venv` path** ([#706](https://github.com/vig-os/devcontainer/issues/706))
  - The synced `.vscode/settings.json` rewrote `python.defaultInterpreterPath` to `/opt/venv/bin/python3`, which no longer exists on the Nix image, breaking the VS Code interpreter for downstream projects
  - The interpreter now stays workspace-relative (`${workspaceFolder}/.venv/bin/python3`), matching the `uv`-created `.venv` in the opened project

### Security

- **Nightly vulnix scan hardened against NVD instability; 2026-07 CVE batch triaged** ([#639](https://github.com/vig-os/devcontainer/issues/639))
  - The scan step now survives vulnix's advisory exit codes under the runner's default errexit shell, caches the ~122 MB NVD database on a weekly `actions/cache` key (warm runs fetch only the ~3 MB `modified` feed), retries throttled fetches with backoff, accepts a run only when the findings JSON is valid (a scanner crash previously masqueraded as "whitelisted findings"), and uploads the findings artifact `if: always()`. The pinned `packages.vulnix` patches upstream's hardcoded 10 s NVD fetch timeout to 60 s ([nix-community/vulnix#171](https://github.com/nix-community/vulnix/issues/171))
  - Eight HIGH/CRITICAL CVEs published after the 2026-06-23 baseline (libssh2, socat, libxml2, gzip, fzf, jq) were triaged online against NVD/upstream/nixpkgs branch state and accepted into `.vulnixignore` with staggered 30–60-day expiries: none is fixable by a rev advance today (fixes sit in nixpkgs staging or are unreleased upstream) and none has a realistic attack path in a single-user interactive dev container (details per entry in the register)
- **Bake explicit `substituters`/`trusted-public-keys` instead of `accept-flake-config = true`** ([#773](https://github.com/vig-os/devcontainer/issues/773))
  - The baked `/etc/nix/nix.conf` no longer sets `accept-flake-config = true`, which made any in-container `nix run github:attacker/flake` silently accept that flake's `substituters`/`trusted-public-keys` — a cache-redirection supply-chain trapdoor. The trusted caches are now pinned explicitly (`substituters = https://cache.nixos.org https://vig-os.cachix.org` with their public `trusted-public-keys`) so normal builds still substitute from them, while a foreign flake's `nixConfig` requires a per-invocation `--accept-flake-config`
- **Drop the piscina CVE ignore tied to `cursor-agent`** ([#628](https://github.com/vig-os/devcontainer/issues/628))
  - Removed the `CVE-2026-55388` (piscina) `.trivyignore` entry, which only existed for the now-removed `cursor-agent` CLI
- **vulnix gate fails loud on unscored CVEs and scanner crashes** ([#755](https://github.com/vig-os/devcontainer/issues/755))
  - `vulnix-gate` now blocks on a CVE with no CVSS v3 base score (unknown severity is failed loud, not silently skipped); only sub-threshold *scored* CVEs remain awareness-only
  - The nightly `security-scan` step no longer wraps the vulnix scan in `|| true`: it tolerates only vulnix's scan-ran exit codes (≤ 2) and fails the job on any higher code, so a scanner crash can no longer masquerade as an empty, clean result
- **Hard vulnix CVE gate on the release publish path** ([#753](https://github.com/vig-os/devcontainer/issues/753))
  - The release workflow now runs a `vulnix-gate` job (the same `vulnix-gate` / `.vulnixignore` check as the nightly `security-scan`, built from the finalized release commit's image closure) that the `publish` job `needs:`, so a release can no longer ship an image carrying an unexcepted HIGH/CRITICAL CVE that nightly vulnix would have blocked. Previously the only CVE gate on the publish path was the per-arch Trivy step, which is largely dark on a Nix image. Wired into the rollback trigger alongside the other pre-publish jobs (Refs [#639](https://github.com/vig-os/devcontainer/issues/639))

## [0.3.9](https://github.com/vig-os/devcontainer/releases/tag/0.3.9) - 2026-06-23

### Fixed

- **Stop promote-release cleanup from orphaning RC draft pre-releases** ([#623](https://github.com/vig-os/devcontainer/issues/623))
  - The cleanup step deleted RC draft pre-releases with `gh release delete <tag>`, which cannot resolve a draft, then deleted the git RC tag anyway — stranding the draft and making it undiscoverable on later runs (the loop was seeded from git tags)
  - Cleanup now enumerates RC draft pre-releases from the releases list, deletes them by release id, removes a git RC tag only when no release is attached, and fails loudly if any RC draft survives — also reclaiming drafts whose tag was already removed by an earlier partial run

## [0.3.8](https://github.com/vig-os/devcontainer/releases/tag/0.3.8) - 2026-06-22

### Fixed

- **Prevent prepare-release from branching `release/X.Y.Z` at the pre-freeze dev SHA** ([#617](https://github.com/vig-os/devcontainer/issues/617))
  - The "Create release branch from dev" step now polls dev until it advances past the captured pre-freeze SHA before branching, and hard-fails if it never does, closing a read-after-write race that could create a release branch missing the `## [X.Y.Z] - TBD` freeze
- **Make smoke-test dispatch idempotent across candidate→final on one base version** ([#612](https://github.com/vig-os/devcontainer/issues/612))
  - `prepare-changelog finalize` is now a no-op when the version heading is already dated, instead of erroring
  - `prepare-changelog prepare` folds an existing same-version heading back into a single `## [X.Y.Z] - TBD` section instead of stacking a duplicate
  - New `prepare-changelog reset-version <version>` command reverts a dated heading back to `- TBD` (idempotent); the smoke-test dispatch template runs it at dispatch start and scopes its deploy-seed check to the `Unreleased` section
- **Fix release PR body truncation when changelog bullets quote a version heading** ([#620](https://github.com/vig-os/devcontainer/issues/620))
  - The "Extract CHANGELOG content for PR body" step now anchors its `sed` range to start-of-line headings, so an inline backtick-quoted heading inside a bullet no longer ends the range early

## [0.3.7](https://github.com/vig-os/devcontainer/releases/tag/0.3.7) - 2026-06-22

### Changed

- **Consolidate Renovate dependency updates (588, 589, 606, 607)** ([#588](https://github.com/vig-os/devcontainer/pull/588), [#589](https://github.com/vig-os/devcontainer/pull/589), [#606](https://github.com/vig-os/devcontainer/pull/606), [#607](https://github.com/vig-os/devcontainer/pull/607))
  - Update `actions/checkout` to `v7.0.0`, `taiki-e/install-action` digest to `ab08a3b`, `astral-sh/setup-uv` to `0.11.23`, and the `aquasecurity/trivy-action` scanner to `v0.71.2`
  - Bump Python deps: `pytest` 9.1.1, `ruff` 0.15.18 (root); `numpy` 2.5.0, `scipy` 1.18.0 (workspace template); lockfile refreshed

### Fixed

- **Prune RC draft pre-releases in promote cleanup** ([#600](https://github.com/vig-os/devcontainer/issues/600))
  - Cleanup now deletes `X.Y.Z-rcN` draft pre-releases (and their now-orphaned tags); guarded to never touch published releases

### Security

- **Consolidate container-image vulnerability scanning to a single source of truth** ([#604](https://github.com/vig-os/devcontainer/issues/604))
  - PR CI Trivy is now a blocking gate only (fail on fixable HIGH/CRITICAL) and no longer uploads SARIF to the Security tab
  - The nightly scheduled scan of the published `:latest` image (`container-image-latest`) is now the single authoritative scan for the GitHub Security tab, ending duplicate/stale alert categories
  - Dismissed orphaned `container-image-scheduled` and stale `container-image` code-scanning alerts that could no longer auto-close

## [0.3.6](https://github.com/vig-os/devcontainer/releases/tag/0.3.6) - 2026-06-19

### Changed

- **Migrate `actions/create-github-app-token` to `client-id`** ([#576](https://github.com/vig-os/devcontainer/issues/576))
  - Replace deprecated `app-id` input with `client-id` across root, workspace template, and smoke-test workflows
  - Requires org-level `COMMIT_APP_CLIENT_ID` and `RELEASE_APP_CLIENT_ID` secrets (GitHub App Client ID, not numeric App ID)
- **Consolidate Renovate dependency updates (586–589)** ([#586](https://github.com/vig-os/devcontainer/pull/586), [#587](https://github.com/vig-os/devcontainer/pull/587), [#588](https://github.com/vig-os/devcontainer/pull/588), [#589](https://github.com/vig-os/devcontainer/pull/589))
  - Bump `python:3.14-slim-bookworm` base image to multi-arch index digest `sha256:7e2f304…`
  - Update `taiki-e/install-action` digest to `bafb217`, `astral-sh/setup-uv` to `0.11.21`, and other GitHub Actions minor/patch versions
  - Bump `requires-python` to `==3.14.6` and Python deps: `pytest` 9.1.0, `ruff` 0.15.17, `github-backup` 0.63.0 (lockfile refreshed)

### Fixed

- **Smoke-test `prepare-release` failed on empty Unreleased section** ([#597](https://github.com/vig-os/devcontainer/issues/597))
  - The smoke-test fixture has no hand-authored changelog entries, so each release freeze left `## Unreleased` empty and the downstream `prepare-release` gate rejected it ("Unreleased section has no entries")
  - The deploy step in `repository-dispatch.yml` now seeds a deploy entry into `## Unreleased` when it is empty, so the smoke-test release pipeline can always proceed
- **`sync-main-to-dev` could silently drop the fresh `## Unreleased` scaffold** ([#590](https://github.com/vig-os/devcontainer/issues/590))
  - `prepare-release` no longer strips `## Unreleased` from the release branch, so `main` keeps an empty `## Unreleased` above the dated release (matching `dev`)
  - With the section present on both branches it is stable common context in the `main`↔`dev` merge base, so the sync merge preserves it cleanly instead of resolving in `main`'s favour and dropping it
  - Applied to both the canonical workflow and the workspace template so adopters (e.g. `part-registry`) inherit the fix
- **`devcontainer-upgrade` / install URL 404s** ([#591](https://github.com/vig-os/devcontainer/issues/591))
  - Replace the unhosted `vig-os.github.io/devcontainer/install.sh` Pages URL with the canonical `raw.githubusercontent.com/vig-os/devcontainer/main/install.sh` already used in `README.md`
  - Pipe the installer to `bash` instead of `sh` (the script has a `#!/bin/bash` shebang and uses bashisms), matching the canonical form
  - Fixes the actual `just devcontainer-upgrade` host command plus error hints, the version-check upgrade nag, smoke-test install docs, and `install.sh` usage/`--help` output

- **GHCR RC artifacts never pruned after promote-release** ([#583](https://github.com/vig-os/devcontainer/issues/583))
  - Switch GHCR package-version deletes to `GITHUB_TOKEN` with repo Admin on the `devcontainer` package (one-time Manage Actions access grant)
  - Replace blanket `sha256-*` deletion with digest-aware selection that prunes RC images and matching RC cosign signatures only
  - Fail the cleanup step loudly when deletes fail or RC tags remain (job still uses `continue-on-error`)

## [0.3.5](https://github.com/vig-os/devcontainer/releases/tag/0.3.5) - 2026-06-10

### Changed

- **Consolidate Renovate dependency updates** ([#550](https://github.com/vig-os/devcontainer/issues/550))
  - Python 3.12 → 3.14.5 (`Containerfile`, `requires-python`, and lockfile)
  - CI runners `ubuntu-22.04` → `24.04` and Node.js 22 → 24
  - GitHub Actions major bumps: `setup-node` v6, `setup-uv` v8, `github-script` v9
  - SHA-pinned digest updates for checkout, codeql, create-github-app-token, and taiki-e/install-action
  - Pin Python, npm, and workspace template dependencies to exact versions ([#530](https://github.com/vig-os/devcontainer/issues/530))
  - `@devcontainers/cli` 0.87.0 ([#538](https://github.com/vig-os/devcontainer/issues/538))

- **Bump expected tool versions in image tests**
  - `gh` 2.92 → 2.93, `just` 1.50 → 1.52, `cargo-binstall` 1.18 → 1.20 to match latest upstream releases

- **Consolidate Renovate dependency updates (553–556)** ([#553](https://github.com/vig-os/devcontainer/issues/553), [#554](https://github.com/vig-os/devcontainer/issues/554), [#555](https://github.com/vig-os/devcontainer/issues/555), [#556](https://github.com/vig-os/devcontainer/issues/556))
  - Pin `pytest` to 9.0.3, bump `pytest-cov` to 7.1.0, `rich` to 15.0.0
  - Bump `github-backup` to 0.62.1, `pre-commit` to 4.6.0, `ruff` to 0.15.16, `pip-licenses` to 5.5.5
  - Bump expected `pre-commit` version in image tests to 4.6
  - Bump `actions/dependency-review-action` to v5.0.0

### Fixed

- **Renovate PR CI gates expired or broken** ([#550](https://github.com/vig-os/devcontainer/issues/550))
  - Renovate changelog workflow now runs under `bash` so `set -euo pipefail` works inside the container
  - Taplo lint hook no longer fetches remote schema catalogs (fetch started failing in taplo 0.10)
  - Renewed dependency-review allow-list exception for bats-file false positive (`GHSA-wvrr-2x4r-394v`)

- **Image tests red on stale cargo-binstall pin** ([#557](https://github.com/vig-os/devcontainer/issues/557))
  - Bump expected `cargo-binstall` to 1.20 to match the latest upstream release the image installs

- **arm64 release build failed with "exec format error"** ([#578](https://github.com/vig-os/devcontainer/issues/578))
  - Restore the multi-arch index digest for `python:3.14-slim-bookworm` (`sha256:a9bee155…`); the previous bump pinned the amd64-only child manifest, so the arm64 build pulled an amd64 image and the first `RUN` died with `exec /bin/sh: exec format error`
  - Document in `Containerfile` that manual base-image pins must use the index digest, never a per-platform child manifest

### Security

- **Accept Debian won't-fix LOW CVEs in .trivyignore** ([#566](https://github.com/vig-os/devcontainer/issues/566))
  - Document 78 unfixed LOW Debian OS-package CVEs from the next-release image with shared risk note and 2026-12-01 expiration
  - Add `check-expirations` utility with pre-commit and CI enforcement so expired `.trivyignore` entries fail the pipeline
  - Security tab LOW count drops after the next release refreshes `:latest`

- **Bump base image digest and clear fixable OS-package CVEs** ([#565](https://github.com/vig-os/devcontainer/issues/565))
  - Keep `python:3.14-slim-bookworm` pinned to its multi-arch index digest (`sha256:a9bee155…`)
  - Retain targeted `libgnutls30=3.7.9-2+deb12u7` upgrade (base ships `deb12u6`; fixable GnuTLS CVEs require `deb12u7`)
  - CI Trivy gate passes with zero fixable HIGH/CRITICAL OS findings after rebuild

- **Patch fixable OpenSSL HIGH CVE blocking the 0.3.5 release** ([#580](https://github.com/vig-os/devcontainer/issues/580))
  - Targeted `libssl3`/`openssl` upgrade to `3.0.20-1~deb12u2` (base ships `deb12u1`); clears `CVE-2026-45447` flagged by the release Trivy gate

- **Refresh bundled gh and uv to clear Go and Rust CVEs** ([#564](https://github.com/vig-os/devcontainer/issues/564))
  - Fresh image build pulls latest `gh` v2.93.0 and `uv` v0.11.19, clearing all bundled-tool HIGH findings except one awaiting upstream
  - `uv`/`uvx` Rust crate CVEs (including `rustls-webpki` GHSA-82j2-j2ch-gfr8) no longer reported after rebuild
  - Remaining `gh` Go-stdlib HIGH (CVE-2026-42504) kept in `.trivyignore` until `gh` ships a Go 1.26.4 rebuild

- **Update pytest to v9.0.3** ([#528](https://github.com/vig-os/devcontainer/issues/528))
  - Security patch for pytest dependency bump

- **Remediate nightly scan gate failures on :latest** ([#549](https://github.com/vig-os/devcontainer/issues/549))
  - Patched `libgnutls30` to `3.7.9-2+deb12u7` for fixable GnuTLS CVEs (retained across the 3.14 base rebase; see #565)

- **Resolve repo-owned workflow security findings** ([#562](https://github.com/vig-os/devcontainer/issues/562))
  - Split Renovate changelog automation into read-only `pull_request` build + privileged `workflow_run` commit, removing `pull_request_target` and PR-head checkout under elevated permissions (Scorecard `DangerousWorkflowID`)
  - Add GitHub Actions to CodeQL language matrix so stale `actions/missing-workflow-permissions` alerts auto-close on the next default-branch run
  - Add explicit `permissions:` to workspace `release-extension.yml` template; downstream smoke-test updates flow through release re-sync
  - Document accepted OpenSSF Scorecard posture (Fuzzing, CII) and verified branch-protection rulesets in `SECURITY.md`

- **Update vulnerable Python dependencies** ([#563](https://github.com/vig-os/devcontainer/issues/563))
  - Bump `urllib3` 2.7.0, `requests` 2.34.2, `idna` 3.18, `Pygments` 2.20.0 in the repo lockfile
  - Constrain workspace-template jupyter stack to patched versions (`notebook` 7.5.6, `jupyterlab` 4.5.7, `jupyter-server` 2.18.0, `mistune` 3.2.1)

- **Add downstream SECURITY.md template and close smoke-test Scorecard gaps** ([#568](https://github.com/vig-os/devcontainer/issues/568))
  - Add `assets/workspace/SECURITY.md` so generated and smoke-test repos ship a security policy (clears Scorecard `SecurityPolicyID` on the next release re-sync)
  - Document `FuzzingID` and `CIIBestPracticesID` as accepted won't-fix posture in the template policy
  - Document smoke-test-specific accepted findings (branch-protection, code-review, pinned `download-then-run`) in the `assets/smoke-test/` overlay, accepted because the deploy-validation repo runs fully unattended

## [0.3.4](https://github.com/vig-os/devcontainer/releases/tag/0.3.4) - 2026-04-29

### Added

- **Renovate config validation on pull requests** ([#520](https://github.com/vig-os/devcontainer/issues/520))
  - Workflow discovers tracked `renovate*.json` files (excluding `assets/workspace/renovate.json`, whose `extends` uses an unresolved template placeholder) and runs `renovate-config-validator --strict` on the rest when renovate JSON changes
  - `just test-renovate` recipe mirrors the workflow locally and is included in `just test`

### Changed

- **Bump expected tool versions in image tests**
  - `gh` 2.89 → 2.92, `just` 1.49 → 1.50, `cargo-binstall` 1.17 → 1.18 to match the latest upstream releases the image now installs

### Fixed

- **Renovate preset blocked all dependency updates** ([#520](https://github.com/vig-os/devcontainer/issues/520))
  - Split Python `packageRules` so `matchUpdateTypes` and `rangeStrategy` are not combined in one rule; rename `baseBranches` to `baseBranchPatterns`
  - Remove invalid `uv` from `enabledManagers` (`pep621` continues to handle `pyproject.toml` and `uv.lock`)

## [0.3.3](https://github.com/vig-os/devcontainer/releases/tag/0.3.3) - 2026-04-10

### Added

- **Renovate changelog automation** ([#506](https://github.com/vig-os/devcontainer/issues/506))
  - `renovate-changelog-pr` CLI tool parses Renovate PR metadata and inserts Keep-a-Changelog entries under `## Unreleased`
  - `renovate-changelog` workflow runs on `pull_request_target` for `renovate[bot]` PRs in both upstream and workspace template
- **Devcontainer image version pinning** ([#509](https://github.com/vig-os/devcontainer/issues/509))
  - `.vig-os` file at repo root declares `DEVCONTAINER_VERSION` as the single source of truth for CI container image tags
  - `resolve-image` composite action resolves the image tag and validates it exists in GHCR
- **`GITHUB_REPOSITORY` resolution for workspace init** ([#509](https://github.com/vig-os/devcontainer/issues/509))
  - `parse-github-remote-lib.sh` extracts `owner/repo` from HTTPS, SSH, and `git@` GitHub URLs
  - `install.sh` gains `--repo` flag; `init-workspace.sh` replaces `{{GITHUB_REPOSITORY}}` in workspace template files

### Changed

- **Switch from Dependabot to Renovate** ([#509](https://github.com/vig-os/devcontainer/issues/509))
  - Replace `.github/dependabot.yml` with `renovate.json` and shared `renovate-default.json` preset
  - Renovate covers all ecosystems previously tracked (github-actions, pip, npm, docker) plus template directories not reachable by Dependabot
- **Sync workflows run in devcontainer image** ([#509](https://github.com/vig-os/devcontainer/issues/509))
  - `sync-issues` and `sync-main-to-dev` use `resolve-image` and run inside the pinned devcontainer, removing the `setup-env` composite action dependency and the inlined retry helper
  - `sync-main-to-dev` creates sync branches via `git push` instead of the GitHub refs API
- **Smoke-test dispatch triggers promote-release for final releases** ([#511](https://github.com/vig-os/devcontainer/issues/511))
  - Final releases dispatch downstream `promote-release.yml` instead of merging the release PR directly, publishing the draft GitHub Release and satisfying the upstream promote-time downstream gate
  - RC releases wait for release PR required checks but no longer merge the PR to `main`

### Removed

- **Dependabot configuration** ([#509](https://github.com/vig-os/devcontainer/issues/509))
  - Delete `.github/dependabot.yml` and `assets/workspace/.github/dependabot.yml`

### Fixed

- **Promote-release draft release validation** ([#507](https://github.com/vig-os/devcontainer/issues/507))
  - Use the paginated releases list API with jq instead of `GET /releases/tags/{tag}`, which returns 404 for draft releases
  - Apply the same release lookup for RC git tag cleanup in upstream and workspace `promote-release.yml`
- **Promote-release validate job cannot see draft releases** ([#517](https://github.com/vig-os/devcontainer/issues/517))
  - Elevate `validate` job permissions to `contents: write` so the token has push-level access required by the GitHub API to list draft releases
  - Use `github.token` instead of the release app token for the draft release check in workspace `promote-release.yml`

### Security

- **Nightly Trivy gate remediation (OpenSSL, gh, typos)** ([#512](https://github.com/vig-os/devcontainer/issues/512))
  - Pin `python:3.12-slim-bookworm` to current digest and add targeted `libssl3`/`openssl` upgrade to `3.0.19-1~deb12u2` (CVE-2026-28390, CVE-2026-31790)
  - Refresh `.trivyignore`: drop resolved gh/docker-cli and gRPC entries; add Go stdlib and typos-related suppressions plus `jwt-token` false positive
  - Suppress unfixable base-image CVEs: ncurses (CVE-2025-69720), SQLite (CVE-2025-7458), systemd (CVE-2026-29111), zlib/minizip (CVE-2023-45853)

## [0.3.2](https://github.com/vig-os/devcontainer/releases/tag/0.3.2) - 2026-04-08

### Added

- **Downstream `promote-release.yml` workspace template** ([#463](https://github.com/vig-os/devcontainer/issues/463))
  - Add `assets/workspace/.github/workflows/promote-release.yml` as the counter-party to root `promote-release.yml`: validate draft release and release PR, publish the release, merge to `main`, best-effort git RC tag cleanup (no GHCR/cosign/smoke-test gate)
  - Document in `docs/DOWNSTREAM_RELEASE.md` and align `docs/RELEASE_CYCLE.md` Phase 5 for consumer vs upstream paths
- **Optional draft pre-release for downstream release candidates** ([#463](https://github.com/vig-os/devcontainer/issues/463))
  - Workspace `release.yml` adds `create-release` (`workflow_dispatch`, default `false`); `release-publish.yml` creates a draft GitHub pre-release only when set for `candidate` runs
  - Smoke-test `repository-dispatch.yml` passes `create-release=true` when triggering downstream `release.yml`
  - `just publish-candidate` forwards `create-release` in `justfile.gh` and the workspace template copy

### Changed

- **RELEASE_APP permissions and GHCR cleanup token model** ([#463](https://github.com/vig-os/devcontainer/issues/463))
  - Document Packages read/write on the org for `promote-release` cleanup, align the app table in `docs/RELEASE_CYCLE.md`, and explain why cleanup uses the GitHub App token instead of `GITHUB_TOKEN`
- **Promote-release cleans up stale RC artifacts after merge** ([#463](https://github.com/vig-os/devcontainer/issues/463))
  - Best-effort job deletes GHCR package versions for `${VERSION}-rc*` and `sha256-*`-only orphans, and deletes remote git RC tags for that base version when no GitHub Release exists; does not fail the workflow on error
- **Downstream release helper recipes via GitHub justfile import** ([#373](https://github.com/vig-os/devcontainer/issues/373))
  - Move `prepare-release`, `finalize-release`, `publish-candidate`, and `reset-changelog` into `justfile.gh` so downstream workspace templates expose these release helpers by default
  - Keep root recipe availability (including `pull`) through `import 'justfile.gh'` while consolidating release helper ownership in the GitHub-focused recipe file; the workspace template copy omits the `pull` recipe
- **Split final release into publish and promote phases** ([#456](https://github.com/vig-os/devcontainer/issues/456))
  - Final `release.yml` publishes versioned GHCR tags and a draft GitHub Release but no longer updates `:latest`
  - New `promote-release.yml` runs after downstream smoke-test publishes its final release: updates `:latest`, publishes the draft release, merges the release PR to `main`
  - Add `just promote-release` in `justfile.gh` (and workspace template copy)
- **Smoke-test dispatch fails fast when deploy PR checks fail** ([#381](https://github.com/vig-os/devcontainer/issues/381))
  - `wait-deploy-merge` in `assets/smoke-test/.github/workflows/repository-dispatch.yml` exits as soon as all required checks have completed with failures instead of waiting for the merge poll timeout (`gh pr checks --required`)
- **Scheduled security scan pulls GHCR `:latest` instead of rebuilding** ([#461](https://github.com/vig-os/devcontainer/issues/461))
  - Runs nightly at 05:00 UTC, pulls the published image, gates on fixable HIGH/CRITICAL vulnerabilities, auto-creates a deduplicated GitHub issue on failure, and uploads SARIF under `container-image-latest`
- **Dependabot dependency update batch** ([#474](https://github.com/vig-os/devcontainer/pull/474))
  - Bump `github/codeql-action` from `4.34.1` to `4.35.1`
  - Bump `sigstore/cosign-installer` from `4.1.0` to `4.1.1`
- **Dependabot dependency update batch** ([#488](https://github.com/vig-os/devcontainer/pull/488), [#489](https://github.com/vig-os/devcontainer/pull/489))
  - Bump `@devcontainers/cli` from `0.84.1` to `0.85.0`
  - Bump `docker/login-action` from `4.0.0` to `4.1.0`
- **Simplify `just pull` in `justfile.gh`** ([#482](https://github.com/vig-os/devcontainer/issues/482))
  - Pull `ghcr.io/vig-os/devcontainer` by tag; drop redundant shell fallback, per-recipe `repo` argument, and unused `REGISTRY_TEST` TLS path (imported `justfile.gh` cannot reference root `repo`)
- **prepare-changelog finalize adds GitHub release link to version headings** ([#496](https://github.com/vig-os/devcontainer/issues/496))
  - `finalize_release_date` writes `## [X.Y.Z](https://github.com/owner/repo/releases/tag/X.Y.Z) - date`; repository slug comes from `GITHUB_REPOSITORY` (set in Actions) or from `prepare-changelog finalize ... --github-repository owner/repo`
  - `unprepare` recognizes linked `## [semver](url) - …` headings

### Removed

- **One-time GHCR/git RC prune script** ([#463](https://github.com/vig-os/devcontainer/issues/463))
  - Remove `scripts/prune-ghcr-tags.sh`; RC and `sha256-*` orphan cleanup remains in root `promote-release.yml`
- **Downstream RC pre-release gate from release validate job** ([#463](https://github.com/vig-os/devcontainer/issues/463))
  - Removed dead `if: false` steps from `release.yml`; downstream final release is verified only in `promote-release.yml` before promote
- **Nightly full CI schedule from `ci.yml`** ([#492](https://github.com/vig-os/devcontainer/issues/492))
  - Remove the `schedule` trigger and schedule-only checkout overrides; CI remains on pull requests and `workflow_dispatch` only
  - Nightly GHCR `:latest` scan in `security-scan.yml` is unchanged

### Fixed

- **Prepare-release changelog commits silently skipped due to FILE_PATHS delimiter mismatch** ([#483](https://github.com/vig-os/devcontainer/issues/483))
  - Change `FILE_PATHS` from space-separated to comma-separated in all `commit-action` steps of `prepare-release.yml` so the action correctly commits both `CHANGELOG.md` and `assets/workspace/.devcontainer/CHANGELOG.md`
  - Join finalization changed files with commas in `release.yml` (`Collect finalization files`) so `commit-action` receives multiple paths correctly
- **`publish-candidate` recipe sends unknown `create-release` input** ([#479](https://github.com/vig-os/devcontainer/issues/479))
  - Remove `create-release` parameter and `-f` flag from upstream `justfile.gh`; the input was added to the downstream workflow only but the recipe was updated in both places
- **Image tests expect current `just` minor** ([#479](https://github.com/vig-os/devcontainer/issues/479))
  - Align `EXPECTED_VERSIONS["just"]` with the latest `just` release installed by the Containerfile (1.49.x)
- **Git commit now falls back to nano when editor config is unusable** ([#383](https://github.com/vig-os/devcontainer/issues/383))
  - `setup-git-conf.sh` now validates the effective Git editor and sets `core.editor=nano` only when the configured editor is missing or invalid in-container
  - Add integration regression coverage to ensure invalid editor settings are corrected during setup
- **Release finalize no longer races sync-issues; CHANGELOG TBD verified after reset** ([#455](https://github.com/vig-os/devcontainer/issues/455))
  - Run `sync-issues` after capturing finalize SHA so downstream build/publish use the finalized commit
  - Fail finalize if `CHANGELOG.md` still contains `## [version] - TBD` after `git reset --hard`
- **generate-docs pre-commit runs when CHANGELOG.md changes** ([#455](https://github.com/vig-os/devcontainer/issues/455))
  - Keeps README “Latest Version” and other generated docs aligned with the changelog
- **prepare-release tolerates GitHub API ref propagation and reliable CHANGELOG rollback** ([#453](https://github.com/vig-os/devcontainer/issues/453))
  - Poll until the new release branch ref resolves before `commit-action` commits to it
  - Fetch dev `CHANGELOG.md` by resolved commit SHA during rollback so Contents API staleness does not skip the rollback commit
- **sync-main-to-dev sync job no longer depends on dev's setup-env** ([#459](https://github.com/vig-os/devcontainer/issues/459))
  - Inline the same `retry` shell helper used by `setup-env` so the job works when `main`'s workflow expects helpers not yet on `dev`
- **CI container build avoids shared-runner Docker Hub rate limits** ([#473](https://github.com/vig-os/devcontainer/issues/473))
  - `build-image` logs in to `docker.io` before `setup-buildx-action` when `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN` secrets are set; `ci.yml` and `release.yml` pass them
  - Omitting secrets (e.g. forks) keeps prior anonymous-pull behavior
- **Release finalize commit blocked by Release protection ruleset** ([#487](https://github.com/vig-os/devcontainer/issues/487))
  - Generate a dedicated Commit App token (`COMMIT_APP_ID`) for the `commit-action` step in the `finalize` job of `release.yml`, matching the pattern used by `prepare-release.yml` and other workflows; the previous Release App token lacked ruleset bypass
- **Release finalize installs just for doc generation** ([#494](https://github.com/vig-os/devcontainer/issues/494))
  - Remove `install-just: 'false'` from the finalize job `setup-env` step so `docs/generate.py` can run `just --list`
  - `get_just_help()` exits non-zero on failure instead of writing placeholder content into generated docs
- **Release rollback and CI `retry` exit codes** ([#500](https://github.com/vig-os/devcontainer/issues/500))
  - `retry` shell helper now propagates the command's non-zero exit code when all attempts fail
  - Release rollback creates a fast-forward revert commit via the Git API instead of force-pushing, compatible with branch protection on `release/*`
  - Rollback Git Data API steps authenticate with the Commit app token (same as finalize) so protected `release/*` ref updates are not blocked
  - Canonical `retry()` implementation lives in `.github/scripts/retry.sh`; `setup-env` and BATS source it so CI and tests stay aligned (`sync-main-to-dev.yml` keeps an inline copy documented as in sync)
- **Release rollback restores release PR body after finalize** ([#502](https://github.com/vig-os/devcontainer/issues/502))
  - `rollback` job in `release.yml` restores the PR description from pre-finalization `CHANGELOG.md` (TBD / prepare-release format) using RELEASE_APP when `release_kind` is final, after branch rollback; failure issue and job summary report the step outcome
- **Final release notes extraction after linked changelog headings** ([#504](https://github.com/vig-os/devcontainer/issues/504))
  - Publish job `awk` matches `## [VERSION]` prefix so finalized `## [X.Y.Z](url) - date` headings produce GitHub Release notes (regression after prepare-changelog linked headings in #496)

### Security

- **Nightly vulnerability gate for published container image** ([#461](https://github.com/vig-os/devcontainer/issues/461))
  - Scheduled security scan now fails on fixable HIGH/CRITICAL CVEs and auto-files a GitHub issue, replacing the previous non-blocking weekly scan

## [0.3.1](https://github.com/vig-os/devcontainer/releases/tag/0.3.1) - 2026-03-26

### Added

- **Split downstream release workflow with project-owned extension hook** ([#326](https://github.com/vig-os/devcontainer/issues/326))
  - Add local `workflow_call` release phases (`release-core.yml`, `release-publish.yml`) and a lightweight `release.yml` orchestrator in `assets/workspace/.github/workflows/`
  - Add `release_kind` support with candidate mode (`X.Y.Z-rcN`) and final mode (`X.Y.Z`) in downstream release workflows
  - Candidate mode now auto-computes the next RC tag, skips CHANGELOG finalization/sync-issues, and publishes a GitHub pre-release
  - Add project-owned `release-extension.yml` stub and preserve it during `init-workspace.sh --force` upgrades
  - Add `validate-contract` composite action for single-source contract version validation
  - Add downstream release contract documentation and GHCR extension example in `docs/DOWNSTREAM_RELEASE.md`
- **`jq` in devcontainer image** ([#425](https://github.com/vig-os/devcontainer/issues/425))
  - Install the `jq` CLI in the GHCR image so containerized workflows (e.g. `release-core` validate / downstream Release Core) can pipe JSON through `jq`

### Changed

- **Dependabot dependency update batch** ([#302](https://github.com/vig-os/devcontainer/pull/302), [#303](https://github.com/vig-os/devcontainer/pull/303), [#305](https://github.com/vig-os/devcontainer/pull/305), [#306](https://github.com/vig-os/devcontainer/pull/306), [#307](https://github.com/vig-os/devcontainer/pull/307), [#308](https://github.com/vig-os/devcontainer/pull/308), [#309](https://github.com/vig-os/devcontainer/pull/309))
  - Bump `@devcontainers/cli` from `0.81.1` to `0.84.0` and `bats-assert` from `v2.2.0` to `v2.2.4`
  - Bump GitHub Actions: `actions/download-artifact` (`4.3.0` -> `8.0.1`), `actions/github-script` (`7.1.0` -> `8.0.0`), `actions/attest-build-provenance` (`3.0.0` -> `4.1.0`), `actions/checkout` (`4.3.1` -> `6.0.2`)
  - Bump release workflow action pins: `sigstore/cosign-installer` (`4.0.0` -> `4.1.0`) and `anchore/sbom-action` (`0.22.2` -> `0.23.1`)
- **Dependabot dependency update batch** ([#314](https://github.com/vig-os/devcontainer/pull/314), [#315](https://github.com/vig-os/devcontainer/pull/315), [#316](https://github.com/vig-os/devcontainer/pull/316), [#317](https://github.com/vig-os/devcontainer/pull/317))
  - Bump GitHub Actions: `actions/attest-sbom` (`3.0.0` -> `4.0.0`), `actions/upload-artifact` (`4.6.2` -> `7.0.0`), `actions/create-github-app-token` (`2.2.1` -> `3.0.0`)
  - Bump `docker/login-action` from `3.7.0` to `4.0.0`
  - Bump `just` minor version from `1.46` to `1.47`
- **Node24-ready GitHub Actions pin refresh for shared composite actions** ([#321](https://github.com/vig-os/devcontainer/issues/321))
  - Update Docker build path pins in `build-image` (`docker/setup-buildx-action`, `docker/metadata-action`, `docker/build-push-action`) to Node24-compatible releases
  - Set `setup-env` default Node runtime to `24` and upgrade `actions/setup-node`
  - Align test composite actions with newer pins (`actions/checkout`, `actions/cache`, `actions/upload-artifact`)
- **Smoke-test dispatch payload now carries source run traceability metadata** ([#289](https://github.com/vig-os/devcontainer/issues/289))
  - Candidate release dispatches now include source repo/workflow/run/SHA metadata plus a deterministic `correlation_id`
  - Smoke-test dispatch receiver logs normalized source context, derives source run URL when possible, and writes it to workflow summary output
  - Release-cycle docs now define required vs optional dispatch payload keys and the future callback contract path for `publish-candidate`
- **Smoke-test repository dispatch now runs for final releases too** ([#173](https://github.com/vig-os/devcontainer/issues/173))
  - `release.yml` now triggers the existing smoke-test dispatch contract for both `candidate` and `final` release kinds
  - Final release summaries and release-cycle documentation now reflect dispatch behavior for both release modes
- **Workspace CI templates now use a single container-based workflow** ([#327](https://github.com/vig-os/devcontainer/issues/327))
  - Consolidate `assets/workspace/.github/workflows/ci.yml` as the canonical CI workflow and remove the obsolete `ci-container.yml` template
  - Extract reusable `assets/workspace/.github/actions/resolve-image` and run workspace release tests in the same containerized workflow model
  - Update smoke-test and release-cycle documentation to reference the single CI workflow contract
- **Final release now requires downstream RC pre-release gate** ([#331](https://github.com/vig-os/devcontainer/issues/331))
  - Add upstream final-release validation that requires a downstream GitHub pre-release for the latest published RC tag
  - Move smoke-test dispatch to a dedicated release job and include `release_kind` in the dispatch payload
  - Add downstream `repository-dispatch.yml` template that runs smoke tests and creates pre-release/final release artifacts
- **Ship changelog into workspace payload and smoke-test deploy root** ([#333](https://github.com/vig-os/devcontainer/issues/333))
  - Sync canonical `CHANGELOG.md` into both workspace root and `.devcontainer/` template paths
  - Smoke-test dispatch now copies `.devcontainer/CHANGELOG.md` to repository root so deploy output keeps a root changelog
- **Final release now publishes a GitHub Release with finalized notes** ([#310](https://github.com/vig-os/devcontainer/issues/310))
  - Add a final-only publish step in `.github/workflows/release.yml` that creates a GitHub Release for `X.Y.Z`
  - Source GitHub Release notes from the finalized `CHANGELOG.md` section and fail the run if notes extraction or release publishing fails
- **Release dispatch and publish ordering hardened for 0.3.1** ([#336](https://github.com/vig-os/devcontainer/issues/336))
  - Make smoke-test dispatch fire-and-forget in `.github/workflows/release.yml` and decouple rollback from downstream completion timing
  - Add bounded retries to the final-release downstream RC pre-release gate API check
  - Move final GitHub Release creation to the end of publish so artifact publication/signing completes before release object creation
  - Add concurrency control to `assets/smoke-test/.github/workflows/repository-dispatch.yml` to prevent overlapping dispatch races
  - Handle smoke-test dispatch failures with a targeted issue while avoiding destructive rollback after publish artifacts are already released
- **Redesigned smoke-test dispatch release orchestration** ([#358](https://github.com/vig-os/devcontainer/issues/358))
  - Replace premature `publish-release` behavior with full downstream orchestration: deploy-to-dev merge gate, `prepare-release.yml`, release PR readiness/approval, and `release.yml` dispatch polling
  - Add upstream failure issue reporting with job-phase results and cleanup guidance when dispatch orchestration fails
- **Smoke-test release orchestration now runs as two phases** ([#402](https://github.com/vig-os/devcontainer/issues/402))
  - Keep `repository-dispatch.yml` focused on deploy/prepare/release-PR readiness and move release dispatch to a dedicated merged-PR workflow (`on-release-pr-merge.yml`)
  - Add release-kind labeling and auto-merge enablement for release PRs, and keep upstream failure notifications in both phases
  - Remove release-branch upstream `CHANGELOG.md` sync from `repository-dispatch.yml` (previously added in [#358](https://github.com/vig-os/devcontainer/issues/358))
- **Dependabot dependency update batch** ([#414](https://github.com/vig-os/devcontainer/pull/414))
  - Bump `github/codeql-action` from `4.32.6` to `4.34.1` and `anchore/sbom-action` from `0.23.1` to `0.24.0`
  - Bump `actions/cache` restore/save pins from `5.0.3` to `5.0.4` in `sync-issues.yml`
- **Dependabot dependency update batch** ([#413](https://github.com/vig-os/devcontainer/pull/413))
  - Bump `@devcontainers/cli` from `0.84.0` to `0.84.1`
- **cursor-agent install is now resilient to CDN failures** ([#434](https://github.com/vig-os/devcontainer/issues/434))
  - Retries 3 times with backoff before giving up
  - Build succeeds without cursor-agent when Cursor's CDN is unavailable
- **Immutable GitHub releases, tag rulesets, and forward-fix policy** ([#446](https://github.com/vig-os/devcontainer/issues/446))
  - Final releases create a **draft** GitHub Release for human review before publishing; rollback no longer deletes remote tags
  - Release workflows skip redundant tag push when the tag already matches the finalized commit; workspace `release-core` / `release-publish` and smoke-test failure guidance updated accordingly
  - Document tag rulesets, immutable releases, and recovery in `docs/RELEASE_CYCLE.md`, `docs/DOWNSTREAM_RELEASE.md`, and `docs/CROSS_REPO_RELEASE_GATE.md`
- **Container image tests expect current GitHub CLI minor line**
  - Update `tests/test_image.py` `EXPECTED_VERSIONS["gh"]` to `2.89.` to match the CLI shipped in the image

### Removed

- **PR Title Check GitHub Actions workflow** ([#444](https://github.com/vig-os/devcontainer/issues/444))
  - Remove `.github/workflows/pr-title-check.yml`; commit message rules remain enforced via local hooks and `validate-commit-msg`
  - Remove `--subject-only` from `validate-commit-msg` (it existed only for PR title CI)

### Fixed

- **Smoke-test deploy restores workspace CHANGELOG for prepare-release** ([#417](https://github.com/vig-os/devcontainer/issues/417))
  - Add `prepare-changelog unprepare` to rename the top `## [semver] - …` heading to `## Unreleased`
  - `init-workspace.sh --smoke-test` copies `.devcontainer/CHANGELOG.md` into workspace `CHANGELOG.md` and runs unprepare; remove duplicate remap from smoke-test dispatch workflow
- **Release app permission docs now include downstream workflow dispatch requirements** ([#397](https://github.com/vig-os/devcontainer/issues/397))
  - Update `docs/RELEASE_CYCLE.md` to require `Actions` read/write for `RELEASE_APP` on the validation repository
  - Clarify this is required so downstream `repository-dispatch.yml` can trigger release orchestration workflows via `workflow_dispatch`
- **Smoke-test dispatch no longer fails on release PR self-approval** ([#402](https://github.com/vig-os/devcontainer/issues/402))
  - Remove bot self-approval from `repository-dispatch.yml` and replace with release-kind labeling plus auto-merge enablement
  - Remove in-job polling for release PR merge and downstream release execution from phase 1 orchestration
  - Phase 2 (`on-release-pr-merge.yml`) fails validation unless the merged release PR has `release-kind:final` or `release-kind:candidate`
- **Sync-main-to-dev PRs now trigger CI reliably in downstream repos** ([#398](https://github.com/vig-os/devcontainer/issues/398))
  - Replace API-based sync branch creation with `git push` in `assets/workspace/.github/workflows/sync-main-to-dev.yml`
- **Sync-main-to-dev no longer dispatches CI via workflow_dispatch** ([#405](https://github.com/vig-os/devcontainer/issues/405))
  - `workflow_dispatch` runs are omitted from the PR status check rollup, so they do not satisfy branch protection on the sync PR
  - Remove the post-PR `gh workflow run ci.yml` step and drop `actions: write` from the sync job in `.github/workflows/sync-main-to-dev.yml` and `assets/workspace/.github/workflows/sync-main-to-dev.yml`
- **Sync-main-to-dev conflict detection uses merge-tree** ([#410](https://github.com/vig-os/devcontainer/issues/410))
  - Replace working-tree trial merge with `git merge-tree --write-tree` so clean merges are not mislabeled as conflicts
  - Enable auto-merge when dev merges cleanly with main; print merge-tree output on conflicts; fail the step on unexpected errors
- **Smoke-test release phase 2 branch-not-found failure** ([#419](https://github.com/vig-os/devcontainer/issues/419))
  - Merge phase 2 (`on-release-pr-merge.yml`) back into `repository-dispatch.yml` so the release runs while `release/<version>` still exists, matching the normal release flow
  - Remove `on-release-pr-merge.yml` from the smoke-test template
- **Pinned commit-action to v0.2.0** ([#354](https://github.com/vig-os/devcontainer/issues/354))
  - Updated workflow pins from `vig-os/commit-action@c0024cb` (v0.1.5) to `1bc004353d08d9332a0cb54920b148256220c8e0` (v0.2.0) in release, sync-issues, prepare-release, and smoke-test workflows
  - Upstream v0.2.0 adds bounded retry with exponential backoff for transient GitHub API failures (configurable `MAX_ATTEMPTS` and delay bounds)
  - Efficient multi-file commits via `createTree` inline content for text files, binary blobs only when needed, and chunked tree creation for large change sets
  - Exports `isBinaryFile`, `getFileMode`, and `TREE_ENTRY_CHUNK_SIZE` for library use; sequential binary blob creation to reduce secondary rate-limit bursts

- **Release finalization now commits generated docs and refreshes PR content** ([#300](https://github.com/vig-os/devcontainer/issues/300))
  - Final release automation regenerates docs before committing so pre-commit `generate-docs` does not fail CI with tracked file diffs
  - Release PR body is refreshed from finalized `CHANGELOG.md`
- **Release attestation warnings reduced by granting artifact metadata permission** ([#348](https://github.com/vig-os/devcontainer/issues/348))
  - Add `artifact-metadata: write` to the release publish job so attestation steps can persist metadata storage records
  - Keep `actions/attest`-based SBOM attestation path and remove missing-permission warnings from publish runs
- **Smoke-test dispatch deploy now repairs workspace ownership before changelog copy** ([#352](https://github.com/vig-os/devcontainer/issues/352))
  - Add a write probe and conditional `sudo chown -R` in `assets/smoke-test/.github/workflows/repository-dispatch.yml` after installer execution
  - Prevent `Permission denied` failures when copying `.devcontainer/CHANGELOG.md` to repository root in GitHub-hosted runner jobs
- **Smoke-test release lookup no longer treats missing tags as existing releases** ([#355](https://github.com/vig-os/devcontainer/issues/355))
  - Change `assets/smoke-test/.github/workflows/repository-dispatch.yml` to branch on `gh api` exit status when querying `releases/tags/<tag>`
  - Ensure missing release tags follow the create path instead of failing with `prerelease=null` mismatch
- **Bounded retry added for network-dependent setup and prepare-release calls** ([#357](https://github.com/vig-os/devcontainer/issues/357))
  - Replace shell-based retry helper with pure Python `retry` CLI in `vig-utils` (`packages/vig-utils/src/vig_utils/retry.py`)
  - Update this repository CI workflows to call `uv run retry` after `setup-env` dependency sync
  - Update downstream workflow templates to call `retry` directly in devcontainer jobs and remove `source` lines
  - Ensure downstream containerized jobs resolve image tags from `.vig-os` instead of hardcoded `latest`
  - Bundle idempotency guards for branch/PR/tag/release creation paths to keep retried network calls safe on reruns
  - Remove synced `retry.sh` artifacts and BATS retry tests in favor of `vig-utils` pytest coverage
- **Release workflow no longer fails when retry tooling is unavailable** ([#365](https://github.com/vig-os/devcontainer/issues/365))
  - Extend `.github/actions/setup-env/action.yml` with a reusable `retry` shell function exported via `BASH_ENV` as the retry single source of truth
  - Add `setup-env` input support for uv-only usage by allowing Python setup to be disabled when jobs only need retry tooling
  - Switch release workflow retry calls from `uv run retry` to shared `retry` and remove duplicated inline retry implementations
- **Upstream sync workflows no longer depend on pre-published GHCR image tags** ([#367](https://github.com/vig-os/devcontainer/issues/367))
  - Remove upstream `.vig-os` files at repository root and `assets/smoke-test/` to eliminate downstream-only configuration from upstream CI
  - Refactor `.github/workflows/sync-issues.yml` and `.github/workflows/sync-main-to-dev.yml` to run natively on runners via `./.github/actions/setup-env` instead of `resolve-image` + `container`
- **Release test-image setup now recovers from uv sync crashes** ([#370](https://github.com/vig-os/devcontainer/issues/370))
  - Harden `.github/actions/setup-env/action.yml` to retry `uv sync --frozen --all-extras` once after clearing uv cache and removing stale `.venv`
  - Prevent repeat release test failures when `setup-env` is executed multiple times in the same job
- **Release setup-env no longer self-sources retry helper via BASH_ENV** ([#374](https://github.com/vig-os/devcontainer/issues/374))
  - Guard the retry-helper merge logic in `.github/actions/setup-env/action.yml` to skip merging when `PREV_BASH_ENV` already equals `RETRY_HELPER`
  - Prevent infinite `source` recursion and exit 139 crashes when `setup-env` is invoked multiple times in one job
- **Smoke-test dispatch now checks out repository before local setup action** ([#376](https://github.com/vig-os/devcontainer/issues/376))
  - Add `actions/checkout` to the `smoke-test` job in `.github/workflows/release.yml` before invoking `./.github/actions/setup-env`
  - Prevent dispatch failures caused by missing local action metadata (`action.yml`) in a fresh job workspace
- **Workspace resolve-image jobs now checkout local action metadata** ([#380](https://github.com/vig-os/devcontainer/issues/380))
  - Update `sparse-checkout` in workspace `resolve-image` jobs to include `.github/actions/resolve-image` in addition to `.vig-os`
  - Prevent CI failures in downstream deploy PRs where local composite actions were missing from sparse checkout
- **Smoke-test dispatch gh jobs now set explicit repo context** ([#386](https://github.com/vig-os/devcontainer/issues/386))
  - Add job-level `GH_REPO: ${{ github.repository }}` to `cleanup-release`, `trigger-prepare-release`, `ready-release-pr`, and `trigger-release` in `assets/smoke-test/.github/workflows/repository-dispatch.yml`
  - Prevent `gh` CLI failures (`fatal: not a git repository`) in runner jobs that do not perform `actions/checkout`
- **Smoke-test release orchestration now validates workflow contract before dispatch** ([#389](https://github.com/vig-os/devcontainer/issues/389))
  - Add a preflight check that verifies `prepare-release.yml` and `release.yml` are resolvable on dispatch ref `dev` before downstream orchestration starts
  - Dispatch and polling now use explicit ref/branch context (`--ref dev` / `--branch dev`) to avoid default-branch workflow registry drift and `404 workflow not found` failures
- **Smoke-test preflight now uses gh CLI ref-compatible workflow validation** ([#392](https://github.com/vig-os/devcontainer/issues/392))
  - Update `assets/smoke-test/.github/workflows/repository-dispatch.yml` preflight checks to call `gh workflow view` with `--yaml` when `--ref` is set
  - Prevent false preflight failures caused by newer GitHub CLI argument validation before `prepare-release` dispatch
- **Downstream release workflow templates hardened for smoke-test orchestration** ([#394](https://github.com/vig-os/devcontainer/issues/394))
  - Add missing `git config --global --add safe.directory "$GITHUB_WORKSPACE"` in containerized release and sync jobs that run git after checkout
  - Decouple `release.yml` rollback container startup from `needs.core.outputs.image_tag` by resolving the image in a dedicated `resolve-image` job
  - Add explicit release caller/reusable workflow permissions for `actions` and `pull-requests` operations, and update dispatch header comments to reference only current CI workflows
- **Workspace containerized workflows now pin bash for run steps** ([#395](https://github.com/vig-os/devcontainer/issues/395))
  - Set `defaults.run.shell: bash` in containerized workspace release and prepare jobs so `set -euo pipefail` scripts do not execute under POSIX `sh`
  - Prevent downstream smoke-test failures caused by `set: Illegal option -o pipefail` in container jobs
- **Downstream release templates now require explicit app tokens for write paths** ([#400](https://github.com/vig-os/devcontainer/issues/400))
  - Update `assets/workspace/.github/workflows/prepare-release.yml`, `release-core.yml`, `release-publish.yml`, `release.yml`, and `sync-issues.yml` to remove `github.token` fallback from protected write operations
  - Route protected branch/ref writes through Commit App tokens and release orchestration/issue operations through Release App tokens
  - Document downstream token requirements in `docs/DOWNSTREAM_RELEASE.md` and `docs/CROSS_REPO_RELEASE_GATE.md`
  - Use `github.token` specifically for Actions cache deletion in `sync-issues.yml` because that API path requires explicit `actions: write` job token scope
  - Use Commit App credentials for rollback checkout in `release.yml` so rollback branch/tag writes can still bypass protected refs
- **setup-env retries uv install on transient GitHub Releases download failures** ([#407](https://github.com/vig-os/devcontainer/issues/407))
  - Add `continue-on-error` plus a delayed second attempt for `astral-sh/setup-uv` in `.github/actions/setup-env/action.yml`
  - Reduce flaky release publish failures when GitHub CDN returns transient HTTP errors for uv release assets
- **Smoke-test deploy keeps workspace scaffold as root CHANGELOG** ([#403](https://github.com/vig-os/devcontainer/issues/403))
  - Stop overwriting `CHANGELOG.md` with a minimal stub in `assets/smoke-test/.github/workflows/repository-dispatch.yml`
  - Require the workspace `CHANGELOG.md` from `init-workspace` so downstream `prepare-release` validation matches shipped layout
  - When the first changelog section is `## [X.Y.Z] - …` (TBD or a release date), remap that top version header to `## Unreleased` so downstream `prepare-release` can run
- **Smoke-test dispatch release validate no longer runs docker inside devcontainer** ([#421](https://github.com/vig-os/devcontainer/issues/421))
  - Remove redundant `docker manifest inspect` step from `release-core.yml` validate job (container image is already proof of accessibility; `resolve-image` validates on the runner)
  - Set `GH_REPO` for rollback `gh issue create` in workspace `release.yml` when git checkout is skipped
- **Container image tests expect current uv minor line** ([#423](https://github.com/vig-os/devcontainer/issues/423))
  - Update `tests/test_image.py` `EXPECTED_VERSIONS["uv"]` to match uv 0.11.x from the latest release install path in the image build
- **Container image tests expect current just minor line** ([#423](https://github.com/vig-os/devcontainer/issues/423))
  - Update `tests/test_image.py` `EXPECTED_VERSIONS["just"]` to match just 1.48.x from the latest release install path in the image build
- **Smoke-test dispatch approves release PR before downstream release** ([#430](https://github.com/vig-os/devcontainer/issues/430))
  - Grant `pull-requests: write` on `ready-release-pr` and approve with `github.token` (`github-actions[bot]`)
  - Satisfy `release-core.yml` approval gate without the release app self-approving its own PR
- **commit-action retries enabled for transient git ref API failures** ([#436](https://github.com/vig-os/devcontainer/issues/436))
  - Set `MAX_ATTEMPTS: "3"` on every `vig-os/commit-action` step so v0.2.0 bounded retry actually runs (default was 1)
  - Covers smoke-test deploy, prepare-release, release finalization, sync-issues, and workspace templates
- **Release validation fails when bot approves PR** ([#438](https://github.com/vig-os/devcontainer/issues/438))
  - Add fallback to individual PR review check when `reviewDecision` is empty (bot approvals not counted by branch protection)
- **Downstream candidate RC tag can match upstream dispatch** ([#441](https://github.com/vig-os/devcontainer/issues/441))
  - Workspace `release.yml` / `release-core.yml` accept optional `rc-number` so candidate tags are not always recomputed from local tags only
  - Smoke-test `repository-dispatch.yml` exposes `base_version` and `rc_number` job outputs for orchestration that calls workspace `release.yml`
- **Release validate fails early when GitHub Release already exists** ([#443](https://github.com/vig-os/devcontainer/issues/443))
  - Validate job in `.github/workflows/release.yml` queries `GET /repos/.../releases/tags/<PUBLISH_VERSION>` with retries and classifies errors like the downstream RC gate; only a documented not-found response is treated as “no release,” and ambiguous API failures fail closed before build/sign/publish
  - Publish job uses the same existence checks before and after `gh release create` instead of `gh release view` with discarded stderr
- **Release tag resolution and GitHub Release view retries** ([#446](https://github.com/vig-os/devcontainer/issues/446))
  - Fall back to plain `refs/tags/<tag>` when the peeled ref is empty (lightweight remote tags) in `.github/workflows/release.yml`, `release-core.yml`, and `release-publish.yml`
  - Use one retried `gh release view` in workspace `release-publish.yml` so draft/prerelease skip paths parse JSON from the same successful response
- **Workspace release publish `tag_already_exists` input coercion** ([#451](https://github.com/vig-os/devcontainer/issues/451))
  - Pass a boolean into `release-publish.yml` via `needs.core.outputs.tag_already_exists == 'true'` so `workflow_call` does not reject string `"true"`/`"false"` job outputs

### Security

- **Smoke-test dispatch workflow permissions now follow least privilege** ([#340](https://github.com/vig-os/devcontainer/issues/340))
  - Reduce `assets/smoke-test/.github/workflows/repository-dispatch.yml` workflow token permissions from write to read by default
  - Grant `contents: write` only to `publish-release`, the single job that creates or edits GitHub Releases

## [0.3.0](https://github.com/vig-os/devcontainer/releases/tag/0.3.0) - 2026-03-13

### Added

- **Image tools** ([#212](https://github.com/vig-os/devcontainer/issues/212))
  - Install rsync
- **Preserve user-authored files during `--force` workspace upgrades** ([#212](https://github.com/vig-os/devcontainer/issues/212))
  - `init-workspace --force` no longer overwrites `README.md`, `CHANGELOG.md`, `LICENSE`, `.github/CODEOWNERS`, or `justfile.project`
- **Devcontainer and git recipes in justfile.base** ([#71](https://github.com/vig-os/devcontainer/issues/71))
  - Devcontainer group (host-side only): `up`, `down`, `status`, `logs`, `shell`, `restart`, `open`
  - Auto-detect podman/docker compose; graceful failure if run inside container
  - Git group: `log` (pretty one-line, last 20), `branch` (current + recent)
- **CI status column in just gh-issues PR table** ([#143](https://github.com/vig-os/devcontainer/issues/143))
  - PR table shows CI column with pass/fail/pending summary (✓ 6/6, ⏳ 3/6, ✗ 5/6)
  - Failed check names visible when checks fail
  - CI cell links to GitHub PR checks page
- **Config-driven model tier assignments for agent skills** ([#103](https://github.com/vig-os/devcontainer/issues/103))
  - Extended `.cursor/agent-models.toml` with `standard` tier (sonnet-4.5) and `[skill-tiers]` mapping for skill categories (data-gathering, formatting, review, orchestration)
  - New rule `.cursor/rules/subagent-delegation.mdc` documenting when and how to delegate mechanical sub-steps to lightweight subagents via the Task tool
  - Added `## Delegation` sections to 12 skills identifying steps that should spawn lightweight/standard-tier subagents to reduce token consumption on the primary autonomous model
  - Skills updated: `worktree_solve-and-pr`, `worktree_brainstorm`, `worktree_plan`, `worktree_execute`, `worktree_verify`, `worktree_pr`, `worktree_ci-check`, `worktree_ci-fix`, `code_review`, `issue_triage`, `pr_post-merge`, `ci_check`
- **hadolint pre-commit hook for Containerfile linting** ([#122](https://github.com/vig-os/devcontainer/issues/122))
  - Add `hadolint` hook to `.pre-commit-config.yaml`, pinned by SHA (v2.9.3)
  - Enforce Dockerfile best practices: pinned base image tags, consolidated `RUN` layers, shellcheck for inline scripts
  - Fix `tests/fixtures/sidecar.Containerfile` to pass hadolint with no warnings
- **tmux installed in container image for worktree session persistence** ([#130](https://github.com/vig-os/devcontainer/issues/130))
  - Add `tmux` to the Containerfile `apt-get install` block
  - Enables autonomous worktree agents to survive Cursor session disconnects
- **pr_solve skill — diagnose PR failures, plan fixes, execute** ([#133](https://github.com/vig-os/devcontainer/issues/133))
  - Single entry point that gathers CI failures, review feedback, and merge state into a consolidated diagnosis
  - Presents diagnosis for approval before any fixes, plans fixes using design_plan conventions, executes with TDD discipline
  - Pre-commit hook `check-skill-names` enforces `[a-z0-9][a-z0-9_-]*` naming for skill directories
  - BATS test suite with canary test that injects a bad name into the real repo
  - TDD scenario checklist expanded with canary, idempotency, and concurrency categories
- **Optional reviewer parameter for autonomous worktree pipeline** ([#102](https://github.com/vig-os/devcontainer/issues/102))
  - Support `reviewer` parameter in `just worktree-start`
  - Propagate `PR_REVIEWER` via tmux environment to the autonomous agent
  - Update `worktree_pr` skill to automatically request review when `PR_REVIEWER` is set
- **Inception skill family for pre-development product thinking** ([#90](https://github.com/vig-os/devcontainer/issues/90))
  - Four-phase pipeline: `inception_explore` (divergent problem understanding), `inception_scope` (convergent scoping), `inception_architect` (pattern-validated design), `inception_plan` (decomposition into GitHub issues)
  - Document templates: `docs/templates/RFC.md` (Problem Statement, Proposed Solution, Alternatives, Impact, Phasing) and `docs/templates/DESIGN.md` (Architecture, Components, Data Flow, Technology Stack, Testing)
  - Document directories: `docs/rfcs/` and `docs/designs/` for durable artifacts
  - Certified architecture reference repos embedded in `inception_architect` skill: ByteByteGoHq/system-design-101, donnemartin/system-design-primer, karanpratapsingh/system-design, binhnguyennus/awesome-scalability, mehdihadeli/awesome-software-architecture
  - Fills the gap between "I have an idea" and "I have issues ready for design"
- **Automatic update notifications on devcontainer attach** ([#73](https://github.com/vig-os/devcontainer/issues/73))
  - Wire `version-check.sh` into `post-attach.sh` for automatic update checks
  - Silent, throttled checks (24-hour interval by default)
  - Graceful failure - never disrupts the attach process
- **Host-side devcontainer upgrade recipe** ([#73](https://github.com/vig-os/devcontainer/issues/73))
  - New `just devcontainer-upgrade` recipe for convenient upgrades from host
  - Container detection - prevents accidental execution inside devcontainer
  - Clear error messages with instructions when run from wrong context
- **`just check` recipe for version management** ([#73](https://github.com/vig-os/devcontainer/issues/73))
  - Expose version-check.sh subcommands: `just check`, `just check config`, `just check on/off`, `just check 7d`
  - User-friendly interface for managing update notifications
- **Cursor worktree support for parallel agent development** ([#64](https://github.com/vig-os/devcontainer/issues/64))
  - `.cursor/worktrees.json` for native Cursor worktree initialization (macOS/Linux local)
  - `justfile.worktree` with tmux + cursor-agent CLI recipes (`worktree-start`, `worktree-list`, `worktree-attach`, `worktree-stop`, `worktree-clean`) for devcontainer environments
  - Autonomous worktree skills: `worktree_brainstorm`, `worktree_plan`, `worktree_execute`, `worktree_verify`, `worktree_pr`, `worktree_ask`, `worktree_solve-and-pr`
  - Sync manifest updated to propagate worktree config and recipes to downstream projects
- **GitHub issue and PR dashboard recipe** ([#84](https://github.com/vig-os/devcontainer/issues/84))
  - `just gh-issues` displays open issues grouped by milestone in rich tables with columns for type, title, assignee, linked branch, priority, scope, effort, and semver
  - Open pull requests section with author, branch, review status, and diff delta
  - Linked branches fetched via a single GraphQL call
  - Ships to downstream workspaces via sync manifest (`.devcontainer/justfile.gh` + `.devcontainer/scripts/gh_issues.py`)
- **Issue triage agent skill** ([#81](https://github.com/vig-os/devcontainer/issues/81))
  - Cursor skill at `.cursor/skills/issue_triage/` for triaging open issues across priority, area, effort, SemVer impact, dependencies, and release readiness
  - Decision matrix groups issues into parent/sub-issue clusters with milestone suggestions
  - Predefined label taxonomy (`label-taxonomy.md`) for priority, area, effort, and SemVer dimensions
  - Sync manifest updated to propagate skill to workspace template
- **Cursor commands and rules for agent-driven development workflows** ([#63](https://github.com/vig-os/devcontainer/issues/63))
  - Always-on rules: `coding-principles.mdc` (YAGNI, minimal diff, DRY, no secrets, traceability, single responsibility) and `tdd.mdc` (RED-GREEN-REFACTOR discipline)
  - Tier 1 commands: `start-issue.md`, `create-issue.md`, `brainstorm.md`, `tdd.md`, `review.md`, `verify.md`
  - Tier 2 commands: `check-ci.md`, `fix-ci.md`
  - Tier 3 commands: `plan.md`, `execute-plan.md`, `debug.md`
- **Agent-friendly issue templates, changelog rule, and PR template enhancements** ([#61](https://github.com/vig-os/devcontainer/issues/61))
  - Cursor rule `.cursor/rules/changelog.mdc` (always applied) guiding agents on when, where, and how to update CHANGELOG.md
  - Changelog Category dropdown added to `bug_report.yml`, `feature_request.yml`, and `task.yml` issue templates
  - New issue templates: `refactor.yml` (scope/invariants), `documentation.yml` (docs/templates workflow), `ci_build.yml` (target workflows/triggers/release impact)
  - Template chooser `config.yml` disabling blank issues and linking to project docs
  - PR template enhanced with explicit Changelog Entry section, CI/Build change type, and updated checklist referencing `docs/templates/` and `just docs`
- **GitHub issue and PR templates in workspace template** ([#63](https://github.com/vig-os/devcontainer/issues/63))
  - Pull request template, issue templates, Dependabot config, and `.gitmessage` synced to `assets/workspace/`
  - Ground truth lives in repo root; `assets/workspace/` is generated output
- **cursor-agent CLI pre-installed in devcontainer image** ([#108](https://github.com/vig-os/devcontainer/issues/108))
  - Enables `just worktree-start` to work out of the box without manual installation
- **Automatic merge commit message compliance** ([#79](https://github.com/vig-os/devcontainer/issues/79))
  - `setup-gh-repo.sh` configures repo merge settings via `gh api` (`merge_commit_title=PR_TITLE`, `merge_commit_message=PR_BODY`, `allow_auto_merge=true`)
  - Wired into `post-create.sh` so downstream devcontainer projects get compliant merge commits automatically
  - `--subject-only` flag for `validate-commit-msg` to validate PR titles without requiring body or Refs
  - `pr-title-check.yml` CI workflow enforces commit message standard on PR titles
  - PR body template includes `Refs: #` placeholder for merge commit traceability
- **Smoke-test repo bootstrap validation** ([#170](https://github.com/vig-os/devcontainer/issues/170))
  - Downstream smoke coverage that bootstraps a workspace from the template and verifies `ci.yml` passes on a real GitHub-hosted runner
- **`bandit` pre-installed in devcontainer image** ([#170](https://github.com/vig-os/devcontainer/issues/170))
  - `bandit[toml]` added to the system Python install in the Containerfile
- **`pre-commit` pre-installed in CI `setup-env` action** ([#170](https://github.com/vig-os/devcontainer/issues/170))
  - Workspace `setup-env` composite action now installs `pre-commit` as a mandatory step so hooks are available in bare-runner CI without a devcontainer
- **`setup-gh-repo.sh` detaches org default code security configuration** ([#170](https://github.com/vig-os/devcontainer/issues/170))
  - On post-create, detach any org-level default security config from the repo to avoid conflicts with the security workflows shipped in the workspace template
  - Graceful fallback when repo ID cannot be resolved or permissions are insufficient
- **`init-workspace.sh` runs `just sync` after placeholder replacement** ([#170](https://github.com/vig-os/devcontainer/issues/170))
  - Resolves the `uv.lock` for the new project name and installs the project package into the venv during workspace bootstrap
- **Candidate publishing mode in release workflow** ([#172](https://github.com/vig-os/devcontainer/issues/172))
  - `release.yml` now supports `release-kind=candidate` (default) and infers the next available `X.Y.Z-rcN` tag automatically
  - Candidate runs create and push Git tags, publish candidate manifests, and keep candidate tags after final release
  - Final runs remain available via `release-kind=final` and are exposed by `just finalize-release`
- **PR-based dev sync after release** ([#172](https://github.com/vig-os/devcontainer/issues/172))
  - `sync-main-to-dev.yml` replaces `post-release.yml` — syncs main into dev via PR instead of direct push, satisfying branch protection rules
  - Detects merge conflicts, labels `merge-conflict` with resolution instructions
  - Auto-merge enabled for conflict-free PRs; stale sync branches cleaned up automatically
- **hadolint installed and wired into CI tooling** ([#122](https://github.com/vig-os/devcontainer/issues/122))
  - Install `hadolint` in the devcontainer image with SHA-256 checksum verification
  - Add image test coverage to verify `hadolint` is available in the built image
  - Configure pre-commit to use the local `hadolint` binary and install it in `setup-env`/`test-project` workflows
- **Taplo TOML linting in pre-commit** ([#181](https://github.com/vig-os/devcontainer/issues/181))
  - Add SHA-pinned `taplo-format` and `taplo-lint` hooks to enforce TOML formatting and schema-aware validation
  - Add `.taplo.toml` configuration (local to this repository, not synced downstream)
- **Add `--smoke-test` flag to deploy smoke-test-specific assets** ([#250](https://github.com/vig-os/devcontainer/issues/250))
  - `init-workspace.sh --smoke-test` deploys files from `assets/smoke-test/` (currently `repository-dispatch.yml` and `README.md`)
  - `install.sh` forwards `--smoke-test` flag to `init-workspace.sh`
  - Smoke mode implies `--force --no-prompts` for unattended use
  - Refactor `initialized_workspace` fixture into reusable `_init_workspace()` with `smoke_test` parameter
- **Root `.vig-os` config file as devcontainer version SSoT** ([#257](https://github.com/vig-os/devcontainer/issues/257))
  - Add committed `assets/workspace/.vig-os` key/value config with `DEVCONTAINER_VERSION` as the canonical version source
  - Update `docker-compose.yml`, `initialize.sh`, and `version-check.sh` to consume `.vig-os`-driven version flow
  - Extend integration/image tests for `.vig-os` presence and graceful handling when `.vig-os` is missing
- **VS Code settings synced via manifest**
  - Added `.vscode/settings.json` to `scripts/manifest.toml` to keep editor settings consistent across root repo and workspace template
- **Cross-repo smoke-test dispatch on RC publish** ([#173](https://github.com/vig-os/devcontainer/issues/173))
  - RC candidate publishes now trigger `repository_dispatch` in `vig-os/devcontainer-smoke-test` with the RC tag payload
  - Release process now includes a documented manual smoke gate before running final publish
- **Automated RC deploy-and-test via PR in smoke-test repo** ([#258](https://github.com/vig-os/devcontainer/issues/258))
  - Dispatch workflow now deploys the tag, creates a signed commit on `chore/deploy-<tag>`, and opens a PR to `dev`
  - CI workflows (`ci.yml`, `ci-container.yml`) trigger on the deploy PR, and auto-merge is enabled when checks pass
  - Stale deploy PRs are closed before each new deployment
  - The smoke-test repo keeps audit trail through deploy PRs and merge history instead of a local changelog
  - Dispatch payload tag validation now enforces semver format `X.Y.Z` or `X.Y.Z-rcN` before using the tag in refs/URLs
  - CI security scan now includes a time-bounded exception for `CVE-2026-31812` in `uv`/`uvx` pending upstream dependency patch release

### Changed

- **Release CHANGELOG flow redesigned** ([#172](https://github.com/vig-os/devcontainer/issues/172))
  - `prepare-release.yml` now freezes CHANGELOG on dev (Unreleased → [X.Y.Z] - TBD + fresh empty Unreleased), then forks release branch and strips the empty Unreleased section
  - Dev never enters a state without `## Unreleased`; both branches share the [X.Y.Z] section for clean merges
  - Candidate releases skip CHANGELOG changes; only final releases set the date
  - No CHANGELOG reset needed during post-release sync
- **Release automation now uses dedicated GitHub App identities** ([#172](https://github.com/vig-os/devcontainer/issues/172))
  - Replaced deprecated `APP_SYNC_ISSUES_*` secrets with `RELEASE_APP_*` for release and preparation workflows
  - `sync-issues.yml` now uses `COMMIT_APP_*`; `sync-main-to-dev.yml` uses both apps (commit app for refs, release app for PR operations)
  - Removed automatic `sync-issues` trigger from `sync-main-to-dev.yml` and documented the app permission model in `docs/RELEASE_CYCLE.md`
- **Container CI defaults image tag from `.vig-os`** ([#264](https://github.com/vig-os/devcontainer/issues/264))
  - `ci.yml` and `ci-container.yml` now run only on `pull_request` and `workflow_dispatch` after removing unused `workflow_call` triggers
  - `ci-container.yml` now resolves `DEVCONTAINER_VERSION` from `.vig-os` before container jobs start
  - Manual `workflow_dispatch` runs can still override the image via `image-tag`; fallback remains `latest` when no version is available
  - Added an early manifest check in `resolve-image` so workflows fail fast if the resolved image tag is unavailable or inaccessible

- **worktree-clean: add filter mode for stopped-only vs all** ([#158](https://github.com/vig-os/devcontainer/issues/158))
  - Default `just worktree-clean` (no args) now cleans only stopped worktrees, skips running tmux sessions
  - `just worktree-clean all` retains previous behavior (clean all worktrees) with warning
  - Summary output shows cleaned vs skipped worktrees
  - `just wt-clean` alias unchanged
- **Consolidate sync_manifest.py and utils.py into manifest-as-config architecture** ([#89](https://github.com/vig-os/devcontainer/issues/89))
  - Extract transform classes (Sed, RemoveLines, etc.) to `scripts/transforms.py`
  - Unify sed logic: `substitute_in_file()` in utils shared by sed_inplace and Sed transform
  - Convert MANIFEST from Python code to declarative `scripts/manifest.toml`
- **justfile.base is canonical at repo root, synced via manifest** ([#71](https://github.com/vig-os/devcontainer/issues/71))
  - Root `justfile.base` is now the single source of truth; synced to `assets/workspace/.devcontainer/justfile.base` via `sync_manifest.py`
  - `just sync-workspace` and prepare-build keep workspace template in sync
- **Autonomous PR skills use pull request template** ([#147](https://github.com/vig-os/devcontainer/issues/147))
  - `pr_create` and `worktree_pr` now read `.github/pull_request_template.md` and fill each section from available context
  - Explicit read-then-fill procedure with section-by-section mapping (Description, Type of Change, Changelog Entry, Testing, Checklist, Refs)
  - Ensures autonomous PRs match manual PR structure and include all checklist items
- **Rename skill namespace separator from colon to underscore** ([#128](https://github.com/vig-os/devcontainer/issues/128))
  - All skill directories under `.cursor/skills/` and `assets/workspace/.cursor/skills/` renamed (e.g. `issue:create` → `issue_create`)
  - All internal cross-references, frontmatter, prose, `CLAUDE.md` command table, and label taxonomy updated
  - `issue_create` skill enhanced: gathers context via `just gh-issues` before drafting, suggests parent/child relationships and milestones
  - `issue_create` skill now includes TDD acceptance criterion for testable issue types
  - Remaining `sync-issues` workflow trigger references removed from skills
  - `tdd.mdc` expanded with test scenario checklist and test type guidance; switched from always-on to glob-triggered on source/test files
  - `code_tdd`, `code_execute`, and `worktree_execute` skills now reference `tdd.mdc` explicitly
- **Clickable issue and PR numbers in gh-issues table** ([#104](https://github.com/vig-os/devcontainer/issues/104))
  - `#` column in issue and PR tables now uses Rich OSC 8 hyperlinks to GitHub URLs
  - Clicking an issue or PR number opens it in the browser (or Cursor's integrated terminal)
- **PR template aligned with canonical commit types** ([#115](https://github.com/vig-os/devcontainer/issues/115))
  - Replace ad-hoc Type of Change checkboxes with the 10 canonical commit types
  - Move breaking change from type to a separate modifier checkbox
  - Add release-branch hint to Related Issues section
- **Updated update notification message** ([#73](https://github.com/vig-os/devcontainer/issues/73))
  - Fixed misleading `just update` instruction (Python deps, not devcontainer upgrade)
  - Show correct upgrade instructions: `just devcontainer-upgrade` and curl fallback
  - Clarify that upgrade must run from host terminal, not inside container
  - Add reminder to rebuild container in VS Code after upgrade
- **Declarative Python sync manifest** ([#67](https://github.com/vig-os/devcontainer/issues/67))
  - Replaced `sync-manifest.txt` + bash function and `sync-workspace.sh` with `scripts/sync_manifest.py`
  - Single source of truth for which files to sync and what transformations to apply
  - `prepare-build.sh` and `just sync-workspace` both call the same manifest
- **Namespace-prefixed Cursor skill names** ([#67](https://github.com/vig-os/devcontainer/issues/67))
  - Renamed all 15 skills with colon-separated namespace prefixes (`issue:`, `design:`, `code:`, `git:`, `ci:`, `pr:`)
  - Enables filtering by namespace when invoking skills (e.g., typing `code:` shows implementation skills)
- **`--org` flag for install script** ([#33](https://github.com/vig-os/devcontainer/issues/33))
  - Allows overriding the default organization name (default: `vigOS`)
  - Passes `ORG_NAME` as environment variable to the container
  - Usage: `curl -sSf ... | bash -s --org MyOrg -- ~/my-project`
  - Unit tests for `--org` flag in help, default value, and custom override
- **Virtual environment prompt renaming** ([#34](https://github.com/vig-os/devcontainer/issues/34))
  - Post-create script updates venv prompt from "template-project" to project short name
  - Integration test verifies venv activate script does not contain "template-project"
- **BATS (Bash Automated Testing System) shell testing framework** ([#35](https://github.com/vig-os/devcontainer/issues/35))
  - npm dependencies for bats, bats-support, bats-assert, and bats-file
  - `test-bats` justfile task and requirements configuration
  - `test_helper.bash` supporting both local (node_modules) and CI (BATS_LIB_PATH) library resolution
  - CI integration in setup-env and test-project actions with conditional parallel execution via GNU parallel
  - Comprehensive BATS test suites for build, clean, init, install, and prepare-build scripts
  - Tests verify script structure, argument parsing, function definitions, error handling, and OS/runtime detection patterns
- **Post-install user configuration step** ([#35](https://github.com/vig-os/devcontainer/issues/35))
  - Automatically call copy-host-user-conf.sh after workspace initialization
  - `run_user_conf()` helper for host-side setup (git, ssh, gh)
  - Integration tests for .devcontainer/.conf/ directory creation and expected config files
- **Git repository initialization in install script** ([#35](https://github.com/vig-os/devcontainer/issues/35))
  - `setup_git_repo()` function to initialize git if missing
  - Creates initial commit "chore: initial project scaffold" for new repos
  - Automatically creates main and dev branches
  - `test-install` justfile recipe for running install tests
  - Integration tests for git repo initialization, branches, and initial commit
- **Commit message standardization** ([#36](https://github.com/vig-os/devcontainer/issues/36))
  - Commit message format: `type(scope)!: subject` with mandatory `Refs: #<issue>` line
  - Documentation: `docs/COMMIT_MESSAGE_STANDARD.md` defining format, approved types (feat, fix, docs, chore, refactor, test, ci, build, revert, style), and traceability requirements
  - Validation script: `scripts/validate_commit_msg.py` enforcing the standard
  - Commit-msg hook: `.githooks/commit-msg` runs validation on every commit
  - Pre-commit integration: commit-msg stage hook in `.pre-commit-config.yaml`
  - Git commit template: `.gitmessage` with format placeholder
  - Cursor integration: `.cursor/rules/commit-messages.mdc` and `.cursor/commands/commit-msg.md` for AI-assisted commit messages
  - Workspace template: all commit message tooling included in `assets/workspace/` for new projects
  - Tests: `tests/test_validate_commit_msg.py` with comprehensive validation test cases
- **nano text editor** in devcontainer image ([#37](https://github.com/vig-os/devcontainer/issues/37))
- **Chore Refs exemption** in commit message standard ([#37](https://github.com/vig-os/devcontainer/issues/37))
  - `chore` commits may omit the `Refs:` line when no issue or PR is directly related
  - Validator updated with `REFS_OPTIONAL_TYPES` to accept chore commits without Refs
- **Dependency review allowlist entry** for debug@0.6.0 ([#37](https://github.com/vig-os/devcontainer/issues/37))
  - Added GHSA-9vvw-cc9w-f27h exception to `.github/dependency-review-allow.txt`
  - Addresses ReDoS vulnerability in transitive test dependency (bats-assert → verbose → debug)
  - High risk severity but isolated to CI/development environment with expiration 2026-11-17
|- **Dependency review exception for legacy test vulnerabilities** ([#37](https://github.com/vig-os/devcontainer/issues/37))
  - Comprehensive acceptance register for 9 transitive vulnerabilities in unmaintained BATS test framework dependencies
  - All 9 vulnerabilities are isolated to CI/development environment (engine.io, debug, node-uuid, qs, tough-cookie, ws, xmlhttprequest, form-data)
  - Formal risk assessments and mitigations documented in `SECURITY.md` and `.github/dependency-review-allow.txt`
  - Expiration-enforced exceptions with 2026-11-17 expiration date to force periodic re-evaluation

- **Bandit and Safety security scanning** ([#37](https://github.com/vig-os/devcontainer/issues/37), [#50](https://github.com/vig-os/devcontainer/issues/50))
  - Bandit pre-commit hook for medium/high/critical severity Python code analysis
  - CI pipeline job with Bandit static analysis and Safety dependency vulnerability scanning
  - Reports uploaded as artifacts (30-day retention) with job summary integration
- **Scheduled weekly security scan workflow** (`security-scan.yml`) ([#37](https://github.com/vig-os/devcontainer/issues/37))
  - Full Trivy vulnerability scan (all severities) against `dev` branch every Monday 06:00 UTC
  - SBOM generation (CycloneDX) and SARIF upload to GitHub Security tab
  - Non-blocking: catches newly published CVEs between pull requests
- **Non-blocking unfixed vulnerability reporting in CI** ([#37](https://github.com/vig-os/devcontainer/issues/37))
  - Additional CI scan step reports unfixed HIGH/CRITICAL CVEs for awareness without blocking the pipeline
- **Comprehensive `.trivyignore` vulnerability acceptance register** ([#37](https://github.com/vig-os/devcontainer/issues/37))
  - Formal medtech-compliant register (IEC 62304 / ISO 13485) documenting 10 accepted CVEs
  - Each entry includes risk assessment, exploitability justification, fix status, and mitigation
  - 6-month expiration dates enforce periodic re-evaluation
- **Expiration-enforced dependency-review exceptions** ([#37](https://github.com/vig-os/devcontainer/issues/37))
  - Allow GHSA-wvrr-2x4r-394v (bats-file false positive) via `.github/dependency-review-allow.txt`
  - CI validation step parses expiration dates and fails the pipeline when exceptions expire, forcing periodic review
- **Branch name enforcement as a pre-commit hook** ([#38](https://github.com/vig-os/devcontainer/issues/38))
  - New `branch-name` hook enforcing `<type>/<issue>-<summary>` convention (e.g. `feature/38-standardize-branching-strategy-enforcement`)
  - Pre-commit configuration updated in repo and in workspace assets (`.pre-commit-config.yaml`, `assets/workspace/.pre-commit-config.yaml`)
  - Integration tests added for valid and invalid branch names
- **Cursor rules for branch naming and issue workflow** ([#38](https://github.com/vig-os/devcontainer/issues/38))
  - `.cursor/rules/branch-naming.mdc`: topic branch naming format, branch types, workflow for creating/linking branches via `gh issue develop`
  - Guidelines for inferring branch type from issue labels and deriving short summary from issue title
- **Release cycle documentation** ([#38](https://github.com/vig-os/devcontainer/issues/38), [#48](https://github.com/vig-os/devcontainer/issues/48))
  - `docs/RELEASE_CYCLE.md` with complete release workflow, branching strategy, and CI/CD integration
  - Cursor commands: `after-pr-merge.md`, `submit-pr.md`
- **pip-licenses** installed system-wide with version verification test ([#43](https://github.com/vig-os/devcontainer/issues/43))
- **just-lsp** language server and VS Code extension for Just files ([#44](https://github.com/vig-os/devcontainer/issues/44))
- **Automated release cycle** ([#48](https://github.com/vig-os/devcontainer/issues/48))
  - `prepare-release` and `finalize-release` justfile commands triggering GitHub Actions workflows
  - `prepare-changelog.py` script with prepare, validate, reset, and finalize commands for CHANGELOG automation
  - `reset-changelog` justfile command for post-merge CHANGELOG cleanup
  - `prepare-release.yml` GitHub Actions workflow: validates semantic version, creates release branch, prepares CHANGELOG
  - Unified `release.yml` pipeline: validate → finalize → build/test → publish → rollback
  - Comprehensive test suite in `tests/test_release_cycle.py`
- **CI testing infrastructure** ([#48](https://github.com/vig-os/devcontainer/issues/48))
  - `ci.yml` workflow replacing `test.yml` with streamlined project checks (lint, changelog validation, utility and release-cycle tests)
  - Reusable composite actions: `setup-env`, `build-image`, `test-image`, `test-integration`, `test-project`
  - Artifact transfer between jobs for consistent image testing
  - Retry logic across all CI operations for transient failure handling
- **GitHub Actions SHA pinning enforcement** ([#50](https://github.com/vig-os/devcontainer/issues/50))
  - `scripts/check_action_pins.py` pre-commit hook and CI check ensuring all GitHub Actions and Docker actions reference commit SHAs
  - Comprehensive test suite in `tests/test_check_action_pins.py`
- **CODEOWNERS** for automated review assignment ([#50](https://github.com/vig-os/devcontainer/issues/50))
- **SECURITY.md** with vulnerability reporting procedures and supported version policy ([#50](https://github.com/vig-os/devcontainer/issues/50))
- **OpenSSF Scorecard workflow** (`scorecard.yml`) for supply chain security scoring ([#50](https://github.com/vig-os/devcontainer/issues/50))
- **CodeQL analysis workflow** (`codeql.yml`) for automated static security analysis ([#50](https://github.com/vig-os/devcontainer/issues/50))
- **Dependabot configuration** for automated dependency update PRs with license compliance monitoring ([#50](https://github.com/vig-os/devcontainer/issues/50))
- **Vulnerability scanning and dependency review** in CI pipeline with non-blocking MEDIUM severity reporting ([#50](https://github.com/vig-os/devcontainer/issues/50))
- **SBOM generation, container signing, and provenance attestation** in release and CI pipelines ([#50](https://github.com/vig-os/devcontainer/issues/50))
- **Edge case tests** for changelog validation, action SHA pinning, and install script ([#50](https://github.com/vig-os/devcontainer/issues/50))
- **`vig-utils` reusable CLI utilities package** ([#51](https://github.com/vig-os/devcontainer/issues/51))
  - Python package in `packages/vig-utils/` for shared validation and build utilities
  - `validate_commit_msg` module: enforces commit message format and references standards
    - Configurable commit scopes validation: scope list can be customized per project
    - Scopes are optional by default; if used, must be in the approved list
    - Support for multiple scopes, comma-separated (e.g., `feat(api, cli): add feature`)
    - Support for GitHub auto-linked issue references (e.g., PR cross-repo links)
    - Comprehensive test suite with edge case coverage for PR and cross-repo issue links
  - `prepare_changelog` module: CHANGELOG management and validation
  - `check_action_pins` module: GitHub Actions SHA pinning enforcement
  - Integrated into CI/CD pipeline and pre-commit hooks as standard Python package
  - Package version tests verify installation and correct versioning
- **Code coverage reporting in CI** ([#52](https://github.com/vig-os/devcontainer/issues/52))
  - Code coverage measurement integrated into test action workflow
  - Coverage threshold raised to 50% for unit tests
  - Expanded unit tests to improve overall test coverage
- **File duplication detection and elimination** ([#53](https://github.com/vig-os/devcontainer/issues/53))
  - Build-time manifest system detects and removes duplicated workspace assets
  - Replaces duplicated files with sync manifest entries, reducing redundancy
  - Workspace assets now synchronized from central manifest during build preparation
  - GitHub workflow templates for devcontainer projects included in sync manifest
  - Automated npm dependency management with centralized version pinning in `.github/package.json`
  - Extract build preparation into dedicated `prepare-build.sh` script with manifest sync
  - SHA-256 checksum verification tests for synced files via `parse_manifest` fixture and `test_manifest_files`
- **GitHub workflow templates for devcontainer projects** ([#53](https://github.com/vig-os/devcontainer/issues/53))
  - Reusable workflow templates for continuous integration and deployment
  - Support for projects using devcontainer-based development environments
- **Centralized `@devcontainers/cli` version management** ([#53](https://github.com/vig-os/devcontainer/issues/53))
  - Version pinned in `.github/package.json` for consistent behavior across workflows and builds
  - Ensures reproducibility across build and setup environments
- **`--require-scope` flag for `validate-commit-msg`** ([#58](https://github.com/vig-os/devcontainer/issues/58))
  - New CLI flag to mandate that all commits include at least one scope (e.g. `feat(api): ...`)
  - When enabled, scopeless commits (e.g. `feat: ...`) are rejected at the commit-msg stage
  - Comprehensive tests added to `test_validate_commit_msg.py`
- **`post-start.sh` devcontainer lifecycle script** ([#60](https://github.com/vig-os/devcontainer/issues/60))
  - New script runs on every container start (create + restart)
  - Handles Docker socket permissions and dependency sync via `just sync`
  - Replaces inline `postStartCommand` in `devcontainer.json`
- **Dependency sync delegated to `just sync` across all lifecycle hooks** ([#60](https://github.com/vig-os/devcontainer/issues/60))
  - `post-create.sh`, `post-start.sh`, and `post-attach.sh` now call `just sync` instead of `uv sync` directly
  - `justfile.base` `sync` recipe updated with `--all-extras --no-install-project` flags and `pyproject.toml` guard
  - Abstracts toolchain details so future dependency managers only need a recipe change

- **Git initialization default branch** ([#35](https://github.com/vig-os/devcontainer/issues/35))
  - Updated git initialization to set the default branch to 'main' instead of 'master'
  - Consolidated Podman installation with other apt commands in Containerfile
- **CI release workflow uses GitHub API** ([#35](https://github.com/vig-os/devcontainer/issues/35))
  - Replace local git operations with GitHub API in prepare-release workflow
  - Use commit-action for CHANGELOG updates instead of local git
  - Replace git operations with GitHub API in release finalization flow
  - Simplify rollback and tag deletion to use gh api
  - Add sync-dependencies input to setup-env action (default: false)
  - Remove checkout step from setup-env; callers must checkout explicitly
  - Update all workflow callers to pass sync-dependencies input
  - Update CI security job to use uv with setup-env action
- **Commit message guidelines** - updated documentation ([#36](https://github.com/vig-os/devcontainer/issues/37))
- **Expected version checks** - updated ruff and pre-commit versions in test suite ([#37](https://github.com/vig-os/devcontainer/issues/37))
- **Bumped `actions/create-github-app-token`** from v1 to v2 across workflows with updated SHA pins ([#37](https://github.com/vig-os/devcontainer/issues/37))
- **Pinned `@devcontainers/cli`** to version 0.81.1 in CI for consistent behavior ([#37](https://github.com/vig-os/devcontainer/issues/37))
- **CI and release Trivy scans gate on fixable CVEs only** ([#37](https://github.com/vig-os/devcontainer/issues/37))
  - Added `ignore-unfixed: true` to blocking scan steps in `ci.yml` and `release.yml`
  - Unfixable CVEs no longer block the pipeline; documented in `.trivyignore` with risk assessments
- **Updated pre-commit hook configuration in the devcontainer** ([#38](https://github.com/vig-os/devcontainer/issues/38))
  - Exclude issue and template docs from .github_data
  - Autofix shellcheck
  - Autofix pymarkdown
  - Add license compliance check
- **Renamed `publish-container-image.yml` to `release.yml`** and expanded into unified release pipeline ([#48](https://github.com/vig-os/devcontainer/issues/48))
- **Merged `prepare-build.sh` into `build.sh`** — consolidated directory preparation, asset copying, placeholder replacement, and README updates into a single entry point ([#48](https://github.com/vig-os/devcontainer/issues/48))
- **Consolidated test files by domain** — reorganized from 6 files to 4 (`test_image.py`, `test_integration.py`, `test_utils.py`, `test_release_cycle.py`) ([#48](https://github.com/vig-os/devcontainer/issues/48))
- **Replaced `setup-python-uv` with flexible `setup-env` composite action** supporting optional inputs for podman, Node.js, and devcontainer CLI ([#48](https://github.com/vig-os/devcontainer/issues/48))
- **Reduced `sync-issues` workflow triggers** — removed `edited` event type from issues and pull_request triggers ([#48](https://github.com/vig-os/devcontainer/issues/48))
- **Release workflow pushes tested images** instead of rebuilding after tests pass ([#48](https://github.com/vig-os/devcontainer/issues/48))
- **Updated CONTRIBUTE.md** release workflow documentation to match automated process ([#50](https://github.com/vig-os/devcontainer/issues/50))
- **CodeQL Action v3 → v4 upgrade**
  - Updated all CodeQL Action references from v3 (deprecated Dec 2026) to v4.32.2
  - Updated in `.github/workflows/codeql.yml`, `security-scan.yml`, and `ci.yml`
  - Uses commit hash `45cbd0c69e560cd9e7cd7f8c32362050c9b7ded2` for integrity
- **Sync-issues workflow output directory** ([#53](https://github.com/vig-os/devcontainer/issues/53))
  - Changed output directory from '.github_data' to 'docs' for better project structure alignment
- **Workspace `validate-commit-msg` hook configured strict-by-default** ([#58](https://github.com/vig-os/devcontainer/issues/58))
  - `assets/workspace/.pre-commit-config.yaml` now ships with explicit `args` instead of commented-out examples
  - Default args enable type enforcement, scope enforcement with `--require-scope`, and `chore` refs exemption
  - Link to `vig-utils` README added as a comment above the hook for discoverability
- **Refresh pinned Python base image digest** ([#213](https://github.com/vig-os/devcontainer/issues/213))
  - Update `python:3.12-slim-bookworm` pinned digest in `Containerfile` to the latest upstream value while keeping the same tag
- **Pre-commit hook removal transform preserves section comments** ([#171](https://github.com/vig-os/devcontainer/issues/171))
  - `scripts/transforms.py` keeps section comments intact while removing configured hooks during manifest sync
  - `scripts/manifest.toml` and related sync/test updates keep workspace pre-commit outputs aligned with container CI workflow changes
- **Migrate shared scripts into `vig-utils` package entrypoints** ([#217](https://github.com/vig-os/devcontainer/issues/217), [#161](https://github.com/vig-os/devcontainer/issues/161), [#179](https://github.com/vig-os/devcontainer/issues/179))
  - Shell scripts (`check-skill-names.sh`, `derive-branch-summary.sh`, `resolve-branch.sh`, `setup-labels.sh`) bundled inside `vig_utils.shell` and exposed as `vig-<name>` CLI entrypoints
  - Python scripts (`gh_issues.py`, `check-agent-identity.py`, `check-pr-agent-fingerprints.py`, `prepare-commit-msg-strip-trailers.py`) migrated into `vig-utils` modules with entrypoints
  - Agent fingerprint helpers consolidated into shared `vig_utils.utils` module
  - Callers (justfiles, pre-commit hooks, CI workflows) switched from direct script paths to `vig-utils` entrypoints
- **Restructure workspace justfile into devc/project split** ([#219](https://github.com/vig-os/devcontainer/issues/219))
  - Rename `justfile.base` to `justfile.devc` and keep devcontainer lifecycle recipes there
  - Move project-level recipes (`lint`, `format`, `precommit`, `test`, `sync`, `update`, `clean-artifacts`, `log`, `branch`) into `justfile.project`
  - Add tracked `justfile.local` template for personal recipes while keeping it ignored in downstream workspaces, and update workspace imports/manifests to the new structure
- **Update base Python image and GitHub Actions dependencies** ([#240](https://github.com/vig-os/devcontainer/issues/240))
  - Containerfile: pin `python:3.12-slim-bookworm` to latest digest
  - Bump trivy CLI v0.69.2 → v0.69.3, trivy-action v0.33.1 → v0.35.0
  - Update astral-sh/setup-uv, taiki-e/install-action, docker/build-push-action, github/codeql-action, actions/dependency-review-action, actions/attest-build-provenance
- **Bump GitHub CLI to 2.88.x**
  - Update expected `gh` version in image tests from 2.87 to 2.88
- **Manifest sync includes `sync-main-to-dev` workflow** ([#278](https://github.com/vig-os/devcontainer/issues/278))
  - Add `.github/workflows/sync-main-to-dev.yml` to `scripts/manifest.toml` so workspace sync includes the release-to-dev PR automation workflow

### Removed

- **`post-release.yml`** — replaced by `sync-main-to-dev.yml` ([#172](https://github.com/vig-os/devcontainer/issues/172))
- **`scripts/prepare-build.sh`** — merged into `build.sh` ([#48](https://github.com/vig-os/devcontainer/issues/48))
- **`scripts/sync-prs-issues.sh`** — deprecated sync script ([#48](https://github.com/vig-os/devcontainer/issues/48))
- **`test.yml` workflow** — replaced by `ci.yml` ([#48](https://github.com/vig-os/devcontainer/issues/48))
- **Stale `.github_data/` directory** — 98 files superseded by `docs/issues/` and `docs/pull-requests/` ([#91](https://github.com/vig-os/devcontainer/issues/91))
- **Legacy standalone script copies** ([#217](https://github.com/vig-os/devcontainer/issues/217))
  - Removed `scripts/check-agent-identity.py`, `scripts/check-skill-names.sh`, `scripts/derive-branch-summary.sh`, `scripts/resolve-branch.sh` — now in `vig-utils`
  - Removed `assets/workspace/.devcontainer/scripts/gh_issues.py`, `check-pr-agent-fingerprints.py`, `prepare-commit-msg-strip-trailers.py` — now in `vig-utils`
  - Removed `scripts/utils.py` shim — superseded by `vig_utils.utils`

### Fixed

- **`just` default recipe hidden by lint recipe** ([#254](https://github.com/vig-os/devcontainer/issues/254))
  - The `default` recipe must appear before any other recipe in the justfile; `lint` was placed first, shadowing the recipe listing
  - Moved `default` recipe above `lint` to restore `just` with no arguments showing available recipes
- **Broken `gh-issues --help` guard in justfile recipe** ([#173](https://github.com/vig-os/devcontainer/issues/173))
  - `gh-issues` CLI has no `--help` flag, so the availability check always failed even when the binary was installed
  - Removed the broken guard; binary availability is now verified by the image test suite
- **Smoke-test redeploy preserves synced docs directories** ([#262](https://github.com/vig-os/devcontainer/issues/262))
  - `init-workspace.sh --smoke-test` now excludes `docs/issues/` and `docs/pull-requests/` from `rsync --delete`
  - Re-deploying smoke assets no longer removes docs synced by `sync-issues`
- **Prepare-release uses scoped app tokens for protected branch writes** ([#268](https://github.com/vig-os/devcontainer/issues/268))
  - `prepare-release.yml` now uses `COMMIT_APP_*` for git/ref and `commit-action` operations that touch `dev` and release refs
  - Draft PR creation in prepare-release now uses `RELEASE_APP_*` token scope for pull-request operations
- **generate-docs picks up unreleased TBD version on release branches** ([#271](https://github.com/vig-os/devcontainer/issues/271))
  - `get_version_from_changelog()` and `get_release_date_from_changelog()` now skip entries without a concrete release date
- **PR fingerprint check false positives on plain-text AI tool mentions** ([#274](https://github.com/vig-os/devcontainer/issues/274))
  - `contains_agent_fingerprint` now restricts name matching to attribution-context lines (e.g. "generated by", "authored by") instead of scanning the entire content
  - Wire up `allow_patterns` from `agent-blocklist.toml` to strip known-safe text (dotfile paths, doc filenames) before checking
- **Release candidate publish retags loaded images before push** ([#281](https://github.com/vig-os/devcontainer/issues/281))
  - `release.yml` now tags `ghcr.io/vig-os/devcontainer:X.Y.Z-arch` artifacts as `X.Y.Z-rcN-arch` before `docker push` in candidate runs
  - Prevents publish failures caused by pushing candidate tags that were never created locally after `docker load`
- **Pinned commit-action to the malformed path fix release** ([#286](https://github.com/vig-os/devcontainer/issues/286))
  - Updated smoke-test and release-related workflows to `vig-os/commit-action@c0024cbad0e501764127cccab732c6cd465b4646` (`v0.1.5`)
  - Resolves failures when commit-action receives `FILE_PATHS: .` and accidentally includes invalid `.git/*` tree paths
- **Smoke-test deploy commit no longer references non-local issue IDs** ([#284](https://github.com/vig-os/devcontainer/issues/284))
  - `assets/smoke-test/.github/workflows/repository-dispatch.yml` no longer injects `Refs: #258` into automated `chore: deploy <tag>` commits in the smoke-test repository
  - Added maintainer note that workflow-template changes require manual redeploy to `vig-os/devcontainer-smoke-test` and promotion through PRs to `main`
- **Install name sanitization trims invalid package boundaries** ([#291](https://github.com/vig-os/devcontainer/issues/291))
  - `install.sh` now normalizes sanitized project names to ensure they start/end with alphanumeric characters before passing `SHORT_NAME`
  - `init-workspace.sh` mirrors the same normalization so generated `pyproject.toml` names cannot end with separators like `_`

### Security

- **Eliminated 13 transitive vulnerabilities in BATS test dependencies** ([#37](https://github.com/vig-os/devcontainer/issues/37))
  - Bumped bats-assert from v2.1.0 to v2.2.0, which dropped a bogus runtime dependency on the `verbose` npm package
  - Removed entire transitive dependency tree: engine.io, debug, node-uuid, qs, tough-cookie, ws, xmlhttprequest, form-data, request, sockjs, and others (50+ packages reduced to 5)
  - Cleaned 13 now-unnecessary GHSA exceptions from `.github/dependency-review-allow.txt`
- **Go stdlib CVEs from gh binary accepted and documented** ([#37](https://github.com/vig-os/devcontainer/issues/37))
- CVE-2025-68121, CVE-2025-61726, CVE-2025-61728, CVE-2025-61730 added to `.trivyignore`
- Vulnerabilities embedded in statically-linked GitHub CLI binary; low exploitability in devcontainer context
- Each entry includes risk assessment, justification, and 3-month expiration date to force re-review
- Awaiting upstream `gh` release with Go 1.25.7 or later
- **GHSA-wvrr-2x4r-394v (bats-file false positive) accepted in dependency review** ([#37](https://github.com/vig-os/devcontainer/issues/37))
- Added to `.github/dependency-review-allow.txt` with 6-month expiration date enforced by CI
- **Upgraded pip** in Containerfile to fix CVE-2025-8869 (symbolic link extraction vulnerability) ([#37](https://github.com/vig-os/devcontainer/issues/37))
- **Digest-pinned base image** (`python:3.12-slim-bookworm`) with SHA256 checksum verification for all downloaded binaries and `.trivyignore` risk-assessment policy in Containerfile ([#50](https://github.com/vig-os/devcontainer/issues/50))
- **Minisign signature verification** for cargo-binstall downloads ([#50](https://github.com/vig-os/devcontainer/issues/50))
- **GitHub Actions and Docker actions pinned to commit SHAs** across all workflows ([#50](https://github.com/vig-os/devcontainer/issues/50))
- **Pre-commit hook repos pinned to commit SHAs** ([#50](https://github.com/vig-os/devcontainer/issues/50))
- **Workflow permissions hardened** with least-privilege principle and explicit token scoping ([#50](https://github.com/vig-os/devcontainer/issues/50))
- **Input sanitization** — inline expression interpolation replaced with environment variables in workflow run blocks to prevent injection ([#50](https://github.com/vig-os/devcontainer/issues/50))
- **Update vulnerable Python dependencies** ([#88](https://github.com/vig-os/devcontainer/issues/88))
  - Add uv constraints for transitive dependencies: `urllib3>=2.6.3`, `filelock>=3.20.3`, and `virtualenv>=20.36.1`
  - Regenerate `uv.lock` with patched resolutions (`urllib3 2.6.3`, `filelock 3.25.0`, `virtualenv 21.1.0`)
- **Temporary Trivy exception for CVE-2025-15558 in gh binary** ([#122](https://github.com/vig-os/devcontainer/issues/122))
  - Added `CVE-2025-15558` to `.trivyignore` with risk assessment, upstream dependency context, and an expiration date
  - Keeps CI vulnerability scan unblocked while waiting for an upstream `gh` release that includes the patched `github.com/docker/cli` dependency

## [0.2.1](https://github.com/vig-os/devcontainer/releases/tag/0.2.1) - 2026-01-28

### Added

- **Manual target branch specification** for sync-issues workflow
  - Added `target-branch` input to `workflow_dispatch` trigger for manually specifying commit target branch
  - Allows explicit branch selection when triggering workflow manually (e.g., `main`, `dev`)
- **cargo-binstall** in Containerfile
  - Install via official install script; binaries in `/root/.cargo/bin` with `ENV PATH` set
  - Version check in `tests/test_image.py`
- **typstyle** linting
  - Install via `cargo-binstall` in Containerfile
  - Version check in test suite
  - Pre-commit hook configuration for typstyle
- **Just command runner** installation and version verification
  - Added installation of the latest version of `just` (1.46.0) in the Containerfile
  - Added tests to verify `just` installation and version in `test_image.py`
  - Added integration tests for `just` recipes (`test_just_default`, `test_just_help`, `test_just_info`, `test_just_pytest`)
- **GitHub Actions workflow for multi-architecture container image publishing** (`.github/workflows/release.yml`)
  - Automated build and publish workflow triggered on semantic version tags (X.Y.Z)
  - Multi-architecture support (amd64, arm64) with parallel builds on native runners
  - Image testing before push: runs `pytest tests/test_image.py` against built images
  - Manual dispatch support for testing workflow changes without pushing images (default version: 99.0.1)
  - Optional manual publishing: `workflow_dispatch` can publish images/manifests when `publish=true` (default false)
  - Architecture validation and dynamic selection: users can specify single or multiple architectures (amd64, arm64) with validation
  - Comprehensive error handling and verification steps
  - OCI-standard labels via `docker/metadata-action`
  - Build log artifacts for debugging (always uploaded for manual dispatch and on failure)
  - Multi-architecture manifest creation for automatic platform selection
  - Centralized version extraction job for reuse across build and manifest jobs
  - Concurrency control to prevent duplicate builds
  - Timeout protection (60 minutes for builds, 10 minutes for manifest)
- **GitHub Actions workflow for syncing issues and PRs** (`.github/workflows/sync-issues.yml`)
  - Automated sync of GitHub issues and PRs to markdown files in `.github_data/`
  - Runs on schedule (daily), manual trigger, issue events, and PR events
  - Smart branch selection: commits to `main` when PRs are merged into `main`, otherwise commits to `dev`
  - Cache-based state management to track last sync timestamp
  - Force update option for manual workflow dispatch
- **Enhanced test suite**
  - Added utility function tests (`tests/test_utils.py`) for `sed_inplace` and `update_version_line`
  - Improved test organization in justfile with grouped test commands (`just test-all`, `just test-image`, `just test-utils`)
- **Documentation improvements**
  - Added workflow status badge to README template showing publish workflow status
  - Simplified contribution guidelines by removing QEMU build instructions

### Changed

- **Sync-issues workflow branch protection bypass**
  - Added GitHub App token generation step using `actions/create-github-app-token@v2`
  - Updated commit-action to use GitHub App token for bypassing branch protection rules
  - Updated `vig-os/commit-action` from `v0.1.1` to `v0.1.3`
  - Changed commit-action environment variable from `GITHUB_TOKEN`/`GITHUB_REF` to `GH_TOKEN`/`TARGET_BRANCH` to match action's expected interface
- **Devcontainer test fixtures** (`tests/conftest.py`)
  - Shared helpers for `devcontainer_up` and `devcontainer_with_sidecar`: path resolution, env/SSH, project yaml mount, run up, teardown
  - `devcontainer_with_sidecar` scope set to session (one bring-up per session for sidecar tests)
  - Cleanup uses same approach as `just clean-test-containers` (list containers by name, `podman rm -f`) so stacks are torn down reliably
  - Redundant imports removed; fixture logic simplified for maintainability
- **Build process refactoring**
  - Separated build preparation into dedicated `prepare-build.sh` script
  - Handles template replacement, asset copying, and README version updates
  - Improved build script with `--no-cache` flag support and better error handling
- **Development workflow streamlining**
  - Simplified contribution guidelines: removed QEMU build instructions and registry testing complexity
  - Consolidated test commands in justfile for better clarity
  - Updated development setup instructions to reflect simplified workflow
- **Package versions**
  - Updated `ruff` from 0.14.10 to 0.14.11 in test expectations

### Removed

- **Deprecated justfile test recipe and test**
  - Removed deprecated test command from justfile
  - Removed deprecated test for default recipe in justfile (`TestJustIntegration.test_default_recipe_includes_check`)
- **Registry testing infrastructure** (moved to GitHub Actions workflow)
  - Removed `scripts/push.sh` (455 lines) - functionality now in GitHub Actions workflow
  - Removed `tests/test_registry.py` (788 lines) - registry tests now in CI/CD pipeline
  - Removed `scripts/update_readme.py` (80 lines) - README updates handled by workflow
  - Removed `scripts/utils.sh` (75 lines) - utilities consolidated into other scripts
  - Removed `just test-registry` command - no longer needed with automated workflow

### Fixed

- **Multi-platform container builds** in Containerfile
  - Removed default value from `TARGETARCH` ARG to allow Docker BuildKit's automatic platform detection
  - Fixes "Exec format error" when building for different architectures (amd64, arm64)
  - Ensures correct architecture-specific binaries are downloaded during build
- **Image tagging after podman load** in publish workflow
  - Explicitly tag loaded images with expected name format (`ghcr.io/vig-os/devcontainer:VERSION-ARCH`)
  - Fixes test failures where tests couldn't find the image after loading from tar file
  - Ensures proper image availability for testing before publishing
- **GHCR publish workflow push permissions**
  - Authenticate to `ghcr.io` with the repository owner and token context, and set explicit job-level `packages: write` permissions to prevent `403 Forbidden` errors when pushing layers.
- **Sync-issues workflow branch determination logic**
  - Fixed branch selection to prioritize manual `target-branch` input when provided via `workflow_dispatch`
  - Improved branch detection: manual input → PR merge detection → default to `dev`
- **Justfile default recipe conflict**
  - Fixed multiple default recipes issue by moving `help` command to the main justfile
  - Removed default command from `justfile.project` and `justfile.base` to prevent conflicts
  - Updated just recipe tests to handle variable whitespace in command output formatting
- **Invalid docker-compose.project.yaml**
  - Added empty services section to docker-compose.project.yaml to fix YAML validation
- **Python import resolution in tests**
  - Fixed import errors in `tests/test_utils.py` by using `importlib.util` for explicit module loading
  - Improved compatibility with static analysis tools and linters
- **Build script improvements**
  - Fixed shellcheck warnings by properly quoting script paths
  - Improved debug output and error messages

## [0.2.0](https://github.com/vig-os/devcontainer/releases/tag/0.2.0) - 2026-01-06

### Added

- **Automatic version check** for devcontainer updates with DRY & SOLID design
  - Checks GitHub API for new releases and notifies users when updates are available
  - Silent mode with graceful failure (no disruption to workflow)
  - Configurable check interval (default: 24 hours) with spam prevention
  - Mute notifications for specified duration (`just check 7d`, `1w`, `12h`, etc.)
  - Enable/disable toggle (`just check on|off`)
  - One-command update: `just update` downloads install script and updates template files
  - Configuration stored in `.devcontainer/.local/` (gitignored, machine-specific)
  - Auto-runs on `just` default command (can be disabled)
  - Comprehensive test suite (`tests/test_version_check.py`) with 24 tests covering all functionality
- **One-line install script** (`install.sh`) for curl-based devcontainer deployment
  - Auto-detection of podman/docker runtime (prefers podman)
  - Auto-detection and sanitization of project name from folder name (lowercase, underscores)
  - OS-specific installation instructions when runtime is missing (macOS, Ubuntu, Fedora, Arch, Windows)
  - Runtime health check with troubleshooting advice (e.g., "podman machine start" on macOS)
  - Flags: `--force`, `--version`, `--name`, `--dry-run`, `--docker`, `--podman`, `--skip-pull`
- `--no-prompts` flag for `init-workspace.sh` enabling non-interactive/CI usage
- `SHORT_NAME` environment variable support in `init-workspace.sh`
- Test suite for install script (`tests/test_install_script.py`) with unit and integration tests
- `just` as build automation tool (replaces `make`)
- Layered justfile architecture: `justfile.base` (managed), `justfile.project` (team-shared), `justfile.local` (personal)
- Generic sidecar passthrough: `just sidecar <name> <recipe>` for executing commands in sidecar containers
- Documentation generation system (`docs/generate.py`) with Jinja2 templates
- Python project template with `pyproject.toml` and standard structure (`src/`, `tests/`, `docs/`)
- Pre-built Python virtual environment with common dev/science dependencies (numpy, scipy, pandas, matplotlib, pytest, jupyter)
- Auto-sync Python dependencies on container attach via `uv sync`
- `UV_PROJECT_ENVIRONMENT` environment variable for instant venv access without rebuild
- `pip-licenses` pre-commit hook for dependency license compliance checking (blocks GPL-3.0/AGPL-3.0)
- Pre-flight container cleanup check in test suite with helpful error messages
- `just clean-test-containers` recipe for removing lingering test containers
- `PYTEST_AUTO_CLEANUP` environment variable for automatic test container cleanup
- `docker-compose.project.yaml` for team-shared configuration (git-tracked, preserved during upgrades)
- `docker-compose.local.yaml` for personal configuration (git-ignored, preserved during upgrades)
- Build-time manifest generation for optimized placeholder replacement
- `tests/CLEANUP.md` documentation for test container management

### Changed

- `ORG_NAME` now defaults to `"vigOS/devc"` instead of requiring user input
- `init-workspace.sh` now escapes special characters in placeholder values (fixes sed errors with `/` in ORG_NAME)
- Documentation updated with curl-based install as primary quick start method
- **BREAKING**: Replaced `make` with `just` - all build commands now use `just` (e.g., `just test`, `just build`, `just push`)
- **Versioning scheme**: Switched from X.Y format to Semantic Versioning (X.Y.Z format).
All new releases use MAJOR.MINOR.PATCH format (e.g., 0.2.0).
The previous v0.1 release is kept as-is for backwards compatibility.
- **Package versions**: Bumped tool and project versions from previous release:
  - `uv` (0.9.17 → 0.9.21)
  - `gh` (2.83.1 → 2.83.2)
  - `pre-commit` (4.5.0 → 4.5.1)
  - `ruff` (0.14.8 → 0.14.10)
- VS Code Python interpreter now points to pre-built venv (`/root/assets/workspace/.venv`)
- Test container cleanup check runs once at start of `just test` instead of each test phase
- **BREAKING**: Docker Compose file hierarchy now uses `project.yaml` and `local.yaml` instead of `override.yml`
- Socket detection prioritizes Podman over Docker Desktop on macOS and Linux
- `{{TAG}}` placeholder replacement moved to container with build-time manifest generation (significantly faster initialization)
- Socket mount configuration uses environment variable with fallback: `${CONTAINER_SOCKET_PATH:-/var/run/docker.sock}`
- `initialize.sh` writes socket path to `.env` file instead of modifying YAML directly
- `init-workspace.sh` simplified: removed cross-platform `sed` handling (always runs in Linux)

### Removed

- Deprecated `version` field from all Docker Compose files
- `:Z` SELinux flag from socket mounts (incompatible with macOS socket files)
- `docker-compose.override.yml` (replaced by `project.yaml` and `local.yaml`)
- `docker-compose.sidecar.yaml` (merged into main `docker-compose.yml`)

### Fixed

- Test failures from lingering containers between test phases
(now detected and reported before test run; added `PYTEST_SKIP_CONTAINER_CHECK` environment variable)
- Improved error messages for devcontainer startup failures
- SSH commit signing: Changed `user.signingkey` from file path to email identifier to support SSH agent forwarding.
  Git now uses the SSH agent for signing by looking up the email in allowed-signers and matching with the agent key.
- Fixed `gpg.ssh.allowedSignersFile` path to use container path instead of host path after copying git configuration.
- Automatically add git user email to allowed-signers file during setup to ensure commits can be signed and verified.
- macOS Podman socket mounting errors caused by SELinux `:Z` flag on socket files
- Socket detection during tests now matches runtime behavior (Podman-first)

## [0.1](https://github.com/vig-os/devcontainer/releases/tag/0.1) - 2025-12-10

### Core Image

- Development container image based on Python 3.12 (Debian Trixie)
- Multi-architecture support (AMD64, ARM64)
- System tools: git, gh (GitHub CLI), curl, openssh-client, ca-certificates
- Python tools: uv, pre-commit, ruff
- Pre-configured development environment with minimal overhead

### Devcontainer Integration

- VS Code devcontainer template with init-workspace script setting organization and project name
- Docker Compose orchestration for flexible container management
- Support for mounting additional folders via docker-compose.override.yml
- Container lifecycle scripts `post-create.sh`, `initialize.sh` and `post-attach.sh` for seamless development setup
- Automatic Git configuration synchronization from host machine
- SSH commit signing support with signature verification
- Focused `.devcontainer/README.md` with version tracking, lifecycle documentation, and workspace configuration guide
- User-specific `workspace.code-workspace.example` for multi-root VS Code workspaces (actual file is gitignored)

### Testing Infrastructure

- Three-tiered test suite: image tests, integration tests, and registry tests
- Automated testing with pytest and testinfra
- Registry tests with optimized minimal Containerfile (10-20s builds)
- Session-scoped fixtures for efficient test execution
- Comprehensive validation of push/pull/clean workflows
- Tests verify devcontainer README version in pushed images
- Helper function tests for README update utilities

### Automation and Tooling

- Justfile with build, test, push, pull, and clean recipes
- Automated version management and git tagging
- Automatic README.md updates with version and image size during releases
- Push script with multi-architecture builds and registry validation
- Setup script for development environment initialization
- `update_readme.py` helper script for patching README metadata (version, size, development reset)
- Automatic devcontainer README version updates during releases

### Documentation and Templates

- GitHub issue templates (bug report, feature request, task)
- Pull request template with comprehensive checklist
- Complete project documentation (README.md, CONTRIBUTE.md, TESTING.md)
- Detailed testing strategy and workflow documentation
- Push script updates README files in both project and assets
