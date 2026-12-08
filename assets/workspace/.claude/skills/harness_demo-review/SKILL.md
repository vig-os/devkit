---
name: harness_demo-review
description: Harness demo-review pass — decides whether a PR is on the demo path and, when it is, runs the demo against its head and hands what breaks to triage. Mechanics only; the procedure is the repo's operating model.
---
<!-- Managed by vigOS devkit — regenerated on upgrade; local edits are lost. -->
<!-- Customize in justfile.project. Bugs / missing tools: https://github.com/vig-os/devkit/issues -->

# Demo review (harness pass)

The procedure is this repository's: read `docs/process/operating-model.md`
first; where it and this skill differ, it wins. This skill holds only the
mechanics. A number is cited as `harness.yaml: <key>`; read its value in
`docs/process/harness.yaml`, never from here.

## Steps

1. **Select.** Judge `pr.on_demo_path` with the inputs `pr` (the PR's title,
   summary and changed paths) and `demo_path` (the demo path as the operating
   model describes it). `off_path` ends the pass for this PR.
2. **Run the demo** the operating model describes, against the PR's exact
   head SHA, in a clean checkout of that SHA, never in your working tree.
3. **Hand over.** Every break is a finding for the `harness_triage` pass,
   with `found_in` set to `#<pr>`. Nothing is filed from here.

The call itself: [calling the fast judge](../harness_lead/judge.md). Once the
demo has run, give the call its verdict: `on_path` was `right` when the PR
changed what the demo showed.

## Events to expect

`harness.judge` from the selection call and `harness.judge.verdict` from the
verdict.
