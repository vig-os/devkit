#!/bin/bash
# Initialize workspace by copying template files
#
# Usage: init-workspace [--force] [--no-prompts] [--smoke-test] [--preview] [--mode MODE] [--workflow MODEL] [--prune-devcontainer]
#
# Options:
#   --force       Overwrite existing files (for upgrades)
#   --no-prompts  Run non-interactively (requires SHORT_NAME env var)
#   --smoke-test  Deploy smoke-test-specific assets
#   --preview     Print the add/overwrite/preserve/delete report an upgrade
#                 would produce, then exit 0 without touching the tree (#886)
#   --prune-devcontainer
#                 In direnv/bare mode, also remove a PRE-EXISTING .devcontainer/
#                 (a container→direnv/bare migration cleanup, #990). Without it
#                 the #738 default is non-destructive and keeps it. Interactive
#                 runs prompt once when a populated .devcontainer/ is detected.
#                 Rejected in devcontainer/both modes.
#   --mode MODE   Delivery mode: devcontainer | direnv | both | bare
#                 devcontainer  scaffold .devcontainer/ only (no flake.nix/.envrc)
#                 direnv        scaffold flake.nix + .envrc only (no .devcontainer/)
#                 both          scaffold everything (default)
#                 bare          standards only: justfiles, hooks, host-native CI
#                               (no .devcontainer/, no flake.nix/.envrc)
#                 Unset: read DEVKIT_MODE from the workspace .vig-os manifest,
#                 else prompt interactively / default to "both" with --no-prompts
#   --workflow MODEL  Workflow model: gitflow | trunk (#1205)
#                 gitflow  long-lived dev + main with sync-main-to-dev.yml (default)
#                 trunk    feature/bugfix/chore straight to main; releases fork
#                          release/X.Y.Z from main and merge back into main; the
#                          dev branch and sync-main-to-dev.yml disappear
#                 Unset: read DEVKIT_WORKFLOW from the workspace .vig-os manifest,
#                 else default to gitflow
#
# Environment variables (used with --no-prompts):
#   SHORT_NAME           - Project short name (required unless the workspace
#                          .vig-os persists DEVKIT_PROJECT, #885)
#   ORG_NAME             - Organization name (optional, defaults to DEVKIT_ORG
#                          from .vig-os, else the GITHUB_REPOSITORY owner
#                          segment, else the literal "vigOS")
#   GITHUB_REPOSITORY    - owner/repo for Renovate preset extends (optional if
#                          persisted as DEVKIT_REPO or origin is github.com)
#   VIG_OS_VERSION       - Override the DEVKIT_VERSION pinned in the scaffolded
#                          .vig-os (optional; install.sh forwards its --version, #852)
#
# The workspace .vig-os is the project's declarative manifest (#885): the
# delivery mode and identity resolved by this script are written back to it,
# so upgrades of a manifest-bearing repo are non-interactive and
# shape-preserving with no flags. Precedence: flag/env > .vig-os > prompt/default.

set -euo pipefail

# Defaults match the in-image layout; overridable so the scaffold can be
# exercised end-to-end from tests against temporary directories.
TEMPLATE_DIR="${TEMPLATE_DIR:-/root/assets/workspace}"
# Strip a trailing slash at the single assignment site (#1703): every walk keyed
# on the template maps a source path into the workspace by stripping a
# `$TEMPLATE_DIR/` prefix, and `find` output never carries a trailing slash — so
# a `.../workspace//` prefix strips NOTHING, every relative path stays absolute,
# no destination resolves, and the u+w sweep, the +x sweep and the --preview
# classifier each exit 0 having done nothing at all. The rsync transfer-root
# `"$TEMPLATE_DIR/"` and the `dirname` below are unaffected either way.
TEMPLATE_DIR="${TEMPLATE_DIR%/}"
WORKSPACE_DIR="${WORKSPACE_DIR:-/workspace}"
# Authoritative built-tag record baked into the image by the flake (#921): the
# fallback pin source when VIG_OS_VERSION is unset (a raw `podman run ...
# init-workspace.sh` upgrade forwards no env). Overridable for tests.
VERSION_FILE="${VERSION_FILE:-/root/assets/VERSION}"
FORCE=false
NO_PROMPTS=false
SMOKE_TEST=false
PREVIEW=false
# Opt-in removal of a PRE-EXISTING .devcontainer/ in direnv/bare mode (#990).
PRUNE_DEVCONTAINER=false
# Delivery mode: devcontainer | direnv | both | bare. Empty = manifest, prompt, or "both".
MODE=""
# Workflow model: gitflow | trunk. Empty = manifest, or the gitflow default (#1205).
WORKFLOW_MODEL=""

# Names the template copy never transfers (#1700). The rsync `--exclude=` patterns
# derived below are BASENAME patterns, so they prune at any depth — and the image
# bakes a `.venv` into the template tree (#735, `python3 -m venv` in flake.nix).
# Single source of truth for both copy branches and for emit_template_candidates,
# so no walk keyed on the template can reach a destination the copy never wrote.
COPY_PRUNE_NAMES=(.git .venv)
COPY_PRUNE_EXCLUDES=()
for _prune_name in "${COPY_PRUNE_NAMES[@]}"; do
    COPY_PRUNE_EXCLUDES+=("--exclude=$_prune_name")
done
unset _prune_name

# One shared walk for every pass keyed on the template (#1700): the u+w sweep
# below, the placeholder substitution and the +x sweep all mapped template paths
# to workspace paths with the same hand-rolled `find` idiom but diverging prunes,
# so only the substitution walk (#1693) skipped the baked venv. This emitter
# prunes COPY_PRUNE_NAMES by name at any depth — the copy's own SSoT — and emits
# NUL-delimited WORKSPACE destinations; each caller supplies the `find`
# predicates its pass needs (a type filter, a name glob) and keeps its own
# destination filter. With no predicate every entry below the root is emitted,
# directories included, which is what the u+w sweep needs.
emit_template_candidates() {
    local src_dir="${1%/}"
    shift
    # Basename prunes, mirroring the copy rsync's basename --exclude patterns.
    local -a prune=()
    local prune_name
    for prune_name in "${COPY_PRUNE_NAMES[@]}"; do
        prune+=(-name "$prune_name" -o)
    done
    unset 'prune[-1]'
    local src_path
    while IFS= read -r -d '' src_path; do
        printf '%s\0' "$WORKSPACE_DIR/${src_path#"$src_dir"/}"
    done < <(find -L "$src_dir" -mindepth 1 \
        \( "${prune[@]}" \) -prune -o "${@:--true}" -print0)
}

# Files to preserve during --force upgrades (never overwrite if they exist)
# These are user/project customization files that should survive upgrades
PRESERVE_FILES=(
    ".devcontainer/docker-compose.project.yaml"
    ".devcontainer/docker-compose.local.yaml"
    "README.md"
    "CHANGELOG.md"
    "LICENSE"
    ".github/CODEOWNERS"
    ".github/workflows/release-extension.yml"
    # Mutating counterpart to release-extension.yml (#1059): consumers replace
    # this no-op with release-branch preparation, so an upgrade must never
    # clobber their implementation — same preserved class as release-extension.
    ".github/workflows/prepare-release-extension.yml"
    # Standalone publish seam on `release: published` (#1746): consumers replace
    # the default no-op with crates.io / PyPI / registry publishes, so an upgrade
    # must never clobber it — same preserved class as the two seams above.
    ".github/workflows/publish-release-extension.yml"
    # CI extension seam (#1761): the fourth consumer-owned seam, called
    # unconditionally from the managed ci.yml as the `extension` job and
    # aggregated by the CI Summary gate — same preserved class as the three
    # release-process seams above, but for CI rather than release.
    ".github/workflows/ci-extension.yml"
    "justfile.project"
    # Personal, gitignored recipes (#1054): the file's own header promises it is
    # preserved on upgrade, but it was absent here — so a re-scaffold silently
    # overwrote personal recipes. Align the mechanism with the promise (same
    # silent-clobber class as justfile.project/#878/#913).
    "justfile.local"
    "renovate.json"
    # direnv/flake stub (#640): the user owns the extraPackages block, so a
    # dev-env upgrade must never clobber it — same class as justfile.project.
    "flake.nix"
    ".envrc"
    # The consumer owns its project manifest (#738): a (re)scaffold must never
    # overwrite an existing pyproject.toml. The scaffold is language-neutral and
    # ships none (#929); a Python consumer brings their own (e.g. via the opt-in
    # `nix flake init -t ...#python` template, #930), and it is preserved here.
    "pyproject.toml"
    # The Rust pack's base tool configs (#1496 L1): seeded once from
    # lang.d/rust/ by seed_language_statics, consumer-owned from then on —
    # rustfmt/clippy/deny policy is per-repo (#1400's ~30% deliberate
    # divergence), so an upgrade must never reset it.
    "rustfmt.toml"
    "clippy.toml"
    "deny.toml"
    # The consumer owns its hook configuration (#878): repos carry repo-specific
    # global/per-hook `exclude:` patterns (data tables, generated files, PEM
    # marker literals) that a template overwrite silently destroyed — the hook
    # suite then rewrote files it must never touch. Preserved like
    # justfile.project; the upgrade prints a diff against the template below so
    # hook-stack evolution stays visible.
    ".pre-commit-config.yaml"
    # The consumer owns its spell-check exceptions (#913): repos curate
    # repo-specific extend-words/extend-exclude that a template overwrite
    # silently destroyed, so the typos hook then flagged legitimate domain
    # terms. Preserved like .pre-commit-config.yaml; the upgrade prints a diff
    # against the template below. (The alternate spellings the `typos` tool also
    # reads — legacy `_typos.toml` and undotted `typos.toml` — are handled at
    # copy time, #913/#1280.)
    ".typos.toml"
    # The consumer owns its lint-rule exceptions (#1099): repos add repo-specific
    # yamllint `ignore:` globs / rule disables and pymarkdown rule tweaks that a
    # template overwrite silently destroyed, so the hook then flagged legitimate
    # content. Preserved like .typos.toml; the upgrade prints a diff against the
    # template below so lint-rule evolution stays visible. `.pymarkdown` is the
    # strict-JSON config pymarkdown actually reads (md0xx rule settings); like
    # renovate.json it carries no banner but is preserved all the same, while
    # `.pymarkdown.config.md` is its human-readable doc companion.
    ".yamllint"
    ".pymarkdown"
    ".pymarkdown.config.md"
    # The consumer owns its runner-label declarations (#1660): the actionlint
    # hook shipped alongside this file rejects any LITERAL runs-on label absent
    # from actionlint's built-in list, and this config is the only way to teach
    # it one — so a repo naming its own self-hosted label must be able to add it
    # and keep it. Preserved like .yamllint/.pymarkdown above; the upgrade
    # prints a diff against the template so a new baseline label stays visible.
    ".github/actionlint.yaml"
    # The consumer owns its repo-ROOT ignores (#1092): the managed root
    # .gitignore is overwritten on every upgrade, and git honors a repo-root
    # ignore only from that root .gitignore — so there was no durable committed
    # home for root-level ignores. .gitignore.project is that home (mirroring
    # justfile.project): preserved here, and its contents are appended to the
    # regenerated .gitignore by render_gitignore below so they survive upgrades.
    ".gitignore.project"
    # The harness config and procedure seeds (#2122, ADR-harness §1): written
    # once when the default-off `harness` group is enabled, then the consumer's
    # own. Never overwritten, and never pruned when the group is disabled — the
    # same rule as the release-extension.yml seams.
    "docs/process/harness.yaml"
    "docs/process/ownership.yaml"
    "docs/process/operating-model.md"
    "docs/tracking/milestones.yaml"
    "docs/tracking/now.yaml"
    # The context seeds (#2124, ADR-harness §7): the root AGENTS.md, the root
    # CLAUDE.md shim (only `@AGENTS.md`, so it carries no banner) and the NOW
    # page, which `harness render` rewrites whatever it holds (no banner
    # either). A consumer's own root CLAUDE.md is never overwritten.
    "AGENTS.md"
    "CLAUDE.md"
    "docs/NOW.md"
)

# Base recipes the shipped .github/workflows/ci.yml depends on (sync, precommit,
# test) plus their template siblings. Since 0.4.0 they live in justfile.project,
# which is preserved on upgrade — a pre-0.4.0 consumer never receives them and
# in-container CI fails with "justfile does not contain recipe 'sync'" (#877).
# The upgrade repair below appends the missing ones from the template.
CI_CONTRACT_RECIPES=(lint format precommit test test-cov sync update)

# Directory this script ships in (beside it in the image): the source of its
# library, the justfile.d/ and gitignore.d/ fragment trees and the smoke-test
# overlay.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Co-located with init-workspace.sh in the image; path is dynamic at runtime.
# shellcheck disable=SC1091
source "$SCRIPT_DIR/parse-github-remote-lib.sh"

# Parse arguments
while [[ $# -gt 0 ]]; do
    case "$1" in
        --force)
            FORCE=true
            shift
            ;;
        --no-prompts)
            NO_PROMPTS=true
            shift
            ;;
        --smoke-test)
            SMOKE_TEST=true
            shift
            ;;
        --preview)
            PREVIEW=true
            shift
            ;;
        --prune-devcontainer)
            PRUNE_DEVCONTAINER=true
            shift
            ;;
        --mode)
            MODE="$2"
            shift 2
            ;;
        --mode=*)
            MODE="${1#--mode=}"
            shift
            ;;
        --workflow)
            WORKFLOW_MODEL="$2"
            shift 2
            ;;
        --workflow=*)
            WORKFLOW_MODEL="${1#--workflow=}"
            shift
            ;;
        *)
            echo "Unknown option: $1" >&2
            echo "Usage: init-workspace [--force] [--no-prompts] [--smoke-test] [--preview] [--mode MODE] [--workflow MODEL] [--prune-devcontainer]" >&2
            exit 1
            ;;
    esac
done

# Validate delivery mode (empty handled later: prompt, or default to "both").
case "$MODE" in
    ""|devcontainer|direnv|both|bare) ;;
    *)
        echo "Error: Invalid --mode: $MODE (expected: devcontainer | direnv | both | bare)" >&2
        exit 1
        ;;
esac

# Validate the workflow model (empty resolves from manifest/default later, #1205).
case "$WORKFLOW_MODEL" in
    ""|gitflow|trunk) ;;
    *)
        echo "::error::Invalid --workflow: $WORKFLOW_MODEL (expected: gitflow | trunk)" >&2
        exit 1
        ;;
esac

# Smoke mode must run unattended and allow overwriting existing content.
if [[ "$SMOKE_TEST" == "true" ]]; then
    NO_PROMPTS=true
    FORCE=true
fi

# A preview is by definition of an upgrade (#886): ride the --force report
# path (and pass the "workspace not empty" check) without requiring an
# explicit --force. The preview exits right after the report, before any
# mutation.
if [[ "$PREVIEW" == "true" ]]; then
    FORCE=true
fi

# Check if running in interactive mode (only if prompts are needed)
if [[ "$NO_PROMPTS" != "true" ]] && [[ ! -t 0 ]]; then
    echo "Error: This script requires an interactive terminal." >&2
    echo "" >&2
    echo "Please run with the -it flags:" >&2
    echo "  podman run -it --rm -v \"./:/workspace\" ghcr.io/vig-os/devcontainer:latest /root/assets/init-workspace.sh" >&2
    echo "  docker run -it --rm -v \"./:/workspace\" ghcr.io/vig-os/devcontainer:latest /root/assets/init-workspace.sh" >&2
    exit 1
fi

# Check if template directory exists
if [[ ! -d "$TEMPLATE_DIR" ]]; then
    echo "Error: Template directory not found at $TEMPLATE_DIR" >&2
    exit 1
fi

# Function to check if workspace is effectively empty
is_workspace_empty() {
    # Count non-hidden files and directories (excluding .git)
    local count
    count=$(find "$WORKSPACE_DIR" -mindepth 1 -maxdepth 1 \
        ! -name '.git' ! -name '.*' 2>/dev/null | wc -l)

    # Also check for .git only (common case)
    if [[ -d "$WORKSPACE_DIR/.git" ]] && [[ $count -eq 0 ]]; then
        return 0  # Empty except for .git
    fi

    [[ $count -eq 0 ]]
}

# Check if workspace has content
if ! is_workspace_empty && [[ "$FORCE" != "true" ]]; then
    echo "Error: Workspace is not empty. Use --force to overwrite existing files." >&2
    echo "Current workspace contents:" >&2
    find "$WORKSPACE_DIR" -maxdepth 1 -mindepth 1 -exec ls -ld {} \; 2>/dev/null | head -10 >&2
    exit 1
fi

# ── .vig-os project manifest (#885) ───────────────────────────────────────────
# The workspace .vig-os persists the delivery mode, identity, and (reserved)
# capability modules. Read it before any prompt/default so a manifest-bearing
# repo (re)scaffolds its own shape; precedence stays flag/env > .vig-os >
# prompt/default. Same tolerant line-based parsing as every other consumer
# (unknown keys ignored, quotes stripped).

VIG_OS_MANIFEST="$WORKSPACE_DIR/.vig-os"

