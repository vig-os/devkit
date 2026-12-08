# Migrating to the Nix devcontainer

This document describes the development-environment paradigm introduced by the
Nix migration and what it means for projects that consume the vigOS
devcontainer. It ships inside the image at `/root/assets/MIGRATION.md`; the
canonical copy lives at `docs/MIGRATION.md`.

For the flake architecture and contributor onboarding see
[`docs/NIX.md`](./NIX.md); for the security posture see
[`docs/CONTAINER_SECURITY.md`](./CONTAINER_SECURITY.md).

## Lockstep flake pins during upgrades

Consumers in `direnv` or `both` mode whose devkit release input matches their
pre-upgrade `DEVKIT_VERSION` now advance that pin and its lock by default on
`install.sh --force` upgrades. This prevents new scaffold hooks from running in
an old shell. This applies when adopting the release containing #1856, even
through an older `devkit-upgrade.yml`.

To opt out, set `DEVKIT_FLAKE_PIN_ADVANCE=false` in `.vig-os` before upgrading.
You must then align the release pin and run `nix flake update <input>` manually
before committing: a mismatch can break hooks and fails CI. Empty selects the
new lockstep default; `true` continues to advance any release pin. Non-lockstep
pins with an empty knob remain unchanged with an explicit warning and remedy.
Comparisons recognize `refs/tags/` and a leading `v`. The installer preserves
`refs/tags/` but removes `v` when advancing, since published devkit tags are bare
`X.Y.Z`; the `flake-bump:` line reports that spelling change. Missing Nix or a
failed lock update also reports an incomplete upgrade when the pin remains
behind. The installer preserves your knob value; manually align pins when you
have explicitly opted out.

## Project shell agent CLI migration

