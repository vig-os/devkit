---
rfc: ADR-data-release-lane
date: 2026-12-07
title: Data release lane — CalVer data artefacts on their own tag namespace, with a signed per-file manifest
status: proposed
authors:
  - Lars Gerchow (gerchowl)
---

# ADR: Data release lane

**Decision (TL;DR):** A consumer that ships a dataset opts in with
`DEVKIT_DATA_RELEASE=true` and gets a **second, standalone release lane**. It
runs beside the code train and never through it:

- **Its own namespace.** Tags are `data-YYYY.M.MICRO` (CalVer, never
  zero-padded), with their own concurrency group. A data release has no
  changelog freeze, no release branch and no release PR.
- **Version from a file.** The version comes from one scalar in a repo file
  (`DEVKIT_DATA_VERSION_SOURCE=data/catalog.json#/data_version`). Merging a
  change to that file on `main` *is* the release; the PR review is the human
  gate.
- **One package format, devkit-owned: `archive+manifest`.**
  - A deterministic `tar.zst` of the payload.
  - A `MANIFEST.json` of per-file sha256 values, bound to the version, tag and
    repo.
  - A minisign signature over the manifest, verified against the **committed**
    public key before upload.
  - GitHub artifact attestations on top, as a separate provenance claim.
- **Three workflow files.**
  - `data-release.yml` (managed): tags, verifies, packages, signs, publishes,
    probes.
  - `data-release-reconcile.yml` (managed): weekly invariant check that files a
    tracking issue.
  - `data-release-mirror.yml` (seeded, consumer-owned): a no-op mirror seam.
- **One tool.** Every step that has logic is a `data-release` subcommand in
  `vig-utils`. Workflows and `just` recipes run the same code.
