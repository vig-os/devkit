---
name: harness_premortem
description: Harness premortem pass — before an item or ADR is implemented, a fresh reviewer tries to break the design; its findings go to triage and its open questions to the owner. Mechanics only; the procedure is the repo's operating model.
---
<!-- Managed by vigOS devkit — regenerated on upgrade; local edits are lost. -->
<!-- Customize in justfile.project. Bugs / missing tools: https://github.com/vig-os/devkit/issues -->

# Premortem (harness pass)

The procedure is this repository's: read `docs/process/operating-model.md`
first; where it and this skill differ, it wins. This skill holds only the
mechanics. A number is cited as `harness.yaml: <key>`; read its value in
`docs/process/harness.yaml`, never from here.

## Steps

1. **Brief a fresh reviewer**, an agent that did not write the design. Give
   it the item keys or the ADR, the paths they own and the question "how does
   this fail?", not your conclusion.
2. **Sort its output.**
   - A defect or a risk is a finding for the `harness_triage` pass, with
     `found_in` set to the `[[key]]` it was found in.
   - A question is judged `owner_question.derivable`, with the inputs
     `question` and `principles` (the operating model's principles and the
     governing ADRs). `derivable` you answer and record in the item or the
     ADR; `not_derivable` escalates to the owner's question batch.
3. **Record the outcome** in the design itself: an ADR that changes before it
   is accepted, or the item's `summary`. An accepted ADR changes only under
   `harness.yaml: adr.amendment_heading`.

The call itself: [calling the fast judge](../harness_lead/judge.md).

## Events to expect

`harness.judge` from every call, and `harness.refcheck` once the changed
design is checked with `just harness-check <base>`.
