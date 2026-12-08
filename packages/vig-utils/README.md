# vig-utils

Reusable CLI utilities for repository automation, release management, policy enforcement, and workspace tooling.

This package is used both in this repository and in downstream workspaces synced from it.

## Install

```bash
pip install vig-utils
```

For local development in this repo:

```bash
uv sync --all-extras
uv run check-action-pins --help
```

## What is included

`vig-utils` exposes Python CLIs and shell-wrapper CLIs through `project.scripts` in `pyproject.toml`.

| Command | Type | Purpose |
|---|---|---|
| `validate-commit-msg` | Python | Enforce commit message standard |
| `check-action-pins` | Python | Ensure GitHub Actions are SHA pinned |
| `prepare-changelog` | Python | Validate/prepare/finalize/reset/unprepare changelog |
| `release-version` | Python | Compute the release train's publish version from a pre-release format |
| `gh-app-provision` | Python | Create a GitHub App from a manifest and store its credentials as secrets ([guide](../../docs/GITHUB_APP_PROVISIONING.md)) |
| `gh-issues` | Python | Rich issue/PR dashboard via `gh` |
| `prepare-commit-msg-strip-trailers` | Python | Remove blocked trailers from commit messages |
| `check-agent-identity` | Python | Block commits from agent fingerprints in author identity |
| `check-pr-agent-fingerprints` | Python | Block PR title/body fingerprints |
| `resolve-branch` | Shell wrapper | Parse branch name from `gh issue develop --list` output |
| `derive-branch-summary` | Shell wrapper | Generate branch-summary slug from an issue title |
| `check-skill-names` | Shell wrapper | Enforce skill directory naming convention |
| `setup-labels` | Shell wrapper | Sync labels from `.github/label-taxonomy.toml` |
| `harness` | Python | Harness mechanism; `harness check` validates the harness config ([ADR](../../docs/rfcs/ADR-harness.md)) |
| `vig-utils` | Python | Utility entrypoint (`version`, `sed`) for sync/build scripts |

## Command reference

### `validate-commit-msg`

Validates commit messages against the project standard.

Canonical standard: [`docs/COMMIT_MESSAGE_STANDARD.md`](../../docs/COMMIT_MESSAGE_STANDARD.md)

```bash
validate-commit-msg <message-file> \
  [--types TYPE,...] \
  [--scopes SCOPE,...] \
  [--refs-optional-types TYPE,...] \
  [--require-scope] \
  [--blocked-patterns PATH]
```

Examples:

```bash
validate-commit-msg .git/COMMIT_EDITMSG
validate-commit-msg .git/COMMIT_EDITMSG --scopes setup,ci,vigutils --require-scope
```

### `check-action-pins`

Validates that external workflow `uses:` references are pinned to a 40-char commit SHA.

```bash
check-action-pins [--repo-root PATH] [--verbose]
```

Examples:

```bash
check-action-pins
check-action-pins --verbose
check-action-pins --repo-root /path/to/repo
```

### `prepare-changelog`

Manages `CHANGELOG.md` in Keep a Changelog format.

```bash
prepare-changelog validate [FILE]
prepare-changelog prepare <VERSION> [FILE]
prepare-changelog finalize <VERSION> <YYYY-MM-DD> [FILE] [--github-repository OWNER/REPO]
prepare-changelog reset [FILE]
prepare-changelog unprepare [FILE]
```

`finalize` needs a repository slug for the release link: use `GITHUB_REPOSITORY` (as in GitHub Actions) or pass `--github-repository` after the optional file path.

Examples:

```bash
prepare-changelog validate
prepare-changelog prepare 0.3.0
prepare-changelog finalize 0.3.0 2026-03-04
prepare-changelog finalize 0.3.0 2026-03-04 CHANGELOG.md --github-repository my-org/my-repo
prepare-changelog reset
prepare-changelog unprepare
```

### `release-version`

