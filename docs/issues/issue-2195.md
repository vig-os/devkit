---
type: issue
state: open
created: 2026-12-08T12:19:04Z
updated: 2026-12-08T12:19:04Z
author: vig-os-release-app[bot]
author_url: https://github.com/vig-os-release-app[bot]
url: https://github.com/vig-os/devkit/issues/2195
comments: 0
labels: bug
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-08T13:01:30.091Z
---

# [Issue 2195]: [Smoke-test dispatch failed for 2.0.0-rc1](https://github.com/vig-os/devkit/issues/2195)

Smoke-test dispatch failed while orchestrating downstream release validation.

## Dispatch metadata
- tag: `2.0.0-rc1`
- release_kind: `candidate`
- source_repo: `vig-os/devkit`
- source_workflow: `Release`
- source_run_id: `48055115982`
- source_run_url: https://github.com/vig-os/devkit/actions/runs/48055115982
- source_sha: `ee330e87925c59c93e20d3472e26114902e9a3e0`
- correlation_id: `vig-os/devkit:48055115982:2.0.0-rc1`

## Workflow context
- downstream workflow run: https://github.com/vig-os/devkit-smoke-test/actions/runs/48057888655
- deploy PR: https://github.com/vig-os/devkit-smoke-test/pull/482
- release PR: not created

## Job results
- validate: `success`
- deploy: `success`
- wait-deploy-merge: `failure`
- cleanup-release: `skipped`
- trigger-prepare-release: `skipped`
- ready-release-pr: `skipped`
- trigger-release: `skipped`
- wait-release-pr-ci: `skipped`
- trigger-promote-release: `skipped`
- summary: `failure`

## Manual cleanup guidance
- Inspect deploy/release PRs and workflow logs before retrying.
- If needed, close stale release PRs and delete stale `release/<version>` branch.
- Do not rewrite or delete **published** GitHub Releases (or their linked tags when **immutable releases** are enabled) to retry the same version; bare git tags without a published release are not locked by that feature unless a tag ruleset applies.
- After fixing the root cause upstream, publish a **new** RC tag (or a new final attempt only after branch/tag state matches your release policy), then rely on a fresh dispatch.