# Print the value of manifest key $2 in file $1; return 1 when absent.
read_manifest_value() {
    local file="$1" key="$2" line value
    [[ -f "$file" ]] || return 1
    while IFS= read -r line || [[ -n "${line:-}" ]]; do
        [[ -z "${line//[[:space:]]/}" ]] && continue
        [[ "$line" =~ ^[[:space:]]*# ]] && continue
        case "$line" in
            "$key"=*)
                value="${line#*=}"
                value="${value#"${value%%[![:space:]]*}"}"
                value="${value%"${value##*[![:space:]]}"}"
                if [[ "$value" =~ ^\".*\"$ ]]; then
                    value="${value:1:-1}"
                elif [[ "$value" =~ ^\'.*\'$ ]]; then
                    value="${value:1:-1}"
                fi
                [[ -n "$value" ]] || return 1
                echo "$value"
                return 0
                ;;
        esac
    done < "$file"
    return 1
}

# Persist manifest key $1 with value $2 in the scaffolded .vig-os: replace the
# existing line, or append it (self-documenting upgrade of a legacy
# version-only file). Same sed pattern as the #852 version pin.
write_manifest_value() {
    local key="$1" value="$2" value_escaped
    [[ -f "$VIG_OS_MANIFEST" ]] || return 0
    if grep -q "^${key}=" "$VIG_OS_MANIFEST"; then
        value_escaped=$(printf '%s\n' "$value" | sed 's/[&/\]/\\&/g')
        sed -i "s/^${key}=.*/${key}=${value_escaped}/" "$VIG_OS_MANIFEST"
    else
        printf '%s=%s\n' "$key" "$value" >> "$VIG_OS_MANIFEST"
    fi
}

# Validate a 5-field cron expression (minute hour day-of-month month
# day-of-week). A loose per-field charset check — digits, `*`, ranges, steps,
# and lists — that rejects the wrong field count and stray characters so a
# malformed DEVKIT_SYNC_SCHEDULE fails loudly at scaffold time rather than
# silently disabling the schedule in GitHub Actions (#1228).
is_valid_cron() {
    local expr="$1" field
    local -a fields
    read -ra fields <<< "$expr"
    [[ ${#fields[@]} -eq 5 ]] || return 1
    for field in "${fields[@]}"; do
        [[ "$field" =~ ^[0-9A-Za-z*,/-]+$ ]] || return 1
    done
    return 0
}

MANIFEST_MODE="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_MODE || true)"
MANIFEST_PROJECT="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_PROJECT || true)"
MANIFEST_ORG="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_ORG || true)"
MANIFEST_REPO="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_REPO || true)"
MANIFEST_MODULES="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_MODULES || true)"
MANIFEST_GLOSSARY="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_GLOSSARY || true)"
MANIFEST_GLOSSARY_SOURCES="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_GLOSSARY_SOURCES || true)"
MANIFEST_TYPST_SKIP="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_TYPST_SKIP || true)"
MANIFEST_TYPST_FONT_PATHS="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_TYPST_FONT_PATHS || true)"
MANIFEST_TAG_PREFIX="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_TAG_PREFIX || true)"
MANIFEST_RELEASE_REQUIRED_APPROVALS="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_RELEASE_REQUIRED_APPROVALS || true)"
if [[ -n "$MANIFEST_RELEASE_REQUIRED_APPROVALS" && ! "$MANIFEST_RELEASE_REQUIRED_APPROVALS" =~ ^[0-9]+$ ]]; then
    echo "Error: Invalid DEVKIT_RELEASE_REQUIRED_APPROVALS (expected a non-negative integer)" >&2
    exit 1
fi
MANIFEST_PRERELEASE_FORMAT="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_PRERELEASE_FORMAT || true)"
MANIFEST_FLOATING_TAGS="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_FLOATING_TAGS || true)"
MANIFEST_CI_RUNNER="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_CI_RUNNER || true)"
MANIFEST_CI_LANE_SIZES="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_CI_LANE_SIZES || true)"
MANIFEST_CI_CONTAINER_RUNNERS="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_CI_CONTAINER_RUNNERS || true)"
MANIFEST_DEV_PROFILE_PATH="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_DEV_PROFILE_PATH || true)"
MANIFEST_WORKFLOW="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_WORKFLOW || true)"
MANIFEST_SYNC_TARGET="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_SYNC_TARGET || true)"
MANIFEST_SYNC_SCHEDULE="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_SYNC_SCHEDULE || true)"
MANIFEST_COMMIT_APP_ENVIRONMENT="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_COMMIT_APP_ENVIRONMENT || true)"
MANIFEST_FEATURES_DISABLED="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_FEATURES_DISABLED || true)"
MANIFEST_FEATURES_ENABLED="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_FEATURES_ENABLED || true)"
MANIFEST_LICENSE="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_LICENSE || true)"

MANIFEST_REFS_POLICY="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_REFS_POLICY || true)"
MANIFEST_COMMIT_TYPES="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_COMMIT_TYPES || true)"
MANIFEST_REFS_OPTIONAL_TYPES="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_REFS_OPTIONAL_TYPES || true)"
MANIFEST_BRANCH_TYPES="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_BRANCH_TYPES || true)"

# devkit-upgrade knobs (#1296): runtime-only keys consumed by the scaffolded
# devkit-upgrade.yml at run time (not rendered here) — read them solely to write
# them back below, so an upgrade preserves a consumer's opt-out / exclusions.
MANIFEST_AUTO_UPGRADE="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_AUTO_UPGRADE || true)"
MANIFEST_UPGRADE_EXCLUDE="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_UPGRADE_EXCLUDE || true)"
MANIFEST_DRIFT_CHECK="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_DRIFT_CHECK || true)"
# Pinned devkit flake-input advance (#1752): runtime-only, consumed host-side by
# install.sh after the scaffold — read solely to guard and write it back.
MANIFEST_FLAKE_PIN_ADVANCE="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_FLAKE_PIN_ADVANCE || true)"

# Declared project languages (#1478): read before the template overwrite, both to
# seed the sticky declaration further down and to write it back — the template
# ships the key empty, so without the read an upgrade would erase the declaration.
MANIFEST_LANGUAGES="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_LANGUAGES || true)"

# The pin this workspace carried BEFORE this run rewrites it (#1348). Read here,
# far ahead of the #852 rewrite further down, because it is the only evidence of
# which devkit generation produced the tree we are upgrading — and the
# retired-paths prune is gated on it. The legacy pre-#781 DEVCONTAINER_VERSION
# key counts: repos still on it are the oldest ones, i.e. exactly the population
# carrying the oldest leftovers. Empty on a fresh install (no manifest yet),
# which disables the prune — no evidence, no deletion.
PREVIOUS_PIN="$(read_manifest_value "$VIG_OS_MANIFEST" DEVKIT_VERSION \
    || read_manifest_value "$VIG_OS_MANIFEST" DEVCONTAINER_VERSION || true)"

# The OWNER/REPO placeholder (written when no origin was resolvable) must not
# mask a now-detectable git origin on a later upgrade.
[[ "$MANIFEST_REPO" == "OWNER/REPO" ]] && MANIFEST_REPO=""

# Project lane sizes (#1927): validate before any scaffold write. Keep this
# grammar aligned with resolve-toolchain; neither path tolerates duplicate lanes.
validate_lane_sizes() {
    local remaining="$1," entry lane seen=","
    [[ -n "$1" ]] || return 0
    while [[ -n "$remaining" ]]; do
        entry="${remaining%%,*}"
        remaining="${remaining#*,}"
        entry="${entry#"${entry%%[![:space:]]*}"}"
        entry="${entry%"${entry##*[![:space:]]}"}"
        if [[ ! "$entry" =~ ^(lint|test|extension|release-test)=(small|large|xlarge)$ ]]; then
            echo "Error: invalid DEVKIT_CI_LANE_SIZES: expected comma-separated lane=size entries (lint, test, extension, release-test; small, large, xlarge)." >&2
            return 1
        fi
        lane="${entry%%=*}"
        if [[ "$seen" == *",$lane,"* ]]; then
            echo "Error: Duplicate lane $lane in DEVKIT_CI_LANE_SIZES." >&2
            return 1
        fi
        seen+="$lane,"
    done
}
validate_lane_sizes "$MANIFEST_CI_LANE_SIZES" || exit 1

# A corrupt persisted mode must not silently fall back to "both" — that would
# reshape the repo. Refuse loudly instead.
case "$MANIFEST_MODE" in
    ""|devcontainer|direnv|both|bare) ;;
    *)
        echo "Error: Invalid DEVKIT_MODE in $VIG_OS_MANIFEST: $MANIFEST_MODE (expected: devcontainer | direnv | both | bare)" >&2
        exit 1
        ;;
esac

# Mode switching is destructive (e.g. both -> direnv deletes .devcontainer/)
# and owned by the upgrade-guard flow — it must never happen implicitly. An
# explicit --mode that contradicts the persisted DEVKIT_MODE refuses;
# --preview stays available as the way to inspect a would-be switch first.
# (--smoke-test redeploys a CI checkout from scratch and is exempt.)
if [[ -n "$MODE" && -n "$MANIFEST_MODE" && "$MODE" != "$MANIFEST_MODE" \
    && "$PREVIEW" != "true" && "$SMOKE_TEST" != "true" ]]; then
    echo "Error: requested --mode $MODE contradicts the persisted DEVKIT_MODE=$MANIFEST_MODE in .vig-os." >&2
    echo "" >&2
    echo "Mode switching reshapes the workspace and never happens implicitly:" >&2
    echo "  1. Inspect the would-be change first:  init-workspace --preview --mode $MODE" >&2
    echo "  2. Keep the persisted mode by omitting --mode, or" >&2
    echo "  3. Switch deliberately: set DEVKIT_MODE=$MODE in .vig-os on a dedicated," >&2
    echo "     clean upgrade branch (see the upgrade preflight guard in MIGRATION.md)" >&2
    echo "     and re-run the upgrade." >&2
    exit 1
fi

# A corrupt persisted workflow model must not silently fall back to gitflow —
# that would reshape the release topology. Refuse loudly (mirrors DEVKIT_MODE).
case "$MANIFEST_WORKFLOW" in
    ""|gitflow|trunk) ;;
    *)
        echo "Error: Invalid DEVKIT_WORKFLOW in $VIG_OS_MANIFEST: $MANIFEST_WORKFLOW (expected: gitflow | trunk)" >&2
        exit 1
        ;;
esac

# Switching the workflow model reshapes the release topology (trunk drops the
# dev branch + sync-main-to-dev.yml) and, like a mode switch, must never happen
# implicitly. An explicit --workflow that contradicts the persisted
# DEVKIT_WORKFLOW refuses; --preview inspects the would-be switch first.
# (--smoke-test redeploys a CI checkout from scratch and is exempt.)
if [[ -n "$WORKFLOW_MODEL" && -n "$MANIFEST_WORKFLOW" && "$WORKFLOW_MODEL" != "$MANIFEST_WORKFLOW" \
    && "$PREVIEW" != "true" && "$SMOKE_TEST" != "true" ]]; then
    echo "Error: requested --workflow $WORKFLOW_MODEL contradicts the persisted DEVKIT_WORKFLOW=$MANIFEST_WORKFLOW in .vig-os." >&2
    echo "" >&2
    echo "Switching the workflow model reshapes the release topology and never happens implicitly:" >&2
    echo "  1. Inspect the would-be change first:  init-workspace --preview --workflow $WORKFLOW_MODEL" >&2
    echo "  2. Keep the persisted model by omitting --workflow, or" >&2
    echo "  3. Switch deliberately: set DEVKIT_WORKFLOW=$WORKFLOW_MODEL in .vig-os on a dedicated," >&2
    echo "     clean upgrade branch and re-run the upgrade." >&2
    exit 1
fi

# sync-issues target branch (#1228): the value is spliced into single-quoted
# YAML, sed replacement text, and the bootstrap step's double-quoted shell
# assignment (executed at sync runtime with the App token in scope) — so the
# LOAD-BEARING guard is a strict charset allowlist. git check-ref-format alone
# is NOT enough: it accepts quotes, `$`, backticks, `;`, `|`, `#`, `&` … which
# would render invalid YAML, crash the render seds, or inject commands. The
# ref-format check is kept on top to also refuse git-illegal shapes the
# allowlist admits (e.g. `bad..name`, a trailing `/` or `.lock`). Pure
# `.vig-os` key (no CLI flag), so only format guards — no contradiction guard
# as for --mode / --workflow.
if [[ -n "$MANIFEST_SYNC_TARGET" ]]; then
    if [[ ! "$MANIFEST_SYNC_TARGET" =~ ^[A-Za-z0-9._/-]+$ ]] \
        || ! git check-ref-format "refs/heads/$MANIFEST_SYNC_TARGET" >/dev/null 2>&1; then
        echo "Error: Invalid DEVKIT_SYNC_TARGET in $VIG_OS_MANIFEST: $MANIFEST_SYNC_TARGET (expected a valid git branch name using only [A-Za-z0-9._/-])" >&2
        exit 1
    fi
fi

# sync-issues schedule (#1228): validate the 5-field cron loudly — a bad cron
# silently disables the schedule trigger in GitHub Actions.
if [[ -n "$MANIFEST_SYNC_SCHEDULE" ]] && ! is_valid_cron "$MANIFEST_SYNC_SCHEDULE"; then
    echo "Error: Invalid DEVKIT_SYNC_SCHEDULE in $VIG_OS_MANIFEST: $MANIFEST_SYNC_SCHEDULE (expected a 5-field cron expression, e.g. '0 2 * * *')" >&2
    exit 1
fi

# Commit-App environment binding (#1710): the value is rendered into the
# workflows as a SINGLE-QUOTED YAML scalar (`environment: '<name>'`) via a sed
# replacement — unlike DEVKIT_SYNC_TARGET's mixed quoted/unquoted splices above,
# this key is quoted unconditionally (see render_commit_app_environment()
# below). The LOAD-BEARING guard is still a strict charset allowlist: it refuses
# `'`, so the quoted splice never needs escaping. GitHub itself constrains an
# environment name only to "<= 255 characters, case-insensitive, unique within
# the repository", and therefore accepts names (quotes, `$`, backticks, `&`,
# `#`, `|`, `/`, inner spaces) that the allowlist alone rules out — without it,
# such a name could still break the quoting or crash/mis-splice the render sed.
# Pure `.vig-os` key (no CLI flag), so only a format guard.
if [[ -n "$MANIFEST_COMMIT_APP_ENVIRONMENT" ]]; then
    if [[ ! "$MANIFEST_COMMIT_APP_ENVIRONMENT" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] \
        || ((${#MANIFEST_COMMIT_APP_ENVIRONMENT} > 255)); then
        echo "Error: Invalid DEVKIT_COMMIT_APP_ENVIRONMENT in $VIG_OS_MANIFEST: $MANIFEST_COMMIT_APP_ENVIRONMENT (expected a GitHub environment name of at most 255 characters using only [A-Za-z0-9._-] and starting with a letter or digit)" >&2
        exit 1
    fi
fi

# Scaffold feature-group registry (#1284, #2122; ADR-harness §1): every group
# with its default. A default-on group is active unless listed in
# DEVKIT_FEATURES_DISABLED; a default-off group is active only when listed in
# DEVKIT_FEATURES_ENABLED. Both keys are comma-separated and whitespace-tolerant
# (like DEVKIT_FLOATING_TAGS/CI_RUNNER), parsed and validated loudly here into
# DISABLED_FEATURES[] / ENABLED_FEATURES[]: an unknown name aborts, and so does a
# name in the key that cannot change it (a default-on group in ENABLED, a
# default-off group in DISABLED, so also any group in both). Each name has
# exactly one meaningful key, and a typo can never silently do nothing. Pure
# `.vig-os` keys (no CLI flag), so only a format guard: no contradiction guard
# as for --mode / --workflow. One `name:default` word per group; the consumer
# matrix (scripts/consumer-matrix/render-cell.sh) reads this line verbatim.
FEATURE_GROUPS=(release:on renovate:on sync-issues:on scanning:on gh-templates:on skills:on worktree:on devkit-upgrade:on actionlint:on harness:off)

# Print, one per line, the registered groups whose default is $1 (on | off), in
# registry order.
feature_groups_by_default() {
    local want="$1" entry
    for entry in "${FEATURE_GROUPS[@]}"; do
        [[ "${entry##*:}" == "$want" ]] && printf '%s\n' "${entry%%:*}"
    done
    return 0
}

# Print the default (on | off) of registered group $1; fail for an unknown name.
feature_default() {
    local name="$1" entry
    for entry in "${FEATURE_GROUPS[@]}"; do
        [[ "${entry%%:*}" == "$name" ]] && { printf '%s\n' "${entry##*:}"; return 0; }
    done
    return 1
}

# Validate manifest key $1 (raw value $2), which may name only groups whose
# default is $3, and print its group names one per line. Fails (after an error
# on stderr) on an unknown name or a group whose default makes this key
# meaningless for it; the caller aborts the scaffold.
parse_feature_list() {
    local key="$1" raw="$2" want="$3" feat default expected
    local -a raw_features
    [[ -n "$raw" ]] || return 0
    expected="$(feature_groups_by_default "$want" | paste -sd, - | sed 's/,/, /g')"
    IFS=',' read -ra raw_features <<< "$raw"
    for feat in "${raw_features[@]}"; do
        # Trim surrounding whitespace (leading + trailing).
        feat="${feat#"${feat%%[![:space:]]*}"}"
        feat="${feat%"${feat##*[![:space:]]}"}"
        [[ -z "$feat" ]] && continue
        if ! default="$(feature_default "$feat")"; then
            echo "Error: Invalid $key in $VIG_OS_MANIFEST: $feat (expected a comma-separated subset of: $expected)" >&2
            return 1
        fi
        if [[ "$default" != "$want" ]]; then
            if [[ "$default" == "on" ]]; then
                echo "Error: Invalid $key in $VIG_OS_MANIFEST: '$feat' in $key is a default-on feature group, active unless listed in DEVKIT_FEATURES_DISABLED; naming it here would do nothing (#2122)." >&2
            else
                echo "Error: Invalid $key in $VIG_OS_MANIFEST: '$feat' in $key is a default-off feature group, active only when listed in DEVKIT_FEATURES_ENABLED; naming it here would do nothing (#2122)." >&2
            fi
            return 1
        fi
        printf '%s\n' "$feat"
    done
}

DISABLED_FEATURES=()
ENABLED_FEATURES=()
_features="$(parse_feature_list DEVKIT_FEATURES_DISABLED "$MANIFEST_FEATURES_DISABLED" on)" || exit 1
while IFS= read -r _feat; do
    [[ -n "$_feat" ]] && DISABLED_FEATURES+=("$_feat")
done <<< "$_features"
_features="$(parse_feature_list DEVKIT_FEATURES_ENABLED "$MANIFEST_FEATURES_ENABLED" off)" || exit 1
while IFS= read -r _feat; do
    [[ -n "$_feat" ]] && ENABLED_FEATURES+=("$_feat")
done <<< "$_features"

# True when scaffold feature group $1 is active (#2122): a default-on group not
# in DISABLED_FEATURES, or a default-off group in ENABLED_FEATURES. Both lists
# come from the tree's `.vig-os` as read BEFORE the template overwrite (and
# written back unchanged), so during an upgrade this is also the answer to
# "was group $1 active at the previous pin" that the group-guarded retirement
# prune needs (retired_group_paths, ADR-harness §6). That answer is the
# manifest keys plus TODAY's registry defaults, not the defaults of the pinned
# release: correct as long as no group's default ever flips (`skills` and
# `worktree` were default-on throughout 1.x). A group whose default flips must
# have its effective set recorded in the manifest first. An unregistered name
# is never active.
feature_active() {
    local name="$1" default f
    default="$(feature_default "$name")" || return 1
    if [[ "$default" == "on" ]]; then
        for f in "${DISABLED_FEATURES[@]}"; do
            [[ "$f" == "$name" ]] && return 1
        done
        return 0
    fi
    for f in "${ENABLED_FEATURES[@]}"; do
        [[ "$f" == "$name" ]] && return 0
    done
    return 1
}

# Groups that 2.0.0 retired (#2123, ADR-harness §6): tombstones that stay valid
# names, because an unknown name aborts the scaffold and manifests still list
# them. They ship nothing; their 1.x paths are pruned by retired_group_paths,
# and notice_retired_feature_groups (below version_lt) says so.
RETIRED_FEATURE_GROUPS=(skills worktree)

# Every registered group that is NOT active, in registry order: the set whose
# paths the copy-exclude, the --preview DELETIONS report and the post-copy prune
# withhold. With neither key set this is exactly the default-off groups.
INACTIVE_FEATURES=()
while IFS= read -r _feat; do
    feature_active "$_feat" || INACTIVE_FEATURES+=("$_feat")
done < <(for _entry in "${FEATURE_GROUPS[@]}"; do printf '%s\n' "${_entry%%:*}"; done)

# Workflows that exist only under the gitflow workflow model (#1205): the
# long-lived dev branch's sync bridge, and the hotfix lane that cuts a release
# from main *instead of* dev (#1625) — redundant where every release already
# cuts from main. A trunk workspace never receives them (rsync exclude), the
# --preview ADDED classifier skips them, and an upgrade from gitflow prunes a
# leftover copy (DELETIONS report + post-copy prune).
TRUNK_EXCLUDED_WORKFLOWS=(
    ".github/workflows/sync-main-to-dev.yml"
    ".github/workflows/prepare-hotfix.yml"
)

# True when scaffold path $1 is copy-excluded by the trunk workflow model.
trunk_excluded() {
    local path="$1" x
    [[ "$WORKFLOW_MODEL" == "trunk" ]] || return 1
    for x in "${TRUNK_EXCLUDED_WORKFLOWS[@]}"; do
        [[ "$x" == "$path" ]] && return 0
    done
    return 1
}

# Contradiction notice (#1284): a disabled sync-issues feature removes
# sync-issues.yml, so DEVKIT_SYNC_TARGET / DEVKIT_SYNC_SCHEDULE have nothing to
# steer. Warn (never abort — the keys are inert, not invalid) so the combination
# is not silently confusing.
if ! feature_active sync-issues && [[ -n "$MANIFEST_SYNC_TARGET" || -n "$MANIFEST_SYNC_SCHEDULE" ]]; then
    echo "Notice: sync-issues feature disabled (DEVKIT_FEATURES_DISABLED); DEVKIT_SYNC_TARGET/DEVKIT_SYNC_SCHEDULE will have no effect (#1284)." >&2
fi

# Composition notice (#1758): mirror mode's only fold-back is the release train
# (#1424), rendered into release-core.yml — which a disabled release group
# prunes. The mirror then never reaches the trunk and the trunk's archive
# freezes at the switch. A legitimate interim choice, so warn, never abort.
if ! feature_active release && feature_active sync-issues && [[ -n "$MANIFEST_SYNC_TARGET" ]]; then
    echo "Notice: DEVKIT_SYNC_TARGET mirror has no fold-back — the release feature is disabled (DEVKIT_FEATURES_DISABLED), so the mirror is never merged back and the trunk's issue/PR archive stops updating (#1758)." >&2
fi

# Refs policy (#1282): scaffold-time knob steering the Refs enforcement of the
# validate-commit-msg hook and CI's validate-commit-range. Pure `.vig-os` key
# (no CLI flag), so only a value guard — empty resolves to the chore-optional
# default. Refuse an unknown value loudly (mirrors the DEVKIT_WORKFLOW guard).
case "$MANIFEST_REFS_POLICY" in
    ""|chore-optional|optional|required) ;;
    *)
        echo "Error: Invalid DEVKIT_REFS_POLICY in $VIG_OS_MANIFEST: $MANIFEST_REFS_POLICY (expected: chore-optional | optional | required)" >&2
        exit 1
        ;;
esac

# License template (#1651): apache-2.0 (default) | proprietary | none. The
# scaffold ADDS a LICENSE when the consumer has none (add-if-absent, like
# CHANGELOG.md), which for a private repo is not a neutral default — it labels
# confidential material as openly licensed, and deleting the file was never
# durable because the next `--force` re-added it. This knob is the axis the
# feature groups cannot express: the file is not on/off but a CHOICE of text.
#
#   apache-2.0  the shipped template, byte-for-byte today's behavior;
#   proprietary an all-rights-reserved notice rendered from assets/licenses/;
#   none        devkit does not manage LICENSE at all — a one-time delete
#               sticks, and an existing file is left untouched (never deleted:
#               a license is the repo's legal record, like its CHANGELOG).
#
# Pure `.vig-os` key (no CLI flag), so only a value guard — an unknown value
# must abort rather than silently fall back to Apache on a repo that asked for
# a proprietary notice (mirrors the DEVKIT_REFS_POLICY guard).
case "$MANIFEST_LICENSE" in
    ""|apache-2.0|proprietary|none) ;;
    *)
        echo "Error: Invalid DEVKIT_LICENSE in $VIG_OS_MANIFEST: $MANIFEST_LICENSE (expected: apache-2.0 | proprietary | none)" >&2
        exit 1
        ;;
esac
RESOLVED_LICENSE="${MANIFEST_LICENSE:-apache-2.0}"

# Commit types (#1431): DEVKIT_COMMIT_TYPES is a comma-separated (whitespace-
# tolerant, like DEVKIT_FEATURES_DISABLED) FULL REPLACEMENT of the approved
# commit types, steering the validate-commit-msg hook's `--types` arg and CI's
# validate-commit-range from this one key. The value is spliced into sed
# replacement text and YAML, so the LOAD-BEARING guard is a strict per-entry
# charset allowlist (mirrors DEVKIT_SYNC_TARGET): refuse anything but
# lowercase alphanumerics loudly. Resolves into RESOLVED_COMMIT_TYPES — the
# 11-type default when the key is empty — which BOTH renderers consume
# (render_commit_types and render_refs_policy's `optional` expansion).
DEFAULT_COMMIT_TYPES="feat,fix,docs,chore,refactor,perf,test,ci,build,revert,style"
RESOLVED_COMMIT_TYPES=""
if [[ -n "$MANIFEST_COMMIT_TYPES" ]]; then
    IFS=',' read -ra _raw_types <<< "$MANIFEST_COMMIT_TYPES"
    for _type in "${_raw_types[@]}"; do
        # Trim surrounding whitespace (leading + trailing).
        _type="${_type#"${_type%%[![:space:]]*}"}"
        _type="${_type%"${_type##*[![:space:]]}"}"
        [[ -z "$_type" ]] && continue
        if [[ ! "$_type" =~ ^[a-z][a-z0-9]*$ ]]; then
            echo "Error: Invalid DEVKIT_COMMIT_TYPES in $VIG_OS_MANIFEST: $_type (expected a comma-separated list of lowercase alphanumeric commit types, e.g. 'feat,fix,chore,record')" >&2
            exit 1
        fi
        RESOLVED_COMMIT_TYPES+="${RESOLVED_COMMIT_TYPES:+,}$_type"
    done
    # Bot-type notice (never abort — a deliberate removal is allowed, but
    # never silent, mirroring the #1284 contradiction notice): Renovate
    # commits `chore(deps)` and devkit-upgrade commits `build(devkit)` in
    # consumer repos; dropping either fails those bot PRs in commit-checks.
    if [[ -n "$RESOLVED_COMMIT_TYPES" ]]; then
        for _bot_type in chore build; do
            if [[ ",$RESOLVED_COMMIT_TYPES," != *",$_bot_type,"* ]]; then
                echo "Notice: DEVKIT_COMMIT_TYPES omits '$_bot_type' — Renovate/devkit-upgrade bot commits use it; their PRs will fail commit-checks (#1431)." >&2
            fi
        done
    fi
fi
# An all-blank value (e.g. `DEVKIT_COMMIT_TYPES= ,`) falls back to the default.
RESOLVED_COMMIT_TYPES="${RESOLVED_COMMIT_TYPES:-$DEFAULT_COMMIT_TYPES}"

# Refs-optional types (#1633): DEVKIT_REFS_OPTIONAL_TYPES is a comma-separated
# (whitespace-tolerant) FULL REPLACEMENT list of the commit types that may omit
# the `Refs:` line — the generalization of DEVKIT_REFS_POLICY, whose "some types
# exempt" case is hardcoded to the literal `chore` and so cannot exempt a custom
# DEVKIT_COMMIT_TYPES entry without exempting every type. The value is spliced
# into sed replacement text and YAML like DEVKIT_COMMIT_TYPES, so the same
# LOAD-BEARING per-entry charset allowlist applies; entries must additionally be
# a SUBSET of the resolved approved types (exempting a type the validator would
# reject anyway is a manifest bug, not a policy). Resolves — together with the
# policy enum, which stays sugar over this list — into
# RESOLVED_REFS_OPTIONAL_TYPES, the single value render_refs_policy renders and
# resolve-toolchain mirrors for CI.
DEFAULT_REFS_OPTIONAL_TYPES="chore"
RESOLVED_REFS_OPTIONAL_TYPES=""
if [[ -n "$MANIFEST_REFS_OPTIONAL_TYPES" ]]; then
    IFS=',' read -ra _raw_rtypes <<< "$MANIFEST_REFS_OPTIONAL_TYPES"
    for _rtype in "${_raw_rtypes[@]}"; do
        # Trim surrounding whitespace (leading + trailing).
        _rtype="${_rtype#"${_rtype%%[![:space:]]*}"}"
        _rtype="${_rtype%"${_rtype##*[![:space:]]}"}"
        [[ -z "$_rtype" ]] && continue
        if [[ ! "$_rtype" =~ ^[a-z][a-z0-9]*$ ]]; then
            echo "Error: Invalid DEVKIT_REFS_OPTIONAL_TYPES in $VIG_OS_MANIFEST: $_rtype (expected a comma-separated list of lowercase alphanumeric commit types, e.g. 'chore,record')" >&2
            exit 1
        fi
        if [[ ",$RESOLVED_COMMIT_TYPES," != *",$_rtype,"* ]]; then
            echo "Error: Invalid DEVKIT_REFS_OPTIONAL_TYPES in $VIG_OS_MANIFEST: $_rtype is not one of the approved commit types ($RESOLVED_COMMIT_TYPES) — add it to DEVKIT_COMMIT_TYPES first (#1633)" >&2
            exit 1
        fi
        RESOLVED_REFS_OPTIONAL_TYPES+="${RESOLVED_REFS_OPTIONAL_TYPES:+,}$_rtype"
    done
fi
if [[ -z "$RESOLVED_REFS_OPTIONAL_TYPES" ]]; then
    # Absent (or all-blank) => the policy enum decides, exactly as before:
    # `optional` mirrors the RESOLVED approved-types list (#1431) so the hook
    # never requires Refs for a type it just accepted; `required` uses a `none`
    # sentinel type (no real commit is type `none`, and the CLI treats an empty
    # --refs-optional-types as falsy => the {chore} default).
    case "$MANIFEST_REFS_POLICY" in
        optional) RESOLVED_REFS_OPTIONAL_TYPES="$RESOLVED_COMMIT_TYPES" ;;
        required) RESOLVED_REFS_OPTIONAL_TYPES="none" ;;
        *) RESOLVED_REFS_OPTIONAL_TYPES="$DEFAULT_REFS_OPTIONAL_TYPES" ;;
    esac
elif [[ -n "$MANIFEST_REFS_POLICY" && "$MANIFEST_REFS_POLICY" != "chore-optional" ]]; then
    # Documented precedence: the narrower key wins. Never silent (mirrors the
    # #1284 contradiction notice and the #1431 bot-type notice).
    echo "Notice: DEVKIT_REFS_OPTIONAL_TYPES overrides DEVKIT_REFS_POLICY=$MANIFEST_REFS_POLICY — the narrower key wins (#1633)." >&2
fi

# Branch types (#1432): DEVKIT_BRANCH_TYPES is a comma-separated (whitespace-
# tolerant) FULL REPLACEMENT of the issue-numbered branch-type set
# (validate-branch-name's `--types`, #1760), steering the local guard, the
# flake consumer surface (via the template flake.nix reader), and CI's
# branch-name gate from this one key. The renovate/worktree/release shapes are
# never knob-driven; the issue-less `chore` form follows the Refs-optional set
# (#1767). The value lands in a sed replacement AND a regex alternation, so the same strict
# per-entry charset allowlist as DEVKIT_COMMIT_TYPES is load-bearing. Resolves
# into RESOLVED_BRANCH_TYPES (stock set when the key is empty) for
# render_branch_types.
DEFAULT_BRANCH_TYPES="feature,bugfix,hotfix,release,docs,test,refactor"
RESOLVED_BRANCH_TYPES=""
if [[ -n "$MANIFEST_BRANCH_TYPES" ]]; then
    IFS=',' read -ra _raw_btypes <<< "$MANIFEST_BRANCH_TYPES"
    for _btype in "${_raw_btypes[@]}"; do
        # Trim surrounding whitespace (leading + trailing).
        _btype="${_btype#"${_btype%%[![:space:]]*}"}"
        _btype="${_btype%"${_btype##*[![:space:]]}"}"
        [[ -z "$_btype" ]] && continue
        if [[ ! "$_btype" =~ ^[a-z][a-z0-9]*$ ]]; then
            echo "Error: Invalid DEVKIT_BRANCH_TYPES in $VIG_OS_MANIFEST: $_btype (expected a comma-separated list of lowercase alphanumeric branch types, e.g. 'feature,bugfix,record')" >&2
            exit 1
        fi
        RESOLVED_BRANCH_TYPES+="${RESOLVED_BRANCH_TYPES:+,}$_btype"
    done
    # Release-type notice (never abort — a deliberate removal is allowed, but
    # never silent, mirroring the #1431 bot-type notice): the release feature
    # works on release/X.Y.Z branches, and maintainers commonly type topic
    # branches into a release PR as release/<issue>-<slug>.
    if [[ -n "$RESOLVED_BRANCH_TYPES" && ",$RESOLVED_BRANCH_TYPES," != *",release,"* ]]; then
        echo "Notice: DEVKIT_BRANCH_TYPES omits 'release' — release-typed topic branches will be rejected by the branch guard (#1432)." >&2
    fi
fi
# An all-blank value (e.g. `DEVKIT_BRANCH_TYPES= ,`) falls back to the default.
RESOLVED_BRANCH_TYPES="${RESOLVED_BRANCH_TYPES:-$DEFAULT_BRANCH_TYPES}"

# Scaffold-drift gate (#1295): pure runtime toggle for the ci.yml scaffold-drift
# job (empty resolves to the enabled `true` default). No scaffold render — the CI
# job reads it via resolve-toolchain's `drift-check` output — so only a value
# guard here, refusing an unexpected literal loudly (mirrors DEVKIT_REFS_POLICY).
case "$MANIFEST_DRIFT_CHECK" in
    ""|true|false) ;;
    *)
        echo "Error: Invalid DEVKIT_DRIFT_CHECK in $VIG_OS_MANIFEST: $MANIFEST_DRIFT_CHECK (expected: true | false)" >&2
        exit 1
        ;;
esac

# Container-mode runner opt-in (#2045): runtime-only, read by resolve-toolchain
# (which refuses the same bad literals) and by the legacy-key migration below.
# Only a value guard, so a typo refuses loudly instead of silently gating.
case "$MANIFEST_CI_CONTAINER_RUNNERS" in
    ""|true|false) ;;
    *)
        echo "Error: Invalid DEVKIT_CI_CONTAINER_RUNNERS in $VIG_OS_MANIFEST: $MANIFEST_CI_CONTAINER_RUNNERS (expected: true | false)" >&2
        exit 1
        ;;
esac

# Pinned devkit flake-input advance (#1752): pure runtime toggle for install.sh's
# host-side flake-bump (empty advances lockstep release pins). Only a value guard, so
# a typo refuses loudly instead of silently leaving the pin behind.
case "$MANIFEST_FLAKE_PIN_ADVANCE" in
    ""|true|false) ;;
    *)
        echo "Error: Invalid DEVKIT_FLAKE_PIN_ADVANCE in $VIG_OS_MANIFEST: $MANIFEST_FLAKE_PIN_ADVANCE (expected: true | false)" >&2
        exit 1
        ;;
esac

# Declared project languages (#1478): the repo's own statement of which language
# projects it is expected to carry. Parsed here (the same charset/enum guard shape
# as DEVKIT_FEATURES_DISABLED — an unknown name aborts rather than silently
# declaring nothing); SEEDED from detection and only ever GROWN further down,
# where DETECTED_LANGUAGES is computed. Pure `.vig-os` key, no CLI flag.
VALID_LANGUAGES=(python node rust nix)
DECLARED_LANGUAGES=()

# True when language $1 is already in DECLARED_LANGUAGES.
language_declared() {
    local name="$1" l
    for l in ${DECLARED_LANGUAGES[@]+"${DECLARED_LANGUAGES[@]}"}; do
        [[ "$l" == "$name" ]] && return 0
    done
    return 1
}

if [[ -n "$MANIFEST_LANGUAGES" ]]; then
    IFS=',' read -ra _raw_langs <<< "$MANIFEST_LANGUAGES"
    for _lang in "${_raw_langs[@]}"; do
        # Trim surrounding whitespace (leading + trailing).
        _lang="${_lang#"${_lang%%[![:space:]]*}"}"
        _lang="${_lang%"${_lang##*[![:space:]]}"}"
        [[ -z "$_lang" ]] && continue
        _valid_lang=false
        for _v in "${VALID_LANGUAGES[@]}"; do
            [[ "$_lang" == "$_v" ]] && { _valid_lang=true; break; }
        done
        if [[ "$_valid_lang" != "true" ]]; then
            echo "Error: Invalid DEVKIT_LANGUAGES in $VIG_OS_MANIFEST: $_lang (expected a comma-separated subset of: python, node, rust, nix)" >&2
            exit 1
        fi
        # De-duplicate: the value is rewritten on every scaffold, so a repeated
        # entry must not multiply across upgrades.
        language_declared "$_lang" || DECLARED_LANGUAGES+=("$_lang")
    done
fi

# The languages the manifest declared BEFORE this run (#1496): a language not in
# here is being adopted by this scaffold, which is when its pack's base tool
# configs are seeded (seed_language_statics).
MANIFEST_DECLARED_LANGUAGES=(${DECLARED_LANGUAGES[@]+"${DECLARED_LANGUAGES[@]}"})

# Get SHORT_NAME - from env var, manifest, or prompt (#885)
if [[ -z "${SHORT_NAME:-}" && -n "$MANIFEST_PROJECT" ]]; then
    SHORT_NAME="$MANIFEST_PROJECT"
    echo "Project short name from .vig-os manifest: $SHORT_NAME"
fi
if [[ "$NO_PROMPTS" == "true" ]]; then
    # Non-interactive mode: require SHORT_NAME (env var or persisted manifest)
    if [[ -z "${SHORT_NAME:-}" ]]; then
        echo "Error: SHORT_NAME environment variable is required with --no-prompts" >&2
        exit 1
    fi
elif [[ -z "${SHORT_NAME:-}" ]]; then
    # Interactive mode: prompt user
    read -rp "Enter a short name for your project (letters/numbers only, e.g. my_proj): " SHORT_NAME
    if [[ -z "$SHORT_NAME" ]]; then
        echo "Error: Short project name is required" >&2
        exit 1
    fi
fi

# Sanitize: replace hyphens and spaces with underscore; lowercase; remove other special chars
SHORT_NAME=$(echo "$SHORT_NAME" | tr '[:upper:]' '[:lower:]' | sed 's/[ -]/_/g' | sed 's/[^a-z0-9_]/_/g')
SHORT_NAME=$(echo "$SHORT_NAME" | sed 's/__*/_/g' | sed 's/^[^a-z0-9]*//; s/[^a-z0-9]*$//')
SHORT_NAME="${SHORT_NAME:-project}"
echo "Project short name set to: $SHORT_NAME"

# Get ORG_NAME - from env var, manifest, default, or prompt (#885)
if [[ -z "${ORG_NAME:-}" && -n "$MANIFEST_ORG" ]]; then
    ORG_NAME="$MANIFEST_ORG"
    echo "Organization name from .vig-os manifest: $ORG_NAME"
fi
if [[ "$NO_PROMPTS" == "true" ]]; then
    # Non-interactive mode: env var/manifest, else derive the org from the
    # repo owner already in hand (#954). A hardcoded "vigOS/devc" default is a
    # bogus org — it contains a '/', which sed-substitutes into {{ORG_NAME}} in
    # generated files (e.g. the LICENSE copyright). GITHUB_REPOSITORY (owner/repo)
    # is available on this path (DEVKIT_REPO uses it), so take its owner segment;
    # fall back to a sane literal only when no usable owner/repo is present.
    if [[ -z "${ORG_NAME:-}" ]]; then
        _repo_owner="${GITHUB_REPOSITORY:-}"
        _repo_owner="${_repo_owner%%/*}"
        if [[ -n "$_repo_owner" && "${GITHUB_REPOSITORY:-}" != "OWNER/REPO" ]]; then
            ORG_NAME="$_repo_owner"
        else
            ORG_NAME="vigOS"
        fi
        unset _repo_owner
    fi
elif [[ -z "${ORG_NAME:-}" ]]; then
    # Interactive mode: prompt user
    read -rp "Enter the name of your organization, e.g. 'vigOS': " ORG_NAME
    if [[ -z "$ORG_NAME" ]]; then
        echo "Error: Organization name is required" >&2
        exit 1
    fi
fi
echo "Organization name set to: $ORG_NAME"

# Get MODE - from flag, manifest, inference, prompt, or default (#885).
# Selects which delivery the workspace scaffolds: a devcontainer, the
# Nix/direnv stub, or both. Smoke-test deploys ignore the manifest: they
# redeploy the full template over a CI checkout regardless of the
# checked-in mode.
if [[ -z "$MODE" && -n "$MANIFEST_MODE" && "$SMOKE_TEST" != "true" ]]; then
    MODE="$MANIFEST_MODE"
    echo "Delivery mode from .vig-os manifest: $MODE"
fi

# Legacy consumers (version-only .vig-os, or none) persist no DEVKIT_MODE:
# infer it from the tree shape on upgrade — conservatively (the wider mode
# on ambiguity), transparently (the inference is printed and, when
# interactive, confirmed), and never reshaping the repo: the inferred mode
# matches the shape that is already there. Sets MODE, or leaves it empty
# when the tree carries no mode markers at all.
infer_legacy_mode() {
    local has_devc=false has_direnv=false
    if [[ -d "$WORKSPACE_DIR/.devcontainer" ]] \
        && [[ -n "$(ls -A "$WORKSPACE_DIR/.devcontainer" 2>/dev/null)" ]]; then
        has_devc=true
    fi
    if [[ -f "$WORKSPACE_DIR/flake.nix" || -f "$WORKSPACE_DIR/.envrc" ]]; then
        has_direnv=true
    fi
    if [[ "$has_devc" == "true" && "$has_direnv" == "true" ]]; then
        MODE="both"
        if [[ -f "$WORKSPACE_DIR/flake.nix" ]] \
            && ! grep -Eq 'vigos\.lib\.mk(ProjectShell|RustProject)' "$WORKSPACE_DIR/flake.nix" 2>/dev/null; then
            echo "Note: flake.nix does not look like the scaffold stub (consumer-authored?);"
            echo "      resolving the ambiguity to the wider mode. Your flake.nix/.envrc are"
            echo "      preserved files and stay untouched (#859)."
        fi
    elif [[ "$has_devc" == "true" ]]; then
        MODE="devcontainer"
    elif [[ "$has_direnv" == "true" ]]; then
        MODE="direnv"
    else
        return 0
    fi
    echo "Inferred delivery mode '$MODE' from the existing tree (no DEVKIT_MODE"
    echo "persisted in .vig-os): .devcontainer/ populated: $has_devc, flake.nix/.envrc: $has_direnv."
    echo "The inferred mode will be persisted in .vig-os after the upgrade."
    if [[ "$NO_PROMPTS" != "true" ]]; then
        local reply
        read -rp "Use inferred delivery mode '$MODE'? (Y/n): " reply
        if [[ "$reply" =~ ^[Nn]$ ]]; then
            MODE=""
        fi
    fi
}
if [[ -z "$MODE" && "$FORCE" == "true" && "$SMOKE_TEST" != "true" ]]; then
    infer_legacy_mode
fi

if [[ -z "$MODE" ]]; then
    if [[ "$NO_PROMPTS" == "true" ]] || [[ ! -t 0 ]]; then
        # Non-interactive (--no-prompts, or no TTY: CI / piped stdin): default to
        # "both" without blocking on the prompt, preserving prior behaviour.
        MODE="both"
    else
        # Interactive mode: prompt user (default selection: both).
        echo "Choose how this workspace runs its dev environment:"
        echo "  1) devcontainer - VS Code Dev Containers (.devcontainer/)"
        echo "  2) direnv       - Nix flake + direnv (flake.nix + .envrc)"
        echo "  3) both         - scaffold both (default)"
        echo "  4) bare         - standards only: justfiles, hooks, CI (no container, no flake)"
        read -rp "Delivery mode [devcontainer/direnv/both/bare] (default: both): " MODE
        MODE="${MODE:-both}"
        case "$MODE" in
            devcontainer|direnv|both|bare) ;;
            *)
                echo "Error: Invalid mode: $MODE (expected: devcontainer | direnv | both | bare)" >&2
                exit 1
                ;;
        esac
    fi
fi
echo "Delivery mode set to: $MODE"

# --prune-devcontainer is only meaningful where the scaffold owns no container
# (#990). In devcontainer/both mode a .devcontainer/ is a first-class deliverable,
# so reject the flag loudly rather than silently ignore it — same failure shape
# as an invalid --mode above.
if [[ "$PRUNE_DEVCONTAINER" == "true" && "$MODE" != "direnv" && "$MODE" != "bare" ]]; then
    echo "Error: --prune-devcontainer only applies to direnv/bare modes (got: $MODE)" >&2
    exit 1
fi

# Resolve the workflow model (#1205): explicit --workflow > persisted
# DEVKIT_WORKFLOW > the gitflow default. Smoke deploys ignore the manifest
# (they redeploy the full template over a CI checkout), mirroring DEVKIT_MODE.
# trunk is realized entirely at scaffold time (render_workflow_model + the
# sync-main-to-dev copy-exclude); gitflow is the unchanged default and a no-op.
if [[ -z "$WORKFLOW_MODEL" && -n "$MANIFEST_WORKFLOW" && "$SMOKE_TEST" != "true" ]]; then
    WORKFLOW_MODEL="$MANIFEST_WORKFLOW"
    echo "Workflow model from .vig-os manifest: $WORKFLOW_MODEL"
fi
WORKFLOW_MODEL="${WORKFLOW_MODEL:-gitflow}"
echo "Workflow model set to: $WORKFLOW_MODEL"

# Print one recipe block from the template justfile.project: the immediately
# preceding comment/attribute lines, the recipe header, and the indented body.
# Used to repair a preserved pre-0.4.0 justfile.project that lacks the
# relocated base recipes (#877); the template stays the single source of truth.
extract_template_recipe() {
    local recipe="$1"
    awk -v r="$recipe" '
        found && /^[[:space:]]/ { print; next }
        found { exit }
        /^(#|\[)/ { buf = buf $0 ORS; next }
        $0 ~ ("^" r "([[:space:]][^:]*)?:") { found = 1; printf "%s", buf; print; next }
        { buf = "" }
    ' "$TEMPLATE_DIR/justfile.project"
}

# Helper: a path is "present" in the workspace if it exists as a resolvable
# target OR is a symlink of any kind — including a DANGLING one (#1117). In
# direnv mode a flake-hooks consumer's .pre-commit-config.yaml is a symlink into
# the HOST /nix/store, which is not mounted inside the image where this script
# runs, so `-e` alone (it follows the link) reports the symlink absent. Every
# presence gate that decides whether to preserve/classify/track such a file must
# see the symlink itself, so the rsync copy never clobbers it and the #1092
# ignore seed (which reads the still-present symlink's target) still fires.
path_present() {
    [[ -e "$1" || -L "$1" ]]
}

# Helper: check if a file is in the preserve list
is_preserved_file() {
    local file="$1"
    for preserved in "${PRESERVE_FILES[@]}"; do
        if [[ "$file" == "$preserved" ]]; then
            return 0
        fi
    done
    return 1
}

# Preview the template-vs-preserved divergence for a preserved consumer file
# (#878, #913). A preserved file never receives template evolution
# automatically, so surface the diff for the consumer to fold in deliberately.
# The image ships git but no diff(1)/cmp(1) (#916): use `git diff --no-index`,
# whose --quiet form gates the block and which exits 1 (the expected "they
# diverged" signal, not an error) when the files differ. Returns 0 when a diff
# was printed (files differ), 1 when identical or either file is missing.
#
# `git diff --no-index` needs no repository, yet git first DISCOVERS a repo from
# the cwd. When the workspace is a git worktree (bare `podman run -v` mount), its
# `.git` is a FILE pointing at a gitdir outside the mount; discovery fails and
# the diff aborts with `fatal: not a git repository: (null)` before comparing
# (#1197). `GIT_DIR=/dev/null` pins the git dir explicitly, so git skips
# discovery entirely and the pure file comparison runs regardless of any
# broken/foreign `.git` in the cwd.
#
# In the shipped image the devkit assets are /nix/store SYMLINKS (#1349), so
# `git diff --no-index` compared the LINK against the consumer's regular file
# and rendered a typechange (symlink deleted / file added) whose only "content"
# was the store path — hiding the very divergence this preview exists for.
# Dereference the template side first. The `-f` gate below already follows the
# link, so a template symlink whose target does NOT resolve is treated as a
# missing template (return 1) and never reaches the copy.
print_preserved_template_diff() {
    local rel="$1"
    local preserved="$WORKSPACE_DIR/$rel"
    local template="$TEMPLATE_DIR/$rel"
    [[ -f "$preserved" && -f "$template" ]] || return 1
    # Materialize the dereferenced content under the file's own name in a temp
    # dir rather than diffing the resolved path directly: the diff header then
    # still identifies the file instead of naming an opaque store path.
    local scratch=""
    if [[ -L "$template" ]]; then
        scratch="$(mktemp -d)" || return 1
        if ! mkdir -p "$scratch/$(dirname "$rel")" \
            || ! cat "$template" > "$scratch/$rel"; then
            rm -rf "$scratch"
            return 1
        fi
        template="$scratch/$rel"
    fi
    local rc=1  # stays 1 when the files are identical: nothing to surface
    if ! GIT_DIR=/dev/null git diff --no-index --quiet -- "$template" "$preserved" \
        > /dev/null 2>&1; then
        echo "Preserved $rel differs from the template (yours was kept)."
        echo "Template changes NOT applied (fold in what you need, see MIGRATION.md):"
        echo "─────────────────────────────────────────────────────────────"
        GIT_DIR=/dev/null git diff --no-index -- "$template" "$preserved" || true
        echo "─────────────────────────────────────────────────────────────"
        rc=0
    fi
    if [[ -n "$scratch" ]]; then
        rm -rf "$scratch"
    fi
    return "$rc"
}

# ── known-bad blocks in a preserved file (#1652) ──────────────────────────────
# Preservation (#878/#913/#1099) protects the consumer's customizations and, by
# the same token, blocks template evolution — including the subset that is not
# evolution but a FIX. A repo whose config predates the fix keeps the broken
# block forever, and the repos that carry it are exactly the ones the fix was
# written for. The #878 diff surfaces the whole divergence, which is the right
# tool for "a new hook was added" and the wrong one for "this specific block is
# known to break": it is long, advisory, and silent about which hunk matters.
#
# This table is that missing signal. A row earns its place only when the
# template RETIRED a block because it breaks — never for ordinary drift:
#
#   <id>|<preserved rel-path>|<ERE>|<remedy>
#
# `|` is the field separator, so an ERE that needs alternation must express it
# some other way (a character class, or a second row) — an unescaped `|` inside
# the pattern would silently truncate it and shift the remedy.
#
# First row, the pre-#1170 pymarkdown hook: `language: python` makes prek build
# its venv on prek's own base interpreter, while the flake toolchain's
# pymarkdownlnt is built for `default_language_version` — loading a cpython-3xx
# C extension under another 3.y then raises ModuleNotFoundError, breaking `just
# precommit`, markdown commits, and the devkit-upgrade commit step alike. The
# pattern generalises to any future language:python -> language:system hook
# migration.
#
# Second row, the pre-#1760 no-commit-to-branch guard: the fold below replaces
# every rendered shape of it, so this only fires for a CUSTOMISED pattern — a
# second branch rule that drifts from the one CI runs (vig-os/tessera's
# issue-less `<type>/<slug>` is the incident).
known_bad_preserved_patterns() {
    printf '%s\n' \
        'pymarkdown-pre-1170|.pre-commit-config.yaml|repo:[[:space:]]*["'\'']?https://github\.com/jackdewinter/pymarkdown|Replace that block with the repo: local / entry: pymarkdown / language: system hook the template ships (#1170) — see MIGRATION.md, "Fold the #1170 pymarkdown hook into a preserved config".' \
        'no-commit-to-branch-pre-1760|.pre-commit-config.yaml|-[[:space:]]+id:[[:space:]]+no-commit-to-branch[[:space:]]*(#.*)?$|Replace that hook with the repo: local validate-branch-name hook the template ships (#1760) — the one branch-name rule CI enforces too; express a customised pattern through DEVKIT_BRANCH_TYPES / DEVKIT_REFS_OPTIONAL_TYPES in .vig-os instead.'
}

# Scan the preserved files named in the table above and report every known-bad
# block: a file:line warning on STDERR (like the #881 scan) plus one
# `preserved-hook-drift: <id> in <path>` line on STDOUT per matching row (one
# marker per known-bad block, however many lines it hit). The stdout line
# is the machine channel — devkit-upgrade.yml lifts it out of the install log
# into the step summary and the adoption PR body, the same way it carries the
# `flake-bump:` report (#1497) — because a warning that only reaches a workflow
# log reaches nobody. Non-fatal throughout, like every other preserved-file
# guard; the consumer owns the file and only they can fold the fix in.
#
# Only PRESERVE_FILES rows are scanned: a managed file is rewritten by the copy,
# so it cannot carry a retired block, and a match there would mean the template
# itself ships one. Comment lines are filtered (a consumer may well name the
# retired repo in a "migrated off …" note, #881 precedent).
# Drift ids the reconciliation pass repairs on this run (#1654). Populated in
# both of its modes; the scan below skips them, so a --preview never tells the
# consumer to hand-fold a block the real run folds for them (in apply mode the
# block is already gone by the time the scan runs, so there it is belt-and-braces).
FOLD_PLANNED_IDS=()
fold_planned() {
    local id
    for id in ${FOLD_PLANNED_IDS[@]+"${FOLD_PLANNED_IDS[@]}"}; do
        [[ "$id" == "$1" ]] && return 0
    done
    return 1
}

scan_known_bad_preserved() {
    local kb_id kb_file kb_pattern kb_remedy kb_hits
    while IFS='|' read -r kb_id kb_file kb_pattern kb_remedy; do
        [[ -n "$kb_id" && -n "$kb_file" && -n "$kb_pattern" ]] || continue
        if fold_planned "$kb_id"; then continue; fi
        is_preserved_file "$kb_file" || continue
        [[ -f "$WORKSPACE_DIR/$kb_file" ]] || continue
        kb_hits="$(grep -nHE -- "$kb_pattern" "$WORKSPACE_DIR/$kb_file" 2>/dev/null \
            | grep -vE '^[^:]*:[0-9]+:[[:space:]]*#' || true)"
        [[ -n "$kb_hits" ]] || continue
        echo "Warning: preserved $kb_file carries a hook block the template retired (#1652):" >&2
        printf '%s\n' "$kb_hits" | sed "s|^$WORKSPACE_DIR/|         |" >&2
        echo "         $kb_remedy" >&2
        echo "         Preserved files are never rewritten by the upgrade (#878) — fold it in by hand." >&2
        echo "preserved-hook-drift: $kb_id in $kb_file"
    done < <(known_bad_preserved_patterns)
}

# Record whether the consumer already had a populated .devcontainer/ before the
# scaffold (#738). In direnv mode we must neither overwrite nor delete it.
# Recorded before the file report below so the DELETED listing (#886) can
# mirror the prune guards; pure reads, nothing is mutated here.
DEVCONTAINER_PREEXISTED=false
if [[ -d "$WORKSPACE_DIR/.devcontainer" ]] \
    && [[ -n "$(ls -A "$WORKSPACE_DIR/.devcontainer" 2>/dev/null)" ]]; then
    DEVCONTAINER_PREEXISTED=true
fi

# Interactive prune offer (#990): on a container→direnv/bare (re)scaffold a
# populated pre-existing .devcontainer/ is kept by default (#738). When the
# operator did not pass --prune-devcontainer, ask once — default No preserves
# the #738 behavior. Resolved here (before the file report below) so the DELETED
# listing mirrors the choice. Skipped under --no-prompts and --preview (a preview
# must stay side-effect-free and decide purely from the flag).
if [[ "$PRUNE_DEVCONTAINER" != "true" && "$DEVCONTAINER_PREEXISTED" == "true" \
    && ( "$MODE" == "direnv" || "$MODE" == "bare" ) \
    && "$NO_PROMPTS" != "true" && "$PREVIEW" != "true" ]]; then
    read -rp "Prune existing .devcontainer/? (y/N): " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        PRUNE_DEVCONTAINER=true
    fi
