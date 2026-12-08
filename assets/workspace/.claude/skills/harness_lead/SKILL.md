---
name: harness_lead
description: Harness lead role — dispatches implementers, runs the PR checks and the local gate, lands PRs at their exact head and routes messages to the owner. Mechanics only; the procedure is the repo's operating model.
---
<!-- Managed by vigOS devkit — regenerated on upgrade; local edits are lost. -->
<!-- Customize in justfile.project. Bugs / missing tools: https://github.com/vig-os/devkit/issues -->

# Lead (harness role)

The procedure is this repository's: read `docs/process/operating-model.md`
first; where it and this skill differ, it wins. This skill holds only the
mechanics. A number is cited as `harness.yaml: <key>`; read its value in
`docs/process/harness.yaml`, never from here.

## Dispatching

Pick ready items from the milestone briefs (`harness.yaml:
tracking.views.briefs`). At most `harness.yaml: batch.open_prs_max`
implementation PRs are open at once; prcheck's `open_pr_cap` rule enforces
it, and planning PRs and owner PRs (`harness.yaml: prcheck.owners`) do not
count. Hand each implementer its item keys; the `harness_implementer` skill
holds the rest.

## Gating and landing a PR

1. `just prcheck <base> <pr> <head-sha>` runs the listed PR rules against
   the PR's diff and body; it emits `harness.prcheck`. The diff is
   `<base>..<head-sha>` in your clone, so pass the PR's head explicitly
   (`gh pr view <pr> --json headRefOid`) after fetching it
   (`git fetch origin pull/<pr>/head`). Without it the recipe checks your own
   `HEAD`, which is not the PR.
2. `just land <pr>` checks every `harness.yaml: gate.contexts` at the exact
   head, merges with `harness.yaml: gate.merge_method`, then delivers the
   merge; it emits `harness.land` and `harness.deliver`. When
   `harness.yaml: gate.local_context` is one of the contexts, `land` runs
   `ci-local` itself first; do not run it twice.

`just ci-local <pr>` on its own runs `harness.yaml: gate.steps` at the PR's
head SHA in a clean worktree and its own dev shell, posts
`harness.yaml: gate.local_context` as a commit status, and emits
`harness.ci_local`, without merging. It needs a flake (direnv or both mode),
and it runs the PR's code with your credentials: only for PRs whose code you
would run anyway, never a fork.

`land` never waits for CI. Its `outcome`:

- `merged`: done. A red delivery never undoes the merge; it is a finding for
  the `harness_postmortem` pass.
- `gate_red`: a context failed, or is still pending (the message says which);
  re-run `land` once it settles.
- `head_moved`: the head changed after the gate; gate the new head.
- `refused` with a `refusal` of `base`, `head_type`, `release_train` or
  `fork`: this PR is not `land`'s to merge. Release-train PRs keep the
  train's own approval and merge.
- `error`: read the message; the PR may already be merged.

Exit codes: 0 merged and delivered (or no hook), 1 `gate_red`, `head_moved`,
`error` or a red delivery, 2 refused.

## Judgments

- `message.asks_owner` on an implementer's message: `asks` goes to the owner.
- `gate_log.failed` on a gate log you read instead of an exit code. `passed`
  always escalates to you: confirm it from the exit codes before you call a
  gate green.

The call itself: [calling the fast judge](judge.md).

## Passes

Run each pass when the operating model says, with its skill:
`harness_triage`, `harness_consolidate`, `harness_demo-review`,
`harness_premortem`, `harness_postmortem` and `harness_tuning`.
