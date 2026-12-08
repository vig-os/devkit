# Solo / private-repo adoption profile

This is the one document a **single-user, private repository** follows to adopt
devkit **without the team/traceability layer** — no release train, no issue/PR
archive, no public-repo scanning, no agent-workflow skills — while keeping the
part that is valuable solo: the pre-commit hook stack, commit hygiene, the
justfiles, the dev environment, and the managed upgrade path.

The profile is not a new mode. It is a **combination of existing `.vig-os`
knobs**, each documented in full in [`docs/MIGRATION.md`](./MIGRATION.md); this
guide only assembles them into one repeatable recipe and calls out the few
adoption notes that trip solo adopters. Follow it and you get a working scaffold
without discovering knobs by reading `init-workspace.sh`.

## The recipe

Two flags at install time, two keys in the generated `.vig-os`:

```text
--mode devcontainer --workflow trunk
DEVKIT_FEATURES_DISABLED=release,sync-issues,scanning,gh-templates
DEVKIT_REFS_POLICY=optional
```

- **`--mode devcontainer`** — the VS Code devcontainer that pulls the published
  image. Pick `direnv` instead if you develop on a bare Nix host; the profile is
  otherwise identical (see [delivery modes](./MIGRATION.md#the-delivery-modes)).
- **`--workflow trunk`** — no long-lived `dev` branch and no `sync-main-to-dev`;
  topic branches merge straight to `main`. A solo repo has no integration branch
  to justify gitflow (see [workflow models](./MIGRATION.md#workflow-models),
  [#1205](https://github.com/vig-os/devkit/issues/1205)).
- **`DEVKIT_FEATURES_DISABLED`** — the comma-separated list of scaffold feature
  groups a solo repo declines (see [scaffold feature
  opt-outs](./MIGRATION.md#scaffold-feature-opt-outs),
  [#1284](https://github.com/vig-os/devkit/issues/1284)). The value above drops
  the entire team/traceability surface; each group is detailed below.
- **`DEVKIT_REFS_POLICY=optional`** — a solo repo has no issue tracker to
  reference, so the mandatory `Refs:` line is relaxed to optional. Commit **type
  and format are still validated** — only the issue link becomes optional (see
  [Refs policy](./MIGRATION.md#the-vig-os-project-manifest),
  [#1282](https://github.com/vig-os/devkit/issues/1282)).

`DEVKIT_FEATURES_DISABLED` and `DEVKIT_REFS_POLICY` are **manifest-only keys**
(no CLI flag), so apply them in two steps — exactly the flow used to switch mode
or workflow model:

1. **Scaffold once** with the flags:

   ```bash
   curl -sSfL https://raw.githubusercontent.com/vig-os/devkit/main/install.sh \
     | bash -s -- --mode devcontainer --workflow trunk ~/my-solo-repo
   ```

2. **Set the two keys** in the generated `.vig-os` and commit them:

   ```ini
   # .vig-os
   DEVKIT_FEATURES_DISABLED=release,sync-issues,scanning,gh-templates
   DEVKIT_REFS_POLICY=optional
   ```

3. **Re-render** so the disabled groups are pruned and the Refs policy is
   applied. Preview first, then apply on a clean branch (the [upgrade preflight
   guard](./MIGRATION.md#upgrade-preflight-guard-and-preview) requires it):

   ```bash
   curl -sSfL https://raw.githubusercontent.com/vig-os/devkit/main/install.sh \
     | bash -s -- --force --preview ~/my-solo-repo   # inspect, then drop --preview
   ```

The two keys round-trip in `.vig-os` from then on, so every later
`install.sh --force` upgrade preserves the profile with no flags.

> **`renovate` is a judgment call — kept by default.** Dependency updates are
> useful even solo, so `renovate` is deliberately **not** in the disable list
> above. Add it (`DEVKIT_FEATURES_DISABLED=renovate,release,…`) only if the
> Renovate GitHub App is not installed on the repo, otherwise the scaffolded
> Renovate config is inert. Note the `renovate.json` extension seam is a
> preserved-class file and is **never pruned** when the group is disabled — an
> existing one is left in place with a notice, delete it by hand if you want it
> gone.

## What is kept vs. dropped

The profile keeps everything that protects a single author's working tree and
history, and drops everything whose value is coordination between people.

| Kept | Dropped (via the recipe) |
|------|--------------------------|
| The full **pre-commit hook stack** (`ruff`, `typos`, `pymarkdown`, `shellcheck`, whitespace/EOF fixers, private-key detection, …) | **`release`** — the release/prepare/promote workflows, `docs/DOWNSTREAM_RELEASE.md`, and the root `CHANGELOG.md` |
| **Commit-message type/format validation** (`validate-commit-msg` — Conventional Commit type and shape) | **`sync-issues`** — the issue/PR archive workflow and label taxonomy |
| **Agent-identity enforcement** — no AI author/committer, no `Co-authored-by` | **`scanning`** — `codeql.yml` + `scorecard.yml` (already neutral on private repos) |
| The **managed upgrade path** — `.vig-os` manifest, `install.sh --force`, pinned flake input | **`gh-templates`** — issue/PR templates |
| The **justfiles** (`lint`/`format`/`test`/`sync`/…) | The mandatory `Refs:` line — relaxed to optional (`DEVKIT_REFS_POLICY`) |
| The **dev environment** — devcontainer image (or the `direnv` flake dev-shell) | |
| **`ci.yml`** — still runs `lint`/`test`/`commit-checks` on every push | |

devkit ships no agent-workflow skills by default since 2.0.0 (the default-off
`harness` group carries its own), so the recipe no longer lists `skills` or
`worktree`; a `.vig-os` that still names them is valid and prints a notice
([#2123](https://github.com/vig-os/devkit/issues/2123)).

`ci.yml` is intentionally **not** opt-outable — it stays a single atomic,
mode-aware workflow, and its lint/test/commit-checks gates are exactly the solo
value. Disabling `sync-issues` also makes `DEVKIT_SYNC_TARGET` /
`DEVKIT_SYNC_SCHEDULE` inert (a notice is printed). Disabling `release` also stops
the root `CHANGELOG.md` from being scaffolded or re-added — a repo that cuts no
releases writes no changelog ([#1651](https://github.com/vig-os/devkit/issues/1651));
an existing one is left in place, never deleted.

A solo repo is often a **private** one, and the scaffold otherwise adds an
Apache-2.0 `LICENSE`. Set `DEVKIT_LICENSE=none` (devkit manages no license) or
`DEVKIT_LICENSE=proprietary` (an all-rights-reserved notice) in the same
`.vig-os` — both are manifest-only keys applied exactly like the two above (see
[A private consumer](./MIGRATION.md#a-private-consumer-license-and-changelog)).

> **Forward-drift note.** New scaffold feature groups shipped in future devkit
> releases arrive **enabled** — `DEVKIT_FEATURES_DISABLED` is an explicit opt-out
> list, not a snapshot. Re-read this list (and `--preview` the diff) on each
> `install.sh --force` upgrade so a newly added team-layer group does not land
> silently.

## Adoption notes that trip solo adopters

- **Default branch must be `main`** ([#1283](https://github.com/vig-os/devkit/issues/1283)).
  Both workflow models assume the repository's default branch is `main`; the
  installer **refuses to scaffold on a legacy `master` repo** rather than
  succeed silently and then reject every commit via the branch-name hook. Rename
  first (`git branch -m master main && git push -u origin main`,
  `gh repo edit --default-branch main`), then run the installer — see [legacy
  default branches](./MIGRATION.md#legacy-default-branches-master).

- **A repo-owned `typos.toml` is respected** ([#1280](https://github.com/vig-os/devkit/issues/1280)).
  If your repo already carries an undotted `typos.toml` (or `_typos.toml`), the
  scaffold no longer also ships the template `.typos.toml` on top of it — your
  file stays the single active spell-check config instead of being silently
  shadowed. Fold the shipped `[default.extend-words]` entries into it if you want
  the curated allowlist.

- **Zero-test Python repos stay green** ([#1281](https://github.com/vig-os/devkit/issues/1281)).
  A repo with a `pyproject.toml` but no test suite yet (a config/data repo, or a
  project before its first test) no longer reds `just test` / CI on pytest's
  "no tests collected" (exit 5); "nothing to test" is treated as success, the
  same no-op as a non-Python consumer.

- **Rust repos get the Rust pack, not a bare compiler** ([#1831](https://github.com/vig-os/devkit/issues/1831)).
  With a `Cargo.toml` present before the first scaffold, the installer seeds a
  `flake.nix` on `vigos.lib.mkRustProject`, cargo `just lint` / `just test`
  recipes and base `rustfmt.toml` / `clippy.toml` / `deny.toml`. Do not add
  `pkgs.cargo` / `pkgs.rustc` to `extraPackages` instead: that gives you a
  compiler without the check suite, and CI compiles nothing. See [Rust projects:
  the Rust pack](./MIGRATION.md#rust-projects-the-rust-pack), including how to
  port a repo that was scaffolded before it had a `Cargo.toml`.

## Out of scope: a `--profile solo` installer flag

A one-shot installer flag (`--profile solo`) that writes these same manifest
keys for you is a **possible follow-up**, tracked against
[#1285](https://github.com/vig-os/devkit/issues/1285). This guide documents the
knob combination directly; no such flag exists today.

## Per-clone site bindings

Keep site settings outside git in the worktree's ignored `.site/` directory;
`.aws/` is ignored too. Store credentials in the environment or the tool's own
credential store, never in site TOML. CI runners are configured through GitHub
variables, as described in [the migration guide](MIGRATION.md#run-ci-on-self-hosted-runners).

Run `just site-init` to discover an external `devkit-site-init-<site>` executable
on absolute `PATH` entries outside the worktree. One discovered initializer runs
automatically; several require `just site-init <site>`. devkit ships no site
initializer. With none available, interactive use prompts for bindings; noninteractive
use writes `.site/local.toml` with empty locations for declared datasets.

An initializer runs from the repository root with `DEVKIT_SITE`,
`DEVKIT_SITE_DIR` (a staging directory), and `DEVKIT_DATA_MANIFEST` (the absolute
`data.toml` path, or empty). It writes `<site>.toml` and optionally
`leak-patterns.toml` into staging. Outputs are validated before publication;
existing files require `--force`. Failed or invalid output
is not published. Initializers are trusted local programs; staging is not a sandbox.

Each `.site/<site>.toml` uses schema v1, for example:

```toml
schema = 1
site = "local"

[datasets.input]
location = ""

[output]
location = ""
```

Dataset keys correspond to the committed `data.toml` manifest. Empty locations
are unbound, not usable data sources. `check-site-config` validates bindings;
`check-site-config --print-path` prints the active file. `DEVKIT_SITE` selects
one explicitly; otherwise a single site TOML is selected automatically, excluding
`leak-patterns.toml`. Multiple site files require an explicit selection.
`leak-patterns` is a reserved site name. Bindings are per worktree.

Read the [site convention and initializer contract](rfcs/ADR-site-agnostic-projects.md#8-site-convention)
for validation and location rules, and the [going-public checklist](GOING_PUBLIC.md)
before publishing a private repository.