fi

# Same guard for the consumer's own nix-direnv files (#859): the
# devcontainer-mode prune may only remove the flake stub/`.envrc` that this
# scaffold would create, never a pre-existing setup (they are PRESERVE_FILES,
# so rsync never overwrites them either — the prune must match).
FLAKE_PREEXISTED=false
[[ -f "$WORKSPACE_DIR/flake.nix" ]] && FLAKE_PREEXISTED=true
ENVRC_PREEXISTED=false
[[ -f "$WORKSPACE_DIR/.envrc" ]] && ENVRC_PREEXISTED=true

# A preserved justfile.project may predate the 0.4.0 base-recipe relocation
# (#877); record it so the post-scaffold repair can append what is missing.
JUSTFILE_PROJECT_PREEXISTED=false
[[ -f "$WORKSPACE_DIR/justfile.project" ]] && JUSTFILE_PROJECT_PREEXISTED=true

# A preserved .pre-commit-config.yaml may lag the template hook stack (#878);
# record it so the post-scaffold guard can surface the divergence.
PRECOMMIT_CONFIG_PREEXISTED=false
# path_present, not -f: a flake-hooks consumer's config is a dangling store
# symlink (#1117), which -f (it follows the link) would miss.
path_present "$WORKSPACE_DIR/.pre-commit-config.yaml" && PRECOMMIT_CONFIG_PREEXISTED=true

# A preserved .typos.toml is the consumer's spell-check exception set (#913);
# record it so the post-scaffold guard can surface template divergence.
TYPOS_CONFIG_PREEXISTED=false
[[ -f "$WORKSPACE_DIR/.typos.toml" ]] && TYPOS_CONFIG_PREEXISTED=true

# Preserved lint configs are the consumer's rule exceptions (#1099); record them
# so the post-scaffold guard can surface template divergence.
YAMLLINT_CONFIG_PREEXISTED=false
[[ -f "$WORKSPACE_DIR/.yamllint" ]] && YAMLLINT_CONFIG_PREEXISTED=true
PYMARKDOWN_CONFIG_PREEXISTED=false
[[ -f "$WORKSPACE_DIR/.pymarkdown" ]] && PYMARKDOWN_CONFIG_PREEXISTED=true
PYMARKDOWN_DOC_PREEXISTED=false
[[ -f "$WORKSPACE_DIR/.pymarkdown.config.md" ]] && PYMARKDOWN_DOC_PREEXISTED=true

# Snapshot the consumer's OLD root .gitignore before the rsync overwrite (#1111).
# Root .gitignore is managed (NOT a PRESERVE_FILE), so rsync replaces it below;
# capture it now so migrate_root_gitignore can recover any root ignores the
# consumer had hand-added directly to it (they predate the #1092 durable home,
# .gitignore.project, and would otherwise be silently dropped on the upgrade that
# introduces it). Empty on a fresh scaffold (no old file) — the migration no-ops.
OLD_GITIGNORE_SNAPSHOT=""
[[ -f "$WORKSPACE_DIR/.gitignore" ]] && OLD_GITIGNORE_SNAPSHOT="$(cat "$WORKSPACE_DIR/.gitignore")"

# ── consumer language detection (#1024/#1025) ─────────────────────────────────
# Managed scaffold statics (.gitignore, .github/workflows/codeql.yml) are
# Python-shaped by default, which is wrong for Node/Rust consumers and does not
# survive an upgrade (both files are overwritten). Detect the consumer's
# language(s) from marker files present in the workspace BEFORE the template
# copy (rsync never removes them: pyproject.toml is preserved, package.json and
# Cargo.toml are not in the template), then render those statics per-language
# after the copy. Detection re-runs on every (re)scaffold, so the result is
# upgrade-persistent. Empty when no marker is present (language-neutral repo).
DETECTED_LANGUAGES=()
[[ -f "$WORKSPACE_DIR/pyproject.toml" ]] && DETECTED_LANGUAGES+=("python")
[[ -f "$WORKSPACE_DIR/package.json" ]] && DETECTED_LANGUAGES+=("node")
[[ -f "$WORKSPACE_DIR/Cargo.toml" ]] && DETECTED_LANGUAGES+=("rust")
# nix (#1171): a repo is nix-oriented when it carries *.nix files BEYOND the
# scaffold-managed ./flake.nix (excluding .git/, .direnv/, .worktrees/).
# flake.nix alone cannot be the marker: every direnv scaffold ships one, so
# naive detection would false-positive on every direnv consumer at re-scaffold
# time. The beyond-flake.nix rule is deterministic and re-scaffold-safe.
if find "$WORKSPACE_DIR" \
    -path "$WORKSPACE_DIR/.git" -prune -o \
    -path "$WORKSPACE_DIR/.direnv" -prune -o \
    -path "$WORKSPACE_DIR/.worktrees" -prune -o \
    -name '*.nix' ! -path "$WORKSPACE_DIR/flake.nix" -print -quit \
    | grep -q .; then
    DETECTED_LANGUAGES+=("nix")
fi

# The rules render_gitignore appends to the template base, printed: one
# fragment per detected language (#1024), then the consumer's .gitignore.project.
# Shared with preflight_untracked_guard (#1826), which must judge untracked
# paths against exactly the .gitignore this run writes.
#
# Consumer-owned durable root ignores (#1092): .gitignore.project is a
# PRESERVE_FILE — the only committed home git honors for repo-ROOT ignores,
# since git reads root ignores solely from this regenerated root .gitignore.
# It goes LAST so consumer entries survive every regeneration.
emit_gitignore_additions() {
    local lang frag proj="$WORKSPACE_DIR/.gitignore.project"
    for lang in ${DETECTED_LANGUAGES[@]+"${DETECTED_LANGUAGES[@]}"}; do
        frag="$SCRIPT_DIR/gitignore.d/$lang.gitignore"
        if [[ -f "$frag" ]]; then
            printf '\n'
            cat "$frag"
        fi
    done
    if [[ -f "$proj" ]]; then
        printf '\n'
        cat "$proj"
    fi
}

# True when the generated .pre-commit-config.yaml must be ignored (#1092): it is
# already a /nix/store symlink, or this run defaults to / keeps flake-generated
# hooks (FLAKE_HOOKS_DEFAULT #1167, FLAKE_HOOKS_CONSUMER #1255).
flake_hooks_ignore_wanted() {
    local pcc="$WORKSPACE_DIR/.pre-commit-config.yaml"
    { [[ -L "$pcc" ]] && readlink "$pcc" | grep -q '/nix/store/'; } \
        || [[ "${FLAKE_HOOKS_DEFAULT:-false}" == "true" ]] \
        || [[ "${FLAKE_HOOKS_CONSUMER:-false}" == "true" ]]
}

# ── upgrade preflight, untracked half (#1826) ──────────────────────────────────
# install.sh refuses tracked changes host-side, but forwards UNTRACKED paths
# here (DEVKIT_PREFLIGHT_UNTRACKED, one per line, directories with a trailing
# slash). Build output such as a Rust repo's target/ is often untracked only
# because the fragment that ignores it arrives WITH this upgrade, and only this
# side knows the fragments and the detected languages. Each path is matched
# against the root .gitignore this run will write — the template base, the
# detected languages' gitignore.d fragments and .gitignore.project, exactly as
# render_gitignore assembles it, via the same helpers — using git's own matcher
# in a scratch repo
# (the workspace's .git may be an unmounted worktree pointer). Covered paths
# are named and left in place; any other path refuses the upgrade here, before
# the first file is written. Unset (fresh install, CI, --skip-preflight): no-op.
preflight_untracked_guard() {
    [[ -n "${DEVKIT_PREFLIGHT_UNTRACKED:-}" ]] || return 0
    local probe path
    local -a covered=() uncovered=()
    probe="$(mktemp -d)"
    git -C "$probe" init -q
    {
        if [[ -f "$TEMPLATE_DIR/.gitignore" ]]; then cat "$TEMPLATE_DIR/.gitignore"; fi
        emit_gitignore_additions
        if flake_hooks_ignore_wanted; then printf '\n.pre-commit-config.yaml\n'; fi
    } >"$probe/.gitignore"
    while IFS= read -r path; do
        [[ -n "$path" ]] || continue
        if git -C "$probe" check-ignore -q --no-index -- "$path"; then
            covered+=("$path")
        else
            uncovered+=("$path")
        fi
    done <<<"$DEVKIT_PREFLIGHT_UNTRACKED"
    rm -rf "$probe"
    if ((${#uncovered[@]} > 0)); then
        echo "Error: preflight: refusing to upgrade on a dirty tree." >&2
        echo "  These untracked paths are not ignored by the upgraded .gitignore either, so they would end up in the upgrade's diff. Commit, remove or ignore them first (.gitignore.project is the durable home for repo ignores):" >&2
        printf '    %s\n' "${uncovered[@]}" >&2
        echo "  Re-run install.sh with --allow-untracked to leave them as they are, or --skip-preflight to bypass the guard." >&2
        exit 1
    fi
    if ((${#covered[@]} > 0)); then
        echo "preflight: untracked build output the upgraded .gitignore will ignore, left in place: ${covered[*]}"
    fi
}
preflight_untracked_guard

# ── declared languages: seed from detection, never narrow (#1478) ─────────────
# DETECTED_LANGUAGES above is live truth and keeps driving every scaffold render
# (.gitignore fragments, codeql.yml's language matrix, the Node justfile.project
# seed). DECLARED_LANGUAGES is the repo's persisted DECLARATION, written back to
# .vig-os, and it is deliberately NOT a detection cache: the scaffold seeds it
# from detection, ADDS a language that appeared since the last run, and never
# removes one. A cache would not have caught #1466 — the deploy that deleted
# pyproject.toml re-ran the scaffold in the same commit, so the cache would have
# been rewritten to empty and CI would still have been green. Divergence between
# declared and detected is exactly the signal the CI gate exists to surface, so
# it is reported loudly here and reconciled by nobody but the consumer.
for lang in ${DETECTED_LANGUAGES[@]+"${DETECTED_LANGUAGES[@]}"}; do
    language_declared "$lang" || DECLARED_LANGUAGES+=("$lang")
done

# Canonicalize to the VALID_LANGUAGES order so the written-back value is
# deterministic (a hand-written `node,python` normalizes once, then is stable —
# an unstable order would read as scaffold drift on every upgrade).
_ordered_languages=()
for _v in "${VALID_LANGUAGES[@]}"; do
    language_declared "$_v" && _ordered_languages+=("$_v")
done
DECLARED_LANGUAGES=(${_ordered_languages[@]+"${_ordered_languages[@]}"})

# Loud notice per declared-but-undetected language: the scaffold keeps the
# declaration (sticky), it does not reconcile it. `nix` is called out separately
# because CI cannot gate it — it has no single marker file.
for lang in ${DECLARED_LANGUAGES[@]+"${DECLARED_LANGUAGES[@]}"}; do
    _still_detected=false
    for _d in ${DETECTED_LANGUAGES[@]+"${DETECTED_LANGUAGES[@]}"}; do
        [[ "$_d" == "$lang" ]] && { _still_detected=true; break; }
    done
    [[ "$_still_detected" == "true" ]] && continue
    case "$lang" in
        python) _marker="pyproject.toml" ;;
        node) _marker="package.json" ;;
        rust) _marker="Cargo.toml" ;;
        nix) _marker="*.nix files beyond flake.nix" ;;
        *) _marker="its marker file" ;;
    esac
    echo "Notice: DEVKIT_LANGUAGES declares '$lang' but $_marker is absent." >&2
    if [[ "$lang" == "nix" ]]; then
        echo "Notice: the declaration is STICKY — the scaffold keeps '$lang' (CI does not gate nix: it has no single marker file). Drop it from DEVKIT_LANGUAGES in .vig-os if this repo is deliberately no longer a nix project (#1478)." >&2
    else
        echo "Notice: the declaration is STICKY — the scaffold keeps '$lang', and CI's declared-language gate will FAIL until $_marker is restored. Drop '$lang' from DEVKIT_LANGUAGES in .vig-os if this repo is deliberately no longer a $lang project (#1478)." >&2
    fi
done

# Replace a freshly-copied template file with a per-language variant on a FIRST
# scaffold (#1027 Node justfile.project, #1496 Rust justfile.project and
# flake.nix). Both targets are PRESERVE_FILES whose stock template is shaped for
# another language: the uv/pyproject justfile.project no-ops `just lint|test` in
# a Node or Rust repo (CI then goes green on nothing), and the mkProjectShell
# flake.nix never reaches the Rust pack's checks. When a detected language
# ships a variant AND the consumer had no file before this scaffold (the copy
# above just placed the default), the variant replaces that fresh default.
# Guarded on the PREEXISTED flag, so an EXISTING consumer-owned file is NEVER
# touched (same preserve semantics as the #877 repair path).
#
#   $1  fragment dir beside this script ($SCRIPT_DIR/$1, an install-time input)
#   $2  variant suffix: the variant is $SCRIPT_DIR/$1/<lang>$2
#   $3  workspace-relative target path
#   $4  "true" when the target existed before this scaffold
#
# Languages are tried in DETECTED_LANGUAGES order (VALID_LANGUAGES: python,
# node, rust, nix), so Node keeps winning over Rust exactly as before #1496.
# Only one variant can win; a second detected language that also ships one is
# named, never silently dropped. A full replacement, not an append: appending
# recipes onto the template would redeclare recipe names and break `just`.
# Runs BEFORE the substitution pass, so a variant's {{SHORT_NAME}} token is
# resolved like every other managed file (it sits at a template-shipped path).
seed_language_variant() {
    local dir="$1" suffix="$2" rel="$3" preexisted="$4"
    local dst="$WORKSPACE_DIR/$rel" lang seed chosen=""
    [[ "$preexisted" == "true" ]] && return 0
    [[ -f "$dst" ]] || return 0
    for lang in ${DETECTED_LANGUAGES[@]+"${DETECTED_LANGUAGES[@]}"}; do
        seed="$SCRIPT_DIR/$dir/$lang$suffix"
        [[ -f "$seed" ]] || continue
        if [[ -z "$chosen" ]]; then
            chosen="$lang"
            echo "Seeding the $lang $rel for this first scaffold (#1027, #1496)..."
            cp "$seed" "$dst"
        else
            echo "Notice: $lang also ships a $rel variant; the $chosen one was seeded. Merge the $lang parts in by hand." >&2
        fi
    done
}

# Seed a language pack's base tool configs (#1496 L1): every file under
# $SCRIPT_DIR/lang.d/<lang>/, at the same relative path, for each language this
# run ADOPTS — detected now, not declared in .vig-os before (#1478 has persisted
# the declaration since 1.9.0, the release the Rust pack shipped in). An
# existing Rust consumer therefore never receives them on an upgrade: it owns
# its policy, and a deny.toml dropped into it would silently switch on
# mkRustProject's `deny` check, which keys on the file's presence. A repo that
# gains a Cargo.toml later is adopting rust, and does get them.
#
# Scaffold-once and never over an equivalent: a file is skipped when the repo
# already has it under any name the tool reads (lang_static_present). They are
# PRESERVE_FILES too, so no later copy reaches them, and #1400 assigns their
# ownership to the pack, so a guardrails-era deny.toml is simply kept.
seed_language_statics() {
    local lang src rel
    while IFS= read -r -d '' lang && IFS= read -r -d '' src && IFS= read -r -d '' rel; do
        mkdir -p "$(dirname "$WORKSPACE_DIR/$rel")"
        cp "$src" "$WORKSPACE_DIR/$rel"
        echo "Seeding $rel ($lang pack base config, #1496)"
    done < <(emit_language_statics)
}

# The configs seed_language_statics will write, as NUL-separated
# <lang> <source> <relative path> triples: the one decision, shared with the
# --preview report so the preview never promises (or hides) a different set.
emit_language_statics() {
    local lang root src rel
    for lang in ${DETECTED_LANGUAGES[@]+"${DETECTED_LANGUAGES[@]}"}; do
        root="$SCRIPT_DIR/lang.d/$lang"
        [[ -d "$root" ]] || continue
        _in_list "$lang" ${MANIFEST_DECLARED_LANGUAGES[@]+"${MANIFEST_DECLARED_LANGUAGES[@]}"} && continue
        while IFS= read -r -d '' src; do
            rel="${src#"$root"/}"
            lang_static_present "$rel" && continue
            printf '%s\0%s\0%s\0' "$lang" "$src" "$rel"
        done < <(find "$root" -type f -print0 | sort -z)
    done
}

# True when $1 is one of the remaining arguments.
_in_list() {
    local needle="$1" item
    shift
    for item in "$@"; do
        [[ "$item" == "$needle" ]] && return 0
    done
    return 1
}

# True when the workspace already has tool config $1 (a lang.d relative path)
# under any name its tool reads: the path itself, its dot-prefixed twin
# (rustfmt and clippy read .rustfmt.toml / .clippy.toml too), or for deny.toml
# the .cargo/ location cargo-deny also searches. Seeding beside one of those
# would leave two configs to disagree.
lang_static_present() {
    local rel="$1" dir base
    dir="$(dirname "$rel")"
    base="$(basename "$rel")"
    if [[ "$dir" == "." ]]; then dir=""; else dir="$dir/"; fi
    path_present "$WORKSPACE_DIR/$rel" && return 0
    path_present "$WORKSPACE_DIR/$dir.$base" && return 0
    if [[ "$rel" == "deny.toml" ]] && path_present "$WORKSPACE_DIR/.cargo/deny.toml"; then
        return 0
    fi
    return 1
}

# Name the gap when a Rust repo keeps PRESERVED files that bypass the Rust pack
# (#1831). flake.nix and justfile.project are only seeded on a first scaffold
# (seed_language_variant), so a repo that gained its Cargo.toml later, or was
# scaffolded before #1496, keeps a flake that never reaches lib.mkRustProject
# (no fmt/clippy/nextest/deny checks) and recipes that never run cargo (`just
# test` skips, CI stays green). The scaffold must not rewrite either file, so it
# says what is missing and where the fix is documented. Silent on a fresh
# scaffold, where the seeds already landed.
notice_rust_pack_bypass() {
    local lang is_rust=false
    for lang in ${DETECTED_LANGUAGES[@]+"${DETECTED_LANGUAGES[@]}"}; do
        [[ "$lang" == "rust" ]] && is_rust=true
    done
    [[ "$is_rust" == "true" ]] || return 0
    # Absolute: the consumer repo has no docs/MIGRATION.md of its own.
    local doc="https://github.com/vig-os/devkit/blob/main/docs/MIGRATION.md#rust-projects-the-rust-pack"
    local flake="$WORKSPACE_DIR/flake.nix" recipes="$WORKSPACE_DIR/justfile.project"
    if [[ "$FLAKE_PREEXISTED" == "true" && -f "$flake" ]] \
        && ! grep -q 'mkRustProject' "$flake"; then
        echo "Notice: this is a Rust repo (Cargo.toml) but flake.nix does not use vigos.lib.mkRustProject, so the Rust pack's checks (fmt, clippy, nextest, doctests, cargo-deny) are not wired. flake.nix is preserved; port it by hand: $doc (#1831)." >&2
    fi
    if [[ "$JUSTFILE_PROJECT_PREEXISTED" == "true" && -f "$recipes" ]] \
        && ! grep -Eq '^[[:space:]]+[^#[:space:]].*\bcargo\b' "$recipes"; then
        echo "Notice: this is a Rust repo (Cargo.toml) but justfile.project never runs cargo, so \`just lint\` / \`just test\` do not compile or test the crate. justfile.project is preserved; take the cargo recipes by hand: $doc (#1831)." >&2
    fi
}

# Render the managed .gitignore as the language-neutral base (already copied
# from the template) plus one appended fragment per detected language (#1024).
# The fragments live beside init-workspace.sh in the image ($SCRIPT_DIR), never
# under the template, so they are install-time inputs and never leak into the
# consumer tree. No-op when the base or a fragment is absent.
render_gitignore() {
    local gi="$WORKSPACE_DIR/.gitignore"
    [[ -f "$gi" ]] || return 0
    emit_gitignore_additions >>"$gi"

    # flake-hooks opt-in seed (#1092): a consumer that opts into flake-generated
    # hooks (hooks = { } in flake.nix) gets .pre-commit-config.yaml installed as
    # a /nix/store symlink, which must be ignored — committing it pushes a
    # machine-local, broken symlink. Seed the ignore automatically, gated
    # STRICTLY on the store-symlink condition so a hand-managed consumer who
    # commits a real .pre-commit-config.yaml file is never affected. A fresh
    # direnv scaffold defaults to flake-generated hooks (FLAKE_HOOKS_DEFAULT,
    # #1167) before the store symlink exists, so seed the ignore for it too —
    # as does an UPGRADED flake-hooks consumer whose generated config is absent
    # from a fresh checkout/worktree (FLAKE_HOOKS_CONSUMER, #1255): without the
    # seed the regenerated root .gitignore would drop the entry and the next
    # shell entry would leave the store symlink dirtying git status.
    # Idempotent: skip when the assembled ignore (incl. .gitignore.project)
    # already lists it.
    if flake_hooks_ignore_wanted; then
        if ! grep -qxF '.pre-commit-config.yaml' "$gi"; then
            {
                printf '\n# flake-hooks opt-in (#1092): the generated'
                printf ' .pre-commit-config.yaml is a\n'
                printf '# /nix/store symlink — never commit it.\n'
                printf '.pre-commit-config.yaml\n'
            } >>"$gi"
        fi
    fi
}

# Turn a freshly-scaffolded direnv flake.nix into a flake-hooks generator (#1167)
# by activating an empty `hooks = { }` argument to mkProjectShell. The direnv CI
# lane runs on the bare host runner (resolve-toolchain emits an empty container
# image), so the shared flake hook set — resolved entirely from the Nix store,
# including pymarkdown now that it is a flake system hook (#1170) — is more
# robust there than the committed YAML, which builds its remote pre-commit repo
# hook envs (pre-commit-hooks, yamllint) per runner. Deterministic single insert
# after the (unique) extraPackages line — a bats regression guard pins that
# anchor. Only ever called on a FRESH scaffold (guarded by the caller).
activate_flake_hooks_default() {
    local flake="$WORKSPACE_DIR/flake.nix"
    [[ -f "$flake" ]] || return 0
    local tmp="${flake}.hooks-default"
    awk '
        { print }
        /^            extraPackages = extraPackages pkgs;$/ && !inserted {
            print ""
            print "            # Host-runner hooks (#1167): direnv CI runs on the bare host"
            print "            # runner, so let the flake GENERATE .pre-commit-config.yaml from"
            print "            # the shared base hook set, resolved entirely from the Nix store"
            print "            # (incl. pymarkdown, now a flake system hook, #1170) rather than"
            print "            # building the committed YAML remote pre-commit repo hook envs"
            print "            # per runner. Customize like the opt-in block below; the generated"
            print "            # config is a gitignored /nix/store symlink."
            print "            hooks = { };"
            inserted = 1
        }
    ' "$flake" >"$tmp" && mv "$tmp" "$flake"
}

# Migrate consumer-added root ignores into .gitignore.project (#1111). The #1092
# fix made .gitignore.project the durable, preserved home for repo-ROOT ignores,
# but the upgrade that INTRODUCES it seeds it empty — so any ignores a consumer
# had hand-added directly to the managed root .gitignore (.DS_Store, editor/OS
# cruft, project paths) are silently dropped when render_gitignore regenerates
# root .gitignore from the template. Recover them: any non-blank, non-comment
# line in the pre-overwrite root .gitignore (OLD_GITIGNORE_SNAPSHOT) that is NOT
# a managed entry (template base + ALL language fragments + the #1092 seed), NOT
# a scaffold-committed file, and NOT already in .gitignore.project is appended
# to .gitignore.project, whence
# render_gitignore (called AFTER this) folds it back into the regenerated root
# .gitignore — no separate write to the root file. Append-only and deduplicated
# against the existing .gitignore.project, so a second upgrade re-adds nothing
# (idempotent: the migrated lines now live in .gitignore.project) and the
# consumer's existing entries are never reordered or rewritten. Only entries
# (non-blank, non-comment lines) migrate; a consumer's free-text comments are not
# semantically ignorable, so they are left behind with the old managed file.
#
# Two never-migrate rules (#1145, field report vig-os/sync-issues-action#106):
#  1. Scaffold-COMMITTED files (.envrc & co.) never migrate: an old template's
#     ignore entry for one (the pre-#640 Python template shipped `.envrc`)
#     would shadow the file the scaffold itself commits — e.g. keep the
#     committed .envrc untracked and silently break direnv onboarding on every
#     clone. These are literal file names, not glob patterns, so a plain
#     literal match on the line is enough — no variant handling.
#  2. The managed set is built from ALL gitignore.d fragments, not just the
#     detected languages': the OLD root .gitignore was a devkit-managed
#     template for whatever language set applied back then, so any line found
#     in ANY devkit fragment is template material, not consumer-authored — a
#     repo that switched language templates must not inherit the stale
#     fragment's lines as "consumer" entries.
migrate_root_gitignore() {
    local proj="$WORKSPACE_DIR/.gitignore.project"
    [[ -f "$proj" ]] || return 0
    [[ -n "$OLD_GITIGNORE_SNAPSHOT" ]] || return 0

    local line frag
    # Managed entries the regenerated root .gitignore already provides — never
    # migrate one of these (idempotent even for a line the template later drops).
    local -A managed=()
    while IFS= read -r line; do
        [[ "$line" =~ ^[[:space:]]*$ || "$line" =~ ^[[:space:]]*# ]] && continue
        managed["$line"]=1
    done < "$TEMPLATE_DIR/.gitignore"
    # ALL fragments, not just the detected languages' (#1145 rule 2): the old
    # root .gitignore may be a stale template of a language this repo no longer
    # markers for — its fragment lines are template material, never consumer's.
    for frag in "$SCRIPT_DIR"/gitignore.d/*.gitignore; do
        [[ -f "$frag" ]] || continue
        while IFS= read -r line; do
            [[ "$line" =~ ^[[:space:]]*$ || "$line" =~ ^[[:space:]]*# ]] && continue
            managed["$line"]=1
        done < "$frag"
    done
    # The #1092 flake-hooks seed is a managed entry too.
    managed[".pre-commit-config.yaml"]=1
    # Never-migrate denylist (#1145 rule 1): files the scaffold itself COMMITS.
    # Migrating an old template's ignore entry for one of these would shadow the
    # committed file (e.g. `.envrc` from the pre-#640 Python template keeps the
    # scaffolded .envrc untracked and breaks direnv onboarding). Literal file
    # names, so a plain literal line match suffices.
    local entry
    for entry in .envrc .gitignore.project flake.nix flake.lock \
        justfile justfile.project .vig-os; do
        managed["$entry"]=1
    done

    # Entries already committed in .gitignore.project must not be re-added — this
    # is what makes a second upgrade a no-op.
    local -A existing=()
    while IFS= read -r line; do
        [[ "$line" =~ ^[[:space:]]*$ || "$line" =~ ^[[:space:]]*# ]] && continue
        existing["$line"]=1
    done < "$proj"

    # Consumer-added lines: present in the old root .gitignore, owned by neither
    # the managed sources nor .gitignore.project. Deduplicated, order preserved.
    local -a migrate=()
    local -A seen=()
    while IFS= read -r line; do
        [[ "$line" =~ ^[[:space:]]*$ || "$line" =~ ^[[:space:]]*# ]] && continue
        [[ -n "${managed[$line]:-}" ]] && continue
        [[ -n "${existing[$line]:-}" ]] && continue
        [[ -n "${seen[$line]:-}" ]] && continue
        seen["$line"]=1
        migrate+=("$line")
    done <<< "$OLD_GITIGNORE_SNAPSHOT"

    [[ ${#migrate[@]} -eq 0 ]] && return 0

    {
        printf '\n# Migrated from the managed root .gitignore on upgrade (#1111).\n'
        printf '%s\n' "${migrate[@]}"
    } >> "$proj"
    echo "Migrated ${#migrate[@]} consumer line(s) into .gitignore.project (#1111):"
    printf '  %s\n' "${migrate[@]}"
}

# Rewrite the managed CodeQL language matrix to the detected language(s) (#1025):
# python -> 'python', node -> 'javascript-typescript', rust -> omitted (CodeQL
# ships no first-class Rust analyzer). 'actions' is always analyzed, so the
# matrix is never empty (a marker-less repo analyzes just actions). No-op when
# the workflow is absent (e.g. it was never scaffolded or was pruned).
#
# The push-to-main trigger's `paths:` filter is rendered from the SAME detection
# (#1142): a python source push must match '**.py', a node one '**.ts'/'**.js'/
# '**.mjs'/'**.cjs'; rust has no CodeQL source leg so it adds no source globs.
# The '.github/workflows/**' catch-all is always kept (the 'actions' leg always
# runs). Left hardcoded to '**.py', a Node consumer's post-merge scan never fired
# for TS/JS changes — and being a managed file, hand-fixes were reverted on every
# upgrade.
render_codeql_matrix() {
    local cq="$WORKSPACE_DIR/.github/workflows/codeql.yml"
    [[ -f "$cq" ]] || return 0
    local -a langs=()
    local -a paths=()
    local lang
    for lang in ${DETECTED_LANGUAGES[@]+"${DETECTED_LANGUAGES[@]}"}; do
        case "$lang" in
            python)
                langs+=("'python'")
                paths+=("'**.py'")
                ;;
            node)
                langs+=("'javascript-typescript'")
                paths+=("'**.ts'" "'**.js'" "'**.mjs'" "'**.cjs'")
                ;;
            rust) : ;; # CodeQL rust support caveat (#1025): omit the leg
            nix) : ;; # nix is not a CodeQL language (#1171): omit the leg
        esac
    done
    langs+=("'actions'")
    paths+=("'.github/workflows/**'")
    local joined=""
    for lang in "${langs[@]}"; do
        joined="${joined:+$joined, }$lang"
    done
    sed -i -E "s|^([[:space:]]*language:).*|\1 [${joined}]|" "$cq"
    echo "Rendered CodeQL language matrix: [${joined}]"

    # Replace the list items under the push `paths:` key (4-space `paths:`,
    # 6-space `- ` items) with the rendered set. awk, not sed: the item count
    # varies per language, so we rewrite the whole block in one pass.
    local rendered_paths
    rendered_paths="$(printf '      - %s\n' "${paths[@]}")"
    awk -v items="$rendered_paths" '
        /^    paths:$/ { print; print items; inpaths = 1; next }
        inpaths && /^      - / { next }
        inpaths { inpaths = 0 }
        { print }
    ' "$cq" >"$cq.tmp" && mv "$cq.tmp" "$cq"
    echo "Rendered CodeQL push paths filter: [${paths[*]}]"
    # Preflight note (#1025): the advanced CodeQL config the scaffold ships
    # cannot coexist with GitHub's *default* code-scanning setup — its uploads
    # are rejected while default setup is enabled. We never flip that API
    # setting; the consumer disables default setup deliberately.
    echo "Note: this advanced CodeQL config conflicts with GitHub's default"
    echo "      code-scanning setup — disable default setup (Settings -> Code"
    echo "      security -> Code scanning) or the uploads reject (#1025). This"
    echo "      scaffold does not change your repo's code-scanning API setting."
}

# Mode- and config-dependent copy excludes (#1196): the single source of truth
# for template paths the rsync copy skips for reasons OTHER than the preserve
# list. BOTH the --preview ADDED classification and the real rsync copy below
# consult this array, so --preview never advertises a file the copy silently
# skips (exo-pet/vault#31). Entries are exact transfer-root rel-paths; a
# directory entry (.devcontainer) covers its whole subtree.
MODE_CONFIG_EXCLUDES=()
# direnv and bare modes carry no .devcontainer/ (#738) and no in-image CI notes
# (docs/container-ci-quirks.md, #989); a previously scaffolded copy of either is
# pruned after the copy (see the DELETIONS block below).
if [[ "$MODE" == "direnv" || "$MODE" == "bare" ]]; then
    MODE_CONFIG_EXCLUDES+=(".devcontainer" "docs/container-ci-quirks.md")
fi
# Alternate typos config spellings (#913, #1280): the `typos` tool reads
# .typos.toml, the legacy _typos.toml AND the undotted typos.toml. A consumer
# carrying an alternate spelling (and no .typos.toml) keeps it as the single
# config — do not also ship the template .typos.toml, or two active configs
# collide (the curated allowlist gets silently shadowed). Record which
# spelling(s) triggered the skip so the copy can name them; (a *preserved*
# .typos.toml is handled by the preserve list).
TYPOS_ALT_CONFIGS=()
if [[ ! -f "$WORKSPACE_DIR/.typos.toml" ]]; then
    [[ -f "$WORKSPACE_DIR/typos.toml" ]] && TYPOS_ALT_CONFIGS+=("typos.toml")
    [[ -f "$WORKSPACE_DIR/_typos.toml" ]] && TYPOS_ALT_CONFIGS+=("_typos.toml")
fi
if [[ ${#TYPOS_ALT_CONFIGS[@]} -gt 0 ]]; then
    MODE_CONFIG_EXCLUDES+=(".typos.toml")
fi
# License template (#1651): `none` means devkit manages no LICENSE at all, and
# `proprietary` renders its own after the copy — either way the Apache template
# must not ride in. The exclude is what makes a consumer's delete DURABLE: the
# file is add-if-absent (PRESERVE_FILES), so without it every `--force` put the
# Apache notice back on a repo that had deliberately removed it.
if [[ "$RESOLVED_LICENSE" != "apache-2.0" ]]; then
    MODE_CONFIG_EXCLUDES+=("LICENSE")
fi
# Flake-hooks consumer with an ABSENT generated config (#1255): the consumer's
# .pre-commit-config.yaml is flake-GENERATED (#883/#1167) — a gitignored
# /nix/store symlink that only materializes on shell entry — so in a fresh
# checkout/worktree the file is absent and the preserve list cannot protect it.
# Deploying the template YAML then SHADOWS the generated config (git-hooks.nix
# refuses to overwrite an existing file): the shell silently runs the generic
# template without the consumer's hooks/hooksExcludes customizations. The
# opt-in is detectable without the file: an ACTIVE (uncommented)
# hooks/hooksExcludes argument in the preserved flake.nix — exactly
# mkProjectShell's generation trigger (hooks != null || hooksExcludes != [ ]);
# the template's commented opt-in block never matches. Gated on the config
# being absent: when it IS present the existing paths already handle it (store
# symlink -> preserved #1117; regular file -> mid-migration, consumer-owned).
FLAKE_HOOKS_CONSUMER=false
if [[ "$FLAKE_PREEXISTED" == "true" && "$PRECOMMIT_CONFIG_PREEXISTED" == "false" ]] \
    && grep -Eq '^[[:space:]]*hooks(Excludes)?[[:space:]]*=' "$WORKSPACE_DIR/flake.nix"; then
    FLAKE_HOOKS_CONSUMER=true
    MODE_CONFIG_EXCLUDES+=(".pre-commit-config.yaml")
fi

# Off-template license variants (#1651) live OUTSIDE the scaffold tree, so the
# rsync copy can never blind-ship them: derived from TEMPLATE_DIR's parent, which
# resolves for both the image (/root/assets/workspace -> /root/assets/licenses)
# and a repo checkout (assets/workspace -> assets/licenses).
LICENSE_TEMPLATE_DIR="${LICENSE_TEMPLATE_DIR:-$(dirname "$TEMPLATE_DIR")/licenses}"

# True when the workspace LICENSE is the scaffold's own Apache-2.0 output and
# nothing else (#1651) — the one state `proprietary` may overwrite. The
# copyright line is normalized away on both sides: it carries the org name (and
# an older devkit's year), so comparing it would refuse the very repos this
# knob exists for, while any OTHER edit — an appendix, a different license
# entirely — still reads as consumer-owned and is left alone.
license_is_stock_apache() {
    local current="$1" tmpl="$TEMPLATE_DIR/LICENSE"
    [[ -f "$current" && -f "$tmpl" ]] || return 1
    local strip='s/^[[:space:]]*Copyright [0-9]\{4\}.*$/DEVKIT-COPYRIGHT-LINE/'
    [[ "$(sed "$strip" "$current")" == "$(sed "$strip" "$tmpl")" ]]
}

# Render the proprietary LICENSE when DEVKIT_LICENSE=proprietary (#1651). Called
# BEFORE the placeholder substitution pass, exactly like seed_language_variant
# (#1027): the file lands at a template-shipped path, which is exactly the set
# that pass walks, so {{ORG_NAME}} is resolved alongside every other managed
# file — no second substitution site.
#
# Three states, and only the middle one writes:
#   * already the proprietary text  -> silent no-op (an upgrade must not nag
#     about output it produced itself);
#   * absent, or the untouched Apache scaffold copy -> render (this is the
#     repair path: the mislabelled file is devkit's own output);
#   * anything else -> the consumer's own legal text: notice, left in place.
render_license() {
    [[ "$RESOLVED_LICENSE" == "proprietary" ]] || return 0
    local target="$WORKSPACE_DIR/LICENSE"
    local src="$LICENSE_TEMPLATE_DIR/PROPRIETARY"
    if [[ ! -f "$src" ]]; then
        echo "Warning: DEVKIT_LICENSE=proprietary but no template at $src — LICENSE unchanged (#1651)." >&2
        return 0
    fi
    # Resolve {{ORG_NAME}} HERE rather than leaning on the shared substitution
    # pass below: that pass walks the template tree (assets/workspace/) alone —
    # this template lives outside it, under assets/licenses/, and its output
    # would only be reached because the Apache LICENSE it replaces happens to
    # sit at a template-shipped path carrying the same token. A
    # reworded Apache header would then ship a literal {{ORG_NAME}} to the
    # consumer AND make the comparison below fail forever. Same escaping idiom
    # as that pass (ORG_NAME may contain sed-significant characters).
    local org_escaped rendered
    org_escaped=$(printf '%s\n' "$ORG_NAME" | sed 's/[&/\]/\\&/g')
    rendered="$(sed "s/{{ORG_NAME}}/${org_escaped}/g" "$src")"
    if [[ -f "$target" ]]; then
        # Recognize this function's own output, or every later upgrade would
        # re-report the file as consumer-owned and nag about what devkit wrote.
        [[ "$(cat "$target")" == "$rendered" ]] && return 0
        if ! license_is_stock_apache "$target"; then
            echo "DEVKIT_LICENSE=proprietary: LICENSE left in place (not the stock Apache scaffold copy); replace it by hand if that is wrong (#1651)."
            return 0
        fi
    fi
    printf '%s\n' "$rendered" > "$target"
    # The scaffold assets are read-only /nix/store files in the image, and a
    # fresh create must not hand the consumer a 0444 LICENSE — the post-copy
    # writable sweep (#1480) has already run by now.
    chmod u+w "$target"
    echo "Rendered the proprietary LICENSE (DEVKIT_LICENSE=proprietary, #1651)."
}

# Feature groups (#1284, #2122): expand a feature group into its
# transfer-root rel-paths — the SSoT feature->path map. The skill-carrying
# groups are enumerated from the template tree at runtime (the filesystem is the
# SSoT; skills = every .claude/skills/* dir EXCEPT harness_*, harness = the
# harness_* dirs), so the skill names are never hardcoded. Each skill dir
# belongs to exactly one group: `skills` excludes harness_* explicitly (#2123,
# ADR-harness §6), so a repo with `skills` disabled keeps the harness skills,
# and a repo with `harness` not enabled never gets them. Since 2.0.0 the
# template ships no `skills` dir and nothing of `worktree` (tombstones, see
# RETIRED_FEATURE_GROUPS). A directory entry (an ISSUE_TEMPLATE or skill dir)
# covers its whole subtree for the copy-exclude + preview classifier below.
feature_paths() {
    local feature="$1" d name
    case "$feature" in
        release)
            printf '%s\n' \
                ".github/workflows/release.yml" \
                ".github/workflows/release-core.yml" \
                ".github/workflows/release-extension.yml" \
                ".github/workflows/release-publish.yml" \
                ".github/workflows/prepare-release.yml" \
                ".github/workflows/prepare-release-extension.yml" \
                ".github/workflows/publish-release-extension.yml" \
                ".github/workflows/prepare-hotfix.yml" \
                ".github/workflows/promote-release.yml" \
                ".github/workflows/abandon-release.yml" \
                ".github/workflows/sync-main-to-dev.yml" \
                ".github/actions/build-bundle" \
                "docs/DOWNSTREAM_RELEASE.md" \
                "CHANGELOG.md"
            ;;
        renovate)
            printf '%s\n' \
                "renovate.json" \
                ".github/renovate-default.json"
            ;;
        sync-issues)
            printf '%s\n' \
                ".github/workflows/sync-issues.yml" \
                ".github/label-taxonomy.toml"
            ;;
        scanning)
            printf '%s\n' \
                ".github/workflows/codeql.yml" \
                ".github/workflows/scorecard.yml"
            ;;
        gh-templates)
            printf '%s\n' \
                ".github/ISSUE_TEMPLATE" \
                ".github/pull_request_template.md"
            ;;
        skills)
            for d in "$TEMPLATE_DIR"/.claude/skills/*/; do
                [[ -d "$d" ]] || continue
                name="$(basename "$d")"
                [[ "$name" == harness_* ]] && continue
                printf '%s\n' ".claude/skills/$name"
            done
            ;;
        worktree)
            # Retired in 2.0.0 (#2123): ships nothing.
            ;;
        devkit-upgrade)
            printf '%s\n' \
                ".github/workflows/devkit-upgrade.yml" \
                ".github/scripts/devkit-upgrade-target.sh"
            ;;
        actionlint)
            # Only the label config is a PATH; the hook lives inside the
            # preserved .pre-commit-config.yaml and is excised by
            # render_actionlint_optout below (a path prune cannot reach it).
            printf '%s\n' \
                ".github/actionlint.yaml"
            ;;
        harness)
            # Default-off (#2122, ADR-harness §1): the role and pass skills
            # (#2123, §6), the managed recipes, which the root justfile imports
            # unconditionally with `import?`, the context-measurement workflow
            # (#2124, §7), and the preserved-class seeds (PRESERVE_FILES). The
            # `.harness/` ignore line is unconditional, in the managed
            # .gitignore template.
            for d in "$TEMPLATE_DIR"/.claude/skills/harness_*/; do
                [[ -d "$d" ]] || continue
                printf '%s\n' ".claude/skills/$(basename "$d")"
            done
            printf '%s\n' \
                "justfile.harness" \
                ".github/workflows/harness-context.yml" \
                "docs/process/harness.yaml" \
                "docs/process/ownership.yaml" \
                "docs/process/operating-model.md" \
                "docs/tracking/milestones.yaml" \
                "docs/tracking/now.yaml" \
                "AGENTS.md" \
                "CLAUDE.md" \
                "docs/NOW.md"
            ;;
    esac
}

