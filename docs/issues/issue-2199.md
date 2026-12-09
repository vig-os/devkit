---
type: issue
state: open
created: 2026-12-08T13:45:51Z
updated: 2026-12-08T13:45:51Z
author: vig-os-release-app[bot]
author_url: https://github.com/vig-os-release-app[bot]
url: https://github.com/vig-os/devkit/issues/2199
comments: 0
labels: bug
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-09T14:36:09.175Z
---

# [Issue 2199]: [Smoke-test dispatch failed for 2.0.0-rc2](https://github.com/vig-os/devkit/issues/2199)

Smoke-test dispatch failed while orchestrating downstream release validation.

## Dispatch metadata
- tag: `2.0.0-rc2`
- release_kind: `candidate`
- source_repo: `vig-os/devkit`
- source_workflow: `Release`
- source_run_id: `48064620172`
- source_run_url: https://github.com/vig-os/devkit/actions/runs/48064620172
- source_sha: `e98acf039ef26d9f9fcb334dac2692e037d9c1c5`
- correlation_id: `vig-os/devkit:48064620172:2.0.0-rc2`

## Workflow context
- downstream workflow run: https://github.com/vig-os/devkit-smoke-test/actions/runs/48066980327
- deploy PR: https://github.com/vig-os/devkit-smoke-test/pull/483
- release PR: https://github.com/vig-os/devkit-smoke-test/pull/484

## Job results
- validate: `success`
- deploy: `success`
- wait-deploy-merge: `success`
- cleanup-release: `success`
- trigger-prepare-release: `success`
- ready-release-pr: `success`
- trigger-release: `failure`
- wait-release-pr-ci: `skipped`
- trigger-promote-release: `skipped`
- summary: `failure`

## Manual cleanup guidance
- Inspect deploy/release PRs and workflow logs before retrying.
- If needed, close stale release PRs and delete stale `release/<version>` branch.
- Do not rewrite or delete **published** GitHub Releases (or their linked tags when **immutable releases** are enabled) to retry the same version; bare git tags without a published release are not locked by that feature unless a tag ruleset applies.
- After fixing the root cause upstream, publish a **new** RC tag (or a new final attempt only after branch/tag state matches your release policy), then rely on a fresh dispatch.
