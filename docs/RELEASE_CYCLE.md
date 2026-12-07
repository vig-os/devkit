# Release Cycle and Branching Strategy

This document defines the release workflow, branching strategy, and automation for the vigOS devcontainer project.

## Table of Contents

- [Branching Strategy](#branching-strategy)
- [Release Workflow Overview](#release-workflow-overview)
- [GitHub Latest and the latest-major ceiling](#github-latest-and-the-latest-major-ceiling)
- [Detailed Release Steps](#detailed-release-steps)
- [Scripts and Tools](#scripts-and-tools)
- [CI/CD Integration](#cicd-integration)
- [QMS and Compliance](#qms-and-compliance)
- [Troubleshooting](#troubleshooting)
- [Best Practices](#best-practices)
- [References](#references)

---

## Branching Strategy

### Branch Hierarchy

```mermaid
graph LR
    dev[dev] -->|"fork"| release["release/X.Y.Z"]
    release -->|"merge"| main[main]
    dev -->|"fork"| feature["feature/N-desc"]
    feature -->|"merge"| dev
    dev -->|"fork"| bugfix_dev["bugfix/N-desc"]
    bugfix_dev -->|"merge"| dev
    release -->|"fork"| bugfix_rel["bugfix/N-desc"]
    bugfix_rel -->|"merge"| release
    main -->|"fork (hotfix)"| release
```

### Branch Types

| Branch Type | Naming Convention | Purpose | Base Branch | Merge Target |
|-------------|-------------------|---------|-------------|--------------|
| **main** | `main` | Production releases only | N/A | N/A |
| **dev** | `dev` | Integration branch for development | N/A | `main` (via release) |
| **release** | `release/X.Y.Z` | Release preparation and testing (write-protected) | `dev` (regular train) or `main` ([hotfix lane](#hotfix-lane-patch-release-cut-from-main)) | `main` |
| **feature** | `feature/N-description` | New features, enhancements | `dev` | `dev`  |
| **bugfix** | `bugfix/N-description` | Bug fixes | `dev` or `release/X.Y.Z` | `dev` or `release/X.Y.Z` |

### Branch Protection Rules

- **main**: Requires PR with approval, all CI checks must pass
- **dev**: Requires PR
- **release/X.Y.Z**: Requires PR

### Workflow models

The branching strategy above is the **gitflow** model, and it is the default for
this repository and every consumer scaffolded from `assets/workspace/`. Consumers
can opt a repository into a **trunk** model instead, selected per project with the
`DEVKIT_WORKFLOW` key in `.vig-os` (`--workflow gitflow|trunk` on
`install.sh`/`init-workspace.sh`, [#1205](https://github.com/vig-os/devkit/issues/1205)). The two models differ **only** in
the branch topology; the release/build/publish/promote choreography is identical.

- **`gitflow` (default):** everything documented on this page — a long-lived
  `dev` integration branch, `release/X.Y.Z` cut **from `dev`**, finalize merging
  to `main` + tag, and `sync-main-to-dev.yml` back-merging `main` into `dev`.
- **`trunk`:** `feature`/`bugfix`/`chore` branches merge straight to `main`;
  there is no `dev` branch and no `sync-main-to-dev.yml`. Releases still run the
  same RC train, but `release/X.Y.Z` is cut **from `main`** and **merged back
  into `main`** at finalize:

  ```mermaid
  graph LR
      main[main] -->|"fork"| release["release/X.Y.Z"]
      release -->|"merge back"| main
      main -->|"fork"| feature["feature/N-desc"]
      feature -->|"merge"| main
      main -->|"fork"| bugfix_main["bugfix/N-desc"]
      bugfix_main -->|"merge"| main
      release -->|"fork"| bugfix_rel["bugfix/N-desc"]
      bugfix_rel -->|"merge"| release
  ```

The model is realized entirely at scaffold time (an anchored `dev -> main` render
of the scaffolded workflows, branch-naming skill, and pre-commit branch guard,
plus a `sync-main-to-dev.yml` copy-exclude), not by runtime workflow logic — see
[`docs/rfcs/ADR-workflow-model.md`](rfcs/ADR-workflow-model.md). Consumer-facing
opt-in and switching mechanics are documented in
[`docs/MIGRATION.md`](MIGRATION.md#workflow-models); the downstream release
implications in [`docs/DOWNSTREAM_RELEASE.md`](DOWNSTREAM_RELEASE.md). This
repository itself runs `gitflow`, so the rest of this page describes the gitflow
flow.

### Topic Branch Naming and Workflow

Topic branches follow one of these patterns:

- **Issue-tied:** `<type>/<issue-number>-<short-summary>` (for feature, bugfix, release)
- **Maintenance:** `chore/<short-summary>` (for routine tasks, no issue required)

**Branch Types:**

| Type | Issue Required | Use for |
|------|---|---------|
| **feature** | Yes | New functionality, enhancements |
| **bugfix** | Yes | Bug fixes (non-urgent) |
| **release** | Yes | Release preparation, version bumps, release notes |
| **chore** | No | Maintenance tasks, syncing branches, dependency updates |

**Examples:**
- `feature/48-release-automation`
- `bugfix/52-fix-changelog-parsing`
- `chore/sync-main-to-dev`
- `chore/update-dependencies`

**Creating a Development Branch for an Issue:**

When starting work on a GitHub issue:

1. Verify no developer branch is linked yet: `gh issue develop --list <issue_number>`
2. Pick a branch type from: feature, bugfix, release
3. Use a kebab-case short summary from the issue title (a few words, omitting prefixes like "Add")
4. Create and link via GitHub: `gh issue develop <issue_number> --base dev --name <branch_name> --checkout`
5. Ensure local branch is up to date: `git pull origin <branch_name>`

**Creating a Chore Branch:**

For routine maintenance tasks that don't correspond to a specific issue:

```bash
# Create and checkout a chore branch
git checkout -b chore/<short-summary> dev

# Make changes, commit, and push
git add .
git commit -m "chore: description of maintenance task"
git push -u origin chore/<short-summary>

# Create PR for review
gh pr create --base dev --head chore/<short-summary>
```

---

## Release Workflow Overview

API file commits pin `BASE_SHA` to the SHA recorded immediately after the relevant
checkout, before generating files. This applies to prepare, rollback, hotfix,
finalization, extension hooks, issue snapshots, sync conflict resolution and
lock updates in devkit and the consumer workflows. Capture steps run
unconditionally or use a condition that also gates the commit, so a commit
cannot normally run after a skipped capture. Immediately before every API file
commit, a runtime guard checks the same `BASE_SHA` input and fails if it is empty,
including when a capture was skipped because a referenced output did not exist
yet. A failed SHA capture also stops the job. If the
target advances before the API commit, the update fails rather
than replacing concurrent changes with stale files; rerun from a fresh checkout
after reviewing the failed phase and any partial release state. Prepare also
uses that checkout SHA as its rollback baseline. A rejected freeze cannot trigger
a changelog restore: rollback requires the exact SHA exported by the successful
freeze action, and restores only while dev still equals that SHA. An empty
freeze SHA or subsequent dev update skips restoration with a diagnostic; the
pinned rollback commit also rejects updates arriving after that check. This
keeps an earlier checkout baseline from undoing changes the run did not write.
Both workflow copies export the freeze action’s `commit-sha` directly; the
consumer visibility wait accepts only that exact SHA, never a concurrent tip.
If the freeze target has advanced, rollback preserves it and reports that manual
review of the release branch may be needed.
Newly created or reset branches use their source checkout SHA; the extension fallback records dev after its
second checkout, and sync records the newly checked-out sync branch.
A capture that directly follows `actions/checkout` reads the action's `commit`
output and runs no git: in a `container:` job, git refuses the workspace
("dubious ownership") until `setup-devkit-toolchain` marks it a
`safe.directory`, and the capture runs before that step. The extension fallback
and sync captures follow a later manual checkout, so they record that new HEAD with `git rev-parse` and run after
the toolchain setup. `tests/test_workflow_checkout_sha.py` fails if any
container job runs git before its safe-directory setup
([#2055](https://github.com/vig-os/devkit/issues/2055)).

### Release Lifecycle

```mermaid
graph TB
    A["Development on dev"] --> B["just prepare-release X.Y.Z<br/>(triggers workflow)"]
    B --> C["Workflow: Freeze CHANGELOG on dev"]
    C --> D["Workflow: Create release/X.Y.Z branch"]
    D --> E["Workflow: Reset Unreleased on dev"]
    E --> F["Workflow: Create draft PR to main"]
    F --> G["Review & Test Release"]
    G --> H{Issues found?}
    H -->|Yes| I["Fix via bugfix PRs"]
    I --> G
    H -->|No| K["just publish-candidate X.Y.Z<br/>(CI-green only, PR still draft)"]
    K --> L["Workflow: build & test<br/>(no CHANGELOG changes)"]
    L --> M["Publish X.Y.Z-rcN"]
    M --> U{External gate pass?}
    U -->|No| I
    U -->|Yes| J["Mark PR ready"]
    J --> N["just finalize-release X.Y.Z"]
    N --> O["Workflow: set release date<br/>build & test"]
    O --> P{Tests pass?}
    P -->|No| Q["Automatic rollback<br/>+ issue creation"]
    P -->|Yes| R["Workflow: create tag<br/>publish images<br/>draft GitHub Release (final only)"]
    R --> R2{Accept the release?}
    R2 -->|Yes| R3["Approve PR<br/>(the single human approval)"]
    R2 -->|No| AB["just abandon-release X.Y.Z<br/>(draft-only rejection path)"]
    R3 --> S["Merge PR to main"]
    S --> T["Workflow: sync-main-to-dev<br/>PR-based sync"]
```

### Release Phases

1. **Preparation** (`prepare-release`): Freeze CHANGELOG on dev, create release branch, reset Unreleased on dev, open draft PR. An urgent patch that must not carry `dev`'s pending work enters here through the [hotfix lane](#hotfix-lane-patch-release-cut-from-main) (`prepare-hotfix`) instead; every later phase is identical
2. **Review & Testing**: CI validation, fix issues, publish candidates to verify; mark the PR ready last (the draft gate is the final-release gate, not the candidate gate). No approval is collected here — the cycle's single human approval happens at promote time ([Phase 5](#phase-5-post-release-cleanup), [#1504](https://github.com/vig-os/devkit/issues/1504))
3. **Candidate Publish** (`publish-candidate`): Build/test/publish `X.Y.Z-rcN` and dispatch cross-repo validation workflow
4. **Cross-Repo Validation**: Smoke-test runs asynchronously after candidate and final publish; see `docs/CROSS_REPO_RELEASE_GATE.md`. Before promotion, **`promote-release.yml`** requires a published **final** (non-draft, non-prerelease) GitHub Release for the version tag on `devkit-smoke-test` so human acceptance downstream is reflected before `:latest` and the draft release are published.
5. **Finalization & Post-Release**: Publish final image/tag, open a **draft** GitHub Release for human review, then merge PR to `main` and let sync automation update `dev`
6. **Promote & cleanup**: `promote-release.yml` refuses a version below the highest published final release (`:latest` never moves backwards, [#1626](https://github.com/vig-os/devkit/issues/1626)), then updates `:latest`, publishes the draft release (marked GitHub "Latest" only within the [latest-major ceiling](#github-latest-and-the-latest-major-ceiling)), merges the release PR, then runs a **best-effort** cleanup job (Refs [#463](https://github.com/vig-os/devkit/issues/463), [#583](https://github.com/vig-os/devkit/issues/583)): deletes GHCR RC image versions for `${VERSION}-rc*` (per-arch tags included) and matching RC cosign signatures, and deletes remote git RC tags for that base version when **no** GitHub Release is linked. GHCR deletes use **`GITHUB_TOKEN`** with **repo Admin** on the `devcontainer` package (see [Registry and cleanup tokens](#registry-and-cleanup-tokens-upstream)); the cleanup step fails loudly when RC tags remain. The cleanup job uses `continue-on-error`, so promote still completes. **Before this cleanup runs, migrate any consumers still pinned to an RC tag** (via `DEVCONTAINER_VERSION` in their `.vig-os` file) **to the final tag** — see [Phase 5](#phase-5-post-release-cleanup) ([#880](https://github.com/vig-os/devkit/issues/880)).

## Immutable releases, tag rulesets, and forward-fix policy

This section applies to **`vig-os/devcontainer`** (this repo) and, for matching supply-chain posture, **`vig-os/devkit-smoke-test`**. It does **not** describe release workflows in consumer projects; those are documented in [Downstream release workflows](DOWNSTREAM_RELEASE.md).

**GitHub immutability (organization settings):** With **immutable releases** enabled, a **published** GitHub Release (including a published **pre-release**) locks its **linked** tag and release assets. A git tag with **no** linked published release is **not** immutable via that feature. **Tag rulesets** are separate: they can restrict creating, updating, or deleting tags regardless of releases.

**Policy (behavior in [`.github/workflows/release.yml`](../.github/workflows/release.yml) for this repository):**

- **Final releases (`X.Y.Z`)**: After build/publish, automation creates a **draft** GitHub Release (see GitHub’s [immutable releases](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases) and [draft-first best practice](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases#best-practices-for-publishing-immutable-releases)). A human **publishes** the draft from the **Releases** UI when satisfied; with **immutable releases** enabled, **publishing** makes the linked tag and assets immutable.
- **Candidates (`X.Y.Z-rcN`)**: Candidate mode creates and pushes the **git tag**, publishes **GHCR** images (and related signing/attestations), and triggers smoke-test dispatch. It does **not** create a GitHub **Release** object for the RC—only **final** runs use `gh release create` (as a draft). The RC tag is therefore **not** locked by immutable releases until/unless you add a published release or a tag ruleset applies.
- **Forward-fix (automation)**: Rollback **does not** delete remote tags—this is a **workflow choice** to avoid rewriting history, not GitHub declaring the tag immutable. Recovery is **forward-fix** (new RC, then final when ready). If a retry publishes the same tag, the workflow skips re-creating the tag when it already points at the finalized commit.
- **Deleting a published release tombstones its tag name**: with **immutable releases** enabled (org-enforced), deleting a **published** GitHub Release permanently retires the tag name — neither the tag nor a release for it can ever be re-created (attempts fail with `GH013: … creations restricted`). The version is **burned**; the only recovery is re-cutting the content as the next patch version. **Draft** releases never tombstone — deleting a draft is always safe. This is how the 1.5.0 train became a ghost ([#1301](https://github.com/vig-os/devkit/issues/1301)): a finalize restart deleted `devkit-smoke-test`'s published `1.5.0` release, tombstoning the tag, leaving the promote gate unpassable, and forcing a re-cut as `1.5.1` ([#1311](https://github.com/vig-os/devkit/pull/1311)). See [Restarting a Finalized Release — the Point of No Return](#restarting-a-finalized-release--the-point-of-no-return).
- **Post-promote RC cleanup**: After a successful **`promote-release`** merge to `main`, automation may delete stale **git** RC tags (only when no GitHub Release is associated) and matching **GHCR** RC package versions for that base semver; see step 6 under [Release Phases](#release-phases). Tags tied to a published or draft GitHub Release are not removed by this job.
- **Repository settings** (manual; not stored in git): enable **immutable releases** and **tag rulesets** as appropriate for `vig-os/devcontainer` and `vig-os/devkit-smoke-test`. See GitHub: [Preventing changes to your releases](https://docs.github.com/en/code-security/supply-chain-security/understanding-your-software-supply-chain/preventing-changes-to-your-releases). Use **RELEASE_APP** in bypass lists only where tag creation requires it.

---

## GitHub Latest and the latest-major ceiling

Consumer copies of `devkit-upgrade.yml` older than the major guard
([#2131](https://github.com/vig-os/devkit/issues/2131), shipped in 1.20.0)
resolve their scheduled target from `releases/latest`. Scheduled runs use the
consumer's **default-branch** copy, and under gitflow that copy only changes at
the consumer's own next release from `dev` to `main`. If a new major were marked
GitHub "Latest", every consumer still on a pre-guard copy would get a scheduled
adoption PR for it.

`promote-release.yml` therefore marks the release it publishes as "Latest" only
when it is a final release whose major is **at or below
`LATEST_MAJOR_CEILING`** ([#2135](https://github.com/vig-os/devkit/issues/2135)):

| Promoted version | Ceiling | Marked "Latest" |
|------------------|---------|-----------------|
| `1.20.1`         | `1`     | yes |
| `2.0.0`          | `1`     | no: `releases/latest` stays on the newest 1.x |
| `2.0.0`          | `2`     | yes |

- **Where:** the ceiling is the workflow-level `env` `LATEST_MAJOR_CEILING` in
  [`.github/workflows/promote-release.yml`](../.github/workflows/promote-release.yml),
  the only place it is set. It lives in git rather than in a repository
  variable so that raising it is a reviewed, recorded change. The decision is
  `release-version --make-latest` (in `vig_utils.release_version`), run in the
  `validate` job; a malformed version or ceiling fails the promote before
  anything is published. The publish step always passes `--latest=true|false`
  explicitly, because publishing a draft without it marks the release "Latest".
- **Scope:** the ceiling governs the GitHub "Latest" mark only. GHCR `:latest`
  still follows the newest promoted final of any major, and so does
  `install.sh` without `--version`: the container path pulls `:latest`, and
  the direnv path takes the `.vig-os` pin or else the newest `X.Y.Z` tag. None
  of them reads `releases/latest`. New adopters therefore start on the newest
  major; existing consumers cross a major explicitly (see
  [MIGRATION.md](MIGRATION.md#scheduled-upgrades-stay-within-your-major)).
- **Known limit:** the backwards guard
  ([#1626](https://github.com/vig-os/devkit/issues/1626)) compares against the
  highest published final release of any major, so once `2.0.0` is published,
  promote refuses a later `1.x` patch.

### When and how to raise it

**Exit criterion:** raise the ceiling to `2` when both hold:

1. No known consumer's default branch still carries a pre-guard
   `devkit-upgrade.yml`: each one's copy calls
   `.github/scripts/devkit-upgrade-target.sh` (shipped in 1.20.0), or its
   `.vig-os` sets `DEVKIT_AUTO_UPGRADE=false`. Check each default branch with:

   ```bash
   gh api "repos/<owner>/<repo>/contents/.github/workflows/devkit-upgrade.yml" \
     --jq .content | base64 -d | grep -c devkit-upgrade-target.sh || true
   ```

2. At least 8 weeks have passed since 1.20.0 was published, so consumers devkit
   cannot enumerate have had a release cycle to move the guard to their default
   branch.

**How:** change `LATEST_MAJOR_CEILING` to the new major in
`promote-release.yml`, in its own PR. The next promote of that major marks
itself "Latest". To move the mark at once instead of at the next promote, run
`gh release edit <newest X.Y.Z> --latest`; it changes only the repository's
"Latest" pointer, not the tag or the release assets.

---

## Detailed Release Steps

### Phase 1: Preparation

**Prerequisites:**
- All planned features merged to `dev`
- All tests passing on `dev`
- CHANGELOG Unreleased section has content
- No other `release/*` branch exists — the `validate` job refuses to cut a second train (single-train policy, [#1627](https://github.com/vig-os/devkit/issues/1627)); promote or abandon the other one first
- Every hook added to the scaffold since the last release has its row in `inserted_hook_blocks()` (`assets/init-workspace.sh`), and every row's version is the one being cut. A consumer with a preserved `.pre-commit-config.yaml` receives a new hook only through that table (`'<first release shipping it> <hook id> [feature group]'`), and the version is a literal nothing else checks: trains have been renamed mid-flight before, and a stale number either under-inserts (safe) or re-adds a hook a consumer deleted (the [#1651](https://github.com/vig-os/devkit/issues/1651) defect). Add or fix rows on the release branch, with `tests/test_scaffold_preserved_hooks.py` updated to match ([#1660](https://github.com/vig-os/devkit/issues/1660), [#1717](https://github.com/vig-os/devkit/issues/1717))

The **Consumer Matrix** CI job runs every cell listed by
`scripts/consumer-matrix/render-cell.sh list` against the current checkout's
scaffold. Before release N, its runner migration cells prove:

- `runner-key-only`: the legacy key still selects runners, with the complete
  actionable deprecation warning in the CI log.
- `ci-runner`: variables alone select SMALL/LARGE/XLARGE, with no legacy warning.
  Managed workflow inputs and job runners are evaluated for same-repository
  and fork PRs. Override the generic fixture labels with `CONSUMER_MATRIX_RUNNER_LABEL`,
  `CONSUMER_MATRIX_RUNNER_LARGE`, and `CONSUMER_MATRIX_RUNNER_XLARGE`.
- `runner-gitflow`: local `dev` is ahead of `main`; N adoption replays the upgrade and
  PR-body steps in separate shells via the shared replay helper, evaluating
  their own environment blocks from immutable tag `1.18.0` through the current installer,
  targets `dev`, keeps the key, and omits
  the migration section. The adoption's rendered resolver emits the full
  warning independently of the old body builder.

Move the pre-N tag forward only when the oldest supported pre-N release
changes. CI fetches it explicitly; local runs fail if it is missing. A second
adoption supplies N's migration environment and checks key removal and stock
seeded-hook reconciliation through the installer's container boundary.

Download, container execution, and PR API calls use local adapters that reject
unrecognised commands. These cells execute rendered scripts locally; they do not schedule work on
self-hosted runners. A live consumer run remains a release gate coordinated
after merge. The matrix does not depend on the unmerged S6/S7b work.

**Execute:**

```bash
# Trigger the prepare-release workflow via GitHub Actions
just prepare-release X.Y.Z

# Or directly via GitHub CLI:
gh workflow run prepare-release.yml --ref dev -f "version=X.Y.Z"
```

**What the workflow does (automatically):**

The `prepare-release.yml` workflow freezes the CHANGELOG on dev and creates the release branch:

1. ✅ **Validate** job (runs first)
   - Validates semantic version format (X.Y.Z)
   - Verifies release branch `release/X.Y.Z` doesn't exist (local or remote)
   - Verifies tag `X.Y.Z` doesn't already exist
   - Refuses when `dev` is behind `main` — `main` may carry landed-but-unshipped commits, and the cut freezes *dev's* `## Unreleased`, so cutting ahead of the open `chore/sync-main-to-dev-*` PR would drop their entries from the frozen section. Merge that PR, then re-dispatch ([#1680](https://github.com/vig-os/devkit/issues/1680))
   - Runs `synthesize-bot-changelog` → generates the `#### Dependencies` block for merged bot PRs (Renovate, adoptions) since the last stable tag ([#1423](https://github.com/vig-os/devkit/issues/1423))
   - Verifies CHANGELOG has `## Unreleased` section with content (after synthesis, so a bot-only train passes)
   - Confirms dev branch is checked out

2. ✅ **Prepare** job (skipped if --dry-run)
   - Runs `synthesize-bot-changelog` again on the freeze checkout so the bot entries ride the freeze commit
   - Runs `prepare-changelog prepare` → moves Unreleased content to `## [X.Y.Z] - TBD` + creates fresh empty Unreleased section
   - Commits prepared CHANGELOG to `dev` via API (single atomic commit — dev never loses `## Unreleased`)
   - Creates `release/X.Y.Z` branch from that dev commit (the empty Unreleased is kept — see [#590](https://github.com/vig-os/devkit/issues/590))
   - Creates draft PR to `main` with CHANGELOG content as body

**CHANGELOG state after prepare-release:**
- `dev`: `## Unreleased` (empty) + `## [X.Y.Z] - TBD` (with content)
- `release/X.Y.Z`: `## Unreleased` (empty) + `## [X.Y.Z] - TBD` (with content)

The empty `## Unreleased` is never stripped ([#590](https://github.com/vig-os/devkit/issues/590)): it is present on both dev and release/main as stable common context in the freeze commit that becomes the main↔dev merge base, so the sync merge keeps `## Unreleased` instead of silently dropping it.

**Output example:**

```
✓ Release branch prepared successfully!

Release Summary:
  Version: 1.0.0
  Branch: release/1.0.0

CHANGELOG state:
  dev:     ## Unreleased (empty) + ## [1.0.0] - TBD
  release: ## Unreleased (empty) + ## [1.0.0] - TBD

Next steps:
  1. Test release: git checkout release/1.0.0
  2. Review draft PR and monitor CI
  3. Fix any issues via bugfix PRs to release/1.0.0
  4. Publish candidates to verify: just publish-candidate 1.0.0 (repeat as needed)
  5. Mark PR as ready for review (gh pr ready <PR_NUMBER>)
  6. Get PR approval from reviewer
  7. Final release: just finalize-release 1.0.0
```

**Key characteristics:**

- **Consistent environment**: Runs on CI runner, not dependent on local tooling
- **Audit trail**: All actions logged in GitHub Actions
- **CI triggering**: Push via GitHub App token triggers CI on release branch automatically
- **No interactive prompts**: Workflow fails if CHANGELOG Unreleased section is missing or empty (no user prompts)
- **Reproducible**: Same behavior regardless of developer's local setup
- **Atomic CHANGELOG**: Dev never enters a state without `## Unreleased`

### Hotfix lane: patch release cut from main

**When to use it:** `main` needs an urgent fix — typically a security-register incident ([#1592](https://github.com/vig-os/devkit/issues/1592), [#1614](https://github.com/vig-os/devkit/issues/1614)) — and `dev` carries work that is not ready to ship. When `dev` ≈ `main`, an expedited regular train is simpler and conflict-free; use the hotfix lane only when the regular train would drag unreleased content along. Rationale and design evaluation: [#1621](https://github.com/vig-os/devkit/issues/1621).

**Preconditions (enforced by the workflow's `validate` job):**

- `version` is exactly `MAJOR.MINOR.(PATCH+1)` of the highest stable `X.Y.Z` tag reachable from `main` — no "hotfix minors", no patches of an older line, no skipped numbers.
- **No other `release/*` branch exists.** A hotfix promoted while a regular train is in flight would be silently reintroduced by that train's merge (its branch predates the fix) and the two trains would race for `:latest`, so the lane refuses instead of relying on a cherry-pick obligation. Promote or abandon the other train first.
- No `release/X.Y.Z` branch and no `X.Y.Z` tag exist.
- `main`'s `## Unreleased` is **classified, not required to be empty** ([#1679](https://github.com/vig-os/devkit/issues/1679)). It may carry changes that landed on `main` but have not shipped — [#1676](https://github.com/vig-os/devkit/issues/1676) supersedes [#590](https://github.com/vig-os/devkit/issues/590)'s empty-by-construction invariant. A hotfix cuts from `main`'s head and therefore *ships* those changes, so `validate` records which section shape it found and `prepare` freezes it (`prepare-changelog prepare`) or seeds an empty one (`prepare-changelog seed`) accordingly. The only hard refusal left here is a missing `## Unreleased` or a pre-existing `[X.Y.Z]` section.

**Execute:**

```bash
# Dispatches prepare-hotfix.yml; the workflow checks out main itself.
# The ref only selects which copy of the workflow file runs (dev by default).
just prepare-hotfix X.Y.Z

# Dry run: validate only, no branch, no commit, no PR
just prepare-hotfix X.Y.Z "" -f dry-run=true
```

**What `prepare-hotfix.yml` does (automatically):**

1. ✅ **Validate** — the preconditions above, on a `main` checkout; records `main`'s SHA.
2. ✅ **Prepare** (skipped on dry-run) — re-checks `main` has not moved, creates `release/X.Y.Z` at that SHA via the Git Data API, runs `prepare-changelog prepare X.Y.Z` or `prepare-changelog seed X.Y.Z` per `validate`'s verdict, and commits the resulting `## [X.Y.Z] - TBD` section **to the release branch** (never `main`, never `dev` — which is what makes rollback just "delete the branch").
3. ✅ **Extension** — the same `prepare-release-extension.yml` hook as the regular train, with the seed commit as `branch_sha`, so the workspace changelog mirror is re-synced on the branch. Its `dev` fast-forward path is unreachable for a main-cut branch and its fallback finds `dev`'s mirror clean, so `dev` is untouched.
4. ✅ **Open** the draft PR `release/X.Y.Z` → `main`.
5. ✅ **Rollback** on failure or cancellation — deletes the partial branch. Nothing else: there is no `dev` mutation to undo.

**CHANGELOG state after prepare-hotfix:**

- `main`: `## Unreleased` (empty **or** carrying unshipped entries) — untouched either way; it self-clears when the release branch merges back, so the empty shape re-establishes itself after every hotfix
- `release/X.Y.Z`: `## Unreleased` (empty) + `## [X.Y.Z] - TBD`, holding `main`'s carried entries (`prepare`) or **empty** for the fix PR to fill (`seed`)
- `dev`: untouched

**Then, in order:**

1. **Land the fix** via a `bugfix/<issue>-<summary>` PR into `release/X.Y.Z` (the standard release-branch bugfix path). The PR **must describe the fix in `## [X.Y.Z] - TBD`** — `release.yml` refuses to publish a version whose section is still empty (`prepare-changelog validate --version`), for candidates and finals alike. That gate is deliberately unchanged by [#1679](https://github.com/vig-os/devkit/issues/1679): **no empty sections at release time, an empty section is acceptable at `prepare-hotfix` time.** It also refuses a section whose bullets sit outside a recognised `###` heading, or that repeats one ([#1689](https://github.com/vig-os/devkit/issues/1689)) — write the fix under `### Fixed`. Note the consequence — when the section was frozen from `main`'s carried entries it is already non-empty, so the gate passes even if the fix itself goes undescribed. Describing it stays the author's job; no compensating check was added.
2. Run the regular train **unchanged**: `just publish-candidate X.Y.Z`, wait for the smoke-test gate, `gh pr ready`, `just finalize-release X.Y.Z`, approve, `just promote-release X.Y.Z` ([Phase 2](#phase-2-review--testing) onward). Hotfixes ride the full RC → smoke → promote gate; there is no expedite path.
3. **Resolve the sync-back conflict.** The post-promote `sync-main-to-dev` PR **will conflict on `CHANGELOG.md`** (and the workspace mirror) whenever `dev` is ahead — the regular cycle's conflict-free merge is bought by the shared freeze commit, which cannot exist for content authored off `main`. The sync workflow's manual-conflict lane handles it (`merge-conflict` label, instructions in the PR body). Resolution recipe:

   ```bash
   git fetch origin chore/sync-main-to-dev-<id>:chore/sync-main-to-dev-<id>
   git checkout chore/sync-main-to-dev-<id>
   git merge origin/dev
   # CHANGELOG.md: keep dev's "## Unreleased" and its bullets at the top,
   # insert main's dated "## [X.Y.Z](...) - YYYY-MM-DD" section directly
   # beneath it (above the previous release), keep everything else from dev.
   uv run python scripts/sync_manifest.py sync assets/workspace/   # regenerate the mirror
   git add CHANGELOG.md assets/workspace/.devcontainer/CHANGELOG.md
   git commit -S
   git push origin chore/sync-main-to-dev-<id>
   ```

   Do **not** extend the sync auto-resolver to hand-written changelog content; the conflict is expected and small.

**Runbook rules:**

- **One train at a time, in both directions.** `prepare-hotfix` refuses while any other `release/*` branch exists, and `prepare-release` refuses while a hotfix branch is in flight ([#1627](https://github.com/vig-os/devkit/issues/1627)), so the two trains cannot be cut alongside each other. As a last line of defence, `promote-release`'s `validate` job refuses a version below the highest published final release ([#1626](https://github.com/vig-os/devkit/issues/1626)), so even a hand-made second train cannot walk `:latest` backwards: abandon the stale train and re-cut the fix as the next patch of the new line.
- **Expect the promote BEHIND gate** if anything lands on `main` mid-hotfix; recovery is merging `main` into the release branch (which re-dismisses approval, [#1474](https://github.com/vig-os/devkit/issues/1474)).
- **`release.yml` runs from the release branch's copy — `main`'s copy for a hotfix.** Any release-workflow or `vig-utils` change the lane depends on must ship through a normal train before the first hotfix that needs it.
- **Rehearsing the lane** (no train in flight): `prepare-hotfix`, a trivial fix PR, one `publish-candidate`, then `abandon-release`. Never finalize or promote a rehearsal. Leftovers: the `X.Y.Z-rcN` git tag in this repo (numbering continuity) and one permanent published pre-release on `devkit-smoke-test` (immutable org-wide).

**Consumer scaffold:** the lane also ships in `assets/workspace/` ([#1625](https://github.com/vig-os/devkit/issues/1625)): `prepare-hotfix.yml` in the scaffold dialect (mode-aware devkit toolchain, tag-prefix-aware tag checks) plus the `just prepare-hotfix` recipe, copy-excluded under `DEVKIT_WORKFLOW=trunk` where releases already cut from `main`; the scaffold's `release-core.yml` carries the same `prepare-changelog validate --version` content guard. The consumer-facing runbook is [`docs/DOWNSTREAM_RELEASE.md`](DOWNSTREAM_RELEASE.md#hotfix-lane-gitflow-only).

### Release-neutral lane: changing `main` without a release

**When to use it:** a change belongs on `main` but alters **nothing a consumer receives**. Typical cases: devkit's own `.github/workflows/**` (not the scaffolded copy under `assets/workspace/`), `tests/**`, most of `docs/**`, and the scan-time registers (`.vulnixignore`, `.trivyignore`, `.github/dependency-review-allow.txt`). Design and rationale: [#1676](https://github.com/vig-os/devkit/issues/1676).

Cutting a patch release for these is a no-op that costs everyone: the republished image is functionally identical — only the version string in `/root/assets/VERSION`, the scaffolded `.vig-os` and the changelog differ — while `devkit-upgrade` opens an adoption PR in **every** consumer repo for a pin bump that changes nothing they run.

Two cases motivated the lane. A `workflow_dispatch` workflow must exist on the **default branch** to be dispatchable at all, so a new workflow cannot reach `main` without a release or an admin bypass. And `main`/`dev` each scan their own closure against their own `.vulnixignore`, so a register amendment on `dev` leaves `main`'s nightly lane red until the next train — the register moved 32 times in the 90 days to 2026-09-24 against a roughly weekly release cadence.

**This lane does not replace a release.** It cannot ship anything a consumer consumes; the guard refuses on proof, not on judgement.

**Authoring on `dev` first is a preference, not a rule.** Cherry-picking from `dev` is still the tidiest route — the two refs stay converged commit-for-commit, so the next train's merge is trivially clean. But it is no longer load-bearing. Until 2026-09-24 it was: the lane refused a changelog entry outright, so a change authored on a `main`-based branch had nowhere to put its release note and lost it. Gate 2's [normalized comparison](#the-comparison-is-normalized) removed that constraint — `main` may hold the entry, and `sync-main-to-dev.yml` (which triggers on `push: [main]`, not only post-promote) opens a sync PR whenever `dev` is behind. Whichever ref receives the change first, the other gets it.

**Execute:**

```bash
# 1. Prepare the branch by hand, off main.
git fetch origin
git switch -c chore/<issue>-<summary> origin/main
git cherry-pick <sha>...          # the release-neutral commits; a changelog
                                  # commit may ride along (gate 2 normalizes it)
git push -u origin HEAD

# 2. Open the PR (the workflow authors it — see below).
gh workflow run release-neutral-open.yml   -f branch=chore/<issue>-<summary>   -f title='ci(guard): <summary>'   -f issue=<issue>

# 3. Read the guard's verdict comment, approve, merge.
```

**Why a workflow opens the PR.** `main` requires one approving review, GitHub forbids a PR's author from approving it, and `main`'s only bypass actor is `OrganizationAdmin` — no App holds bypass, and `promote-release.yml` merges with a plain `gh pr merge --merge`. So a human-authored PR to `main` is unapprovable by the only human there is. Every release PR into `main` is App-authored for exactly this reason; the lane borrows that one mechanism and automates nothing else.

**What `release-neutral-guard.yml` proves:**

| Gate | Proves |
|------|--------|
| **1** | No release content — `.vig-os`, which carries `DEVKIT_VERSION` — in the diff |
| **2** | `devShells.default`, `packages.devkitImage` and `packages.devkitImageEnv` derivation paths are **identical** to `main`'s, compared with the changelog normalized away |
| **3** | The consumer scaffold under `assets/` is byte-identical |
| **5** | No `release/*` train is in flight |
| **6** | Upserts one sticky verdict comment (matched by an HTML marker, so a rerun updates it rather than appending): the verdict plus the files carried and the changelog drift when every gate passed, a refusal naming the first failing step when one did not, or an “inactive” stub once the `release-neutral` label is removed |

Gate **4** was `main`'s `## Unreleased` is still empty. It is deleted, not renumbered — see [below](#main-may-carry-unshipped-changes).

Gate 6 runs on `!cancelled()` rather than on success, so a failing gate or a removed label **rewrites** the verdict instead of leaving the last positive one standing ([#1705](https://github.com/vig-os/devkit/issues/1705)). It reads each gated step's `outcome` — the checkout and the toolchain set-up included, since a failure there only *skips* the gates — and distinguishes a gate refusal from an infrastructure failure, which proves nothing either way. The deactivation stub is edit-only: a pull request labelled and unlabelled without ever being judged gets no comment at all. Not `always()`: a run cancelled by a superseding head reached no conclusion and must not overwrite the comment. A job timeout is a cancellation too, so the long steps — the toolchain set-up, gate 2 and the `.vulnixignore` extra — carry their own `timeout-minutes` summing to less than the job's, which turns a hang into a failed *step* gate 6 still reports; and because the runner reports such a step as `failure`, exactly like a gate refusing the change, a refusal is something each gate **declares** (`refused=true`), with every other non-green outcome worded as infrastructure ([#1712](https://github.com/vig-os/devkit/issues/1712)).

**Gate 2 is the contract.** Equal derivation paths mean the published artifacts *cannot* differ, whatever the diff touched — a proof rather than an argument about which files happen to be inputs, and deliberately not a path allowlist (which would encode a guess about what is published and need extending for every new kind of release-neutral change). It covers both consumption modes: `devkitImage` for devcontainer consumers, `devShells.default` for `direnv`/`bare` ones, which never pull the image at all.

#### The comparison is normalized

`CHANGELOG.md` is mirrored by a pre-commit hook into `assets/workspace/.devcontainer/CHANGELOG.md`, which is **baked into the image**. A release note therefore moves `devkitImage`'s derivation all by itself. Under a raw comparison that would disqualify *any* change carrying one — which is nearly all of them — and the lane would be bypassed by hand every time it was needed.

So gate 2 reverts both copies to the base's before evaluating the head side, then restores them. Both sides hold identical changelog text and any surviving difference is genuinely non-changelog. (It needs no commit: `nix eval .#…` on a dirty git tree evaluates the **working tree**, not the checked-out revision.)

The raw hash below is illustrative, not a fixture: it is a function of the changelog text, so it moves with every edit to the entry. The stable claim is the pair — raw differs from `main`'s, normalized equals it.

The gates still discriminate. Measured on the lane's own branch against `main` at 2026-09-24:

| Change | Verdict | Why |
|--------|---------|-----|
| devkit's own `.github/workflows/**`, `tests/**`, `docs/CONTAINER_SECURITY.md` | **admitted** | `devkitImage` `d6ikbz96…` == `main`'s |
| the same tree **plus a `CHANGELOG.md` entry** | **admitted** | raw `dlsp5xm6…` != `main`'s, but normalized `d6ikbz96…` == `main`'s |
| `docs/MIGRATION.md` | refused | baked into the image (`flake.nix:1433`) |
| `.claude/skills/**` | refused | manifest-synced into `assets/workspace/` |
| `nix/hooks.nix` | refused | changes `devShells.default` |

The changelog is the *only* thing normalized away, and the verdict comment names the drift explicitly when it happens — a release note passing the contract silently is the failure mode, because a reviewer could not otherwise tell a workflows-only carry from one that also rewrites `main`'s `## Unreleased`.

#### `main` may carry unshipped changes

The project decision behind the normalization, and the reason gate 4 is gone: **`main` may carry changes that have landed but are not yet shipped, and its `## Unreleased` section describes them.** That supersedes [#590](https://github.com/vig-os/devkit/issues/590)'s empty-by-construction invariant — which had made `main`'s section empty at all times, and which gate 4 enforced.

Two objections were checked and dropped:

- **"`dev` would lack the content."** `sync-main-to-dev.yml` triggers on `push: [main]`, not only post-promote, and opens a PR whenever `dev` is behind. Self-healing.
- **"the next release would conflict on `CHANGELOG.md`."** Because that sync reaches `dev` *before* the next freeze, `prepare-release` freezes the carried entries normally and the release→`main` merge applies cleanly.

Note `prepare-release` never inspects `main`'s `## Unreleased` — it runs on `dev` and requires *dev's* section to have content. Only `prepare-hotfix` reads `main`'s, and that precondition has since been rewritten by [#1679](https://github.com/vig-os/devkit/issues/1679) — phase 1 of [#1676](https://github.com/vig-os/devkit/issues/1676) — which classifies the section instead of requiring it to be empty and freezes any carried entries into the release branch.

**Runbook rules:**

- **A changelog entry may ride the lane.** It lands under `main`'s `## Unreleased`, where it correctly describes a change that has landed but not shipped, and it appears in the release notes of whichever train ships it. The entry is normalized out of gate 2's comparison and reported in the verdict; read it there before approving. Cherry-picking from `dev` remains the tidier route, but it is no longer the only one that preserves the release note.
- **The guard is label-scoped, not diff-scoped,** and its job carries no job-level `if`. A release PR legitimately changes the changelog, `.vig-os` and the scaffold, so a diff-keyed guard would fail every release; and a job-level condition would yield a *skipped* job, which — were the guard ever made a required check — would leave release PRs waiting on a check that never reports. "Inactive" therefore means *ran and passed*.
- **Do not push after approving.** `main` sets `dismiss_stale_reviews_on_push`. The guard itself never writes, for the same reason.
- **`main` will carry commits that are in no release,** and `## Unreleased` entries describing them ([#590](https://github.com/vig-os/devkit/issues/590)'s invariant is superseded — see above). Nothing depends on the strict form: the hotfix precondition is "PATCH+1 of the highest stable tag *reachable from* `main`", which extra commits do not disturb. `prepare-hotfix`'s own empty-Unreleased check was the one live exception; [#1679](https://github.com/vig-os/devkit/issues/1679) retired it.
- **Reconvergence is free** when the carried commits are cherry-picks of `dev` content: the next train's `dev`→`main` merge sees identical content.
- **Content-triggered extra.** When the diff touches `.vulnixignore`, the guard also replays `main`'s own nightly gate and requires exit 0. This is not part of the contract — it exists because the register is not append-only: a pin advance on `dev` *clears* exceptions and `dev`'s pin advances first, so there is always a window where `dev` has correctly deleted an exception that `main`'s older, still-vulnerable closure needs. Carrying that deletion would strand a real finding, so the guard runs the real gate rather than reasoning about whether the removal was safe.
- **Bootstrap.** `workflow_dispatch` registers only from the default branch, so the lane cannot deliver itself: the first deployment of these two workflows to `main` needs one `OrganizationAdmin` bypass merge. After that the lane carries its own future changes.

### Phase 2: Review & Testing

This is the main quality gate. The release branch and draft PR serve as the coordination point.

**Activities:**

1. **Review CHANGELOG**
   - Verify all changes since last release are documented
   - Check issue references are correct
   - Ensure descriptions are clear

2. **CI Testing**

   CI runs automatically on these `pull_request` events:
   - When the draft PR from the release branch to `main` is created (by `prepare-release`)
   - When new commits land on the release branch (e.g., merged bugfix PRs), which synchronize the open PR

   Monitor CI status:

   ```bash
   # Check recent CI runs on release branch
   gh run list --branch release/1.0.0 --workflow ci.yml

   # View specific run details
   gh run view <RUN_ID>

   # Watch a running workflow
   gh run watch <RUN_ID>

   # Optional: Manually trigger CI if needed
   gh workflow run ci.yml --ref release/1.0.0
   ```

3. **Publish Candidates to Verify** (as needed)

   Release candidates are the verification vehicle. Publish one whenever you
   want to exercise the actual built image:

   ```bash
   # Infers the next X.Y.Z-rcN automatically
   just publish-candidate 1.0.0
   ```

   Candidate dispatch gates on **CI only** — the PR may stay a draft
   ([#902](https://github.com/vig-os/devkit/issues/902)). RCs are disposable:
   auto-incrementing `rcN` tags that never touch `:latest`, create no GitHub
   Release, and are pruned at promote. Iterate freely until the image behaves
   as intended.

   **Hard rule: never dispatch `release.yml` — candidate or final — until the
   release-branch PR's CI is fully green.** The release PR being opened by
   `prepare-release` is **not** the go-signal; CI is still running at that
   point, and a dispatch against a red or still-running branch wastes a full
   build/publish round-trip (and, for finals, risks publishing from an
   unverified commit). Check first:

   ```bash
   gh pr checks <PR_NUMBER> --watch
   ```

4. **Local Testing** (optional)

   ```bash
   # Check out release branch
   git checkout release/1.0.0

   # Run tests locally
   just test

   # Build container locally (optional)
   just build
   ```

5. **Fix Issues**

   All fixes must go through bugfix branches (release branch is write-protected):

   ```bash
   # Create bugfix branch from release
   git checkout -b bugfix/N-fix-description release/1.0.0

   # Make fixes...
   git add .
   git commit -m "fix: issue description

   Refs: #N"

   # Test locally
   just build
   just test

   # Push and create PR to release branch
   git push origin bugfix/N-fix-description
   gh pr create --base release/1.0.0 --head bugfix/N-fix-description

   # Request review, address feedback
   # After PR is approved and merged:
   # - CI runs automatically on release branch
   # - Monitor: gh run list --branch release/1.0.0

   # Continue testing on release branch
   ```

6. **Mark Ready for Review** (gate into finalization)

   Once the candidate behaves correctly and the CHANGELOG is settled, promote
   the PR out of draft — this is the gate the **final** release enforces
   (candidates do not):

   ```bash
   # Removes draft status (or use the "Ready for review" button in the UI)
   gh pr ready <PR_NUMBER>
   ```

   No approval is collected at this point. The finalize run pushes its own
   commits on top of the release branch (CHANGELOG date stamp, regenerated
   docs, `sync-issues`), and a push dismisses existing approvals wherever
   stale-review dismissal is enabled (org-wide in `vig-os`) — so an approval
   here could never survive to promote. The cycle's **single human approval**
   is instead collected after finalize and immediately before the promote
   dispatch, where it lands on the release content exactly as it ships
   ([Phase 5](#phase-5-post-release-cleanup),
   [#1504](https://github.com/vig-os/devkit/issues/1504); supersedes the
   two-approval flow of
   [#1474](https://github.com/vig-os/devkit/issues/1474)).

**Iteration:** Repeat steps 3-5 until the candidate is verified, then do
step 6 once before finalizing.

### Phase 3: Finalization (GitHub Actions Workflow)

**Prerequisites** (enforced for the **final** release only; candidates in
Phase 2 require just the first bullet):
- All CI checks passed on `release/X.Y.Z`
- PR marked as ready for review (not draft)
- No uncommitted changes

No approval is required to dispatch the final
([#1504](https://github.com/vig-os/devkit/issues/1504)): the `finalize` job
pushes to `release/X.Y.Z` (CHANGELOG date stamp, regenerated docs, plus the
`sync-issues` commit on top), and any push dismisses existing approvals
wherever stale-review dismissal is enabled — org-wide in `vig-os`, and in
every consumer repository with that setting — so an up-front approval could
never survive this run. The single human approval is collected before the
promote dispatch instead ([Phase 5](#phase-5-post-release-cleanup)).

**Execute:**

```bash
# Publish final release (X.Y.Z + latest)
# Requires at least one candidate published during Phase 2.
just finalize-release X.Y.Z

# Monitor progress
gh run list --workflow release.yml
```

**What the workflow does (automatically):**

The `release.yml` workflow performs the entire remaining release process. Behavior differs by release kind:

1. ✅ **Validate** job (runs first)
   - Validates semantic version format
   - Checks release branch exists
   - Verifies CHANGELOG has `## [X.Y.Z] - TBD`
   - For **final**: allows an existing **draft** GitHub Release for the publish tag (retry path); rejects a **published** (non-draft) release for the same tag
   - Confirms PR exists and CI passed; for **final** also requires it to be not draft (candidates skip the draft gate — [#902](https://github.com/vig-os/devkit/issues/902)); review state is not checked — the approval gate lives in `promote-release.yml` ([#1504](https://github.com/vig-os/devkit/issues/1504))
   - Records pre-finalization commit for rollback

2. ✅ **Finalize** job (skipped if --dry-run)
   - **Candidate**: No CHANGELOG changes. Outputs current release branch HEAD SHA.
   - **Final**: Sets actual release date in CHANGELOG (TBD → YYYY-MM-DD), regenerates docs from templates, commits all tracked finalization changes (dynamic file list), refreshes release PR body from finalized CHANGELOG, triggers sync-issues workflow, outputs finalized SHA.

3. ✅ **Build & Test** jobs (per-architecture, runs in parallel)
   - Builds container image as tar file
   - Runs image tests
   - Runs integration tests
   - Uploads tested image as artifact
   - If ANY test fails: entire workflow stops and triggers rollback

4. ✅ **Publish** job (runs only if all builds/tests pass)
   - Candidate mode: infers next `rcN`, creates lightweight tag `X.Y.Z-rcN`, publishes candidate manifests
   - Final mode: creates lightweight tag `X.Y.Z` (or skips creation if the tag already points at the finalized commit), publishes final manifests
   - Tags are created as plain `refs/tags/<version>` refs at the release commit (`POST /git/refs`), never as annotated tag objects: a tag object written by the Release App would carry an unsignable bot tagger, whereas a lightweight tag has no tagger at all and resolves straight to the GitHub-verified release commit ([#1370](https://github.com/vig-os/devkit/issues/1370))
   - Final mode only: extracts release notes from finalized `CHANGELOG.md` and creates a **draft** GitHub Release for `X.Y.Z`
   - Downloads tested images from artifacts
   - Logs in to GitHub Container Registry
   - Pushes images to GHCR with architecture-specific tags
   - Creates multi-architecture manifest `ghcr.io/vig-os/devcontainer:<publish-tag>`
   - Creates/updates `ghcr.io/vig-os/devcontainer:latest` only in final mode (and only when both architectures are built)
   - Verifies manifests exist
   - Candidate and final modes: trigger cross-repository validation dispatch with `client_payload[tag]` plus source metadata (`source_repo`, `source_workflow`, `source_run_id`, `source_run_url`, `source_sha`, `correlation_id`)

5. ✅ **Rollback** job (runs if ANY job failed among validate/finalize/build-and-test/publish)
   - Resets release branch to pre-finalization state (best-effort)
   - Does **not** delete tags (forward-fix policy)
   - Creates GitHub issue with failure details and forward-fix guidance

**Output example:**

```
✓ Release workflow triggered for version 1.0.0
Monitor progress: gh run list --workflow release.yml

[Workflow runs...]

✓ Release published successfully!

Release Summary:
  Base Version: 1.0.0
  Release Kind: final
  Tag: 1.0.0
  Images:
    - ghcr.io/vig-os/devcontainer:1.0.0
    - ghcr.io/vig-os/devcontainer:latest
```

**Key characteristics:**

- **Earlier validation**: All checks happen at the start in CI
- **Safer workflow**: Tag is created AFTER successful build/test, not before
- **Automatic rollback**: Failed releases revert only the finalize commit(s) the run wrote (refusing when the branch moved mid-run, #1462); tags are not deleted (forward-fix policy, independent of whether GitHub immutability applies)—recover with a new RC or a careful final retry per docs above
- **Audit trail**: All steps are recorded in GitHub Actions logs with actor information
- **Reproducible**: Uses consistent CI environment, not dependent on local tooling

### Phase 4: Cross-Repo Validation Gate (automated)

Cross-repository validation gate rationale, mechanics, payload contract, and pass/fail interpretation are documented in `docs/CROSS_REPO_RELEASE_GATE.md`.

Fully automated: no human interaction happens in `devkit-smoke-test` during a release ([#1506](https://github.com/vig-os/devkit/issues/1506) removed the former smoke-PR approval gate — the smoke PR is entirely bot-authored, its Main protection requires no approving reviews, and the operative controls are green smoke CI plus the published-smoke-release requirement that `promote-release.yml` enforces).

### Phase 5: Post-Release Cleanup

**This repository (`vig-os/devcontainer`) — manual promote path:**

1. Verify the workflow run succeeded and the smoke-test dispatch was triggered.
2. **Migrate RC-pinned consumers to the final tag** ([#880](https://github.com/vig-os/devkit/issues/880)): consumers pin the devcontainer image via their `.vig-os` file (`DEVCONTAINER_VERSION=X.Y.Z-rcN`). The **`cleanup`** job ("Cleanup RC artifacts") in `promote-release.yml` deletes all `X.Y.Z-rc*` git tags and GHCR image versions, so any consumer still pinned to an RC (e.g. field-validation repos) can no longer pull its image. Bump those pins to `DEVCONTAINER_VERSION=X.Y.Z` before running promote (preferred), or immediately after — the RC images and tags are gone once the cleanup job has run.
3. **Approve the release PR** — the cycle's single human approval ([#1504](https://github.com/vig-os/devkit/issues/1504)): the final `release.yml` run pushed the date stamp and the `sync-issues` commit to `release/X.Y.Z`, so this approval lands on the release content exactly as it ships. `promote-release.yml` requires it twice-checked — hoisted into **`validate`** before the irreversible publish ([#1487](https://github.com/vig-os/devkit/issues/1487)) and re-checked in **`merge`** — and the platform enforces it regardless: the Release App is not a Main-protection bypass actor, so `gh pr merge` fails without a live approval. Approve immediately before dispatching promote, and again after **any** later push to the release branch (a push dismisses approvals via org-wide stale-review dismissal):

   ```bash
   # Current state (REVIEW_REQUIRED until approved)
   gh pr view <PR_NUMBER> --json reviewDecision

   # Approve (must be a human account other than the PR author)
   gh -R vig-os/devkit pr review <PR_NUMBER> --approve
   ```

   To **reject** the release instead, run `just abandon-release X.Y.Z` — see [Abandoning a finalized release](#abandoning-a-finalized-release-before-promote).
4. After smoke-test has published its **final** GitHub Release for `X.Y.Z`, run **`promote-release.yml`** (e.g. `just promote-release X.Y.Z`), which updates GHCR `:latest`, publishes the draft release, merges the release PR, and runs best-effort RC cleanup. See [Release Phases](#release-phases) step 6 and [`docs/CROSS_REPO_RELEASE_GATE.md`](CROSS_REPO_RELEASE_GATE.md).

**Consumer projects** using templates from `assets/workspace/` follow [Downstream release workflows](DOWNSTREAM_RELEASE.md): final `release.yml` leaves a **draft** GitHub Release; run **`promote-release.yml`** (or `just promote-release X.Y.Z`) to publish the release and merge to `main` (no upstream GHCR/smoke-test gate in that template).

**Legacy manual steps** (if not using promote automation):

1. Open **Releases** in GitHub, review the **draft** release for `X.Y.Z`, and **Publish** it when ready (with **immutable releases** enabled, **publishing** is what locks the linked tag and assets).
2. Merge the release PR to `main`.

```bash
# Verify release workflow succeeded
gh run list --workflow release.yml --limit 1

# Merge PR
gh pr merge <PR_NUMBER> --merge
```

**What the `sync-main-to-dev.yml` workflow does (automatically on push to main):**

Any push to `main` (including PR merges) triggers the `sync-main-to-dev.yml` workflow, which creates a PR to sync main into dev:

1. ✅ **Check** -- Early exit if dev already contains all main commits
2. ✅ **Sync** -- Creates a PR from a disposable `chore/sync-main-to-dev-*` branch into dev:
   - Checks for existing open sync PR (skips if one exists)
   - Cleans up stale sync branches without open PRs
   - Detects merge conflicts via trial merge
   - Creates sync branch from main via API
   - Opens PR to dev (with `merge-conflict` label + resolution instructions if conflicts)
   - Enables auto-merge for conflict-free PRs

No CHANGELOG reset is needed -- dev already has `## Unreleased` from the prepare-release step. The sync simply brings the finalized `[X.Y.Z] - YYYY-MM-DD` from main, which merges cleanly because both branches share the `[X.Y.Z]` section as a common ancestor.

**Verify release is published:**

```bash
# List the tag
git tag | grep 1.0.0

# Verify images in registry
docker pull ghcr.io/vig-os/devcontainer:1.0.0
docker pull ghcr.io/vig-os/devcontainer:latest

# Check manifests
docker buildx imagetools inspect ghcr.io/vig-os/devcontainer:1.0.0
```

---

## Scripts and Tools


### prepare-changelog

**Location:** `packages/vig-utils/src/vig_utils/prepare_changelog.py` (installed as `prepare-changelog` CLI)

**Purpose:** Multi-action CHANGELOG management tool

**Actions:**

#### `prepare VERSION [FILE]`
Move Unreleased content to `[VERSION] - TBD` section and create fresh empty Unreleased section. Used by `prepare-release.yml` to freeze the CHANGELOG on dev, and by `prepare-hotfix.yml` on the release branch when `main` carries unshipped entries ([#1679](https://github.com/vig-os/devkit/issues/1679)). **Safety ([#1689](https://github.com/vig-os/devkit/issues/1689)):** it refuses, leaving the file untouched, when `## Unreleased` or the `## [VERSION]` block it folds in carries bullets outside a recognised `###` heading, repeats a standard heading, or has nothing to freeze at all — use `seed` for the empty case. Earlier versions scooped the previous release's section on an empty `## Unreleased`; that is fixed, and the hotfix lane still classifies before it writes.

```bash
uv run prepare-changelog prepare 1.0.0 [CHANGELOG.md]
```

#### `validate [FILE] [--version X.Y.Z]`
Validate CHANGELOG has Unreleased section with content. Used by `prepare-release.yml` to ensure there are changes to release. With `--version`, validate instead that `## [X.Y.Z] - TBD` exists and carries content — the release-time guard in `release.yml` that keeps a seeded-but-unfilled hotfix section from shipping ([#1621](https://github.com/vig-os/devkit/issues/1621)).

**"Content" means what `prepare` can freeze** ([#1689](https://github.com/vig-os/devkit/issues/1689)): bullets under a recognised `###` heading. Both forms exit non-zero, naming the offending lines, on bullets written outside such a heading or on a repeated standard heading — shapes `prepare` would silently drop. That is what lets `prepare-hotfix.yml` classify with `validate` and trust the verdict.

```bash
uv run prepare-changelog validate [CHANGELOG.md]
uv run prepare-changelog validate --version 1.0.1 [CHANGELOG.md]
```

#### `seed VERSION [FILE]`
Insert an **empty** `## [VERSION] - TBD` section directly under an **empty** `## Unreleased`. Used by `prepare-hotfix.yml` on the release branch cut from `main` when `main`'s `## Unreleased` is empty ([hotfix lane](#hotfix-lane-patch-release-cut-from-main)); when it carries entries the lane calls `prepare` instead ([#1679](https://github.com/vig-os/devkit/issues/1679)). **Safety:** refuses a non-empty Unreleased (use `prepare`) and an existing `[VERSION]` section.

```bash
uv run prepare-changelog seed 1.0.1 [CHANGELOG.md]
```

#### `reset [FILE]`
Create fresh Unreleased section when one doesn't exist. **Safety:** Fails if Unreleased section already exists.

```bash
uv run prepare-changelog reset [CHANGELOG.md]
```

#### `finalize VERSION DATE [FILE] [--github-repository OWNER/REPO]`
Replace TBD with the release date and add a markdown link on the version heading to `https://github.com/OWNER/REPO/releases/tag/VERSION`. Used by `release.yml` (final releases only). In Actions the slug comes from `GITHUB_REPOSITORY`; locally pass `--github-repository` after the file path (or export `GITHUB_REPOSITORY`).

```bash
uv run prepare-changelog finalize 1.0.0 2026-02-11 [CHANGELOG.md]
uv run prepare-changelog finalize 1.0.0 2026-02-11 CHANGELOG.md --github-repository my-org/my-repo
```

**Tests:** `packages/vig-utils/tests/test_prepare_changelog.py`

### synthesize-bot-changelog

**Location:** `packages/vig-utils/src/vig_utils/synthesize_bot_changelog.py` (installed as `synthesize-bot-changelog` CLI)

**Purpose:** Release-time synthesis of bot-PR changelog entries ([#1423](https://github.com/vig-os/devkit/issues/1423)). Enumerates merged PRs since the last stable tag from git history (`(#N)` merge/squash subjects), fetches PR metadata via `gh api`, keeps PRs authored by `renovate[bot]` / `vigos-devkit-upgrade[bot]`, and regenerates a `#### Dependencies` block under `### Changed`:

- **Dependency updates** coalesce to the net delta per package — earliest `from`, latest `to`, every contributing PR cited; a bump that nets to zero disappears (intermediate versions never shipped in a release).
- **Lock file maintenance** PRs roll up to one line per ecosystem scope.
- **Devkit adoption** PRs coalesce to the version that actually ships.

The block is the tool's only owned region and is rebuilt wholesale each run (idempotent; hand-written entries are never touched). Targets `## Unreleased` at cut, or `## [X.Y.Z] - TBD` with `--version` at finalize. Without a reachable stable tag the window is the full history; `--tag-prefix` composes with prefixed consumer tag schemes. Missing `CHANGELOG.md` is a no-op.

```bash
uv run synthesize-bot-changelog [--version 1.0.0] [--tag-prefix v] [--dry-run]
just changelog-preview   # read-only preview of the pending block
```

**Tests:** `packages/vig-utils/tests/test_synthesize_bot_changelog.py`, `tests/test_release_time_changelog.py`

### Justfile Recipes

**Location:** `justfile`

**Release-related recipes:**

```bash
# Prepare release branch
just prepare-release X.Y.Z

# Prepare a hotfix release branch cut from main (patch of the latest tag on main)
just prepare-hotfix X.Y.Z

# Publish next release candidate (X.Y.Z-rcN)
just publish-candidate X.Y.Z

# Finalize release (X.Y.Z + latest)
just finalize-release X.Y.Z

# Promote the final release (:latest, publish draft Release, merge PR)
just promote-release X.Y.Z

# Abandon a finalized-but-unpublished release (draft-only rejection path)
just abandon-release X.Y.Z

# Reset CHANGELOG after release
just reset-changelog
```

### Operator plugin (`/devkit:*`)

The recipes above are the canonical verbs. The [`devkit` Claude Code plugin](../plugins/devkit/README.md) wraps
each of them in a skill that first runs a read-only state lookup (`/devkit:status`) and refuses on the states this
document warns about -- another train in flight, a floating tag that would move backwards, a published Release
whose deletion would tombstone the tag name, a dirty tree, `dev` behind `main`.

The plugin is versioned with devkit (`plugin.json`'s version tracks `DEVKIT_VERSION`), so the skills and the
workflows they drive are released together. It wraps the verbs; it never re-implements them. When a skill and this
document disagree, this document wins.

---

## CI/CD Integration

### Workflow Architecture

The release process uses five coordinated workflows:

### GitHub App Configuration

Release automation relies on two GitHub Apps with different scopes:

| App | Secrets | Permissions | Used by | Purpose |
|-----|---------|-------------|---------|---------|
| **RELEASE_APP** | `RELEASE_APP_CLIENT_ID`, `RELEASE_APP_PRIVATE_KEY` | Contents read/write, Issues read/write, Pull requests read/write, Actions read/write | `release.yml`, `prepare-release.yml`, `sync-main-to-dev.yml`, `promote-release.yml` | Release operations, PR creation/updates, rollback, cross-repo dispatch, and **promote-release** git RC tag cleanup (tag-ruleset bypass) |
| **COMMIT_APP** | `COMMIT_APP_CLIENT_ID`, `COMMIT_APP_PRIVATE_KEY` | Contents read/write, Issues read, Pull requests read | `sync-issues.yml`, `sync-main-to-dev.yml` | Commits to protected branches and git ref operations |

#### Registry and cleanup tokens (upstream)

- **`release.yml` (`publish`)** and **`promote-release.yml` (`validate`, `promote`)** push and inspect GHCR images using job `permissions.packages` on **`GITHUB_TOKEN`** (`docker/login-action` with `github.token`). The GitHub App token in those jobs is for git, releases, and PRs—not for registry writes.
- **`promote-release.yml` (`cleanup`, GHCR prune)** lists and deletes package versions with `gh api` against **`/orgs/vig-os/packages/container/devcontainer/versions`** using **`GITHUB_TOKEN`** (`permissions.packages: write`). Deleting org container package versions requires **Admin** on the package itself; grant it once under **Package settings → Manage Actions access → add `vig-os/devcontainer` with role Admin**. Without this grant, deletes return a misleading HTTP 404. Selection is digest-aware (RC images plus matching RC cosign signatures only; published release signatures are preserved). The step fails when deletes fail or RC tags remain; the job uses `continue-on-error`.
- **`promote-release.yml` (`cleanup`, git RC tags)** deletes remote git RC tags without a GitHub Release using **`RELEASE_APP`** (tag-ruleset bypass where configured).

Additional requirement:
- `COMMIT_APP` must be allowed in branch protection bypass rules for `dev` so sync commits can be pushed by automation.
- **Optional hardening:** with `DEVKIT_COMMIT_APP_ENVIRONMENT` set, the `COMMIT_APP` pair lives as **environment** secrets and the token-minting jobs (including `release-core.yml`'s `finalize`, whose two `COMMIT_APP_*` `workflow_call` declarations the render flips to `required: false`) carry `environment:`. The environment's deployment branch policy must then admit `main`, `release/*` and — under gitflow — `dev`, and must have **no required reviewers**, which would add a second approval to the single-approval train. The callee's job-level environment secret taking precedence over the inherited one is documented by GitHub but was **not yet exercised by a devkit train** at the time of writing: verify it on first adoption by dispatching a candidate release and watching the `finalize` job's `Generate commit app token` step succeed. See [`MIGRATION.md`](MIGRATION.md#bind-the-commit-app-token-minting-jobs-to-a-deployment-environment) ([#1710](https://github.com/vig-os/devkit/issues/1710)).
- `RELEASE_APP` must be installed on the validation repository (`vig-os/devkit-smoke-test`) with Contents read and Actions read/write permissions so `release.yml` can send `repository_dispatch` and `repository-dispatch.yml` can trigger workflow runs there for candidate and final release validation.

#### prepare-release.yml (Release Preparation Workflow)

**Trigger:** `workflow_dispatch` (manual trigger via `just prepare-release X.Y.Z`)

**Purpose:** Freeze CHANGELOG on dev and create release branch

**Jobs (sequential):**

1. **validate** - Checks all prerequisites before creating branch
   - Validates semantic version format
   - Verifies release branch does not exist (local or remote)
   - Verifies no other `release/*` branch is in flight (single-train policy, [#1627](https://github.com/vig-os/devkit/issues/1627))
   - Confirms tag doesn't already exist
   - Verifies CHANGELOG has `## Unreleased` section with content
   - Confirms dev branch is checked out
   - Outputs: version, release_branch

2. **prepare** (skipped if dry-run) - Freezes CHANGELOG and creates release branch
   - Runs `prepare-changelog prepare` (Unreleased → [X.Y.Z] - TBD + fresh empty Unreleased)
   - Commits prepared CHANGELOG to `dev` via API
   - Creates `release/X.Y.Z` branch from that dev commit (the empty Unreleased is kept, [#590](https://github.com/vig-os/devkit/issues/590))
   - Creates draft PR to `main` with release content

**Manual trigger (for testing):**

```bash
gh workflow run prepare-release.yml --ref dev -f "version=1.0.0" -f "dry-run=false"

# Dry-run mode (validates without making changes)
gh workflow run prepare-release.yml --ref dev -f "version=1.0.0" -f "dry-run=true"
```

**Key characteristics:**
- Provides consistent, reproducible release preparation
- Push via GitHub App token ensures CI runs on new release branch
- Audit trail in GitHub Actions logs
- No dependency on local developer environment
- Dispatch is pinned to `dev` (`--ref dev`) so workflow behavior matches the development branch
- On failure, rollback removes partial release branch state. It restores `CHANGELOG.md` on `dev` only when the freeze action exported its commit SHA and dev still equals that exact SHA

#### release.yml (Unified Release Workflow)

**Trigger:** `workflow_dispatch` (manual trigger via `just publish-candidate` or `just finalize-release`)

**Purpose:** Complete release workflow - finalize, build, test, publish, with rollback on failure

**Jobs (sequential):**

1. **validate** - Checks all prerequisites before mutations
   - Validates semantic version format
   - Validates release kind (`candidate` or `final`)
   - Computes publish tag (`X.Y.Z-rcN` for candidate, `X.Y.Z` for final)
   - Verifies release branch exists
   - Checks CHANGELOG has `[X.Y.Z] - TBD`
   - For **final**: rejects a **published** GitHub Release for the publish tag; allows an existing **draft** (retry path)
   - Verifies PR: CI passed (both kinds); for **final** also not draft (candidates defer the draft gate — [#902](https://github.com/vig-os/devkit/issues/902)); review state is not checked — the approval gate lives in `promote-release.yml` ([#1504](https://github.com/vig-os/devkit/issues/1504))
   - Records pre-finalization commit for rollback
   - Outputs: PR number, release date, pre-finalization SHA, publish tag metadata

2. **finalize** (skipped if dry-run) - Conditionally updates release branch
   - **Candidate**: No CHANGELOG changes, no sync-issues. Outputs current release branch HEAD SHA.
   - **Final**: Regenerates the bot-entry `#### Dependencies` block inside `[X.Y.Z] - TBD` (`synthesize-bot-changelog --version` — picks up bot PRs merged into the release branch mid-train, [#1423](https://github.com/vig-os/devkit/issues/1423)), sets release date in CHANGELOG (TBD → YYYY-MM-DD), regenerates docs, commits all tracked finalization changes via dynamic file list, refreshes release PR body from finalized changelog content, triggers sync-issues, outputs finalized SHA.
   - After computing `finalize_sha`, checks whether the remote publish tag already points at that SHA (retry path; skips redundant tag push in **publish**).

3. **build-and-test** (matrix: amd64, arm64) - Builds and validates images
   - Builds container image for architecture
   - Runs image tests
   - Runs integration tests
   - Uploads tested image as artifact
   - Fails workflow if any test fails

4. **publish** (runs if all builds/tests pass) - Creates tag and publishes
   - Candidate mode creates and pushes `X.Y.Z-rcN` (next available `N`)
   - Final mode creates and pushes `X.Y.Z` unless the tag already exists at `finalize_sha`
   - Final mode only: creates a **draft** GitHub Release `X.Y.Z` with notes sourced from finalized `CHANGELOG.md`
   - Downloads tested images from artifacts
   - Pushes images to GHCR
   - Creates multi-architecture manifest for computed publish tag
   - Updates `latest` only in final mode
   - Verifies manifests exist

5. **smoke-test** (runs after publish) - Triggers `repository_dispatch` on `vig-os/devkit-smoke-test` (validation repo)
   - Candidate and final modes trigger cross-repository validation `repository_dispatch` with `client_payload[tag]=<publish-tag>`
   - Dispatch failures mark the workflow as failed and create a targeted issue
   - Dispatch failures do **not** rollback branch/tag: publish outputs are already public. Only a **published** GitHub Release locks its tag via **immutable releases**; RC tags in this repo have no release object. Automation still avoids tag deletion (forward-fix policy).

6. **rollback** (runs if validate/finalize/build-and-test/publish fails) - Cleans up partial state
   - Resets release branch to pre-finalization state (best-effort)
   - Does **not** delete tags (forward-fix policy)
   - Creates GitHub issue with failure details and forward-fix guidance

**Manual trigger (for testing):**

```bash
gh workflow run release.yml \
  --ref release/X.Y.Z \
  -f "version=1.0.0" \
  -f "release-kind=final" \
  -f "architectures=amd64,arm64" \
  -f "dry-run=false"

# Dry-run mode (validates without making changes)
gh workflow run release.yml \
  --ref release/X.Y.Z \
  -f "version=1.0.0" \
  -f "release-kind=candidate" \
  -f "dry-run=true"
```

**Key characteristics:**
- Tag created AFTER successful build/test (safer than before)
- Final GitHub Release is a **draft** until a human publishes it from the UI
- The final run requires no approval — its `finalize` pushes would dismiss one anyway (stale-review dismissal); the single human approval is collected before `promote-release.yml` ([#1504](https://github.com/vig-os/devkit/issues/1504))
- Automatic rollback reverts only the run's own finalize commit(s) on the release branch (no-op when finalize never ran; refuses if the branch moved mid-run, #1462); tags are not deleted (forward-fix policy)
- All in one workflow for atomic operation
- Audit trail in GitHub Actions logs
- Dispatch is pinned to `release/X.Y.Z` so candidate/final runs use the release branch workflow definition

#### sync-issues.yml

**Trigger:**
- Scheduled: Daily at midnight UTC
- Manual: `workflow_dispatch`
- Events: Issue/PR creation, update, or closure

**Purpose:** Sync GitHub issues and PRs to markdown files in `.github_data/`

**Usage in release:**
- Automatically triggered by finalize workflow
- Generates PR documentation at release time
- Output files are committed to release branch

**For more details:** See sync-issues workflow documentation

#### sync-main-to-dev.yml (Sync Workflow)

**Trigger:** `push` to `main` branch, or manual `workflow_dispatch`

**Purpose:** Keep dev up to date with main via a PR. Never pushes directly to protected branches.

**Jobs:**

1. **check** -- Early exit if dev already contains all main commits
2. **sync** -- Creates a PR from a disposable `chore/sync-main-to-dev-*` branch into dev:
   - Skips if an open sync PR already exists
   - Cleans up stale sync branches without open PRs
   - Detects merge conflicts via trial merge
   - Creates sync branch from main via API
   - Opens PR to dev (labels `merge-conflict` with resolution instructions if conflicts)
   - Enables auto-merge for conflict-free PRs

**Key characteristics:**
- PR-based: satisfies branch protection rules requiring changes via PR
- No CHANGELOG reset needed: dev already has `## Unreleased` from prepare-release
- Conflict detection: labels PRs with `merge-conflict` and provides resolution instructions
- Stale branch cleanup: removes old sync branches without open PRs
- Auto-merge: enabled for conflict-free PRs

#### ci.yml (CI Workflow)

**Triggers:**
- Pull requests to `dev`, `release/**`, and `main`
- Manual `workflow_dispatch`

**Purpose:** Validate code quality, run tests, check commit messages

**Jobs:**
- Build container image
- Run image tests
- Run integration tests
- Run project checks (linters, CHANGELOG validation, commit message format)

**Note:** CI runs on pull requests to release branches. Combined with the finalize workflow, this provides multiple validation gates:
- PR to release branch: CI validates changes before merge
- finalize workflow: Validates prerequisites before finalization, then rebuilds before publishing


---

## Related documentation

- **[Downstream release workflows](DOWNSTREAM_RELEASE.md)** — release process for **consumer projects** that deploy templates from `assets/workspace/` (prepare-release, release orchestration, extension hook, publish). This guide does not duplicate that material.
- **[Data release lane](DATA_RELEASE.md)** — opt-in second release train for CalVer **dataset** artefacts (`data-YYYY.M.MICRO`), independent of the code train documented above. Reuses the Release App but shares no tag, approval or seal ([#1754](https://github.com/vig-os/devkit/issues/1754)).
- **[Cross-repo release validation gate](CROSS_REPO_RELEASE_GATE.md)** — contract between this repo’s `release.yml` and `vig-os/devkit-smoke-test` (`repository_dispatch`, RC/final gates).

## QMS and Compliance

### Traceability

The release process provides traceability for quality management:

- **Configuration Identification:**
  - Version tags (X.Y.Z) uniquely identify each release
  - CHANGELOG documents all changes with issue references
  - Container image tags correspond to git tags

- **Change Control:**
  - All changes tracked via GitHub issues
  - Issue references in commits (`Refs: #N`)
  - PR documentation synced to repository
  - Traceability from requirement → implementation → test

- **Release Archive:**
  - Git tags mark approved releases
  - CHANGELOG provides change history
  - Container images published to GHCR
  - PR documentation in `.github_data/pull-requests/`

### QMS Documentation

QMS documentation (baselines, configuration management records, etc.) is managed separately by the organization-wide QMS repository.

The release process provides the necessary artifacts for QMS documentation:
- Release tags with complete source code
- CHANGELOG with all changes
- PR documentation with review evidence
- Published container images with digests
- Commit history with issue traceability

---

## Troubleshooting

### Common Issues

#### "CHANGELOG validation failed" (in validate job)

**Cause:** No Unreleased section or it's empty in CHANGELOG.md

**Solution:**

```bash
# Add changes to CHANGELOG Unreleased section
vim CHANGELOG.md

# Verify locally
uv run python scripts/prepare-changelog.py validate CHANGELOG.md
```

#### "[X.Y.Z] - TBD section is empty (nothing to release)" (in release.yml validate)

**Cause:** The release branch was cut by the [hotfix lane](#hotfix-lane-patch-release-cut-from-main), whose seeded `## [X.Y.Z] - TBD` section is empty until the fix PR fills it.

**Solution:** Add the changelog entry for the fix to `## [X.Y.Z] - TBD` on `release/X.Y.Z` (in the bugfix PR, or a follow-up PR to the release branch), then re-dispatch.

#### sync-main-to-dev PR conflicts on CHANGELOG.md after a hotfix

**Cause:** Expected. The hotfix section was authored off `main`, so `dev` (when ahead) has no shared freeze commit to merge through.

**Solution:** Follow the resolution recipe in the [hotfix lane](#hotfix-lane-patch-release-cut-from-main) section: keep `dev`'s `## Unreleased`, insert `main`'s dated section beneath it, regenerate the mirror, push to the sync branch.

#### "Release branch not found"

**Cause:** You need to run `just prepare-release X.Y.Z` first

**Solution:**

```bash
# Create the release branch
just prepare-release X.Y.Z

# Review and test the release
git checkout release/X.Y.Z

# Then trigger finalization
just finalize-release X.Y.Z
```

#### "PR is still in draft status"

**Cause:** The **final** release PR hasn't been marked as ready for review. (Candidates don't hit this — they defer the draft gate; see [#902](https://github.com/vig-os/devkit/issues/902).)

**Solution:**

```bash
# Mark PR as ready
gh pr ready <PR_NUMBER>

# Or manually via GitHub UI
# Navigate to PR → Click "Ready for review" button
```

#### "PR is not approved" (promote-release)

**Cause:** `promote-release.yml` — both its `validate` and `merge` jobs — requires a live approval on the release PR; this is the cycle's single human approval ([#1504](https://github.com/vig-os/devkit/issues/1504)). `release.yml` never checks review state. A previously granted approval is dismissed by **any** push to the release branch (org-wide stale-review dismissal).

**Solution:**

```bash
# Approve (must be a human account other than the PR author),
# then re-dispatch promote
gh -R vig-os/devkit pr review <PR_NUMBER> --approve
```

#### "would move :latest backwards" (promote-release)

**Cause:** the `validate` job compares the version against the highest published final GitHub Release — the version `:latest` currently follows — and refuses a lower one before anything is published ([#1626](https://github.com/vig-os/devkit/issues/1626)). This only happens when two trains coexisted (a `release/*` branch created by hand around the single-train refusals) and the higher one promoted first; the lower train predates that release.

**Solution:** abandon the stale train (`just abandon-release X.Y.Z`) and re-cut the fix as the next patch of the published line (`just prepare-hotfix`). Do not delete the published release to make room — releases are immutable org-wide.

#### "CI checks have failed"

**Cause:** Tests failed on the release branch

**Solution:**

```bash
# Check CI status
gh pr checks <PR_NUMBER>

# View workflow details
gh run list --branch release/X.Y.Z

# Fix issues via bugfix branches
git checkout -b bugfix/N-fix-description release/X.Y.Z
# make fixes...
git push origin bugfix/N-fix-description
gh pr create --base release/X.Y.Z --head bugfix/N-fix-description
```

#### "Release workflow failed - automatic rollback created"

**Cause:** Build, test, or publish job failed during the workflow

**Solution:**

```bash
# Review the failure
gh run list --workflow release.yml --limit 1
gh run view <RUN_ID> --log

# Check the automatic rollback issue
gh issue list --label release

# Fix the issue on the release branch
git checkout release/X.Y.Z
git pull origin release/X.Y.Z
# make fixes...
git push origin release/X.Y.Z

# Re-run the workflow
just finalize-release X.Y.Z
```

#### "Sync-issues workflow timed out"

**Cause:** sync-issues didn't complete within 120 seconds

**Solution:**

```bash
# Check sync-issues status
gh run list --workflow sync-issues.yml --limit 1
gh run view <RUN_ID>

# If it completed successfully, the next finalize-release attempt should work
# If it failed, check the sync-issues workflow logs and fix the issue
```

#### "Tag already exists" / wrong tag target

**Cause:** A previous run pushed the tag, or the tag points at a different commit than the current finalized release.

**Solution:**

- If the tag already points at the **same** finalized commit, re-run `just finalize-release <VERSION>`: the workflow skips re-pushing the tag and can complete the draft release step.
- If the tag points at the **wrong** commit, do **not** delete or move the tag when GitHub blocks it (published **immutable release** for that tag, or a restrictive **tag ruleset**)—publish a **new release candidate** with fixes, then run the final release again when ready.
- For a mistaken **draft** GitHub Release only, you may edit or delete the draft from the Releases UI per repository policy.

### Recovery Procedures

#### Abort Release After prepare-release

```bash
# Delete release branch
git push origin --delete release/X.Y.Z
git branch -D release/X.Y.Z

# Close PR
gh pr close <PR_NUMBER>
```

#### Recovering a manually merged release PR

Don't merge the release PR by hand; let `promote-release` merge it after validation.
If it happened, dispatch promote-release from main or dev, even if the release
branch was deleted:

```bash
gh workflow run promote-release.yml --ref dev -f version=X.Y.Z
```

Recovery requires exactly one merged release PR, approval on its final head,
and both its merge commit and the release tag to be ancestors of main.
Closed unmerged or ambiguous PRs are refused. All other promotion checks still
apply. The merge job reports who merged the PR and when, skips the duplicate
merge, and succeeds so cleanup runs.

#### Abandoning a Finalized Release (before promote)

Rejecting a release at the promote gate — after finalize has already created
the `X.Y.Z` tag and the draft GitHub Release — has a first-class path
([#1504](https://github.com/vig-os/devkit/issues/1504)):

```bash
just abandon-release X.Y.Z
```

This dispatches `abandon-release.yml`, which (as the Release App, the same
tag-ruleset-bypass machinery as promote's RC prune) deletes the **draft**
GitHub Release by id, deletes the `X.Y.Z` tag, closes the release PR with an
audit comment, and deletes `release/X.Y.Z`. Every step is idempotent, so a
partially failed run is simply re-dispatched. The version number remains
available for a re-cut.

For a regular gitflow train, abandon also runs `prepare-changelog unfreeze X.Y.Z`
on dev, merging the pending `## [X.Y.Z] - TBD` entries into Unreleased by
category, retaining entry order and removing duplicate entries. It re-syncs the
workspace mirror and commits both files through the same signed, verified
Commit App API path as prepare-release. Both workflows capture the checkout SHA
immediately after checkout and pass it as `BASE_SHA`: the API commit uses that
parent and a non-forced ref update. If dev advances concurrently, the update
fails instead of overwriting entries; rerun abandonment from a fresh checkout.
Missing sections are a no-op, including re-runs and hotfix trains, which never
froze dev. A dated release section is refused with a non-zero exit code.
Repeated categories are combined and entries keep blank-line separation. The
command preserves LF or CRLF line endings and leaves other release sections
unchanged. Bullets outside recognised categories, unknown headings, and prose
or comments before categories or their entries fail without rewriting the file.
Correct the reported section layout and rerun abandon. Consumer gitflow
workflows use the same command; trunk workflows skip dev restoration.

```bash
uv run prepare-changelog unfreeze X.Y.Z [CHANGELOG.md]
```

**Draft-only, enforced server-side:** the workflow hard-refuses when the
`X.Y.Z` Release is already **published** — deleting a published release
tombstones its tag name permanently (see
[Restarting a Finalized Release](#restarting-a-finalized-release--the-point-of-no-return)).
Past that point, fix forward instead. RC tags and GHCR RC images are *not*
pruned by abandon; a re-cut of the same version reclaims them at its promote.

#### If Release Workflow Fails (Automatic Rollback)

The workflow automatically performs rollback on failure:

```bash
# 1. Check the failure
gh run list --workflow release.yml --limit 1
gh run view <RUN_ID> --log

# 2. Find the created issue
gh issue list --label release

# 3. Examine what was rolled back (issue will document this)
# The workflow automatically:
#   - Reverted this run's finalize commit(s) only — no-op when finalize never
#     ran; refuses (loud step failure) if the branch moved during the run (#1462)
#   - Left any pushed tags in place (forward-fix policy)
#   - Created this issue for investigation

# 4. Fix the underlying issue on the release branch
git checkout release/X.Y.Z
git pull origin release/X.Y.Z

# Make necessary fixes...
git add .
git commit -m "fix: address release issue

Refs: #<ISSUE_NUMBER>"
git push origin release/X.Y.Z

# 5. Re-run the workflow (or publish a new RC first if the tag already exists at the wrong commit)
just finalize-release X.Y.Z
```

#### Manual Rollback (If Needed)

In rare cases where the automatic rollback didn't work:

```bash
# Reset release branch to pre-finalization state
PRE_SHA="<pre_finalize_sha>"  # From workflow logs
git fetch origin
git checkout release/X.Y.Z
git reset --hard $PRE_SHA
git push --force-with-lease origin release/X.Y.Z

# Do not delete or force-move release tags when a tag ruleset or published immutable release blocks it.
# Fix forward with a new RC, then re-run the final workflow when ready.
just finalize-release X.Y.Z
```

#### Restarting a Finalized Release — the Point of No Return

Sometimes a finalize needs to be restarted from scratch (e.g. a bad finalized
commit discovered late), which means deleting the release objects the previous
attempt created so the pipeline can re-run. **Whether that is safe depends
entirely on draft status** (see
[Immutable releases, tag rulesets, and forward-fix policy](#immutable-releases-tag-rulesets-and-forward-fix-policy)):

- **Restarts are cheap only while every GitHub Release object in the pipeline —
  this repo's draft release AND `devkit-smoke-test`'s — is still a draft.**
  Drafts never tombstone; deleting them is always safe. For this repo's side,
  `just abandon-release X.Y.Z` is the packaged form of that deletion
  ([Abandoning a Finalized Release](#abandoning-a-finalized-release-before-promote)).
- **The point of no return is the moment `devkit-smoke-test` publishes its
  final release for `X.Y.Z`.** From then on the version is committed: a restart
  requires deleting a *published* release, which permanently tombstones the tag
  name. The smoke-test can never re-publish that version (`GH013`), so the
  promote gate becomes unpassable and the train is stuck.
- **Restarting past the point of no return means burning the version.** The
  only way forward is to re-cut the identical, already-validated content as the
  next patch version (`X.Y.Z+1`) and run the train again — as happened with the
  1.5.0 ghost, re-released as 1.5.1
  ([#1301](https://github.com/vig-os/devkit/issues/1301),
  [#1311](https://github.com/vig-os/devkit/pull/1311)).

Before restarting, check both repos:

```bash
# Both must report isDraft: true (or no release at all) for a restart to be free
gh release view X.Y.Z --repo vig-os/devkit --json isDraft
gh release view X.Y.Z --repo vig-os/devkit-smoke-test --json isDraft
```

If either release is already **published**, do not restart — fix forward
(new RC → final), or accept burning the version and re-cut it as `X.Y.Z+1`.

---

## Best Practices

### Release Timing

- **Feature Freeze:** Stop merging features to dev ~1 week before release
- **Bug Fix Only:** Only critical fixes on release branch
- **Release Date:** Set when actually releasing (in finalize-release)

### Version Numbering

Follow [Semantic Versioning 2.0.0](https://semver.org/):

- **MAJOR (X.0.0):** Breaking changes, incompatible API changes
- **MINOR (X.Y.0):** New features, backward-compatible
- **PATCH (X.Y.Z):** Bug fixes, backward-compatible

### CHANGELOG Maintenance

- Update during development, not at release time
- Each feature/fix PR should update CHANGELOG
- On `dev` and feature branches: edit `## Unreleased`
- On `release/*` branches: edit `## [X.Y.Z] - TBD` (the empty `## Unreleased` above it belongs to the next cycle — leave it alone)
- Use clear, user-facing language
- Include issue references: `([#N](link))`
- Group by type: Added, Changed, Fixed, Removed, etc.

### Communication

- Announce release preparation in team channels
- Share PR URL for review
- Notify when release is published
- Document any known issues or migration notes

---

## References

- [CHANGELOG Format](../CHANGELOG.md) - Keep a Changelog standard
- [Commit Message Standard](COMMIT_MESSAGE_STANDARD.md) - Commit format and validation
- [Downstream Release Workflows](DOWNSTREAM_RELEASE.md) - Release process for consumer projects using `assets/workspace/` templates (not this repo’s pipeline)
- [Branch Naming Rules](../.claude/skills/branch-naming/SKILL.md) - Topic branch conventions
- [IEC 62304](https://www.iso.org/standard/38421.html) - Medical device software lifecycle
- [Semantic Versioning](https://semver.org/) - Version numbering scheme