# True when the leftover rel-path $2 of INACTIVE feature group $1 is devkit's to
# prune or report (#2122). A default-on group shipped its paths to every
# consumer that had not disabled it, so a leftover is devkit's. A default-off
# group shipped them only to a consumer that once enabled it, and its names
# (justfile.harness, docs/process/harness.yaml) are names a repo that never
# enabled it may already use for files of its own. So for a default-off group a
# leftover is devkit's only when it is a regular file whose first line is the
# provenance banner every file the scaffold writes there opens with ("Managed
# by" / "Seeded by vigOS devkit", hash or HTML comment). Anything else — a
# banner-less file, a symlink, a directory — is the consumer's: neither pruned
# nor reported. The --preview DELETIONS report and the post-copy prune both
# consult this, so they never disagree.
#
# A skill directory (.claude/skills/harness_*, #2123) has no first line of its
# own: it is devkit's only when it is a real directory whose SKILL.md is a
# regular file carrying the managed banner in the slot the sync stamps it into,
# the line right after the YAML front matter (scripts/transforms.py). The whole
# directory is then pruned, as a disabled default-on group's skill dir is.
inactive_feature_owns() {
    local path="$WORKSPACE_DIR/$2"
    [[ "$(feature_default "$1")" == "on" ]] && return 0
    if [[ "$2" == .claude/skills/* ]]; then
        managed_skill_dir "$path"
        return
    fi
    [[ -f "$path" && ! -L "$path" ]] || return 1
    head -n 1 "$path" | grep -qE '^(# |<!-- )(Managed|Seeded) by vigOS devkit'
}

# True when $1 is a real directory whose SKILL.md (a regular file, not a
# symlink) opens with YAML front matter directly followed by the managed banner
# line. A banner anywhere else is quoted text, not provenance. CRLF line ends
# are read as LF, as the first-line banner match of a plain file tolerates them.
managed_skill_dir() {
    local skill="$1/SKILL.md"
    [[ -d "$1" && ! -L "$1" && -f "$skill" && ! -L "$skill" ]] || return 1
    awk '{ sub(/\r$/, "") }
         NR == 1 { if ($0 != "---") exit; next }
         !closed { if ($0 == "---") closed = 1; next }
         { found = ($0 ~ /^<!-- Managed by vigOS devkit/); exit }
         END { exit !found }' "$skill"
}

# ── retired scaffold paths (#1348) ────────────────────────────────────────────
# An upgrade regenerates what the CURRENT scaffold manages and prunes what the
# current mode / workflow model / feature set excludes. A path that an OLD devkit
# shipped and a later devkit RETIRED is managed by neither, so it rode along
# through every upgrade — observed going 0.3.4 -> 1.6.0 in
# exo-pet/playground-carlos#9. The `renovate-changelog.yml` case shows why this
# is not merely cosmetic: the retired workflow coexists with the build/commit
# pair that replaced it AND references the pruned `resolve-image` action, so it
# breaks at its next trigger rather than at upgrade time.
#
# The cumulative manifest below is the missing knowledge — "version V no longer
# ships path P" — and PREVIOUS_PIN says which generation produced this tree.
#
# Adding an entry: one `<version> <path>` line per path, `<version>` being the
# first release that stopped shipping it. Paths are workspace-relative; a
# directory prunes recursively. Sibling of the never-migrate denylist in
# migrate_root_gitignore (#1145) — same "the template used to own this" spirit,
# extended across versions instead of within one tree.
#
# NOT listed here: `.devcontainer/justfile.base` (also retired in 0.4.0). Its
# prune is mode-guarded — a direnv/bare consumer's own .devcontainer/ is never
# touched (#738) — which this version-only manifest cannot express, so it keeps
# its dedicated block further down.
retired_paths() {
    # Split into the build/commit pair; the leftover referenced resolve-image.
    printf '%s\n' '0.3.5 .github/workflows/renovate-changelog.yml'
    # Agent rules/skills moved to .claude/ (the SSoT since 0.4.0).
    printf '%s\n' '0.4.0 .cursor'
    # Debian build path decommissioned: no Dockerfile-like artifact remains.
    printf '%s\n' '0.4.0 .hadolint.yaml'
    # Superseded by the mode-aware resolve-toolchain composite action.
    printf '%s\n' '1.1.0 .github/actions/resolve-image'
    # Per-PR changelog pipeline replaced by release-time synthesis (#1423).
    printf '%s\n' '1.8.0 .github/workflows/renovate-changelog-build.yml'
    printf '%s\n' '1.8.0 .github/workflows/renovate-changelog-commit.yml'
    # The worktree pipeline's config, shipped to every consumer whatever its
    # feature set (#2123, ADR-harness §6).
    printf '%s\n' '2.0.0 .claude/agent-models.toml'
    printf '%s\n' '2.0.0 .claude/worktrees.json'
}

# Retired paths that belonged to a feature group, one `<version> <group> <path>`
# row each (#2123, ADR-harness §6). Not plain retired_paths() entries: a
# consumer that had the group disabled was never shipped them, so a same-named
# path there is its own. retired_prune_paths prunes a row only when the group
# was active at the previous pin (feature_active). Like justfile.base, a
# `.devcontainer/` row is also mode-guarded: a direnv or bare consumer's own
# `.devcontainer/` is never touched (#738).
#
# A skill row names a FILE, never the directory: the prune removes only what
# devkit shipped, so a file the consumer added inside a retired skill dir is
# kept, and with it the dir (retired_skill_dir_outcomes). Every 1.x release
# shipped exactly `SKILL.md` in each of these dirs, plus `README.md` in
# `inception_explore`.
retired_group_paths() {
    local name
    # The issue-workflow skills (owner decision 2026-12-06).
    for name in branch-naming ci_check ci_fix code_debug code_execute \
        code_review code_tdd code_verify design_brainstorm design_plan \
        git_commit inception_architect inception_explore inception_plan \
        inception_scope issue_claim issue_create issue_triage pr_create \
        pr_post-merge pr_solve solve-and-pr subagent-delegation tdd; do
        printf '2.0.0 skills .claude/skills/%s/SKILL.md\n' "$name"
    done
    printf '%s\n' '2.0.0 skills .claude/skills/inception_explore/README.md'
    # The worktree pipeline (owner decision 2026-12-07).
    for name in ask brainstorm ci-check ci-fix execute plan pr solve-and-pr verify; do
        printf '2.0.0 worktree .claude/skills/worktree_%s/SKILL.md\n' "$name"
    done
    printf '%s\n' '2.0.0 worktree .devcontainer/justfile.worktree'
}

# True (0) when semver $1 is STRICTLY lower than $2. Prerelease-aware in the one
# direction that matters here: X.Y.Z-rcN sorts below X.Y.Z, so a consumer pinned
# to an rc of the very release that retires a path is still pruned.
version_lt() {
    local a="$1" b="$2"
    local acore="${a%%-*}" bcore="${b%%-*}"
    local -a av bv
    local i ai bi
    IFS='.' read -ra av <<< "$acore"
    IFS='.' read -ra bv <<< "$bcore"
    for i in 0 1 2; do
        ai="${av[$i]:-0}"; bi="${bv[$i]:-0}"
        # 10# guards a zero-padded segment from being read as octal.
        (( 10#$ai < 10#$bi )) && return 0
        (( 10#$ai > 10#$bi )) && return 1
    done
    # Equal cores: a prerelease is lower than its release. Two prereleases of
    # the same core are not ordered here — no retirement version is a
    # prerelease, so that comparison never arises.
    [[ "$a" != "$acore" && "$b" == "$bcore" ]]
}

# Emit (one workspace-relative path per line) the retired paths this upgrade
# should delete. Consulted by BOTH the --preview DELETIONS report and the
# post-copy prune, so the report can never lie about what the run removes.
#
# Four gates, each load-bearing:
#  - a pin is present and semver-shaped. No pin (fresh install, hand-made tree)
#    or a malformed one means no evidence about this tree's provenance, so
#    nothing is deleted;
#  - the pin PREDATES the retirement. This is the safety property: `.cursor/`
#    and `.hadolint.yaml` are generic names, and a repo pinned at or past the
#    retiring version was never shipped them by devkit — an identically named
#    path there is the consumer's own. Under-pruning a repo that already
#    upgraded past the retirement without this fix is the deliberate trade;
#    those are cleaned by hand once (see #1348);
#  - the current template does not ship the path. Defence in depth: a path can
#    never be both retired and current, and if that invariant ever breaks the
#    upgrade must not delete a file it is about to write;
#  - the path is not consumer-owned (PRESERVE_FILES).
# A retired_group_paths row has two more: its group was active at the previous
# pin, and a `.devcontainer/` row is pruned in the container modes only.
retired_prune_paths() {
    local ver group path
    [[ -n "$PREVIOUS_PIN" ]] || return 0
    [[ "$PREVIOUS_PIN" =~ ^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$ ]] || return 0
    while read -r ver path; do
        retired_path_due "$ver" "$path" && printf '%s\n' "$path"
    done < <(retired_paths)
    while read -r ver group path; do
        feature_active "$group" || continue
        if [[ "$path" == .devcontainer/* ]] \
            && [[ "$MODE" == "direnv" || "$MODE" == "bare" ]]; then
            continue
        fi
        retired_path_due "$ver" "$path" && printf '%s\n' "$path"
    done < <(retired_group_paths)
    return 0
}

# True when retired path $2 (retired in version $1) is due for the prune: the
# version, presence, template and PRESERVE_FILES gates of retired_prune_paths.
# A path under a symlinked directory is never due: the prune must not reach
# through a link into whatever the consumer pointed it at.
retired_path_due() {
    local ver="$1" path="$2"
    [[ -n "$ver" && -n "$path" ]] || return 1
    version_lt "$PREVIOUS_PIN" "$ver" || return 1
    under_symlinked_dir "$path" && return 1
    path_present "$WORKSPACE_DIR/$path" || return 1
    [[ ! -e "$TEMPLATE_DIR/$path" ]] || return 1
    ! is_preserved_file "$path"
}

# True when a parent directory of workspace rel-path $1 is a symlink.
under_symlinked_dir() {
    local dir="${1%/*}"
    [[ "$dir" == "$1" ]] && return 1
    while :; do
        [[ -L "$WORKSPACE_DIR/$dir" ]] && return 0
        [[ "$dir" == */* ]] || return 1
        dir="${dir%/*}"
    done
}

