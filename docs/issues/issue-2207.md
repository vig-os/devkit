---
type: issue
state: open
created: 2026-12-20T10:22:05Z
updated: 2026-12-20T10:51:27Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2207
comments: 1
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-21T08:41:48.835Z
---

# [Issue 2207]: [resolve-toolchain: consume the exo-fleet CI size recommender (#1408)](https://github.com/vig-os/devkit/issues/2207)

## resolve-toolchain: consume the exo-fleet CI size recommender (#1408)

Context: exo-pet/exo-fleet#1408 landed the measured-usage recommender
(`exo-ci-recommender`, `exo-ci-digest`) and the eval-time xlarge gate on
the ARC runner sizes. The devkit side owes three pieces:

### Step 1 — automatic size choice (default)

- New `.vig-os` key `DEVKIT_CI_SIZE` with values `small | medium | large | xlarge | auto`. Default: unchanged (manifest's current static value, so the move is opt-in).
- When `DEVKIT_CI_SIZE: auto`, `resolve-toolchain` calls the recommender endpoint for the repo + workflow + job triple:
  ```
  curl -fsSL --max-time 10 \
      "$DEVKIT_CI_RECOMMENDER_URL/recommend?repo=$GITHUB_REPOSITORY&workflow=$WF&job=$JOB"
  ```
  where `DEVKIT_CI_RECOMMENDER_URL` is an org-level variable (`https://monitoring-vm.tail22bd7c.ts.net/ci-recommender` once exo-fleet lands the service).
- The JSON reply (same shape as `exo-ci-recommender recommend --history <file>`) carries `size` and `reason`. Emit `runner-json: ["exo-ci-${size}"]`.
- **Fail-safe**: a 5xx, timeout, or malformed reply falls back to the manifest's static `DEVKIT_CI_RUNNER` (today's behavior) and emits a one-line notice to the job's step summary.

### Step 2 — advisory feedback on oversized pins

- New composite action `advise-runner-size` shipped from devkit.
- Calls `exo-ci-recommender advise --pinned "$size"` against the same endpoint.
- When the advisory fires (pin >= 2 classes above recommender), emit:
  - A GitHub step summary with the message.
  - A `::notice::` annotation visible on the PR Files view.
- Consumed from the generated `ci.yml`: one new leading `advise-runner-size` step after `resolve-toolchain`.

### Step 4 — runtime xlarge gate (devkit leg)

- `resolve-toolchain` reads:
  1. `.vig-os` key `DEVKIT_CI_XLARGE_JUSTIFICATION` (freeform string, scaffold default empty), AND/OR
  2. Workflow annotation `exoma.ch/ci-xlarge-justification` (per-workflow override).
- When the resolved `runs-on` is `exo-ci-xlarge`, run:
  ```
  exo-ci-recommender check --size xlarge --justification "$value"
  ```
  A non-zero exit fails the lane with the recommender's one-line reason.
- The exo-fleet side will carry a Kueue `ValidatingAdmissionPolicy` that refuses pods with the xlarge shape unless the scale-set template carries `exoma.ch/ci-xlarge-justified: true`. Needs devkit's `resolve-toolchain` output to be passed onto the ARC runner pod template (open design — a small design PR here, then matched in exo-fleet).

### Also from the #1408 design note: automatic re-run with step-up

Not a hard dependency, but belongs in devkit:
- A reusable `workflow_run` workflow that, on `completed` with `conclusion: failure` AND a size-attributable termination (OOM / timeout) from `ARC/k8s`, re-runs the failed jobs once with `run_attempt > 1`.
- On that second attempt, `resolve-toolchain` queries the recommender with `--prior-termination=<reason>` so step 1 steps the class up automatically. At most one step-up per run; never past xlarge without the justification gate.

### Acceptance

- `nix flake check` green on a scaffold repo with `DEVKIT_CI_SIZE: auto`.
- A test workflow that pins `large` on a known-small job emits the advisory in its step summary and as a `::notice::`.
- A test workflow that pins `xlarge` without a justification fails at the `resolve-toolchain` step with the recommender's message.
- The recommender endpoint being down produces a WARNING in the step summary and the manifest's static default is used.

Refs: exo-pet/exo-fleet#1408, exo-pet/exo-fleet#1407, exo-pet/exo-fleet#1033

---

# [Comment #1]() by [gerchowl]()

_Posted on December 20, 2026 at 10:51 AM_

Update after review of exo-pet/exo-fleet#1467:

- The `/recommend` HTTP endpoint this issue depends on is now tracked at **exo-pet/exo-fleet#1471** (not left informal). devkit's call shape stays the same: GET with `repo`, `workflow`, `job` query params, response is the CLI's JSON schema.
- The `--prior-termination` flag on the CLI **now exists** (added in the same PR's review round, exo-pet/exo-fleet@HEAD). Accepts `OOMKilled|Evicted|DeadlineExceeded|<other>`, overrides `history[0]`'s termination. Unknown values don't step up.
- `check-xlarge` output now carries three distinct reasons: `step-up-oom`, `step-up-eviction`, `step-up-timeout`. If the devkit side wants to annotate the step summary with which flavor fired, it can read `reason` verbatim.


