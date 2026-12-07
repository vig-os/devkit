---
type: issue
state: open
created: 2026-12-06T21:41:10Z
updated: 2026-12-07T09:32:07Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2117
comments: 2
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: 2118, 2119, 2120, 2121, 2122, 2123, 2124
synced: 2026-12-07T11:17:35.549Z
---

# [Issue 2117]: [feat(harness): role- and pass-based skills, guards, gates and telemetry as an optional feature (replaces the issue-workflow skills)](https://github.com/vig-os/devkit/issues/2117)

## Motivation

devkit ships 33 skills (`.claude/skills`, `assets/workspace/.claude/skills`) built around a GitHub-issue workflow: `issue_*`, `pr_*`, `worktree_*`, `inception_*`, `code_*`. In practice consumer repos turn them off (`DEVKIT_FEATURES_DISABLED=…,skills,…`) and run their own process instead: a private consumer repo (A) (a tracking-YAML single source, ADR scope guards, a local CI gate, an architect and lead model) and a second private consumer (B), from which consumer A's `tracking.py` was ported and then diverged. The process ends up copied and diverging per repo, and devkit's skills don't describe how agents actually work.

consumer A now runs a versioned **delivery harness v1** (`docs/process/operating-model.md`, `docs/process/harness.yaml`):
- progress measured as VMG (share of work on the path to an owner-visible demo), with the DORA throughput and instability metrics read together;
- three loops (PR → round → milestone), with steering at round boundaries;
- passes: implement, a forked triage pass on a concern × urgency matrix (notes never become backlog items), a consolidation pass by the rule of three;
- an effort split steered by an error budget; owner questions only in batches, from a planning pass that derives everything the principles decide;
- guards: tracking SSOT plus generated views, refcheck R1–R10 (including frozen accepted ADRs), prcheck (scope, batch caps), `just ci-local` / `just land` (gate at the exact head SHA), `just deliver` (continuous delivery with a diff of the produced artifact).

## Proposal

An optional devkit feature, `harness`, replacing the current skill set with one aligned to it:

1. **Skills, by role and pass instead of by GitHub verb:** architect (planning pass, briefs that start with "this round's demo", the landing order, question batching), lead (one part, batch caps, review-round cap), implementer, triage pass, consolidation pass, demo review, pre/post-mortem, harness tuning (experiment record). Each defers to the consumer's `docs/process/operating-model.md`. The current issue/PR skills are retired, or kept only behind a separate `skills-legacy` flag.
2. **Mechanism:**
   - tracking SSOT (items YAML, generated ROADMAP/MATRIX/briefs/NOW);
   - refcheck R1–R10 and prcheck (scope from ADR `Scope`/`Areas` plus `ownership.yaml`, batch caps from `harness.yaml`);
   - `ci-local`/`land`, and a `deliver` hook that the consumer implements (its own artifact build and diff).
3. **Consumer config stays in the repo:** `docs/process/harness.yaml` (semver, the tunables), `docs/process/ownership.yaml`, the ADRs, the deliver command.
4. **Telemetry: devkit emits, the fleet collects.**
   - `land`, `deliver`, prcheck, refcheck and the triage pass emit OTel-style events with resource attributes `repo`, `harness.version`, `devkit.version`, `role`, `lane`.
   - Output goes per repo to a git-excluded `.harness/events.jsonl`, or to OTLP when an endpoint is set.
   - Claude Code's own OTel export provides tokens and cost per agent via `OTEL_RESOURCE_ATTRIBUTES`.
   - Aggregation and dashboards sit outside devkit (fleet infrastructure).

## Pitfalls

- **Freezing too early:** harness v1 is one day old and has moved 1.0 → 1.4 since. Extract once a second consumer runs it (consumer B), by the rule of three; until then devkit takes the event schema and the skill skeletons.
- **Existing consumers** of the issue-based skills need a migration path or the legacy flag.
- **Skills auto-loaded into every agent's context** cost cache. Ship them as on-demand skills, never imported into the root `AGENTS.md`.
- **Privacy:** events carry aggregates only, no content, no personal data.

## Acceptance

- [ ] `harness` feature behind a flag; consumer A and consumer B both run on it with only repo config differing.
- [ ] The skill set is replaced or retired; one skill per role and pass; each defers to the consumer's operating model.
- [ ] An event schema with emitters in land/deliver/prcheck/refcheck/triage; per-repo `.harness/events.jsonl`.
- [ ] Docs: how a consumer adopts the harness, what stays repo-local, and how the version is stamped.

## References

- The design notes stay with the private consumers; this issue carries the reusable part only.

---

# [Comment #1]() by [gerchowl]()

_Posted on December 6, 2026 at 09:41 PM_

Addendum (owner, 2026-12-06): **cheap judgments go through a swappable "fast judge" adapter; the harness must not depend on System One (s1) being present.**

Many harness steps are small classifications, not generation:
- triage concern × urgency, and dedupe of reviewer findings;
- "is this owner question derivable from the principles?";
- "does this mesthe agent host ask the owner something?";
- "did this gate log actually fail?";
- "is this PR on the demo path?".

They should run on the cheapest capable judge, through one interface, the same pattern as consumer A's an ADR (AI tasks are capability interfaces, models are swappable adapters):

```yaml
# docs/process/harness.yaml (consumer)
judge:
  provider: s1 | haiku | self      # first available in this order, unless pinned
  model: <haiku model id>          # used by provider haiku (Claude Code subagent `model: haiku`, or the API)
  min_confidence: 0.85             # below it: escalate to the calling agent's own judgment
```

- **`s1`:** used when the s1 MCP is configured. It gives calibrated probabilities and per-use-case accuracy tracking (`s1_rate`).
- **`haiku`:** the default when s1 is absent. A Haiku subagent, or one API call, with a fixed structured-output prompt per judgment type.
- **`self`:** the calling agent decides. This is the always-available fallback, so the harness runs with no extra setup.

Requirements:
- **Each judgment type has a schema** (type, inputs, labels) and a **use-case tag**, so its accuracy can be compared across providers on the scenario evals.
- **Every judge call emits an event** (provider, latency, confidence, later the verdict on whether it was right), alongside the other harness telemetry.
- **Low confidence or a high-stakes call** (security/data-integrity triage, anything owner-only) **always escalates** to the full agent, and for owner-only decisions to the owner.



---

# [Comment #2]() by [gerchowl]()

_Posted on December 7, 2026 at 09:32 AM_

Owner decisions, 2026-12-07, recorded for the #2118 ADR:
- **Telemetry** follows vig-os/vigil: OTLP/JSON Lines files (one OTLP/JSON document per line). A Collector does the export, and there is no native push.
- **The worktree pipeline** retires along with the issue-workflow skills.
- **The tracking vocabulary** is configurable, with a default set.
- **Dropping config contract N−1** requires a devkit major.
- **Release version:** 2.0.0.

