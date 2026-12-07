---
type: issue
state: open
created: 2026-11-28T11:16:22Z
updated: 2026-11-28T11:16:22Z
author: gerchowl
author_url: https://github.com/gerchowl
url: https://github.com/vig-os/devkit/issues/2096
comments: 0
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-11-29T10:07:05.381Z
---

# [Issue 2096]: [typos: THT / PLACEHOLDE / CLEA flagged inside longer tokens needs allowlisting the subword, not the full word](https://github.com/vig-os/devkit/issues/2096)

Found while running devkit 1.19.2's `typos` pre-commit hook on nerdmachines/ee (ee#25).

## Problem

`typos` tokenises identifiers on alphanumeric / case boundaries and matches its typo-list against the resulting SUBWORDs, not the full token. That makes the hook flag perfectly-spelled words:

- `Capacitor_THT`, `Resistor_THT` (KiCad through-hole footprint prefixes): split as `Capacitor` + `THT`. The bare `THT` matches typos' `THT → THE, THAT` entry.
- `PLACEHOLDERs` (plural, in docs/comments): split as `PLACEHOLDE` + `R` + `s`. `PLACEHOLDE` matches `PLACEHOLDE → PLACEHOLDER` as a truncated form.
- `CLEARs` in a line-wrapped doc comment: split as `CLEA` + `R` + `s`. `CLEA → CLEAN, CLEAR, CLEAT`.
- `hiddenByAnc`-style camelCase: `Anc` matches `Anc → And`.

The intuitive fix is `.typos.toml`'s `extend-identifiers`:

```toml
[default.extend-identifiers]
THT = "THT"
```

That works for a bare `THT` token but DOES NOT match `Capacitor_THT` — `extend-identifiers` is per-whole-identifier. The only thing that works for a subword is `extend-words`:

```toml
[default.extend-words]
THT = "THT"
```

Which is counter-intuitive because docs call `extend-words` "the typo-replacement dictionary"; its effect here is that a subword marked as its own replacement is treated as valid.

## Impact

Every repo whose code and docs mention real domain tokens that happen to spell English-prefix truncations hits this. On adoption we had to allowlist 15 subwords (THT, tio, thr, pn, fo, fe, PLACEHOLDE, CLEA, LOD, Anc, ure, modul, metalness, unparseable, afe) — none actual typos. The hook stays useful; the overhead is figuring out the allow-list mechanism and knowing to reach for `extend-words` on a subword.

## Suggested

- Document the subword vs. whole-identifier split in the devkit docs for the typos hook, with the KiCad-style example above.
- Consider shipping a widened base `.typos.toml` that covers common domain tokens (a lot of these are EDA / graphics / shell-script conventions), so a new consumer isn't surprised on the first pass.
- Longer-term: a devkit convention for "put per-repo domain terms in `.typos.project.toml`" that survives devkit upgrades (parity with `.gitignore.project`, #1092).

Not blocking (one-line additions each), but the hook's first run on a repo with domain vocabulary produces 70+ false positives and the allowlist route is not obvious.