# What the prune leaves of each retired skill dir it touches, given the pruned
# paths (retired_prune_paths) as arguments: `emptied <dir>` when the dir holds
# nothing but pruned files (and empty dirs), so it goes too; otherwise one
# `left <path>` per file that stays, the consumer's own. Shared by the
# --preview report and the executor, so the two cannot disagree.
retired_skill_dir_outcomes() {
    local -A pruned=() seen=()
    local p dir entry rel
    local -a left
    for p in "$@"; do pruned["$p"]=1; done
    for p in "$@"; do
        [[ "$p" == .claude/skills/*/* ]] || continue
        dir="${p%/*}"
        [[ -z "${seen[$dir]:-}" ]] || continue
        seen["$dir"]=1
        left=()
        while IFS= read -r -d '' entry; do
            rel="${entry#"$WORKSPACE_DIR"/}"
            [[ -n "${pruned[$rel]:-}" ]] || left+=("$rel")
        done < <(find "$WORKSPACE_DIR/$dir" -mindepth 1 ! -type d -print0 | sort -z)
        if ((${#left[@]} == 0)); then
            printf 'emptied %s\n' "$dir"
        else
            printf 'left %s\n' "${left[@]}"
        fi
    done
}

# The tombstone notice (#2123). While the pin is below 2.0.0 the key is what
# keeps a consumer's own files at the retired paths out of the prune: dropping
# it before this adoption merges would let the next upgrade from the 1.x pin
# delete them. From a 2.x pin it is a plain no-op, and without a readable pin
# the prune deletes nothing (retired_prune_paths), so the key guards nothing.
notice_retired_feature_groups() {
    local feat why
    for feat in "${DISABLED_FEATURES[@]}"; do
        _in_list "$feat" "${RETIRED_FEATURE_GROUPS[@]}" || continue
        why="Note: feature group '$feat' retired in 2.0.0 and ships nothing;"
        if [[ ! "$PREVIOUS_PIN" =~ ^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$ ]]; then
            echo "$why DEVKIT_FEATURES_DISABLED=$feat is a no-op you may drop: without a readable devkit pin nothing is pruned (#2123)."
        elif version_lt "$PREVIOUS_PIN" 2.0.0; then
            echo "$why keep DEVKIT_FEATURES_DISABLED=$feat until this upgrade is merged: it protects your same-named files (#2123)."
        else
            echo "$why DEVKIT_FEATURES_DISABLED=$feat is a no-op you may drop (#2123)."
        fi
    done
}
notice_retired_feature_groups

# Feature groups (#1284, #2122): append each inactive group's paths to
# MODE_CONFIG_EXCLUDES, which both the --preview ADDED classifier and the rsync
# copy consult — so an inactive group (a disabled default-on group, or a
# default-off group not enabled) is never shipped and never advertised.
# The post-copy prune + DELETIONS report (with the preserved-class carve-out)
# handle a pre-existing copy left by an earlier scaffold.
for _feat in "${INACTIVE_FEATURES[@]}"; do
    while IFS= read -r _p; do
        [[ -n "$_p" ]] && MODE_CONFIG_EXCLUDES+=("$_p")
    done < <(feature_paths "$_feat")
done

# True when template rel-path $1 is one the copy skips for this run's mode,
# config, feature set or workflow model (MODE_CONFIG_EXCLUDES, a directory entry
# covering its subtree, plus the trunk-only excludes). A consumer file at such a
# path is the consumer's: the --preview ADDED report and the managed-path list
# both skip it.
copy_excluded() {
    local rel="$1" excl
    for excl in "${MODE_CONFIG_EXCLUDES[@]}"; do
        [[ "$rel" == "$excl" || "$rel" == "$excl"/* ]] && return 0
    done
    trunk_excluded "$rel"
}

# ── managed-path list (#2164) ─────────────────────────────────────────────────
# MANAGED_LIST records, after every scaffold or upgrade, the paths this run
# manages: the template files that landed as regular files, minus the preserved
# class (PRESERVE_FILES, which the consumer owns after the first write) and the
# copy-excluded paths above, plus the docs module's justfile.devkit-docs when
# devkit wrote it. One workspace-relative path per line, byte-sorted, after a
# banner comment; every run rewrites it, so a path an upgrade stops managing
# drops out. `harness refcheck` skips exactly these paths (ADR-harness §5). The
# list names itself and .vig-os nowhere: both are scaffold state.
#
# The list is a function of the template, mode, feature groups, workflow model
# and preserve/exclude rules only, so a fresh scaffold and an upgrade agree and
# Scaffold Drift (which re-runs `--force` without `--smoke-test`) reproduces it
# byte for byte. Two consequences (#2197): the walk reads the template, never
# the working tree, so a consumer's own file under a managed directory (say
# .github/workflows/) is never listed; and the --smoke-test overlay is never
# listed either. The overlay is the smoke fixture's own content, layered on by
# a flag the drift re-run does not pass, so listing it made every smoke deploy
# fail Scaffold Drift.
MANAGED_LIST=".vig-os.managed"

emit_managed_paths() {
    local rel dest
    while IFS= read -r -d '' dest; do
        rel="${dest#"$WORKSPACE_DIR"/}"
        [[ "$rel" == ".vig-os" || "$rel" == "$MANAGED_LIST" ]] && continue
        is_preserved_file "$rel" && continue
        copy_excluded "$rel" && continue
        # Invariant, not a filter in use today: every path a post-copy
        # prune removes is already copy-excluded or preserved. It keeps a
        # future prune without a copy exclude from listing a missing file.
        [[ -f "$dest" && ! -L "$dest" ]] && printf '%s\n' "$rel"
    done < <(emit_template_candidates "$TEMPLATE_DIR" -type f)
    if [[ -f "$WORKSPACE_DIR/justfile.devkit-docs" ]] && ! docs_recipes_consumer_owned; then
        printf '%s\n' "justfile.devkit-docs"
    fi
}

write_managed_list() {
    {
        printf '%s\n' "# Managed by vigOS devkit — regenerated on every scaffold; do not edit."
        printf '%s\n' "# The files devkit manages in this repo, one per line; harness refcheck skips them."
        emit_managed_paths | LC_ALL=C sort -u
    } > "$WORKSPACE_DIR/$MANAGED_LIST"
}

# Rewrite the scaffolded workspace from the gitflow default shape (long-lived
# `dev` + `main` + sync-main-to-dev.yml) to the trunk shape (`main` only) when
# the resolved DEVKIT_WORKFLOW is `trunk` (#1205). A pure no-op for gitflow (the
# default), so a gitflow scaffold is byte-for-byte unchanged. Sibling of
# render_codeql_matrix: an anchored dev->main retarget applied AFTER the rsync
# copy. Every `dev` in these files is a plain branch literal (or an inert
# step-name/comment), so this is an anchored retarget, not a structural rewrite
# and not a workflow twin. sync-main-to-dev.yml is removed by the copy-exclude
# (EXCLUDE_ARGS) + upgrade prune below, not here.
#
# Anchoring is load-bearing: `heads/dev\b` (word boundary) never touches
# `development`/`devkit`/`devcontainer`; `ref: dev$` / ` from dev$` are
# end-anchored. /dev/null device paths are deliberately preserved (behavior is
# unaffected by their spelling).
#
# One retarget is NOT a plain dev->main rename: the CHANGELOG freeze targets the
# release branch under trunk (#1479). That is still an anchored substitution
# rather than a structural rewrite, because the shipped asset already creates
# release/X.Y.Z before it freezes.
# Resolve .pre-commit-config.yaml as an in-place `sed -i` target, or return
# non-zero when it must not be touched (#1640). Two refusals, one place:
#
#   absent  — a flake-hooks consumer in a fresh checkout has no config yet (it
#             materializes on shell entry, #1255); nothing to render.
#   symlink — a flake-hooks consumer's config IS a /nix/store symlink
#             (#883/#1167). `-f` is TRUE for it and GNU `sed -i` writes a
#             temp file and RENAMES it over the path, replacing the symlink
#             with a regular file — which shadows the generated config with a
#             frozen copy and silently drops the consumer's hooks/hooksExcludes
#             customizations. Skipping loses nothing: that consumer's knobs
#             reach the hook through mkProjectShell, which reads the same
#             `.vig-os` keys at eval time (#1434).
#
# Every in-place render of this file must go through here rather than its own
# `[[ -f ]]` test.
precommit_render_target() {
    local pc="$WORKSPACE_DIR/.pre-commit-config.yaml"
    [[ -f "$pc" && ! -L "$pc" ]] || return 1
    printf '%s' "$pc"
}

render_workflow_model() {
    local model="$1"
    [[ "$model" == "trunk" ]] || return 0

    local wf="$WORKSPACE_DIR/.github/workflows"

    # prepare-release.yml — retarget the release base dev -> main (#590/#617
    # logic is base-agnostic), point the CHANGELOG freeze at the release branch
    # instead of the trunk (#1479), and scrub the inert dev step-names/comments
    # so a trunk repo carries no `dev` cruft (/dev/null stays intact).
    local pr="$wf/prepare-release.yml"
    if [[ -f "$pr" ]]; then
        # Freeze target (#1479). Under trunk the base branch IS the PR base, so
        # freezing onto it would leave the release PR's head and base at the same
        # commit (GitHub then refuses to open it) and would push straight to a
        # trunk a require-PR ruleset protects. The asset creates release/X.Y.Z
        # BEFORE the freeze precisely so this stays a literal substitution: the
        # freeze commit (and the rollback's restore commit) target the release
        # branch, and the ref reads that watch the freeze — the #617 wait and the
        # rollback's post-delete guard — follow via FREEZE_REF. Both run BEFORE
        # the blanket heads/dev retarget below, which must not claim these lines.
        sed -i -E 's|^([[:space:]]*TARGET_BRANCH:) refs/heads/dev$|\1 refs/heads/${{ needs.validate.outputs.release_branch }}|' "$pr"
        sed -i -E 's|^([[:space:]]*FREEZE_REF:) heads/dev$|\1 heads/${{ needs.validate.outputs.release_branch }}|' "$pr"
        # Sync-ordering guard (#1680) — delete it outright, comment block
        # through the trailing blank line. Under trunk the release base IS
        # main, so the guard has nothing to compare (there is no `dev`, and
        # sync-main-to-dev.yml is copy-excluded); left in place it would fail
        # every validate run on a missing origin/dev, and its remedy prose
        # would name a workflow a trunk repo never receives (#1233).
        sed -i '/^      # Sync-ordering guard (#1680)/,/^$/d' "$pr"
        # Behavioral branch literals: checkout refs + REST ref reads + targets.
        sed -i -E 's|^([[:space:]]*ref:) dev$|\1 main|' "$pr"
        sed -i -E 's|heads/dev\b|heads/main|g' "$pr"
        sed -i -E 's| from dev$| from main|' "$pr"
        # Inert step names + comments (no behavior change; the branch literals
        # above are what drive the retarget).
        sed -i 's|Checkout dev branch|Checkout main branch|' "$pr"
        sed -i 's|Capture pre-prepare dev SHA|Capture pre-prepare main SHA|' "$pr"
        sed -i 's| to dev via API| to the release branch via API|g' "$pr"
        sed -i 's|CHANGELOG.md on dev|CHANGELOG.md on the release branch|g' "$pr"
        # The #590 rationale comment describes the gitflow main/dev sync merge,
        # which does not exist in trunk — reword it (full-line anchored swaps).
        sed -i 's|dated release, matching$|dated release, so the|' "$pr"
        sed -i 's|# dev, so the section is stable common context in the eventual main/dev$|# section stays stable and can never be silently dropped (#590) even as|' "$pr"
        sed -i 's|# sync merge and can never be silently dropped.*Keep a Changelog$|# releases land directly on main. Keep a Changelog|' "$pr"
    fi

    # Trunk freezes on the release branch, so abandoning it has no dev
    # changelog to restore. Remove the job structurally, like other model renders.
    local abandon="$wf/abandon-release.yml"
    if [[ -f "$abandon" ]]; then
        local abandon_render
        abandon_render=$(mktemp "${abandon}.XXXXXX")
        awk '
            /^  unfreeze:$/ { skip = 1; next }
            /^  [[:alnum:]_-]+:$/ { skip = 0 }
            !skip {
                if ($0 ~ /^[[:space:]]*$/) { blanks = blanks $0 ORS; next }
                printf "%s%s\n", blanks, $0
                blanks = ""
            }
        ' "$abandon" > "$abandon_render"
        mv "$abandon_render" "$abandon"
    fi

    # promote-release.yml — no behavioral `dev` literals, but two comments name
    # sync-main-to-dev, which is copy-excluded in trunk (EXCLUDE_ARGS). Drop the
    # parentheticals so a trunk repo carries no prose referencing a workflow it
    # does not have (#1233; comments only, no behavior change).
    local prom="$wf/promote-release.yml"
    if [[ -f "$prom" ]]; then
        sed -i 's| (triggers sync-main-to-dev)||' "$prom"
        sed -i 's| (sync-main-to-dev may run next)||' "$prom"
    fi

    # .devcontainer/justfile.gh — the `prepare-hotfix` recipe dispatches a
    # workflow a trunk repo does not have (copy-excluded above); drop the recipe
    # block, comment through the blank line that ends it, so no double blank
    # remains (#1625; same no-dead-prose rule as the promote comments, #1233).
    local jg="$WORKSPACE_DIR/.devcontainer/justfile.gh"
    if [[ -f "$jg" ]]; then
        sed -i '/^# Prepare a hotfix release branch/,/^$/d' "$jg"
    fi

    # ci.yml — retarget the commit-gate TRUNK anchor used to exclude
    # already-merged history on release PRs, and scrub the origin/dev
    # commit-gate rationale so a trunk repo carries no lying `dev` comments
    # (#1226; no behavior change — comments only). The PR branch filter is
    # `'**'` in both models (#1759), so ci.yml and codeql.yml need no filter
    # edit.
    local ci="$wf/ci.yml"
    if [[ -f "$ci" ]]; then
        sed -i 's|TRUNK="dev"|TRUNK="main"|' "$ci"
        sed -i 's|origin/dev — a no-op on a dev PR|origin/main — a no-op on a main PR|' "$ci"
        sed -i 's|(its base IS dev)|(its base IS main)|' "$ci"
    fi

    # sync-issues.yml — default target branch + `|| 'dev'` fallbacks dev -> main,
    # plus the illustrative `e.g., dev, …` description text so no stray `dev`
    # prose survives (#1226).
    local si="$wf/sync-issues.yml"
    if [[ -f "$si" ]]; then
        sed -i -E "s|^([[:space:]]*default:) 'dev'\$|\1 'main'|" "$si"
        sed -i "s#|| 'dev'#|| 'main'#g" "$si"
        sed -i 's|e.g., dev, release/x.y.z|e.g., main, release/x.y.z|' "$si"
    fi

    # devkit-upgrade.yml — retarget the self-upgrade base branch dev -> main:
    # the checkout `ref:` and the PR `BASE:` env value (the only behavioral `dev`
    # literals; both full-line anchored, #1296). Absent when the devkit-upgrade
    # feature is disabled — the -f guard skips it then.
    local du="$wf/devkit-upgrade.yml"
    if [[ -f "$du" ]]; then
        sed -i -E 's|^([[:space:]]*ref:) dev$|\1 main|' "$du"
        sed -i -E 's|^([[:space:]]*BASE:) dev$|\1 main|' "$du"
    fi

    # .pre-commit-config.yaml is NOT touched here: it is a PRESERVED file, so a
    # one-way render would strand the trunk shape in it forever. Its dev clause
    # is rendered from the resolved model, in both directions, by
    # render_branch_guard_model below (#1642).

    # renovate-default.json — retarget baseBranchPatterns dev -> main: Renovate
    # restricted to a base-branch pattern matching no existing branch has
    # nothing to operate on, so a trunk consumer keeping the gitflow-shaped
    # ["dev"] runs no updates at all (#1336). Anchored to the exact preset
    # line; the consumer-owned root renovate.json is preserved and untouched.
    local rd="$WORKSPACE_DIR/.github/renovate-default.json"
    if [[ -f "$rd" ]]; then
        sed -i 's|"baseBranchPatterns": \["dev"\]|"baseBranchPatterns": ["main"]|' "$rd"
    fi

    echo "Rendered workflow model: trunk (anchored dev -> main retarget)"
}

# Render the sync-issues.yml knobs (#1228): the commit target branch
# (DEVKIT_SYNC_TARGET) and the schedule cron (DEVKIT_SYNC_SCHEDULE). Runs AFTER
# render_workflow_model, so a custom target overrides the workflow-model default
# already in the file (dev for gitflow / main for trunk). Both are no-ops when
# their manifest key is unset, so an unconfigured workspace stays byte-for-byte
# unchanged. When a custom target is set — a protected-main mirror branch such as
# sync/issue-mirror (#1227) — the job also gains a bootstrap step that creates the
# branch from the default branch head if absent. The sync is incremental (only
# items changed since the last watermark), so the mirror is not self-healing;
# the release-core fold below is its only path back to the trunk (#1424), and
# it is absent when the release feature is disabled (notice: #1758).
render_sync_settings() {
    local si="$WORKSPACE_DIR/.github/workflows/sync-issues.yml"
    [[ -f "$si" ]] || return 0

    # Schedule override: the file carries a single `- cron: '…'` line.
    if [[ -n "$MANIFEST_SYNC_SCHEDULE" ]]; then
        local cron_esc
        cron_esc=$(printf '%s' "$MANIFEST_SYNC_SCHEDULE" | sed 's/[&\]/\\&/g')
        sed -i -E "s|^([[:space:]]*- cron:) '[^']*'\$|\1 '${cron_esc}'|" "$si"
    fi

    # Target-branch override: replace the workflow-model default (dev/main,
    # already rendered above) with the consumer's mirror branch, then inject the
    # bootstrap step so the subsequent checkout of the (possibly absent) branch
    # succeeds.
    if [[ -n "$MANIFEST_SYNC_TARGET" ]]; then
        local model_default="dev"
        [[ "$WORKFLOW_MODEL" == "trunk" ]] && model_default="main"
        local tgt_esc
        tgt_esc=$(printf '%s' "$MANIFEST_SYNC_TARGET" | sed 's/[&/\]/\\&/g')
        sed -i -E "s|^([[:space:]]*default:) '${model_default}'\$|\1 '${tgt_esc}'|" "$si"
        sed -i "s#|| '${model_default}'#|| '${tgt_esc}'#g" "$si"

        # Insert the bootstrap step right after the app-token step (its
        # `private-key:` line is unique — the sync action uses `app-private-key:`),
        # before the checkout. `sed r` appends the block file after the match.
        local block
        block="$(mktemp)"
        cat > "$block" <<YAML

      - name: Bootstrap sync target branch if absent
        env:
          GH_TOKEN: \${{ steps.generate-token.outputs.token }}
          # Env indirection instead of inline \${{ }} in the run block: the
          # dispatch input would otherwise expand as code (zizmor
          # template-injection, High). The scaffold-time default is the safe,
          # allowlist-validated literal shell fallback.
          TARGET_INPUT: \${{ github.event.inputs.target-branch }}
        run: |
          set -euo pipefail
          TARGET="\${TARGET_INPUT:-${MANIFEST_SYNC_TARGET}}"
          if gh api "repos/\${{ github.repository }}/git/ref/heads/\${TARGET}" >/dev/null 2>&1; then
            echo "Sync target branch '\${TARGET}' already exists."
          else
            echo "Sync target branch '\${TARGET}' absent — creating it from the default branch head."
            DEFAULT_BRANCH="\$(gh api "repos/\${{ github.repository }}" --jq .default_branch)"
            SHA="\$(gh api "repos/\${{ github.repository }}/git/ref/heads/\${DEFAULT_BRANCH}" --jq .object.sha)"
            gh api "repos/\${{ github.repository }}/git/refs" -f "ref=refs/heads/\${TARGET}" -f "sha=\${SHA}"
          fi
YAML
        sed -i "/^          private-key: /r $block" "$si"
        rm -f "$block"

        # Mirror mode makes the release train the mirror's integration point
        # (#1424). release-core's final-leg sync dispatch retargets to the
        # MIRROR — the only branch allowed to advance the shared
        # incremental-state cutoff (sync-issues-state-<repo> is repo-wide; a
        # release-branch run would leave the mirror permanently missing the
        # inter-sync window, and unlike gitflow there is no sync-main-to-dev
        # backflow to heal it) — then fold steps land the mirror's snapshot
        # archive on the release branch so it reaches main via the
        # human-approved release PR. Absent when the release feature is
        # disabled — the -f guard skips it then.
        local rc="$WORKSPACE_DIR/.github/workflows/release-core.yml"
        if [[ -f "$rc" ]]; then
            sed -i "s#target-branch=release/\$VERSION#target-branch=${tgt_esc}#" "$rc"

            local fold_block
            fold_block="$(mktemp)"
            cat > "$fold_block" <<YAML

      # Rendered by init-workspace.sh (#1424): DEVKIT_SYNC_TARGET mirror mode.
      # The sync dispatch above targeted the mirror, so the release branch has
      # no archive yet; fold the mirror's snapshot dirs in, then re-pull so
      # the finalize SHA (the tag target) includes the fold commit. A missing
      # mirror or an already-identical archive is a clean no-op. commit-action
      # only adds/updates files — a path deleted on the mirror survives on the
      # release branch until it is removed by hand (archives only grow, so
      # this stays theoretical).
      - name: Stage sync mirror archive for fold
        if: \${{ inputs.release_kind == 'final' }}
        id: mirror_fold
        run: |
          set -euo pipefail
          MIRROR_REF="\$(retry --retries 3 --backoff 3 --max-backoff 20 -- git ls-remote origin "refs/heads/${MANIFEST_SYNC_TARGET}")"
          if [ -z "\$MIRROR_REF" ]; then
            echo "eligible=false" >> "\$GITHUB_OUTPUT"
            echo "Mirror branch '${MANIFEST_SYNC_TARGET}' not found; skipping fold."
            exit 0
          fi
          retry --retries 3 --backoff 3 --max-backoff 20 -- git fetch origin "${MANIFEST_SYNC_TARGET}"
          staged=false
          for dir in docs/issues docs/pull-requests; do
            if git rev-parse -q --verify "FETCH_HEAD:\${dir}" >/dev/null; then
              git checkout FETCH_HEAD -- "\${dir}"
              staged=true
            fi
          done
          if [ "\$staged" != "true" ]; then
            echo "eligible=false" >> "\$GITHUB_OUTPUT"
            echo "Mirror carries no snapshot dirs; skipping fold."
            exit 0
          fi
          # commit-action parses FILE_PATHS as a COMMA-separated list and logs
          # "No files to commit" + exits 0 when nothing resolves, so a
          # newline-joined value folds NOTHING while every step stays green
          # (#1502). Build the list from the staged diff with NUL framing:
          # git status --porcelain C-quotes paths containing spaces and renders
          # renames as "R old -> new", both of which parse wrong. The tr has to
          # run inside the pipeline — command substitution drops NUL bytes.
          mirror_paths() {
            git diff --cached --name-only --no-renames --diff-filter=ACM -z -- docs/issues docs/pull-requests
          }
          if mirror_paths | tr '\0' '\n' | grep -q ','; then
            echo "ERROR: a mirror archive path contains a comma, which FILE_PATHS cannot represent:"
            mirror_paths | tr '\0' '\n' | grep ','
            exit 1
          fi
          CHANGED="\$(mirror_paths | tr '\0' ',')"
          CHANGED="\${CHANGED%,}"
          if [ -z "\$CHANGED" ]; then
            echo "eligible=false" >> "\$GITHUB_OUTPUT"
            echo "Release branch already matches the mirror archive; nothing to fold."
            exit 0
          fi
          echo "file_paths=\$CHANGED" >> "\$GITHUB_OUTPUT"
          echo "eligible=true" >> "\$GITHUB_OUTPUT"
          echo "Folding \$(printf '%s\n' "\$CHANGED" | tr ',' '\n' | wc -l) mirror archive path(s) into the release branch."

      - name: Commit folded archive to the release branch
        if: \${{ steps.mirror_fold.outputs.eligible == 'true' }}
        uses: vig-os/commit-action@0361e9aa65b64711a18286ac5dfdcba7cc7a2ac7  # v0.3.2
        env:
          GH_TOKEN: \${{ steps.commit_app_token.outputs.token }}
          GITHUB_REPOSITORY: \${{ github.repository }}
          TARGET_BRANCH: refs/heads/release/\${{ needs.validate.outputs.version }}
          MAX_ATTEMPTS: "3"
          COMMIT_MESSAGE: "chore: fold sync mirror archive into release \${{ needs.validate.outputs.version }}"
          FILE_PATHS: \${{ steps.mirror_fold.outputs.file_paths }}

      - name: Re-pull release branch and verify the fold landed
        if: \${{ steps.mirror_fold.outputs.eligible == 'true' }}
        env:
          VERSION: \${{ needs.validate.outputs.version }}
        run: |
          set -euo pipefail
          retry --retries 3 --backoff 3 --max-backoff 20 -- git fetch origin "release/\$VERSION"
          git reset --hard "origin/release/\$VERSION"
          # Assert the POST-CONDITION, not the step outcome: commit-action
          # reports success when it commits nothing (#1502), and a fold that
          # announces N paths and lands zero must not be green — promote later
          # force-resets the mirror onto main and would take the only copy of
          # the archive with it. M/D = a mirror path this branch lacks or has
          # stale; A = a release-only path, tolerated (archives only grow).
          retry --retries 3 --backoff 3 --max-backoff 20 -- git fetch origin "${MANIFEST_SYNC_TARGET}"
          UNFOLDED="\$(git diff --name-only --no-renames --diff-filter=MD FETCH_HEAD HEAD -- docs/issues docs/pull-requests)"
          if [ -n "\$UNFOLDED" ]; then
            echo "ERROR: the fold did not land — release/\$VERSION is missing or stale for:"
            printf '%s\n' "\$UNFOLDED"
            exit 1
          fi
          echo "Fold verified: release/\$VERSION carries the mirror archive."
YAML
            # shellcheck disable=SC2016  # literal $VERSION: the anchor is the rendered YAML's shell line, not an expansion
            sed -i '/^          git reset --hard "origin\/release\/\$VERSION"$/r '"$fold_block" "$rc"
            rm -f "$fold_block"
        fi

        # After the release PR merges, main carries exactly the archive the
        # release folded in, so promote re-bases the mirror onto main and its
        # divergence stays bounded to post-release snapshot commits (#1424).
        # Ref mutation goes via git push, never the REST refs API (#1157,
        # #1377); the mirror is unprotected by design and its history is
        # regenerated state, so a force reset loses nothing. A concurrent
        # nightly sync run is benign — the next nightly regenerates any
        # clobbered delta.
        local prom="$WORKSPACE_DIR/.github/workflows/promote-release.yml"
        if [[ -f "$prom" ]]; then
            cat >> "$prom" <<YAML

  # Rendered by init-workspace.sh (#1424): DEVKIT_SYNC_TARGET mirror mode.
  reset-sync-mirror:
    name: Reset sync mirror onto main
    needs: [resolve-toolchain, merge]
    runs-on: ubuntu-24.04
    container:
      image: \${{ needs.resolve-toolchain.outputs.image }}
      credentials:
        username: \${{ github.actor }}
        password: \${{ secrets.GHCR_PULL_TOKEN || github.token }}
    timeout-minutes: 5
    if: \${{ needs.merge.result == 'success' }}
    permissions:
      contents: read
      packages: read
    defaults:
      run:
        shell: bash

    steps:
      # Token FIRST, then check out with it: git authenticates through the
      # credentials checkout persists as http.<host>.extraheader, and that
      # header outranks any userinfo embedded in a push URL. The previous
      # form (default checkout + token in the URL) therefore pushed as
      # github-actions[bot] and 403'd on every run (#1503). \`contents: read\`
      # above is deliberate and stays: the mirror reset must carry the Commit
      # App identity, so do not "fix" a future 403 by granting the Actions
      # token \`contents: write\`.
      - name: Generate commit app token
        id: commit_app_token
        uses: actions/create-github-app-token@bcd2ba49218906704ab6c1aa796996da409d3eb1  # v3
        with:
          client-id: \${{ secrets.COMMIT_APP_CLIENT_ID }}
          private-key: \${{ secrets.COMMIT_APP_PRIVATE_KEY }}

      - name: Checkout repository
        uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
        with:
          token: \${{ steps.commit_app_token.outputs.token }}

      - name: Set up devkit toolchain
        uses: ./.github/actions/setup-devkit-toolchain
        with:
          mode: \${{ needs.resolve-toolchain.outputs.mode }}
          devkit-version: \${{ needs.resolve-toolchain.outputs.image-tag }}

      - name: Verify main carries the mirror archive
        id: archive_guard
        run: |
          set -euo pipefail
          # The reset below is only the harmless housekeeping its comment
          # claims if main ALREADY carries the archive the mirror is being
          # reset away from — the release fold puts it there (#1424). When the
          # fold is skipped or broken (#1502), force-pushing main onto the
          # mirror would delete the only copy of the snapshots. So assert the
          # precondition and skip loudly instead: a stale mirror self-heals at
          # the next nightly sync, deleted snapshots do not.
          retry --retries 3 --backoff 3 --max-backoff 20 -- git fetch origin main
          MAIN_SHA="\$(git rev-parse FETCH_HEAD)"
          echo "main_sha=\$MAIN_SHA" >> "\$GITHUB_OUTPUT"
          MIRROR_REF="\$(retry --retries 3 --backoff 3 --max-backoff 20 -- git ls-remote origin "refs/heads/${MANIFEST_SYNC_TARGET}")"
          if [ -z "\$MIRROR_REF" ]; then
            echo "safe=false" >> "\$GITHUB_OUTPUT"
            echo "::warning::Mirror branch '${MANIFEST_SYNC_TARGET}' not found; nothing to reset."
            exit 0
          fi
          retry --retries 3 --backoff 3 --max-backoff 20 -- git fetch origin "${MANIFEST_SYNC_TARGET}"
          STRANDED="\$(git diff --name-only --no-renames --diff-filter=MD FETCH_HEAD "\$MAIN_SHA" -- docs/issues docs/pull-requests)"
          if [ -n "\$STRANDED" ]; then
            echo "safe=false" >> "\$GITHUB_OUTPUT"
            echo "::warning::Skipping the mirror reset: main is missing or stale for \$(printf '%s\n' "\$STRANDED" | wc -l) archive path(s) the mirror carries. Check the release fold (#1502)."
            printf '%s\n' "\$STRANDED"
            exit 0
          fi
          echo "safe=true" >> "\$GITHUB_OUTPUT"
          echo "main carries the mirror archive; the reset is safe."

      - name: Force-reset mirror to main
        if: \${{ steps.archive_guard.outputs.safe == 'true' }}
        env:
          MAIN_SHA: \${{ steps.archive_guard.outputs.main_sha }}
        run: |
          set -euo pipefail
          # After the merged release PR, main carries the folded archive (the
          # step above proved it), so the mirror re-bases onto main and its
          # divergence stays bounded (#1424). Push, never the REST refs API
          # (#1157, #1377). The mirror is unprotected and its history is
          # regenerated state — with the guard above passing, a force reset
          # loses nothing; a racing nightly sync self-heals at its next run.
          # The push authenticates as the Commit App through the credentials
          # the checkout persisted (#1503).
          retry --retries 3 --backoff 5 --max-backoff 30 -- git push --force origin "\${MAIN_SHA}:refs/heads/${MANIFEST_SYNC_TARGET}"
          echo "Mirror '${MANIFEST_SYNC_TARGET}' reset to main @ \${MAIN_SHA}"
YAML
        fi
    fi

    echo "Rendered sync-issues settings (target=${MANIFEST_SYNC_TARGET:-default}, schedule=${MANIFEST_SYNC_SCHEDULE:-default})"
}

# Render the commit-App environment binding (#1710): bind every scaffolded job
# that MINTS the commit App token to a GitHub deployment environment, so
# COMMIT_APP_CLIENT_ID / COMMIT_APP_PRIVATE_KEY can live as ENVIRONMENT secrets
# behind a deployment branch policy instead of as org/repo secrets that a job on
# ANY branch can read — the commit App usually carries a branch-protection
# bypass, so that surface let any write-access account push a branch, mint the
# token and write straight past the default branch's protection. A no-op when
# DEVKIT_COMMIT_APP_ENVIRONMENT is unset, so an unconfigured workspace stays
# byte-for-byte unchanged (the knob's whole contract for existing consumers).
#
# The pair list is `grep COMMIT_APP .github/workflows/` reduced to the job that
# owns each create-github-app-token step, PLUS the `reset-sync-mirror` job that
# render_sync_settings appends to promote-release.yml in mirror mode (#1424) —
# which mints the same token and no template grep can see. Hence the position
# AFTER that render. Every entry is `-f`-guarded AND skipped when its job key is
# absent, so one list covers the trunk model (which copy-excludes
# sync-main-to-dev.yml and prepare-hotfix.yml), the feature opt-outs (a
# release-less or sync-less consumer) and the mirror-mode job with no branching.
# Job keys are unique per file at two-space indent, and a mapping key's position
# carries no meaning, so `environment: '<name>'` is appended as the job's first
# key; a job already carrying one is skipped (the prefix test tolerates the quote),
# so a re-render over an un-recopied tree cannot stack a second key.
# prepare-release-extension.yml is PRESERVED (the consumer's own) and its template
# mints nothing — a consumer whose extension does adds the key there itself, which
# is a documented note, not a render.
#
# The name is rendered SINGLE-QUOTED, unconditionally. The allowed charset admits
# YAML 1.1 bool and number shapes — `true`/`no` parse as booleans, `0755` as the
# integer 493, `1e3` as a float — and an unquoted scalar hands GitHub a non-string
# `environment`, which it rejects at dispatch. actionlint does not flag it, so the
# first failure would be in a consumer's repo. Quoting is always safe here because
# the guard already refuses `'` (and everything else that would need escaping).
#
# release-core.yml is the odd one out: it is a `workflow_call` CALLEE, where
# `on.workflow_call` takes no `environment` and the `github` context is the
# CALLER's — so the key goes on its `finalize` job, never on release.yml's
# `core:` (`uses:`) job, which GitHub does not allow to carry `environment`. And
# with the pair held ONLY as environment secrets, the caller's `secrets: inherit`
# resolves nothing, which a `required: true` declaration refuses before the
# callee's job (and its environment) ever starts — hence the `required: false`
# flip, after which the job-level environment is what supplies them.
render_commit_app_environment() {
    [[ -n "$MANIFEST_COMMIT_APP_ENVIRONMENT" ]] || return 0

    local env_name="$MANIFEST_COMMIT_APP_ENVIRONMENT"
    local pair wf job f bound=0
    for pair in \
        "sync-issues.yml:sync" \
        "sync-main-to-dev.yml:sync" \
        "prepare-release.yml:prepare" \
        "prepare-release.yml:rollback" \
        "prepare-hotfix.yml:prepare" \
        "prepare-hotfix.yml:rollback" \
        "release.yml:rollback" \
        "release-core.yml:finalize" \
        "promote-release.yml:reset-sync-mirror" \
        "repository-dispatch.yml:deploy"; do
        wf="${pair%%:*}"
        job="${pair##*:}"
        f="$WORKSPACE_DIR/.github/workflows/$wf"
        [[ -f "$f" ]] || continue
        grep -q "^  ${job}:\$" "$f" || continue
        # Idempotence: `sed -n '/job/{n;p;}'` prints the line AFTER the job key.
        if [[ "$(sed -n "/^  ${job}:\$/{n;p;}" "$f")" == "    environment: "* ]]; then
            continue
        fi
        sed -i "/^  ${job}:\$/a\\    environment: '${env_name}'" "$f"
        bound=$((bound + 1))
    done

    # The two workflow_call declarations the caller can no longer satisfy (above).
    # `{n;n;s/…/}` walks the declaration's own `description:` then `required:`
    # line, so it can only ever rewrite those two entries' own flag.
    local rc="$WORKSPACE_DIR/.github/workflows/release-core.yml"
    if [[ -f "$rc" ]]; then
        sed -i -E '/^      COMMIT_APP_(CLIENT_ID|PRIVATE_KEY):$/{n;n;s/^(        required: )true$/\1false/}' "$rc"
    fi

    echo "Rendered commit-App environment binding: ${env_name} (${bound} token-minting job(s))"
}

# Rewrite one `- --<flag>=<value>` arg of the validate-branch-name hook in $1
# (#1760). The hook's args are single `--flag=value` lines precisely so each
# render owns one whole line; the address range scopes the substitution to that
# hook's entry (its `- id:` line through the next `- id:`/`- repo:`), so a
# consumer's own hook carrying a same-named flag is never touched. Values are
# charset-guarded where they resolve (lowercase alphanumerics, commas, the two
# model names), so they are safe in the `#`-delimited replacement.
render_branch_guard_arg() {
    local pc="$1" flag="$2" value="$3"
    sed -i -E "/^[[:space:]]*-[[:space:]]+id:[[:space:]]+validate-branch-name[[:space:]]*\$/,/^[[:space:]]*-[[:space:]]+(id|repo):/ s#^([[:space:]]*-[[:space:]]+--${flag}=).*\$#\1${value}#" "$pc"
}

# Render the branch guard's workflow model (#1224, #1642): validate-branch-name's
# `--workflow` arg (#1760; gitflow also allows the long-lived `dev` branch).
#
# Split out of render_workflow_model, which applies the gitflow -> trunk retarget
# ONE WAY (it early-returns unless the model is trunk). That is harmless for
# every other file it touches, because they are MANAGED: the template overwrite
# restores the gitflow shape and the render simply does not re-run. It is NOT
# harmless for .pre-commit-config.yaml, which is PRESERVED — a consumer switching
# back to gitflow kept the trunk edit and lost `dev` silently, on a repo whose
# manifest says gitflow. So this runs for BOTH models and writes the arg FROM
# the resolved model: idempotent, and a default gitflow scaffold stays
# byte-identical to the template, drift baseline included.
render_branch_guard_model() {
    local model="$1" pc
    pc="$(precommit_render_target)" || return 0

    render_branch_guard_arg "$pc" workflow "$model"
    echo "Rendered branch guard: workflow model ${model}"
}

# Render the Refs policy knob (#1282, #1633): DEVKIT_REFS_OPTIONAL_TYPES — or
# DEVKIT_REFS_POLICY, the sugar it subsumes — steers the validate-commit-msg
# hook's `--refs-optional-types` arg in the scaffolded .pre-commit-config.yaml.
# Both keys resolve ABOVE into RESOLVED_REFS_OPTIONAL_TYPES; the IDENTICAL
# resolution drives CI's validate-commit-range from the same keys in
# .github/actions/resolve-toolchain/action.yml and the flake-generated consumer
# hook in nix/hooks.nix (three renderers, one resolution) — keep them in
# lockstep. UNCONDITIONAL and idempotent (#1640): the resolved value is written
# on every run, so an unset knob writes the same `chore` the template already
# ships (byte-identical default scaffold) AND a consumer who CLEARS the key gets
# the default back. A key-shaped early return would leave the previous render in
# this PRESERVED file while CI, which re-derives from .vig-os every run, resolved
# the default. The anchored sed targets only the quoted arg value, distinct from
# the branch guard's `- --flag=` arg lines and render_commit_types' `--types`
# sed on the same file, so all compose.
# Excise the actionlint hook when the actionlint feature is disabled (#1660).
# The feature's other half — .github/actionlint.yaml — is a feature_paths entry
# the copy-exclude and prune handle, but the hook lives INSIDE the preserved
# .pre-commit-config.yaml, which no path prune can reach. Leaving it behind
# would be the incoherent half-state: a repo linting with actionlint's bare
# built-in list, failing on any scaffold-rendered label it does not know.
#
# The template brackets the block with `# >>> devkit:actionlint` / `# <<<`
# sentinels. Comments are invisible to the data-level drift gate
# (tests/test_flake_hooks.py parses the YAML), so the markers stay in step with
# nix/hooks.nix while giving this excision an exact range instead of a
# structural guess at where the block ends.
#
# The marker match is whole-line and the id EXACT — followed by whitespace (the
# sentinel's own trailing prose) or end of line (#1727). Unanchored, a consumer's
# own `# >>> devkit:actionlint-extra` pair opened the range too and the opt-out
# took their block with the hook's.
#
# Guarded, not unconditional (unlike render_refs_policy): this REMOVES rather
# than substitutes, so there is no value to re-write on every run — and a
# consumer who clears the key gets the hook back from the template copy on the
# next --force. Idempotent either way: a second run finds no sentinels.
render_actionlint_optout() {
    local pc tmp
    feature_active actionlint && return 0
    pc="$(precommit_render_target)" || return 0
    grep -qE '^[[:space:]]*# >>> devkit:actionlint([[:space:]]|$)' "$pc" || return 0

    # The sentinel range deletion alone (sed range-delete, pre-#1800) left the
    # blank lines flanking the block in place, so the excision produced two
    # adjacent blank lines — "too many blank lines (2 > 1)" under the
    # consumer's own yamllint (empty-lines: max 1, #1800). This awk pass does
    # the same range delete PLUS drops the one blank line immediately BEFORE
    # the opening sentinel, by deferring every blank line's print by one line
    # so it can be dropped instead of printed when the very next line turns
    # out to start the block. Blank runs anywhere else in the file pass
    # through unchanged (each deferred blank is flushed before the next
    # non-matching line), so this is scoped to the one seam the excision
    # creates, not a file-wide blank-line collapse.
    #
    # splice_lines's COPY-not-rename note applies here too: the new content is
    # written to a temp file and copied back over the original so the
    # consumer's file keeps its mode and inode.
    tmp="$(mktemp)"
    awk '
        /^[[:space:]]*# >>> devkit:actionlint([[:space:]]|$)/ {
            pending = 0
            skip = 1
            next
        }
        skip {
            if ($0 ~ /^[[:space:]]*# <<< devkit:actionlint([[:space:]]|$)/) skip = 0
            next
        }
        /^[[:space:]]*$/ {
            if (pending) print ""
            pending = 1
            next
        }
        {
            if (pending) { print ""; pending = 0 }
            print
        }
        END { if (pending) print "" }
    ' "$pc" > "$tmp"
    cat "$tmp" > "$pc"
    rm -f "$tmp"
    echo "Excised the actionlint hook (feature disabled via DEVKIT_FEATURES_DISABLED, #1660)."
}

# ── preserved hook-config reconciliation (#1654) ──────────────────────────────
# #1652 made two divergences of a PRESERVED .pre-commit-config.yaml visible; this
# is the half that repairs them. Both write into a file the consumer owns, so
# each carries its own evidence gate, and neither touches anything else in the
# file: their global/per-hook `exclude:` patterns, their ordering and their
# comments all survive. Not a new risk class for this file — five renders already
# sed it on every upgrade (branch guard #1642, refs policy #1282/#1633, commit
# types #1431, branch types #1432, actionlint opt-out #1660). What is new is
# rewriting STRUCTURE rather than a knob value.
#
# Case 1 (fold) replaces a block the template retired BECAUSE it breaks, gated on
# a byte-identical match against the historical template text — the only evidence
# that the bytes being overwritten are devkit's own output rather than the
# consumer's. One edited byte (an extended `exclude:`, a Renovate-bumped `rev:`)
# and the fold declines, leaving #1652's warning to say so. Under-folding is safe
# and visible; over-folding destroys consumer content.
#
# Case 2 (insert) delivers a hook the consumer's file lacks ENTIRELY. Absence is
# ambiguous — never received, or deliberately deleted — so it mirrors
# retired_prune_paths' PREVIOUS_PIN gate (#1348) in the other direction: insert
# only when the tree was generated BEFORE the release that started shipping the
# hook, i.e. the consumer never had the chance to decline it. The insert then
# fires at most once per repo (the same run advances the pin past that release),
# so a later hand-deletion is permanent and #1651's "a deletion sticks" holds.
# DEVKIT_FEATURES_DISABLED is the declarative opt-out and is honoured first.
#
# Both report on the machine channel #1652 opened (`preserved-hook-fold:` /
# `preserved-hook-insert:` on stdout, which devkit-upgrade.yml lifts into the
# step summary and the adoption PR body) and land as ordinary reviewable hunks.

# Print "START END" (1-based, inclusive) for the devkit-owned block of hook $2 in
# file $1, or return 1. Two strategies, in order:
#
#   sentinels   `# >>> devkit:<id>` / `# <<< devkit:<id>`, the range #1660
#               introduced for the actionlint opt-out. Preferred wherever
#               present: exact rather than a structural guess, it carries the
#               block's explanatory comment, and — decisively for Case 2 — a
#               block inserted WITHOUT its sentinels would be invisible to
#               render_actionlint_optout, silently outliving the opt-out.
#               The id is matched EXACTLY — whole-line, and followed by whitespace
#               or end of line (#1727) — so a pair bracketing
#               `shellcheck-composite-actions` is invisible to a lookup for
#               `shellcheck`. A pair is still a FEATURE gate and not a way to
#               carry prose, which is why #1725 taught the structural strategy to
#               carry the comment rather than sentinel-wrapping an ungrouped hook.
#   structural  the `- repo:` entry holding `- id: <hook>`, PLUS the run of
#               full-line comments directly above it, ending at the last line
#               before the next entry that is neither blank nor an entry-level
#               comment (those introduce the NEXT block, and a consumer's comment
#               is theirs to keep).
#
# The comment run is part of the block, not decoration around it (#1725): the
# template's prose says why a hook exists and what it deliberately does NOT cover,
# and a consumer copy extracted from `- repo:` down arrives as an unexplained
# `entry:`. actionlint kept its comment only because the opt-out sentinels happen
# to bracket it — a property of that hook being feature-gated, not of the
# extraction. Three things stop the sweep, so it can only ever take lines that
# introduce THIS entry: a blank line, a line that is not a whole-line comment,
# and a `# >>> devkit:` / `# <<< devkit:` sentinel (the latter closes the
# PREVIOUS block; taking either would hand a copy half a sentinel pair, which
# a feature excision's `sed` range would then read as running to EOF).
#
# Used on the template (to read the block to write) and on the consumer's file
# (to find the anchor entry to write after), hence the whitespace tolerance. Only
# the START moves: the anchor path reads the END, which is unchanged.
# shellcheck source=assets/preserved-hooks.sh
source "$(dirname "${BASH_SOURCE[0]}")/preserved-hooks.sh"

# The template's current block for hook $1, verbatim. Read from the RENDERED
# template, never re-derived: the committed scaffold YAML is generated from
# nix/hooks.nix and gated against it (tests/test_flake_hooks.py), so reading it
# is the one source that cannot drift from what a new scaffold receives.
template_hook_block() {
    local tpl="$TEMPLATE_DIR/.pre-commit-config.yaml"
    local range
    [[ -f "$tpl" ]] || return 1
    range="$(hook_block_range "$tpl" "$1")" || return 1
    sed -n "${range%% *},${range##* }p" "$tpl"
}

# Every hook id the template places BEFORE hook $1, one per line, NEAREST
# FIRST — the candidate anchors an insert writes after, in preference order.
# Derived from the template rather than tabulated, so a template reorder moves
# the insert position with it.
#
# A list rather than the single immediate neighbour (#1725): the neighbour may be
# a hook this consumer opted out of, and one feature's opt-out may not withhold
# an unrelated later hook. Walking outward keeps the position defensible — every
# candidate is a hook the template puts before the new one, so the nearest
# present one bounds the insert on the correct side of everything around it.
template_hook_anchors() {
    local tpl="$TEMPLATE_DIR/.pre-commit-config.yaml"
    local range start anchors
    [[ -f "$tpl" ]] || return 1
    range="$(hook_block_range "$tpl" "$1")" || return 1
    start="${range%% *}"
    [[ "$start" -gt 1 ]] || return 1
    anchors="$(head -n "$((start - 1))" "$tpl" \
        | sed -n -E 's/^[[:space:]]*-[[:space:]]+id:[[:space:]]+([^[:space:]]+)[[:space:]]*$/\1/p' \
        | tac)"
    [[ -n "$anchors" ]] || return 1
    printf '%s\n' "$anchors"
}

# Print "START END" for the first VERBATIM occurrence of the block in file $2
# inside file $1, or return 1. Whole-line equality, no normalization: this is
# Case 1's entire safety property.
verbatim_block_range() {
    awk '
        NR == FNR { n[++nn] = $0; next }
        { h[++hn] = $0 }
        END {
            if (nn == 0 || hn < nn) exit 1
            for (i = 1; i + nn - 1 <= hn; i++) {
                ok = 1
                for (j = 1; j <= nn; j++)
                    if (h[i + j - 1] != n[j]) { ok = 0; break }
                if (ok) { print i, i + nn - 1; exit 0 }
            }
            exit 1
        }
    ' "$2" "$1"
}

# Rewrite $1 replacing lines $2..$3 (inclusive) with $4. An empty range
# ($3 = $2 - 1) inserts $4 before line $2 instead.
#
# The new content is assembled in a temp file and then COPIED back over the
# original rather than renamed onto it: a rename would replace the consumer's
# file with mktemp's 0600 inode, silently de-group-reading a tracked file (and
# breaking a hardlink). precommit_render_target has already refused a symlink,
# so the target is a regular file whose mode and inode this preserves.

# Rewrite $1 without lines $2..$3 (inclusive). Same copy-back as splice_lines,
# for the same mode/inode reason.

# Print "ANCHOR END" for template hook $2 in file $1: the nearest hook the
# template places before it that the file carries (#1725), and the last line of
# that hook's block — the insert goes after END. Returns 1 when the template
# has no predecessor at all (a template defect, not a consumer one) and 2 when
# the file carries none of them (no defensible position).
#
# The winning range is whatever hook_block_range prefers for that hook — the
# SENTINEL range where it has one, so an insert after a bracketed block lands
# after its closing sentinel rather than inside the range the feature's
# excision deletes.
hook_insert_point() {
    local pc="$1" hook="$2"
    local anchors candidate range
    anchors="$(template_hook_anchors "$hook")" || return 1
    while IFS= read -r candidate; do
        [[ -n "$candidate" ]] || continue
        if range="$(hook_block_range "$pc" "$candidate")"; then
            printf '%s %s\n' "$candidate" "${range##* }"
            return 0
        fi
    done <<< "$anchors"
    return 2
}

# Blocks the template retired, one row per historical SHAPE:
#
#   <drift id>|<current hook id>|<variant key>[|template]
#
# The drift id is #1652's, so a fold reports the closure of the same finding the
# scan reports open; the hook id names the CURRENT template block that replaces
# it. The optional fourth field is the placement: empty splices the replacement
# where the retired block was (both are whole repo blocks); `template` deletes
# the retired block and inserts the replacement at its template position — for
# a retired hook ENTRY inside another repo's `hooks:` list, where a `repo:
# local` block cannot go.
#
# NOT listed: the two pre-0.3.0 pymarkdown shapes (`rev: v0.9.23` with
# `args: ["scan"]`, and the same rev with `-c .pymarkdown fix` and no exclude).
# No consumer is pinned that far back, and an unlisted shape falls through to the
# #1652 warning — the safe direction.
retired_hook_blocks() {
    printf '%s\n' 'pymarkdown-pre-1170|pymarkdown|pymarkdown-0.3.0'
    # The pre-#1760 branch guard: pre-commit-hooks' no-commit-to-branch with a
    # regex, replaced by the validate-branch-name local hook — the one rule CI
    # runs too. Three shapes: 0.3.0 (no renovate clause), 1.8.0 (#1433), and
    # the #1767 comment that only ever reached dev-pinned scaffolds.
    printf '%s\n' 'no-commit-to-branch-pre-1760|validate-branch-name|no-commit-to-branch-0.3.0|template'
    printf '%s\n' 'no-commit-to-branch-pre-1760|validate-branch-name|no-commit-to-branch-1.8.0|template'
    printf '%s\n' 'no-commit-to-branch-pre-1760|validate-branch-name|no-commit-to-branch-1767|template'
}

# The verbatim historical template text of variant $1. Byte-for-byte what the
# template shipped, and it must stay that way: re-indenting it or "tidying" the
# rev would silently stop the fold matching the repos it exists for, with nothing
# failing. tests/test_scaffold_preserved_hooks.py keeps its own copy to catch it.
retired_hook_block_text() {
    case "$1" in
        # Shipped 0.3.0 -> 1.3.x; #1170 replaced it with the language: system
        # form in 1.4.0.
        pymarkdown-0.3.0)
            cat <<'DEVKIT_RETIRED_BLOCK'
  - repo: https://github.com/jackdewinter/pymarkdown
    rev: f93643d339dfee2a1022e7b05e8b5a281bfac553  # v0.9.23
    hooks:
      - id: pymarkdown
        name: pymarkdown
        args: ["-c", ".pymarkdown", "fix"]
        exclude: ^(README\.md|CONTRIBUTE\.md|TESTING\.md)
DEVKIT_RETIRED_BLOCK
            ;;
        # Shipped 0.3.0 -> 1.7.x.
        no-commit-to-branch-0.3.0)
            cat <<'DEVKIT_RETIRED_BLOCK'
      # Enforce topic branch naming:
      # - chore/<short_summary> (no issue required)
      # - <type>/<issue_number>-<short_summary> (for feature, bugfix, etc.)
      # - worktree/<issue_number> (autonomous worktree branches)
      # Allows main, dev, and branches matching the convention.
      - id: no-commit-to-branch
        name: branch-name (enforce <type>/<issue>-<summary>)
        args:
          - --branch
          - __none__  # override default so main/dev are not protected
          - --pattern
          - "^(?!main$)(?!dev$)(?!^(chore)/[a-z0-9]+(-[a-z0-9]+)*$)(?!^(feature|bugfix|hotfix|release|docs|test|refactor)/[0-9]+-[a-z0-9]+(-[a-z0-9]+)*$)(?!^worktree/[0-9]+$).+$"
DEVKIT_RETIRED_BLOCK
            ;;
        # Shipped 1.8.0 -> 1.17.x (#1433 added the renovate clause).
        no-commit-to-branch-1.8.0)
            cat <<'DEVKIT_RETIRED_BLOCK'
      # Enforce topic branch naming:
      # - chore/<short_summary> (no issue required)
      # - <type>/<issue_number>-<short_summary> (for feature, bugfix, etc.)
      # - worktree/<issue_number> (autonomous worktree branches)
      # - renovate/* (Renovate's branch namespace; maintainer fix-up commits)
      # Allows main, dev, and branches matching the convention.
      - id: no-commit-to-branch
        name: branch-name (enforce <type>/<issue>-<summary>)
        args:
          - --branch
          - __none__  # override default so main/dev are not protected
          - --pattern
          - "^(?!main$)(?!dev$)(?!^(chore)/[a-z0-9]+(-[a-z0-9]+)*$)(?!^(feature|bugfix|hotfix|release|docs|test|refactor)/[0-9]+-[a-z0-9]+(-[a-z0-9]+)*$)(?!^renovate/.+$)(?!^worktree/[0-9]+$).+$"
DEVKIT_RETIRED_BLOCK
            ;;
        # Dev only, never released (#1767's comment).
        no-commit-to-branch-1767)
            cat <<'DEVKIT_RETIRED_BLOCK'
      # Enforce topic branch naming:
      # - chore/<short_summary> (no issue required; likewise every other
      #   Refs-optional commit type from DEVKIT_REFS_OPTIONAL_TYPES, #1767)
      # - <type>/<issue_number>-<short_summary> (for feature, bugfix, etc.)
      # - worktree/<issue_number> (autonomous worktree branches)
      # - renovate/* (Renovate's branch namespace; maintainer fix-up commits)
      # Allows main, dev, and branches matching the convention.
      - id: no-commit-to-branch
        name: branch-name (enforce <type>/<issue>-<summary>)
        args:
          - --branch
          - __none__  # override default so main/dev are not protected
          - --pattern
          - "^(?!main$)(?!dev$)(?!^(chore)/[a-z0-9]+(-[a-z0-9]+)*$)(?!^(feature|bugfix|hotfix|release|docs|test|refactor)/[0-9]+-[a-z0-9]+(-[a-z0-9]+)*$)(?!^renovate/.+$)(?!^worktree/[0-9]+$).+$"
DEVKIT_RETIRED_BLOCK
            ;;
    esac
}

# Erase, from stdin, exactly the slots the pre-#1760 knob renders wrote into
# the no-commit-to-branch block, so one historical text matches EVERY rendered
# variant of it (types x issue-less types x gitflow/trunk). Applied to BOTH
# sides of the fold comparison — the historical text and a copy of the
# consumer's file — and line-preserving, so a match range in the copy is the
# range in the file itself:
#
#   - the two alternations (`(?!^(<types>)/[0-9]` and `(?!^(<types>)/[a-z0-9]`),
#     in the charset the knob guards admit, become a placeholder;
#   - the gitflow `(?!dev$)` clause is dropped, and the two comment phrases the
#     trunk render rewrote are mapped onto their trunk form.
#
# Nothing else is normalised: a consumer who edited the pattern's shape, added
# a clause, or changed a comment line no longer matches, keeps their block, and
# still hears about it from the #1652 scan. A hand-edited alternation is
# indistinguishable from a knob render — but the unconditional renders rewrote
# those on every upgrade anyway (#1640), so no customisation is lost to it.
# Harmless to the pymarkdown shape, which contains none of these slots.
retired_block_normalize() {
    sed -E \
        -e 's#\(\?!\^\([a-z0-9|]+\)/\[0-9\]#(?!^(@)/[0-9]#g' \
        -e 's#\(\?!\^\([a-z0-9|]+\)/\[a-z0-9\]#(?!^(@)/[a-z0-9]#g' \
        -e 's#\(\?!dev\$\)##g' \
        -e 's|# Allows main, dev, and|# Allows main and|' \
        -e 's|main/dev are not protected|main is not protected|'
}

# Hooks the template ships that an older tree never received — the mirror of
# retired_paths (#1348), keyed the other way:
#
#   <first release shipping it> <hook id> <feature group>
#
# The feature group is the durable opt-out (DEVKIT_FEATURES_DISABLED); a hook
# that belongs to no group leaves it empty. A grouped hook must be
# sentinel-delimited in the template, or the group's excision render could not
# reach the copy this pass inserts.
#
# Adding a row: the version is the release that FIRST ships the hook. Too high
# only under-inserts (safe); too low would re-add a hook a consumer deleted, so
# when in doubt round up.
inserted_hook_blocks() {
    # actionlint had been on PATH since #995 with nothing running it; the hook
    # reached new scaffolds only (#1660).
    printf '%s\n' '1.16.0 actionlint actionlint'
    # actionlint refuses a composite action outright, so #1704's hook is the only
    # thing linting .github/actions/*/action.yml run bodies; the template gained
    # it in #1718, new scaffolds only (#1717). Two fields: no feature group.
    #
    # 1.17.0 by construction — dev holds feat commits since 1.16.0 (#1718, #1724)
    # and no breaking change. A train renamed UPWARD leaves this row harmless (no
    # consumer can be pinned at 1.17.0); a DOWNWARD rename would re-add a hook a
    # consumer deleted (#1651) and must edit this row on the release branch,
    # which #1723's Phase 1 prerequisite makes a checked step.
    #
    # Ordering is not a dependency since #1725 — the fallback anchors this block
    # on whichever predecessor the file carries, so the row would be delivered
    # either way — but it keeps a single pass template-faithful: with the
    # actionlint row met first, a pre-1.16.0 tree receives THAT block and this one
    # anchors on it, landing where the template puts it rather than one entry
    # earlier, after `shellcheck`.
    printf '%s\n' '1.17.0 shellcheck-composite-actions'
}

# Plan-mode heading, printed once and only when there is something to report.
RECONCILE_PLAN_HEADED=false
reconcile_plan_header() {
    if [[ "$RECONCILE_PLAN_HEADED" != "true" ]]; then
        echo ""
        echo "Preserved hook config — the upgrade reconciles .pre-commit-config.yaml (#1654):"
        RECONCILE_PLAN_HEADED=true
    fi
}

# Case 1. Only the FIRST occurrence of a shape is folded; a second copy keeps
# warning, which is the honest report for a file nobody can prove the intent of.
fold_retired_hook_blocks() {
    local mode="$1" pc="$2"
    local drift_id hook_id variant placement needle hay range start end replacement
    local point rc
    while IFS='|' read -r drift_id hook_id variant placement; do
        [[ -n "$drift_id" && -n "$hook_id" && -n "$variant" ]] || continue
        needle="$(mktemp)"
        hay="$(mktemp)"
        retired_hook_block_text "$variant" | retired_block_normalize > "$needle"
        retired_block_normalize < "$pc" > "$hay"
        range=""
        if [[ -s "$needle" ]]; then
            range="$(verbatim_block_range "$hay" "$needle" || true)"
        fi
        rm -f "$needle" "$hay"
        [[ -n "$range" ]] || continue
        if ! replacement="$(template_hook_block "$hook_id")"; then
            echo "Warning: the template ships no '$hook_id' block to replace the retired $drift_id one (#1654)." >&2
            continue
        fi
        # A relocated replacement needs somewhere to go. Without a defensible
        # position, removing the retired block would leave no guard at all, so
        # the fold declines and the #1652 scan reports the block instead.
        if [[ "$placement" == "template" ]] \
            && ! grep -qE "^[[:space:]]*-[[:space:]]+id:[[:space:]]+${hook_id}[[:space:]]*\$" "$pc"; then
            rc=0
            hook_insert_point "$pc" "$hook_id" > /dev/null || rc=$?
            if [[ "$rc" -ne 0 ]]; then
                echo "Warning: the preserved .pre-commit-config.yaml carries none of the hooks the template places before '$hook_id', so the retired $drift_id block is left in place (#1760)." >&2
                continue
            fi
        fi
        # Recorded in BOTH modes: the #1652 scan skips a drift id this pass
        # repairs, so the preview never tells a consumer to hand-fold a block
        # the run folds for them.
        FOLD_PLANNED_IDS+=("$drift_id")
        start="${range%% *}"
        end="${range##* }"
        if [[ "$mode" == "plan" ]]; then
            reconcile_plan_header
            echo "  !  .pre-commit-config.yaml — the retired $drift_id block will be REPLACED by the template's '$hook_id' hook"
            continue
        fi
        if [[ "$placement" == "template" ]]; then
            delete_lines "$pc" "$start" "$end"
            if ! grep -qE "^[[:space:]]*-[[:space:]]+id:[[:space:]]+${hook_id}[[:space:]]*\$" "$pc"; then
                point="$(hook_insert_point "$pc" "$hook_id")"
                end="${point##* }"
                splice_lines "$pc" "$((end + 1))" "$end" "$(printf '\n%s' "$replacement")"
            fi
        else
            splice_lines "$pc" "$start" "$end" "$replacement"
        fi
        echo "Folded the retired $drift_id block into the template's '$hook_id' hook (#1654)."
        echo "preserved-hook-fold: $drift_id in .pre-commit-config.yaml"
    done < <(retired_hook_blocks)
}

# Case 2. Five gates, each load-bearing — the first two mirror
# retired_prune_paths' provenance evidence, the rest are this case's own:
#  - a pin is present and semver-shaped. No pin (fresh install, hand-made tree)
#    means no evidence about this tree's provenance, so nothing is written;
#  - the pin PREDATES the release that first shipped the hook. A repo at or past
#    it has SEEN the hook, so its absence is a decision and must stick (#1651);
#  - the hook's feature group is not disabled — the declarative opt-out (#1660)
#    outranks the version evidence;
#  - the hook id is absent from the file. Also what makes an rc -> final upgrade
#    (whose pin is lower than the release) a no-op;
#  - the template ships the block AND the consumer's file carries at least one of
#    the hooks the template places before it. The NEAREST present one is the
#    anchor (#1725): the immediate neighbour may be a hook this consumer opted
#    out of, and one feature's opt-out may not withhold an unrelated later hook.
#    A file carrying not one predecessor has no defensible position: skip rather
#    than guess, and leave the #878 template diff as the fallback.
insert_missing_hook_blocks() {
    local mode="$1" pc="$2"
    local ver hook feat block point rc anchor end
    [[ -n "$PREVIOUS_PIN" ]] || return 0
    [[ "$PREVIOUS_PIN" =~ ^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$ ]] || return 0
    while read -r ver hook feat; do
        [[ -n "$ver" && -n "$hook" ]] || continue
        version_lt "$PREVIOUS_PIN" "$ver" || continue
        if [[ -n "$feat" ]] && ! feature_active "$feat"; then
            continue
        fi
        if grep -qE "^[[:space:]]*-[[:space:]]+id:[[:space:]]+${hook}[[:space:]]*\$" "$pc"; then
            continue
        fi
        block="$(template_hook_block "$hook")" || continue
        # A template with no predecessor at all (rc 1) is a template defect,
        # not a consumer one — silent, like a missing block above.
        rc=0
        point="$(hook_insert_point "$pc" "$hook")" || rc=$?
        [[ "$rc" -ne 1 ]] || continue
        if [[ "$rc" -ne 0 ]]; then
            echo "Warning: the preserved .pre-commit-config.yaml carries none of the hooks the template places before '$hook', so the new block has nothing to anchor on (#1654)." >&2
            echo "         Skipping the insert — fold the block in from the template diff above by hand." >&2
            continue
        fi
        anchor="${point%% *}"
        end="${point##* }"
        if [[ "$mode" == "plan" ]]; then
            reconcile_plan_header
            echo "  +  .pre-commit-config.yaml — the '$hook' hook will be INSERTED after '$anchor' (shipped since $ver; this tree is pinned at $PREVIOUS_PIN)"
            continue
        fi
        splice_lines "$pc" "$((end + 1))" "$end" "$(printf '\n%s' "$block")"
        echo "Inserted the '$hook' hook after '$anchor' (shipped since $ver, this tree predates it at $PREVIOUS_PIN, #1654)."
        echo "preserved-hook-insert: $hook in .pre-commit-config.yaml"
    done < <(inserted_hook_blocks)
}

docs_recipes_consumer_owned() {
    local recipes="$WORKSPACE_DIR/justfile.devkit-docs"
    [[ -L "$recipes" ]] || { [[ -e "$recipes" ]] && ! head -n 1 "$recipes" | grep -q '^# Managed by vigOS devkit'; }
}

docs_module_name_clash() {
    local file
    for file in "$1" "$WORKSPACE_DIR/justfile.project" "$WORKSPACE_DIR/justfile.local"; do
        [[ -f "$file" ]] || continue
        if grep -qE '^[[:space:]]*(@?devkit-docs([[:space:]]|:)|alias[[:space:]]+devkit-docs[[:space:]]*:=|mod\??[[:space:]]+devkit-docs([[:space:]]|$))' "$file"; then
            return 0
        fi
    done
    return 1
}

plan_docs_module() {
    local recipes="$WORKSPACE_DIR/justfile.devkit-docs"
    local pc="$WORKSPACE_DIR/.pre-commit-config.yaml"
    if docs_recipes_consumer_owned; then
        reconcile_plan_header
        echo "  =  consumer-owned justfile.devkit-docs retained"
    fi
    case " $MANIFEST_MODULES " in
        *" docs "*)
            reconcile_plan_header
            echo "  +  insert/reconcile docs hooks in .pre-commit-config.yaml"
            if ! docs_recipes_consumer_owned; then
                echo "  +  managed justfile.devkit-docs and justfile devkit-docs module"
            fi
            ;;
        *)
            if [[ -f "$pc" && ! -L "$pc" ]] && grep -qE '^[[:space:]]*# >>> devkit:docs([[:space:]]|$)' "$pc"; then
                reconcile_plan_header
                echo "  -  managed docs hooks in .pre-commit-config.yaml"
            fi
            if [[ -e "$recipes" ]] && ! docs_recipes_consumer_owned; then
                reconcile_plan_header
                echo "  -  managed justfile.devkit-docs and justfile devkit-docs module"
            fi
            ;;
    esac
}

