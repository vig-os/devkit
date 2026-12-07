# Data Release Lane

The **data release lane** is a second, standalone release train for **dataset
artefacts**. It runs beside the code train on its own CalVer tag namespace
(`data-YYYY.M.MICRO` by default), with no changelog freeze, no release branch
and no release PR: merging a change to the version file on `main` *is* the
release, and the PR review is the human gate. Data and code publish independently
and never share a tag, a seal or an approval.

The decision and its rationale live in
[`docs/rfcs/ADR-data-release-lane.md`](rfcs/ADR-data-release-lane.md) ([#1754]).
This document is the consumer-facing SSoT for operating the lane: adoption,
cutting a release, verifying one, reconcile, and mirrors.

[#1754]: https://github.com/vig-os/devkit/issues/1754

## Table of contents

- [When to use it](#when-to-use-it)
- [Adopting the lane](#adopting-the-lane)
- [Cutting a data release](#cutting-a-data-release)
- [What gets published](#what-gets-published)
- [Verifying a release (consumer)](#verifying-a-release-consumer)
- [Reconcile](#reconcile)
- [Mirrors](#mirrors)
- [Limits and not-yet-supported](#limits-and-not-yet-supported)

## When to use it

Opt in when the repository ships a **dataset** whose refresh cadence is decoupled
from the code version: a CalVer `data-2026.12.0` tag describes *what the data is*
on 1 December 2026 UTC, not what the library does. The lane exists so that:

- a dataset refresh does not consume the code train's single release approval;
- `release-core.yml`'s SemVer gate does not swallow a CalVer string like
  `2026.12.5` and re-publish it under the `v` prefix;
- `/releases/latest` keeps pointing at the newest **code** release, not the
  newest dataset.

A repository that ships only code does nothing. A repository that ships only
data opts in and never touches the code train at all: data has its own scaffold
feature group, so `DEVKIT_FEATURES_DISABLED=release` does not strip it.

## Adopting the lane

### 1. `.vig-os` keys

Set these in the repository's `.vig-os`
([template](../assets/workspace/.vig-os)) and re-run `install.sh` to scaffold:

| Key | Default | Meaning |
|---|---|---|
| `DEVKIT_DATA_RELEASE` | `false` | `true` scaffolds the three data-release workflows and the `devkit:data-release` recipe block in `justfile.gh`. |
| `DEVKIT_DATA_TAG_PREFIX` | `data-` | Data tag namespace. Must be non-empty, must not equal `DEVKIT_TAG_PREFIX`, and neither prefix may be a string prefix of the other (so a code prefix `v` and a data prefix `v2` are refused — scaffold-time checks). An explicit `DEVKIT_DATA_TAG_PREFIX=` empty assignment is refused; delete the key to pick up the `data-` default. |
| `DEVKIT_DATA_VERSION_SOURCE` | — (required) | `<repo-relative path>#<RFC 6901 JSON pointer>`, e.g. `data/catalog.json#/data_version`. |
| `DEVKIT_DATA_PUBKEY` | `docs/security/data-signing-key.pub` | Committed minisign public key the lane verifies every release against before upload. |

The three keys are registered in the `resolve-toolchain` action's allowlist, so
every scaffolded workflow surfaces them as job outputs without further wiring.

### 2. Generate and commit the signing key

Generate a minisign keypair on a trusted machine. **Commit the public key only;
the secret key goes into the repository's Actions secrets.**

```bash
minisign -G \
  -p docs/security/data-signing-key.pub \
  -s ~/data-signing-key.sec
git add docs/security/data-signing-key.pub
```

The default path is `docs/security/data-signing-key.pub`; override with
`DEVKIT_DATA_PUBKEY` if you want it elsewhere, but it **must be tracked by git**
— `data-release preflight` fails if the file is untracked (consumers verify
against a key they can audit in-tree).

### 3. Repository secrets and the Release App

The data-release lane stores every signing / Release-App secret as
**environment secrets** on a GitHub deployment environment named
`data-release`, and the scaffolded `publish` job binds to that environment so
the secrets are only readable from a ref the environment's deployment branch
policy admits. This mirrors the [`DEVKIT_COMMIT_APP_ENVIRONMENT`](WORKFLOW_SECURITY.md#where-the-credentials-live-devkit_commit_app_environment)
pattern that gates the code train's Commit-App token mint.

**Setup order matters — do it before the first release.** The workflow
already carries `environment: data-release`, and a bound job whose environment
does not exist **auto-creates an unprotected one**, which silently defeats
the whole point. So:

1. **Create the `data-release` environment** (Settings → Environments → New
   environment).
2. **Add its deployment branch policy** (*Selected branches and tags*), with
   `main` as the only admitted ref. The data lane only ever signs and
   publishes from `main` — both the `package` and `publish` jobs carry
   `if: github.ref == 'refs/heads/main'`, so a `workflow_dispatch` from a
   topic branch cannot mint the token or sign a bundle even if the
   environment were open.
3. **No required reviewers.** The data lane's human gate is the PR that
   changes `DEVKIT_DATA_VERSION_SOURCE`; a reviewer gate on this environment
   would inject a second approval into every run and stall it on a
   deployment review.
4. **Add the secrets below as environment secrets** on the `data-release`
   environment (not as repository or organization secrets).

| Secret | Purpose |
|---|---|
| `DATA_SIGNING_KEY` | The minisign secret key, verbatim (the file bytes from `-s`). |
| `DATA_SIGNING_KEY_PASSWORD` | Password for the secret key. Leave unset if the key has none. |
| `RELEASE_APP_CLIENT_ID` | The Release App's client id. Used for the tag push (the tag-ruleset bypass actor; see [`docs/RELEASE_CYCLE.md`](RELEASE_CYCLE.md)). |
| `RELEASE_APP_PRIVATE_KEY` | The Release App's private key, PEM form. |

`DATA_SIGNING_KEY` is read only by the `sign` job (bound to the
`data-release` environment); the `Release App` secrets are read only by
`publish` (same binding). Both jobs run a loud inline presence check at
the top of the step that reads the secret, so an unwired secret fails
fast rather than silently skipping the signing or the tag push. The
lane-wide `preflight` job runs outside the environment binding and
cannot inspect env-scoped secrets; it still refuses the lane when the
version source or the public key is wrong.

The **Release App** is the same App the code train uses to push tags past tag
rulesets. Provision it with the `gh-app-provision` tool documented in
[`docs/GITHUB_APP_PROVISIONING.md`](GITHUB_APP_PROVISIONING.md) (or the
`/devkit:app-provision` skill). A code-train repo that already has a Release App
reuses it; a data-only repo provisions one the same way.

### 4. Implement `just data-pack <version> <outdir>`

The payload builder is **repo-owned**. The devkit does *not* ship a
`data-pack` stub: `just` errors on duplicate recipes imported from
`justfile.gh` and `justfile.project`, so a stub would permanently shadow the
consumer's own implementation. Define `data-pack` in your `justfile.project`
instead (imported after `justfile.gh`):

```make
# justfile.project
data-pack version outdir:
    #!/usr/bin/env bash
    set -euo pipefail
    mkdir -p "{{ outdir }}/payload"
    # Write every file belonging to data version {{ version }} under
    # {{ outdir }}/payload/. Determinism is on you — the devkit's
    # `data-release package` step reads this tree and builds a byte-stable
    # tar.zst from it.
```

The data-release workflow probes `just --summary` before packaging and fails
with an actionable `::error::` annotation if `data-pack` is not defined. The
devkit's `data-release package` step then reads `<outdir>/payload/` and
produces the archive, `MANIFEST.json` and `.minisig` in `<outdir>/`.

### 5. Preflight

Before the first release, run:

```bash
uv run data-release preflight --repo <owner>/<repo>
```

This checks that the version source resolves and parses as CalVer, that
the public key is a parseable minisign key tracked by git, and (with
`--repo`) that `data-release.yml` is active on the repository. It
**cannot** check the environment-scoped `DATA_SIGNING_KEY` from outside
the environment; that presence check runs inline in the `sign` job and
fails loudly when the secret is empty. Exit code is `0` when every check
passes, `1` when any invariant failed, `2` on usage/config errors.

## Cutting a data release

### 1. Bump the version

```bash
just data-bump
```

This runs `data-release version next` against the existing data tags and the
file's current value, then writes the result back with `data-release version
write`. The CalVer rule is:

- if the current UTC month is newer than every published version, the next
  version is `YYYY.M.0`;
- otherwise it is the highest MICRO in this month + 1;
- gaps are never refilled, and tombstoned tag names count as used.

### 2. Open a PR and merge to `main`

The PR review is the lane's human gate. Merging the version-file change to
`main` is what triggers the release — there is no release branch, no release PR
and no changelog freeze.

### 3. `data-release.yml` runs

The workflow is triggered on `push: branches: [main]` and `workflow_dispatch`,
with `concurrency: data-release, cancel-in-progress: false`. There is no
`paths:` filter — GitHub's `paths` only evaluates the first 300 changed files,
which a many-small data merge can exceed silently — so the workflow runs on
every push to `main` and the `resolve` job compares versions.

Jobs, in order:

1. **`preflight`** — `data-release preflight`. The version source is readable
   and valid CalVer, the public key is committed and parses as a minisign
   key, and (optionally) `data-release.yml` is `active` on the repository.
   Preflight does **not** bind the `data-release` deployment environment,
   so it cannot read env-scoped secrets; the signing-secret presence
   check lives inside the `sign` job itself (which does bind the
   environment), failing loudly with an `::error::` annotation when
   `DATA_SIGNING_KEY` is empty.
2. **`resolve`** — reads the claimed version and computes the
   `(tag × release)` state. Exits green with no outputs when there is nothing
   to do.

   | Tag exists | Release exists | Action |
   |---|---|---|
   | yes | yes | `noop` |
   | no | yes | **refuse** (release present without a tag) |
   | yes | no | `resume` (re-upload, re-publish) |
   | no | no | `release` (new version) |

   "Is there a release?" is decided by HTTP 404 specifically on the status
   line returned by `gh api -i`; any other non-200 response fails the job
   rather than being classified as absence.
3. **`verify`** — `uses: ./.github/workflows/ci.yml`. No bytes are published
   that CI has not passed. `ci.yml` gains a `workflow_call` trigger for this.
   The caller declares a permissions set equal to the union of every called
   `ci.yml` job's job-level permissions — GitHub refuses the call otherwise.
4. **`package`** — (gated on `github.ref == 'refs/heads/main'`) probes that
   the consumer has defined `just data-pack`, runs `just data-pack` and
   `data-release package --commit $(git rev-parse HEAD)` **with no signing
   env in scope**, and uploads an **unsigned** artefact containing
   `MANIFEST.json` plus the archives named in it. The raw `payload/`
   tree never leaves the packaging job. The job does not bind to the
   `data-release` environment, so the signing secret is not readable from
   here — the pack step and any consumer `just data-pack` logic never see
   the signing key material. On a `resume`, checkout targets the existing
   tag's commit (not `github.sha`) so the archive is bit-identical to the
   first attempt.
5. **`sign`** — (gated on `github.ref == 'refs/heads/main'`, bound to the
   `data-release` deployment environment) installs `minisign` via the
   shared `setup-minisign` composite action (nixpkgs when `nix` is on
   `PATH`, otherwise `apt-get` — using `sudo` only if it is on `PATH`,
   so the step works in root containers that ship no `sudo`), downloads
   the unsigned artefact from `package`, writes `$DATA_SIGNING_KEY` to
   `$RUNNER_TEMP/minisign.key` under `umask 077` with a `shred` trap,
   runs `data-release sign`, then `data-release verify --offline`, and
   uploads the signed artefact (`MANIFEST.json` + `MANIFEST.json.minisig`
   - the declared archives). An inline presence check at the top of the
   sign step fails loudly with an `::error::` annotation when
   `DATA_SIGNING_KEY` is empty — a safety net in addition to the
   `preflight` job and the environment's branch policy.
6. **`publish`** — (gated on `github.ref == 'refs/heads/main'`, bound to
   the `data-release` deployment environment, depends on `sign`) pushes
   the data tag with the Release App token. The token is supplied through
   `http.<base>.extraheader` via `GIT_CONFIG_COUNT` / `GIT_CONFIG_KEY_0`
   / `GIT_CONFIG_VALUE_0`, so it is carried in an HTTP header and never
   appears in `ps(1)` or the shell audit log; the push URL is a plain
   `https://github.com/<owner>/<repo>.git` and the token is not persisted
   to `.git/config`. Then: creates or adopts a **draft** release — the
   adoption step lists every page of `/releases` and filters by `tag_name`
   (the `releases/tags/<tag>` endpoint only returns published releases, so
   a leftover draft from an interrupted run would be invisible there). It
   adopts only a draft; a published release for the tag or an API error
   fails the step instead of creating a duplicate draft —,
   uploads only the signed manifest, its `.minisig` and the archives
   named in `MANIFEST.json`, attests the archive with
   `actions/attest-build-provenance`, then undrafts with `GITHUB_TOKEN`
   and `--latest=false`. `GITHUB_TOKEN` fires **no** `release: published`
   workflows, so the code train's publish hooks never run on a data tag;
   `--latest=false` keeps `/releases/latest` pointing at the newest code
   release.
7. **`landed`** — runs `data-release verify <tag>` against the
   just-published release and `data-release reconcile --tag <tag>`, so the
   asset `state=uploaded` and `.digest == manifest` checks are applied to
   the tag the run just created without racing the default-branch version
   file. On a PRIVATE repo, downloads route through the REST asset
   endpoint `https://api.github.com/repos/<owner>/<repo>/releases/assets/<id>`
   (asset ids resolved from the release JSON) with `Accept:
   application/octet-stream` and an `Authorization: token $GH_TOKEN`
   header; the custom opener strips the header on any cross-host 302 so
   the token never reaches the signed storage URL's host. The public
   `/releases/download/<tag>/<name>` URL returns HTTP 404 on a private
   repo even with a valid admin token, so the lane never routes
   authenticated downloads through it.
8. **`mirror`** — calls the consumer-seeded `data-release-mirror.yml`
   `workflow_call` seam with the published tag as `tag` input. Named
   optional secrets (`HF_TOKEN`, `OCI_PASSWORD`, `ZENODO_TOKEN`) are
   declared on the seam and forwarded explicitly from `data-release.yml`
   — there is no blanket `secrets: inherit`. The shipped default is a
   no-op; a consumer that wires a real publisher must gate it on a
   repository variable and fail fast on a missing token inside the step
   with a shell presence check (see [Mirrors](#mirrors)).

### Recovery

When a run is interrupted after the tag has been pushed, re-dispatch
`data-release.yml` (`gh workflow run data-release.yml`). The `resolve` job sees
`(tag=yes, release=no)` and takes the **resume** path: it checks out the
**existing tag's commit** (not `main`'s HEAD, so the archive is byte-identical
to the first attempt), reuses the existing tag, adopts any pre-existing draft
release, re-uploads the assets with `--clobber` and undrafts.

The `(tag=no, release=yes)` state is a **refusal**, not a recovery path: the
workflow stops with an error. Published releases are immutable org-wide (code
train policy applies here too). If a data release lands wrong, **fix forward**
with the next MICRO; never delete a published release or its tag.

## What gets published

Three assets, in one GitHub Release on the data tag, plus a separate
attestation:

| Asset | Content |
|---|---|
| `<name>-data-<version>.tar.zst` | Deterministic PAX tar of `payload/` (members POSIX-sorted, `mtime=0`, uid/gid `0`, no owner names, mode `0644`/`0755` — the exec bit is preserved when set, otherwise `0644`), compressed with zstd level 19. PAX (not USTAR) so a payload name beyond 100 bytes stays deterministic. `<name>` is the repo name after `/`. |
| `MANIFEST.json` | `{"schema": 1, "repo", "tag", "version", "file_count", "files": {relpath: {"sha256", "size"}}, "archives": [{"name", "sha256", "size"}], "commit": "<40-hex>"?}`. Canonical JSON: sorted keys, 2-space indent, UTF-8, `\n`-terminated. The optional `commit` field is the source git sha the archive was built from (`git rev-parse HEAD` in the package step); on a `resume` it ties the signed bytes back to the first attempt's tree. Archive names are plain basenames matching `^[A-Za-z0-9._-]+$`; file keys are NFC-normalised and may not be absolute or contain `..`. |
| `MANIFEST.json.minisig` | minisign signature over `MANIFEST.json` bytes. Trusted comment: `repo=<r> tag=<t> version=<v> manifest_sha256=<hex>`. |

A [sigstore build attestation](https://docs.github.com/en/actions/security-guides/using-artifact-attestations-to-establish-provenance-for-builds)
is produced on top, keyed on the archive bytes, as a **separate** provenance
claim.

### Hard gates (the workflow fails if any trips)

- **File-count floor.** `file_count >= 1` (or a configured `--min-files`).
- **Set equality.** The archive's members must equal the manifest's keys; a
  mismatch prints both directions.
- **Path safety.** No absolute paths, no `..`, no symlinks leaving the payload,
  no case-insensitive collisions (Unicode NFC + casefold), no control
  characters in names, non-regular files refused.
- **Tag identity.** The `--tag` body must equal `<prefix><version>` and carry
  no leading/trailing whitespace; a mismatch fails as a config error before
  anything is written.
- **Size ceiling.** The archive must be at most **2 GiB** (GitHub's per-asset
  release-upload limit). Sharding is a follow-up.
- **Signature required.** A signature that fails to verify against the
  committed public key fails the job **before anything is uploaded**.

## Verifying a release (consumer)

### Via the CLI (recommended)

`data-release verify` is the reference implementation and the only verifier
that walks the full chain. Install `vig-utils` (and `minisign` on `PATH`) and
run:

```bash
# Online: resolves repo from the git remote or $GITHUB_REPOSITORY.
data-release verify data-2026.12.0

# Offline, against a directory you have already downloaded:
data-release verify ./release-bundle/ --offline

# Offline, against an archive (siblings pulled from the same directory):
data-release verify ./release-bundle/<name>-data-2026.12.0.tar.zst --offline

# Point at a specific key, repo and output format:
data-release verify data-2026.12.0 \
  --pubkey docs/security/data-signing-key.pub \
  --repo my-org/my-dataset \
  --json
```

The verifier runs, in order:

1. minisign signature on `MANIFEST.json` against the pinned public key.
   For a `verify <tag>` target, the signature is checked **before any
   manifest-named archive is downloaded** — a tampered manifest otherwise
   names (and writes) archives under names that could escape the workdir.
2. manifest structural gates — `schema in {1}`, `file_count == len(files)`,
   file keys non-empty and NFC-normalised with no absolute path or `..`
   components, archive `name` matches `^[A-Za-z0-9._-]+$` with no
   duplicates, and every entry carries `sha256`/`size`.
3. trusted-comment identity — `manifest_sha256` matches the manifest's
   bytes, `repo`/`tag`/`version` equal the manifest's fields, the trusted
   comment's `tag` equals the requested tag (when one was named — catches
   a replay of an older release), and the signed `repo` equals the
   caller's (when one is known from `--repo`, `$GITHUB_REPOSITORY`, the
   git remote or the tag target) — a bundle signed for `vig-os/sample`
   never passes as a release of `evil-org/stolen`.
4. for an archive target (`verify ./.../<name>.tar.zst`), the named file's
   basename must be a declared archive — a random file next to a
   MANIFEST.json cannot pass as the real archive.
5. each archive's sha256 and size equal the manifest's `archives[]` entry.
6. each **member**'s sha256 — walked directly out of the archive by default,
   or re-hashed on disk when `--extracted <DIR>` names a tree. Rogue files
   in the extracted tree that the manifest does not name are rejected as
   tampered.

For a `verify <tag>` target against a private repository, the verifier
routes every download through the **REST asset endpoint**
`https://api.github.com/repos/<owner>/<repo>/releases/assets/<id>` with
`Accept: application/octet-stream` and `Authorization: token
$GH_TOKEN` (or `$GITHUB_TOKEN`) when set — the asset id is looked up
once from the release JSON (`GET /repos/<r>/releases/tags/<tag>`) and
every named asset (`MANIFEST.json`, `.minisig`, archives) is fetched
through that endpoint. The public `/releases/download/<tag>/<name>` URL
returns HTTP 404 on a private repo even with a valid admin token, so
the lane never routes authenticated downloads through it. An opener
**strips the `Authorization` header on any cross-host 302** so the
token reaches the API host but not the signed storage URL the endpoint
redirects to; same-host redirects keep the header. When no token is
set the verifier uses the public `/releases/download/` URL
unauthenticated — public releases keep working. A manifest-declared
asset that the release does not carry raises a `DataReleaseError`
naming the missing asset, not a bare HTTP 404 from the storage host.
The `MANIFEST.json` / `MANIFEST.json.minisig` fetches are capped at
64 MiB and 4 KiB respectively so a tampered endpoint cannot stream
unbounded filler into the consumer.

Exit codes:

| Code | Meaning |
|---|---|
| `0` | Verified. |
| `1` | Invariant failure or tampering. |
| `2` | Usage or configuration error (bad flag, missing pubkey, unresolved repo, an incompatible flag combination — `--extracted` or `--partial` on a tag target, `--partial` without `--extracted`, a non-directory `--extracted`). |
| `3` | `--extracted` + `--partial` only: files are missing but nothing is tampered. The result prints `status=incomplete` plus the verified count and a `missing: a, b, c` line on stderr. Without `--partial`, missing files are `1`. |

### Finding the latest release

**Never use `/releases/latest`** — it serves the newest **code** release, which
is why the workflow undrafts with `--latest=false` in the first place. Resolve
"latest" from the data tag namespace with **numeric** ordering (versions compare
as integer tuples, never as strings — `2026.10.0` is newer than `2026.9.3`):

```bash
gh api "repos/<owner>/<repo>/git/matching-refs/tags/data-" \
  --jq '.[].ref' |
  sed 's|refs/tags/||' |
  sort -t. -k1,1nr -k2,2nr -k3,3nr |
  head -n1
```

Then feed the result to `data-release verify <tag>`.

### Standalone (no `vig-utils` on the consumer)

A consumer that cannot install `vig-utils` can still verify a release with
`minisign` and `sha256sum` alone, provided they pin the public key by value:

```bash
TAG=data-2026.12.0
NAME=my-dataset-data-2026.12.0.tar.zst
BASE="https://github.com/<owner>/<repo>/releases/download/${TAG}"

curl -sSLO "${BASE}/${NAME}"
curl -sSLO "${BASE}/MANIFEST.json"
curl -sSLO "${BASE}/MANIFEST.json.minisig"

# 1. Verify the signature against your PINNED public key (checked into this
#    consumer by hand, or carried alongside your code).
minisign -V -p data-signing-key.pub \
  -m MANIFEST.json \
  -x MANIFEST.json.minisig

# 2. Verify the archive sha256 matches the manifest's claim.
EXPECTED=$(jq -r '.archives[] | select(.name == "'"${NAME}"'") | .sha256' \
  MANIFEST.json)
ACTUAL=$(sha256sum "${NAME}" | awk '{print $1}')
[ "${EXPECTED}" = "${ACTUAL}" ] || { echo "archive sha256 mismatch"; exit 1; }

# 3. Verify the trusted comment pins the tag you asked for (not an older
#    release served as a newer one).
minisign -V -p data-signing-key.pub \
  -m MANIFEST.json \
  -x MANIFEST.json.minisig \
  -o | grep -Fq "tag=${TAG}" || { echo "trusted comment tag mismatch"; exit 1; }

# 4. Only now extract.
tar --zstd -xvf "${NAME}"
```

Rules, in short:

- **Verify before extract.** Signature first, trusted-comment tag identity
  second, archive bytes third, members last.
- **Pin the key by value.** A key fetched at verify time is only as trustworthy
  as the channel you fetched it over.
- **Resolve "latest" numerically from the data tag namespace**, never from
  `/releases/latest` and never from a single `/releases` page.

## Reconcile

`data-release-reconcile.yml` runs weekly (Sundays at 03:17 UTC) and on dispatch,
and `just data-release-status` runs the same code locally:

```bash
just data-release-status
# equivalent:
uv run data-release reconcile
```

`reconcile` walks the lane's invariant end-to-end: the version claimed on the
default branch is **published**, **complete** (every manifest member is
reachable) and **verifies** against the committed public key. It never trusts
the latest release; it reads the version file, computes the expected tag and
checks that one. `reconcile --tag <tag>` lets the `landed` workflow job
check the tag it just pushed without racing the default-branch version file.

The weekly job runs on `GITHUB_TOKEN` with `issues: write`. On a failed run it
opens or updates a tracking issue labelled `data-release-reconcile` under
`if: always()`, attaches the `--report` output, and then fails the job. On a
passing run it closes any open tracker. The `--report` body is always
written — including on an exception path — so the issue carries context
when `reconcile` crashed rather than returned. Status values returned by
`reconcile`:

| Status | Exit | Meaning |
|---|---|---|
| `ok` | 0 | Everything checks out. |
| `violated` | 1 | The invariant is broken: the tag is not published (HTTP 404), the release is a draft, assets are missing / not `uploaded`, a release asset's `.digest` disagrees with the manifest, the published `MANIFEST.json` is invalid, or an archive member is tampered. |
| `undetermined` | 2 | A precondition failed: no GitHub token, bad config, a malformed tombstone line, a 200-with-non-object body from the release-lookup API, an HTTP 5xx on the MANIFEST download, or any `gh api` call that returned something which was neither 200 nor 404. The 404 vs. non-200 split is read from the `gh api -i` status line, not a stderr substring, so an uninformative error cannot be misclassified; HTTP 5xx and network errors on the manifest download are promoted from "violated" to "undetermined" because the API is transiently down, not broken. |

## Mirrors

`data-release-mirror.yml` is a **seeded, consumer-owned** `workflow_call` seam.
The shipped default is a no-op: it exists so an upgrade never overwrites a
consumer's real mirror and so the trigger surface is already in place. The
scaffolded `data-release.yml` already calls this seam from its `mirror` job
after `landed` with `tag: <data-tag>` as input — a consumer that wires a
real publisher cannot forget to flip a gate, and the lane carries no
blanket `secrets: inherit` on the call (least privilege: declare the
secrets the called workflow needs on the called workflow itself).

Enable a mirror by **declared state**: a repository variable enables the
mirror, and a missing token for an enabled mirror **fails** the job rather
than silently skipping it (the nucl-parquet #283 failure mode — mirrors that
stayed green while pushing nothing).

Copy the recipe you want into the seeded file and replace the default job.

### Hugging Face dataset

Push the **real files** and the signed manifest at a pinned revision. Do not
publish a container that re-packages the archive — the mirror card should name
the same bytes the GitHub Release serves, and a container is a second artefact
nothing cross-checks.

The job gate uses `vars.MIRROR_HF` (the `secrets` context is unavailable in
`if:`; actionlint rejects it); token presence is checked inside the step
with a shell test so a missing token fails loudly instead of silently
skipping (the nucl-parquet #283 failure mode).

```yaml
jobs:
  mirror-hf:
    if: vars.MIRROR_HF == 'true'
    runs-on: ubuntu-26.04
    steps:
      - name: Fail fast on missing token
        env:
          HF_TOKEN: ${{ secrets.HF_TOKEN }}
        run: |
          if [ -z "$HF_TOKEN" ]; then
            echo "::error::MIRROR_HF is enabled but HF_TOKEN is not set"
            exit 1
          fi

      - uses: actions/checkout@v5
      - run: pip install "huggingface_hub>=0.25"

      - name: Upload to HF dataset at a pinned revision
        env:
          HF_TOKEN: ${{ secrets.HF_TOKEN }}
          TAG: ${{ inputs.tag }}
        run: |
          # Download the release's real files first.
          BASE="https://github.com/${{ github.repository }}/releases/download/${TAG}"
          mkdir mirror && cd mirror
          for f in MANIFEST.json MANIFEST.json.minisig *-data-*.tar.zst; do
            curl -sSLO "${BASE}/${f}" || true
          done
          # Push to the HF dataset repo at a revision named after the tag.
          hf upload "<org>/<dataset>" . --repo-type dataset \
            --revision "${TAG}" --commit-message "Mirror ${TAG}"
```

### OCI (ORAS)

Push the archive, manifest and signature as an OCI artefact. Any
credentials-aware OCI registry works. The job gate uses `vars.MIRROR_OCI`;
token presence is a shell test inside the step.

```yaml
jobs:
  mirror-oci:
    if: vars.MIRROR_OCI == 'true'
    runs-on: ubuntu-26.04
    steps:
      - name: Fail fast on missing credentials
        env:
          OCI_PASSWORD: ${{ secrets.OCI_PASSWORD }}
        run: |
          if [ -z "$OCI_PASSWORD" ]; then
            echo "::error::MIRROR_OCI is enabled but OCI_PASSWORD is not set"
            exit 1
          fi

      - uses: actions/checkout@v5
      - uses: oras-project/setup-oras@v1

      - name: Push OCI artefact
        env:
          OCI_USER: ${{ vars.OCI_USER }}
          OCI_PASSWORD: ${{ secrets.OCI_PASSWORD }}
          OCI_REGISTRY: ${{ vars.OCI_REGISTRY }}
          TAG: ${{ inputs.tag }}
        run: |
          BASE="https://github.com/${{ github.repository }}/releases/download/${TAG}"
          mkdir mirror && cd mirror
          curl -sSLO "${BASE}/MANIFEST.json"
          curl -sSLO "${BASE}/MANIFEST.json.minisig"
          curl -sSLO "${BASE}/"*.tar.zst
          echo "${OCI_PASSWORD}" | oras login "${OCI_REGISTRY}" \
            --username "${OCI_USER}" --password-stdin
          # ``./*.tar.zst`` avoids SC2035: a file name that starts with
          # ``-`` would otherwise be interpreted as an oras flag.
          oras push "${OCI_REGISTRY}/<org>/<dataset>:${TAG}" \
            ./*.tar.zst MANIFEST.json MANIFEST.json.minisig
```

### Zenodo

Zenodo archives the **source tree** through its GitHub integration, not
release assets. To publish the archive itself as a Zenodo record, use its REST
API with a `ZENODO_TOKEN`. The job gate uses `vars.MIRROR_ZENODO`; the token
presence check is a shell test inside the step.

```yaml
jobs:
  mirror-zenodo:
    if: vars.MIRROR_ZENODO == 'true'
    runs-on: ubuntu-26.04
    steps:
      - name: Fail fast on missing token
        env:
          ZENODO_TOKEN: ${{ secrets.ZENODO_TOKEN }}
        run: |
          if [ -z "$ZENODO_TOKEN" ]; then
            echo "::error::MIRROR_ZENODO is enabled but ZENODO_TOKEN is not set"
            exit 1
          fi

      # Upload the archive and manifest via the Zenodo API. See
      # https://developers.zenodo.org/ for the deposition workflow.
```

### Retiring a mirror

Flip the enabling repository variable to `false` (or delete it). The scaffold
is preserved across upgrades; delete the job body to make the no-op explicit.
Never leave a mirror enabled with its token revoked: the fail-fast check is
the point — a green run that pushed nothing is the failure mode this seam
exists to prevent.

## Limits and not-yet-supported

- **Archive ceiling.** GitHub refuses release assets over 2 GiB, so the
  packager refuses too. A payload larger than 2 GiB needs **sharding**, which
  is not implemented yet.
- **The many-small regime.** Datasets with tens of thousands of files are
  packaged correctly (set-equality and file-count gates apply) but there is no
  streaming consumer helper and no `probe-target` recipe beyond GitHub
  Releases yet.
- **The tessera provider (`.tsra`).** [`vig-os/tessera`](https://github.com/vig-os/tessera)
  is the intended opt-in second package format. It waits on upstream work
  (vig-os/tessera#1189 format freeze and read-compat, #1190 directory paths in
  `blob-series`, #1191 sealed release identity + per-member sha256, #1192 OCI
  in the release binary, and #824 reproducible file bytes) before it can land
  as a provider here.
- **Pluggable providers (`bagit`, `oci-native`, `frictionless`, `custom`)**
  are not shipped. With one package format, the provider seam is speculative;
  it will appear when the tessera provider lands.
- **A signed `data-releases.json` index** for consumer-side latest resolution
  is a follow-up. Today, consumers walk the tag namespace numerically as
  shown above.

## Related documentation

- [`docs/rfcs/ADR-data-release-lane.md`](rfcs/ADR-data-release-lane.md) — the
  decision and its rationale (SSoT for *why*).
- [`docs/RELEASE_CYCLE.md`](RELEASE_CYCLE.md) — the code train. The data lane
  reuses its Release App.
- [`docs/DOWNSTREAM_RELEASE.md`](DOWNSTREAM_RELEASE.md) — consumer release
  workflows; this document is its sibling for data.
- [`docs/GITHUB_APP_PROVISIONING.md`](GITHUB_APP_PROVISIONING.md) — provisioning
  the Release App that pushes the data tag.
- [`docs/WORKFLOW_SECURITY.md`](WORKFLOW_SECURITY.md) — the App/token model
  behind every scaffolded workflow.
