<!-- Managed by vigOS devkit — regenerated on upgrade; local edits are lost. -->
<!-- Customize in justfile.project. Bugs / missing tools: https://github.com/vig-os/devkit/issues -->

# Calling the fast judge

The mechanics every `harness_*` skill uses for a cheap classification
(ADR-harness §4). The judgment types, their labels and their stakes are
devkit's; `harness.yaml: judge` holds the provider, the samples and the
confidence floor.

1. **Prepare.** `harness judge prepare <type> --input <name>=@<file>`, one
   `--input` per input of the type. It prints JSON: `call_id`, `use_case`,
   `kind`, `labels`, `haiku_samples` and the rendered `prompt`. Keep the
   inputs in files; they never leave this process and are never logged.
2. **Resolve the provider.** `harness.yaml: judge.provider` is `auto` unless
   the consumer pinned one. A pinned provider you cannot reach is an error:
   stop and report it, never substitute another. For `auto`, take the first
   that is available in this session:
   - `s1`: the s1 MCP tools are present. Call `s1_decide` with the prompt
     and `use_case` passed through. A `yes_no` type is a `noul` question
     whose yes is the first of `labels` and whose no is the second; a
     `choice` or `score` type passes `labels` as its options.
   - `haiku`: a subagent on the `haiku` model, given the prompt exactly,
     run `haiku_samples` times independently.
   - `self`: judge it yourself from the prompt.
3. **Record.** `harness judge record --call-id <id> --provider <provider>`
   with `--label <label>` (plus, for s1, `--p` and `--provider-call-id`
   when s1 returned a call id) or `--samples a,b,c` for haiku. For s1, `--p`
   is `p_yes` for a `yes_no` type, whichever label you record (`record`
   inverts it for the no label), and the probability of the returned label
   (`p`, or that level's probability for `score`) otherwise. It validates
   the label, computes the confidence, applies the escalation and emits
   `harness.judge`. It prints `{label, confidence, escalate, to}`.
4. **Act on the answer.** `escalate: false`: use the label. `to: agent`:
   decide it yourself, with the label as one input. `to: owner`: put the
   question in the owner's question batch; do not decide it.
5. **Give the verdict** once the truth is known (a test reran, the owner
   answered, the log was read): `harness judge verdict <call_id>
   right|wrong|unsure` emits `harness.judge.verdict`. With s1, also rate the
   call with `s1_rate` and the provider call id.

From a script with no agent, `harness judge run <type>` performs all three
steps against the Haiku API, and exits 3 with the request printed when no
API is configured, so a calling agent judges it.
