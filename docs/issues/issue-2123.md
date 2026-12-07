---
type: issue
state: open
created: 2026-12-06T21:44:53Z
updated: 2026-12-07T16:11:07Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2123
comments: 2
labels: feature
assignees: none
milestone: none
projects: none
parent: 2117
children: none
synced: 2026-12-07T17:55:54.144Z
---

# [Issue 2123]: [harness: role- and pass-based skills; retire the issue-workflow skills; adoption docs](https://github.com/vig-os/devkit/issues/2123)

Part of #2117. On-demand skills, one per role or pass:
- roles: architect, lead, implementer;
- passes: triage, consolidation, demo review, pre/post-mortem, harness tuning.

Each skill defers to the consumer's docs/process/operating-model.md, and none is imported into the root AGENTS.md. The 33 issue-workflow skills are retired per the ADR. Adoption and migration docs.

Refs: #2117
---

# [Comment #1]() by [gerchowl]()

_Posted on December 7, 2026 at 03:22 PM_

ADR-harness is accepted (merged in #2125). The fresh review raised a nit about this issue that the ADR leaves open. The implementing PR resolves it and states its choice in the PR body.

- Slice order: today `feature_paths skills` takes every `.claude/skills/*/` template except `worktree_*`. Slice (1), which adds `harness_*`, must also add the `harness_*` exclusion and the `harness` group enumeration. Otherwise a scaffold with `skills` disabled would prune the harness skills between slices (1) and (2).
- Cross-links with #2124: whichever of #2123 and #2124 lands **second** adds the links between `docs/HARNESS_CONTEXT.md` and the MIGRATION section "Adopting the harness", along with the R7 step.

---

# [Comment #2]() by [gerchowl]()

_Posted on December 7, 2026 at 04:11 PM_

Docs nit carried over from the #2133 review, for the MIGRATION 2.0.0 note: say where `DEVKIT_AUTO_UPGRADE=false` is set. It goes in `.vig-os` on the base branch the upgrade job checks out, which is `dev` under gitflow and `main` under trunk.