Computes the bare publish version (`X.Y.Z` or `X.Y.Z-<pre-release>`) for the
release train from a pre-release format string (`{N}` counter, `{YYYYMMDD}`
date; default `rc{N}`), reading existing tags from stdin and printing
`$GITHUB_OUTPUT` lines. Refuses a format switch that would publish a version
below an existing tag of the same `X.Y.Z`
([#1746](https://github.com/vig-os/devkit/issues/1746)).

```bash
git ls-remote --tags --refs origin "v1.2.3" "v1.2.3-*" | sed 's#.*refs/tags/##' \
  | release-version --version 1.2.3 --kind candidate --format 'alpha.{N}' --tag-prefix v
# publish_version=1.2.3-alpha.1
# next_n=1
```

### `gh-issues`

Displays open issues and pull requests in rich terminal tables.

Notes:
- Uses `gh` CLI (`gh issue list`, `gh pr list`, GraphQL calls).
- Expects an authenticated GitHub CLI session in the target repository.

```bash
gh-issues
```

### `prepare-commit-msg-strip-trailers`

Prepare-commit-msg hook helper that removes blocked trailer lines using patterns from `.github/agent-blocklist.toml`.

```bash
prepare-commit-msg-strip-trailers <path-to-COMMIT_EDITMSG>
```

### `check-agent-identity`

Checks git author/committer values against names/emails in `.github/agent-blocklist.toml`.

Behavior:
- Returns `0` in CI (`CI=true` or `GITHUB_ACTIONS=true`).
- Returns `1` when blocked identity content is found.

```bash
check-agent-identity
```

### `check-pr-agent-fingerprints`

Checks PR title/body content for blocked fingerprints.

Inputs are read from environment variables:
- `PR_TITLE`
- `PR_BODY`

```bash
PR_TITLE="..." PR_BODY="..." check-pr-agent-fingerprints
```

### `resolve-branch`

Reads tab-separated lines from stdin (`branch<TAB>url`) and prints first branch.

```bash
gh issue develop --list | resolve-branch
```

### `derive-branch-summary`

Produces a short kebab-case summary for branch names from an issue title.

```bash
derive-branch-summary "<issue-title>" [naming_rule_path] [model_tier]
```

Environment variables:
- `BRANCH_SUMMARY_CMD`: test override command (stdout used as summary)
- `BRANCH_SUMMARY_MODEL`: default model tier (if arg not provided)
- `DERIVE_BRANCH_TIMEOUT`: timeout seconds (default `30`)

### `check-skill-names`

Enforces skill directory pattern: `[a-z0-9][a-z0-9_-]*`

```bash
check-skill-names [skills_dir]
```

Examples:

```bash
check-skill-names
check-skill-names .claude/skills
```

### `setup-labels`

Creates/updates repository labels from `.github/label-taxonomy.toml`.

```bash
setup-labels [--repo owner/repo] [--prune] [--dry-run]
```

Examples:

```bash
setup-labels --dry-run
setup-labels --repo vig-os/devkit
setup-labels --repo vig-os/devkit --prune
```

#### Repo-local taxonomy extension

An optional `.github/label-taxonomy.local.toml` (same `[[labels]]` schema)
declares repo-specific labels. It is never devkit-managed — the scaffold/upgrade
step neither creates nor overwrites it — mirroring the justfile layering
(managed base -> repo-owned local layer). When present, `setup-labels` merges it
into the effective taxonomy: its labels are created/updated alongside the
canonical ones, `--prune` only deletes labels absent from *both* files, and on a
`name` collision the local entry wins (overrides the canonical
color/description). `--dry-run` previews the merged result.

### `harness check`

Validates a consumer's harness config against the versioned config contract of
[ADR-harness](../../docs/rfcs/ADR-harness.md) §2, then runs the conformance
invariants.

```bash
harness check [--root PATH] [--ref REF]
```

- Reads `docs/process/harness.yaml`, `docs/process/ownership.yaml`,
  `<tracking.dir>/milestones.yaml`, the `tracking.now_source` file and the
  header lines of the ADRs in `adr.dir`. `--ref` reads them at a git ref
  instead of the working tree, as a guard does for a PR's base.
- `contract:` lives in `harness.yaml` and selects the schema major
  (`vig_utils/harness/schemas/<file>.v<major>.schema.json`) of every file.
  Write it as an integer (`1`) or a quoted string (`"1.0"`); an unquoted `1.0`
  is a YAML float and is rejected. This devkit reads contract 1.
- Unknown keys fail, except top-level `x-*` mappings and `deliver.settings`.
  Absent keys take the defaults written in the schemas.
- `tracking.vocabulary.<axis>.add` extends the default kinds, statuses,
  severities and methods; an added severity must name its `urgency`
  (a `triage.urgency` member or `derived`). Defaults cannot be removed or
  renamed in contract 1.
- YAML booleans are only `true` and `false` (YAML 1.2): `on`, `off`, `yes` and
  `no` are strings, so `waiting: [{key: x, on: owner}]` reads as written.
- Every source file is read literally: git pathspec magic is not interpreted,
  and a symlink (the file or a directory on its path) is an error.
- Invariants: every ADR `Areas` name is in `ownership.yaml: areas`, no
  ownership glob repeats an ADR `Scope` glob, and every filed edge item passes
  triage: it names a `concern`, and its urgency is not below that concern's
  `triage.floor`. The `tracking.views` paths are pairwise distinct, no file
  view lies inside `views.briefs`, and none is a harness config file or under
  `docs/process/`. `harness check` also loads the tracking items, so an item
  `harness validate` rejects fails it too.
- Exit codes: `0` valid (deprecation warnings go to stderr), `1` any config
  error or invariant failure (every finding is printed), `2` usage error.

### `harness validate`

Validates the tracking items (ADR-harness §2) against the config.

```bash
harness validate [--root PATH] [--ref REF]
```

- Every `*.yaml` directly in `tracking.dir`, except `milestones.yaml` and the
  now source, is a list of items checked against
  `vig_utils/harness/schemas/items.v<major>.schema.json`.
- Keys and aliases are unique together. `kind`, `status`, `severity` and each
  verify `method` are in the merged vocabulary; `concern` is in
  `triage.concerns`; `milestone` is a milestone id; every area is in
  `ownership.yaml: areas`; every `source` path lies under a
  `refcheck.source_roots` root (whether it exists is refcheck R3's check).
- `depends_on` and a `[[key]]` `found_in` resolve to an item, and `depends_on`
  has no cycle. The edge fields (`severity`, `concern`, `found_in`, `repro`)
  appear only on kinds with the `edge` role; an edge item without a `severity`
  has the default one.
- The now source's `focus` and `waiting` keys resolve, and `waiting.on` is
  `owner`, `external` or an item.
- The remaining filing rules (`found_in` and `repro` required, the repro file
  and its marker, the per-PR cap, the surface) belong to prcheck's
  `edge_items` rule.
- Severities order by urgency, least urgent first: `triage.urgency` reversed,
  with `derived` directly below `next`, and an added severity after the
  defaults of the same urgency. `triage.urgency` must keep `blocking`,
  `attached`, `next` and `backlog` in that order.
- Exit codes: `0` valid, `1` any config or item error, `2` usage error.

### `harness render`

Writes the generated tracking views (ADR-harness §2) from the working tree.

```bash
harness render [--root PATH] [--check]
```

- `tracking.views.roadmap`: one table per milestone, in roadmap order, spliced
  between a `<!-- harness:roadmap:begin -->` line and a
  `<!-- harness:roadmap:end -->` line of an otherwise hand-written file. An
  absent file is created with a title and the block; a file without exactly
  one marker pair is an error and is left untouched.
- `tracking.views.matrix`: the verification matrix, one row per item and one
  column per verify method. Render owns only a matrix that carries its
  generated line: an existing file without it is an error and is never
  overwritten.
- `tracking.views.briefs`: `<id>.md` for every open milestone (one with an open
  item), listing its ready items (open, with every `depends_on` item closed),
  their source paths and verify refs. A generated brief whose milestone is no
  longer open is deleted; files without the generated line are never touched.
- `tracking.views.now`: the now source plus the active milestone
  (`now.milestone`, else the first milestone with an open item). Render owns
  this file whatever it holds: the scaffold seeds it and ADR §7 says render
  rewrites it.
- Rows are ordered by milestone, kind, most urgent severity first, then key.
  Wholly generated files carry the line
  ``<!-- Generated by `harness render`; do not edit. -->``. It names no path,
  so changing `tracking.dir` never strands earlier briefs.
- Every view is planned, and every current file read, before anything is
  written, so a config, read or ownership error writes nothing. A file-system
  error part-way through is reported, but the views already written stay
  written until the next successful render.
- The view-path rule of `harness check` is checked first.
- The governing-ADRs block: in every per-folder `AGENTS.md` of a context
  directory holding a `<!-- harness:governing-adrs:begin -->` / `end -->`
  pair, the lines between the markers list the live ADRs whose `Scope` roots
  at that folder; text outside the markers is never touched, and a file with
  no marker is left alone. The ADR index is not rendered; refcheck R4 checks
  its rows.
- `--check` writes nothing and lists every view that is out of date.
- Exit codes: `0` views written or up to date, `1` any config or item error, a
  view-path collision, a roadmap without its markers, a matrix render does not
  own, an unreadable view, a failed write, or drift under `--check`; `2` usage
  error.

### `harness refcheck`

Runs the reference rules of ADR-harness §5 that `refcheck.rules` lists; every
other rule prints `Rn: disabled`.

```bash
harness refcheck [--root PATH] [--base REF]
```

- With `--base`, the rules and their inputs are read at that ref, never from
  the change under test, and the working tree is judged by them.
- R1–R5: references, links and anchors, item paths, ADR names and index, the
  probe index. R6: no key or alias on the base disappears. R9: every ADR has
  `Scope` and `Areas` header lines. R10: an ADR accepted on the base changes
  only in its header lines, by one `> Superseded by ADR-NNNN` note under its
  title, or by sections appended under `adr.amendment_heading` (one unindented
  ATX heading line such as `## Amendment`; the config rejects anything else).
- R8: every `` `<ref_prefix><dotted.key>` `` code span names a key of the TOML
  `refcheck.settings.file`, and a ``(default `VALUE`)`` right after it equals
  the file's value. Accepted ADRs are checked in their header lines only.
- R6 and R10 compare with the base, so they fail without `--base`.
- R7: the context layout of ADR-harness §7. The root and every context
  directory (where a live ADR `Scope` glob, an `area_paths` glob or
  `context.extra_dirs` roots) hold an `AGENTS.md` and a `CLAUDE.md` whose first
  non-blank line is `@AGENTS.md`; each pair, with the files it imports, stays
  within `context.root_max_lines` or `context.nested_max_lines`; generated
  blocks (`<!-- harness:<name>:begin -->` … `end -->`) appear only in nested
  files and pair up there; no auto-loaded file imports (`@path`, followed
  through imported files) or embeds (`![..](path)`) a `context.volatile` file
  or a symlink; and the loaded bytes along each
  root-to-directory path stay within `context.path_max_bytes` when it is set. The details are in the docstring of `vig_utils/harness/context.py`.
- Every run appends one `harness.refcheck` event to `.harness/events.jsonl`
  (see [Harness events](#harness-events-vig_utilsharnessevents)); a record that
  cannot be written or stamped is a warning and never changes the exit code.
- The rule details and known limits are in the docstring of
  `vig_utils/harness/refcheck.py`.
- Exit codes: `0` every listed rule passes, `1` any failure, unreadable input,
  bad base or unreadable diff, `2` usage error.

### `harness context template`

Prints an `AGENTS.md` template for a context directory; R7 names this command
when a directory lacks its `AGENTS.md`. Nothing is written: a new auto-loaded
file is a context decision, so the consumer writes it.

```bash
harness context template DIR > DIR/AGENTS.md
printf '@AGENTS.md\n' > DIR/CLAUDE.md
```

- `DIR` is relative to the repository root; `.` is the root, whose template
  holds no generated block. A nested template holds the empty governing-ADRs
  block.
- Exit codes: `0` printed, `2` usage error (an absolute path or one that leaves
  the root).

### `harness context diff`

Records one `context.prefix_changed` event when a push changed a file of the
measured set: the auto-loaded `AGENTS.md`/`CLAUDE.md` files, every file their
`@` imports reach (transitively; symlinks and paths outside the repository are
not followed), plus `context.prefix_files`, derived from each side's own config.
A file counts as changed when its content differs, even at the same size. The managed
`harness-context.yml` workflow runs it on every push to the trunk.

```bash
harness context diff BEFORE AFTER [--pr N --body-file FILE] [--root PATH]
```

- A file changed when its content differs; the event carries its size on each
  side (0 when absent), `root_changed`, the PR and `approved` (the body carries
  `context.approval_marker`, read at `BEFORE`).
- A side without `docs/process/harness.yaml` measures nothing.
- Exit codes: `0` measured (an event, or nothing changed), `1` an unreadable
  ref, config or file, `2` usage error. The details are in the docstring of
  `vig_utils/harness/contextdiff.py`.

### `harness prcheck`

Runs the PR rules of ADR-harness §5 that `prcheck.rules` lists; every other rule
prints `<rule>: disabled`.

```bash
harness prcheck --base REF --body-file FILE|- [--head REF] [--pr N] [--root PATH]
```

- The config, `ownership.yaml`, the ADRs and the items are read at `--base`
  (the PR's base branch), never from the change. The changed files are the
  diff from the merge base of `--base` and `--head` (default `HEAD`) to
  `--head`, so only committed changes count; the head's items are read at
  `--head`.
- The body is parsed as CommonMark (`vig_utils.harness.prbody`): `Implements:`
  and `Cross-scope:` lines count only as plain prose, and Implements-like text
  anywhere in the raw body, hidden or look-alike forms included, revokes the
  planning-PR exemption without conferring any scope.
- `scope`: every path, both paths of a rename, is owned by an implemented
  item's areas, unlocked by an escape, in `always_allowed` or `shared`, or a
  repro test the PR files. A PR that changes only `always_allowed` paths and
  has no Implements-like text is a planning PR and needs no `Implements:` line.
- `edge_items`: the required fields, the repro test and its one-line marker,
  the triage floor, the per-PR cap on new edge items and the surface.
  `size_cap`: the counted lines (`batch.uncounted`, the generated views and
  the roadmap's generated block are not counted). `open_pr_cap`: needs `gh`
  and fails closed without it; planning PRs and owner PRs (author in
  `prcheck.owners` at the base) are not held. Without `--pr`, the PR counts as
  one more open implementation PR and never as an owner PR.
- `context_marker` lands with #2124: listing it fails with
  `listed but not implemented yet`.
- Every run whose base and head resolve appends one `harness.prcheck` event to
  `.harness/events.jsonl`, stamped from the base; it never carries body text
  or a login.
- The rule details and known limits are in the docstring of
  `vig_utils/harness/prcheck.py`.
- Exit codes: `0` every listed rule passes, `1` any failure or unreadable
  input (a bad ref, the diff, the body, an item file, `gh`), `2` usage error.

### `harness judge`

The fast judge of [ADR-harness](../../docs/rfcs/ADR-harness.md) §4, as the
three steps an agent session runs: `prepare` the request, ask the provider
(the s1 MCP, a Haiku subagent sampled `judge.haiku_samples` times, or the
agent's own judgment), then `record` the answer. `verdict` rates a recorded
call once the truth is known. `run` is the script path: `prepare`, the Haiku
API sampled `judge.haiku_samples` times, then `record`, in one command.

```bash
harness judge prepare <type> --input NAME=VALUE|NAME=@FILE [--input ...] [--root PATH]
harness judge record --call-id ID --provider s1|haiku|self \
  (--label L [--p P] | --samples A,B,C) [--model M] [--provider-call-id X] [--root PATH]
harness judge verdict <call_id> right|wrong|unsure [--root PATH]
harness judge run <type> --input NAME=VALUE|NAME=@FILE [--input ...] [--root PATH]
```

- The judgment types are data: `vig_utils/harness/judgments/<type>.json`, each
  checked against `vig_utils/harness/schemas/judgment.v1.schema.json`. Contract
  1 ships `triage.concern_urgency`, `findings.dedupe`,
  `owner_question.derivable`, `message.asks_owner`, `gate_log.failed` and
  `pr.on_demo_path`. A type names its `use_case` tag, its `kind` (`yes_no`,
  `choice`, `score`), its inputs with their `max_chars`, its labels (lowest
  first for `score`; for `yes_no` the first label is the yes answer), a fixed
  prompt template, `high_stakes`, `owner_only` and an optional
  `min_confidence`.
- `triage.concern_urgency` derives its labels from config: `<concern>/<urgency>`
  for every pair of `triage.concerns` × `triage.urgency`, and every label whose
  concern has a `triage.floor` is high-stakes.
- A consumer may override `min_confidence` per type in
  `harness.yaml: judge.types`, and nothing else. A key there that names no type
  is a config error.
- `--input NAME=@FILE` reads the file as UTF-8, relative to the current
  directory; `NAME=VALUE` takes the value as written, and `NAME=@@text` passes
  the literal `@text`. Only a regular file is read, through one open handle
  and for at most `4 * max_chars + 1` bytes (a UTF-8 character takes at most 4
  bytes): a longer file is refused without being read whole, even if it grew
  after it was opened.
  Every input of the type must be given once; an unknown, repeated,
  unreadable or over-long input is refused, never truncated.
- Prints one JSON object: `call_id` (a UUIDv4), `type`, `use_case`, `kind`,
  `labels` (in order), `haiku_samples` (`judge.haiku_samples`) and the rendered
  `prompt`.
- Stores `.harness/judge/<call_id>.prepared.json` with the type and the time
  only, created exclusively (an existing call's state is never overwritten),
  in one write and fsynced. The inputs are never written anywhere: they stay in the process. A
  symlinked `.harness/` or `.harness/judge/` is refused.
- `record` computes the confidence; a caller can never pass one. `s1` takes
  `--label` and `--p`, the probability s1 returned: `p_yes` for `yes_no` (the
  confidence is `p_yes` for the first, yes, label and `1 - p_yes` for the
  other), `p` for `choice`, the probability of `most_likely` for `score`.
  `haiku` takes `--samples` with exactly `judge.haiku_samples` labels: the label
  is the most frequent, the confidence its share (with 3 samples only unanimity
  reaches 0.85); a tie has no majority and always escalates. `self` takes
  `--label` only and has no confidence, model or provider call id.
- Escalation, in order: an `owner_only` label goes to the owner; a
  `high_stakes` label goes to the calling agent; a confidence below
  `min_confidence` goes to the agent (never for `self`). `min_confidence` is
  `judge.types.<type>.min_confidence`, else the type's own, else
  `judge.min_confidence`.
- `--model` is lowercased before it is checked and recorded, because System
  One names are capitalised (`Clef` is recorded as `clef`); it must then match
  `^[a-z0-9][a-z0-9._-]{0,63}$`. `--provider-call-id` must match
  `^[A-Za-z0-9_-]{1,64}$`. A provider other than a pinned `judge.provider` is
  refused.
- `record` prints `{label, confidence, escalate, to}` (`to` is `owner`,
  `agent` or `null`) and emits `harness.judge`. A call is recorded once, and
  only after `prepare` issued its call id. `latency_ms` is the time from
  `prepare` to `record`, so it includes the caller's own overhead.
- A call-state file under `.harness/judge/` that is torn, unparsable, of the
  wrong shape, names an unknown type, or is not a regular file (a FIFO cannot
  hang `record` or `verdict`) is an error, exit `1`, never an absent call.
- `verdict` needs a recorded call; it prints `{call_id, type, label, verdict}`
  and emits `harness.judge.verdict`. In an agent session with s1, the skill
  also rates the call with `s1_rate`.
- Telemetry never gates: when the resource stamp or the event file fails,
  `record` and `verdict` warn and the decision stands.
- `run` resolves the provider as a script must (a CLI cannot see the agent
  session's MCP servers, so it never tries s1): `auto` is `haiku` when the
  `ANTHROPIC_API_KEY` environment variable and `judge.model` are both set,
  else `self`. `judge.model` is the Haiku model id and has no devkit default,
  because a baked-in id ages silently; it must match the event's model pattern
  once lowercased, and is lowercased once, so the id sent is the id recorded.
  The key is read from the environment only, sent only as the `x-api-key`
  header over TLS with certificate and host-name verification, and never
  printed or written to state or events. A set key must be one printable ASCII
  token (no whitespace or control characters, so a CRLF `.env` line is caught);
  otherwise `run` fails with `ANTHROPIC_API_KEY is not a valid API key` (exit
  `1`), never quoting it.
- `run` with `self` (pinned, or `auto` without the key or the model) prepares
  the call, prints its request (as `prepare` does) and exits `3`: the calling
  agent judges it and records it with `record --provider self`. A `haiku` pin
  without the key or the model, and an `s1` pin (s1 exists only in agent
  sessions), are config errors (exit `1`) and prepare nothing.
- Each sample is one independent `POST /v1/messages` request (HTTPS through the
  standard library, no SDK; a 30 s timeout, 64 output tokens) with the rendered prompt; the reply's
  text, trimmed, must be exactly one of the type's labels. The samples then go
  to `record --provider haiku` with the model, so the confidence is the
  majority's share and escalation applies as above. `run` records no provider
  call id, since one id cannot stand for several requests.
- A failed sample (a timeout, a network error, a non-2xx status, or a reply
  that is not JSON, has no text or is not a label) stops the sampling; there
  are no retries. Under `auto` the call falls to `self`: exit `3` with the
  request printed and the reason on stderr. Under a `haiku` pin it is an error
  (exit `1`) naming the call, which stays prepared and unrecorded, so an agent
  can still record it. Neither case emits an event or decides anything.
- `run` prints record's `{label, confidence, escalate, to}` plus the
  `call_id`, which `verdict` needs.
- Exit codes: `0` JSON printed, `1` config or I/O error, `2` the call is
  refused (unknown type, bad input, unknown or already recorded call) or a
  usage error, `3` `run` printed the request for the calling agent to judge.

### Harness events (`vig_utils.harness.events`)

Event schema 1 of [ADR-harness](../../docs/rfcs/ADR-harness.md) §3 and §4:
`vig_utils/harness/schemas/events.v1.schema.json` describes one line of
`.harness/events.jsonl`, an OTLP/JSON `LogsData` document with exactly one
resource, scope (`vig_utils.harness`, version `"1"`) and log record. The
emitter that writes these lines and the Collector round-trip test come in
later slices of [#2119](https://github.com/vig-os/devkit/issues/2119).

- `events.validate(line)` takes one parsed line and returns its decoded form,
  or raises `EventError` listing every finding with its JSON path.
- The schema is written over the decoded form (`events.decode`): `attributes`
  and `kvlistValue` lists become objects keyed by name (a repeated key is an
  error), `arrayValue` becomes a list, and `intValue` becomes an integer. An
  `intValue` must be a canonical decimal string in the signed 64-bit range, as
  OTLP/JSON writes it. Decoding is strict, so an already-decoded line is
  rejected. Doubles must be finite, and time stamps must fit 64 bits.
- Schema patterns match the whole string (ECMA-262 `$`), so a trailing newline
  never satisfies one.
- Every object is closed, nothing is `null`, `body` is never present, and every
  string has an `enum`, a `const` or an anchored, length-bounded pattern. There
  is no free text: titles, paths (except the context-file ids of
  `context.prefix_changed`), branch names, logins and hosts cannot be written.
- An attribute with no value is absent. Rules tie some attributes together:
  `failures` appears exactly when a guard's `outcome` is `fail`; `refusal`
  exactly when `land` is `refused`; `merge_sha` exactly when it `merged`;
  `confidence` is absent for the judge's `self` provider and required for
  `s1` and `haiku`; `escalation_reason` appears exactly when `escalated`.
- Counts, not lists, wherever members would carry content: `implements`,
  `cross_scope` (prcheck), `notes` (triage) and `samples` (judge) are integers.
  `rules_enabled` (refcheck) is an `arrayValue` of rule ids `R1`–`R10`.
- `report` (deliver) holds at most 32 numeric fields whose keys match
  `^[a-z][a-z0-9_]{0,31}$`; values are `intValue` or `doubleValue` only.
- `land`'s `base` is the class of the PR's base branch (`main`, `dev`,
  `release` or `other`), never the branch name.

### `vig-utils` (utility helper)

General utility entrypoint used by sync/build tooling.

Subcommands:

```bash
vig-utils version <readme> <version> <release_url> <release_date>
vig-utils sed 's|old|new|g' <file>
```

## Shell wrappers and packaged scripts

The following shell helpers are shipped as package data and executed through Python wrappers:

- `check-skill-names.sh`
- `resolve-branch.sh`
- `derive-branch-summary.sh`
- `setup-labels.sh`

The wrappers forward argv/stdin/stdout/stderr so they behave like native shell commands.

## Environment variables used by vig-utils

| Variable | Used by | Purpose |
|---|---|---|
| `VIG_UTILS_REPO_ROOT` | repo-root resolution helpers and `setup-labels` | Override repository root discovery |
| `PR_TITLE` | `check-pr-agent-fingerprints` | PR title content |
| `PR_BODY` | `check-pr-agent-fingerprints` | PR body content |
| `BRANCH_SUMMARY_CMD` | `derive-branch-summary` | Test override for summary generation |
| `BRANCH_SUMMARY_MODEL` | `derive-branch-summary` | Default model tier if arg omitted |
| `DERIVE_BRANCH_TIMEOUT` | `derive-branch-summary` | Timeout seconds |
| `CI` / `GITHUB_ACTIONS` | `check-agent-identity` | Skip local identity checks in CI |

## Endpoint lint

`check-hardcoded-endpoints FILE [FILE ...]` enforces the two narrow rules in
[ADR §10](../../docs/rfcs/ADR-site-agnostic-projects.md#10-env-only-runtime-config-lint-and-leak-check-hook-point).
The default-on `no-hardcoded-endpoints` hook scans shell (extension or shebang),
Python, YAML, TOML and JSON. Its companion `no-hardcoded-endpoints-dotenv` selects
`.env`, `.env.*` and `*.env` by path. Other text, including Markdown, is ignored.
Shell/dotenv scan physical assignment lines without parse notices. Other parse/
encoding failures emit one notice and scan each line. Only findings exit 1;
unreadable inputs emit a notice. Diagnostics omit values. Variable/command and
`{{ ... }}` / `{% ... %}` references, empty values and reserved hosts/subdomains
are exempt. Parseable Python fixtures/docstrings stay inert; JSON comments and
TOML multiline literals are supported.

For an intentional literal, add `# devkit: allow-endpoint` on its assignment line.
For a whole path, override the hook in the consumer's preserved `flake.nix`:

```nix
hooks.no-hardcoded-endpoints.excludes = [ "^tests/fixtures/legacy\\.py$" ];
```

Use `hooks.no-hardcoded-endpoints-dotenv.excludes` for dotenv paths. See the
[upgrade guidance](../../docs/MIGRATION.md#env-only-endpoint-lint) for generated
versus preserved hook configs. Broader patterns belong to the separate site
leak check; this lint is not a full-history secret scanner.

## Site leak check

`site-leak-check` loads `$DEVKIT_LEAK_PATTERNS` (an absolute path), otherwise
`.site/leak-patterns.toml` at the repository root. Without either, it exits 0
silently, including when an explicitly selected file is missing; that never falls
back to the local file. devkit ships no patterns. S6 uses
`vig_utils.site_config.validate_patterns`; the rule is defined once in the
**S4 pattern-file clarification** in the [ADR Amendments](../../docs/rfcs/ADR-site-agnostic-projects.md#decisions).
Validation errors exit 2 with the validator's file/key message and no values.
Keep rule IDs suitable for public logs. Tracked pattern files and files inside
the worktree outside `.site/` are errors, including through symlinks.

Linked git worktrees (for example, `just worktree-start`) do not inherit the
main clone's gitignored `.site/`. Each worktree runs without patterns unless the
operator provisions its own `.site/leak-patterns.toml` or sets the absolute
`DEVKIT_LEAK_PATTERNS` path in its environment.

With no arguments, the CLI snapshots full index contents at added, copied,
modified, renamed and type-changed paths; deleted and untouched paths are skipped.
A single `git cat-file --batch` reader streams raw blobs without attributes,
textconv or checkout filters. All modes use the same gitleaks
directory scanner. `--all-files` scans tracked and nonignored untracked working-tree
files; explicit filenames scan those working-tree files. Only the active,
untracked pattern file is excluded from selected inputs; selected `.site/`
files, including force-added bindings, are scanned. Symlinks are committed as
links; their link text is scanned as a regular file in the snapshot. Link targets
are never followed or read through the link.
This scans current content, not history; use the same config for a history scan.

The hook selects text files and symlinks with `types_or: [text, symlink]` and
`types: []` to clear the runner's default file-only filter. Filename mode skips
files containing a NUL byte, even with a text extension; direct staged and `--all-files` scans include them.
Pre-commit supplies staged text files and symlinks during commits, and tracked
text files and symlinks for `pre-commit run --all-files`. Filename mode catches
pure renames that a content diff would miss; index snapshots cover renamed paths too. Every hook
passes `--` before filenames, including names beginning with `-`. Direct CLI
callers must do the same; `-h` and `--help` are rejected rather than exiting
successfully without scanning. See the [S6 ADR amendment](../../docs/rfcs/ADR-site-agnostic-projects.md).

The executable requires gitleaks on PATH (provided by the devkit environment;
Nix-generated hooks pin its executable). All scans use `--config` and `--redact`.
Only file, line and rule ID are published; private scanner diagnostics, matched
text and rule descriptions are suppressed. Matching file paths are printed
as-is, even when a path contains a private name. Exit codes are 0 for clean, 1 for
findings and 2 for configuration or scanner errors. Investigate errors locally
with gitleaks and the private config; those diagnostics can disclose patterns.
Filesystem errors identify the input path and OS reason without its contents.
SIGINT, SIGTERM and SIGHUP remove the private snapshot and exit 130, 143 and 129.
Termination signals are blocked during deletion on every exit path, then
honoured after the private snapshot is gone.
Project input syntax is not parsed, so malformed project syntax is harmless.

For an intentional match, use gitleaks' same-line `gitleaks:allow` pragma or the
site config's allowlist. For a whole path, override the generated consumer hook:

```nix
hooks.site-leak-check.excludes = [ "^tests/fixtures/legacy\\.txt$" ];
```

Exclusions apply to filenames supplied by pre-commit. Direct CLI staged/tree
scans use the private config's allowlist. This hook is independent of the opt-in
repo-level `gitleaks` hook and its `.gitleaks.toml`. Repository `.gitleaksignore`
and `.gitleaks.toml` files cannot suppress site findings. With gitleaks 8.30.1,
a root `.gitleaksignore` is scanned separately as data to prevent automatic
loading as ignore configuration; its content remains covered by the check.

## Development and tests

Run package tests from repository root:

```bash
uv run pytest packages/vig-utils/tests/
```

Focused runs:

```bash
uv run pytest packages/vig-utils/tests/test_validate_commit_msg.py
uv run pytest packages/vig-utils/tests/test_check_action_pins.py
uv run pytest packages/vig-utils/tests/test_gh_issues.py
uv run pytest packages/vig-utils/tests/test_shell_entrypoints.py
```

## Design notes

- CLI outputs are intended for both human and CI usage (clear stdout/stderr and non-zero exits on failures).
- `vig-utils` centralizes reusable behavior so downstream workspaces do not depend on repo-local script paths.
- Policy data (for example agent identity patterns) remains in canonical repository files, which utilities read at runtime.
