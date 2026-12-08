---
type: issue
state: open
created: 2026-12-08T08:43:07Z
updated: 2026-12-08T08:43:07Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2189
comments: 0
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-08T13:01:31.113Z
---

# [Issue 2189]: [install.sh: normalise or reject a leading-v DEVKIT_VERSION pin, and warn when --version masks a bad pin](https://github.com/vig-os/devkit/issues/2189)

Follow-up from the review of #2188 (#2139). Not a 2.0.0 blocker: it fails safely, before any write.
- A `.vig-os` pin such as `v1.7.0` passes the charset check, but devkit publishes bare `X.Y.Z` tags (docs/DOWNSTREAM_RELEASE.md). The install then fails late with "Failed to pull image …:v1.7.0 / Check your internet connection". Fix: strip the `v` with the existing `normalize_release_ref` (or reject it with a clear message) in `apply_manifest_pin`, with a test.
- When `--version` is given, a malformed pin is ignored silently. Print a one-line warning that `.vig-os` holds an invalid pin.
- Pre-existing: an explicit `--version` isn't checked against the tag charset in container mode.

Refs #2139
