---
type: issue
state: open
created: 2026-12-06T21:44:47Z
updated: 2026-12-06T21:44:47Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2119
comments: 0
labels: feature
assignees: none
milestone: none
projects: none
parent: 2117
children: none
synced: 2026-12-07T11:17:34.547Z
---

# [Issue 2119]: [harness: telemetry event schema and emitter (.harness/events.jsonl, optional OTLP)](https://github.com/vig-os/devkit/issues/2119)

Part of #2117, implementing the ADR (see the sibling ADR issue). An event schema plus a vig_utils emitter. Resource attributes: repo, harness.version, devkit.version, role, lane. Events go to a git-excluded `.harness/events.jsonl`, or to OTLP when an endpoint is set. Aggregates only: no content, no personal data.

Refs: #2117