Project dev-shells no longer provide `claude` by default. Repositories relying on
that copy must install it machine-wide (or enable the home packages module), or
set `withAgentCli = true` in their shell builder. Consumers of devkit's own `devShells` output can
use `#with-agent-cli`. Opting in shadows a system wrapper and its credential/channel
setup. See [Agent CLI opt-in](NIX.md#agent-cli-opt-in). Home modules and the
container image retain the CLI.

## What changed

The devcontainer used to be a Debian image (`FROM python:3.14-slim-…`) built
with a `Containerfile` and provisioned with `apt` + ad-hoc installers. It is now
a **Nix flake** that is the single source of truth for one toolchain, consumed
two ways:

- **Container image** — assembled by `dockerTools.buildLayeredImage` (no base
  distro, no `Dockerfile FROM`), bit-reproducible, and built natively for
  `amd64` and `arm64`. Published as `ghcr.io/vig-os/devcontainer`.
- **Bare-nix dev-shell** — the same toolchain via `nix develop` / `direnv`,
  consumed as a flake input (`vigos.url = "github:vig-os/devkit"`).

The toolchain is defined once, in `flake.nix`'s `devTools` list. A parity test
guarantees the dev-shell and the image never drift. There is no second
dependency manifest (`requirements.yaml` is gone); to change the toolchain you
edit `devTools`, and to update it downstream you bump the flake input
(`nix flake update vigos`).

## The delivery modes

`install.sh … --mode <devcontainer|direnv|both|bare>` scaffolds a consumer for
one of four modes:

- **`devcontainer`** — a `.devcontainer/` that pulls the published image. The
  workspace is mounted; first-run `post-create.sh` sets up git/gh/pre-commit and
  runs `just sync`.
- **`direnv`** — a minimal `flake.nix` + `.envrc` stub. `direnv allow` (or
  `nix develop`) drops you into the shared toolchain on the host, no container.
  The stub is never overwritten on re-scaffold; update with `nix flake update`.
  The shipped `ci.yml` is the single **mode-aware** workflow
  ([#991](https://github.com/vig-os/devkit/issues/991)): in `direnv` mode it runs
  on the host runner, and the `setup-devkit-toolchain` composite installs Nix
  (with the vig-os Cachix substituter) and drives the same `just sync` /
  `just precommit` / `just test` contract inside the flake dev-shell. See
  [mode-aware CI](#mode-aware-ci) for how one file serves every mode.
- **`both`** — everything above (the default).
- **`bare`** — the standards layer only
  ([#885](https://github.com/vig-os/devkit/issues/885)): justfiles,
  `.pre-commit-config.yaml`, `.github/` CI, and `.vig-os` — no `.devcontainer/`,
  no `flake.nix`/`.envrc`. The tools come from
  the host (`uv`, `just`, `prek`), and the same mode-aware `ci.yml`
  ([#991](https://github.com/vig-os/devkit/issues/991)) runs on the host runner:
  the `setup-devkit-toolchain` composite sets up `uv` directly and drives the
  same `just sync` / `just precommit` / `just test` contract.

The chosen mode is persisted as `DEVKIT_MODE` in the `.vig-os` manifest (below),
so upgrades never need `--mode` again.

### Bare mode: `vig-utils` release console scripts

The release workflows invoke `prepare-changelog` and `synthesize-bot-changelog`
(console scripts of `packages/vig-utils`). In `devcontainer`/`both` mode they
ship in the image; in `direnv` mode the flake dev-shell provides them (they are
on the toolchain SSoT, [#993](https://github.com/vig-os/devkit/issues/993)).
Bare mode has no flake and no image, so install them host-native with `uv`,
pinned to the same devkit version as `.vig-os`
(`DEVKIT_VERSION`/`DEVCONTAINER_VERSION`):

```bash
uv tool install "vig-utils @ git+https://github.com/vig-os/devkit@<DEVKIT_VERSION>#subdirectory=packages/vig-utils"
```

This puts `prepare-changelog`, `synthesize-bot-changelog`, and the other
`vig-utils` scripts on PATH. Pin `<DEVKIT_VERSION>` to a release tag so the
tooling matches your `.vig-os` pin; the `setup-devkit-toolchain` composite
([#994](https://github.com/vig-os/devkit/issues/994)) runs this step for you in
bare-mode CI.

### Mode-aware CI

`ci.yml` is a single **mode-aware** workflow
([#991](https://github.com/vig-os/devkit/issues/991)) shipped identically to
every mode. A leading `resolve-toolchain` job reads `.vig-os` and outputs the
delivery `mode` and container `image` — the devcontainer image for
`devcontainer`/`both`, an **empty string** for `direnv`/`bare` (which makes the
downstream job run directly on the host runner, per
[the Option A ADR](rfcs/ADR-conditional-container-toolchain.md)). Each job then
declares `container: image: ${{ needs.resolve-toolchain.outputs.image }}` (with
an inert-on-host GHCR `credentials:` block) and calls the shared
`setup-devkit-toolchain` composite
([#994](https://github.com/vig-os/devkit/issues/994)) as its first step: the
in-image env + prek skew guard in container mode, `install-nix` + Cachix + the
flake dev-shell in `direnv`, or a `uv` host install in `bare`. After that
preamble the same `just sync|precommit|test` contract runs in every mode — no
per-mode overlay.

**Consumer Cachix cache, bounds and degradation (`direnv`,
[#2010](https://github.com/vig-os/devkit/issues/2010),
[#2077](https://github.com/vig-os/devkit/issues/2077)):** set the
`CACHIX_CACHE` repository variable to your own Cachix cache and every managed
job — CI and the release lane alike — pulls from it (no token needed to pull;
only `ci.yml` receives `CACHIX_AUTH_TOKEN`). If the Cachix step fails, the job
logs a `::warning::` with the reason and continues on the remaining
substituters, so it may build consumer-only paths from source. The dev-shell
realisation is bounded: Nix's own network timeouts fail a stalled transfer, and
past `realisation-timeout-minutes` (default 6) the step fails with
`toolchain realisation exceeded N min; last nix activity: …`. Rollback and
cleanup jobs use `minimal: true` and never realise the dev-shell. The full
contract lives in the
[`setup-devkit-toolchain` header](../assets/workspace/.github/actions/setup-devkit-toolchain/action.yml).

**Release/automation set is now mode-aware
([#991](https://github.com/vig-os/devkit/issues/991)):** the release and
automation workflows provision their toolchain the same way `ci.yml` does — a
leading `resolve-toolchain` job (or, in `prepare-release.yml`, the composite used
inline in the host `validate` job) selects the container image, **empty in the
`direnv`/`bare` modes so the job runs on the runner** (ADR Option A), and every
job runs the `setup-devkit-toolchain` composite as its toolchain preamble. They
are **no longer devcontainer-mode-only** — a host-mode consumer keeps them as-is,
with no per-mode deletion or disabling:

- `release.yml` (orchestrator) and its reusable `release-core.yml` /
  `release-publish.yml`, plus `prepare-release.yml`, `prepare-hotfix.yml`,
  `promote-release.yml`, `sync-issues.yml`, `sync-main-to-dev.yml`
  — mode-aware via `resolve-toolchain` + `setup-devkit-toolchain`. The release
  choreography (step logic, ordering, inputs/outputs, rollback semantics) is
  unchanged; only toolchain provisioning became mode-aware.

Container-independent workflows keep working in every mode: `codeql.yml`,
`scorecard.yml`, and the project-owned, host-native `release-extension.yml`.

`codeql.yml` and `scorecard.yml` additionally guard their analysis job with
`if: ${{ !github.event.repository.private }}`
([#1039](https://github.com/vig-os/devkit/issues/1039)): neither scan can succeed
on a private repo (CodeQL needs GitHub Advanced Security, unavailable on
Free-plan private repos; OpenSSF Scorecard is public-only), so private consumers
get a skipped (neutral) run instead of a permanently red one. A repo later
flipped public starts scanning automatically, with no re-scaffold.

### direnv mode: `shellHook` environment forwarding

In `direnv` mode the `setup-devkit-toolchain` preamble forwards your flake
dev-shell's `shellHook` environment to CI **by default**
([#1180](https://github.com/vig-os/devkit/issues/1180)). Any env var a project
exports from its `shellHook` (tool configuration, sensible defaults) is present
in every local `nix develop`/direnv session; before #1180 the preamble exported
only the dev-shell's `PATH` (via `GITHUB_PATH`), so those vars silently vanished
on CI — a local-vs-CI divergence that surfaced as unrelated tool errors
(a `shellHook`-seeded `OTTERDOG_TOKEN` placeholder worked locally and failed on
CI). The preamble now diffs the ambient runner environment against the dev-shell
environment (the `shellHook` has run inside `nix develop`) and writes the vars
the dev-shell **adds or changes** to `GITHUB_ENV`. The ambient diff is what keeps
host secrets — already in the runner env, unchanged inside the shell — out of
`GITHUB_ENV`; multi-line values are written with a random `GITHUB_ENV` heredoc
delimiter so they survive intact.

A denylist keeps shell-session state and Nix/stdenv build machinery from leaking
into the CI environment. It covers three categories: **shell session state**
(`PATH` — already handled via `GITHUB_PATH` — plus `HOME`, `TMPDIR` and the rest
of the session/runtime set); **Nix/stdenv build machinery** (everything `NIX_*`,
`IN_NIX_SHELL`, the stdenv attributes and phase controls, and the cc/binutils
hook names stdenv sets in every dev shell, `CC`/`LD` among them); and
**Nix-host interpreter pins** (`UV_PYTHON`, `UV_PYTHON_DOWNLOADS`), which name a
store CPython a normal runner cannot execute — except on a **NixOS self-hosted
runner**, where those pins are exactly correct and *are* forwarded
([#1360](https://github.com/vig-os/devkit/issues/1360)).

One variable is transformed rather than denied: `PYTHONPATH` is forwarded with
its `/nix/store` components removed — they would otherwise land on the `sys.path`
of the downloaded CPython that CI runs — and skipped entirely when nothing is
left ([#1358](https://github.com/vig-os/devkit/issues/1358)). A `shellHook`'s own
`export PYTHONPATH="$PWD/src"` still arrives intact.

The authoritative list is the `devkit_env_denied` function in your repo's
`.github/actions/setup-devkit-toolchain/action.yml` (devkit source:
`assets/workspace/.github/actions/setup-devkit-toolchain/action.yml`). That
function is the single source of truth for what is denied, transformed or
forwarded, and this document deliberately does not duplicate it — read it there.

This is why the diff-plus-denylist approach is used instead of forwarding
`nix print-dev-env` wholesale: that dumps the full build machinery, none of which
belongs in a CI environment. Recipes should still avoid depending on env a
`shellHook` sets **only for interactive convenience** — CI parity is best-effort
for build machinery, but genuine `shellHook` exports are now forwarded.

## Workflow models

`install.sh … --workflow <gitflow|trunk>` selects a consumer's **branching
model** ([#1205](https://github.com/vig-os/devkit/issues/1205)), independently of
the delivery mode above. Empty/absent resolves to the `gitflow` default:

- **`gitflow`** (default) — a long-lived `dev` integration branch alongside
  `main`. `feature`/`bugfix` branches merge to `dev`, `release/X.Y.Z` is cut from
  `dev`, finalize merges to `main` + tags, and `sync-main-to-dev.yml` back-merges
  `main` into `dev`. This is the model existing consumers already run; nothing
  changes for them.
- **`trunk`** — no `dev` branch and no `sync-main-to-dev.yml`.
  `feature`/`bugfix`/`chore` branches merge straight to `main`. Releases are
  unchanged in every other respect: `release/X.Y.Z` is cut **from `main`**, run
  through the same RC/vulnix-gate/promote train, and **merged back into `main`**
  and tagged.

The model is realized entirely at scaffold time — an anchored `dev -> main` render
of the scaffolded workflows (`prepare-release`, `ci`, `codeql`, `sync-issues`)
and the pre-commit branch guard, plus a copy-exclude of
the gitflow-only workflows (`sync-main-to-dev.yml`, `prepare-hotfix.yml` — with
the `just prepare-hotfix` recipe dropped from `.devcontainer/justfile.gh`) —
mirroring how `DEVKIT_MODE` is applied and
with no runtime workflow logic (see
[`docs/rfcs/ADR-workflow-model.md`](rfcs/ADR-workflow-model.md) for the design and
[`docs/RELEASE_CYCLE.md`](RELEASE_CYCLE.md#workflow-models) for the topology). On a
fresh `trunk` install `init-workspace.sh` also skips creating the `dev` branch.

The chosen model is persisted as `DEVKIT_WORKFLOW` in the `.vig-os` manifest
(below) — **written back only for `trunk`**, so a `gitflow` `.vig-os` is
byte-for-byte unchanged — and upgrades never need `--workflow` again.

### Switching the workflow model

Like mode switching, **switching the workflow model never happens implicitly**,
and it is **destructive** in a way a mode switch is not: the scaffold renders
files, but it cannot reshape a repository's branch topology. An explicit
`--workflow` that contradicts the persisted `DEVKIT_WORKFLOW` **refuses** — inspect
the would-be change with `--preview` first, then, if you really mean it, set
`DEVKIT_WORKFLOW` in `.vig-os` yourself on a dedicated, clean upgrade branch (the
[preflight-guard flow](#upgrade-preflight-guard-and-preview)) and re-run the
upgrade.

- **`gitflow` → `trunk`:** after the re-scaffold drops the `dev`-referencing
  workflow content and prunes `sync-main-to-dev.yml`, the **remote `dev` branch is
  orphaned** — the scaffold does not (and must not) delete branches. Once no open
  work targets it, delete it manually: `git push origin --delete dev` (and
  `git branch -D dev` locally). Re-point any default-branch or branch-protection
  settings that named `dev` at `main`.
- **`trunk` → `gitflow`:** the re-scaffold restores the `dev`-based workflows and
  `sync-main-to-dev.yml`, but you must (re)create the `dev` branch yourself
  (`git branch dev main && git push -u origin dev`) for the gitflow release flow
  to work.

### Legacy default branches (`master`)

Both models assume the repository's **default branch is `main`**: the scaffolded
branch-name hook, `ci.yml`'s trunk rewrite and its workflow triggers all key off
it. On a legacy `master` repo the scaffold would otherwise succeed silently and
then every commit would be rejected by the branch-name hook. `install.sh`
therefore **refuses to scaffold until the default branch is `main`** — including
on a first-time install — pointing you here. Rename it first:

```bash
git branch -m master main && git push -u origin main
gh repo edit --default-branch main
```

Then re-run the installer. A topic or `dev` branch of a repo that already has a
`main` proceeds normally; `--preview` reports the finding without aborting, and
`--skip-preflight` bypasses the check.

### Enable the dependency graph on new public consumers

The scaffolded `ci.yml` also ships a **Dependency Review** gate that blocks PRs
introducing known-vulnerable dependencies
([#1140](https://github.com/vig-os/devkit/issues/1140)). Like the scans above it
is guarded to public repos, because the dependency-graph API it reads is
unavailable on Free-plan private repos.

On a **public** repo the dependency graph is normally on by default — but the
`vig-os` org creates new repos with it **disabled**
(`dependency_graph_enabled_for_new_repositories: false`), so a fresh public
consumer's first Dependency Review run returns `403` until the graph is turned
on. Enable it once when provisioning a new public consumer (needs repo admin) —
the same idempotent endpoint the repo's *Settings → Security → Dependency graph*
toggle calls:

```bash
gh api -X PUT "repos/<owner>/<repo>/vulnerability-alerts"
```

This is a one-time, per-repo step run by no scaffold script, so it applies in
every delivery mode. A private consumer can skip it — the gate is neutral there
and starts working automatically if the repo is later flipped public
([#1166](https://github.com/vig-os/devkit/issues/1166)).

### Seeded hook runner migration

CI runner settings are moving to `CI_RUNNER_SMALL`, `CI_RUNNER_LARGE` and
`CI_RUNNER_XLARGE` variables. Set them at repository level for private repos
on GitHub Free; organization variables are not visible there. Every lane uses
SMALL unless `DEVKIT_CI_LANE_SIZES` opts it into another class. A legacy
`.vig-os` runner key is kept until the CI upgrade context proves every required
class has a valid single-label variable. Local installs treat variables as
unknown and keep the key.

The upgrade checks every job in `prepare-release-extension.yml`,
`release-extension.yml` and `publish-release-extension.yml`:

- **reconciled:** a known seeded runner value was replaced by the fork-safe
  SMALL expression. Review the workflow diff; indentation, comments and line
  endings are preserved. The current SMALL expression needs no further change.
- **pending:** the runner is preserved when the legacy
  `DEVKIT_CI_RESOLVE_RUNNER` is set but `CI_RUNNER_SMALL` is not valid.
  Set SMALL to a valid single label and rerun the upgrade. In the CI upgrade
  context, stock values also fold when neither variable is set: the SMALL
  expression keeps the hosted default. A malformed, nonempty SMALL value
  also prevents folding. Local installs never fold hooks.
- **drift:** customised or unclassified content is preserved. Review the named
  file and job; an intentional custom runner can stay as-is. Keep
  `DEVKIT_CI_RESOLVE_RUNNER` until all jobs that rely on it are reconciled.

Single- and double-quoted stock labels are recognised. Jobs that only call a
reusable workflow with `uses:` need no runner migration and do not block the
legacy-variable deletion hint.

All findings use the `ci-runner-migration:` channel in logs and, with an
updated default-branch upgrade workflow, the **CI runner migration** PR-body
section. A pre-N workflow drops that channel instead of presenting it under
unrelated preserved-hook headings. Per-run CI warnings remain the primary
migration channel. A delete-the-legacy-variable hint appears only once every
seeded hook job is reconciled.

### Run CI on self-hosted runners

`ci.yml` defaults to GitHub-hosted `ubuntu-26.04` runners. A consumer whose org
runs CI on self-hosted runners (e.g. GitHub billing blocks hosted runners for
heavy jobs) sets the repository or organization variables `CI_RUNNER_SMALL`,
`CI_RUNNER_LARGE` and `CI_RUNNER_XLARGE` — never a `.vig-os` key, and never by
hand-editing a scaffold-managed `runs-on:` line (hand-edits are clobbered on
the next upgrade). Each variable is **exactly one runner label**:

```sh
gh variable set CI_RUNNER_SMALL --body <label>
```

- **Repository level on GitHub Free.** Organization variables do not reach
  private repositories on the Free plan. If no `CI_RUNNER_*` variable is
  visible there at all, `resolve-toolchain` prints a `::notice::` annotation
  plus a step-summary line saying CI runs hosted and naming the fix — this is
  not silent. A Free-plan private repo must set the variables at
  **repository** level; organization level works everywhere else (Team plan,
  or any public repo).
- **One label, not a list.** `a,b` is read as a single label literally named
  `a,b`, never split. For `CI_RUNNER_LARGE`/`XLARGE`, a comma list, a JSON
  list (`["pool-l"]`), or a label carrying leading, trailing or inner
  whitespace fails `resolve-toolchain` with an `::error::` naming the
  variable, before any lane that depends on it is scheduled. `CI_RUNNER_SMALL`
  feeds `resolve-toolchain`'s own job directly, so the same kind of malformed
  value queues that job on the literal label instead of ever reaching the
  error — see [Known symptoms](#known-symptoms).
- **Unset or empty** means the hosted default, `ubuntu-26.04` — no change for
  a consumer that sets none of the three.
- **Container modes opt in.** In `DEVKIT_MODE=devcontainer` or `both`, the
  variables place lanes only when `.vig-os` also sets
  `DEVKIT_CI_CONTAINER_RUNNERS=true` — see
  [Container-mode CI runners](#container-mode-ci-runners).

#### Container-mode CI runners

A `devcontainer` or `both` repo runs its lanes as `container:` jobs, and in
those modes Scaffold Drift and `devkit-upgrade` drive a docker daemon on the
runner, so its runners need a container runtime. An organization variable cannot say
whether its pool has one: `vars.CI_RUNNER_*` resolves organization and
repository variables alike, and nothing tells them apart. So a container-mode
repo states it itself:

```ini
# .vig-os
DEVKIT_CI_CONTAINER_RUNNERS=true
```

- **Absent, empty or `false` (default):** every lane runs on the hosted
  `ubuntu-26.04` runner, exactly as before 1.19.0, whatever `CI_RUNNER_*`
  and `DEVKIT_CI_LANE_SIZES` say. When a `CI_RUNNER_*` variable is visible,
  `resolve-toolchain` prints a `::notice::` naming this key.
- **`true`:** the variables place lanes as described in this section.
- **Any other value** fails `resolve-toolchain` and the scaffold write path.
- **`direnv` and `bare`** ignore the key for placement (it is still
  validated); the variables always apply there.
- **Fork PRs** stay hosted either way.
- **The legacy `DEVKIT_CI_RUNNER` key** still selects runners in container
  modes without the opt-in, as it did in 1.18.x. The upgrade keeps it until
  the repo sets `DEVKIT_CI_CONTAINER_RUNNERS=true`, because removing it
  earlier would move the repo onto hosted runners.

Set the key only once every `CI_RUNNER_*` pool the repo reaches can run
container jobs; otherwise `container:` lanes fail at `Initialize containers`
(`failed to connect to the docker API`).

What a self-hosted `CI_RUNNER_*` pool must provide, per mode:

- **`direnv`:** no docker at all. Scaffold Drift fetches the pin's scaffold
  with `nix flake prefetch`, and the upgrade runs the installer without a
  runtime. The pool needs `nix`, `jq` and `rsync`.
- **`bare`:** `ci.yml`'s Scaffold Drift (`docker login`, `docker pull`,
  `docker run`) and `devkit-upgrade`'s `upgrade` job
  (`install.sh --docker`) need a docker CLI and a daemon. The key does not
  gate `bare`, so a pool without a container runtime fails those two lanes.
- **`devcontainer`/`both`, without the key:** every lane is hosted, but the
  `resolve-toolchain` jobs still run on the direct
  `vars.CI_RUNNER_SMALL || vars.DEVKIT_CI_RESOLVE_RUNNER` expression. Their
  image probe (`docker login`, `docker manifest inspect`) talks to the
  registry from the client, so those runners need a docker CLI but no
  daemon.
- **`devcontainer`/`both`, with the key:** the pools need a container
  runtime (docker CLI and daemon), as above.

The decision and its rationale:
[ADR §5](rfcs/ADR-site-agnostic-projects.md#5-lane-classes)
([#2045](https://github.com/vig-os/devkit/issues/2045)).

#### Size classes and the lane override

Every managed lane belongs to one size class, and **every lane defaults to
SMALL**: `resolve-toolchain` itself, the toolchain lanes (`lint`, `test`, the
`extension` hook), the release train's `release-test`, the seeded release
hooks, `commit-checks`, `scaffold-drift`, `devkit-staleness`, `summary`,
`sync-issues`/`sync-main-to-dev` and `devkit-upgrade` (whose installer job
takes its runner from its own `resolve-toolchain` job). `CI_RUNNER_LARGE` and
`CI_RUNNER_XLARGE` serve no lane by default — a project opts `lint`, `test`,
`extension` or `release-test` into LARGE or XLARGE itself, in `.vig-os`:

```ini
# .vig-os
DEVKIT_CI_LANE_SIZES=test=large,lint=large
```

Comma-separated `lane=size` entries; whitespace around an entry is trimmed;
duplicate lanes and an unknown lane or size name fail both the scaffold write
path and `resolve-toolchain`. SMALL is the default for every lane because
self-hosted pools usually hold far fewer large runners than small ones:
putting the heavier lanes on LARGE by default let one PR occupy every LARGE
slot while a second PR queued and the small slots sat idle. Moving a lane to
a class whose `CI_RUNNER_*` variable is not set has two different outcomes:
while the legacy `.vig-os` key `DEVKIT_CI_RUNNER` is still set, the class
falls back to **the key's own labels** (source `legacy-key` — the key backs
every class while it decides anything, not only SMALL), with no per-lane
warning (the key-wide migration warning already names it); once the key is
gone, or was never set, the lane falls to the hosted default instead — there
is no cross-class fallback to another configured class — and every
non-foreign run then carries a `::warning::` naming the variable and the
lane until it is set.

`resolve-toolchain` emits `runners` (a JSON object keyed by class and by every
overridable lane, each a one-element label array) and `runner-sources`
(`fork`, `variable`, `legacy-key` or `default` per class, printed as a
step-summary table). Lanes declare
`runs-on: ${{ fromJSON(needs.resolve-toolchain.outputs.runners).test }}` (or
`.small`, `.lint`, `.extension`, …); the release train
(`prepare-release`, `prepare-hotfix`, `release` and its reusable
`release-core`/`release-publish`, `promote-release`, `abandon-release`,
`sync-main-to-dev`) and `sync-issues` route the same way. The deprecated
`runner-json` output is kept as an alias of `runners.small`, for
consumer-written jobs that still read it; it is removed in release N+2.

The seeded, consumer-owned release hooks (`prepare-release-extension.yml`,
`release-extension.yml`, `publish-release-extension.yml`) take no runner
input from their callers, so an upgrade never changes what an existing copy
accepts — see [Seeded hook runner migration](#seeded-hook-runner-migration)
for how they move onto `CI_RUNNER_SMALL`. `codeql`, `scorecard` and
`dependency-review` stay hosted: they are public-repo-only (skipped on
private repos) and need no toolchain, so a consumer whose org **cannot run
any hosted job at all** still needs that lane handled separately (e.g. a
repo-specific static render).

#### Fork safety

Every `runs-on` that is not a literal hosted label evaluates the same
predicate: a pull request is **foreign** when its head repository is a fork,
or is not this repository at all. A foreign run always resolves to
`ubuntu-26.04` in every class, whatever the variables say — the legacy
`.vig-os` key is **ignored** for a foreign run, not just overridden.

This predicate is an accident-prevention layer, not the security boundary.
On `pull_request` a fork controls the checked-out `ci.yml` content itself, so
the predicate cannot be trusted as a defense against that content — it
exists to route fork PRs to hosted runners so they still get CI, not to
police what a fork's workflow asks for. The controls that actually keep
untrusted code off a self-hosted pool belong to the runner operator:

- a runner-side **job-start hook** (`ACTIONS_RUNNER_HOOK_JOB_STARTED`) that
  rejects a job whose `head.repo` differs from `base.repo`;
- the org setting **"Require approval for fork pull request workflows,"**
  requiring approval for every external contributor;
- optionally, keeping the self-hosted runner group's visibility restricted so
  no public repository can reach it at all.

Configure these on the runner host and in the org's settings; devkit's
predicate does not, and cannot, substitute for either.

Before publishing a private repository, follow the [going-public checklist](GOING_PUBLIC.md).

**Forks of a private repo are foreign too**, even though only someone with
read access can create one. A PR from such a fork gets no CI at all if the
org cannot run any hosted job — the jobs are rejected or stay queued forever,
and nothing turns the checks green. The remedy: have contributors push
branches to the base repository instead (anyone with write access can), and
turn off **"Allow forking of private repositories"** in the org's member
privileges so such a PR cannot be opened in the first place.

#### Deprecation timeline

- **This release (N):** `CI_RUNNER_SMALL`/`LARGE`/`XLARGE` and the fork
  predicate are live everywhere. The legacy `.vig-os` key `DEVKIT_CI_RUNNER`
  and the legacy variable `DEVKIT_CI_RESOLVE_RUNNER` keep working — a
  `CI_RUNNER_*` variable wins over the `.vig-os` key. A non-empty
  `DEVKIT_CI_RUNNER` carries
  the **full actionable migration text** as a `::warning::` on every run;
  this per-run warning is the primary migration channel, and it reaches
  every consumer regardless of branch model or whether `devkit-upgrade.yml`
  has run yet. A non-empty `DEVKIT_CI_RESOLVE_RUNNER` gets only a one-line
  `::warning::` that it is deprecated in favour of `CI_RUNNER_SMALL` — not
  the full text.
- **N+1:** no new runner semantics — a second release of the per-run
  warnings, and the window in which the migrating adoption below typically
  runs.
- **N+2 (removal):** `DEVKIT_CI_RUNNER` stops selecting runners and the
  deprecated `runner-json` output disappears. **`DEVKIT_CI_RESOLVE_RUNNER`
  does not disappear**: its term stays permanently as the last term before
  the hosted default in every `resolve-toolchain` job's `runs-on` (e.g.
  `ci.yml`, `release.yml`, `sync-issues.yml`), and it keeps selecting that
  job's own runner whenever `CI_RUNNER_SMALL` is unset — dropping the term
  would silently move a billing-blocked consumer's resolve job to a hosted
  runner it may not be able to run at all. Two permanent tombstones replace
  the per-run warnings:
  - a `DEVKIT_CI_RUNNER` that would still decide a runner — some required
    class with no visible variable — turns the run red with a loud
    `::error::` naming the unset classes; one that is already inert (every
    required class has a variable) gets only a `::warning::` asking to
    delete it, and stays green; a foreign run only warns because the key
    cannot select its runner;
  - a non-empty `DEVKIT_CI_RESOLVE_RUNNER` with `CI_RUNNER_SMALL` unset, on a
    non-foreign run, turns the run red with an `::error::` — the resolve job
    is still running on the legacy variable's label, so the error is
    reachable. With `CI_RUNNER_SMALL` set, the same variable gets only a
    `::warning::`, because it may still serve pre-N seeded-hook copies (see
    [Seeded hook runner migration](#seeded-hook-runner-migration)).

  Neither tombstone is ever a silent move to hosted runners.

**The migrating adoption** is the first `devkit-upgrade` run of release N or
later from your **default branch** — scheduled and dispatched runs always
use the default branch's own copy of the workflow. Under trunk that is N+1's
adoption; under gitflow it is the first adoption *after your own next release
to `main`*, which can land after N+1, after N+2, or never. The design does
not depend on when, or whether, it runs — the per-run warnings above are the
guarantee either way. When it does run, `init-workspace.sh` strips
`DEVKIT_CI_RUNNER` from `.vig-os` automatically once every required class has
a visible variable, and otherwise keeps the key and prints exactly which
`CI_RUNNER_*` variables to set.

#### Known symptoms

- **CI never starts on a private repo.** If the repo cannot run hosted jobs
  at all (a billing block, or included minutes exhausted), the
  `resolve-toolchain` job itself never starts, or is rejected outright — so
  neither the private-repo notice nor the migration warning ever prints.
  What you see instead is GitHub's own billing or queue message on the
  `Resolve toolchain` job. Why the job tried hosted at all differs by plan:
  on a **Free**-plan private repo, organization variables simply never reach
  it (it looks configured but isn't); on **any** plan, including Team (where
  org variables do propagate), the repo just has no self-hosted variable
  set. The fix is the same either way: set `CI_RUNNER_SMALL` (**repository**
  level on GitHub Free; organization level elsewhere), and `LARGE`/`XLARGE`
  if used, so the job never needs a hosted runner in the first place.
- **A whitespace-only, or otherwise malformed, `CI_RUNNER_SMALL` queues
  every run with no error.** `resolve-toolchain`'s own job is itself a
  direct-expression lane on SMALL, so it cannot validate `CI_RUNNER_SMALL`
  before using it: GitHub's `runs-on` expression treats any non-empty
  string, whitespace-only included, as truthy, so the resolve job is
  scheduled on that value verbatim. If it is not a label any runner carries,
  the run shows a job queued on a blank or bogus label, with no error
  anywhere — `CI_RUNNER_LARGE`/`XLARGE` have no such gap, because their only
  consumers are the validated `resolve-toolchain` output. Fix the value, or
  delete the variable to recover the hosted default immediately with no
  commit required.

In direnv mode with preinstalled host Nix, `setup-devkit-toolchain` preserves
valid runner `NIX_CONFIG` settings, including local caches, trusted public keys,
`cores` and `max-jobs`, in later steps. Ambient `access-tokens` are preserved;
each token is registered with GitHub Actions masking before the config is
exported, protecting later steps' environment headers. URL values containing
userinfo or query parameters are also masked because they may carry credentials.
`netrc-file` and `secret-key-files` contain paths rather than inline credentials
(see the [Nix settings reference](https://nix.dev/manual/nix/2.34/command-ref/conf-file.html)).

Devkit uses `extra-experimental-features` to add to the host `nix.conf` and ambient feature
lists, and adds its public cache settings; it sets `accept-flake-config = true`
so the consumer repository's flake can supply its own cache configuration.
The action validates ambient `NIX_CONFIG` with `nix config show`, or `nix show-config` on older Nix.
If neither validation command is available, the step fails explicitly. If the
configuration is rejected, it drops that value with a warning and exports
devkit's valid settings. Diagnostic values are redacted to protect access tokens
([#1907](https://github.com/vig-os/devkit/issues/1907)).

### Keep the dev-shell gcroot across ephemeral self-hosted jobs

In `direnv` mode, `setup-devkit-toolchain` realises the repo's own flake
dev-shell into a Nix **profile** — a gcroot, which is what stops the store from
collecting the closure mid-job. That profile lands under `$RUNNER_TEMP`, and on
a hosted runner that is exactly right: the whole machine is discarded when the
job ends.

An **ephemeral self-hosted** runner inverts the trade-off. `RUNNER_TEMP` is
wiped between jobs while the `/nix/store` — the reason to run a self-hosted
runner at all — persists. Nothing roots the dev-shell between jobs, so a routine
`nix.gc` on the host discards the closure every CI run needs, and the next run
re-realises it from scratch. Measured on a consumer with a heavy dev-shell: a
26 s `Set up devkit toolchain` step becoming 180–237 s, in each of the three
toolchain lanes (`lint`, `test`, `commit-checks`) that run per CI run.

Set the optional `.vig-os` key `DEVKIT_DEV_PROFILE_PATH` to an absolute,
runner-writable path outside the runner's work tree:

```ini
# .vig-os
DEVKIT_DEV_PROFILE_PATH=/var/lib/devkit/gcroots/dev-profile
```

`resolve-toolchain` reads the key, vets it, and emits a `dev-profile-path`
output that the three toolchain lanes plumb into `setup-devkit-toolchain`. Absent
or empty => the `$RUNNER_TEMP` default, so every existing consumer — hosted and
self-hosted alike — is unchanged. The key is persisted across re-scaffolds like
the other manifest keys ([#1601](https://github.com/vig-os/devkit/issues/1601)).

Notes for the runner host:

- **Runner slots on one host share the path**, by design. Concurrent
  `nix develop --profile` realisations take the profile lock and converge on the
  same generation.
- It must be a **local persistent directory**, not a per-job tmpfs, and the
  runner user must be able to write it. The action creates the parent directory
  if it can and **fails the step loudly** if it cannot — a silently job-scoped
  gcroot is indistinguishable from the bug.
- A value that could never persist — relative, or inside the runner's `_work` /
  `_temp` tree — is refused by `resolve-toolchain` itself, before any lane pays
  a realisation.
- Only a lane that actually resolves onto your self-hosted runner (its class's
  `CI_RUNNER_SMALL`/`LARGE`/`XLARGE` variable is set, see
  [Run CI on self-hosted runners](#run-ci-on-self-hosted-runners)) consumes
  it. A lane still on the hosted default stays on `RUNNER_TEMP`, which is the
  correct place for the root there.

### Point sync-issues at an unprotected mirror branch (protected `main`)

The scaffolded `sync-issues.yml` commits its regenerated issue/PR archive with a
**direct API push** to a target branch. That target is workflow-model-aware:
`dev` under `gitflow` (whose ruleset admits the commit App) and `main` under
`trunk`. On a `trunk` repo whose `main` carries a **require-PR ruleset** the
direct push is *refused* — `Changes must be made through a pull request` — so the
scheduled sync fails every run
([#1227](https://github.com/vig-os/devkit/issues/1227), first seen on
`vig-os/org-config`).

**Do not add the commit App as a ruleset bypass actor on `main`.** It is the
cheapest fix but was **rejected for security**: a bot that can write a protected
`main` can change whatever that branch controls (for `org-config`, the *applied*
organization configuration). Instead, set the optional `.vig-os` key
`DEVKIT_SYNC_TARGET` to a dedicated **unprotected mirror branch**:

```ini
# .vig-os
DEVKIT_SYNC_TARGET=sync/issue-mirror
```

The scaffolded job then **bootstraps** that branch from the default branch head
if it is absent (so its first run creates it) and pushes the archive there,
outside the `main` ruleset. The sync is incremental — each run writes only the
issues/PRs changed since the last watermark, and only a `force-update: true`
dispatch rebuilds the archive from scratch — so the branch is an archive, not
integration work, but it is not self-healing. Absent => the workflow-model
default (`dev`/`main`), unchanged for every existing consumer.

The mirror **never merges directly into `main`** — the release train is its
integration point ([#1424](https://github.com/vig-os/devkit/issues/1424)).
The rendered `release-core.yml` retargets the final-leg sync dispatch to the
mirror (the mirror stays the *only* branch that advances the shared
incremental-sync cutoff; a release-branch run would strand every update
between the last nightly and the release, since mirror mode has no
sync-main-to-dev backflow to heal it), then folds the mirror's
`docs/issues/` + `docs/pull-requests/` into the release branch, so the full
archive reaches `main` through the human-approved release PR. After that PR
merges, the rendered `promote-release.yml` force-resets the mirror onto
`main` (via `git push`, never the REST refs API — #1157/#1377), so its
divergence stays bounded to post-release snapshot commits. Between releases
the mirror remains the live archive; `main` holds the archive as of the last
release.

That fold lives in `release-core.yml`, so it needs the `release` feature group.
With `release` in `DEVKIT_FEATURES_DISABLED` there is no fold-back: the mirror
is never merged into the trunk, and the trunk's `docs/issues/` +
`docs/pull-requests/` freeze at the moment of the switch, with no marker. The
scaffold prints a notice for this combination but does not refuse it
([#1758](https://github.com/vig-os/devkit/issues/1758)).

A second optional key, `DEVKIT_SYNC_SCHEDULE`, overrides the schedule trigger's
cron (validated as a 5-field cron at scaffold time; a protected-main mirror is
often paired with a lighter cadence):

```ini
# .vig-os
DEVKIT_SYNC_SCHEDULE=0 5 * * 0   # weekly, Sundays 05:00 UTC (default: 0 2 * * *)
```

Both keys are realized entirely at scaffold time — schedule triggers cannot take
inputs — and persisted across re-scaffolds like the other manifest keys, so an
upgrade preserves them with no flags. A malformed branch name or cron fails
loudly during `init-workspace.sh` rather than rendering a broken workflow
([#1228](https://github.com/vig-os/devkit/issues/1228)).

**Provisioning a new `trunk` consumer with a protected `main`:** set
`DEVKIT_SYNC_TARGET` to an unprotected mirror branch (above) — **not** a ruleset
bypass for the commit App.

**Deliberate exclusion — PR-based sync mode.** A variant where the sync job opens
a short-lived pull request into `main` (instead of pushing to a mirror) was
**evaluated and deferred** ([#1228](https://github.com/vig-os/devkit/issues/1228),
[#1227](https://github.com/vig-os/devkit/issues/1227) option (b)): the toil is
inherent against a review-requiring ruleset (a human approval per sync), its
safety value depends on ruleset state the knob cannot observe, and it needs
Renovate-class stale-PR machinery with zero live consumers asking for
human-gated sync. Revisit only when a consumer actually requests it.

### Bind the commit-App token-minting jobs to a deployment environment

The scaffolded workflows mint the commit App token from `COMMIT_APP_CLIENT_ID` /
`COMMIT_APP_PRIVATE_KEY`, which in practice are organization or repository
secrets — readable by a workflow job on **any** branch of the repository. The
commit App usually holds a branch-protection bypass (that is what lets the issue
mirror and the changelog freeze push where they push), so that surface lets any
account with write access push a branch whose workflow mints the token and writes
straight past the default branch's protection: no PR, no required checks
([#1710](https://github.com/vig-os/devkit/issues/1710)).

`DEVKIT_COMMIT_APP_ENVIRONMENT` closes it. Set it to the name of a GitHub
**deployment environment** holding the pair as **environment secrets**, and the
scaffold renders `environment: '<name>'` on exactly the jobs that mint the token —
so a job running from a ref the environment's deployment branch policy does not
admit cannot read the credentials at all:

```ini
# .vig-os
DEVKIT_COMMIT_APP_ENVIRONMENT=commit-app
```

**Setup order matters — do it before the upgrade:**

1. **Create the environment** (Settings → Environments). A bound job whose
   environment does not exist **auto-creates an unprotected one**, which silently
   defeats the whole point, so this comes first.
2. **Add its deployment branch policy** (*Selected branches and tags*):
   - `main` — the promote lane and the sync bridge run from it;
   - `release/*` — `release.yml`'s rollback job and `release-core.yml`'s finalize
     job run from the release branch;
   - `dev` — **under the `gitflow` model**, `prepare-release` and
     `prepare-hotfix` are dispatched from `dev`. A policy without it breaks the
     first cut. Under `trunk` there is no `dev` branch to admit.
   - plus your default branch if it is neither of those (the sync-issues job runs
     from it), and your mirror branch if you set `DEVKIT_SYNC_TARGET`.
3. **No required reviewers.** A reviewer gate on this environment would inject a
   *second* human approval into a release train designed around exactly one (the
   release PR approval), stalling every run on a deployment review.
4. **Move the secrets**: add `COMMIT_APP_CLIENT_ID` / `COMMIT_APP_PRIVATE_KEY` as
   environment secrets, then remove the organization/repository copies — while
   both exist the environment secret simply wins for the bound jobs and nothing
   is actually closed.
5. **Set the key and upgrade.** The value is written back to `.vig-os`, so later
   upgrades keep the binding with no flags. Clearing the key removes it on the
   next `--force`.

Which jobs get the key: `sync-issues.yml` (`sync`), `prepare-release.yml`
(`prepare`, `rollback`), `prepare-hotfix.yml` (`prepare`, `rollback`),
`release.yml` (`rollback`), `release-core.yml` (`finalize`),
`sync-main-to-dev.yml` (`sync`), and — only on a `--smoke-test` scaffold
([#1793](https://github.com/vig-os/devkit/issues/1793)) — `repository-dispatch.yml`
(`deploy`), the cross-repo listener's own commit App mint. And — only in mirror
mode ([#1424](https://github.com/vig-os/devkit/issues/1424)) — the rendered
`reset-sync-mirror` job in `promote-release.yml`. Workflows your model or your
`DEVKIT_FEATURES_DISABLED` does not ship are skipped, so the key is safe on any
shape.

Two details worth knowing:

- **`release-core.yml` is a reusable callee.** `on.workflow_call` takes no
  `environment` and a reusable workflow's `github` context is the *caller's*, so
  the key goes on its `finalize` job, not on `release.yml`'s `core:` (`uses:`)
  job. With the pair held only as environment secrets the caller's
  `secrets: inherit` resolves nothing, which a `required: true` declaration
  refuses before the callee's job (and its environment) ever starts — so the
  render also flips that workflow's two `COMMIT_APP_*` declarations to
  `required: false`, and the job-level environment supplies them. **Verify this on
  your first adoption:** GitHub documents that a reusable workflow's job-level
  environment secret takes precedence over an inherited one, but no devkit release
  train had exercised it at the time of writing — dispatch a *candidate* release
  and watch the `finalize` job's `Generate commit app token` step succeed before
  you rely on the lane (the adoption PR body carries the full checklist).
- **`prepare-release-extension.yml` is yours.** It is seeded, never regenerated,
  and the shipped template mints nothing. If your extension mints the commit App
  token, add `environment: '<name>'` to that job yourself — the scaffold will not
  (and must not) edit your file.

**Honest limit.** Deployment branch policies match ref **names**, so an account
with write access can still create a branch literally named `release/…` and bind
the environment from it. The binding is a strict narrowing all the same — an
arbitrary feature branch loses the token entirely — and consumers who need more
pair it with a repository ruleset restricting who may *create* `release/*` refs.

## The `.vig-os` project manifest

Since [#885](https://github.com/vig-os/devkit/issues/885), `.vig-os` is
the project's declarative manifest, not just a version pin. Flat `KEY=VALUE`
lines with `#` comments; every consumer parses it line-based and ignores
unknown keys:

| Key | Meaning |
|-----|---------|
| `DEVCONTAINER_VERSION` | Scaffold/image version pin (managed by release automation; keeps its legacy name until the devkit rename, [#781](https://github.com/vig-os/devkit/issues/781)) |
| `DEVKIT_MODE` | Delivery mode: `devcontainer` \| `direnv` \| `both` \| `bare` |
| `DEVKIT_WORKFLOW` | Branching model: `gitflow` (default) \| `trunk`; written back only for `trunk` (see [Workflow models](#workflow-models), [#1205](https://github.com/vig-os/devkit/issues/1205)) |
| `DEVKIT_RELEASE_REQUIRED_APPROVALS` | Non-negative integer, empty defaults to 1. Required release PR approvals only when the rulesets API returns HTTP 403 (Free-plan private repositories). Solo consumers may set 0; real ruleset counts always win, and classic protection is unchanged. See [Promote release](DOWNSTREAM_RELEASE.md#promote-release-final). |
| `DEVKIT_PROJECT` | Persisted project short name (`SHORT_NAME`) |
| `DEVKIT_ORG` | Persisted organization name (`ORG_NAME`) |
| `DEVKIT_REPO` | Persisted GitHub `owner/repo` (Renovate preset) |
| `DEVKIT_MODULES` | Reserved: space-separated capability modules mirroring `mkProjectShell`'s `modules = [ … ]` ([#884](https://github.com/vig-os/devkit/issues/884)) |
| `DEVKIT_CI_RUNNER` | **Deprecated**, removed in release N+2: a comma-separated runner label list that once fed every lane directly. Self-hosted runners now come from the `CI_RUNNER_SMALL`/`LARGE`/`XLARGE` repository or organization variables; the key is kept only for the two-release compatibility window and is stripped automatically once those variables cover every required class (see [Run CI on self-hosted runners](#run-ci-on-self-hosted-runners), [#1173](https://github.com/vig-os/devkit/issues/1173), [#1908](https://github.com/vig-os/devkit/issues/1908)) |
| `DEVKIT_CI_LANE_SIZES` | Comma-separated `lane=size` overrides (`lint`, `test`, `extension`, `release-test`; `small`, `large`, `xlarge`) that move a lane off the SMALL default; empty (default) => every lane SMALL. Labels still come from the `CI_RUNNER_*` variables (see [Size classes and the lane override](#size-classes-and-the-lane-override), [#1908](https://github.com/vig-os/devkit/issues/1908)) |
| `DEVKIT_CI_CONTAINER_RUNNERS` | `true` \| `false`; empty (default) => `false`. Only for `DEVKIT_MODE=devcontainer`/`both`: `true` lets the `CI_RUNNER_*` variables place lanes, otherwise every lane runs hosted because an inherited organization variable cannot prove its pool has a container runtime. `direnv`/`bare` ignore it; any other value fails CI and the scaffold (see [Container-mode CI runners](#container-mode-ci-runners), [#2045](https://github.com/vig-os/devkit/issues/2045)) |
| `DEVKIT_DEV_PROFILE_PATH` | Absolute path for the direnv-mode dev-shell gcroot profile on the runner host; empty (default) => `$RUNNER_TEMP/devkit-dev-profile`. An ephemeral self-hosted runner sets a persistent path outside its work tree so the closure survives the job (see [Keep the dev-shell gcroot across ephemeral self-hosted jobs](#keep-the-dev-shell-gcroot-across-ephemeral-self-hosted-jobs), [#1601](https://github.com/vig-os/devkit/issues/1601)) |
| `DEVKIT_SYNC_TARGET` | Branch the scaffolded sync-issues job commits to; empty (default) => the workflow-model default (`dev`/`main`). A protected-`main` consumer sets an unprotected mirror branch, e.g. `sync/issue-mirror` (see [Point sync-issues at an unprotected mirror branch](#point-sync-issues-at-an-unprotected-mirror-branch-protected-main), [#1228](https://github.com/vig-os/devkit/issues/1228)) |
| `DEVKIT_SYNC_SCHEDULE` | Cron override (5-field) for the sync-issues schedule trigger; empty (default) => the daily `0 2 * * *` ([#1228](https://github.com/vig-os/devkit/issues/1228)) |
| `DEVKIT_COMMIT_APP_ENVIRONMENT` | GitHub deployment environment the jobs that MINT the commit App token are bound to, so `COMMIT_APP_CLIENT_ID`/`COMMIT_APP_PRIVATE_KEY` can live as environment secrets behind a deployment branch policy instead of as org/repo secrets any branch can read; empty (default) => no binding, rendered exactly as today. Create the environment BEFORE upgrading — a bound job auto-creates an unprotected one (see [Bind the commit-App token-minting jobs to a deployment environment](#bind-the-commit-app-token-minting-jobs-to-a-deployment-environment), [#1710](https://github.com/vig-os/devkit/issues/1710)) |
| `DEVKIT_FEATURES_DISABLED` | Comma-separated scaffold feature groups this repo opts OUT of; empty (default) => every group is scaffolded. A disabled group is never shipped and a prior scaffold's copy is pruned on upgrade (see [Scaffold feature opt-outs](#scaffold-feature-opt-outs), [#1284](https://github.com/vig-os/devkit/issues/1284)) |
| `DEVKIT_FEATURES_ENABLED` | Comma-separated default-off scaffold feature groups this repo opts IN to (today: `harness`); empty (default) => no default-off group is scaffolded. Same parsing, round-trip and `--preview` rules as `DEVKIT_FEATURES_DISABLED`; a default-on group named here, a default-off group named in `DEVKIT_FEATURES_DISABLED`, or an unknown name aborts the scaffold (see [Scaffold feature opt-ins](#scaffold-feature-opt-ins), [#2122](https://github.com/vig-os/devkit/issues/2122)). `harness` enables the agent-delivery harness: see [Adopting the harness](#adopting-the-harness) ([#2123](https://github.com/vig-os/devkit/issues/2123)) |
| `DEVKIT_REFS_POLICY` | Refs-line enforcement policy driving the `validate-commit-msg` hook — scaffolded **and** flake-generated ([#1434](https://github.com/vig-os/devkit/issues/1434)) — and CI's `validate-commit-range`: `chore-optional` (default/empty — only `chore` may omit `Refs:`) \| `optional` (never required) \| `required` (every type needs `Refs:`) ([#1282](https://github.com/vig-os/devkit/issues/1282)). Also renders the managed commit standard’s Refs wording and exemptions at scaffold time. Sugar over `DEVKIT_REFS_OPTIONAL_TYPES`, which wins when both are set ([#1633](https://github.com/vig-os/devkit/issues/1633)) |
| `DEVKIT_COMMIT_TYPES` | Comma-separated FULL REPLACEMENT of the approved commit types, driving the `validate-commit-msg` hook's `--types` — scaffolded **and** flake-generated ([#1434](https://github.com/vig-os/devkit/issues/1434)) — and CI's `validate-commit-range`; empty (default) => the stock 11 types. Lowercase alphanumerics only; keep `chore`/`build` unless deliberate (bot commits — the scaffold prints a notice). `DEVKIT_REFS_POLICY=optional` mirrors this list ([#1431](https://github.com/vig-os/devkit/issues/1431)) |
| `DEVKIT_REFS_OPTIONAL_TYPES` | Comma-separated FULL REPLACEMENT list of the commit types whose `Refs:` line is OPTIONAL, driving the `validate-commit-msg` hook — scaffolded **and** flake-generated — and CI's `validate-commit-range`; empty (default) => whatever `DEVKIT_REFS_POLICY` resolves to (`chore`). Entries must be lowercase alphanumerics AND a subset of the resolved `DEVKIT_COMMIT_TYPES`. **Wins over `DEVKIT_REFS_POLICY`** when both are set — the narrower key decides (the scaffold prints a notice); use `DEVKIT_REFS_POLICY=required` to exempt nothing ([#1633](https://github.com/vig-os/devkit/issues/1633)). The resolved list also renders the managed commit standard’s Refs wording and exemptions at scaffold time. Each exempt type also gets the issue-less `<type>/<summary>` branch form in the local guard, the flake-generated guard and CI's branch-name gate; `chore/<summary>` stays allowed under every policy, so the default is unchanged ([#1767](https://github.com/vig-os/devkit/issues/1767)) |
| `DEVKIT_BRANCH_TYPES` | Comma-separated FULL REPLACEMENT of the issue-numbered `<type>/<issue>-<summary>` branch-type set, driving the local `validate-branch-name` guard, the flake-generated consumer surface, and CI's branch-name gate — one vig-utils validator behind all three ([#1760](https://github.com/vig-os/devkit/issues/1760)); empty (default) => the stock set (`feature,bugfix,hotfix,release,docs,test,refactor`). The `renovate/`, `worktree/`, `release/X.Y.Z` shapes are never knob-driven; the issue-less `chore/` form extends to every `DEVKIT_REFS_OPTIONAL_TYPES` type ([#1767](https://github.com/vig-os/devkit/issues/1767)). Pre-#1432 direnv consumers hand-port the flake reader (see [Commit and branch policy on the flake surface](#commit-and-branch-policy-on-the-flake-surface-direnv-consumers), [#1432](https://github.com/vig-os/devkit/issues/1432)) |
| `DEVKIT_AUTO_UPGRADE` | Opt-out for the scaffolded `devkit-upgrade.yml` weekly schedule; empty (default) or any value but `false` keeps the auto-adoption poll on. `false` disables only the schedule — manual `workflow_dispatch` always runs ([#1296](https://github.com/vig-os/devkit/issues/1296)). The job reads it from `.vig-os` on the branch it checks out (`dev` under gitflow, `main` under trunk). The schedule never crosses a major; see [Scheduled upgrades stay within your major](#scheduled-upgrades-stay-within-your-major) ([#2131](https://github.com/vig-os/devkit/issues/2131)) |
| `DEVKIT_UPGRADE_EXCLUDE` | Comma-separated (whitespace-tolerant) paths the `devkit-upgrade` workflow resets before the adoption commit, so generated-doc churn never rides along in the upgrade diff; empty (default) => no exclusions ([#1296](https://github.com/vig-os/devkit/issues/1296)) |
| `DEVKIT_FLAKE_PIN_ADVANCE` | `true` \| `false`; empty (default) or `false` => a pinned devkit flake input is never touched. `true` => an `install.sh --force` upgrade (direnv/`both`) advances a RELEASE pin (`?ref=X` or `/X`, form preserved) to the new `DEVKIT_VERSION`, atomically with `nix flake update <input>`; written back only for a non-empty value (see [`DEVKIT_VERSION` and the pinned flake `ref` move in lockstep](#devkit_version-and-the-pinned-flake-ref-move-in-lockstep), [#1752](https://github.com/vig-os/devkit/issues/1752)) |
| `DEVKIT_LICENSE` | License the scaffold ships: `apache-2.0` (default/empty) \| `proprietary` \| `none`. `proprietary` renders an all-rights-reserved notice over an untouched Apache scaffold copy; `none` manages no `LICENSE` at all, so a delete sticks. Neither ever deletes an existing file (see [A private consumer: license and changelog](#a-private-consumer-license-and-changelog), [#1651](https://github.com/vig-os/devkit/issues/1651)) |
| `DEVKIT_LANGUAGES` | Comma-separated (whitespace-tolerant) subset of `python,node,rust,nix` the repo DECLARES. A declaration, not a detection cache: the scaffold seeds it from detection, ADDS a newly detected language, and never removes one (see [Declared project languages](#declared-project-languages), [#1478](https://github.com/vig-os/devkit/issues/1478)) |

### The managed-path list

Every scaffold or upgrade run rewrites `.vig-os.managed` next to `.vig-os`
([#2164](https://github.com/vig-os/devkit/issues/2164)). It lists the files
devkit manages in the repo, one workspace-relative path per line after a `#`
banner, byte-sorted: every template file the run wrote as a regular file,
less the preserved class (the seeds and other files the repo owns after the
first write, such as `README.md`, `justfile.project` or
`docs/process/harness.yaml`) and the paths this run's mode, features or
workflow model exclude, plus `justfile.devkit-docs` when the `docs` module
wrote it. The list is read from the template, never from the working tree,
so the repo's own files under a managed directory (its own workflows in
`.github/workflows/`, say) are never listed, and a fresh scaffold and an
upgrade write the same list
([#2197](https://github.com/vig-os/devkit/issues/2197)). The `--smoke-test`
overlay is not listed either. An upgrade that stops managing a file drops it
from the list. Commit it like every managed file; Scaffold Drift regenerates
it and fails on a hand edit. `harness refcheck` skips exactly these paths, because their
links point at devkit paths the repo does not have and devkit's own CI
checks them as source. Without the list, as in devkit itself or a repo not
yet re-scaffolded, refcheck checks every file and says so once. With
`--base`, refcheck reads the list at the base, like its config, so a change
never exempts its own files: an upgrade PR that brings new managed Markdown
has it checked until it merges.

### Declared project languages

`DEVKIT_LANGUAGES` records which language projects a repo is *expected* to
carry, so CI can tell "this repo has no Python suite by design" from "this
repo's Python suite vanished". The scaffolded `just test` / `just lint` recipes
are guarded on `[ -f pyproject.toml ]` and exit 0 when it is absent, so before
this key a repo that lost its whole Python project still reported a green
`Tests` check ([#1466](https://github.com/vig-os/devkit/issues/1466)).

- **Seeded, then sticky.** The scaffold seeds the key from the marker files it
  detects (`pyproject.toml` -> `python`, `package.json` -> `node`,
  `Cargo.toml` -> `rust`, `*.nix` beyond `flake.nix` -> `nix`) and ADDS a
  language that appeared since the last run. It NEVER removes one. Stickiness is
  the point: a detection cache would be rewritten to empty by the same scaffold
  run that observed the deletion.
- **Removing a language is a hand-edit** of the `.vig-os` line. When a declared
  language's marker is absent, the scaffold keeps the declaration and prints a
  loud notice; an unknown language name fails the scaffold.
- **The CI gate.** `resolve-toolchain` emits the declared list as its
  `languages` output and one early `ci.yml` step fails when a declared
  language's marker file is missing. It runs in the job every toolchain job
  already `needs:`, so lint/test never start against a repo whose project is
  gone. `nix` is declared but never gated — it has no single marker file, since
  `flake.nix` ships with every direnv scaffold.
- **Adoption is a no-op.** The key ships empty; a consumer upgrading from an
  older devkit has it seeded from detection on the adoption scaffold, and a
  language-neutral repo declares nothing and stays green.
- The declaration drives the gate ONLY. `.gitignore` fragments, the `codeql.yml`
  language matrix, the Node and Rust `justfile.project` seeds, the Rust
  `flake.nix` seed and the Rust tool configs keep rendering from live
  detection — divergence between declared and detected is exactly the signal the
  gate exists to surface.

### Scaffold feature opt-outs

`DEVKIT_FEATURES_DISABLED` is a comma-separated (whitespace-tolerant) subset of
the scaffold feature groups a repo declines. A disabled group is never
scaffolded, pruned if an earlier scaffold left it, reported truthfully by
`init-workspace.sh --preview`, and stable across `--force` upgrades (the value
round-trips in `.vig-os` like `DEVKIT_TAG_PREFIX`). Clearing the key re-ships the
group on the next `--force`; an empty/absent key scaffolds byte-identically to
before. An unknown group name aborts the scaffold loudly. The key governs
scaffold **shape** only — it does not touch the flake or the dev-shell modules
(`DEVKIT_MODULES`).

The nine groups:

- `release` — the release/prepare/promote workflows (`release*.yml`,
  `prepare-release*.yml`, `prepare-hotfix.yml`, `promote-release.yml`,
  `sync-main-to-dev.yml`), `docs/DOWNSTREAM_RELEASE.md`, and the root
  `CHANGELOG.md` — release machinery, read only by those workflows
  ([#1651](https://github.com/vig-os/devkit/issues/1651)). An existing
  changelog is preserved-class: left in place, never pruned. The `just` surface
  follows the group: the `[group('release')]` recipes of the managed
  `.devcontainer/justfile.gh` (`changelog-preview`, `prepare-release`,
  `prepare-hotfix`, `finalize-release`, `promote-release`, `publish-candidate`,
  `abandon-release`, `reset-changelog`) are excised at render time, so
  `just --list` stops offering commands that can only fail — a dispatch to a
  pruned workflow, or a `reset-changelog` against the withheld `CHANGELOG.md`
  ([#1656](https://github.com/vig-os/devkit/issues/1656)). The file is managed,
  so clearing the key brings the recipes back on the next `--force`. Disabling
  `release` also removes the `DEVKIT_SYNC_TARGET` mirror's only fold-back to
  the trunk (a notice is printed,
  [#1758](https://github.com/vig-os/devkit/issues/1758)).
- `renovate` — `renovate.json` and `.github/renovate-default.json`. Disabling
  it also removes the Renovate monitoring claim from managed `SECURITY.md`.
- `sync-issues` — `sync-issues.yml` and `.github/label-taxonomy.toml`. With this
  group disabled, `DEVKIT_SYNC_TARGET`/`DEVKIT_SYNC_SCHEDULE` become inert (a
  notice is printed).
- `scanning` — `codeql.yml` and `scorecard.yml` (not `zizmor.yml`, a lint
  config). Disabling it also removes CodeQL/Scorecard claims and accepted
  findings from managed `SECURITY.md` at scaffold time.
- `gh-templates` — `.github/ISSUE_TEMPLATE/` and `pull_request_template.md`.
- `skills` — every `.claude/skills/` directory except `harness_*` (the
  `harness_*` skills belong to the default-off `harness` group below, so
  disabling `skills` never removes them). Since 2.0.0 the template ships no
  such directory: the 33 issue-workflow skills retired
  ([ADR-harness §6](rfcs/ADR-harness.md#6-skills-and-retirement-2123),
  [#2123](https://github.com/vig-os/devkit/issues/2123)). The name stays valid
  as a tombstone; listing it prints a notice and changes nothing.
- `worktree` — retired in 2.0.0 with the worktree pipeline (`just
  worktree-start`, `.devcontainer/justfile.worktree` and the `worktree_*`
  skills). Like `skills`, a valid tombstone name that ships nothing.
- `devkit-upgrade` — the `devkit-upgrade.yml` self-polling upgrade workflow
  ([#1296](https://github.com/vig-os/devkit/issues/1296)). Disabling it (rather
  than the runtime `DEVKIT_AUTO_UPGRADE=false` knob) stops the file from shipping
  at all.
- `actionlint` — the GitHub Actions workflow linter: **both** the `actionlint`
  prek hook and the `.github/actionlint.yaml` label config it reads
  ([#1660](https://github.com/vig-os/devkit/issues/1660)). Both halves go
  together on purpose — a repo left with the hook but no label config would lint
  against actionlint's bare built-in list and fail on any runner label the
  scaffold renders that it does not know. The config is preserved-class (see the
  caveat below); the hook lives inside the preserved `.pre-commit-config.yaml`,
  so it is excised at render time rather than pruned as a path.

`ci.yml` is intentionally out of scope (v1): it stays a single atomic,
mode-aware workflow.

### Scaffold feature opt-ins

Every feature group has a default
([ADR-harness §1](rfcs/ADR-harness.md#1-opt-in-mechanism),
[#2122](https://github.com/vig-os/devkit/issues/2122)). The nine groups above
are **default-on**: active unless listed in `DEVKIT_FEATURES_DISABLED`. A
**default-off** group is active only when listed in `DEVKIT_FEATURES_ENABLED`,
a comma-separated (whitespace-tolerant) key with the same rules as the opt-out
key: an enabled group is scaffolded and stays across `--force` upgrades (the
value round-trips in `.vig-os`, written back only when non-empty), clearing the
key prunes the group's managed paths on the next `--force`, and `--preview`
names the enabled set. With neither key set the scaffold is unchanged.

Each group name has exactly one key that can change it, so a name in the wrong
key aborts the scaffold instead of silently doing nothing:

- a default-on group in `DEVKIT_FEATURES_ENABLED` aborts (it is already on);
- a default-off group in `DEVKIT_FEATURES_DISABLED` aborts (it is already off);
- a group in both keys therefore always aborts;
- an unknown name in either key aborts.

The default-off groups:

- `harness` — the opt-in agent-delivery harness
  ([ADR-harness §1](rfcs/ADR-harness.md#1-opt-in-mechanism)). Enabling it
  scaffolds:
  - the managed role and pass skills under `.claude/skills/harness_*`
    ([ADR-harness §6](rfcs/ADR-harness.md#6-skills-and-retirement-2123),
    [#2123](https://github.com/vig-os/devkit/issues/2123)): the roles
    `harness_architect`, `harness_lead` and `harness_implementer`, and the
    passes `harness_triage`, `harness_consolidate`, `harness_demo-review`,
    `harness_premortem`, `harness_postmortem` and `harness_tuning`. They are
    loaded on demand (nothing imports them into `AGENTS.md` or `CLAUDE.md`),
    open by deferring to your `docs/process/operating-model.md`, cite numbers
    as `harness.yaml: <key>`, and hold only the mechanics: the recipe to run,
    the judgment type to call and the event to expect. They ship whether or
    not `skills` is disabled;
  - the managed `justfile.harness`: `just harness-check [base]` runs
    `harness check`, `harness validate`, `harness render --check` and
    `harness refcheck`, `just roadmap` runs `harness render`,
    `just prcheck <base> <pr>` runs `harness prcheck` on the PR's body, and
    `just ci-local <pr>` runs `harness ci-local`, the local gate of
    [ADR-harness §5](rfcs/ADR-harness.md#5-mechanism-boundary-2121-2122). It
    exports `HARNESS_BASE`, `HARNESS_PR` and `HARNESS_HEAD_SHA` into every
    `gate.steps` step, and `harness-check` and `prcheck` default to them. It
    needs a flake: in the `devcontainer` and `bare` modes it refuses (exit 2).
    `just land <pr>` runs `harness land`: it merges a topic PR into the trunk
    (`dev` under gitflow, `main` under trunk) only when every `gate.contexts`
    context passed at the PR's exact head, with `--match-head-commit` and
    `gate.merge_method`, never a release-train PR, then runs
    `just deliver <merge sha>`. `just deliver <sha>` runs `harness deliver`,
    the `deliver.command` hook, from a checkout of that trunk commit and with
    your full environment, so deliver only trunk commits;
  - **the trust boundary:** `ci-local` and `land` run the recipes, hooks and
    flake of the PR's head with your full environment, credentials included.
    The gate read at the base fixes only the list of steps, not what the
    head's recipes do. Run them only on PRs whose code you would run anyway,
    never on an untrusted fork PR; both refuse a PR whose head is in a fork;
  - the managed `.github/workflows/harness-context.yml`: on every push to the
    trunk it runs `harness context diff` and uploads `.harness/events.jsonl`
    as the `harness-events` artifact, so each change to the cached context
    prefix is recorded once, whoever merged it
    ([ADR-harness §7](rfcs/ADR-harness.md#7-context-layout-2124)). How to lay
    out and change the context files is in
    [HARNESS_CONTEXT.md](HARNESS_CONTEXT.md);
  - the seeds `docs/process/harness.yaml` (the contract-1 defaults of ADR §2),
    `docs/process/ownership.yaml`, `docs/process/operating-model.md`,
    `docs/tracking/milestones.yaml` and `docs/tracking/now.yaml` (its
    `updated` date is stamped with the scaffold date), and the context seeds
    of ADR §7: the root `AGENTS.md`, a root `CLAUDE.md` holding only
    `@AGENTS.md`, and `docs/NOW.md` (which `harness render` rewrites). Like
    `justfile.project` they are written once when absent and never
    overwritten (an existing root `CLAUDE.md` stays yours), and disabling the
    group never prunes them. A consumer that enabled `harness` before the
    release that added the context seeds gets `docs/NOW.md` on its next
    upgrade, stamped with the upgrade date: run `just roadmap` (`harness
    render`) once afterwards so it shows the current state.

  Two lines reach **every** consumer, enabled or not: the managed root
  `justfile` carries `import? 'justfile.harness'` (just loads fine without the
  file), and the managed `.gitignore` carries `.harness/`, where the `harness`
  CLI (shipped in every install) writes its events. Disabling the group prunes
  only the `harness_*` skill directories, `justfile.harness` and
  `harness-context.yml`. A file at one of the group's paths that devkit did
  not write (its first line is not a devkit banner) is the repo's own: it is
  neither pruned nor reported. A skill directory is devkit's only when its
  `SKILL.md` is a regular file whose line right after the YAML front matter is
  the managed banner; a symlinked or banner-less one is the repo's own. Edits
  inside a managed skill directory are lost on upgrade, like any managed file.

  After enabling, before `just harness-check` is green:
  - run `just roadmap` once to write the generated views;
  - add the ADR index (`adr.index`, default `docs/adr/README.md`);
  - pass the base that R6 and R10 compare with, e.g.
    `just harness-check origin/dev`; without one they fail and say so.

  `harness refcheck` skips the files devkit manages in the repo (for example
  `.claude/skills/` and `.devcontainer/CHANGELOG.md`), whose relative links
  point at devkit paths the repo does not have. It reads them from
  `.vig-os.managed` (see [the managed-path list](#the-managed-path-list)), so
  the default `refcheck.markdown` globs need no extra excludes. A repo
  scaffolded before that list existed has none: refcheck then checks every
  file and says so, and the next upgrade writes the list.

The two keys and the registry defaults together are the repo's effective
feature set. An upgrade reads both keys from `.vig-os` before it rewrites the
file, which is how it knows which groups were active at the previous pin. The
defaults it combines them with are **today's** registry defaults, not those of
the pinned release: that is exact as long as no group's default flips, which
holds for `skills` and `worktree` (default-on throughout 1.x).

**Retired group paths.** Upgrading from a 1.x pin prunes the files devkit
shipped in the retired skill directories (each `SKILL.md`, and
`inception_explore/README.md`) and `.devcontainer/justfile.worktree`, only
where their group was active at that pin; if you had `skills` or `worktree`
disabled, files of yours at those paths are kept. Like every retired path, the
prune goes by the pin, not the content: an edited copy in an active group is
pruned too. Any other file in a retired skill directory is yours: it stays, the
directory with it, and the upgrade names it; a directory left empty is removed,
and nothing is followed through a symlinked directory.
`.devcontainer/justfile.worktree` is also pruned in the container modes only.
`.claude/agent-models.toml` and `.claude/worktrees.json` belonged to no group
and are pruned for every 1.x pin. `--preview` lists the same deletions.

While your pin is below 2.0.0, keep `skills` and `worktree` in
`DEVKIT_FEATURES_DISABLED` until the 2.0.0 adoption is merged: from a 1.x pin
the key is what keeps your same-named files out of the prune. From a 2.x pin it
is a no-op you may drop; the upgrade's notice says which applies.

**Preserved-class caveat.** The consumer-owned extension seams
`release-extension.yml`, `prepare-release-extension.yml` and
`publish-release-extension.yml`, `renovate.json`, and
`.github/actionlint.yaml` (all in the upgrade preserve list) are **never pruned**
when their feature is disabled — an existing one is left in place with a notice, and `--preview`
reports it as left-in-place rather than under DELETIONS. Delete it by hand if you
truly want it gone.

How it behaves:

- **Precedence:** explicit flag/env > `.vig-os` value > prompt/default. The
  resolved values are written back on every (re)scaffold, so a manifest-bearing
  repo upgrades with `install.sh --force` and **no mode/identity flags** while
  keeping its shape and names. Note the behavior change: environment variables
  such as `SHORT_NAME` and `ORG_NAME` now suppress the corresponding
  interactive prompts entirely — the prompt only appears when neither a
  flag/env value nor a manifest value resolves the key.
- **Legacy consumers** (version-only `.vig-os`, or none) get their mode
  inferred conservatively on upgrade from the tree shape: a populated
  `.devcontainer/` plus `flake.nix`/`.envrc` widens to `both` (ambiguity always
  resolves to the wider mode, and the inference is printed; interactive runs
  confirm). The inferred mode is persisted, so the file self-documents from the
  first upgrade on. A repo is never reshaped on inference alone.
- **Mode switching never happens implicitly.** An explicit `--mode` that
  contradicts the persisted `DEVKIT_MODE` refuses: inspect the would-be change
  with `--preview` first, then either keep the persisted mode or set
  `DEVKIT_MODE` in `.vig-os` yourself on a dedicated, clean upgrade branch (the
  preflight-guard flow below) and re-run the upgrade.
- **Manifest keys govern scaffold shape and policy rendering; `flake.nix`
  governs the toolchain and hooks.** A `.vig-os` key steers *what the scaffold
  renders* (branching model, tag scheme, CI runner, Refs policy — realized at
  scaffold time into workflows and configs); the dev-shell toolchain and the
  flake-generated pre-commit hooks are `flake.nix`'s domain. A knob that drives
  two enforcement points (e.g. `DEVKIT_REFS_POLICY` renders both the
  `validate-commit-msg` hook arg and CI's `validate-commit-range` from one key,
  [#1282](https://github.com/vig-os/devkit/issues/1282)) keeps its mapping in
  lockstep across both renderers.
- **Future flags live here.** The manifest is the home for upcoming per-project
  devkit switches (e.g. the raw-YAML hook opt-out planned in
  [#883](https://github.com/vig-os/devkit/issues/883)). `.vig-os` is a
  managed file: the devkit-known keys are re-read and written back on upgrade —
  do not park unrelated custom keys in it.
- **Combining keys for a solo/private repo.** Several of these keys assemble into
  a documented **solo adoption profile** — a single-user, private repo that keeps
  the hook stack and upgrade path but drops the team/traceability layer. See
  [`docs/SOLO_ADOPTION.md`](./SOLO_ADOPTION.md)
  ([#1285](https://github.com/vig-os/devkit/issues/1285)).

### Commit and branch policy on the flake surface (direnv consumers)

`DEVKIT_BRANCH_TYPES`, `DEVKIT_COMMIT_TYPES`, `DEVKIT_REFS_POLICY` and
`DEVKIT_REFS_OPTIONAL_TYPES` reach the
**scaffolded** `.pre-commit-config.yaml` and **CI** automatically on
re-scaffold/upgrade. The **flake-generated** consumer surface (direnv repos
that opted into `mkProjectShell`'s `hooks`) reads those keys at eval time
through the project's own `flake.nix` — a **scaffold-once file the upgrade
never overwrites**. New scaffolds ship the reader; a repo whose `flake.nix`
predates #1432/#1434 ports it by hand (the same one-time port as the #1224
`workflow` forwarding):

1. Copy the managed `vigOsValue` / `vigOsList` / `workflow` / `branchTypes` /
   `commitTypes` / `refsPolicy` / `refsOptionalTypes` `let`-block from the
   current template
   ([`assets/workspace/flake.nix`](https://github.com/vig-os/devkit/blob/main/assets/workspace/flake.nix))
   over your existing `workflow` reader.
2. Copy the `nixpkgs.lib.optionalAttrs (builtins.functionArgs … )` forwarding
   blocks after the `mkProjectShell` argument set. The `functionArgs` guard
   keeps older pinned devkits evaluating (they fall back to the stock values
   instead of failing).

Without the port the knobs still work everywhere except the locally generated
hooks — which then keep the stock values, and the loud signal comes from CI's
gates instead. Validation is eval-time and loud: a bad value (branch/commit
type charset, an empty list, an unknown Refs policy) fails `nix develop` with
a `branchTypes` / `commitTypes` / `refsPolicy` / `refsOptionalTypes`
message.

Note that the flake-generated config only *carries* the commit-message hooks
from devkit 1.8.0 on ([#1434](https://github.com/vig-os/devkit/issues/1434)) —
before that a direnv consumer had no local `commit-msg` stage at all, so
`DEVKIT_COMMIT_TYPES` / `DEVKIT_REFS_POLICY` were realized through CI only.

## Adopting the harness

The `harness` feature group is devkit's opt-in agent-delivery harness: the
`harness` CLI's guards, gates and events, the role and pass skills, and the
context layout ([ADR-harness](rfcs/ADR-harness.md),
[#2118](https://github.com/vig-os/devkit/issues/2118)). It is default-off and
first ships in 2.0.0. What each part does is listed under
[Scaffold feature opt-ins](#scaffold-feature-opt-ins); this section is the
order to adopt it in.

1. **Enable the group.** Add `DEVKIT_FEATURES_ENABLED=harness` to `.vig-os`,
   check the plan with `install.sh --preview`, then run
   `install.sh --version <X.Y.Z> --force` on a branch (or merge the
   `devkit-upgrade` adoption PR that carries the key). The scaffold writes the
   managed recipes, skills and workflow, and the seeds under `docs/process/`
   and `docs/tracking/`, plus the context seeds. A seed is written only when
   absent and is yours from then on.
2. **Config contract 1.** `docs/process/harness.yaml` starts with
   `contract: 1`, the version of the config contract it is written against
   ([ADR-harness §2](rfcs/ADR-harness.md#2-consumer-config-contract)), and
   `version:`, your own harness version. Contract 1 is first consumable in
   2.0.0. A change to any file in `harness_files` is a change to your harness:
   bump `version:` and add a `changelog` line, by the rule in the seed's
   comment. Your procedure (roles, passes, gates, branch and commit
   conventions) lives in `docs/process/operating-model.md`; the CLI never
   reads it.
3. **The first green check.** Run `just roadmap` once to write the views, add
   the ADR index (`adr.index`), then `just harness-check <base>`, e.g.
   `just harness-check origin/dev`.
4. **The context layout.** Follow [HARNESS_CONTEXT.md](HARNESS_CONTEXT.md):
   [convert a root `CLAUDE.md`](HARNESS_CONTEXT.md#converting-a-non-shim-root-claudemd)
   that is not the `@AGENTS.md` shim, and give every context directory its
   pair (`harness context template <dir>` prints the `AGENTS.md`).
5. **List R7 last.** Once the root files are converted and every context
   directory has its pair, add `R7` to `refcheck.rules`, so
   `just harness-check` keeps the layout in shape
   ([Listing R7](HARNESS_CONTEXT.md#listing-r7)). The seeded rules omit it so
   that enabling the group never fails a gate at once.
6. **Gate and land.** `just prcheck <base> <pr> <head-sha>` checks a PR's body
   and diff. `just ci-local <pr>` runs `gate.steps` at the PR's head and posts
   `gate.local_context`; it needs the head's flake, so it refuses unless
   `DEVKIT_MODE` is `direnv` or `both`, and a `devcontainer` or `bare`
   consumer gates on hosted contexts only. `just land <pr>` merges a topic PR
   into the trunk only when every `gate.contexts` context passed at its exact
   head (running `ci-local` first when `gate.local_context` is one of them),
   then delivers the merge commit through the `deliver.command` hook. Run
   `just deliver <sha>` by hand only for a trunk commit. **Trust boundary:**
   `ci-local`, `land` and `deliver` run the PR's or the trunk's recipes, hooks
   and flake with your full environment, credentials included. Run them only
   on PRs whose code you would run anyway, never on an untrusted fork PR;
   `ci-local` and `land` refuse a PR whose head is in a fork.

### Migrating from your own copy of the harness

A repository that already runs its own copy of these guards switches in **one
adoption PR** ([ADR-harness §8](rfcs/ADR-harness.md#8-rollout-migration-and-acceptance)):

1. **Map the config** into `docs/process/harness.yaml` and
   `docs/tracking/`:
   - a hard-coded milestone table goes to `milestones.yaml` (under
     `tracking.dir`);
   - a hard-coded repository slug is deleted: the CLI reads `DEVKIT_REPO`;
   - compare your vocabularies with the defaults, and add each extra name
     under `tracking.vocabulary.<axis>.add` (`kinds`, `statuses`,
     `severities`, `methods`);
   - the agent-directory list, the doc caps, the ADR paths, the view paths and
     the settings file R8 checks go to `context`, `adr`, `tracking.views` and
     `refcheck.settings`;
   - a per-PR edge-item cap kept in the ownership file moves to
     `batch.edge_items_max_per_pr`;
   - the delivery settings go to `deliver.settings`, and the delivery script
     itself to `deliver.command`;
   - set `contract: 1` and bump your harness `version:`.
2. **Prove equivalence before deleting anything.** Replay your guards and
   devkit's over your last 50 merged PRs (or all of them, if there are fewer)
   plus your corpus of known bypasses. The verdicts must match; every
   difference is either a devkit bug, fixed before you adopt, or a documented
   contract difference.
3. **Switch, in the same PR:** enable `harness`, delete your local tracking
   and refcheck scripts and your `ci-local`/`land` recipes, point
   `harness_files` at your config, and point your remaining repo-local tests
   at `vig_utils.harness`. Your suite stays green throughout.

## What a consumer needs to know

The image is a **pure-Nix userland**, not Debian. The migration restored the
FHS conveniences real tooling assumes, but the contract differs from the old
image:

- **No `apt`.** The image has no `apt`/`dpkg`. Do not `apt-get install` in
  `post-create.sh`; rely on the baked toolchain, `uv`/`npm` for language deps, or
  Nix (below). Post-create steps that shell out to `apt` should be removed.
- **`/usr/bin/env` exists.** The universal `#!/usr/bin/env <interp>` shebang
  works (so `node_modules/.bin/*`, etc. run).
- **`npm install -g` works.** The global prefix is `/usr/local` (on `PATH`);
  globally-installed CLIs resolve. Prefer `npx` / local devDependencies where you
  can.
- **`docker` resolves to `podman`.** The image ships `podman` plus a
  `docker → podman` shim. Docker-out-of-Docker works when the host container
  socket is mounted and `CONTAINER_HOST`/`DOCKER_HOST` are set (the scaffolded
  `docker-compose.yml` does this). There is no Docker engine.
- **Python is CPython 3.14, uv-managed — but opt-in.** The image provides
  Python and `uv`, yet the scaffold itself is **language-neutral** and ships no
  `pyproject.toml`
  ([#929](https://github.com/vig-os/devkit/issues/929)); the `just`
  lint/format/test recipes no-op until one exists. Add a Python package layout
  with `nix flake init -t github:vig-os/devcontainer#python`
  ([#930](https://github.com/vig-os/devkit/issues/930)) or `uv init`. Once
  present, the project venv lives at `/root/assets/workspace/.venv` and is
  populated by `just sync` (`uv sync`).
  Pin `requires-python` as a **range** (`>=3.14,<3.15`), never an exact patch —
  `flake.lock` is the reproducibility anchor, and an exact `==3.14.x` pin can be
  unsatisfiable against the image's interpreter.
- **Pre-compiled PyPI (manylinux) wheels run.** numpy/scipy/pandas and
  PyPI-distributed tools (`pymarkdown`'s `pyjson5`, etc.) load: the image ships
  the FHS dynamic loader and the C++/zlib runtime on the loader path.
- **pre-commit linters come from the flake.** `ruff`/`ruff-format`/`typos` are
  `language: system` hooks sourced from the baked toolchain (not upstream
  manylinux wheels), so they run without per-host setup.

## Adding tools the image does not ship

The image stays deliberately minimal — it ships build automation, git/gh,
`uv`/Python, Node, shell tooling, linters, and the agent toolkit, but **not**
language toolchains like Rust, Go, or a C/C++ compiler. Source extra tools
**on-demand** rather than growing the base image:

- **A shipped language pack, when there is one.** For **Rust**, do not
  hand-roll `cargo`/`rustc`: use the Rust pack (`vigos.lib.mkRustProject`),
  which brings the pinned toolchain *and* the check suite. See
  [Rust projects: the Rust pack](#rust-projects-the-rust-pack). For a C/C++
  toolchain, enable the `native` module
  ([The native-build contract](#the-native-build-contract)).
- **Per-project flake (preferred, reproducible) for ad-hoc tools.** In a
  `direnv`-mode project, add them to `mkProjectShell`'s `extraPackages` (a
  plain list):

  ```nix
  vigos.lib.mkProjectShell {
    inherit pkgs;
    extraPackages = [ pkgs.protobuf pkgs.pkg-config pkgs.openssl ];
  };
  ```

  This is pinned, reproducible, and shared by `direnv`, `nix develop`, and CI.
- **Ad-hoc inside the image.** The baked Nix has `nix-command`/`flakes` enabled,
  so `nix shell nixpkgs#<pkg> -c …` and `nix develop` work out of the box,
  including local builds. Good for one-offs; not a substitute for a pinned
  project toolchain (the default registry tracks `nixpkgs-unstable`).

If a toolchain recurs across vigOS projects, promote it to a shared, opt-in
module rather than baking it into every consumer's image.

### The native-build contract

`uv sync` compiles a dependency from sdist whenever PyPI has no wheel for the
image's CPython (`cp314`) — common for scientific packages (pycatima, f2py
extensions, anything built with scikit-build-core or meson-python). The image
ships **no C/C++ compiler**, so where that toolchain comes from is an explicit,
tiered contract:

1. **Pure-Python / wheel-only projects — nothing to do.** Pre-compiled
   manylinux wheels load out of the box (see above); the image works as-is.

2. **Native deps, `direnv` mode (preferred).** Enable the curated `native`
   capability module in the project flake
   ([#884](https://github.com/vig-os/devkit/issues/884), contract in
   [`docs/rfcs/ADR-capability-modules.md`](rfcs/ADR-capability-modules.md)):

   ```nix
   devShells.default = vigos.lib.mkProjectShell {
     inherit pkgs;
     modules = [ "native" ]; # stdenv.cc, cmake, gnumake, pkg-config + CC/CXX
   };
   ```

   The module is the shipped, tested equivalent of the hand-rolled
   `extraPackages = [ pkgs.stdenv.cc pkgs.cmake pkgs.gnumake pkgs.pkg-config ]`
   list (which still works and still wins PATH lookup over module packages if
   you need to override a tool). Inside `nix develop` / `direnv` the shell
   puts `cc`/`c++` on PATH and exports generic `CC`/`CXX`, so build backends
   find a real compiler regardless of what the image's baked interpreter
   recorded at image-build time (the image's sysconfig records are sanitized
   to the same generic names —
   [#879](https://github.com/vig-os/devkit/issues/879)). This path is
   field-validated by the 0.4.0 downstream runs
   ([#639](https://github.com/vig-os/devkit/issues/639)).

   Capability modules are a **dev-shell / direnv-mode feature only**: enabling
   one changes nothing about the published image, which stays base-only.
   Shipped today: `native`, `node`, `docs`, `guardrails` and `rust`. `rust` is
   meant to be used through `lib.mkRustProject`, not bare
   ([Rust projects: the Rust pack](#rust-projects-the-rust-pack)). `geant4`,
   `fortran`/`f2py` and `root` are named candidates gated on a concrete
   consumer ask.

3. **Native deps, `devcontainer` mode (middle path).** No direnv migration
   required: the baked Nix has flakes enabled, so run the sync *through* a Nix
   shell inside the container:

   ```bash
   # Against the project flake (pinned, reproducible):
   nix develop -c just sync

   # Ad-hoc, when the project has no flake yet:
   nix shell nixpkgs#gcc nixpkgs#cmake -c uv sync
   ```

   This is the supported interim answer for devcontainer-mode repos whose
   dependencies lack `cp314` wheels. The pinned `nix develop -c` form also
   works in CI until the nix-direct CI lane
   ([#854](https://github.com/vig-os/devkit/issues/854)) lands; #854
   tracks running consumer CI inside the project devshell so the contract is
   enforced in CI, not just locally.

#### Worked example: heavyweight scientific dependencies

A bare compiler is often not enough. An extension that links against Geant4 or
ROOT needs the library's headers, shared objects, and CMake package config at
build time — none of which a fatter base image could supply generically. The
project flake provides all of it, pinned:

```nix
devShells.default = vigos.lib.mkProjectShell {
  inherit pkgs;
  modules = [ "native" ]; # compiler + generic build tools
  extraPackages = [
    pkgs.geant4 # headers + libs + Geant4 CMake config
    pkgs.root # ROOT, likewise
  ];
};
```

`nix develop` composes the include/library/CMake search paths from these
packages, so the build backend compiles against the exact Geant4/ROOT revision
pinned by the project's `flake.lock`. This is why the answer to "the build
needs gcc" is the flake, not the image: the same mechanism scales from a bare
compiler to a full scientific stack.

#### Overriding the Python interpreter for ABI alignment

`mkProjectShell` pins CPython 3.14 by default. A nixpkgs-provided package with a
compiled Python binding is built against **nixpkgs' own default CPython**, not
the devkit's 3.14 — so importing it from the 3.14 interpreter fails with an ABI
mismatch, and `extraPackages` alone cannot fix it (it adds the package to the
shell but cannot change the interpreter `uv` pins). Pass the matching
interpreter as `python` to align them
([#1038](https://github.com/vig-os/devkit/issues/1038)):

```nix
devShells.default = vigos.lib.mkProjectShell {
  inherit pkgs;
  python = pkgs.python313; # match freecad's ABI (nixpkgs default CPython)
  extraPackages = [ pkgs.freecad ];
};
```

The override flows through the whole shell: `UV_PYTHON` (so `uv sync` builds the
venv against 3.13), and the bare `python`/`python3` on PATH. `pkgs.freecad`'s
`import FreeCAD` then works from the project venv. Omit the argument and the
shell is byte-identical to the pinned-3.14 default — this is a per-project escape
hatch for compiled nixpkgs bindings (FreeCAD today; Geant4/ROOT Python bindings
later), not a general downgrade knob.

#### Non-goal: a C/C++ toolchain in the base image

The published image will **not** ship gcc/cmake:

- it breaks the minimal-image stance and inflates every consumer, most of
  which never compile anything;
- it still would not suffice — real native builds also need third-party
  headers, libraries, and build config (see the Geant4 example above), which
  only a pinned project flake provides reproducibly.

The in-image behavior when no toolchain is provided is tracked in
[#879](https://github.com/vig-os/devkit/issues/879); the toolchain
itself always comes from one of the tiers above.

## Rust projects: the Rust pack

The Rust pack is devkit's supported way to build a Rust repo
([#1400](https://github.com/vig-os/devkit/issues/1400),
[#1496](https://github.com/vig-os/devkit/issues/1496)). One call,
`vigos.lib.mkRustProject`, returns the dev shell, the `nix flake check` suite
and the `packages` together:

| `checks.<system>.*` | what it runs |
| --- | --- |
| `fmt` | `cargo fmt --check` |
| `clippy` | `cargo clippy --all-targets` with warnings denied |
| `nextest` | `cargo nextest run` (minus `sandboxExcludes`, below) |
| `doctest` | `cargo test --doc` (nextest cannot run doctests) |
| `doc` | `cargo doc` with warnings denied (broken intra-doc links) |
| `deny` | `cargo deny check bans licenses sources`, when `deny.toml` exists |
| `<crate>` / `workspace` | the package build itself, `cargo auditable` by default |

Hand-adding `pkgs.cargo`/`pkgs.rustc` to `extraPackages` gives you a compiler
and none of that: CI then compiles nothing and reports success.

### A new Rust repo

Start from the template, then scaffold devkit on top:

```bash
mkdir my-crate && cd my-crate && git init
nix flake init -t github:vig-os/devkit#rust
curl -sSfL https://raw.githubusercontent.com/vig-os/devkit/main/install.sh | bash -s -- --mode direnv .
```

The order matters: the scaffold detects `Cargo.toml` and then seeds

- a `flake.nix` on `mkRustProject` (direnv and `both` modes), forwarding the
  `.vig-os` hook settings like the stock flake does;
- a cargo `justfile.project`: `just lint` is rustfmt plus clippy with warnings
  denied, `just test` is `cargo test --workspace` (doctests included), and
  `just sync` is `cargo fetch`;
- base `rustfmt.toml`, `clippy.toml` and `deny.toml`.

An existing Rust repo adopting devkit gets the same three on its first
scaffold, because its `Cargo.toml` is already there (the flake only when the
repo has no `flake.nix` of its own yet). The template
is just a starter crate that already passes the whole suite.

### A repo that was scaffolded before it was Rust

`flake.nix` and `justfile.project` are preserved files, so they are only
seeded on the **first** scaffold. A repo that gained its `Cargo.toml` later, or
was scaffolded before devkit shipped the seeds, keeps its old ones, and the
scaffold prints a notice naming each. The base tool configs are still seeded
by the upgrade that first detects the `Cargo.toml`, wherever the repo has none.

Port the two files by hand:

- **`flake.nix`**: take
  [`assets/flake.d/rust.flake.nix`](../assets/flake.d/rust.flake.nix) and
  carry over your `extraPackages` and `hooks`. Its `.vig-os` reader block is
  identical to the stock flake's, so only the `outputs` change: a
  `rust = vigos.lib.mkRustProject { … };` binding, then
  `devShells.default = rust.devShell;` and `inherit (rust) checks packages;`.
- **`justfile.project`**: take the recipes from
  [`assets/justfile.d/rust.justfile.project`](../assets/justfile.d/rust.justfile.project)
  (`lint`, `test`, `sync` at least; `ci.yml` calls them in every mode).

### Pinning the toolchain

Without a `rust-toolchain.toml` the pack builds with the pinned nixpkgs Rust.
Once you add one, `mkRustProject` builds with exactly that toolchain (dev shell
and checks alike) and needs its content hash:

```nix
rust = vigos.lib.mkRustProject {
  inherit pkgs;
  src = ./.;
  toolchainHash = pkgs.lib.fakeHash; # build once; use the `got:` hash it prints
};
```

The evaluation error spells out the same steps. The hash changes whenever the
channel or the component list in `rust-toolchain.toml` does, and the same error
tells you.

### Tests the Nix sandbox cannot run

`checks.nextest` runs inside the Nix build sandbox: no PTY, no process-group or
signal control, no network, no writable `$HOME`, and on darwin stricter still.
Exclude such tests from the sandboxed check with nextest filter expressions
([#1834](https://github.com/vig-os/devkit/issues/1834)):

```nix
rust = vigos.lib.mkRustProject {
  inherit pkgs;
  src = ./.;
  sandboxExcludes = [ "test(pty_)" "binary(supervisor)" ];
};
```

They are skipped by `checks.nextest` only. `just test` runs `cargo test
--workspace` outside the sandbox, and CI runs `just test`, so the excluded
tests still gate every PR. Prefer this to `nextest = false`, which also drops
every test the sandbox *can* run.

### The base tool configs

The seeded `rustfmt.toml`, `clippy.toml` and `deny.toml` are a starting point,
yours from the first commit: an upgrade never overwrites them. They are seeded
only by the scaffold that adopts Rust (the first one that detects
`Cargo.toml`), never into a repo that already declares `rust`, and never beside
an equivalent the tool also reads (`.rustfmt.toml`, `.clippy.toml`,
`.cargo/deny.toml`). `deny.toml`
turns the `deny` check on; its licence allow-list is permissive-only and
ignores `publish = false` crates. Advisories are not in the sandboxed check
(they need the network), so run `cargo deny check advisories` in CI or by hand.
Lint *levels* belong in `Cargo.toml`'s `[lints]` / `[workspace.lints]` (the
template shows the shape); `clippy.toml` only tunes how lints behave.

Every `mkRustProject` argument (`crates`, `cargoExtraArgs`, `tools`,
`crateOverrides`, the performance ratchet, …) is documented at the top of
[`nix/mk-rust-project.nix`](../nix/mk-rust-project.nix). For Renovate, add
`cargo` to a preserved `renovate.json`
([below](#renovate-add-cargo-to-a-rust-repos-renovatejson)).

## Projects that ship packages to other flakes

The scaffolded `flake.nix` follows devkit's pinned nixpkgs
(`nixpkgs.follows = "vigos/nixpkgs"`). That is deliberate: the dev shell, the
hooks and the image then resolve one tested nixpkgs. A project that also
exposes `packages` (a Rust CLI built by `mkRustProject`, say) is a flake other
flakes take as an input, and their lock then carries devkit's whole input
tree: home-manager twice, the hook generator, the services stack and a second
nixpkgs, none of which a package build reads
([#1832](https://github.com/vig-os/devkit/issues/1832)).

The project does not have to change anything. The consuming flake decides,
with this stanza (replace `my-tool` with the project's input name):

```nix
{
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";
    my-tool.url = "github:my-org/my-tool";

    # Build my-tool's packages with THIS flake's nixpkgs: one nixpkgs in the
    # lock, and the package hits the same binary cache as everything else.
    my-tool.inputs.nixpkgs.follows = "nixpkgs";
    my-tool.inputs.vigos.inputs.nixpkgs.follows = "nixpkgs";

    # Drop the devkit inputs a package build never reads. `follows = ""` is
    # Nix's way to empty an input: it is neither locked nor fetched.
    my-tool.inputs.vigos.inputs.nixpkgs-unstable.follows = "";
    my-tool.inputs.vigos.inputs.home-manager.follows = "";
    my-tool.inputs.vigos.inputs.home-manager-unstable.follows = "";
    my-tool.inputs.vigos.inputs.git-hooks-nix.follows = "";
    my-tool.inputs.vigos.inputs.treefmt-nix.follows = "";
    my-tool.inputs.vigos.inputs.process-compose-flake.follows = "";
    my-tool.inputs.vigos.inputs.services-flake.follows = "";
  };

  outputs =
    { my-tool, ... }:
    {
      packages.x86_64-linux.default = my-tool.packages.x86_64-linux.default;
    };
}
```

The lock shrinks from devkit's full tree to `nixpkgs`, `crane`, `fenix` and
`flake-utils`, the four inputs a package build uses, and the package is the
same derivation either way. This is a contract devkit keeps:
`tests/test_flake_package_consumers.py` builds a Rust project's package through
this exact block on every PR, and fails if devkit ever adds an input the stanza
does not cover, or starts reading one it drops.

Why the scaffold does not flip the direction instead (`vigos` following the
project's `nixpkgs`): devkit's tools, overlay and image are built and cached
against its own pin, so a project that re-pinned them would rebuild the dev
shell from source and test a toolchain devkit never tested. Keeping that choice
with the consumer of the *package* scopes it to the one output that does not
care.

## Env-only endpoint lint

The next upgrade that advances the flake pin to a release containing #1931
installs the default-on endpoint lint when hooks are flake-generated. It scans
shell, dotenv, Python, YAML, TOML and JSON; documentation files are outside its
scope. Parse failures emit a notice and scan line-by-line, and only findings fail.

For an intentional literal, put `# devkit: allow-endpoint` on the assignment line.
To exclude a path, customize the preserved project `flake.nix`:

```nix
devShells.default = vigos.lib.mkProjectShell {
  inherit pkgs;
  hooks.no-hardcoded-endpoints.excludes = [ "^tests/fixtures/legacy\\.py$" ];
};
```

Dotenv files use the companion `no-hardcoded-endpoints-dotenv` hook; set its
`excludes` the same way for dotenv paths. These overrides survive upgrades.
A preserved, committed `.pre-commit-config.yaml` is not replaced by an upgrade:
copy both endpoint hook blocks from the updated template when adopting this
lint, and use the hook's YAML `exclude` regex for path exceptions. Existing
copies also need the updated language/path filters; upgrading the CLI alone
does not change a preserved hook block. Generated configs pick up these changes
on the next pin update and shell entry. See the
[tool README](../packages/vig-utils/README.md#endpoint-lint) for CLI behavior.

## Customizing pre-commit hooks from the project flake (opt-in)

Since [#883](https://github.com/vig-os/devkit/issues/883) the shared
hook set is defined once in the vigOS flake, and a consumer can compose it
from the **preserved** project `flake.nix` instead of hand-editing the
scaffolded `.pre-commit-config.yaml`:

> **`direnv` scaffolds opt in by default** ([#1167](https://github.com/vig-os/devkit/issues/1167)).
> A fresh `direnv` scaffold ships `flake.nix` with `hooks = { }` already active
> and no hand-managed `.pre-commit-config.yaml`, because the direnv CI lane runs
> on the bare host runner, where the flake-generated set — resolved entirely from
> the Nix store — is more robust than building the committed YAML's remote
> pre-commit repo hook envs per runner. Everything in this section still applies
> — customize via the `hooks`/`hooksExcludes` block; the generated config is a
> gitignored store symlink. `container`/`both` scaffolds keep the hand-managed
> YAML with the block commented out, and `bare` ships no flake at all.

```nix
devShells.default = vigos.lib.mkProjectShell {
  inherit pkgs;
  hooks = {
    pymarkdown.enable = false;                            # toggle a base hook
    detect-private-keys.excludes = [ "worker/src/index\\.ts" ];
    validate-branch-name.args = [ "--types=feature,bugfix,wip" ];  # override an argv
    my-data-check = {                                     # fully custom hook
      enable = true;
      entry = "./scripts/check-dat.sh";
      files = "\\.dat$";
      language = "system";
    };
  };
  hooksExcludes = [ "^data/stopping/" "\\.dat$" ];        # global excludes
};
```

The contract:

- **Opt-in only.** Without a `hooks`/`hooksExcludes` argument nothing changes:
  the dev-shell is byte-identical to before and your (preserved,
  [#878](https://github.com/vig-os/devkit/issues/878))
  `.pre-commit-config.yaml` stays the runner config, hand-managed by you.
- **Opting in makes the flake the generator.** On shell entry (a
  config-only snippet inside the `shellHook`) the rendered
  [git-hooks.nix](https://github.com/cachix/git-hooks.nix) config is
  installed as `.pre-commit-config.yaml` — a symlink into the Nix store. Add
  `.pre-commit-config.yaml` to `.gitignore`: it is a generated artifact now
  and regenerates on every toolchain bump.
- **`.githooks` stays the hook entry point — generation never rewires
  `core.hooksPath`.** Opting in only maintains the config symlink; it never
  touches `core.hooksPath` or installs anything into `.git/hooks`, so the
  scaffold's `.githooks` scripts (sanctioned-environment guard, any
  repo-owned additions) keep running all stages, and `.githooks/pre-commit`'s
  `prek run` picks the generated config up from the repo root. Opting back
  out leaves the git wiring untouched for the same reason.
- **A hand-edited file is never clobbered.** If a regular (non-symlink)
  `.pre-commit-config.yaml` exists, the installation script *refuses* and
  warns instead of overwriting. To complete the opt-in, port your
  customizations (global `exclude:`, per-hook `exclude:`) into the
  `hooks`/`hooksExcludes` block as above, then delete the YAML and gitignore
  it. To opt back out, remove the `hooks` argument and commit a plain YAML
  again.
- **`pymarkdown` is in the base set.** Since
  [#1170](https://github.com/vig-os/devkit/issues/1170) `pymarkdownlnt` is
  packaged in the flake and `pymarkdown` is a `language: system` base hook, so
  the generated set includes it — `direnv`/`bare` consumers gain markdown lint
  from the shared toolchain like `shellcheck`/`typos`. Toggle it off with
  `pymarkdown.enable = false` if a repo has no markdown to lint.
- **The hook runs `fix`, so three rules ship disabled.** Since
  [#1574](https://github.com/vig-os/devkit/issues/1574) the scaffolded
  `.pymarkdown` disables `md029`, `md031` and `md046`: their *fixers* rewrite
  document meaning on a fenced code block indented inside an ordered list item
  (md031 de-indents the second such fence to column 0 and still exits
  "success"; md029 renumbers deliberate continuation numbering and can abort
  the run with `BadPluginFixError`; md046 deletes fence markers along with
  their language tags). `pyml` pragmas gate `scan` but not `fix`, so there is
  no per-site opt-out, and the hook's modify-and-fail loop makes re-add +
  re-commit the reflex that lands the rewrite. Reproducers and rationale are in
  `.pymarkdown.config.md`. **`.pymarkdown` is a preserved file — seeded once,
  never overwritten** — so a repo scaffolded before this landed keeps its own
  copy: add the three `"enabled": false` entries by hand (or re-enable them
  deliberately if you run `scan` rather than `fix`).
- **The commit-message and agent-identity guards are in the base set.** Since
  [#1434](https://github.com/vig-os/devkit/issues/1434) the generated config
  carries `validate-commit-msg` (`commit-msg` stage),
  `prepare-commit-msg-strip-trailers` (`prepare-commit-msg` stage) and
  `check-agent-identity`, resolving the `vig-utils` console scripts from the
  pinned devkit — so `.githooks/commit-msg` actually rejects a malformed
  message and `git commit --author="Claude <…>"` is refused locally, as in a
  container-mode consumer. Before that release the `commit-msg` stage was
  empty for flake-hooks consumers and only CI enforced the standard. The
  `--types` / `--refs-optional-types` args follow `DEVKIT_COMMIT_TYPES` and
  `DEVKIT_REFS_POLICY` (see [Commit and branch policy on the flake
  surface](#commit-and-branch-policy-on-the-flake-surface-direnv-consumers)).
- The planned declarative `.vig-os` manifest
  ([#885](https://github.com/vig-os/devkit/issues/885)) will carry an
  explicit raw-YAML opt-out flag so the choice is recorded per-repo rather
  than inferred from the file state.

## Updating

A devkit release reaches a consumer through **two coupled channels** that must
move together ([#1263](https://github.com/vig-os/devkit/issues/1263)):

- **Scaffold + image** — `install.sh --force --version X.Y.Z` rewrites the
  managed files and advances `DEVKIT_VERSION` in `.vig-os` to `X.Y.Z` (your
  `flake.nix`/`.envrc`/`pyproject.toml` and a populated `.devcontainer/` are
  preserved). Without `--version` it re-applies the current pin.
- **Dev-shell toolchain** (`vig-utils`, hook sets, `mkProjectShell`) — governed
  by the `vigos` input in `flake.lock`, advanced by `nix flake update vigos`.

The upgrade takes care of both: after the scaffold, `install.sh --force` runs
`nix flake update vigos` itself when the workspace is a direnv/`both` consumer
with a floating input and host `nix` is available; otherwise it prints the
manual step. Review and commit the `flake.lock` change together with the
scaffold diff. Should the two ever drift anyway (e.g. a raw `podman run`
upgrade), the dev shell warns on every entry until the lock is advanced.
A **pinned** input is advanced only when `.vig-os` sets
`DEVKIT_FLAKE_PIN_ADVANCE=true` — then `flake.nix` changes too, and both files
are committed with the upgrade; a pin left behind `DEVKIT_VERSION` fails CI (see
[`DEVKIT_VERSION` and the pinned flake `ref` move in lockstep](#devkit_version-and-the-pinned-flake-ref-move-in-lockstep),
[#1752](https://github.com/vig-os/devkit/issues/1752)).

- **Toolchain versions / CVEs:** advance the pinned `nixpkgs` revision
  (Renovate's `nix` manager opens the PR); `flake.lock` is the controlling
  version document.

### Upgrading to 2.0.0

**What 2.0.0 removes** ([ADR-harness §6](rfcs/ADR-harness.md#6-skills-and-retirement-2123)):

- the 33 issue-workflow skills under `.claude/skills/` (`issue_*`, `pr_*`,
  `worktree_*`, `inception_*`, `code_*`, `ci_*`, `design_*`, `git_commit`,
  `solve-and-pr`, `branch-naming`, `tdd` and `subagent-delegation`,
  [#2123](https://github.com/vig-os/devkit/issues/2123));
- the worktree pipeline: `just worktree-start` and the other recipes of
  `.devcontainer/justfile.worktree`, `.claude/agent-models.toml` and
  `.claude/worktrees.json`. Scripts that called `just worktree-start` have no
  replacement recipe; the harness roles run as agent sessions that use
  `just land`;
- the `vig-utils` CLIs `resolve-branch` and `derive-branch-summary`, which
  served only that pipeline
  ([#2191](https://github.com/vig-os/devkit/issues/2191)).

If you used them, either [adopt the harness](#adopting-the-harness) or stay on
1.x (below).

**Your upgrade prunes them only where devkit shipped them.** A skill path or
`.devcontainer/justfile.worktree` goes only when its group (`skills` or
`worktree`) was active at your 1.x pin. A `SKILL.md` you edited in such a group
is still pruned: devkit shipped it. Only files you added in a retired skill
directory, and files in a group you had disabled, are kept. The rules are
under **Retired group paths** in
[Scaffold feature opt-ins](#scaffold-feature-opt-ins). **If you listed `skills` or
`worktree` in `DEVKIT_FEATURES_DISABLED`, keep them there until the 2.0.0
adoption has merged:** while your pin is 1.x, that key is what keeps your own
same-named files out of the prune. After that they are harmless no-ops; the
upgrade's notice says which applies.

**Crossing the major is explicit:** how, and why a scheduled run or GitHub's
"Latest" mark never offers you 2.0.0
([#2138](https://github.com/vig-os/devkit/issues/2138)), is in
[Scheduled upgrades stay within your major](#scheduled-upgrades-stay-within-your-major).

**To keep the schedule off meanwhile**, set `DEVKIT_AUTO_UPGRADE=false` in
`.vig-os` **on the branch the upgrade job checks out**: `dev` under gitflow,
`main` under trunk. The job reads the key there, which under gitflow is not
your default branch.

**1.x after 2.0.0.** Once 2.0.0 is published, devkit's release flow cannot
publish a 1.x release: promote refuses a version below the highest published
final release ([known limit](RELEASE_CYCLE.md#github-latest-and-the-latest-major-ceiling)).
A 1.x pin keeps working at the release it names. The 1.x maintenance policy is
an open decision, tracked in
[#2140](https://github.com/vig-os/devkit/issues/2140).

### Scheduled upgrades stay within your major

The scaffolded `devkit-upgrade.yml` adopts devkit releases on its weekly
schedule only **within the major of your `DEVKIT_VERSION` pin**
([#2131](https://github.com/vig-os/devkit/issues/2131)). It lists the published
releases and picks the newest final (non-draft, non-prerelease) `X.Y.Z` with
your major; when your pin is already at or ahead of it, the run is a no-op and
its log names any newer major. A new devkit major therefore never arrives as a
scheduled adoption PR.

**Crossing a major is an explicit step.** Run the workflow by hand
(**Actions → Devkit Upgrade → Run workflow**, or
`gh workflow run devkit-upgrade.yml -f version=2.0.0`) with the version you
want. A dispatched version is adopted as given; when its major differs from your
pin, the run logs a notice and the adoption PR body opens with a **Major version
crossing** line. Read that release's notes and its section of this guide before
merging.

Outside the workflow, cross with an explicit
`install.sh --version 2.0.0 --force` on an upgrade branch. Without
`--version`, `install.sh --force` re-applies the `DEVKIT_VERSION` pin in your
`.vig-os`, in every delivery mode, so it never moves you to another release,
let alone another major
([#2139](https://github.com/vig-os/devkit/issues/2139)). Only a repo without a
pin (a fresh install) gets the GHCR `:latest` image, which follows the newest
release of any major. To upgrade, always pass the version you want.

**The devcontainer's update notice stays on your major's line.** The
`version-check.sh` notice in the container ("devkit X.Y.Z is available") reads
GitHub's `releases/latest`. While the [latest-major
ceiling](RELEASE_CYCLE.md#github-latest-and-the-latest-major-ceiling) is 1,
2.x releases are not marked "Latest", so a 1.x devcontainer is never told about
2.x. That is intended: a new major is adopted deliberately, by dispatching
`devkit-upgrade.yml` with the version or by `install.sh --version <X.Y.Z>
--force` as above, never because a notice suggested it.

**When the guard takes effect.** Scheduled runs always use your **default
branch's** copy of `devkit-upgrade.yml`, so the guard applies from the first
scheduled run whose default-branch workflow contains it. Under trunk that is
the run after you merge the adoption PR of a release with the guard. Under
gitflow the adoption PR lands on `dev`, and `main` keeps the old copy, which
still resolves the newest release of any major, until your own next release
from `dev` to `main`. To stay on the current major until then, set
`DEVKIT_AUTO_UPGRADE=false`, and remove it only once `main` carries the guarded
workflow. As a backstop for copies without the guard, devkit publishes 2.x
releases without the GitHub "Latest" mark, so `releases/latest` stays on the
newest 1.x until those copies are gone
([#2135](https://github.com/vig-os/devkit/issues/2135); the exit criterion is in
[RELEASE_CYCLE.md](RELEASE_CYCLE.md#github-latest-and-the-latest-major-ceiling)).

### Upgrade preflight guard and preview

An upgrade (a devkit-upgrade adoption PR, or a manual `install.sh --force`) rewrites and deletes
files across the consumer tree, so the installer requires it to land on a
dedicated working branch as a single reviewable, revertible diff
([#886](https://github.com/vig-os/devkit/issues/886)):

- **Protected branches refuse** — `main`, `dev`, `release/*` (prefix), and a
  detached `HEAD`. On a protected branch with a clean tree the installer
  offers to create and switch to `chore/devkit-upgrade-<version>` for you;
  non-interactively it refuses with that command as the hint.
- **Dirty trees refuse** — staged or unstaged changes to tracked files always
  refuse. Commit or stash first.
- **Untracked paths pass only if the upgrade will ignore them**
  ([#1826](https://github.com/vig-os/devkit/issues/1826)). Build output is often
  untracked only because its ignore rule arrives with the upgrade: a repo that
  just gained a `Cargo.toml` has a `target/`, and the Rust `.gitignore` fragment
  comes with the upgrade that detects it. The scaffold matches every untracked
  path against the root `.gitignore` it is about to write (template base,
  fragments for the detected languages, your `.gitignore.project`). It names
  the covered paths and leaves them in place; any other untracked path refuses
  the upgrade, by name, before a file is written. Already-gitignored clutter
  (`.venv/`) never counts, nor does an empty directory. `--allow-untracked`
  lets the upgrade run with untracked paths regardless; tracked changes still
  refuse. Upgrading to an image older than this check (`--version <old>`)
  refuses untracked paths outright, as before.
- **Non-git directories warn** — there is no VCS safety net, so the installer
  asks for explicit confirmation before continuing.
- **`--skip-preflight` bypasses** all of these checks; `--smoke-test` runs and
  fresh installs (no `--force`) are exempt.

To see what an upgrade would change before running it, use `--preview`:

```bash
curl -sSfL https://raw.githubusercontent.com/vig-os/devkit/main/install.sh \
  | bash -s -- --force --preview .
```

It prints the add/overwrite/preserve/delete file report and exits without
touching the tree (unlike `--dry-run`, which only prints the container command
and computes no file report).

### Fold the #1170 pymarkdown hook into a preserved config

A hand-edited `.pre-commit-config.yaml` is **preserved** on upgrade
([#878](https://github.com/vig-os/devkit/issues/878)) — your repo-specific
`exclude:` patterns survive, and in exchange no template hook change reaches
the file automatically. That is right for hook-stack *evolution* and wrong for
a hook *fix*: the repos carrying the broken block are exactly the ones the fix
was written for.

The scaffold therefore scans a preserved config for blocks the template retired
**because they break**, and prints the hit with `file:line`, a remedy, and one
machine-readable line
([#1652](https://github.com/vig-os/devkit/issues/1652)):

```text
preserved-hook-drift: pymarkdown-pre-1170 in .pre-commit-config.yaml
```

`devkit-upgrade.yml` lifts that line into the run summary and the adoption PR
body, so the notice lands where the upgrade is reviewed rather than in a
workflow log. `install.sh --force --preview` reports it too, before anything is
touched.

**The upgrade now folds it for you — when it can prove what it is replacing**
([#1654](https://github.com/vig-os/devkit/issues/1654)). The scan above is the
fallback, not the first line: a retired block that is **byte-identical** to the
text devkit itself shipped is replaced by the current template's hook, in place,
as an ordinary reviewable hunk in the adoption diff. Everything else in the file
— your global and per-hook `exclude:` patterns, your hook ordering, your
comments — is untouched, and the fold reports itself on the same channel:

```text
preserved-hook-fold: pymarkdown-pre-1170 in .pre-commit-config.yaml
```

Byte-identical means every byte. If you extended the block's `exclude:`, or
Renovate advanced its `rev:`, the fold **declines** and you get the warning
above instead — deliberately, because nothing then proves those bytes are
devkit's and not yours. Fold those by hand, as below.

**The one entry today.** A config scaffolded before
[#1170](https://github.com/vig-os/devkit/issues/1170) pulls pymarkdown from its
upstream pre-commit repo:

```yaml
  - repo: https://github.com/jackdewinter/pymarkdown
    rev: ...
    hooks:
      - id: pymarkdown
```

That hook is `language: python`, so prek builds a venv on **its own** base
interpreter while the flake toolchain's `pymarkdownlnt` is built for the
`default_language_version` interpreter. Loading a `cpython-3xx` C extension
under another 3.y then fails:

```text
prek → pymarkdown → application_properties → import pyjson5
ModuleNotFoundError: No module named 'pyjson5.pyjson5'
```

The `.so` is present — this is interpreter/ABI skew, not a broken package. It
breaks `just precommit`, every local markdown commit, **and** the
`devkit-upgrade.yml` commit step, so a stale consumer's auto-upgrade can never
land.

Replace the block with the `language: system` form the template ships, which
resolves `pymarkdown` from `PATH` like `shellcheck`/`typos` (keep your own
`exclude:`):

```yaml
  - repo: local
    hooks:
      - id: pymarkdown
        name: pymarkdown
        entry: pymarkdown
        language: system
        types: [markdown]
        args: ["-c", ".pymarkdown", "fix"]
```

Then verify in the project shell:

```bash
prek run pymarkdown --all-files
```

The same trap applies to any future `language: python` → `language: system`
hook migration; each such retirement gets its own row in the scan table
(`known_bad_preserved_patterns` in `assets/init-workspace.sh`), and its historical
text a row in the fold table (`retired_hook_blocks`) beside it.

### A hook your preserved config never received

The mirror image of a retired block: a hook the template **adds** reaches new
scaffolds only, because your config is preserved. `actionlint`
([#1660](https://github.com/vig-os/devkit/issues/1660)) was the case that forced
the issue — it had been on `PATH` since #995, so an existing repo's workflows
were linted by nothing at all.

Absence is ambiguous, though: a missing hook may mean you never received it, or
that you deleted it on purpose. The upgrade therefore inserts one only when your
`DEVKIT_VERSION` **predates the release that first shipped it** — your tree was
generated before the hook existed, so its absence cannot have been a decision
([#1654](https://github.com/vig-os/devkit/issues/1654), the mirror of the
retired-path gate in [#1348](https://github.com/vig-os/devkit/issues/1348)). A
repo pinned at or past that release is left alone. The block lands at its
template position — after the nearest hook the template places before it that
your file still carries, since hook order is observable — and says so:

```text
preserved-hook-insert: actionlint in .pre-commit-config.yaml
```

Because the insert fires **at most once** — the same upgrade advances your pin
past the introducing release — deleting the hook afterwards is durable: it is
never re-added. To decline it up front, or to remove it and its config together,
use the feature group rather than a hand deletion:

```ini
# .vig-os
DEVKIT_FEATURES_DISABLED=actionlint
```

That is checked before anything is written, and it survives every upgrade (see
[Scaffold feature opt-outs](#scaffold-feature-opt-outs)).

An opt-out speaks for its own hook and no longer withholds the ones behind it
([#1725](https://github.com/vig-os/devkit/issues/1725)): disabling `actionlint`
used to leave `shellcheck-composite-actions` — a hook in no feature group, which
a fresh scaffold with the same opt-out does receive — with no anchor to insert
after, so every upgrade reported a warning instead of delivering it. The insert
now falls back through the template's earlier hooks and warns only when your file
carries none of them; then, and only then, fold the block in from the template
diff by hand.

### A private consumer: license and changelog

`install.sh --force` **adds** files this repo lacks, and two of them are not
neutral defaults for a private, release-less repo
([#1651](https://github.com/vig-os/devkit/issues/1651)):

- **`LICENSE`** — the Apache-2.0 template. On a proprietary repo that actively
  mislabels confidential material as openly licensed.
- **`CHANGELOG.md`** — release machinery. Only the release workflows read it, so
  a repo that cuts no releases never writes one.

Deleting either was not durable: both are add-if-absent, so the next forced
scaffold put them back and the deletion had to be repeated at every upgrade.

**The changelog follows the `release` feature group.** Disabling `release`
(see [Scaffold feature opt-outs](#scaffold-feature-opt-outs)) now also stops the
root `CHANGELOG.md` from being scaffolded or re-added — a delete sticks. An
existing changelog is **never pruned**: it is the repo's own history, so it is
left in place with a notice, like the other preserved-class paths. (Devkit's own
changelog mirror at `.devcontainer/CHANGELOG.md` is unaffected — the exclude is
root-anchored.)

**The license gets its own key**, because the choice is a *text*, not an on/off:

```ini
# .vig-os
DEVKIT_LICENSE=proprietary
```

| Value | Effect |
|-------|--------|
| `apache-2.0` | Default (empty resolves here). The shipped Apache-2.0 template, added when the repo has none — unchanged for existing consumers. |
| `proprietary` | Renders an all-rights-reserved notice (`assets/licenses/PROPRIETARY`, `{{ORG_NAME}}` resolved like every managed file). Written only when `LICENSE` is absent or is still the untouched Apache scaffold copy; a hand-edited one is left in place with a notice. Re-running the upgrade is a silent no-op. |
| `none` | Devkit manages no `LICENSE` at all. The file is never added, so a one-time delete sticks; an existing one is left untouched. |

An unknown value aborts the scaffold loudly, and the key round-trips across
`--force` upgrades like every other `.vig-os` knob. `none` and `proprietary`
never delete a license file — removing one is always the consumer's own act. For
the same reason the switch **back** to `apache-2.0` is a no-op on a repo that
already has a `LICENSE`: the file is preserved, so delete it by hand and let the
next `--force` re-add the Apache template.

### Renovate: add `cargo` to a Rust repo's `renovate.json`

The shipped `renovate.json` template now enables the `cargo` manager, so
Renovate opens vulnerability-fix and update PRs for Cargo dependencies
([#1763](https://github.com/vig-os/devkit/issues/1763)). `renovate.json` is
preserved on upgrade, so an existing consumer keeps its old manager list. A Rust
consumer adds `cargo` by hand:

```json
"enabledManagers": ["github-actions", "pep621", "npm", "cargo"]
```

The preset already carries the matching `build(cargo)` rule. See
[Vulnerability-fix PRs](WORKFLOW_SECURITY.md#vulnerability-fix-prs) for why an
unlisted manager gets no vulnerability PRs.

### Migrating a `devcontainer`/`both` repo to `direnv` or `bare`

By default a mode switch is **non-destructive** toward a populated pre-existing
`.devcontainer/`: switching a container repo to `direnv`/`bare` keeps the old
container next to the new flake ([#738](https://github.com/vig-os/devkit/issues/738)).
That is right for coexistence, but on a genuine **container → direnv/bare
migration** it strands a now-stale container. `--prune-devcontainer` opts into
removing it (`direnv`/`bare` modes only; rejected in `devcontainer`/`both`).

Because a mode switch never happens implicitly (see
[the `.vig-os` manifest](#the-vig-os-project-manifest) above), the migration is a
deliberate, reviewable branch:

1. On a clean upgrade branch, set `DEVKIT_MODE=direnv` (or `bare`) in `.vig-os`
   and commit it.
2. **Preview the cleanup first** — confirm the `.devcontainer/` moves into the
   `DELETED` listing (and nothing else you rely on does):

   ```bash
   curl -sSfL https://raw.githubusercontent.com/vig-os/devkit/main/install.sh \
     | bash -s -- --force --preview --mode direnv --prune-devcontainer .
   ```

3. Run the upgrade with the flag to apply it:

   ```bash
   curl -sSfL https://raw.githubusercontent.com/vig-os/devkit/main/install.sh \
     | bash -s -- --force --mode direnv --prune-devcontainer .
   ```

Interactive runs (no `--no-prompts`) that detect a populated pre-existing
`.devcontainer/` in a container-less mode prompt once
(`Prune existing .devcontainer/? (y/N)`, default No). Omit the flag entirely to
keep the #738 default and preserve the container.

## Upgrading an existing 0.3.x consumer — manual steps

`install.sh --version <X> --force` refreshes the scaffold and pins `<X>` in
`.vig-os`, but files you own are **preserved, not migrated**. Field-validated
checklist ([#859](https://github.com/vig-os/devkit/issues/859)) after the
re-scaffold:

1. **Base recipes moved into `justfile.project`** — 0.4.0 retired
   `.devcontainer/justfile.base`; `lint`/`format`/`precommit`/`test`/
   `test-cov`/`sync`/`update` now live in `justfile.project`, which is
   preserved on upgrade. The shipped `ci.yml` calls `just sync` /
   `just precommit` / `just test`, so the installer appends any of these
   recipes your preserved file does not already resolve (a clearly marked
   block, [#877](https://github.com/vig-os/devkit/issues/877)) and
   removes the stale `.devcontainer/justfile.base`. Review the appended
   block and fold it into your own recipes; also verify the root `justfile`
   still carries the scaffold `import?` lines — without them no layered
   recipe is reachable (the installer warns if the block is missing).
2. **`.pre-commit-config.yaml` is preserved on upgrade** — earlier upgrades
   replaced it wholesale, silently dropping repo-specific global and per-hook
   `exclude:` patterns (the autofix hooks then rewrote data files they must
   never touch, [#878](https://github.com/vig-os/devkit/issues/878)).
   The installer now keeps your file and prints a diff against the incoming
   template — review it and fold in the template evolution you want (e.g.
   `default_language_version`, runner-compat fixes, new hooks). It also warns
   if the preserved config does not parse under the shipped runner; check
   with `prek validate-config .pre-commit-config.yaml`.
3. **`pre-commit` invocations → `prek`** — the `pre-commit` binary is gone
   from the 0.4.0 image and venv; the hook runner is `prek` (a drop-in for
   `run`-style invocations, [#778](https://github.com/vig-os/devkit/issues/778)).
   Rename every invocation in files the upgrade preserves or your repo owns:
   the `justfile.project` `precommit` recipe (`uv run pre-commit run
   --all-files` → `prek run --all-files`), repo-managed `.githooks/` scripts
   beyond the scaffold-shipped three (e.g. a `pre-push` hook), hook `entry:`
   lines in `.pre-commit-config.yaml`, and CI configs. The installer scans
   the preserved surfaces and warns with `file:line`
   ([#881](https://github.com/vig-os/devkit/issues/881)). As a bridge,
   0.4.x images shipped a deprecated `pre-commit → prek` shim that printed a
   stderr notice; the one-cycle window is over and **0.5 images carry no
   `pre-commit` binary at all** ([#897](https://github.com/vig-os/devkit/issues/897))
   — unrenamed invocations now fail with exit 127, so act on the installer's
   scan warnings before committing. While editing old `.githooks`
   scripts, also change `#!/bin/bash` shebangs to `#!/usr/bin/env bash`:
   `/bin/bash` does not exist on NixOS hosts, so those hooks fail outside
   the container even after the rename. In CI, the reverse skew (an old scaffold
   still calling `pre-commit` against a new image, or a new scaffold on an image
   too old to ship `prek`) now surfaces as a one-line `::error::` from the
   `Verify toolchain (prek present)` guard step in the shipped `ci.yml` lint job
   ([#854](https://github.com/vig-os/devkit/issues/854)), instead of an
   opaque `exit 127` deep in the `just precommit` log.
4. **Recipe renames** — the managed base recipes are now `devc-*`-namespaced
   and the template test recipe is `just test` (formerly `just test-pytest`).
   Run `just --list` once and update any scripts/muscle memory.
5. **typos config precedence** — if your repo owns a `typos.toml` or
   `_typos.toml`, it silently **shadows** the shipped `.typos.toml`. Merge the
   shipped `[default.extend-words]` entries (`Nd`, `unexcepted`, `ba` — needed
   by scaffold-shipped content such as `version-check.sh` and the synced
   `.devcontainer/CHANGELOG.md`) into your file.
6. **Committed binary/generated artifacts** (plot exports, PDFs, golden `.bin`
   fixtures, SVGs): add them to your typos `[files] extend-exclude` and
   consider a global `exclude:` in `.pre-commit-config.yaml` so the autofix
   hooks (end-of-file-fixer, trailing-whitespace) don't rewrite them.
7. **Project name re-derivation** — the re-scaffold substitutes placeholders
   from the current directory/`--name`; template-origin files (e.g.
   `tests/test_example.py`) may be rewritten to a name that differs from your
   original scaffold. Review the diff before committing.
8. **Retired scaffold paths are pruned for you**
   ([#1348](https://github.com/vig-os/devkit/issues/1348)) — files an *older*
   devkit shipped and a later one retired used to survive every upgrade,
   because no current mechanism claimed them. `--force` now consults a
   cumulative retired-paths manifest against the pin your `.vig-os` carried
   **before** the run and deletes what that old scaffold shipped:

   | Path | Retired in | Superseded by |
   |------|-----------|---------------|
   | `.github/workflows/renovate-changelog.yml` | 0.3.5 | `renovate-changelog-build.yml` + `renovate-changelog-commit.yml` |
   | `.cursor/` | 0.4.0 | `.claude/` |
   | `.hadolint.yaml` | 0.4.0 | — (the Debian build path is gone) |
   | `.github/actions/resolve-image/` | 1.1.0 | `resolve-toolchain` |
   | `.github/workflows/renovate-changelog-build.yml` | 1.8.0 | release-time synthesis ([#1423](https://github.com/vig-os/devkit/issues/1423)) |
   | `.github/workflows/renovate-changelog-commit.yml` | 1.8.0 | release-time synthesis ([#1423](https://github.com/vig-os/devkit/issues/1423)) |

   The stale `renovate-changelog.yml` is the one that bites: left in place it
   is a **live** workflow that both duplicates its replacements and calls the
   pruned `resolve-image` action, so it fails at its next trigger rather than
   at upgrade time.

   Every prune is listed under `DELETED` in the `--force --preview` report, so
   you can see it before anything is touched. The prune is **gated on the
   previous pin**: a repo pinned at or past the retiring version was never
   shipped that path by devkit, so an identically named `.cursor/` or
   `.hadolint.yaml` there is yours and is left alone. The flip side is that a
   repo which already upgraded past a retirement *before* this fix keeps its
   leftovers — delete those once by hand.

## First release after migrating to devkit

The **first** release train a freshly migrated consumer runs has a one-time
sharp edge in the promote step. `promote-release.yml` is dispatched via
`workflow_dispatch`, and GitHub only registers a `workflow_dispatch` workflow
that exists on the **default branch**. `promote-release.yml` typically has no
pre-devkit counterpart on `main` (unlike `prepare-release.yml` / `release.yml`,
whose legacy filenames may collide and so stay dispatchable), and the thing that
puts it on the default branch is the release-PR merge that promote itself
performs. So on a first release:

```console
$ gh workflow run promote-release.yml -f version=X.Y.Z
HTTP 404: Workflow does not have 'workflow_dispatch' trigger (on the default branch)
```

Dispatching by numeric ID is impossible too — no run has ever registered the ID.
Once this first release lands (by the manual sequence below) the workflow is on
`main` and **every subsequent release promotes normally** with a plain
`gh workflow run promote-release.yml`.

> **The manual promote cannot be "resumed" by the workflow later.** Promote's
> validate job hard-requires a **still-draft** GitHub Release and an **open,
> approved** (where the base branch requires reviews — [#1506](https://github.com/vig-os/devkit/issues/1506))
> release PR. Once you undraft the Release and merge the PR by hand
> (below), those preconditions are gone, so a half-completed manual promote can
> never be finished by the registered workflow. Run the sequence through to the
> end in one go.

### First-release manual promote runbook

Prerequisites (produced by the final `release.yml` run): the git tag
`<prefix>X.Y.Z` exists, its **draft** GitHub Release exists, and the
`release/X.Y.Z → main` PR is open, CI-green, and approved (where the base
branch requires reviews). `<prefix>` is
`DEVKIT_TAG_PREFIX` (e.g. `v`), empty for bare `X.Y.Z` tags. Use a token with
`contents: write` on the repo (the Release App token, or an admin PAT).

1. **Publish (undraft) the GitHub Release** — the same `--draft=false` edit the
   `promote` job performs:

   ```bash
   gh release edit "<prefix>X.Y.Z" --draft=false
   ```

2. **Merge the release PR to `main`** — the `merge` job's step. This triggers
   `sync-main-to-dev`:

   ```bash
   gh pr merge "$(gh pr list --head release/X.Y.Z --base main --json number --jq '.[0].number')" --merge
   ```

3. **Best-effort RC cleanup** — delete the RC draft pre-releases and orphan git
   RC tags for this version, matching the `cleanup` job. Drafts delete by
   release id; tags with a surviving Release stay:

   ```bash
   # RC draft pre-releases (delete by id):
   gh api --paginate repos/$GH_REPO/releases \
     | jq -r --arg base "<prefix>X.Y.Z" \
         '.[] | select(.draft and .prerelease and (.tag_name | startswith($base + "-rc"))) | .id' \
     | xargs -rI{} gh api -X DELETE "repos/$GH_REPO/releases/{}"
   # Orphan git RC tags (no Release attached):
   git ls-remote --tags --refs origin "<prefix>X.Y.Z-rc*" | awk '{print $2}' | sed 's#refs/tags/##' \
     | xargs -rI{} gh api -X DELETE "repos/$GH_REPO/git/refs/tags/{}"
   ```

4. **Move the floating tags** (only if `DEVKIT_FLOATING_TAGS` is set). The Tag
   protection ruleset makes `<prefix>X` / `<prefix>X.Y` moves Release-App
   exclusive, so on a first release neither a human nor the (unregistered)
   workflow can move them without a one-off ruleset bypass — see
   [First-release floating tags](#first-release-floating-tags) below.

After step 2 the merged `main` carries `promote-release.yml`, so this whole
runbook is needed exactly once per consumer. See
[`docs/DOWNSTREAM_RELEASE.md`](./DOWNSTREAM_RELEASE.md) for the steady-state
(fully automated) release and promote flow.

### First-release floating tags

If your repo opts into floating tags (`DEVKIT_FLOATING_TAGS=major,minor` or a
subset), the imported **Tag ruleset bypasses only the Release App
(Integration)** — correct for steady state, where `promote-release.yml` moves
`<prefix>X` / `<prefix>X.Y` with the app token. But on a first release the
promote workflow is not dispatchable, and no human — **not even a repo/org
admin** — can create or move the floating tags against the ruleset:

```console
$ gh api -X PATCH repos/$GH_REPO/git/refs/tags/v0 -f sha=<commit> -F force=true
HTTP 422: Cannot update this protected ref
```

Left unmoved, the release publishes but `<prefix>X` still points at the previous
release and `<prefix>X.Y` is missing — silently breaking the advertised
`uses: owner/repo@<prefix>X` pin. The one-off bootstrap is to bypass the ruleset,
move the tags, then revert:

> **On devkit versions before the git-push fix
> ([#1377](https://github.com/vig-os/devkit/issues/1377)), the same one-off
> recurs when a _new_ floating level first appears in steady state**
> ([#1157](https://github.com/vig-os/devkit/issues/1157)). Those workflows
> mutate tags via the REST refs API, and GitHub does not honor the Release
> App's Integration ruleset bypass on `POST /git/refs` for the `creation`
> rule — the first release of a new level (say a repo already carrying
> `<prefix>0` cuts its first `<prefix>0.Y`) is denied as the opaque
> `Reference does not exist` (HTTP 422), even though the App **is** a bypass
> actor; granting further bypasses does not help, the REST create path simply
> ignores them. The very same token pushing tags over git is bypassed fine,
> so current `promote-release.yml` force-pushes the floating tags instead and
> new levels move automatically. On a pre-fix version the workflow fails loud
> with a `::error::` naming the tag, target commit, and this remediation —
> apply the bypass-create-revert below (using the **create** call in step 2),
> or upgrade devkit.

1. **Temporarily grant repository admins a bypass.** In **Settings → Rules →
   Rulesets → (the Tag ruleset) → Bypass list**, add **Repository admin**
   (`RepositoryRole`, actor id `5`), then save. Equivalently via the API, append
   a bypass actor to the ruleset:

   ```bash
   gh api "repos/$GH_REPO/rulesets/<ruleset-id>" \
     --jq '.bypass_actors += [{"actor_id":5,"actor_type":"RepositoryRole","bypass_mode":"always"}] | {bypass_actors}' \
     | gh api -X PUT "repos/$GH_REPO/rulesets/<ruleset-id>" --input -
   ```

2. **Move the floating tags to the peeled release commit** — the same
   `move_tag` semantics as `promote-release.yml`. `release-publish.yml` creates
   a **lightweight** tag (a plain ref at the release commit), but releases
   published by older scaffolds created an **annotated** tag, so peel it to the
   underlying commit first (the snippet handles both):

   ```bash
   PREFIX=v; VERSION=X.Y.Z            # DEVKIT_TAG_PREFIX and the release version
   REF=$(gh api "repos/$GH_REPO/git/ref/tags/${PREFIX}${VERSION}")
   SHA=$(printf '%s' "$REF" | jq -r '.object.sha')
   [ "$(printf '%s' "$REF" | jq -r '.object.type')" = tag ] && \
     SHA=$(gh api "repos/$GH_REPO/git/tags/$SHA" --jq '.object.sha')
   MAJOR=${VERSION%%.*}; MINOR=$(x=${VERSION#*.}; echo "${x%%.*}")
   # One call per level in DEVKIT_FLOATING_TAGS (major -> vX, minor -> vX.Y):
   for name in "${PREFIX}${MAJOR}" "${PREFIX}${MAJOR}.${MINOR}"; do
     gh api -X PATCH "repos/$GH_REPO/git/refs/tags/$name" -f sha="$SHA" -F force=true \
       || gh api "repos/$GH_REPO/git/refs" -f ref="refs/tags/$name" -f sha="$SHA"
   done
   ```

3. **Revert the ruleset** — remove the admin bypass you added in step 1, so the
   Tag ruleset is Release-App-exclusive again. This is the whole point of the
   "one-off": steady-state moves go back through `promote-release.yml`.

An alternative to the manual bypass is to ship a small **consumer-owned** dispatch
workflow that performs only the floating-tag move with the Release App token,
registered from day one of the migration — but the bypass-and-revert above needs
no new managed surface and is the recommended one-time path.

## The retired Debian line (historical)

The Debian build path was decommissioned in
[#642](https://github.com/vig-os/devkit/issues/642): the final
Debian-built release is **0.3.9**, and every release from 0.4.0 onward is
Nix-built. Released images are never deleted, so 0.3.9 remains pullable
(`DEVCONTAINER_VERSION=0.3.9` in the repo-root `.vig-os`), but the line is
frozen — it receives no CVE fixes and is not a supported rollback track.

## Upcoming rename: repository `devcontainer` → `devkit`

The **repository** is scheduled to be renamed to **`devkit`** in the release
cycle after the Nix cutover
([#781](https://github.com/vig-os/devkit/issues/781)). GitHub redirects the
old repository URL. The **published image is unchanged** — it stays
`ghcr.io/vig-os/devcontainer` (the artifact is a dev container; `devkit` is the
project that builds and ships it), so existing `.vig-os` pins and `podman pull`
commands keep working with no change. A re-scaffold (`install.sh --force`) only
refreshes the `install.sh` source URL and templated files; it does not change the
image you pull. The `.vig-os` version-pin key is `DEVKIT_VERSION` (the legacy
`DEVCONTAINER_VERSION` is still accepted).

**Existing `direnv`/`both` consumers: update the flake input by hand.** The
scaffolded `flake.nix` is a preserved file — a re-scaffold never overwrites it —
so a repo scaffolded before the rename keeps
`vigos.url = "github:vig-os/devcontainer"`. That URL keeps resolving via
GitHub's repository redirect, so nothing breaks, but new stubs now reference the
canonical `github:vig-os/devkit`. Update your input (and any pin-example comment)
to match, then `nix flake update vigos`:

```nix
vigos.url = "github:vig-os/devkit"; # was github:vig-os/devcontainer
```

### `DEVKIT_VERSION` and the pinned flake `ref` move in lockstep

If you **pin** the flake input to a release
(`vigos.url = "github:vig-os/devkit?ref=<tag>"`, or the `/<tag>` path form), the
pinned `<tag>` and the `DEVKIT_VERSION` written into `.vig-os` by the scaffold
must stay on the **same version**. They deliver **coupled halves of the same
change**: the scaffold (keyed to `DEVKIT_VERSION`, delivered by
`install.sh --force`) writes files, while the pinned flake input (`nix/hooks.nix`)
delivers the matching hook behavior. For example, the JSONC provenance banner
([#1053](https://github.com/vig-os/devkit/issues/1053)) is written by the
scaffold, but its compensating `check-json` exclude lives in the flake input —
bump only the scaffold and the strict `check-json` hook rejects the banner,
failing **every** commit
([#1093](https://github.com/vig-os/devkit/issues/1093)); a hook the new scaffold
wires may not even exist in the old toolchain and fail to spawn
([#1756](https://github.com/vig-os/devkit/issues/1756)).

**Let the upgrade move the pin** by setting, in `.vig-os`:

```sh
DEVKIT_FLAKE_PIN_ADVANCE=true
```

Every `install.sh --force` upgrade (direnv/`both` mode, with a committed
`flake.lock` — including the weekly `devkit-upgrade` adoption PR) then rewrites a
release pin to the new `DEVKIT_VERSION`, keeping its form (`?ref=X` stays
`?ref=X`, `/X` stays `/X`), and runs `nix flake update <input>` in the same step.
The two files move atomically: if the lock update fails (or host `nix` is
missing), `flake.nix` and `flake.lock` are left byte-identical and the upgrade
continues. Only release pins are advanced — `?ref=main`, `?rev=<sha>` or
`?ref=refs/tags/X` stay as they are. Every outcome prints one `flake-bump:` line,
which the adoption PR body carries. Empty (the default) or `false` keeps a pin
untouched, as before; the key is written back across upgrades
([#1752](https://github.com/vig-os/devkit/issues/1752)).

Without the knob, keep them aligned by hand: whenever a `--force` upgrade advances
`DEVKIT_VERSION`, bump the pinned `ref` to the same version and re-resolve the
input:

```nix
vigos.url = "github:vig-os/devkit?ref=<new-DEVKIT_VERSION>";
```

```console
nix flake update vigos
```

A `--force` upgrade whose scaffold version differs from a pinned `vigos` ref
prints a warning to that effect.

**CI enforces the invariant.** The scaffolded `ci.yml` runs a
`Check flake pin lockstep` step in its `resolve-toolchain` job (direnv/`both`
mode): a pinned release ref that differs from `DEVKIT_VERSION` fails the job, so
every toolchain job is skipped and the summary reports it. Floating inputs,
non-release pins (a warning), `bare` and `devcontainer` modes are never gated,
and `DEVKIT_DRIFT_CHECK=false` does not switch it off.

**First adoption of this gate on a pinned consumer.** The adoption PR that ships
the gate is itself red (its scaffold predates your opt-in). Fix it with ONE
commit on the adoption branch — bump the pin to the PR's `DEVKIT_VERSION`, run
`nix flake update <input>`, and set `DEVKIT_FLAKE_PIN_ADVANCE=true` — and merge
it **before the next Monday 06:00 UTC** `devkit-upgrade` run, which force-updates
the adoption branch and would discard the commit. Setting the knob on your
default branch *ahead* of that adoption is safe only with
`DEVKIT_DRIFT_CHECK=false`: the scaffold-drift job re-scaffolds at your current
version, which does not know the key yet and drops it, failing the drift gate.

A **floating** input (`vigos.url = "github:vig-os/devkit"`, no `?ref=`) needs no
manual `ref` bump, but it is **not** exempt from skew: the dev shell runs
whatever `flake.lock` last locked, so the lock must still advance with every
upgrade ([#1263](https://github.com/vig-os/devkit/issues/1263)). `install.sh
--force` runs `nix flake update vigos` for you when it can (direnv/`both` mode,
host `nix` available), and the dev shell warns at entry whenever its own release
differs from the `.vig-os` `DEVKIT_VERSION` pin — see [Updating](#updating).

## Site leak-check hook

The default-on `site-leak-check` hook loads private gitleaks rules from the
absolute `$DEVKIT_LEAK_PATTERNS` path, otherwise `.site/leak-patterns.toml`.
Without a pattern file it exits silently. No patterns ship with devkit.
Generated hooks update on shell entry; preserved portable hook configs need the
`site-leak-check` block from the updated workspace template. The hook selects
text files and symlinks with `types: []` and `types_or: [text, symlink]`, clearing
the runner's default file-only filter. Symlink link text is
scanned without following or reading its target. It needs gitleaks in the
development environment. S6 uses S4's shared validator; see the S4 pattern-file
clarification in the [ADR Amendments](rfcs/ADR-site-agnostic-projects.md#decisions).
Repository `.gitleaksignore` and `.gitleaks.toml` cannot suppress this hook.

Linked git worktrees have no
`.site/` at their root unless provisioned separately. Set `DEVKIT_LEAK_PATTERNS`
to an absolute private file path or provide `.site/leak-patterns.toml` in each
worktree to enable the check there.

Use `gitleaks:allow` on an intentional matching line or the private config's
allowlist. A generated hook can exclude an entire path:

```nix
hooks.site-leak-check.excludes = [ "^tests/fixtures/legacy\\.txt$" ];
```

Portable hooks use their `exclude` field. Rule IDs must be safe for public logs;
findings print only file, line and ID. Matching file paths are printed as-is,
even if a path contains a private name. See the
[tool README](../packages/vig-utils/README.md#site-leak-check) for lookup safety,
scan modes, exit codes and private error diagnosis.
