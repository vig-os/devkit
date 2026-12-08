---
name: harness_tuning
description: Harness tuning pass — reads the events of the last merged PRs against the error budget and proposes a change to harness.yaml for the owner, with the harness version bump. Mechanics only; the procedure is the repo's operating model.
---
<!-- Managed by vigOS devkit — regenerated on upgrade; local edits are lost. -->
<!-- Customize in justfile.project. Bugs / missing tools: https://github.com/vig-os/devkit/issues -->

# Tuning (harness pass)

The procedure is this repository's: read `docs/process/operating-model.md`
first; where it and this skill differ, it wins. This skill holds only the
mechanics. A number is cited as `harness.yaml: <key>`; read its value in
`docs/process/harness.yaml`, never from here.

## Input

The events of the last `harness.yaml: tuning.window_prs` merged PRs in
`.harness/events.jsonl` (or the consumer's Collector store):
`harness.prcheck` failures by rule, `harness.ci_local` step durations,
`harness.land` outcomes and gate waits, `harness.deliver` outcomes, and
`harness.judge` with its verdicts. With fewer than
`harness.yaml: tuning.min_samples` records behind a figure, propose nothing
for it.

Every record carries `harness.version` and `harness.files_hash`: compare
figures only across records of the same harness version.

## Steps

1. **Measure** against `harness.yaml: error_budget` (change failure rate,
   rework rate), `harness.yaml: budget` and `harness.yaml:
   batch.gate_target_minutes`.
2. **Propose** a change to `docs/process/harness.yaml` or
   `docs/process/operating-model.md`, with the figure that motivates it. Who
   approves it is the operating model's to say.
3. **Bump the harness version** with the change: `harness.yaml: version` and
   a `harness.yaml: changelog` line, by the rule in the comment above
   `version` in `harness.yaml`. Both files are in the default
   `harness.yaml: harness_files`, so every event after the change carries the
   new version and files hash.
4. **Check** with `just harness-check <base>`.

A judgment type whose verdicts show it often wrong is a finding for the
consumer's `harness.yaml: judge.types` confidence override, not a relabel.

## Events to expect

`harness.refcheck` from the check. The pass emits no event of its own.
