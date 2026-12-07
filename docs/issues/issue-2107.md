---
type: issue
state: open
created: 2026-12-05T18:50:06Z
updated: 2026-12-05T18:50:06Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2107
comments: 0
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-06T10:09:46.260Z
---

# [Issue 2107]: [validate-commit-msg: Refs policy=optional still rejects a Refs line that cites non-issue tracking keys ([[key]])](https://github.com/vig-os/devkit/issues/2107)

Repo scaffolded with DEVKIT_REFS_POLICY=optional (solo profile) whose tracking lives in YAML with keys cited as `[[key]]` (no GitHub issues yet).

Commit body `Refs: [[dec-clustering]] ...` → validate-commit-msg fails: "Refs line must contain at least one reference. Accepted: issue numbers (#36), REQ-..., RISK-..., SOP-...".

Workaround: omit Refs, put keys in a free-text `Tracking:` line. Ask: either accept a configurable reference pattern (e.g. `\[\[[a-z0-9-]+\]\]`) or document the workaround for optional-refs consumers. Related: #1830 (cross-repo refs), #1633.
