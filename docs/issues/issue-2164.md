---
type: issue
state: open
created: 2026-12-07T22:44:41Z
updated: 2026-12-07T23:41:55Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2164
comments: 1
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-08T13:01:33.894Z
---

# [Issue 2164]: [refcheck: skip devkit-managed files, and stop flagging nested fences as unclosed](https://github.com/vig-os/devkit/issues/2164)

Found while scaffolding harness seeds (#2163, #2122 slice 2). Both break a freshly scaffolded harness consumer, so they block 2.0.0.

1. **R1/R2 read devkit-managed Markdown.** With the ADR §2 default `refcheck.markdown` (`**/*.md`, excluding only `CHANGELOG.md`), R1/R2 fail on every scaffolded consumer. They read files devkit manages, for example `.claude/skills/*/README.md` and `.devcontainer/CHANGELOG.md`, whose links point at devkit paths the consumer doesn't have.
   **Ruling (architect; fills a gap, nothing decided changes):** refcheck's file set skips the files devkit manages in the consumer, taken from the scaffold manifest that init-workspace writes. The consumer doesn't own them, and devkit's own CI checks them in devkit. The ADR §2 defaults stay unchanged. The fix PR adds one sentence to ADR §5, and refcheck in devkit's own repo (where those files are source, not managed) still checks them.
2. **False "code fence is never closed".** A valid CommonMark ```````` (4-backtick) fence that wraps `````` fences is reported as unclosed (seen on a managed SKILL.md). The closer check in `markdown.py` `unterminated_block` / `_unclosed_fence` must apply the CommonMark rule: the closer uses the same character as the opener, is at least as long, and has only spaces after it. Fix it, with tests for longer, shorter and mixed closers, and `~~~` inside ```.

Refs #2121
---

# [Comment #1]() by [gerchowl]()

_Posted on December 7, 2026 at 11:41 PM_

Ruling revised after the implementer's finding: no consumer-side manifest of managed files exists today.

1. **Managed files: option (A).** `init-workspace.sh` writes an explicit, deterministic (sorted) list of the paths it manages on every scaffold or upgrade run. That means every file it wrote that is **not** preserved-class; seeds belong to the consumer and stay checked. It lives at one fixed path (the implementer picks one next to the existing scaffold state and documents it). refcheck excludes exactly those paths. Without the list, as in devkit's own repo or a consumer that hasn't re-scaffolded, refcheck checks everything and says so once. Rejected: (B) banners, which are incomplete and would mean editing generated mirrors; (C) a list shipped in vig-utils, which drifts from what was actually scaffolded when versions differ.
2. **Fences.** The reported SKILL.md fence is a **true positive** under CommonMark (an unindented line ends the list item, so the 4-backtick fence really is unclosed). Leave it: that skill retires in 2.0.0 (#2123) and is a managed file anyway. The real closer bug is the opposite one: a closer indented 4 or more spaces is accepted. Fix that, with the full CommonMark closer rule and tests.

ADR §5 gets one sentence about the managed-path list.

