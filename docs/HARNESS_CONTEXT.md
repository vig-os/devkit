# Harness context layout

How a repository that enables the `harness` feature group lays out the
context its agents load, and how to change it without wasting the cache.
The mechanism is decided in
[ADR-harness §7](rfcs/ADR-harness.md#7-context-layout-2124); this page is the
guidance. Enabling the group is described in
[MIGRATION: Scaffold feature opt-ins](MIGRATION.md#scaffold-feature-opt-ins).

## What an agent loads

Claude Code loads the root `AGENTS.md` and `CLAUDE.md`, plus the pair in every
**context directory** on the path to the files it works on, and every file
those import with `@path`. The context directories are the root, the folders
where a live ADR's `Scope` globs or an `ownership.yaml` `area_paths` glob
root, and `context.extra_dirs`. Every byte of that set is part of a cached
prompt prefix: a change to it invalidates the cache of every agent that loads
it.

## Stability ordering

Order context from the most stable to the most volatile:

1. **Shared prefix:** the root `AGENTS.md` (folder map, always-rules,
   principles) and `context.prefix_files` (a shared skill list, say). It
   changes rarely and only with the owner's approval.
2. **Folder rules and ADRs:** a per-folder `AGENTS.md` holds the folder's own
   rules plus the governing-ADRs block that `harness render` keeps current.
3. **Volatile tail:** `docs/NOW.md`, the milestone briefs and ledgers
   (`context.volatile`). Agents read them on demand; no auto-loaded file
   imports or embeds them, and R7 fails one that does.

Link to a volatile file (`[NOW](docs/NOW.md)`) to point agents at it; never
import it (`@docs/NOW.md`) or embed it (`![..](docs/NOW.md)`).

## Changing the context

- **The shared prefix.** A PR that changes the root `AGENTS.md` or
  `CLAUDE.md`, or a `context.prefix_files` path, needs a body line starting
  with `context.approval_marker` (default `Owner-approved-context:`) when
  `context_marker` is in `prcheck.rules`. The line records the owner's
  approval; it is not a lock.
- **Nested files** need no marker, but each edit still flushes the cache of
  every agent working below that folder. Batch them: collect folder-rule
  changes and land them together, not one per PR.
- **Measurement.** The managed `harness-context.yml` workflow records one
  `context.prefix_changed` event for every change to the measured set (the
  auto-loaded files, the files they import, and `context.prefix_files`) that
  reaches the trunk, with the PR and whether it carried the marker. Join it
  with Claude Code's own cache metrics to see what each change cost.

## Forks, fresh agents and compaction

- **Forks reuse the cache:** a fork starts from its parent's prefix, so it is
  the cheap way to parallelise work that shares context.
- **Fresh agents give independence:** a reviewer or falsifier should not
  inherit the implementer's context. Pay the cold prefix for those.
- **Compact only at landing boundaries:** after a PR lands, not in the middle
  of one. Compaction rewrites the conversation, so the next turn starts cold.

## Adding a folder

R7 names the command when a context directory lacks its files:

```bash
harness context template src/core > src/core/AGENTS.md
printf '@AGENTS.md\n' > src/core/CLAUDE.md
just roadmap   # fills the governing-ADRs block
```

No tool writes these files for you: a new auto-loaded file is a context
decision with a cache cost.

## Converting a non-shim root CLAUDE.md

The seed never overwrites an existing root `CLAUDE.md`. R7 requires every
auto-loaded `CLAUDE.md` to import `@AGENTS.md` as its first non-blank line:

1. move the content of `CLAUDE.md` into `AGENTS.md`, keeping the root within
   `context.root_max_lines`, and leave `CLAUDE.md` holding only `@AGENTS.md`;
2. or, to keep some Claude-only lines, make `@AGENTS.md` the first line; the
   rest counts towards the same budget.

## Listing R7

The seeded `refcheck.rules` omit R7, so enabling the harness never fails a
gate at once. List R7 last, once the root files are converted and every
context directory has its pair; `just harness-check` then keeps the layout
in shape. A fresh repository whose seeds were all written can list it in its
adoption PR.
