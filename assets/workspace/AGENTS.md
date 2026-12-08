<!-- Seeded by vigOS devkit — yours to edit; upgrades never overwrite this file. -->
<!-- Bugs / missing tools: https://github.com/vig-os/devkit/issues -->

# Agents

The always-on context of every agent in this repository. `CLAUDE.md` imports
this file, so it is loaded into every session and cached as the shared prefix:
keep it short (`harness.yaml: context.root_max_lines`) and stable. A change to
it flushes every agent's cache, so a PR that changes it carries an
`Owner-approved-context:` line (`harness.yaml: context.approval_marker`).

Volatile state is never imported here: read [the NOW page](docs/NOW.md) and
the milestone briefs on demand. A folder with rules of its own gets its own
`AGENTS.md` and `CLAUDE.md` shim; `harness context template <dir>` prints one.

## Folder map

- `docs/process/`: the harness config and the
  [operating model](docs/process/operating-model.md).
- `docs/tracking/`: the tracking items, milestones and the NOW source.
- `docs/adr/`: the architecture decisions.

## Always-rules

- Work only within the scope of the item you implement; a PR declares it with
  an `Implements:` line.
- Run `just harness-check` before you push.

## Principles

- Root causes, not symptoms.
- Design before code: an open design question goes to the owner.