# Module-owned hooks extend preserved-config reconciliation; store symlinks stay
# owned by mkProjectShell. Reconciliation warnings must not abort an upgrade.
render_docs_module() {
    local enabled=false pc="$WORKSPACE_DIR/.pre-commit-config.yaml"
    local recipes="$WORKSPACE_DIR/justfile.devkit-docs"
    local justfile="$WORKSPACE_DIR/justfile" tmp managed=false
    if [[ "${1:-apply}" == plan ]]; then
        plan_docs_module
        return 0
    fi
    case " $MANIFEST_MODULES " in *" docs "*) enabled=true ;; esac
    if docs_recipes_consumer_owned; then
        echo "Notice: consumer-owned justfile.devkit-docs retained; add document recipes by hand if needed." >&2
    elif [[ "$enabled" == true ]]; then
        cp "$TEMPLATE_DIR/../justfile.d/docs.justfile" "$recipes"
        managed=true
    else
        rm -f "$recipes"
    fi
    if [[ -f "$justfile" && ! -L "$justfile" ]]; then
        tmp="$(mktemp)"
        awk -v old="import? 'justfile.devkit-docs'" -v previous="mod docs 'justfile.devkit-docs'" -v module="mod devkit-docs 'justfile.devkit-docs'" '$0 != old && $0 != previous && $0 != module' "$justfile" > "$tmp"
        if [[ "$managed" == true ]]; then
            if docs_module_name_clash "$tmp"; then
                echo "Notice: devkit-docs name clash; document module not loaded. Please rename the consumer recipe, alias or module in justfile, justfile.project or justfile.local and rerun the installer." >&2
            else
                printf "mod devkit-docs 'justfile.devkit-docs'\n" >> "$tmp"
            fi
        fi
        cat "$tmp" > "$justfile"
        rm -f "$tmp"
    fi
    if [[ "$enabled" == true ]] || { [[ -f "$pc" && ! -L "$pc" ]] && grep -qE '^[[:space:]]*# (>>>|<<<) devkit:docs([[:space:]]|$)|^[[:space:]]*# devkit-state:' "$pc"; }; then
        if ! command -v reconcile-preserved-hooks >/dev/null 2>&1; then
            echo "Warning: enter the devkit toolchain to reconcile docs hooks; see docs/NIX.md." >&2
        elif ! reconcile-preserved-hooks "$WORKSPACE_DIR" "$TEMPLATE_DIR/../docs-hooks.json" "$enabled"; then
            echo "Warning: docs hook reconciliation declined; installer continues. Follow the manual advice above." >&2
        fi
    fi
}

# One pass, two gates. `apply` rewrites; `plan` reports what a real run would do
# and touches nothing (the --preview contract, #886). Both refuse the same two
# targets through precommit_render_target (#1640): an absent config, and a
# flake-hooks consumer's /nix/store symlink — that consumer's hooks come from
# nix/hooks.nix, which already carries both fixes.
reconcile_preserved_hooks() {
    local mode="${1:-apply}"
    local pc
    if pc="$(precommit_render_target)"; then
        fold_retired_hook_blocks "$mode" "$pc"
        insert_missing_hook_blocks "$mode" "$pc"
    fi
    render_docs_module "$mode"
}

# Excise the release recipes when the release feature is disabled (#1656). Every
# recipe in the block dispatches a workflow feature_paths already copy-excludes,
# and `reset-changelog` additionally reads the root CHANGELOG.md the same group
# withholds since #1651 — so the whole set is dead in a release-disabled repo,
# and `just --list` advertising it is the incoherent half-state (the same
# argument as the actionlint hook above).
#
# The `just` surface follows the feature group rather than each recipe learning
# to fail fast: DISABLED_FEATURES is the SSoT, and teaching eight recipe bodies
# in a MANAGED file to re-parse `.vig-os` at runtime would copy it into the
# scaffold output. A whole-file feature_paths entry is not available either —
# justfile.gh also carries the github/git helpers, which are not release
# machinery — so the group takes the section, exactly as the trunk model already
# takes the `prepare-hotfix` recipe from this same file (#1625).
#
# Unlike the actionlint case this file is MANAGED: the template copy is rewritten
# on every upgrade, so the excision is re-applied each run and clearing the key
# restores the recipes. Idempotent either way: a second run finds no sentinels.
render_release_optout() {
    local jg
    feature_active release && return 0
    jg="$WORKSPACE_DIR/.devcontainer/justfile.gh"
    [[ -f "$jg" ]] || return 0
    grep -qE '^[[:space:]]*# >>> devkit:release([[:space:]]|$)' "$jg" || return 0

    # Whole-line, exact id — the same #1727 anchoring as the actionlint excision:
    # a `# >>> devkit:release-notes` pair is not this group's.
    sed -i -E '/^[[:space:]]*# >>> devkit:release([[:space:]]|$)/,/^[[:space:]]*# <<< devkit:release([[:space:]]|$)/d' "$jg"
    # The block is the file's tail, so its removal strands the blank line that
    # separated it — and a managed file ending on a double newline is rewritten
    # by the consumer's end-of-file-fixer, then restored by the next upgrade.
    sed -i '${/^$/d}' "$jg"
    echo "Dropped the release recipes from .devcontainer/justfile.gh (feature disabled via DEVKIT_FEATURES_DISABLED, #1656)."
}

# Managed docs are rendered after the template copy, just like workflow knobs.
# Keep the default text byte-identical; use the validator's resolved exemption
# list so explicit DEVKIT_REFS_OPTIONAL_TYPES overrides the policy here too.
render_commit_standard() {
    local doc="$WORKSPACE_DIR/docs/COMMIT_MESSAGE_STANDARD.md" mode=some type exemptions branch_note start end
    local -a _doc_types
    [[ -f "$doc" ]] || return 0
    [[ "$RESOLVED_REFS_OPTIONAL_TYPES" == chore && "$RESOLVED_COMMIT_TYPES" != chore ]] && return 0
    if [[ "$RESOLVED_REFS_OPTIONAL_TYPES" == none ]]; then
        mode=none
        exemptions="No commit types are exempt from the Refs requirement."
        # shellcheck disable=SC2016
        branch_note='The issue-less `chore/<summary>` branch form ([#1767](https://github.com/vig-os/devkit/issues/1767)) remains allowed under every policy.'
    else
        mode=all
        IFS=',' read -ra _doc_types <<< "$RESOLVED_COMMIT_TYPES"
        for type in "${_doc_types[@]}"; do
            if [[ ",$RESOLVED_REFS_OPTIONAL_TYPES," != *",$type,"* ]]; then
                mode=some
            fi
        done
        # shellcheck disable=SC2016
        branch_note='Each exempt type also gets an issue-less `<type>/<summary>` branch form, as `chore/<summary>` has ([#1767](https://github.com/vig-os/devkit/issues/1767)).'
        exemptions="The following commit types may omit the \`Refs:\` line:"
        exemptions+=$'\n'
        IFS=',' read -ra _doc_types <<< "$RESOLVED_REFS_OPTIONAL_TYPES"
        for type in "${_doc_types[@]}"; do
            if [[ "$type" == chore ]]; then
                exemptions+=$'\n'"- **\`chore\`** — The \`Refs:\` line is **optional**. Maintenance commits (e.g. dependency bumps, sync operations, tooling updates) may not relate to a specific issue. When a related issue or PR exists, including \`Refs:\` is still recommended."
            else
                exemptions+=$'\n'"- **\`$type\`** — The \`Refs:\` line is optional."
            fi
        done
    fi
    start="$(grep -n '^The following commit types have a relaxed' "$doc" | cut -d: -f1)" || true
    end="$(grep -n '^Additionally, the CI validator' "$doc" | cut -d: -f1)" || true
    if [[ ! "$start" =~ ^[0-9]+$ || ! "$end" =~ ^[0-9]+$ ]] || ((start >= end)); then
        echo "Error: $doc: missing or invalid Exemptions anchors" >&2
        return 1
    fi
    exemptions+=$'\n\n'"$branch_note"
    splice_lines "$doc" "$start" "$((end - 1))" "$exemptions"$'\n'
    case "$mode" in
        all)
            # Markdown backticks below are literal, not shell substitutions.
            # shellcheck disable=SC2016
            sed -i \
                -e 's/Mandatory for most types. Exactly one line/Optional for all approved types. When present, use exactly one line/' \
                -e 's/provides mandatory traceability/provides optional traceability/' \
                -e 's/Only one `Refs:` line is allowed/When present, only one `Refs:` line is allowed/' \
                -e 's/^At least one reference to a GitHub issue must be present/When a Refs line is present, at least one reference to a GitHub issue must be present/' "$doc"
            ;;
        none)
            # shellcheck disable=SC2016
            sed -i \
                -e 's/Mandatory for most types/Mandatory for all approved types/' \
                -e 's/ See \[Exemptions\](#exemptions) for types where `Refs:` is optional\.//' "$doc"
            ;;
        some)
            sed -i 's/Mandatory for most types/Required unless the type is listed under Exemptions/' "$doc"
            ;;
    esac
}

render_security_practices() {
    local doc="$WORKSPACE_DIR/SECURITY.md"
    [[ -f "$doc" ]] || return 0
    if ! feature_active renovate; then
        sed -i '/^- Renovate monitors dependencies/d' "$doc"
    fi
    feature_active scanning && return 0
    sed -i \
        -e '/^- OpenSSF Scorecard runs weekly/d' \
        -e '/^- CodeQL static analysis scans/d' \
        -e '/^### OpenSSF Scorecard accepted findings/,$d' "$doc"
    # Removing the final section leaves its separating blank line behind.
    sed -i '${/^$/d}' "$doc"
}

render_refs_policy() {
    local pc
    pc="$(precommit_render_target)" || return 0

    sed -i -E "s|^([[:space:]]*\"--refs-optional-types\", \")[^\"]*(\",)\$|\1${RESOLVED_REFS_OPTIONAL_TYPES}\2|" "$pc"
    echo "Rendered Refs policy: refs-optional-types=${RESOLVED_REFS_OPTIONAL_TYPES}"
}

# Render the commit-types knob (#1431): DEVKIT_COMMIT_TYPES replaces the
# validate-commit-msg hook's `--types` arg in the scaffolded
# .pre-commit-config.yaml with the resolved list (guarded + resolved above; the
# IDENTICAL list drives CI's validate-commit-range via resolve-toolchain's
# `commit-types` output — two renderers, one key, keep in lockstep).
# UNCONDITIONAL and idempotent (#1640), like render_refs_policy: an unset key
# rewrites the stock 11 the template already ships, so a default scaffold stays
# byte-identical, and CLEARING the key restores them instead of stranding the
# previous render in this PRESERVED file. The anchored sed targets only the
# quoted `--types` value — distinct from render_refs_policy's
# `--refs-optional-types` anchor and the branch guard's `- --types=` arg line
# (validate-branch-name, #1760) on the same file — so all compose.
render_commit_types() {
    local pc
    pc="$(precommit_render_target)" || return 0

    sed -i -E "s|^([[:space:]]*\"--types\", \")[^\"]*(\",)\$|\1${RESOLVED_COMMIT_TYPES}\2|" "$pc"
    echo "Rendered commit types: ${RESOLVED_COMMIT_TYPES}"
}

# Render the branch-types knob (#1432): DEVKIT_BRANCH_TYPES replaces the
# validate-branch-name hook's `--types` arg (#1760) in the scaffolded
# .pre-commit-config.yaml (guarded + resolved above; the IDENTICAL set drives
# the flake consumer surface via the template flake.nix reader and CI's
# branch-name gate via resolve-toolchain's `branch-types` output — keep in
# lockstep). UNCONDITIONAL and idempotent (#1640), like the two renders above:
# the anchor is the arg's own line, whatever value a previous render left, so
# clearing the key restores the stock set.
render_branch_types() {
    local pc
    pc="$(precommit_render_target)" || return 0

    render_branch_guard_arg "$pc" types "$RESOLVED_BRANCH_TYPES"
    echo "Rendered branch types: ${RESOLVED_BRANCH_TYPES}"
}

# Render the issue-less branch form (#1767): every Refs-optional commit type
# also gets `<type>/<summary>` — validate-branch-name's `--issueless-types` arg
# (#1760). DERIVED from RESOLVED_REFS_OPTIONAL_TYPES (never its own key, so a
# branch may skip the issue only where its commits may), with `chore` as a
# floor — the sync-main-to-dev and devkit-upgrade bot branches are
# `chore/<slug>`, so no Refs policy may drop them — and the `none` sentinel
# dropped. The default and DEVKIT_REFS_POLICY=required therefore resolve to
# plain `chore`: byte-identical to the template. The IDENTICAL derivation drives
# the flake consumer surface (issuelessBranchTypesFor in nix/hooks.nix) and CI's
# branch-name gate (resolve-toolchain's `issueless-branch-types` output) — keep
# in lockstep. UNCONDITIONAL and idempotent (#1640), like render_branch_types.
# Charset is already guarded where the Refs set resolves above.
render_issueless_branch_types() {
    local pc
    pc="$(precommit_render_target)" || return 0

    local types="chore" _itype
    IFS=',' read -ra _itypes <<< "$RESOLVED_REFS_OPTIONAL_TYPES"
    for _itype in "${_itypes[@]}"; do
        [[ "$_itype" == "chore" || "$_itype" == "none" ]] && continue
        types+=",$_itype"
    done

    render_branch_guard_arg "$pc" issueless-types "$types"
    echo "Rendered issue-less branch types: ${types}"
}