- **Tessera later, as opt-in.** `vig-os/tessera` (`.tsra`) is the intended
  second, opt-in package format. It waits on upstream prerequisites; see
  [Alternatives](#alternatives-considered).

Decided in spike [#1754](https://github.com/vig-os/devkit/issues/1754) from
five independent reviews: release architecture, integrity and signing,
distribution and consumers, tooling and maintenance, and an empirical
pre-mortem of tessera. The spike result is the
[amendment comment](https://github.com/vig-os/devkit/issues/1754#issuecomment-7486710552).

## Problem statement

A devkit consumer gets exactly one release train. It is shaped around a code
version with a changelog, cut on a release branch, approved once and promoted.
A dataset refresh is none of those things.
[exoma-ch/nucl-parquet](https://github.com/exoma-ch/nucl-parquet) ships a
~1 GB Parquet dataset on `data-YYYY.M.MICRO`. It runs three hand-written
workflows and learned each guard from a production incident:

| Incident | What happened |
|---|---|
| #344 | A tag was pushed but no release was created (an expired PAT on the dispatch hop). |
| #289 | Unsigned releases were possible. |
| #296 | An archive and its manifest disagreed with each other. |
| #283 | A mirror stayed green while pushing nothing. |
| #234 | A mirror card carried the wrong licence. |

A CalVer string like `2026.8.5` also passes the code train's semver gate
(`release-core.yml`). It would then be published under the `v` prefix and use
up the cycle's single approval.

## Decision

### 1. Opt-in keys in `.vig-os`

| Key | Default | Meaning |
|---|---|---|
| `DEVKIT_DATA_RELEASE` | `false` | `true` scaffolds the lane's workflows and recipes. |
| `DEVKIT_DATA_TAG_PREFIX` | `data-` | Data tag namespace. Must be non-empty, must not equal `DEVKIT_TAG_PREFIX`, and neither prefix may be a string prefix of the other (so a code prefix `v` and a data prefix `v2` are refused — a `v2026.12.0` tag would otherwise satisfy both lanes' tag classifiers). An explicit empty assignment is rejected loudly (delete the key to pick up the default). Validated at scaffold time (fix-round-1 J3). |
| `DEVKIT_DATA_VERSION_SOURCE` | — (required when enabled) | `<repo-relative path>#<RFC 6901 JSON pointer>`. The file shape stays consumer-owned. |

The keys are registered in the `resolve-toolchain` allowlist. The lane is its
own scaffold feature group (`data-release`), so
`DEVKIT_FEATURES_DISABLED=release` does not strip it from a data-only repo.
There is no `DEVKIT_DATA_VERSION_FORMAT`: only CalVer ships (YAGNI).

### 2. Version spelling

`YYYY.M.MICRO`:

- regex `^\d{4}\.([1-9]|1[0-2])\.(0|[1-9]\d*)$`;
- never zero-padded, so it is PEP 440-normal and string-stable;
- MICRO starts at 0, and months are UTC.

Versions compare as integer tuples, never as strings: `2026.10.0` is newer than
`2026.9.3`.

`data-release version next`:

- If the current UTC (year, month) is newer than the highest version, the next
  version is `Y.M.0`.
- Otherwise it is that month's highest MICRO + 1.
- "Highest" is taken over the existing data tags, plus the file's value, plus
  tombstoned tag names.
- Gaps are never refilled.

`version check --tag T` refuses a version that is not strictly newer than the
latest published data tag. A month that has gone stale only warns: the version
is an identifier, not a timestamp.

### 3. Package format `archive+manifest`

`just data-pack <version> <outdir>` is repo-owned. It writes the payload tree
to `<outdir>/payload/`, and that is the only domain-specific step. The devkit
then runs `data-release package` and produces, in `<outdir>/`:

| Asset | Content |
|---|---|
| `<name>-data-<version>.tar.zst` (`<name>` = the repo name after `/`) | Deterministic PAX tar of `payload/`: members sorted, `mtime=0`, uid/gid 0, no user or group names, exec bit preserved (0644 or 0755), empty `pax_headers` so determinism holds for long names too (fix-round-1 F4), zstd level 19 via stdlib `compression.zstd`. |
| `MANIFEST.json` | `{"schema": 1, "repo", "tag", "version", "commit"?, "file_count", "files": {relpath: {"sha256", "size"}}, "archives": [{"name", "sha256", "size"}]}`. Canonical JSON: sorted keys, 2-space indent, UTF-8, `\n`-terminated. `commit` (optional, 40-hex) binds the archive to its source tree (fix-round-1 C5); default `git rev-parse HEAD` in the package step. Archive names are plain basenames matching `^[A-Za-z0-9._-]+$` and must be unique; file keys are NFC-normalised and may not be absolute or contain `..`. |
| `MANIFEST.json.minisig` | minisign signature over `MANIFEST.json`. Trusted comment: `repo=<r> tag=<t> version=<v> manifest_sha256=<hex>`. |

These gates are hard failures:

- **File-count floor.** `file_count >= 1`, or a configured minimum.
- **Set equality.** Archive members must equal the manifest keys. A mismatch
  prints both directions.
- **Path safety.** No absolute paths, no `..`, no symlinks leaving the payload,
  and no names that collide case-insensitively.
- **Size ceiling.** The archive must be at most 2 GiB, GitHub's per-asset
  limit. Sharding is a follow-up.
- **Signature required.** A signature that fails to verify against the
  committed key (`DEVKIT_DATA_PUBKEY`, default `docs/security/data-signing-key.pub`)
  fails the job before upload.

One signature covers everything. The manifest carries the archive digests and
the release identity, and the signature covers the manifest bytes. The trusted
comment repeats the identity so a reader can check it before parsing JSON.
The signing key comes from the secrets `DATA_SIGNING_KEY` (minisign secret key)
and `DATA_SIGNING_KEY_PASSWORD`. Key material is written to `RUNNER_TEMP` under
`umask 077`, with a `shred` trap.

### 4. Workflows

| File | Owner | Trigger | Shape |
|---|---|---|---|
| `data-release.yml` | managed | `push: branches: [main]` + `workflow_dispatch` | See below. |
| `data-release-reconcile.yml` | managed | weekly at an odd minute + `workflow_dispatch` | Runs `data-release reconcile`. Opens, updates or closes a tracking issue labelled `data-release-reconcile` under `if: always()`, then goes red. Runs on `GITHUB_TOKEN` with `issues: write`. |
| `data-release-mirror.yml` | seeded, preserved | `workflow_call` | No-op. HF/OCI/Zenodo recipes live in docs. A mirror is enabled by a repository variable; a missing token then fails, it never skips. |

`data-release.yml` jobs, in order:

1. **`preflight`** — `data-release preflight`. Checks that the version source is
   readable and valid and the public key is committed. Runs before any ref
   moves. It does not check secrets: the signing key and the Release App
   credentials are `data-release` environment secrets, which a job outside
   the environment reads as empty. `sign` and `publish` each check the
   secrets they use before using them.
2. **`resolve`** — reads the claimed version and the `(tag × release)` state.
   Exits green with no outputs when there is nothing to do.

   | Tag | Release | Action |
   |---|---|---|
   | yes | yes | no-op |
   | no | yes | **refuse** |
   | yes | no | resume |
   | no | no | release |

   "Is there a release?" is decided by HTTP 404 specifically, read from the
   status line returned by `gh api -i` — a stderr-substring classifier
   would misread a 403 or 5xx as absence and mint a duplicate.
3. **`verify`** — `uses: ./.github/workflows/ci.yml` (which gains
   `workflow_call`). No bytes are published that CI has not passed. The
   caller declares a permissions set equal to the union of every called
   `ci.yml` job's job-level permissions; a shape test pins this invariant
   against future `ci.yml` changes (fix-round-1 W1).
4. **`package`** — guarded by `if: github.ref == 'refs/heads/main'` (a
   `workflow_dispatch` from a topic branch never signs, fix-round-1 W4).
   Probes the consumer's `just data-pack` (which `justfile.gh`
   deliberately does not ship — `just` errors on duplicate recipes
   imported across `justfile.gh` and `justfile.project`, fix-round-1
   J1), then runs `just data-pack` and `data-release package --commit
   $(git rev-parse HEAD)` **with no signing env in scope** (fix-round-1
   W3). On a `resume`, checkout targets the tag's existing commit
   (not `github.sha`) so the archive is bit-identical to the first
   attempt (fix-round-1 W5). Uploads an **unsigned** artefact of
   `MANIFEST.json` + the archives named in the manifest — the
   `.minisig` does not exist yet because `package` deliberately does
   not bind the `data-release` environment and so cannot read the
   signing secret (fix-round-2 B2; the signing secret is an
   environment-scoped secret, and leaving `package` unbound keeps the
   pack-time blast radius minimal).
5. **`sign`** — guarded by `if: github.ref == 'refs/heads/main'` and
   bound to the **`data-release` deployment environment** (fix-round-2
   B2). Installs `minisign` via the shared `setup-minisign` composite
   action (fix-round-1 W11, nixpkgs with an `apt-get` fallback that
   only uses `sudo` when it is actually on `PATH` — fix-round-2 S8 —
   so the step works inside root containers that ship no `sudo`).
   Downloads the unsigned artefact, writes `$DATA_SIGNING_KEY` to
   `$RUNNER_TEMP/minisign.key` under `umask 077` with a `shred` trap,
   calls `data-release sign` and `data-release verify --offline`, and
   uploads the now-signed artefact. An inline `[ -n
   "$DATA_SIGNING_KEY" ]` check at the top of the sign step emits a
   loud `::error::` annotation when the environment secret is
   unwired (the lane-wide preflight cannot inspect env-scoped secrets
   because it does not bind the environment itself; splitting the
   presence gate into the one job that does keeps unreviewed branches
   from ever reaching a job with the key material).
6. **`publish`** — guarded by `if: github.ref == 'refs/heads/main'` and
   bound to the **`data-release` deployment environment**, whose
   deployment branch policy names `main` as the only admitted ref.
   Setup is the consumer's responsibility — a bound job whose
   environment does not exist auto-creates an unprotected one — and
   the data-side setup is documented in `docs/DATA_RELEASE.md`.
   - Pushes the tag with the Release App token via `git push` (the
     tag-ruleset bypass actor); the token is supplied through
     `http.<base>.extraheader` via `GIT_CONFIG_COUNT` /
     `GIT_CONFIG_KEY_0` / `GIT_CONFIG_VALUE_0` — carried in an HTTP
     Basic-Auth header, never in the push URL's argv (fix-round-2 S9;
     an embedded `x-access-token:$TOKEN@github.com/…` URL lands in
     `ps(1)` and the shell audit log every time the step runs). The
     token is also never persisted to `.git/config` (fix-round-1 W7).
   - Creates or adopts a draft release by listing every page of
     `/releases` and filtering by `tag_name` (the `/releases/tags/<tag>`
     endpoint only returns published releases, so a draft from an
     interrupted run would be invisible there). Only a draft is adopted;
     a published release for the tag, or any API error, fails the step
     rather than creating a duplicate draft.
     Uploads only the signed manifest, its `.minisig` and the archives
     declared in `MANIFEST.json` (fix-round-1 W2), then attests the
     archive with `actions/attest-build-provenance`.
   - Undrafts with **`GITHUB_TOKEN`** and **`--latest=false`**.
     `GITHUB_TOKEN` fires no `release: published` workflows, so code
     publish lanes never run on a data tag.
7. **`landed`** — `data-release verify <tag>` followed by
   `data-release reconcile --tag <tag>` so the asset `state=uploaded` and
   `.digest == manifest` cross-checks reuse reconcile's logic rather than
   a weaker inline check (fix-round-1 W12). When a token is set, every
   asset is resolved to its id from the release JSON and fetched through
   the REST asset endpoint `https://api.github.com/repos/<r>/releases/
   assets/<id>` with `Accept: application/octet-stream` and an
   `Authorization: token $GH_TOKEN` header; a custom redirect handler
   strips the header on any cross-host 302 so the token never reaches
   the storage CDN (fix-round-2 B1, fix-round-3). The public
   `/releases/download/<tag>/<name>` URL returns HTTP 404 on a private
   repo even with a valid admin token, so the lane never routes
   authenticated downloads through it; the browser URL is used only
   when no token is set (public releases, unauthenticated).
8. **`mirror`** — calls `./.github/workflows/data-release-mirror.yml`
   (`workflow_call`) with the published tag as input (fix-round-1 W10,
   previously the mirror seam was never invoked). The seam declares
   `HF_TOKEN`, `OCI_PASSWORD` and `ZENODO_TOKEN` as named optional
   `workflow_call` secrets and the caller forwards each one
   explicitly — no `secrets: inherit` (fix-round-2 B4). The seeded
   recipes gate on `vars.MIRROR_*` at the job level and check token
   presence with a shell `[ -z "$TOKEN" ] || …` inside the step, never
   `if: ${{ !secrets.X }}` (which `actionlint` rejects — context
   `secrets` is not allowed in `if:`).

`concurrency: group: data-release, cancel-in-progress: false`. There is no
`paths:` filter, because it only evaluates 300 changed files; `resolve`
compares versions instead.

Upload/attest and seal steps are shared with the code train as composite
actions once #1777/#1786 land. Until then the lane calls `gh` and
`attest-build-provenance` directly, in one place each.

### 5. The `data-release` CLI (vig-utils)

| Subcommand | Contract |
|---|---|
| `version get` | Prints the claimed version from `DEVKIT_DATA_VERSION_SOURCE`. |
| `version next [--date YYYYMMDD]` | Data tags on stdin, one per line. Prints the next version. |
| `version write <v>` | Rewrites only the pointed-at scalar and preserves the rest of the file byte for byte (`just data-bump`). |
| `version check --tag T` | `validate` step: the tag equals prefix + file value, the spelling is valid, and the version is strictly newer. |
| `package <outdir> --version V --tag T --repo R [--commit SHA] [--tag-prefix PFX]` | Builds the archive and `MANIFEST.json` and applies the gates in §3. Rejects a `tag` whose body is not `<prefix><version>` (exit 2). `--commit` defaults to `git rev-parse HEAD` when invoked in a repo and is omitted otherwise. |
| `sign <outdir>` / `verify <tag\|dir\|archive> [--offline] [--extracted DIR] [--partial] [--json] [--repo R] [--tag-prefix PFX] [--pubkey P]` | One verifier for packaging, landing, reconcile and consumers. Order (strict): minisign signature → manifest structural gates (schema, file_count, path shape, archive basenames) → trusted-comment identity (including `repo` when `--repo` is given) → each archive sha256 / size → members (or the extracted tree). `verify <archive.tar.zst>` confirms the file's basename is a declared archive. `verify <tag>` downloads MANIFEST.json + .minisig first and verifies the signature **before** downloading any archive named in the manifest; when `GH_TOKEN`/`GITHUB_TOKEN` is set, the asset ids are resolved from the release JSON and every download is routed through `https://api.github.com/repos/<r>/releases/assets/<id>` with `Accept: application/octet-stream` and an `Authorization: token <t>` header so private repos work (the public `/releases/download/` URL 404s there). `--extracted` / `--partial` on a tag target is a usage error (exit 2). |
| `reconcile [--report FILE] [--tag TAG]` | Checks that the version claimed on the default branch (or the explicit `--tag`, for the `landed` workflow job) is published, complete and verified. Emits `status=` on every exit path, including exception paths. `just data-release-status` runs the same code. |
| `preflight` | As in §4. |

Exit codes: `0` ok, `1` invariant failure or tampering, `2` usage or config
error. `verify` also has `3` for incomplete, i.e. missing members under
`--partial`; the incomplete case emits `status=incomplete` plus the verified
and missing lists on stdout (fix-round-1 F5), not a silent exit 3. Machine
results go to stdout as `key=value` for `$GITHUB_OUTPUT`; messages go to
stderr. minisign is called as a binary (devshell-provided; a CI run with
`CI=true` and no minisign hard-fails rather than skipping the signing
tests, fix-round-1 T1). vig-utils adds no crypto dependency.

For `reconcile`, an invalid published MANIFEST.json is `violated` (exit 1,
the invariant does not hold), while a `gh api` failure that does not look
like an HTTP 404 is `undetermined` (exit 2). The 404 split reads the HTTP
status line from `gh api -i` so an uninformative `gh` stderr cannot
misclassify (fix-round-1 C6/F7).

### 6. Consumer rules

- **Finding the latest release.** Resolve "latest" from the data tag namespace
  with numeric ordering. Never use `/releases/latest`, which serves code
  releases, and never scan a single page of releases.
- **Verify before extract.** `data-release verify` is the reference
  implementation. Standalone, a consumer needs only `minisign`, `sha256sum` and
  the pinned key.

## Alternatives considered

- **Tessera `.tsra` as the default package.** It lost for now. The pre-mortem
  ran against the released `v0.1.0-alpha.9`:
  - alpha.9 refuses signed files written by alpha.1–alpha.5, with no
    migration; both declare `tessera_version "0.0.0"`.
  - `blob-series` drops directory paths.
  - The file's sha256 is not reproducible, because of the unsealed
    `aux/ingested_at`.
  - `aux/` is unauthenticated.
  - The signature binds no release identity.
  - The release binary has no OCI support.

  The seal, per-block blake3, tamper detection and a deterministic
  `manifest_hash` all held. Tessera becomes an opt-in provider once
  vig-os/tessera#1189, #1190, #1191, #1192 and #824 are resolved.
- **Route data through ADR-publish-lanes' managed workflows.** The release seal
  lives in `promote-release.yml` behind a release PR and approval that a data
  refresh does not have. The asset builder fires on code tags and runs
  `just dist-*`. Sharing happens at the composite level instead.
- **A pluggable provider contract (`bagit`, `oci-native`, `frictionless`,
  `custom`) in v1.** With one shipping format it is speculative. The seam
  appears when the tessera provider lands.
- **Separate `auto-tag-data.yml` and `release-data.yml`.** The tag-event handoff
  between them is what failed in nucl-parquet #344/#350. One workflow removes
  the handoff and its "assert the downstream run appeared" machinery.
- **The Commit App for the tag push.** The Release App is the tag-ruleset bypass
  actor (`docs/RELEASE_CYCLE.md`).

## Consequences

- One more managed workflow pair. Consumers that do not opt in see no change.
- `ci.yml` gains a `workflow_call` trigger, which is additive.
- minisign is a CI dependency of opted-in repos, installed by the lane.
- Deferred to follow-ups:
  - sharding above 2 GiB;
  - mirror recipes as code;
  - landing probes beyond GitHub Releases;
  - a signed `data-releases.json` index;
  - the many-small regime (tens of thousands of files) and a
    `probe-target` recipe;
  - the tessera provider.

## Implementation

Tracked on [#1754](https://github.com/vig-os/devkit/issues/1754), branch
`feature/1754-data-release-lane`:

1. `data-release` CLI: version subcommands.
2. `data-release` CLI: package, sign, verify, reconcile, preflight.
3. Workflows, scaffold keys and seeds, `ci.yml` `workflow_call`.
4. `docs/DATA_RELEASE.md` (SSoT for consumers), linked from
   `docs/RELEASE_CYCLE.md` and `docs/DOWNSTREAM_RELEASE.md`.
