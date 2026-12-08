---
name: harness_postmortem
description: Harness postmortem pass — after a red delivery, a rework or an escaped defect, reads the PR's gate and land events and hands the causes to triage. Mechanics only; the procedure is the repo's operating model.
---
<!-- Managed by vigOS devkit — regenerated on upgrade; local edits are lost. -->
<!-- Customize in justfile.project. Bugs / missing tools: https://github.com/vig-os/devkit/issues -->

# Postmortem (harness pass)

The procedure is this repository's: read `docs/process/operating-model.md`
first; where it and this skill differ, it wins. This skill holds only the
mechanics. A number is cited as `harness.yaml: <key>`; read its value in
`docs/process/harness.yaml`, never from here.

## Input: the events

Every guard and gate appends one OTLP/JSON line to `.harness/events.jsonl` at
the repository root (git-excluded). For one PR, read the records whose
`eventName` is `harness.prcheck`, `harness.ci_local` or `harness.land` and
whose `pr` attribute is its number, and the `harness.deliver` record whose
`sha` is its merge SHA. They hold outcomes, durations and rule ids, never
text: the why is in the PR, its review and its gate logs.

## Steps

1. **Reconstruct** what the gate saw at the head that landed: which contexts
   passed, which rules ran, what the delivery reported.
2. **Name the cause** as a missing test, a missing rule, a gap in the
   design, or a procedure step that did not run.
3. **Hand over.** Each cause is a finding for the `harness_triage` pass with
   `found_in` set to `#<pr>`. A procedure cause is also input for the
   `harness_tuning` pass.

Reading a gate log rather than an exit code: judge `gate_log.failed` (input
`log`); `passed` always escalates to you. The call itself:
[calling the fast judge](../harness_lead/judge.md).

## Events to expect

`harness.judge` from every call. The pass emits no event of its own.
