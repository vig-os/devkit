---
type: issue
state: open
created: 2026-12-09T11:22:02Z
updated: 2026-12-09T11:22:02Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2203
comments: 0
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-09T14:36:06.601Z
---

# [Issue 2203]: [renovate.json template: placeholder never repaired, no nix manager, tag-pinned and private flake inputs never bumped](https://github.com/vig-os/devkit/issues/2203)

## Summary

In a direnv/both consumer whose first scaffold had no git origin, devkit's Renovate setup silently watches nothing in the Nix layer, and nothing reports it. Found in MorePET/sicr (devkit 1.20.0, `DEVKIT_MODE=both`, private repo, private flake inputs); measured with Renovate 44.247.1 on 2026-12-09. Related: #2094 item 3 (the placeholder in `.vig-os`) and #1855 (managers missing from the template).

## Findings

### 1. The `OWNER/REPO` placeholder in `renovate.json` is never repaired

`install.sh` resolves `GITHUB_REPOSITORY` as `--repo` > `DEVKIT_REPO` > git origin > `OWNER/REPO` (install.sh ~L792–809). It writes `github>OWNER/REPO//.github/renovate-default` into `renovate.json` when the repo has no origin at the first scaffold.

Since L709–711 the manifest heals itself: a persisted `OWNER/REPO` no longer masks a later origin, and sicr's `.vig-os` now reads `DEVKIT_REPO=MorePET/sicr`.

But `renovate.json` is consumer-owned (init-workspace.sh: "preserved and untouched"), so the placeholder `extends` stays forever. `renovate-validate.yml` isn't scaffolded to consumers, and devkit's own copy excludes the template file, so nothing ever flags it.

**Ask:** on upgrade, when the preserved `renovate.json` still contains the literal `github>OWNER/REPO//` and `GITHUB_REPOSITORY` now resolves, rewrite that one string, or at least print a loud notice. Optionally, scaffold `renovate-validate.yml` to consumers.

(Not verified: what the hosted app does with the unresolvable preset. In sicr's case the app was not installed on the org at all, which hid the problem.)

### 2. The template has no `nix` manager

The scaffolded `enabledManagers` is `github-actions, pep621, npm, cargo`. For `DEVKIT_MODE=direnv|both`, `flake.lock` is the main dependency surface, and it's never watched. devkit's own `renovate.json` enables `nix` + `custom.regex`; consumers get neither.

**Ask:** in direnv/both, ship `"nix"` in `enabledManagers` with `"nix": {"enabled": true}` (it is beta and opt-in upstream). The preset's weekly `lockFileMaintenance` then covers `flake.lock`.

### 3. The nix manager never moves a tag written in `flake.nix`

Measured with `--platform=local --dry-run=lookup`. Inputs `github:numtide/flake-utils/v1.0.0`, `github:MorePET/hpc-submit/v0.1.0` and `git+ssh://…/hpc-submit?ref=refs/tags/v0.1.0` all came back from the nix manager (git-refs datasource) as `versioning: git, updates: []`, even though v0.2.0 exists. The manager only refreshes `flake.lock` digests and follows nixpkgs branches.

A regex manager with `datasource: github-tags` does propose the bump:
```json
{ "customType": "regex",
  "managerFilePatterns": ["/(^|/)flake\\.nix$/"],
  "matchStrings": [
    "\"git\\+(?:ssh|https)://(?:git@)?github\\.com/(?<depName>[\\w.-]+/[\\w.-]+?)(?:\\.git)?\\?ref=refs/tags/(?<currentValue>v?\\d+\\.\\d+\\.\\d+)\"",
    "\"github:(?<depName>[\\w.-]+/[\\w.-]+)(?:/|\\?ref=)(?<currentValue>v?\\d+\\.\\d+\\.\\d+)\"" ],
  "datasourceTemplate": "github-tags" }
```
Result: `MorePET/hpc-submit v0.1.0 → v0.2.0` and `vig-os/devkit 1.19.0 → 1.20.0`; `renovate-config-validator --strict` passes.

A regex bump leaves `flake.lock` stale, so it needs `postUpgradeTasks: ["nix flake lock"]`. That works only for self-hosted Renovate with `allowedCommands`. The devkit pin itself should stay with `devkit-upgrade.yml` (`DEVKIT_FLAKE_PIN_ADVANCE`): `matchDepNames: ["vig-os/devkit"], enabled: false`.

**Ask:** ship this regex manager, the devkit exclusion and `build(nix)` commit types in the template for direnv/both.

### 4. Private flake inputs over `git+ssh` need a self-hosted path

Private inputs are commonly `git+ssh` (nix has no GitHub token by default). Renovate's nix manager reports `releases: []` for them, and the hosted app can't relock them: it has no SSH key and runs no `postUpgradeTasks`.

What works, measured: `nix flake lock` with ssh disabled (`GIT_SSH_COMMAND=false`) plus `git config url."https://x-access-token:<app token>@github.com/".insteadOf ssh://git@github.com/` relocks the private input at the new tag, and the URL in `flake.nix` stays `git+ssh` for people. sicr now runs Renovate as a scheduled workflow:
- `actions/create-github-app-token` scoped to the repo plus its private inputs;
- `cachix/install-nix-action`;
- the insteadOf rewrite, with the token only in a 0600 file under `RUNNER_TEMP` and in the environment;
- `nix run --inputs-from . nixpkgs#renovate` with `RENOVATE_ALLOWED_COMMANDS='["^nix flake lock$"]'` and `RENOVATE_PLATFORM_COMMIT=enabled`, so commits are `…[bot]` and the commit gate's bot exemption applies.

Reference implementation: MorePET/sicr#35 (issue MorePET/sicr#34).

**Ask:** consider an opt-in scaffolded `renovate.yml` for consumers whose flake has private inputs, or document the pattern.

## Acceptance (suggested)

- [ ] An upgrade over a preserved `renovate.json` containing `github>OWNER/REPO//` fixes it, or warns, once the origin resolves.
- [ ] direnv/both scaffolds enable `nix` plus the tag regex manager, exclude the devkit pin, and use `build(nix)`.
- [ ] A bats test: a consumer `flake.nix` with a `?ref=refs/tags/vX` input is matched by the template regex.