# Warn if forcing (prompt user) - show which files would be overwritten
if [[ "$FORCE" == "true" ]]; then
    echo ""
    echo "Checking for files that would be affected..."

    # Classify how each template file lands in the workspace
    CONFLICTS=()
    PRESERVED=()
    ADDED=()
    while IFS= read -r -d '' workspace_file; do
        # Get relative path back out of the emitted destination: both sides glue
        # with the same "$WORKSPACE_DIR/", so the strip is lossless.
        rel_path="${workspace_file#"$WORKSPACE_DIR"/}"

        # Mode/config copy excludes (#1196): skip the template paths the real
        # rsync copy skips for the resolved mode and the consumer's config
        # (.devcontainer/ #738, docs/container-ci-quirks.md #989, the template
        # .typos.toml when the consumer carries an alternate spelling #913/#1280),
        # so --preview never lists them as ADDED. SSoT: MODE_CONFIG_EXCLUDES, also
        # consumed by the rsync copy below; a directory entry (.devcontainer)
        # matches its whole subtree.
        # trunk workflow model (#1205): the gitflow-only workflows are
        # copy-excluded too, so they never land in a trunk workspace — keep the
        # report truthful (a leftover copy on a gitflow->trunk upgrade is
        # listed under DELETIONS). Both checks live in copy_excluded.
        if copy_excluded "$rel_path"; then
            continue
        fi
        # Devcontainer and bare modes prune the flake.nix/.envrc stubs they would
        # themselves create — unless they pre-exist (#859), in which case they
        # fall through to the PRESERVED listing below. This is a post-copy prune,
        # not an rsync exclude, so it stays separate from MODE_CONFIG_EXCLUDES.
        if [[ "$MODE" == "devcontainer" || "$MODE" == "bare" ]] \
            && [[ "$rel_path" == "flake.nix" || "$rel_path" == ".envrc" ]] \
            && [[ ! -e "$workspace_file" ]]; then
            continue
        fi

        # path_present, not -e: a dangling store symlink (#1117) at a preserved
        # path exists in the tree and must classify as PRESERVED, not ADDED.
        if path_present "$workspace_file"; then
            if is_preserved_file "$rel_path"; then
                PRESERVED+=("$rel_path")
            else
                CONFLICTS+=("$rel_path")
            fi
        else
            ADDED+=("$rel_path")
        fi
    # The copy step's own candidate walk (#1716), so the report cannot classify a
    # template entry the copy never transfers: emit_template_candidates prunes
    # COPY_PRUNE_NAMES by BASENAME at any depth, exactly as the rsync
    # `--exclude=` patterns do, where this walk's former `! -path "*/.venv/*"`
    # skipped only the CONTENTS of such a directory and reported a *file* named
    # `.git` or `.venv` as ADDED. `-type f` stays explicit (the emitter defaults
    # to `-true` and would emit directories too). The two `docs/` predicates are
    # report-only: they have had no copy analogue since #1466 deleted the rsync
    # excludes #951 mirrored, and the template ships neither path.
    done < <(emit_template_candidates "$TEMPLATE_DIR" -type f \
        ! -path "*/docs/issues/*" ! -path "*/docs/pull-requests/*")

    # Mode-prune deletions (#886): paths that exist right now and the upgrade
    # would remove. Mirrors the prune guards further down (#738/#859/#877).
    DELETIONS=()
    if [[ "$MODE" == "direnv" || "$MODE" == "bare" ]]; then
        if [[ -e "$WORKSPACE_DIR/.devcontainer" && "$DEVCONTAINER_PREEXISTED" != "true" ]]; then
            DELETIONS+=(".devcontainer/")
        elif [[ "$DEVCONTAINER_PREEXISTED" == "true" && "$PRUNE_DEVCONTAINER" == "true" ]]; then
            # --prune-devcontainer opts into removing a pre-existing container
            # on a container→direnv/bare migration (#990).
            DELETIONS+=(".devcontainer/ (pre-existing, pruned — #990)")
        elif [[ "$DEVCONTAINER_PREEXISTED" == "true" ]]; then
            # The #738 guard keeps a populated consumer .devcontainer/; say so
            # explicitly instead of leaving it silently absent from the report.
            PRESERVED+=(".devcontainer/ (pre-existing, kept — #738)")
        fi
        # Container-only documentation is pruned in the container-less modes
        # (#989): devkit-managed, so no pre-existence guard — mirrors the copy
        # filter above.
        if [[ -f "$WORKSPACE_DIR/docs/container-ci-quirks.md" ]]; then
            DELETIONS+=("docs/container-ci-quirks.md")
        fi
    else
        # The devcontainer-mode flake.nix/.envrc prune only removes stubs this
        # scaffold itself creates (#859), so it never deletes an existing file.
        if [[ -f "$WORKSPACE_DIR/.devcontainer/justfile.base" ]]; then
            DELETIONS+=(".devcontainer/justfile.base")
        fi
    fi

    # trunk workflow model (#1205): a gitflow->trunk upgrade removes the
    # now-excluded gitflow-only workflows (mirrors the .devcontainer/ deletion).
    # Mode-independent, so it sits outside the mode if/else above.
    for _p in "${TRUNK_EXCLUDED_WORKFLOWS[@]}"; do
        if trunk_excluded "$_p" && [[ -f "$WORKSPACE_DIR/$_p" ]]; then
            DELETIONS+=("$_p")
        fi
    done

    # Feature opt-outs (#1284): a disabled feature's pre-existing paths are
    # pruned on upgrade — list them under DELETIONS (mirrors the trunk
    # sync-main-to-dev entry above). EXCEPT the preserved class
    # (release-extension.yml, prepare-release-extension.yml,
    # publish-release-extension.yml, renovate.json),
    # which carry consumer implementation and are never pruned: report a
    # left-in-place notice instead (preview only — the post-copy prune echoes it
    # on a real --force run). sync-main-to-dev.yml is skipped when trunk already
    # listed it, so a trunk + release-disabled upgrade reports it exactly once.
    for _feat in "${INACTIVE_FEATURES[@]}"; do
        while IFS= read -r _p; do
            [[ -n "$_p" && -e "$WORKSPACE_DIR/$_p" ]] || continue
            inactive_feature_owns "$_feat" "$_p" || continue
            if [[ "$WORKFLOW_MODEL" == "trunk" \
                && "$_p" == ".github/workflows/sync-main-to-dev.yml" ]]; then
                continue
            fi
            if is_preserved_file "$_p"; then
                [[ "$PREVIEW" == "true" ]] && \
                    echo "  Note: $_p left in place (preserved); delete manually if unwanted (#1284)."
                continue
            fi
            DELETIONS+=("$_p")
        done < <(feature_paths "$_feat")
    done

    # Retired scaffold paths (#1348): shipped by the consumer's old devkit,
    # managed by no current mechanism. Reported like every other deletion so
    # --preview shows them before anything is touched. A retired skill dir the
    # prune empties is listed too; a consumer file left in one is preserved.
    _retired=()
    while IFS= read -r _p; do
        [[ -n "$_p" ]] || continue
        _retired+=("$_p")
        DELETIONS+=("$_p (retired scaffold path — #1348)")
    done < <(retired_prune_paths)
    while read -r _outcome _p; do
        case "$_outcome" in
            emptied) DELETIONS+=("$_p/ (retired skill dir, emptied — #2123)") ;;
            left) PRESERVED+=("$_p (yours, kept in a retired skill dir — #2123)") ;;
        esac
    done < <(retired_skill_dir_outcomes ${_retired[@]+"${_retired[@]}"})

    # Show preserved files
    if [[ ${#PRESERVED[@]} -gt 0 ]]; then
        echo ""
        echo "The following ${#PRESERVED[@]} file(s) will be PRESERVED (not overwritten):"
        echo "─────────────────────────────────────────────────────────────"
        for preserved in "${PRESERVED[@]}"; do
            echo "  ✓  $preserved"
        done
        echo "─────────────────────────────────────────────────────────────"
    fi

    # Show files that will be overwritten
    if [[ ${#CONFLICTS[@]} -eq 0 ]]; then
        echo ""
        echo "No existing files would be overwritten."
    else
        echo ""
        echo "The following ${#CONFLICTS[@]} file(s) will be OVERWRITTEN:"
        echo "─────────────────────────────────────────────────────────────"
        for conflict in "${CONFLICTS[@]}"; do
            echo "  ⚠  $conflict"
        done
        echo "─────────────────────────────────────────────────────────────"
        echo ""
    fi

    # Show paths the mode prune would delete (#886)
    if [[ ${#DELETIONS[@]} -gt 0 ]]; then
        echo ""
        echo "The following ${#DELETIONS[@]} path(s) will be DELETED:"
        echo "─────────────────────────────────────────────────────────────"
        for deletion in "${DELETIONS[@]}"; do
            echo "  ✗  $deletion"
        done
        echo "─────────────────────────────────────────────────────────────"
        echo ""
    fi

    # Preview mode (#886): also list the files new to the tree, then stop
    # before anything is mutated. The ADDED listing is preview-only so the
    # interactive --force report stays compact.
    if [[ "$PREVIEW" == "true" ]]; then
        if [[ ${#ADDED[@]} -eq 0 ]]; then
            echo ""
            echo "No new files would be added."
        else
            echo ""
            echo "The following ${#ADDED[@]} file(s) will be ADDED:"
            echo "─────────────────────────────────────────────────────────────"
            for added in "${ADDED[@]}"; do
                echo "  +  $added"
            done
            echo "─────────────────────────────────────────────────────────────"
        fi
        # Language pack base configs (#1496) live outside the template, so the
        # ADDED listing above cannot see them; report them from the same
        # decision seed_language_statics acts on.
        _statics_report=""
        while IFS= read -r -d '' _s_lang && IFS= read -r -d '' _s_src \
            && IFS= read -r -d '' _s_rel; do
            _statics_report+="  +  $_s_rel ($_s_lang pack base config)"$'\n'
        done < <(emit_language_statics)
        if [[ -n "$_statics_report" ]]; then
            echo ""
            echo "Language pack configs that will be SEEDED (yours from then on):"
            echo "─────────────────────────────────────────────────────────────"
            printf '%s' "$_statics_report"
            echo "─────────────────────────────────────────────────────────────"
        fi
        # Feature opt-outs (#1284): surface the disabled set so the preview is
        # self-explaining — the skipped paths are absent from ADDED above.
        if [[ ${#DISABLED_FEATURES[@]} -gt 0 ]]; then
            echo ""
            echo "Disabled features (DEVKIT_FEATURES_DISABLED): ${DISABLED_FEATURES[*]}"
        fi
        # Default-off groups opted into (#2122): reported like the disabled set.
        if [[ ${#ENABLED_FEATURES[@]} -gt 0 ]]; then
            echo ""
            echo "Enabled features (DEVKIT_FEATURES_ENABLED): ${ENABLED_FEATURES[*]}"
        fi
        # License selection (#1651): the copy-exclude keeps LICENSE out of the
        # classified listings above, so the preview must say what the run will
        # actually do to it — `proprietary` CREATES or REPLACES a file, and a
        # preview that showed neither would be the one thing this report may
        # never be: silent about a mutation. Pure reads, so the preview stays
        # side-effect-free.
        if [[ "$RESOLVED_LICENSE" != "apache-2.0" ]]; then
            echo ""
            echo "License: $RESOLVED_LICENSE (DEVKIT_LICENSE) — the Apache-2.0 template is not shipped."
            if [[ "$RESOLVED_LICENSE" == "proprietary" ]]; then
                if [[ ! -f "$WORKSPACE_DIR/LICENSE" ]]; then
                    echo "  +  LICENSE (rendered from the proprietary template)"
                elif license_is_stock_apache "$WORKSPACE_DIR/LICENSE"; then
                    echo "  !  LICENSE (the stock Apache scaffold copy will be REPLACED by the proprietary notice)"
                else
                    echo "  =  LICENSE left in place (not the stock Apache scaffold copy)"
                fi
            elif [[ -f "$WORKSPACE_DIR/LICENSE" ]]; then
                echo "  =  LICENSE left in place (devkit manages no license; delete it yourself if unwanted)"
            fi
        fi
        # trunk workflow model (#1205): the copied release workflows are
        # rendered dev -> main after the copy, so call it out in the preview.
        if [[ "$WORKFLOW_MODEL" == "trunk" ]]; then
            echo ""
            echo "Workflow model: trunk — the release workflows are rendered from the"
            echo "dev base to main (prepare-release/ci/codeql/sync-issues), along with"
            echo "the pre-commit branch guard."
        fi
        # Preserved hook-config reconciliation (#1654): the pass REWRITES a
        # consumer-owned file, which is the one thing this report may never be
        # silent about (same rule as the license replacement above). Plan mode
        # prints what the run would do and touches nothing — and records the
        # folds, so the scan right below stays consistent with it.
        reconcile_preserved_hooks plan
        # Known-bad preserved blocks (#1652): the preflight preview is where a
        # consumer looks BEFORE upgrading, and the scan reads a preserved file
        # the copy never touches — so it reports here exactly what the real run
        # would, side-effect-free.
        scan_known_bad_preserved
        echo ""
        echo "Preview complete — no files were changed."
        exit 0
    fi

    # Only prompt for confirmation in interactive mode
    if [[ "$NO_PROMPTS" != "true" ]]; then
        read -rp "Continue with --force? (y/N): " -n 1 -r
        echo
        if [[ ! $REPLY =~ ^[Yy]$ ]]; then
            echo "Aborted."
            exit 0
        fi
    else
        echo "Proceeding with --force (non-interactive mode)"
    fi
fi

# Land the resolved mode/identity into a PRE-EXISTING manifest before the early
# --no-prompts resolution below can abort (#885 + #916). The abort now fires
# before the rsync copy, so the post-copy early write-back would never run on an
# aborted upgrade — a torn legacy upgrade must still leave a truthful DEVKIT_MODE
# (never the template's) so the next --force run does not re-add pruned artifacts.
# A fresh scaffold has no .vig-os yet, so this writes nothing and the workspace
# stays pristine on abort. DEVKIT_REPO is only known after resolution and stays
# in the late write-back.
if [[ -f "$VIG_OS_MANIFEST" ]]; then
    write_manifest_value DEVKIT_MODE "$MODE"
    write_manifest_value DEVKIT_PROJECT "$SHORT_NAME"
    write_manifest_value DEVKIT_ORG "$ORG_NAME"
fi

# Persisted DEVKIT_REPO fills GITHUB_REPOSITORY when the env var is absent or
# still the OWNER/REPO placeholder (#885); an explicit env value wins. This runs
# before the early --no-prompts resolution below (#916) so a manifest-bearing
# upgrade resolves from its own .vig-os instead of aborting for a missing origin.
if [[ -z "${GITHUB_REPOSITORY:-}" || "${GITHUB_REPOSITORY:-}" == "OWNER/REPO" ]] \
    && [[ -n "$MANIFEST_REPO" ]]; then
    GITHUB_REPOSITORY="$MANIFEST_REPO"
    echo "GitHub repository from .vig-os manifest: $GITHUB_REPOSITORY"
fi

# Under --no-prompts, resolve (and validate) the GitHub origin for renovate.json
# BEFORE the first filesystem mutation (#916): a missing/underivable origin must
# abort while the workspace is still pristine, not after rsync has left a
# half-scaffolded tree. In interactive mode the resolution (which prompts) stays
# after the copy, at its original call site below, to preserve prompt ordering.
if [[ "$NO_PROMPTS" == "true" ]]; then
    resolve_github_repository
fi

# Copy template contents to workspace
echo "Initializing workspace from template..."
# ── Torn-window guard (#1480) ────────────────────────────────────────────────
# The template copy below overwrites .vig-os and the root .gitignore with
# template content (every knob empty, consumer sections gone) that is only
# refilled by the write-backs hundreds of lines further down. .vig-os is the
# INPUT of the next --force run, so an abort inside that window must not
# persist the blanked state: a run in the field aborted there and silently
# erased the repo's identity and feature opt-outs. Snapshot both files before
# the copy, restore them on any failing exit, and disarm once the late
# write-back has completed.
TORN_WINDOW_SNAPSHOT_DIR=""

restore_torn_window() {
    local status=$?
    if [[ "$status" -eq 0 || -z "$TORN_WINDOW_SNAPSHOT_DIR" ]]; then
        return 0
    fi
    local restored=()
    if [[ -f "$TORN_WINDOW_SNAPSHOT_DIR/vig-os" ]]; then
        cp -f "$TORN_WINDOW_SNAPSHOT_DIR/vig-os" "$VIG_OS_MANIFEST"
        restored+=(".vig-os")
    fi
    if [[ -f "$TORN_WINDOW_SNAPSHOT_DIR/gitignore" ]]; then
        cp -f "$TORN_WINDOW_SNAPSHOT_DIR/gitignore" "$WORKSPACE_DIR/.gitignore"
        restored+=(".gitignore")
    fi
    {
        echo ""
        echo "ERROR: workspace initialization failed mid-scaffold."
        if [[ ${#restored[@]} -gt 0 ]]; then
            echo "Restored the pre-run ${restored[*]} (the scaffold copy had already overwritten them)."
        fi
        echo "Other scaffold files may be half-applied — review with 'git status' and"
        echo "recover with 'git checkout -- <path>' where needed."
    } >&2
    rm -rf "$TORN_WINDOW_SNAPSHOT_DIR"
    return 0
}

arm_torn_window_guard() {
    TORN_WINDOW_SNAPSHOT_DIR="$(mktemp -d "${TMPDIR:-/tmp}/vig-os-preimage.XXXXXX")"
    if [[ -f "$VIG_OS_MANIFEST" ]]; then
        cp "$VIG_OS_MANIFEST" "$TORN_WINDOW_SNAPSHOT_DIR/vig-os"
    fi
    if [[ -f "$WORKSPACE_DIR/.gitignore" ]]; then
        cp "$WORKSPACE_DIR/.gitignore" "$TORN_WINDOW_SNAPSHOT_DIR/gitignore"
    fi
    trap restore_torn_window EXIT
}

disarm_torn_window_guard() {
    trap - EXIT
    if [[ -n "$TORN_WINDOW_SNAPSHOT_DIR" ]]; then
        rm -rf "$TORN_WINDOW_SNAPSHOT_DIR"
        TORN_WINDOW_SNAPSHOT_DIR=""
    fi
}

arm_torn_window_guard

echo "Copying files from $TEMPLATE_DIR to $WORKSPACE_DIR..."

# Note: Excluding .venv - it is used directly from the container image
# via UV_PROJECT_ENVIRONMENT environment variable (set in docker-compose.yml)
# Pre-commit cache is now at /opt/pre-commit-cache (not in assets/workspace)
#
# --checksum on every template copy (#1344): the dereferenced (-L) template
# files carry the Nix store's canonical epoch+1 mtime, and -a (-t) stamps that
# same mtime onto the workspace copies — so on the NEXT upgrade a template
# change that keeps the byte count identical (a digest-for-digest action bump)
# matches the consumer file on both size and mtime and rsync's quick-check
# silently skips it. Content comparison is the only sound check here; the
# template is small, so the cost is negligible.
if [[ "$SMOKE_TEST" == "true" ]]; then
    # Smoke mode: overwrite the managed scaffold (no preserve excludes — every
    # deploy is a fresh render), then overlay smoke-test assets.
    #
    # No --delete (#1466). It removed every tracked path the template does not
    # ship, which is the consumer's own payload: the smoke repo's pyproject.toml,
    # uv.lock, src/ and tests/. That was invisible while commit-action built the
    # deploy tree additively; once #1443 began publishing `git ls-files --deleted`
    # the 1.8.0-rc3 deploy committed those deletions and the smoke repo lost its
    # Python project. Retirement is expressed by the #1348 manifest (pruned below,
    # in this mode as in any other), not by a blanket delete — and the drift gate
    # re-scaffolds in NORMAL mode, which never deletes, so gate and deploy now
    # agree by construction. The docs/issues/ + docs/pull-requests/ excludes went
    # with it: they existed only to shield sync-issues output from --delete.
    #
    # /CHANGELOG.md is root-anchored (#953 semantics): the consumer's ROOT
    # changelog is consumer state — its own frozen release history
    # (## [X.Y.Z] - TBD) must survive re-deploys (#1403). The anchor keeps
    # .devcontainer/CHANGELOG.md (devkit's manifest mirror) syncing.
    rsync -avL --checksum "${COPY_PRUNE_EXCLUDES[@]}" --exclude='/CHANGELOG.md' "$TEMPLATE_DIR/" "$WORKSPACE_DIR/"

    SMOKE_TEST_DIR="$SCRIPT_DIR/smoke-test"
    if [[ -d "$SMOKE_TEST_DIR" ]]; then
        echo "Deploying smoke-test-specific files..."
        # Same prunes as the template copy, so the overlay's walks (the u+w
        # sweep, the substitution pass) never skip a path this copy wrote.
        rsync -avL --checksum "${COPY_PRUNE_EXCLUDES[@]}" "$SMOKE_TEST_DIR/" "$WORKSPACE_DIR/"
    else
        echo "Warning: Smoke-test directory not found at $SMOKE_TEST_DIR" >&2
    fi

    # First deploy only: bootstrap the workspace scaffold CHANGELOG
    # (## Unreleased skeleton). Later deploys never touch the consumer's
    # changelog; devkit's own history lives in .devcontainer/CHANGELOG.md.
    # The old cp + `prepare-changelog unprepare` here rewrote the consumer's
    # frozen ## [X.Y.Z] - TBD heading with devkit's dated release line
    # (unprepare no-ops since #590 — the first heading is always
    # ## Unreleased), guaranteeing a main<->dev sync conflict at every smoke
    # release (#1403).
    if [[ ! -f "$WORKSPACE_DIR/CHANGELOG.md" ]]; then
        echo "Bootstrapping workspace CHANGELOG.md from template scaffold..."
        cp -L "$TEMPLATE_DIR/CHANGELOG.md" "$WORKSPACE_DIR/CHANGELOG.md"
    fi
else
    # Build exclude list for preserved files that already exist
    # Root-anchor each exclude (leading slash) so it matches the exact
    # transfer-root path, not the basename at every depth (#953). Bare names
    # like README.md/CHANGELOG.md protect the consumer's ROOT docs only;
    # without the anchor rsync also skipped devkit-authored NESTED docs
    # (.devcontainer/README.md, .claude/skills/*/README.md), which the preview
    # (is_preserved_file, exact rel-path) still promised as ADDED. The anchor
    # matches is_preserved_file's exact-path semantics.
    # path_present, not -e: a preserved path that is a symlink of any kind —
    # including a dangling store symlink (#1117) — must be excluded from the
    # copy, or `rsync -avL` dereferences and writes a real template file over it.
    EXCLUDE_ARGS=()
    for preserved in "${PRESERVE_FILES[@]}"; do
        if path_present "$WORKSPACE_DIR/$preserved"; then
            EXCLUDE_ARGS+=("--exclude=/$preserved")
        fi
    done

    # Mode/config copy excludes (#1196): the same SSoT the --preview ADDED report
    # consults (MODE_CONFIG_EXCLUDES) — so preview and copy never disagree —
    # covering the mode-pruned .devcontainer/ (#738) and container-ci-quirks.md
    # (#989) plus the template .typos.toml when the consumer carries an alternate
    # spelling (#913/#1280). Root-anchored (leading slash) to
    # match is_preserved_file's exact transfer-root semantics (#953); a directory
    # entry (.devcontainer) excludes its whole subtree. Excluding these from the
    # copy (rather than copying-then-pruning) keeps a real .devcontainer/ intact.
    for excl in "${MODE_CONFIG_EXCLUDES[@]}"; do
        EXCLUDE_ARGS+=("--exclude=/$excl")
        # Surface the otherwise-silent alternate-typos skip so the consumer knows
        # which spelling of their config stands as the single config (#913, #1280).
        if [[ "$excl" == ".typos.toml" ]]; then
            echo "Consumer carries ${TYPOS_ALT_CONFIGS[*]}; not shipping template .typos.toml (#1280)."
        fi
        # Surface the flake-hooks skip so the upgrade report explains the
        # missing template YAML (#1255).
        if [[ "$excl" == ".pre-commit-config.yaml" ]]; then
            echo "Flake-generated pre-commit hooks consumer; not shipping template .pre-commit-config.yaml (#1255)."
        fi
    done

    # trunk workflow model (#1205): the long-lived dev branch, its sync
    # workflow and the main-cut hotfix lane disappear, so a trunk workspace
    # never receives them (a leftover copy is pruned after the copy below).
    for _p in "${TRUNK_EXCLUDED_WORKFLOWS[@]}"; do
        if trunk_excluded "$_p"; then
            EXCLUDE_ARGS+=("--exclude=/$_p")
        fi
    done

    # --prune-empty-dirs (#2122): a template directory whose every file is
    # excluded — docs/process/ and docs/tracking/ hold only the harness seeds —
    # is not created empty in a tree whose `harness` group is inactive. A git
    # checkout of the template holds no empty directory, so nothing else changes.
    rsync -avL --checksum --prune-empty-dirs "${COPY_PRUNE_EXCLUDES[@]}" "${EXCLUDE_ARGS[@]}" "$TEMPLATE_DIR/" "$WORKSPACE_DIR/"

    # ci.yml is a single mode-aware workflow (#991): it resolves DEVKIT_MODE at
    # run time via the resolve-toolchain job + setup-devkit-toolchain composite,
    # so every mode ships the same file — no per-mode overlay to re-apply.
fi

# The Nix-built image stores the baked template as read-only symlinks into the
# Nix store. The rsync `-L` (--copy-links) above dereferences them into real
# files, but those inherit the store's read-only (0444) mode. Make the scaffold
# user-writable so the placeholder substitution below — and the user's own edits
# — work. No-op on the Debian image (its template files are already writable).
# Scoped to template-derived paths (#1480), keyed on the template tree like the
# +x sweep below (#1195): a blanket `chmod -R` walked the consumer's ENTIRE
# workspace — .git object packs (deliberately 0444), a multi-GB Cargo target/,
# node_modules — none of which the scaffold writes, and every one of them a
# surface for the transient fts walk failure that aborted a run in the field.
# Symlinks are skipped: chmod would follow them to a target the scaffold does
# not own (a preserved store symlink target is read-only by design, #1117).
# Pruned like the copy since #1700: a template `.venv` is never transferred, so
# its workspace twin is the consumer's own virtualenv — not a scaffold path, and
# its mode not ours to lift.
sweep_scaffold_writable() {
    local src_dir="$1" dest
    local -a targets=()
    while IFS= read -r -d '' dest; do
        if [[ -e "$dest" && ! -L "$dest" ]]; then
            targets+=("$dest")
        fi
    done < <(emit_template_candidates "$src_dir")
    # One batched chmod instead of one fork per file (#1687): the per-file loop
    # was 23% of a scaffold's ~4.3k forks. The filter above is unchanged, so the
    # set of chmod'ed paths is identical; xargs chunks it under ARG_MAX, and the
    # emptiness guard keeps `printf '%s\0'` from emitting one empty filename.
    if ((${#targets[@]} > 0)); then
        printf '%s\0' "${targets[@]}" | xargs -0 -r chmod u+w --
    fi
}
chmod u+w "$WORKSPACE_DIR"
sweep_scaffold_writable "$TEMPLATE_DIR"
# Smoke overlays land outside the template tree; sweep them the same way.
if [[ "$SMOKE_TEST" == "true" && -n "${SMOKE_TEST_DIR:-}" && -d "$SMOKE_TEST_DIR" ]]; then
    sweep_scaffold_writable "$SMOKE_TEST_DIR"
fi

# Early write-back (#885): the rsync above just replaced .vig-os with the
# template, so until the late write-back below the manifest would claim the
# template's values instead of this run's. Any abort inside that window
# (e.g. resolve_github_repository under --no-prompts) must not persist a
# state the repo did not choose — the next --force run trusts the manifest.
# Mode and identity are already resolved, so land them now; DEVKIT_REPO is
# only known after resolve_github_repository and stays in the late write-back.
if [[ -f "$VIG_OS_MANIFEST" ]]; then
    write_manifest_value DEVKIT_MODE "$MODE"
    write_manifest_value DEVKIT_PROJECT "$SHORT_NAME"
    write_manifest_value DEVKIT_ORG "$ORG_NAME"
fi

# Prune the scaffold to the chosen delivery mode. Idempotent and safe: only
# removes paths inside the new workspace.
#   devcontainer -> remove the flake.nix + .envrc stub
#   direnv       -> remove the .devcontainer/ scaffold
#   both         -> keep everything
#   bare         -> remove .devcontainer/ AND the flake.nix + .envrc stub
case "$MODE" in
    bare)
        # Standards-only scaffold (#885): prune every container/flake
        # artifact, with the same pre-existence guards as the other modes —
        # consumer-owned files always survive (#738/#859).
        if [[ "$DEVCONTAINER_PREEXISTED" == "true" && "$PRUNE_DEVCONTAINER" != "true" ]]; then
            echo "bare mode: preserving existing .devcontainer/ (#738)"
        else
            if [[ "$DEVCONTAINER_PREEXISTED" == "true" ]]; then
                echo "bare mode: pruning pre-existing .devcontainer/ (--prune-devcontainer, #990)..."
            else
                echo "Pruning to 'bare' mode: removing .devcontainer/..."
            fi
            rm -rf "$WORKSPACE_DIR/.devcontainer"
        fi
        if [[ "$FLAKE_PREEXISTED" == "true" ]]; then
            echo "bare mode: preserving existing flake.nix (#859)"
        else
            echo "Pruning to 'bare' mode: removing flake.nix..."
            rm -f "$WORKSPACE_DIR/flake.nix"
        fi
        if [[ "$ENVRC_PREEXISTED" == "true" ]]; then
            echo "bare mode: preserving existing .envrc (#859)"
        else
            echo "Pruning to 'bare' mode: removing .envrc..."
            rm -f "$WORKSPACE_DIR/.envrc"
        fi
        ;;
    devcontainer)
        # Only prune the stub files this scaffold created; a consumer's own
        # pre-existing flake.nix/.envrc must survive (#859).
        if [[ "$FLAKE_PREEXISTED" == "true" ]]; then
            echo "devcontainer mode: preserving existing flake.nix (#859)"
        else
            echo "Pruning to 'devcontainer' mode: removing flake.nix..."
            rm -f "$WORKSPACE_DIR/flake.nix"
        fi
        if [[ "$ENVRC_PREEXISTED" == "true" ]]; then
            echo "devcontainer mode: preserving existing .envrc (#859)"
        else
            echo "Pruning to 'devcontainer' mode: removing .envrc..."
            rm -f "$WORKSPACE_DIR/.envrc"
        fi
        ;;
    direnv)
        # Only drop a .devcontainer/ that this scaffold created; never delete a
        # populated consumer .devcontainer/ that predates the (re)scaffold (#738).
        if [[ "$DEVCONTAINER_PREEXISTED" == "true" && "$PRUNE_DEVCONTAINER" != "true" ]]; then
            echo "direnv mode: preserving existing .devcontainer/ (#738)"
        else
            if [[ "$DEVCONTAINER_PREEXISTED" == "true" ]]; then
                echo "direnv mode: pruning pre-existing .devcontainer/ (--prune-devcontainer, #990)..."
            else
                echo "Pruning to 'direnv' mode: removing .devcontainer/..."
            fi
            rm -rf "$WORKSPACE_DIR/.devcontainer"
        fi
        ;;
    both)
        : # keep everything
        ;;
esac

# Container-only documentation (#989): prune a previously scaffolded
# docs/container-ci-quirks.md from the container-less modes. Devkit-managed
# (never in PRESERVE_FILES), so no pre-existence guard — the rsync above
# already excludes the template copy; this removes an old scaffold's leftover.
if [[ ("$MODE" == "direnv" || "$MODE" == "bare") \
    && -f "$WORKSPACE_DIR/docs/container-ci-quirks.md" ]]; then
    echo "Pruning container-only docs/container-ci-quirks.md (#989)..."
    rm -f "$WORKSPACE_DIR/docs/container-ci-quirks.md"
fi

# trunk workflow model (#1205): prune a gitflow-only workflow left by a prior
# gitflow scaffold on a gitflow->trunk upgrade. The rsync above already excludes
# the template copies; this removes the upgrade leftovers. Devkit-managed (never
# in PRESERVE_FILES), so no pre-existence guard — mirrors the container-docs prune.
for _p in "${TRUNK_EXCLUDED_WORKFLOWS[@]}"; do
    if trunk_excluded "$_p" && [[ -f "$WORKSPACE_DIR/$_p" ]]; then
        echo "Pruning ${_p##*/} for the trunk workflow model (#1205)..."
        rm -f "$WORKSPACE_DIR/$_p"
    fi
done

# Feature opt-outs (#1284): prune a disabled feature's pre-existing paths left
# by an earlier scaffold (the rsync copy already excludes them via
# MODE_CONFIG_EXCLUDES; this removes the upgrade leftover). Preserved-class files
# (release-extension.yml, prepare-release-extension.yml,
# publish-release-extension.yml, renovate.json) carry
# consumer implementation and are never pruned — print a left-in-place notice
# instead. Composes with the trunk gitflow-only prune above: those paths are
# skipped under trunk so each is pruned + echoed exactly once. Iterates every
# inactive group (#2122), so a default-off group that is not enabled is pruned
# like a disabled default-on one.
for _feat in "${INACTIVE_FEATURES[@]}"; do
    while IFS= read -r _p; do
        [[ -n "$_p" && -e "$WORKSPACE_DIR/$_p" ]] || continue
        inactive_feature_owns "$_feat" "$_p" || continue
        if trunk_excluded "$_p"; then
            continue
        fi
        # A default-on group is inactive because the repo disabled it; a
        # default-off one because the repo has not enabled it (#2122).
        if [[ "$(feature_default "$_feat")" == "on" ]]; then
            if is_preserved_file "$_p"; then
                echo "Feature '$_feat' disabled: $_p left in place (preserved); delete manually if unwanted (#1284)."
                continue
            fi
            echo "Pruning $_p for disabled feature '$_feat' (#1284)..."
        else
            if is_preserved_file "$_p"; then
                echo "Feature '$_feat' not enabled: $_p left in place (preserved); delete manually if unwanted (#2122)."
                continue
            fi
            echo "Pruning $_p for feature '$_feat' (not enabled) (#2122)..."
        fi
        rm -rf "${WORKSPACE_DIR:?}/$_p"
    done < <(feature_paths "$_feat")
done

# Retired scaffold paths (#1348): delete what an older devkit shipped into this
# tree and no current mechanism manages. Gating and rationale live in
# retired_prune_paths above; this is purely its executor, so the --preview
# report and the real run can never disagree.
# A retired skill dir goes only when the prune empties it; the outcomes are
# taken before anything is deleted, from the same function as the preview.
_retired=()
while IFS= read -r _p; do
    [[ -n "$_p" ]] && _retired+=("$_p")
done < <(retired_prune_paths)
_outcomes="$(retired_skill_dir_outcomes ${_retired[@]+"${_retired[@]}"})"
for _p in ${_retired[@]+"${_retired[@]}"}; do
    echo "Pruning retired scaffold path $_p (shipped before this repo's ${PREVIOUS_PIN} pin, #1348)..."
    rm -rf "${WORKSPACE_DIR:?}/$_p"
done
while read -r _outcome _p; do
    case "$_outcome" in
        emptied)
            echo "Removing retired skill dir $_p/, now empty (#2123)..."
            rm -rf "${WORKSPACE_DIR:?}/$_p"
            ;;
        left)
            echo "Kept your $_p: a file devkit never shipped, in a retired skill dir (#2123)."
            ;;
    esac
done <<< "$_outcomes"

# 0.4.0 retired .devcontainer/justfile.base (recipes relocated to
# justfile.project), so drop the stale copy an upgraded 0.3.x repo carries —
# nothing imports it anymore (#877). Only when this scaffold manages
# .devcontainer/: a direnv- or bare-mode consumer's own .devcontainer/ is
# never touched (#738).
if [[ "$MODE" != "direnv" && "$MODE" != "bare" \
    && -f "$WORKSPACE_DIR/.devcontainer/justfile.base" ]]; then
    echo "Removing retired .devcontainer/justfile.base (recipes live in justfile.project since 0.4.0)..."
    rm -f "$WORKSPACE_DIR/.devcontainer/justfile.base"
fi

# Pin the explicitly requested devcontainer version (#852). The image bakes
# the release it was built from into the scaffolded .vig-os (flake bootstrap),
# which is correct for finals but stale for release candidates: the repo-root
# pin only advances at finalize. install.sh forwards its --version here so the
# scaffold pins the image actually installed.
#
# Fall back to the image's authoritative built-tag record when no explicit
# override was forwarded (#921): a raw `podman run ... init-workspace.sh`
# upgrade (no install.sh) sets no VIG_OS_VERSION, so read the baked $VERSION_FILE
# to stamp the image's real tag instead of the stale baked template pin. When
# the record is absent (older image) or empty, VIG_OS_VERSION stays unset and
# the pin is left untouched — unchanged behavior. An explicit env override wins.
if [[ -z "${VIG_OS_VERSION:-}" && -f "$VERSION_FILE" ]]; then
    VIG_OS_VERSION="$(tr -d '[:space:]' < "$VERSION_FILE")"
    if [[ -n "$VIG_OS_VERSION" ]]; then
        echo "Using image built-tag record: $VIG_OS_VERSION"
    fi
fi

if [[ -n "${VIG_OS_VERSION:-}" && -f "$WORKSPACE_DIR/.vig-os" ]]; then
    if [[ ! "$VIG_OS_VERSION" =~ ^[A-Za-z0-9._-]+$ ]]; then
        echo "Error: invalid VIG_OS_VERSION: $VIG_OS_VERSION" >&2
        exit 1
    fi
    echo "Pinning DEVKIT_VERSION=${VIG_OS_VERSION} in .vig-os..."
    # Rewrite whichever version key the manifest carries to the renamed
    # DEVKIT_VERSION, so a stray legacy DEVCONTAINER_VERSION line is migrated
    # rather than left stale (#781).
    sed -i -E "s/^(DEVKIT_VERSION|DEVCONTAINER_VERSION)=.*/DEVKIT_VERSION=${VIG_OS_VERSION}/" "$WORKSPACE_DIR/.vig-os"

    # Flake pin / DEVKIT_VERSION lockstep skew warning (#1093). For direnv/flake
    # consumers the scaffold and the pinned `vigos` flake input deliver coupled
    # halves of the same change (e.g. #1053's JSONC banner is written by the
    # scaffold, but its compensating check-json exclude lives in nix/hooks.nix,
    # delivered through the flake input). Bumping only the scaffold while a pinned
    # `vigos` ref lags behind silently breaks every commit. We cannot fix it for
    # the consumer — flake.nix is a PRESERVE_FILE they own — but we can warn.
    # A FLOATING input (no ?ref=) never warns HERE — not because it cannot skew
    # (it does, via the rev flake.lock last locked, #1263), but because that
    # case is handled elsewhere: install.sh advances the lock host-side on
    # --force upgrades, and mkProjectShell's shell-entry guard warns until the
    # lock catches up. Only a pin that differs from the target warns here.
    if [[ "$FORCE" == "true" && ( "$MODE" == "direnv" || "$MODE" == "both" ) \
        && -f "$WORKSPACE_DIR/flake.nix" ]]; then
        # `|| true`: a floating input yields no grep match (exit 1), which would
        # abort under `set -o pipefail`; an empty pinned_ref is the intended
        # "unpinned, no warning" signal.
        # Anchor on `^[[:space:]]*<name>\.url` so we read the REAL input line
        # only: the standard-layout flake.nix ships a doc-comment EXAMPLE line
        # (`#   vigos.url = "github:vig-os/devkit?ref=<tag>";`) above it, and an
        # unanchored match picked that comment first, reporting the literal
        # `<tag>` and false-firing even on an aligned pin (#1110).
        # Name-agnostic and pin-form-agnostic (#1497): flake.nix is a
        # PRESERVE_FILE, so the input may be named anything, and a ref pins in
        # either form (?ref=X, or the /X path suffix the field case carried) —
        # the literal-`vigos`/`?ref=`-only match left exactly those consumers
        # with neither a bump nor a warning from any mechanism.
        # Byte-identical to the regex in ci.yml's `Check flake pin lockstep`
        # step (#1752) — keep them in sync; install.sh's flake-bump detector is
        # a different, broader one (it also matches a floating input).
        pinned_line="$(grep -E '^[[:space:]]*(inputs\.)?[A-Za-z0-9_-]+\.url[[:space:]]*=[[:space:]]*"github:vig-os/devkit[/?][^"]+"' \
            "$WORKSPACE_DIR/flake.nix" 2>/dev/null | head -n1 || true)"
        pinned_input=""
        pinned_ref=""
        if [[ -n "$pinned_line" ]]; then
            pinned_input="$(sed -E 's/^[[:space:]]*(inputs\.)?([A-Za-z0-9_-]+)\.url.*/\2/' <<<"$pinned_line")"
            pinned_ref="$(sed -E 's|.*"github:vig-os/devkit[/?](ref=)?([^"]+)".*|\2|' <<<"$pinned_line")"
        fi
        if [[ -n "$pinned_ref" && "$pinned_ref" != "$VIG_OS_VERSION" ]]; then
            echo "" >&2
            echo "WARNING: scaffold upgraded to ${VIG_OS_VERSION}, but the pinned ${pinned_input} flake input is still ${pinned_ref}." >&2
            echo "         The two must move together — they deliver coupled halves of the same" >&2
            echo "         change (e.g. #1053's JSONC banner + its check-json exclude). Update your" >&2
            echo "         flake.nix to '${pinned_input}.url = \"github:vig-os/devkit?ref=${VIG_OS_VERSION}\";' and run" >&2
            echo "         'nix flake update ${pinned_input}', else strict hooks may reject files this scaffold wrote." >&2
            echo "" >&2
        fi
    fi
fi

# Interactive origin resolution (the renovate.json owner/repo prompt) runs here,
# after the copy, to keep the prompt ordering consumers and the integration
# tests expect. Under --no-prompts this already resolved before the copy (#916),
# so this call is a no-op then (GITHUB_REPOSITORY is set, possibly from the
# .vig-os manifest fallback applied before the copy, #885).
if [[ "$NO_PROMPTS" != "true" ]]; then
    resolve_github_repository
fi

# Seed the per-language justfile.project and flake.nix on a first scaffold
# BEFORE the substitution pass below, so a seed's {{SHORT_NAME}} token is
# resolved like every other managed file (each seed replaces the freshly-copied
# template at the same path, so it is in the template-derived candidate set the
# pass walks). No-op without a variant for the detected languages and for an
# existing (preserved) file. The flake variant must also land before
# activate_flake_hooks_default below, which edits it. Refs #1027, #1496.
seed_language_variant justfile.d .justfile.project justfile.project "$JUSTFILE_PROJECT_PREEXISTED"
seed_language_variant flake.d .flake.nix flake.nix "$FLAKE_PREEXISTED"
seed_language_statics
notice_rust_pack_bypass

# Render the proprietary LICENSE before the same substitution pass (#1651): the
# file lands at a template-shipped path, so its {{ORG_NAME}} resolves exactly
# like every other managed file.
render_license

# Replace placeholders in files (scoped to the files devkit ships, #1693)
echo "Replacing placeholders in files..."

# {{SCAFFOLD_DATE}} (#2122): the UTC date of this run, for a seed that records
# when it was written (the harness now source's `updated`, ADR-harness §2). A
# seed is written only when absent, so the stamp is the date it was seeded; a
# consumer's edited copy no longer carries the token and is left as it is.
SCAFFOLD_DATE="$(date -u +%F)"

# Escape special characters in variables for sed (especially slashes in ORG_NAME, GITHUB_REPOSITORY)
SHORT_NAME_ESCAPED=$(printf '%s\n' "$SHORT_NAME" | sed 's/[&/\]/\\&/g')
ORG_NAME_ESCAPED=$(printf '%s\n' "$ORG_NAME" | sed 's/[&/\]/\\&/g')
GITHUB_REPOSITORY_ESCAPED=$(printf '%s\n' "$GITHUB_REPOSITORY" | sed 's/[&/\]/\\&/g')

# Candidate set for the pass (#1693): the template-shipped paths mapped into the
# workspace, the same way sweep_scaffold_writable maps its chmod set (shared
# idiom, different filters), plus the smoke overlay's when one was applied.
# Scoping the walk to the paths devkit ships is what keeps a file devkit does NOT
# ship out of reach; the whole-workspace `grep -r` this replaces reached the
# consumer's entire repo, `.venv`/`node_modules` included, and rewrote it. A
# consumer file sitting AT a shipped path is still substituted, exactly as the
# retired manifest path substituted it — scoping the walk is not a preservation
# mechanism, and PRESERVE_FILES is a copy-time concept, not a substitution one.
#
# Selection semantics, unchanged from the batched walk this replaces (#1687):
# regular files only, symlinked destinations skipped (the old `grep -rl` did not
# follow symlinks found inside the tree), anything under `.git/` skipped, and
# binaries matched (no -I). COPY_PRUNE_NAMES is pruned by NAME at any depth — the
# emitter does it for every template walk since #1700, off the same array the copy
# rsync derives its basename `--exclude` patterns from — so the walk cannot reach a
# destination the copy never wrote; the image's baked venv inside
# /root/assets/workspace (#735) is the case that matters in production. This
# function keeps only its own destination filter. Failures are swallowed as the old
# `2>/dev/null` + `|| true` did, so neither exit 1 (nothing matched) nor exit 2
# (unreadable file) trips `set -o pipefail`.
emit_substitution_candidates() {
    local dest
    while IFS= read -r -d '' dest; do
        if [[ -f "$dest" && ! -L "$dest" ]]; then
            printf '%s\0' "$dest"
        fi
    done < <(emit_template_candidates "$1" -type f)
}

{
    emit_substitution_candidates "$TEMPLATE_DIR"
    # Smoke overlays land outside the template tree; walk them the same way.
    if [[ "$SMOKE_TEST" == "true" && -n "${SMOKE_TEST_DIR:-}" && -d "$SMOKE_TEST_DIR" ]]; then
        emit_substitution_candidates "$SMOKE_TEST_DIR"
    fi
} |
    { xargs -0 -r grep -lZ \
        -e '{{SHORT_NAME}}' -e '{{ORG_NAME}}' -e '{{GITHUB_REPOSITORY}}' -e '{{SCAFFOLD_DATE}}' -- \
        2>/dev/null || true; } |
    xargs -0 -r sed -i "s/{{SHORT_NAME}}/${SHORT_NAME_ESCAPED}/g; s/{{ORG_NAME}}/${ORG_NAME_ESCAPED}/g; s/{{GITHUB_REPOSITORY}}/${GITHUB_REPOSITORY_ESCAPED}/g; s/{{SCAFFOLD_DATE}}/${SCAFFOLD_DATE}/g" --

# Host-runner hooks default (#1167): a FRESH direnv scaffold defaults to
# flake-generated pre-commit hooks. The direnv CI lane runs on the bare host
# runner (empty container image), where the shared flake hook set — resolved
# from the Nix store, including pymarkdown now that it is a flake system hook
# (#1170) — is more robust than the committed YAML's per-runner remote
# pre-commit repo hook env builds. Runs BEFORE render_gitignore so the generated config is
# ignored from the first scaffold. Gated on a fresh scaffold: never rewrite a
# consumer's own flake.nix nor delete a committed .pre-commit-config.yaml (both
# PRESERVE_FILES). bare mode is out of scope — it prunes flake.nix (no generator)
# and the consumer owns its own toolchain there.
FLAKE_HOOKS_DEFAULT=false
if [[ "$MODE" == "direnv" && "$FLAKE_PREEXISTED" == "false" \
    && "$PRECOMMIT_CONFIG_PREEXISTED" == "false" ]]; then
    activate_flake_hooks_default
    rm -f "$WORKSPACE_DIR/.pre-commit-config.yaml"
    FLAKE_HOOKS_DEFAULT=true
    echo "direnv mode: defaulting to flake-generated pre-commit hooks (#1167)"
fi

# Render the language-aware managed statics (#1024/#1025) from the freshly
# copied template, keyed on the languages detected before the copy. Runs on
# every (re)scaffold, so the correct .gitignore / codeql matrix is
# upgrade-persistent. These files carry no placeholders, so ordering after the
# substitution above is incidental.
migrate_root_gitignore
render_gitignore
render_codeql_matrix
# trunk workflow model (#1205): retarget the copied release workflows dev ->
# main. A no-op for the gitflow default, so a gitflow scaffold is unchanged.
render_workflow_model "$WORKFLOW_MODEL"
# Preserved hook-config reconciliation (#1654): fold a retired block that breaks,
# insert a hook an older tree never received. FIRST of the .pre-commit-config.yaml
# passes, so the knob renders below apply to whatever it writes exactly as they do
# to a template copy — and well before the #1652 scan at the end of the run, which
# must not report a block this pass just repaired.
reconcile_preserved_hooks apply
# Branch guard model (#1642): --workflow rendered from the resolved model in BOTH
# directions, unlike render_workflow_model's one-way retarget above, because
# .pre-commit-config.yaml is preserved and would otherwise keep the trunk shape
# after a switch back to gitflow. A no-op for an unchanged model.
render_branch_guard_model "$WORKFLOW_MODEL"
# sync-issues knobs (#1228): override the target branch + schedule cron on top of
# the workflow-model default. A no-op when both keys are unset. Skipped entirely
# when the sync-issues feature is disabled (#1284) — the file it seds no longer
# exists, so the render would be a silent no-op anyway; skip it explicitly.
if ! feature_active sync-issues; then
    echo "Skipping sync-issues render (feature disabled via DEVKIT_FEATURES_DISABLED, #1284)."
else
    render_sync_settings
fi
# Commit-App environment binding (#1710): bind the token-minting jobs to the
# deployment environment named by DEVKIT_COMMIT_APP_ENVIRONMENT. A no-op when the
# key is unset. Runs AFTER render_sync_settings, and must: mirror mode RENDERS a
# ninth token-minting job (promote-release.yml's reset-sync-mirror, #1424) that
# this render then binds like the rest. The two otherwise compose cleanly — the
# fold steps that render lands in release-core.yml sit inside the already-bound
# finalize job, and it never touches a job key this one anchors on.
render_commit_app_environment
# Refs exemption (#1282, #1633) + commit types (#1431): render the
# validate-commit-msg hook's --refs-optional-types / --types from
# DEVKIT_REFS_OPTIONAL_TYPES / DEVKIT_REFS_POLICY / DEVKIT_COMMIT_TYPES (each
# paired with its CI mapping in resolve-toolchain). No-ops when the keys are
# unset, so a default scaffold is unchanged. Both run after
# render_workflow_model (all three sed .pre-commit-config.yaml on distinct
# anchors) so the renders compose.
render_refs_policy
render_commit_types
# Branch types (#1432): the branch guard's --types arg (#1760) — a distinct
# line from the three renders above, so all compose. No-op for the default.
render_branch_types
# Issue-less branch form (#1767): the same hook's --issueless-types arg, from
# the resolved Refs-optional set — its own line, distinct from
# render_branch_types' and render_branch_guard_model's, so all compose.
render_issueless_branch_types
# Managed documentation (#1910): render resolved Refs exemptions and optional
# security practices after copying their canonical templates.
render_commit_standard
render_security_practices
# actionlint opt-out (#1660): a whole-block excision, not a value sed, so it runs
# LAST of the .pre-commit-config.yaml renders — the anchors above no longer need
# to exist once the block is gone, and any of them landing inside it is moot.
render_actionlint_optout
# release opt-out (#1656): the same whole-block excision on .devcontainer/
# justfile.gh. Runs AFTER render_workflow_model, whose trunk pass removes the
# `prepare-hotfix` recipe from inside this very block — either order is correct
# (both are idempotent), but dropping the superset last keeps that sed's
# anchors intact when the feature is enabled.
render_release_optout

upgrade_has_runner_variable() {
    local name="DEVKIT_UPGRADE_CI_RUNNER_${1^^}" value
    value="${!name-}"
    [[ "${DEVKIT_UPGRADE_CONTEXT:-}" == 1 && "$value" =~ ^[A-Za-z0-9][A-Za-z0-9._:/-]*$ ]]
}

# The upgrade's variables are authoritative only with its explicit CI context.
# No API lookup: an older default-branch workflow (or local install) knows none.
migrate_ci_runner_key() {
    local size entry legacy_action="Set CI_RUNNER_SMALL; " classes="small" missing="" commands="" visible="" availability="missing or invalid variables"
    local -a overrides=()
    # In a container-ish mode without the opt-in, resolve-toolchain ignores the
    # variables (#2045): the key is never inert there, and stripping it would
    # move every lane onto hosted runners.
    local gated=false
    if [[ ( "$MODE" == devcontainer || "$MODE" == both ) && "$MANIFEST_CI_CONTAINER_RUNNERS" != true ]]; then
        gated=true
    fi
    IFS=',' read -ra overrides <<< "$MANIFEST_CI_LANE_SIZES"
    for entry in "${overrides[@]}"; do
        size="${entry#*=}"
        size="${size//[[:space:]]/}"
        case " $classes " in
            *" $size "*) ;;
            *) classes+=" $size" ;;
        esac
    done
    for size in small large xlarge; do
        if upgrade_has_runner_variable "$size"; then
            visible+=" $size"
        fi
    done
    for size in $classes; do
        if [[ " $visible " != *" $size "* ]]; then
            missing+=" CI_RUNNER_${size^^}"
            commands+=" gh variable set CI_RUNNER_${size^^} --body <label>;"
        fi
    done
    if [[ -n "$MANIFEST_CI_RUNNER" ]]; then
        if [[ -z "$missing" && "$gated" == false ]]; then
            echo "ci-runner-migration: DEVKIT_CI_RUNNER removed from .vig-os; runners now come from variables for every required class; nothing to do."
        else
            write_manifest_value DEVKIT_CI_RUNNER "$MANIFEST_CI_RUNNER"
            if [[ -n "$missing" ]]; then
                if [[ "${DEVKIT_UPGRADE_CONTEXT:-}" != 1 ]]; then availability="variables unknown (no CI upgrade context); required variables"; fi
                echo "ci-runner-migration: DEVKIT_CI_RUNNER kept; $availability:$missing; set them at repository level on private GitHub Free repos.$commands Until N+2 the key keeps working; after that CI fails until the required variables are set. Then delete the key. See MIGRATION.md#seeded-hook-runner-migration."
            fi
            if [[ "$gated" == true ]]; then
                echo "ci-runner-migration: DEVKIT_CI_RUNNER kept; in DEVKIT_MODE=$MODE the CI_RUNNER_* variables place lanes only with DEVKIT_CI_CONTAINER_RUNNERS=true in .vig-os. Set it once those runners can run container jobs; the next upgrade then removes the key. See MIGRATION.md#container-mode-ci-runners."
            fi
        fi
    elif [[ "${DEVKIT_UPGRADE_CONTEXT:-}" == 1 ]]; then
        if [[ -n "${DEVKIT_UPGRADE_LEGACY_RESOLVE_RUNNER:-}" ]]; then
            if upgrade_has_runner_variable small; then legacy_action="CI_RUNNER_SMALL is configured; "; fi
            if [[ "$CI_RUNNER_HOOKS_RECONCILED" == true ]]; then
                echo "ci-runner-migration: ${legacy_action}delete the old variable DEVKIT_CI_RESOLVE_RUNNER; every seeded hook job is reconciled. See MIGRATION.md#seeded-hook-runner-migration."
            else
                echo "ci-runner-migration: ${legacy_action}review preserved jobs; keep DEVKIT_CI_RESOLVE_RUNNER only while jobs still rely on it. A deliberate custom runner does not rely on that variable. See MIGRATION.md#seeded-hook-runner-migration."
            fi
        elif [[ "${DEVKIT_UPGRADE_REPO_PRIVATE:-}" == true && -z "$visible" ]]; then
            echo "ci-runner-migration: CI runs hosted; organization variables do not reach private repos on GitHub Free. Set repository variables, or set them to ubuntu-26.04 to declare hosted on purpose. See MIGRATION.md#seeded-hook-runner-migration."
        fi
    fi
}

# Source: git log --all -p -- assets/workspace/.github/workflows/*release-extension.yml
# (all tags, including 1.18.0/1.19.0-rc1, and pre-S2 dev builds).
# S2's current SMALL expression is already reconciled, not another stock arm.
CI_RUNNER_HOOK_STOCK=(
    ubuntu-22.04 ubuntu-24.04 ubuntu-26.04
    "\${{ fromJSON(inputs.runner-json) }}"
    "\${{ vars.DEVKIT_CI_RESOLVE_RUNNER || 'ubuntu-26.04' }}"
)

report_hook_runner() {
    echo "ci-runner-migration: Seeded hook $1: $2 in $3; $4 See MIGRATION.md#seeded-hook-runner-migration."
    if [[ "$1" != reconciled ]]; then CI_RUNNER_HOOKS_RECONCILED=false; fi
}

finish_hook_runner_job() {
    if [[ -n "$HOOK_RUNNER_JOB" && -z "$HOOK_RUNNER_JOB_SEEN" ]]; then
        report_hook_runner drift "$HOOK_RUNNER_JOB" "$1" "no job runs-on could be classified; review this workflow manually."
    fi
}

# Track the jobs mapping without requiring a YAML runtime in a bare scaffold.
# Unknown layouts remain untouched and get an explicit finding, never a fold.
track_hook_runner_job() {
    local line="$1" path="$2" indent name
    if [[ "$line" =~ ^([[:space:]]*)jobs:[[:space:]]*(#.*)?$ ]]; then
        HOOK_RUNNER_JOBS_INDENT=${#BASH_REMATCH[1]}
        HOOK_RUNNER_JOB_INDENT=-1
    elif [[ "$line" =~ ^([[:space:]]*)[^[:space:]#] ]]; then
        indent=${#BASH_REMATCH[1]}
        if (( indent <= HOOK_RUNNER_JOBS_INDENT )); then
            finish_hook_runner_job "$path"
            HOOK_RUNNER_JOBS_INDENT=-1 HOOK_RUNNER_JOB=""
        elif (( HOOK_RUNNER_JOBS_INDENT >= 0 )) && [[ "$line" =~ ^[[:space:]]*([^:#]+):[[:space:]]*(#.*)?$ ]]; then
            name="${BASH_REMATCH[1]}"
            if (( HOOK_RUNNER_JOB_INDENT < 0 || indent == HOOK_RUNNER_JOB_INDENT )); then
                finish_hook_runner_job "$path"
                name="${name%"${name##*[![:space:]]}"}"
                name="${name#\"}" name="${name%\"}" name="${name#\'}" name="${name%\'}"
                HOOK_RUNNER_JOB="$name" HOOK_RUNNER_JOB_INDENT=$indent
                HOOK_RUNNER_PROPERTY_INDENT=-1 HOOK_RUNNER_JOB_SEEN=""
            fi
        fi
        if [[ -n "$HOOK_RUNNER_JOB" ]] && (( indent > HOOK_RUNNER_JOB_INDENT && HOOK_RUNNER_PROPERTY_INDENT < 0 )); then
            HOOK_RUNNER_PROPERTY_INDENT=$indent
        fi
    fi
}

# Return the replacement in HOOK_RUNNER_REPLACEMENT; status stays in this shell.
classify_hook_runner() {
    local value="$1" target="$2" job="$3" path="$4" stock small="${DEVKIT_UPGRADE_CI_RUNNER_SMALL:-}"
    HOOK_RUNNER_REPLACEMENT="$value"
    # YAML scalar quotes do not change the runner value.
    if [[ "$value" == \'*\' || "$value" == \"*\" ]]; then
        value="${value:1:${#value}-2}"
    fi
    [[ "$value" != "$target" ]] || return 0
    for stock in "${CI_RUNNER_HOOK_STOCK[@]}"; do
        if [[ "$value" == "$stock" ]]; then
            if upgrade_has_runner_variable small ||
                [[ "${DEVKIT_UPGRADE_CONTEXT:-}" == 1 && -z "${DEVKIT_UPGRADE_LEGACY_RESOLVE_RUNNER:-}" && -z "${small//[[:space:]]/}" ]]; then
                HOOK_RUNNER_REPLACEMENT="$target"
                report_hook_runner reconciled "$job" "$path" "stock runner replaced by the SMALL expression; review this workflow diff."
            else
                report_hook_runner pending "$job" "$path" "stock runner preserved; set CI_RUNNER_SMALL to a valid single label in the CI upgrade context and rerun the upgrade."
            fi
            return 0
        fi
    done
    report_hook_runner drift "$job" "$path" "custom runner preserved; review this workflow job and retain an intentional custom value."
}

reconcile_release_runner_file() {
    local path="$1" target="$2" line ending prefix value comment indent tmp changed="" count=0
    HOOK_RUNNER_JOBS_INDENT=-1 HOOK_RUNNER_JOB_INDENT=-1 HOOK_RUNNER_PROPERTY_INDENT=-1
    HOOK_RUNNER_JOB="" HOOK_RUNNER_JOB_SEEN=""
    tmp="$(mktemp)"
    while IFS= read -r line || [[ -n "$line" ]]; do
        ending=$'\n'
        if [[ "$line" == *$'\r' ]]; then line="${line%$'\r'}"; ending=$'\r\n'; fi
        track_hook_runner_job "$line" "$path"
        indent="${line%%[![:space:]]*}"
        if [[ -n "$HOOK_RUNNER_JOB" && ${#indent} -eq "$HOOK_RUNNER_PROPERTY_INDENT" && "$line" =~ ^[[:space:]]*uses:[[:space:]]*[^[:space:]] ]]; then
            HOOK_RUNNER_JOB_SEEN=1
        fi
        if [[ "$line" =~ ^([[:space:]]*runs-on:[[:space:]]*)(.*)$ ]]; then
            prefix="${BASH_REMATCH[1]}" value="${BASH_REMATCH[2]}" comment=""
            indent="${line%%[![:space:]]*}"
            count=$((count + 1))
            if [[ "$value" =~ ([[:space:]]+#.*)$ ]]; then
                comment="${BASH_REMATCH[1]}" value="${value%"${BASH_REMATCH[1]}"}"
            fi
            comment="${value##*[![:space:]]}$comment" value="${value%"${value##*[![:space:]]}"}"
            if [[ -n "$HOOK_RUNNER_JOB" && ${#indent} -eq "$HOOK_RUNNER_PROPERTY_INDENT" ]]; then
                HOOK_RUNNER_JOB_SEEN=1
                classify_hook_runner "$value" "$target" "$HOOK_RUNNER_JOB" "$path"
                if [[ "$value" != "$HOOK_RUNNER_REPLACEMENT" ]]; then
                    line="$prefix$HOOK_RUNNER_REPLACEMENT$comment" changed=1
                fi
            else
                report_hook_runner drift "${HOOK_RUNNER_JOB:-unclassified job}" "$path" "runs-on outside a recognised job mapping; review this workflow manually."
            fi
        fi
        printf '%s%s' "$line" "$ending" >> "$tmp"
    done < "$WORKSPACE_DIR/$path"
    finish_hook_runner_job "$path"
    if (( count == 0 )) && [[ -z "$HOOK_RUNNER_JOB" ]]; then report_hook_runner drift "unclassified job" "$path" "no runs-on lines found; review this workflow manually."; fi
    if [[ -n "$changed" ]]; then
        if [[ -n "$(tail -c1 "$WORKSPACE_DIR/$path")" ]]; then truncate -s -1 "$tmp"; fi
        cat "$tmp" > "$WORKSPACE_DIR/$path"
    fi
    rm -f "$tmp"
}

reconcile_release_runner_hooks() {
    local hook path target
    CI_RUNNER_HOOKS_RECONCILED=true
    for hook in prepare-release-extension release-extension publish-release-extension; do
        path=".github/workflows/$hook.yml"
        [[ -e "$WORKSPACE_DIR/$path" || -L "$WORKSPACE_DIR/$path" ]] || continue
        if [[ ! -f "$WORKSPACE_DIR/$path" || -L "$WORKSPACE_DIR/$path" ]]; then
            report_hook_runner drift "unclassified job" "$path" "not a regular owned file; review this workflow manually."
            continue
        fi
        target="$(grep -m1 '^    runs-on:' "$TEMPLATE_DIR/$path")"
        reconcile_release_runner_file "$path" "${target#*runs-on: }"
    done
}
reconcile_release_runner_hooks

# Persist the resolved manifest (#885). The scaffolded .vig-os is a managed
# file (template-overwritten on upgrade), so the resolved delivery mode and
# identity are written back on every (re)scaffold — the next upgrade then
# needs no mode/identity flags at all. A consumer's DEVKIT_MODULES
# declaration (#884, read before the template overwrite) is restored too, as
# are the DEVKIT_TAG_PREFIX / DEVKIT_FLOATING_TAGS release tag-scheme keys
# (#1116, read before the overwrite), the DEVKIT_CI_RUNNER runner override
# (#1173) and the DEVKIT_DEV_PROFILE_PATH dev-shell gcroot path (#1601) — the
# template ships them empty, so without a write-back an upgrade would silently
# reset a consumer's tag scheme, self-hosted runner selection or gcroot path.
if [[ -f "$VIG_OS_MANIFEST" ]]; then
    echo "Persisting resolved manifest values in .vig-os..."
    write_manifest_value DEVKIT_MODE "$MODE"
    write_manifest_value DEVKIT_PROJECT "$SHORT_NAME"
    write_manifest_value DEVKIT_ORG "$ORG_NAME"
    write_manifest_value DEVKIT_REPO "$GITHUB_REPOSITORY"
    if [[ -n "$MANIFEST_TYPST_FONT_PATHS" ]]; then
        write_manifest_value DEVKIT_TYPST_FONT_PATHS "\"$MANIFEST_TYPST_FONT_PATHS\""
    fi
    if [[ -n "$MANIFEST_GLOSSARY" ]]; then
        write_manifest_value DEVKIT_GLOSSARY "\"$MANIFEST_GLOSSARY\""
    fi
    if [[ -n "$MANIFEST_GLOSSARY_SOURCES" ]]; then
        write_manifest_value DEVKIT_GLOSSARY_SOURCES "\"$MANIFEST_GLOSSARY_SOURCES\""
    fi
    if [[ -n "$MANIFEST_TYPST_SKIP" ]]; then
        write_manifest_value DEVKIT_TYPST_SKIP "\"$MANIFEST_TYPST_SKIP\""
    fi
    if [[ -n "$MANIFEST_MODULES" ]]; then
        write_manifest_value DEVKIT_MODULES "\"$MANIFEST_MODULES\""
    fi
    # Bare in the template (DEVKIT_TAG_PREFIX= / DEVKIT_FLOATING_TAGS=), so
    # written back bare — matching the template's unquoted form.
    if [[ -n "$MANIFEST_TAG_PREFIX" ]]; then
        write_manifest_value DEVKIT_TAG_PREFIX "$MANIFEST_TAG_PREFIX"
    fi
    if [[ -n "$MANIFEST_FLOATING_TAGS" ]]; then
        write_manifest_value DEVKIT_FLOATING_TAGS "$MANIFEST_FLOATING_TAGS"
    fi
    # Candidate pre-release format (#1746): same bare tag-scheme shape — read
    # before the template overwrite, written back so an upgrade never silently
    # resets a repo's alpha/beta series onto the rc{N} default.
    if [[ -n "$MANIFEST_RELEASE_REQUIRED_APPROVALS" ]]; then
        write_manifest_value DEVKIT_RELEASE_REQUIRED_APPROVALS "$MANIFEST_RELEASE_REQUIRED_APPROVALS"
    fi
    if [[ -n "$MANIFEST_PRERELEASE_FORMAT" ]]; then
        write_manifest_value DEVKIT_PRERELEASE_FORMAT "$MANIFEST_PRERELEASE_FORMAT"
    fi
    # Legacy key migration (#1929): preserve its runner selection unless the
    # CI upgrade context proves every required class already overrides it.
    migrate_ci_runner_key
    # Project lane sizes (#1927) survive the managed template overwrite.
    if [[ -n "$MANIFEST_CI_LANE_SIZES" ]]; then
        write_manifest_value DEVKIT_CI_LANE_SIZES "$MANIFEST_CI_LANE_SIZES"
    fi
    # Container-mode runner opt-in (#2045): bare in the template, so an
    # explicit value is written back — losing `true` on upgrade would move a
    # container repo's lanes back onto hosted runners.
    if [[ -n "$MANIFEST_CI_CONTAINER_RUNNERS" ]]; then
        write_manifest_value DEVKIT_CI_CONTAINER_RUNNERS "$MANIFEST_CI_CONTAINER_RUNNERS"
    fi
    # Dev-shell gcroot path (#1601): same shape as the runner override above —
    # bare in the template, and a runner-host fact the consumer set once. Losing
    # it on upgrade silently re-roots the dev-shell in RUNNER_TEMP, where an
    # ephemeral self-hosted runner's next job cannot find it.
    if [[ -n "$MANIFEST_DEV_PROFILE_PATH" ]]; then
        write_manifest_value DEVKIT_DEV_PROFILE_PATH "$MANIFEST_DEV_PROFILE_PATH"
    fi
    # Workflow model (#1205): the template ships DEVKIT_WORKFLOW= (empty =
    # gitflow default), so only a trunk consumer needs a written-back value — a
    # gitflow repo's .vig-os stays byte-identical (no new non-empty line), the
    # same conditional-writeback shape as DEVKIT_TAG_PREFIX above.
    if [[ "$WORKFLOW_MODEL" == "trunk" ]]; then
        write_manifest_value DEVKIT_WORKFLOW "$WORKFLOW_MODEL"
    fi
    # sync-issues knobs (#1228): bare in the template (DEVKIT_SYNC_TARGET= /
    # DEVKIT_SYNC_SCHEDULE=), so a consumer's mirror branch + cron override are
    # written back — else an upgrade silently resets the sync job onto the
    # workflow-model default branch and the daily cron.
    if [[ -n "$MANIFEST_SYNC_TARGET" ]]; then
        write_manifest_value DEVKIT_SYNC_TARGET "$MANIFEST_SYNC_TARGET"
    fi
    if [[ -n "$MANIFEST_SYNC_SCHEDULE" ]]; then
        write_manifest_value DEVKIT_SYNC_SCHEDULE "$MANIFEST_SYNC_SCHEDULE"
    fi
    # Commit-App environment binding (#1710): bare in the template
    # (DEVKIT_COMMIT_APP_ENVIRONMENT=), so a consumer's environment name is
    # written back — else an upgrade would silently UNBIND the token-minting jobs
    # and hand the release train back an org/repo-secret mint. Clearing the key
    # removes the binding on the next `--force`.
    if [[ -n "$MANIFEST_COMMIT_APP_ENVIRONMENT" ]]; then
        write_manifest_value DEVKIT_COMMIT_APP_ENVIRONMENT "$MANIFEST_COMMIT_APP_ENVIRONMENT"
    fi
    # Feature opt-outs (#1284): bare in the template (DEVKIT_FEATURES_DISABLED=),
    # so a consumer's disabled-feature list is read before the overwrite and
    # written back — else an upgrade silently re-ships the pruned features. The
    # raw value round-trips (like DEVKIT_TAG_PREFIX); clearing it re-enables.
    if [[ -n "$MANIFEST_FEATURES_DISABLED" ]]; then
        write_manifest_value DEVKIT_FEATURES_DISABLED "$MANIFEST_FEATURES_DISABLED"
    fi
    # Feature opt-ins (#2122): DEVKIT_FEATURES_ENABLED round-trips the same way,
    # else an upgrade silently drops an enabled default-off group. Together with
    # DEVKIT_FEATURES_DISABLED and the registry defaults it records the
    # effective feature set, which the next upgrade reads back as the set that
    # was active at this pin (ADR-harness §6).
    if [[ -n "$MANIFEST_FEATURES_ENABLED" ]]; then
        write_manifest_value DEVKIT_FEATURES_ENABLED "$MANIFEST_FEATURES_ENABLED"
    fi
    # License selection (#1651): bare in the template (DEVKIT_LICENSE=), so a
    # consumer's `none`/`proprietary` choice is written back — else an upgrade
    # silently resets it to apache-2.0 and re-adds the Apache notice to a private
    # repo. Round-trips like DEVKIT_FEATURES_DISABLED; clearing it restores the
    # default.
    if [[ -n "$MANIFEST_LICENSE" ]]; then
        write_manifest_value DEVKIT_LICENSE "$MANIFEST_LICENSE"
    fi
    # Refs policy (#1282): bare in the template (DEVKIT_REFS_POLICY=), so a
    # consumer's non-default policy is written back — else an upgrade silently
    # resets the commit-msg/commit-range Refs enforcement to chore-optional.
    if [[ -n "$MANIFEST_REFS_POLICY" ]]; then
        write_manifest_value DEVKIT_REFS_POLICY "$MANIFEST_REFS_POLICY"
    fi
    # Commit types (#1431): bare in the template (DEVKIT_COMMIT_TYPES=), so a
    # consumer's replacement list is written back — else an upgrade silently
    # resets the approved commit types to the stock 11. The raw value
    # round-trips (like DEVKIT_FEATURES_DISABLED).
    if [[ -n "$MANIFEST_COMMIT_TYPES" ]]; then
        write_manifest_value DEVKIT_COMMIT_TYPES "$MANIFEST_COMMIT_TYPES"
    fi
    # Refs-optional types (#1633): bare in the template
    # (DEVKIT_REFS_OPTIONAL_TYPES=), so a consumer's named exempt set is written
    # back — else an upgrade silently resets the exemption to `chore` and the
    # repo's deliberately issue-less commit type starts failing commit-checks.
    # The raw value round-trips (like DEVKIT_COMMIT_TYPES).
    if [[ -n "$MANIFEST_REFS_OPTIONAL_TYPES" ]]; then
        write_manifest_value DEVKIT_REFS_OPTIONAL_TYPES "$MANIFEST_REFS_OPTIONAL_TYPES"
    fi
    # Branch types (#1432): bare in the template (DEVKIT_BRANCH_TYPES=), so a
    # consumer's replacement set is written back — else an upgrade silently
    # resets the branch guard (and the CI branch-name gate) to the stock set.
    if [[ -n "$MANIFEST_BRANCH_TYPES" ]]; then
        write_manifest_value DEVKIT_BRANCH_TYPES "$MANIFEST_BRANCH_TYPES"
    fi
    # devkit-upgrade knobs (#1296): bare in the template (DEVKIT_AUTO_UPGRADE= /
    # DEVKIT_UPGRADE_EXCLUDE=), so a consumer's opt-out / exclusion list is read
    # before the overwrite and written back — else an upgrade silently re-enables
    # auto-upgrade and drops the exclusions. Round-trips like DEVKIT_FEATURES_DISABLED.
    if [[ -n "$MANIFEST_AUTO_UPGRADE" ]]; then
        write_manifest_value DEVKIT_AUTO_UPGRADE "$MANIFEST_AUTO_UPGRADE"
    fi
    if [[ -n "$MANIFEST_UPGRADE_EXCLUDE" ]]; then
        write_manifest_value DEVKIT_UPGRADE_EXCLUDE "$MANIFEST_UPGRADE_EXCLUDE"
    fi
    # Scaffold-drift gate (#1295): bare in the template (DEVKIT_DRIFT_CHECK=), so a
    # consumer's explicit false (opt-out) is written back — else an upgrade
    # silently re-enables the drift gate the consumer disabled.
    if [[ -n "$MANIFEST_DRIFT_CHECK" ]]; then
        write_manifest_value DEVKIT_DRIFT_CHECK "$MANIFEST_DRIFT_CHECK"
    fi
    # Pinned devkit flake-input advance (#1752): bare in the template
    # (DEVKIT_FLAKE_PIN_ADVANCE=), so a consumer's opt-in is written back — else
    # the upgrade that should advance the pin would first erase the knob.
    if [[ -n "$MANIFEST_FLAKE_PIN_ADVANCE" ]]; then
        write_manifest_value DEVKIT_FLAKE_PIN_ADVANCE "$MANIFEST_FLAKE_PIN_ADVANCE"
    fi
    # Declared languages (#1478): bare in the template (DEVKIT_LANGUAGES=), so
    # the declaration is written back — else an upgrade would erase it and the
    # CI gate would go silent exactly when it is needed. Unlike the other
    # round-tripped keys this one is not merely preserved: it is the union of
    # the previous declaration and this run's detection, so a first scaffold
    # SEEDS it and a later one GROWS it. A language-neutral repo has an empty
    # union and keeps the bare template line.
    if [[ ${#DECLARED_LANGUAGES[@]} -gt 0 ]]; then
        write_manifest_value DEVKIT_LANGUAGES "$(IFS=','; echo "${DECLARED_LANGUAGES[*]}")"
    fi
fi

# The late write-back above completed: .vig-os and .gitignore hold this run's
# resolved values again, so a later failure must NOT roll them back (#1480).
disarm_torn_window_guard

# Every copy, render and prune above has run: record what this run manages.
write_managed_list

# Restore executable permissions on shell scripts and hooks (must be after sed -i).
# Scope the +x to the scaffold-delivered script set only: key the sweep on the
# template's .sh files, not a blanket `find "$WORKSPACE_DIR"`. A consumer's own
# sourced-only .sh libraries are not template paths, so a blanket sweep wrongly
# flipped their mode (644 → 755) on every --force re-scaffold (#1195).
echo "Setting executable permissions on shell scripts and hooks..."
while IFS= read -r -d '' script_dest; do
    [[ -f "$script_dest" ]] && chmod +x "$script_dest"
done < <(emit_template_candidates "$TEMPLATE_DIR" -type f -name "*.sh")
find "$WORKSPACE_DIR/.githooks" -type f -exec chmod +x {} \; 2>/dev/null || true

# The root justfile is managed (rsync overwrites it on upgrade), so the
# scaffold import block must be present at this point; without it every
# layered recipe is unreachable, however complete justfile.project is
# (#877, observed in the field). Warn loudly — this indicates a broken
# scaffold or external interference.
if [[ -f "$WORKSPACE_DIR/justfile" ]] \
    && ! grep -qF "import? 'justfile.project'" "$WORKSPACE_DIR/justfile"; then
    echo "Warning: root justfile lacks the scaffold import block (import? 'justfile.project')." >&2
    echo "         Restore the imports from the template or layered recipes stay unreachable (see MIGRATION.md)." >&2
fi

# Repair a preserved pre-0.4.0 justfile.project (#877): the shipped ci.yml
# calls `just sync` / `just precommit` / `just test`, so an upgrade must
# deliver the CI-contract recipes. Append (from the template) only those that
# do not resolve anywhere in the import graph — customized consumer recipes
# always win, and re-running the upgrade is a no-op.
if [[ "$JUSTFILE_PROJECT_PREEXISTED" == "true" && -f "$WORKSPACE_DIR/justfile.project" ]]; then
    if ! command -v just > /dev/null 2>&1; then
        echo "Warning: 'just' not found on PATH; skipping base-recipe repair (#877)." >&2
        MISSING_RECIPES=()
    # If the import graph does not parse (e.g. a syntax error in the preserved
    # justfile.project), `just --show` fails for EVERY recipe — probing would
    # misread all of them as missing and append duplicates on each run.
    elif ! (cd "$WORKSPACE_DIR" && just --list > /dev/null 2>&1); then
        echo "Warning: justfile graph does not parse; skipping base-recipe repair (#877)." >&2
        echo "         Fix the syntax error (run 'just --list' to see it) and re-run init-workspace." >&2
        MISSING_RECIPES=()
    else
        MISSING_RECIPES=()
        for recipe in "${CI_CONTRACT_RECIPES[@]}"; do
            if ! (cd "$WORKSPACE_DIR" && just --show "$recipe" > /dev/null 2>&1); then
                MISSING_RECIPES+=("$recipe")
            fi
        done
    fi
    if [[ ${#MISSING_RECIPES[@]} -gt 0 ]]; then
        echo "Preserved justfile.project lacks base recipe(s): ${MISSING_RECIPES[*]}"
        echo "Appending them from the template (review the marked block, fold into your own recipes as needed)..."
        {
            echo ""
            echo "# ==============================================================================="
            echo "# BASE RECIPES appended by init-workspace on upgrade (vig-os/devcontainer#877)."
            echo "# Since 0.4.0 these live in justfile.project (preserved on upgrade); the shipped"
            echo "# ci.yml requires sync/precommit/test. Review, keep, or fold into your own."
            echo "# ==============================================================================="
            for recipe in "${MISSING_RECIPES[@]}"; do
                recipe_block="$(extract_template_recipe "$recipe")"
                if [[ -z "$recipe_block" ]]; then
                    echo "Warning: recipe '$recipe' not found in the template justfile.project; skipping it (#877)." >&2
                    continue
                fi
                echo ""
                printf '%s\n' "$recipe_block"
            done
        } >> "$WORKSPACE_DIR/justfile.project"
    fi
fi

# A preserved .pre-commit-config.yaml is the consumer's (#878) — never
# overwritten, so their global/per-hook `exclude:` patterns survive. The cost
# is that template hook-stack evolution (runner migrations, new hooks, compat
# fixes) no longer arrives automatically: print the divergence from the
# template so consumers can fold in what they need deliberately, and gate the
# preserved file through `prek validate-config` — a config the runner cannot
# load breaks every commit in the new image. Both are warnings, never fatal.
if [[ "$PRECOMMIT_CONFIG_PREEXISTED" == "true" ]] \
    && print_preserved_template_diff ".pre-commit-config.yaml"; then
    if command -v prek > /dev/null 2>&1; then
        if ! (cd "$WORKSPACE_DIR" && prek validate-config .pre-commit-config.yaml > /dev/null 2>&1); then
            echo "Warning: preserved .pre-commit-config.yaml does not validate under prek (#878)." >&2
            echo "         Every commit will fail until it parses — run 'prek validate-config .pre-commit-config.yaml' and fix it." >&2
        fi
    fi
fi

# The same preservation that keeps the consumer's config also keeps a block the
# template retired BECAUSE it breaks (#1652). The #878 diff above shows the
# whole divergence; this scan names the hunk that matters, with file:line and a
# remedy, and emits the machine line devkit-upgrade.yml carries into the
# adoption PR. Non-fatal, like every guard in this section.
scan_known_bad_preserved

# A preserved .typos.toml is the consumer's (#913) — never overwritten, so
# their spell-check exceptions survive; the cost is that template exception
# evolution no longer arrives automatically. Print the divergence so consumers
# can fold in what they need deliberately. Non-fatal, like the #878 guard.
if [[ "$TYPOS_CONFIG_PREEXISTED" == "true" ]]; then
    print_preserved_template_diff ".typos.toml" || true
fi

# Preserved lint configs are the consumer's (#1099) — never overwritten, so
# their yamllint/pymarkdown rule exceptions survive; the cost is that template
# rule evolution no longer arrives automatically. Print the divergence so
# consumers can fold in what they need deliberately. Non-fatal, like the #913 guard.
if [[ "$YAMLLINT_CONFIG_PREEXISTED" == "true" ]]; then
    print_preserved_template_diff ".yamllint" || true
fi
if [[ "$PYMARKDOWN_CONFIG_PREEXISTED" == "true" ]]; then
    print_preserved_template_diff ".pymarkdown" || true
fi
if [[ "$PYMARKDOWN_DOC_PREEXISTED" == "true" ]]; then
    print_preserved_template_diff ".pymarkdown.config.md" || true
fi

# The retired `pre-commit` binary (#778) exits 127 at first use: a preserved
# justfile.project recipe, a consumer-owned .githooks script, or a hook entry
# in the preserved .pre-commit-config.yaml that still invokes it breaks even
# after a clean re-scaffold — the image ships prek plus a one-cycle compat
# shim (removed in 0.5). Scan the post-scaffold state of those surfaces for
# invocation-shaped references and warn with file:line (#881). Non-fatal,
# like the #877/#878 guards. The pattern only matches `pre-commit` framed as
# a command word (start/whitespace/shell punctuation on both sides), so the
# config FILENAME (leading `.`), pre-commit-hooks repo URLs (leading `/`),
# pre-commit.com links (trailing `.`), and `prek` never trip it; comment
# lines, bare YAML stage-name list items (`- pre-commit`), and YAML `name:`
# step descriptions (a workflow's "Run pre-commit hooks" step name, #916) are
# filtered. Preserved consumer CI workflows are scanned too (#916): a workflow
# that still runs the retired binary breaks the same way as a justfile recipe.
PRECOMMIT_REF_PATTERN='(^|[[:space:]("'"'"';&|=`])pre-commit([[:space:])"'"'"';&|]|$)'
PRECOMMIT_SCAN_TARGETS=()
for scan_file in "$WORKSPACE_DIR/justfile.project" "$WORKSPACE_DIR/.pre-commit-config.yaml"; do
    [[ -f "$scan_file" ]] && PRECOMMIT_SCAN_TARGETS+=("$scan_file")
done
while IFS= read -r scan_file; do
    PRECOMMIT_SCAN_TARGETS+=("$scan_file")
done < <({ find "$WORKSPACE_DIR/.githooks" -type f 2>/dev/null
          find "$WORKSPACE_DIR/.github/workflows" -maxdepth 1 -type f \
              \( -name '*.yml' -o -name '*.yaml' \) 2>/dev/null; } | sort)
PRECOMMIT_REF_HITS=""
if [[ ${#PRECOMMIT_SCAN_TARGETS[@]} -gt 0 ]]; then
    PRECOMMIT_REF_HITS="$(grep -nHE "$PRECOMMIT_REF_PATTERN" "${PRECOMMIT_SCAN_TARGETS[@]}" 2>/dev/null \
        | grep -vE '^[^:]*:[0-9]+:[[:space:]]*#' \
        | grep -vE '^[^:]*:[0-9]+:[[:space:]]*-[[:space:]]+pre-commit[[:space:]]*$' \
        | grep -vE '^[^:]*:[0-9]+:[[:space:]]*(-[[:space:]]+)?name:' || true)"
fi
if [[ -n "$PRECOMMIT_REF_HITS" ]]; then
    echo "Warning: the retired 'pre-commit' binary is still invoked by preserved file(s) (#881):" >&2
    printf '%s\n' "$PRECOMMIT_REF_HITS" | sed "s|^$WORKSPACE_DIR/|         |" >&2
    echo "         The image ships 'prek' (drop-in for run-style invocations); a temporary" >&2
    echo "         pre-commit->prek shim keeps these working through 0.4.x only — it is" >&2
    echo "         removed in 0.5. Rename the invocations to 'prek' (see MIGRATION.md," >&2
    echo "         'Upgrading an existing 0.3.x consumer')." >&2
fi

# Sync dependencies: resolves uv.lock for the new project name and installs the
# project. Two mode-aware behaviors (#1118):
#   * direnv/bare: skip entirely — the consumer's host nix/direnv shell owns
#     dependency install; a container-side `just sync` (e.g. `npm ci`) would
#     write wrong-platform, wrong-owner artifacts into the bind-mounted workspace.
#   * devcontainer/both: run it, but non-fatally — the scaffold is already
#     complete, so a sync failure warns and continues rather than aborting init
#     with a misleading "Failed to initialize workspace".
# Also non-fatal (#859): a preserved old-generation justfile.project may not
# define `sync` yet — warn and let the consumer sync after migrating recipes.
if [[ "$MODE" == "direnv" || "$MODE" == "bare" ]]; then
    echo "Skipping dependency sync for $MODE mode; your nix/direnv shell installs" \
         "dependencies (a container-side 'just sync' would write wrong-platform" \
         "node_modules into the bind mount)."
else
    echo "Syncing dependencies..."
    cd "$WORKSPACE_DIR"
    if just --show sync > /dev/null 2>&1; then
        just sync || echo "Warning: dependency sync failed; the scaffold itself is complete — run 'just sync' manually." >&2
    else
        echo "Warning: no 'sync' recipe found (preserved pre-0.4.0 justfile.project?)." >&2
        echo "         Run 'uv sync' manually after migrating your recipes (see MIGRATION.md)." >&2
    fi
fi

echo "Workspace initialized successfully!"
echo ""
echo "You can now start developing in your workspace."
