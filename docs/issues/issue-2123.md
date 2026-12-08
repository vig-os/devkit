---
type: issue
state: open
created: 2026-12-06T21:44:53Z
updated: 2026-12-08T03:41:45Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2123
comments: 4
labels: feature
assignees: none
milestone: none
projects: none
parent: 2117
children: none
synced: 2026-12-08T13:01:37.069Z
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

---

# [Comment #3]() by [gerchowl]()

_Posted on December 7, 2026 at 10:15 PM_

Input for the guarded retirement prune, from the review of #2161 (the feature-group registry, now on dev). "Group active at the previous pin" is worked out from the manifest's `DEVKIT_FEATURES_ENABLED`/`DISABLED` plus **today's** registry defaults, not that pin's defaults. That is correct as long as no group's default ever flips. For `skills` and `worktree` (both default-on throughout 1.x) it holds. The prune PR should say so in the comment above `feature_active` and in MIGRATION's "effective feature set" paragraph. If a default ever flips, the manifest must record the effective set explicitly.

---

# [Comment #4]() by [gerchowl]()

_Posted on December 8, 2026 at 03:41 AM_

Cross-link hook from #2124 (slice B, #2175). #2124 landed first, so #2123 adds the links when it writes the MIGRATION section "Adopting the harness":

1. **MIGRATION → guide.** In the new "Adopting the harness" section, link [`docs/HARNESS_CONTEXT.md`](https://github.com/vig-os/devkit/blob/dev/docs/HARNESS_CONTEXT.md) (relative from `docs/MIGRATION.md`: `HARNESS_CONTEXT.md`) as the context-layout guide.
2. **The R7 step.** Make listing R7 in `refcheck.rules` the **last** step of the context layout, after the root `CLAUDE.md` is converted to the `@AGENTS.md` shim and every context directory has its pair (ADR-harness §7, "R7 is not in the seeded `refcheck.rules`"). The guide's "Listing R7" section has the wording; link it as `HARNESS_CONTEXT.md#listing-r7`.
3. **Guide → MIGRATION.** `docs/HARNESS_CONTEXT.md` line 8 currently points at `MIGRATION.md#scaffold-feature-opt-ins`. Retarget it to the new section's anchor (`MIGRATION.md#adopting-the-harness` if the heading is exactly "Adopting the harness").
4. The harness bullet under "Scaffold feature opt-ins" in MIGRATION already links the guide (added in #2175); keep that link, or move it into the new section, but don't drop it.


