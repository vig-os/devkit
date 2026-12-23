---
type: issue
state: open
created: 2026-12-22T15:55:19Z
updated: 2026-12-22T15:55:19Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2208
comments: 0
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-23T08:37:06.310Z
---

# [Issue 2208]: [validate-commit-range: explicit grandfathered-SHA list for long-lived integration branches](https://github.com/vig-os/devkit/issues/2208)

## Problem

`validate-commit-range`, used by the consumer `ci.yml` "Commit Messages" job, validates every commit in `merge-base(base)..head`. Its only exclusion is `--exclude-reachable origin/main` (#1149).

A long-lived integration branch is gated twice: once by the PR into the integration branch, and again by the integration-to-main PR. If commits get into that branch without the commit-msg hook (in exo-pet/exo-fleet, delegate commits that skipped it, missing the `Refs:` line), they turn the main PR's "Commit Messages" check red permanently. A downstream CI gate that reads every check run on the commit then blocks deploys.

The only way to fix it today is to rewrite the shared branch's history. We did that in exo-pet/exo-fleet#1512: five message-only rewords plus a force-push, with identical trees. That changes every later SHA and makes open branches rebase.

## Proposal

Add an explicit, reviewable grandfather list:

- `validate-commit-range --grandfathered FILE`. FILE lists one full SHA per line, each with a reason and a date, for example `68d67c94… 2026-12-22 missing Refs (exo-fleet#1512)`.
- A scaffolded, project-owned `.github/commit-grandfathered.txt`. It is not scaffold-managed, so editing it does not trip Scaffold Drift.
- Only exact full SHAs are accepted, never ranges or globs. A listed SHA that is not in the range is a warning, so stale entries surface.
- The job prints which commits were skipped, so a grandfathered skip is visible in the log.

## Acceptance

- A range containing a listed bad commit passes and logs the skip. An unlisted bad commit still fails.
- The consumer `ci.yml` passes `--grandfathered` when the file exists.

Refs: exo-pet/exo-fleet#1512, vig-os/devkit#1149, vig-os/devkit#2064

