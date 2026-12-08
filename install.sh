#!/usr/bin/env bash
# vigOS devcontainer quick install script
#
# Usage:
#   curl -sSfL https://raw.githubusercontent.com/vig-os/devkit/main/install.sh | bash
#   curl -sSfL https://raw.githubusercontent.com/vig-os/devkit/main/install.sh | bash -s -- [OPTIONS] [PATH]
#
# Options:
#   --force           Overwrite existing files (for upgrades)
#   --version VER     Use specific version (default: the .vig-os DEVKIT_VERSION
#                     pin, else the latest release)
#   --docker          Force docker (default: auto-detect, prefers podman)
#   --podman          Force podman
#   --name NAME       Override project name (SHORT_NAME)
#   --org ORG         Override organization name (default: vigOS)
#   --repo OWNER/REPO GitHub repo for Renovate preset (default: detect from origin or OWNER/REPO)
#   --mode MODE       Delivery mode: devcontainer | direnv | both | bare (default: .vig-os manifest, prompt, or both)
#   --workflow MODEL  Workflow model: gitflow | trunk (default: .vig-os manifest, or gitflow)
#   --smoke-test      Deploy smoke-test-specific assets
#   --preview         Print the add/overwrite/preserve/delete file report for an
#                     upgrade and exit without changing anything
#   --prune-devcontainer  In direnv/bare mode, remove a pre-existing .devcontainer/
#                     (container->direnv/bare migration cleanup; default keeps it)
#   --skip-preflight  Bypass the upgrade preflight guard (branch + clean-tree checks)
#   --allow-untracked Let the upgrade run with untracked files present (tracked
#                     changes still refuse); by default untracked paths must be
#                     covered by the upgraded .gitignore (e.g. target/)
#   --skip-pull       Use the already-present local image for --version (skip the
#                     registry pull); e.g. a locally built :dev tag
#   --dry-run         Show an offline plan (container or direnv host scaffold);
#                     defer remote checks, release resolution and runtime probes
#   -h, --help        Show this help message
#
# Examples:
#   curl -sSfL https://raw.githubusercontent.com/vig-os/devkit/main/install.sh | bash
#   curl -sSfL ... | bash -s -- ~/Projects/my-project
#   curl -sSfL ... | bash -s -- --version 0.2.1 --force ./my-project
#   curl -sSfL ... | bash -s -- --org MyOrg ./my-project

set -euo pipefail

# Migration environment contract (ADR §6): the only additional names forwarded
# into either isolated scaffold environment. Values remain data, never commands.
UPGRADE_ENV_NAMES=(
    DEVKIT_UPGRADE_CI_RUNNER_SMALL
    DEVKIT_UPGRADE_CI_RUNNER_LARGE
    DEVKIT_UPGRADE_CI_RUNNER_XLARGE
    DEVKIT_UPGRADE_LEGACY_RESOLVE_RUNNER
    DEVKIT_UPGRADE_REPO_PRIVATE
    DEVKIT_UPGRADE_CONTEXT
)
UPGRADE_ENV=()
UPGRADE_CONTAINER_ENV=()
for upgrade_name in "${UPGRADE_ENV_NAMES[@]}"; do
    UPGRADE_ENV+=("$upgrade_name=${!upgrade_name-}")
    UPGRADE_CONTAINER_ENV+=(-e "$upgrade_name=${!upgrade_name-}")
done

# Configuration
REGISTRY="ghcr.io/vig-os/devcontainer"
VERSION="latest"
VERSION_EXPLICIT=false
RUNTIME=""
FORCE=""
DRY_RUN=false
SKIP_PULL=false
PROJECT_PATH=""
PROJECT_NAME=""
# Resolved after arg parsing: --org > .vig-os DEVKIT_ORG > "vigOS" (#885)
ORG_NAME=""
GITHUB_REPO_OVERRIDE=""
MODE=""
WORKFLOW_MODEL=""
SMOKE_TEST=""
PREVIEW=""
PRUNE_DEVCONTAINER=""
SKIP_PREFLIGHT=false
ALLOW_UNTRACKED=false
# Untracked paths (one per line) forwarded to init-workspace.sh, which checks
# them against the upgraded .gitignore (#1826). Set by run_preflight_guard.
PREFLIGHT_UNTRACKED=""

# Colors (disabled if not a tty)
if [ -t 1 ]; then
    RED='\033[0;31m'
    GREEN='\033[0;32m'
    YELLOW='\033[1;33m'
    BLUE='\033[0;34m'
    NC='\033[0m'
else
    RED='' GREEN='' YELLOW='' BLUE='' NC=''
fi

err() { echo -e "${RED}error${NC}: $1" >&2; }
info() { echo -e "${BLUE}info${NC}: $1"; }
warn() { echo -e "${YELLOW}warn${NC}: $1"; }
success() { echo -e "${GREEN}success${NC}: $1"; }

usage() {
    cat <<'EOF'
vigOS Devcontainer Install Script

USAGE:
    curl -sSfL https://raw.githubusercontent.com/vig-os/devkit/main/install.sh | bash
    curl -sSfL ... | bash -s -- [OPTIONS] [PATH]

OPTIONS:
    --force           Overwrite existing files (for upgrades)
    --version VER     Use specific version (default: the .vig-os DEVKIT_VERSION
                      pin, else the latest release)
    --docker          Force docker runtime
    --podman          Force podman runtime
    --name NAME       Override project name (SHORT_NAME, used for module name)
    --org ORG         Override organization name (default: vigOS)
    --repo OWNER/REPO GitHub repository for Renovate (default: git origin or OWNER/REPO)
    --mode MODE       Delivery mode: devcontainer | direnv | both | bare
                      (default: DEVKIT_MODE from the target's .vig-os manifest,
                      else prompt interactively / "both" non-interactively)
    --workflow MODEL  Workflow model: gitflow | trunk
                      (default: DEVKIT_WORKFLOW from the target's .vig-os
                      manifest, else the gitflow default)
    --smoke-test      Deploy smoke-test-specific assets
    --preview         Preview an upgrade: print the add/overwrite/preserve/delete
                      file report and exit without changing any files. Use this
                      to see the resolved release and check runtime health
                      (container modes only).
    --prune-devcontainer
                      In direnv/bare mode, also remove a pre-existing
                      .devcontainer/ (a container->direnv/bare migration cleanup).
                      The default is non-destructive and keeps it (#738).
    --skip-preflight  Bypass the upgrade preflight guard (--force refuses on
                      main/dev/release/*/detached HEAD and on a dirty tree)
    --allow-untracked Let --force run with untracked files present. Tracked
                      changes still refuse. Without it, untracked paths pass
                      only when the upgraded .gitignore will ignore them (build
                      output such as target/ or node_modules/ whose ignore rule
                      arrives with the upgrade)
    --skip-pull       Use the already-present local image for --version (skip the
                      registry pull); e.g. a locally built :dev tag
    --dry-run         Show the container command (or direnv host scaffold)
                      without network or runtime probes. Unlike --preview,
                      no file report is computed. Remote
                      branch checks and latest release resolution are deferred;
                      use --version for an exact direnv release plan. Runtime
                      selection uses PATH only (docker preferred), or explicit flags.
    -h, --help        Show this help

EXAMPLES:
    # Initialize current directory with latest version
    curl -sSfL https://raw.githubusercontent.com/vig-os/devkit/main/install.sh | bash

    # Initialize specific directory
    curl -sSfL ... | bash -s -- ~/Projects/my-new-project

    # Upgrade existing project
    curl -sSfL ... | bash -s -- --force ./my-project

    # Use specific version
    curl -sSfL ... | bash -s -- --version 0.2.1 ./my-project

    # Override project name
    curl -sSfL ... | bash -s -- --name my_custom_name ./my-project

    # Use custom organization name
    curl -sSfL ... | bash -s -- --org MyOrg ./my-project

    # Scaffold only the Nix/direnv stub (no .devcontainer/)
    curl -sSfL ... | bash -s -- --mode direnv ./my-project
EOF
}

detect_os() {
    case "$(uname -s)" in
        Darwin*)  echo "macos" ;;
        Linux*)
            if [ -f /etc/os-release ]; then
                # shellcheck source=/dev/null
                . /etc/os-release
                case "$ID" in
                    ubuntu|debian|pop|linuxmint) echo "debian" ;;
                    fedora|rhel|centos|rocky|almalinux) echo "fedora" ;;
                    arch|manjaro|endeavouros) echo "arch" ;;
                    opensuse*|sles) echo "suse" ;;
                    *) echo "linux" ;;
                esac
            else
                echo "linux"
            fi
            ;;
        MINGW*|MSYS*|CYGWIN*) echo "windows" ;;
        *) echo "unknown" ;;
    esac
}

detect_runtime() {
    if [ -n "$RUNTIME" ]; then
        echo "$RUNTIME"
        return
    fi

    # Prefer a docker whose daemon responds, then podman (#1305). With both on
    # PATH (GitHub ubuntu-latest runners), the preinstalled podman can pair
    # with a stale system crun that rejects podman >= 5's OCI configs
    # ("crun: unknown version specified") — the #1299 runner regression on the
    # consumer side, where devkit's own setup-env crun pin does not apply.
    # The daemon probe keeps a both-present host with a dead docker daemon on
    # podman; podman-only hosts are unchanged. --docker/--podman still win.
    if command -v docker &> /dev/null \
        && { [ "$DRY_RUN" = true ] || docker info &> /dev/null; }; then
        echo "docker"
    elif command -v podman &> /dev/null; then
        echo "podman"
    elif command -v docker &> /dev/null; then
        echo "docker"
    else
        echo ""
    fi
}

show_install_instructions() {
    local os="$1"

    echo ""
    echo "Please install podman (recommended) or docker:"
    echo ""

    case "$os" in
        macos)
            echo "  ${BLUE}macOS (Homebrew):${NC}"
            echo "    brew install podman"
            echo "    podman machine init"
            echo "    podman machine start"
            echo ""
            echo "  ${BLUE}macOS (Docker Desktop):${NC}"
            echo "    Download from: https://docker.com/products/docker-desktop"
            ;;
        debian)
            echo "  ${BLUE}Ubuntu/Debian:${NC}"
            echo "    sudo apt update"
            echo "    sudo apt install -y podman"
            echo ""
            echo "  ${BLUE}Or Docker:${NC}"
            echo "    curl -fsSL https://get.docker.com | sh"
            echo "    sudo usermod -aG docker \$USER"
            echo "    # Log out and back in for group changes"
            ;;
        fedora)
            echo "  ${BLUE}Fedora/RHEL/CentOS:${NC}"
            echo "    sudo dnf install -y podman"
            echo ""
            echo "  ${BLUE}Or Docker:${NC}"
            echo "    sudo dnf install -y docker-ce docker-ce-cli containerd.io"
            echo "    sudo systemctl enable --now docker"
            echo "    sudo usermod -aG docker \$USER"
            ;;
        arch)
            echo "  ${BLUE}Arch Linux:${NC}"
            echo "    sudo pacman -S podman"
            echo ""
            echo "  ${BLUE}Or Docker:${NC}"
            echo "    sudo pacman -S docker"
            echo "    sudo systemctl enable --now docker"
            echo "    sudo usermod -aG docker \$USER"
            ;;
        suse)
            echo "  ${BLUE}openSUSE/SLES:${NC}"
            echo "    sudo zypper install podman"
            echo ""
            echo "  ${BLUE}Or Docker:${NC}"
            echo "    sudo zypper install docker"
            echo "    sudo systemctl enable --now docker"
            ;;
        windows)
            echo "  ${BLUE}Windows:${NC}"
            echo "    1. Install WSL2: wsl --install"
            echo "    2. Install Docker Desktop: https://docker.com/products/docker-desktop"
            echo "       (Enable WSL2 backend in settings)"
            echo ""
            echo "  ${BLUE}Or Podman Desktop:${NC}"
            echo "    Download from: https://podman-desktop.io"
            ;;
        *)
            echo "  ${BLUE}Generic Linux:${NC}"
            echo "    # Check your distribution's package manager for 'podman' or 'docker'"
            echo ""
            echo "  ${BLUE}Docker (universal):${NC}"
            echo "    curl -fsSL https://get.docker.com | sh"
            echo "    sudo usermod -aG docker \$USER"
            ;;
    esac

    echo ""
    echo "After installation, run this script again."
    echo ""
}

# Sanitize project name: replace hyphens and spaces with underscore; lowercase; remove other special chars
sanitize_name() {
    local sanitized
    sanitized=$(echo "$1" | tr '[:upper:]' '[:lower:]' | sed 's/[ -]/_/g' | sed 's/[^a-z0-9_]/_/g')
    # Ensure generated package names start/end with alphanumeric characters.
    sanitized=$(echo "$sanitized" | sed 's/__*/_/g' | sed 's/^[^a-z0-9]*//; s/[^a-z0-9]*$//')
    echo "${sanitized:-project}"
}

# Sanitize for security only: remove shell metacharacters but preserve capitalization
sanitize_for_security() {
    echo "$1" | sed 's/[^a-zA-Z0-9._\/-]/_/g'
}

# Parse github.com remote URL to owner/repo (stdout), or return 1 if unsupported
# Same rules as assets/parse-github-remote-lib.sh (for GITHUB_REPOSITORY / renovate.json).
parse_github_remote() {
    local url="$1"
    local owner repo
    [[ -z "$url" ]] && return 1
    if [[ "$url" =~ https?://github\.com/([^/]+)/([^/.]+)(\.git)?/?$ ]]; then
        owner="${BASH_REMATCH[1]}"
        repo="${BASH_REMATCH[2]}"
        [[ "$owner/$repo" =~ ^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$ ]] || return 1
        echo "$owner/$repo"
        return 0
    fi
    if [[ "$url" =~ ^git@github\.com:([^/]+)/([^/.]+)(\.git)?$ ]]; then
        owner="${BASH_REMATCH[1]}"
        repo="${BASH_REMATCH[2]}"
        [[ "$owner/$repo" =~ ^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$ ]] || return 1
        echo "$owner/$repo"
        return 0
    fi
    if [[ "$url" =~ ^ssh://git@github\.com/([^/]+)/([^/.]+)(\.git)?$ ]]; then
        owner="${BASH_REMATCH[1]}"
        repo="${BASH_REMATCH[2]}"
        [[ "$owner/$repo" =~ ^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$ ]] || return 1
        echo "$owner/$repo"
        return 0
    fi
    return 1
}

# Run copy-host-user-conf.sh from the deployed project (non-fatal)
run_user_conf() {
    local project_path="$1"
    local script="$project_path/.devcontainer/scripts/copy-host-user-conf.sh"

    if [ ! -f "$script" ]; then
        warn "User configuration script not found at $script"
        echo "  Ensure the workspace has been initialized first."
        return 1
    fi

    info "Running user configuration setup (git, ssh, gh)..."
    if bash "$script"; then
        success "User configuration complete"
    else
        warn "User configuration had issues (see warnings above)"
        echo "  You can re-run this step later with:"
        echo "    cd $project_path && bash .devcontainer/scripts/copy-host-user-conf.sh"
        echo "  Or use: bash install.sh --user-conf $project_path"
    fi
}

# ── Upgrade preflight guard (#886) ────────────────────────────────────────────
# An upgrade (`--force`) rewrites and deletes files across the consumer tree,
# so it must land on a dedicated working branch with a clean tree, where it
# stays a single reviewable, revertible diff. The guard runs host-side because
# only the host reliably sees git state: the container mounts $PROJECT_PATH
# alone, so in a git worktree (where .git is a file pointing at an unmounted
# gitdir) git is unusable inside the container.

# Read a yes/no confirmation for the preflight guard.
# Returns 0 on yes, 1 on no or when no interactive input is available.
# stdin is used when it is a terminal or a redirected pipe/file; in the
# curl | bash form the script itself occupies stdin, so the prompt goes to
# /dev/tty and the reply never consumes script text.
preflight_confirm() {
    local prompt="$1" reply="" invoked
    invoked="$(basename -- "${0#-}")"
    if [ -t 0 ]; then
        read -rp "$prompt" reply
    elif [ "$invoked" = "bash" ] || [ "$invoked" = "sh" ]; then
        if [ -e /dev/tty ]; then
            read -rp "$prompt" reply </dev/tty || return 1
        else
            return 1
        fi
    else
        read -rp "$prompt" reply || return 1
    fi
    [[ "$reply" =~ ^[Yy]$ ]]
}

# Gate the --force (upgrade) path on git state. Refuses (exit != 0) on a dirty
# tree, on a detached HEAD, and on protected branches (main, dev, release/*
# by prefix) — on the latter, with a clean tree, it offers to create and
# switch to chore/devkit-upgrade-<version> and proceed there. A non-git
# directory gets a loud warning plus an explicit confirmation. Every refusal
# prints the --skip-preflight bypass. Under --dry-run nothing is mutated (the
# branch offer only reports what it would do).
run_preflight_guard() {
    local path="$1"
    local skip_hint="Re-run with --skip-preflight to bypass the upgrade preflight guard."
    local branch upgrade_branch dirty tracked untracked

    if ! command -v git >/dev/null 2>&1 \
        || ! git -C "$path" rev-parse --git-dir >/dev/null 2>&1; then
        warn "preflight: $path is not a git repository (or git is unavailable)."
        warn "There is no VCS safety net here: a bad upgrade cannot be reviewed or reverted."
        if preflight_confirm "Continue the upgrade anyway? (y/N): "; then
            return 0
        fi
        err "preflight: upgrade refused (no git repository, not confirmed)."
        echo "  Put the project under version control first, or:"
        echo "  $skip_hint"
        exit 1
    fi

    # Tracked changes always refuse. Untracked paths are judged by what the
    # upgrade itself will ignore (#1826): a Rust repo's target/ is untracked
    # only because the fragment that ignores it arrives with this upgrade, and
    # only the image knows the fragments and the detected languages — so the
    # paths are forwarded to init-workspace.sh, which refuses any the upgraded
    # .gitignore will not cover, before it writes a file.
    dirty="$(git -C "$path" status --porcelain 2>/dev/null || true)"
    tracked="$(printf '%s\n' "$dirty" | grep -v '^??' | grep -v '^$' || true)"
    if [ -n "$tracked" ]; then
        err "preflight: refusing to upgrade on a dirty tree."
        echo "  An upgrade must be the only change in its diff — commit or stash this first:"
        printf '%s\n' "$dirty" | head -10 | sed 's/^/    /'
        echo "  $skip_hint"
        exit 1
    fi
    # --no-empty-directory: git status never counted an empty dir, so neither
    # does this. core.quotePath=false: a non-ASCII name must reach the
    # container verbatim, or its C-quoted form matches no ignore pattern.
    untracked="$(git -c core.quotePath=false -C "$path" ls-files --others \
        --exclude-standard --directory --no-empty-directory 2>/dev/null || true)"
    if [ -n "$untracked" ]; then
        if [ "$ALLOW_UNTRACKED" = true ]; then
            warn "preflight: --allow-untracked: leaving these untracked paths out of the check:"
            printf '%s\n' "$untracked" | head -10 | sed 's/^/    /'
        else
            info "preflight: untracked paths found; the scaffold checks them against the upgraded .gitignore (#1826):"
            printf '%s\n' "$untracked" | head -10 | sed 's/^/    /'
            PREFLIGHT_UNTRACKED="$untracked"
        fi
    fi

    upgrade_branch="chore/devkit-upgrade-$VERSION"
    if ! branch="$(git -C "$path" symbolic-ref --quiet --short HEAD)"; then
        err "preflight: refusing to upgrade on a detached HEAD."
        echo "  Check out a working branch first, e.g.:"
        echo "    git -C \"$path\" switch -c $upgrade_branch"
        echo "  $skip_hint"
        exit 1
    fi

    case "$branch" in
        main|dev|release/*)
            warn "preflight: '$branch' is a protected branch — upgrades need a dedicated branch."
            if preflight_confirm "Create and switch to '$upgrade_branch' now? (y/N): "; then
                if [ "$DRY_RUN" = true ]; then
                    info "dry-run: would create and switch to '$upgrade_branch'"
                elif git -C "$path" checkout -b "$upgrade_branch"; then
                    info "Switched to new branch '$upgrade_branch'"
                else
                    err "preflight: could not create branch '$upgrade_branch'."
                    exit 1
                fi
            else
                err "preflight: refusing to upgrade on protected branch '$branch'."
                echo "  Create a dedicated branch and re-run:"
                echo "    git -C \"$path\" checkout -b $upgrade_branch"
                echo "  $skip_hint"
                exit 1
            fi
            ;;
    esac
}

# Refuse to scaffold when the default branch is not `main` (#1283). The
# scaffolded branch-name hook, ci.yml's TRUNK sed and its workflow triggers all
# assume `main`; on a legacy `master` repo the scaffold would succeed silently
# and then every commit would hit a confusing branch-name hook error. This fails
# loudly BEFORE anything is written, with the rename recipe. Unlike
# run_preflight_guard (#886, --force only) it ALSO runs on fresh installs —
# first-time adoption on a legacy master repo is the core case. Resolution order:
# origin/HEAD, then a best-effort `gh api` default_branch (GitHub origin only,
# offline-safe), then the local current branch when there is no origin. A
# non-main default is accepted when a `main` branch already exists (local or
# origin) — the gitflow case of scaffolding from a topic/dev branch of a
# conforming repo. Non-git dirs are left to run_preflight_guard's warn+confirm
# path. Under --preview it only warns; the caller skips it for --smoke-test and
# --skip-preflight.
check_default_branch() {
    local path="$1"
    local skip_hint="Re-run with --skip-preflight to bypass this check."
    local default_branch="" url repo

    # Non-git (or git unavailable): owned by run_preflight_guard's non-git path.
    if ! command -v git >/dev/null 2>&1 \
        || ! git -C "$path" rev-parse --git-dir >/dev/null 2>&1; then
        return 0
    fi

    if default_branch="$(git -C "$path" symbolic-ref --quiet refs/remotes/origin/HEAD 2>/dev/null)"; then
        default_branch="${default_branch#refs/remotes/origin/}"
    else
        default_branch=""
    fi

    if [ -z "$default_branch" ]; then
        url="$(git -C "$path" remote get-url origin 2>/dev/null || true)"
        if [ -n "$url" ]; then
            # Origin exists but origin/HEAD is unset: ask GitHub, best-effort.
            # Must never hang or fail the preflight because gh failed/offline.
            if [ "$DRY_RUN" = false ] && command -v gh >/dev/null 2>&1 && repo="$(parse_github_remote "$url" 2>/dev/null)"; then
                if command -v timeout >/dev/null 2>&1; then
                    default_branch="$(timeout 5 gh api "repos/$repo" --jq .default_branch 2>/dev/null || true)"
                else
                    default_branch="$(gh api "repos/$repo" --jq .default_branch 2>/dev/null || true)"
                fi
            fi
        else
            # Local-only repo (no origin): fall back to the current branch.
            default_branch="$(git -C "$path" symbolic-ref --quiet --short HEAD 2>/dev/null || true)"
        fi
    fi

    # Unresolvable (e.g. detached HEAD with no origin, gh offline): defer to
    # run_preflight_guard rather than guess.
    [ -n "$default_branch" ] || return 0
    [ "$default_branch" = main ] && return 0

    # A non-main default is fine when `main` already exists (local or origin).
    if git -C "$path" rev-parse --verify --quiet main >/dev/null 2>&1 \
        || git -C "$path" rev-parse --verify --quiet refs/remotes/origin/main >/dev/null 2>&1; then
        return 0
    fi

    if [ -n "$PREVIEW" ]; then
        warn "preflight: default branch is '$default_branch', not 'main' — a real scaffold would refuse."
        warn "  Rename it first: git branch -m $default_branch main && git push -u origin main"
        warn "  then: gh repo edit --default-branch main (see docs/MIGRATION.md)."
        return 0
    fi

    err "preflight: refusing to scaffold — the default branch is '$default_branch', not 'main'."
    echo "  vigOS scaffolding assumes 'main': the branch-name hook, ci.yml and its"
    echo "  workflow triggers key off it, so every commit here would be blocked."
    echo "  Rename the default branch to 'main' first:"
    echo "    git branch -m $default_branch main && git push -u origin main"
    echo "    gh repo edit --default-branch main"
    echo "  Then re-run. See docs/MIGRATION.md (Legacy default branches)."
    echo "  $skip_hint"
    exit 1
}

# Parse arguments
while [ $# -gt 0 ]; do
    case "$1" in
        --force)
            FORCE="--force"
            shift
            ;;
        --version)
            VERSION="$2"
            VERSION_EXPLICIT=true
            shift 2
            ;;
        --docker)
            RUNTIME="docker"
            shift
            ;;
        --podman)
            RUNTIME="podman"
            shift
            ;;
        --name)
            PROJECT_NAME="$2"
            shift 2
            ;;
        --org)
            ORG_NAME="$2"
            shift 2
            ;;
        --repo)
            GITHUB_REPO_OVERRIDE="$2"
            shift 2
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
        --dry-run)
            DRY_RUN=true
            shift
            ;;
        --smoke-test)
            SMOKE_TEST="--smoke-test"
            shift
            ;;
        --preview)
            PREVIEW="--preview"
            shift
            ;;
        --prune-devcontainer)
            PRUNE_DEVCONTAINER="--prune-devcontainer"
            shift
            ;;
        --skip-preflight)
            SKIP_PREFLIGHT=true
            shift
            ;;
        --allow-untracked)
            ALLOW_UNTRACKED=true
            shift
            ;;
        --skip-pull)
            SKIP_PULL=true
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        -*)
            err "Unknown option: $1"
            usage
            exit 1
            ;;
        *)
            PROJECT_PATH="$1"
            shift
            ;;
    esac
done

# Validate delivery mode (empty = .vig-os manifest, else init-workspace.sh prompt/default)
case "$MODE" in
    ""|devcontainer|direnv|both|bare) ;;
    *)
        err "Invalid --mode: $MODE (expected: devcontainer | direnv | both | bare)"
        usage
        exit 1
        ;;
esac

# Validate the workflow model (empty = .vig-os manifest, else gitflow default; #1205)
case "$WORKFLOW_MODEL" in
    ""|gitflow|trunk) ;;
    *)
        err "Invalid --workflow: $WORKFLOW_MODEL (expected: gitflow | trunk)"
        usage
        exit 1
        ;;
esac

# Validate and set project path
PROJECT_PATH="${PROJECT_PATH:-.}"
if [ ! -d "$PROJECT_PATH" ]; then
    err "Directory does not exist: $PROJECT_PATH"
    exit 1
fi
PROJECT_PATH="$(cd "$PROJECT_PATH" && pwd)"

# ── .vig-os project manifest (#885) ───────────────────────────────────────────
# The target's .vig-os persists the delivery mode and identity, so upgrades
# need no mode/identity flags. Precedence per key: explicit flag > .vig-os >
# detection/default. Same tolerant line-based parsing as every other consumer.

# Print the value of manifest key $2 in file $1; return 1 when absent.
read_manifest_value() {
    local file="$1" key="$2" line value
    [ -f "$file" ] || return 1
    while IFS= read -r line || [ -n "${line:-}" ]; do
        [ -z "${line//[[:space:]]/}" ] && continue
        [[ "$line" =~ ^[[:space:]]*# ]] && continue
        case "$line" in
            "$key"=*)
                value="${line#*=}"
                value="${value#"${value%%[![:space:]]*}"}"
                value="${value%"${value##*[![:space:]]}"}"
                case "$value" in
                    \"*\") value="${value#\"}"; value="${value%\"}" ;;
                    \'*\') value="${value#\'}"; value="${value%\'}" ;;
                esac
                [ -n "$value" ] || return 1
                echo "$value"
                return 0
                ;;
        esac
    done < "$file"
    return 1
}

MANIFEST_MODE="$(read_manifest_value "$PROJECT_PATH/.vig-os" DEVKIT_MODE || true)"
MANIFEST_PROJECT="$(read_manifest_value "$PROJECT_PATH/.vig-os" DEVKIT_PROJECT || true)"
MANIFEST_ORG="$(read_manifest_value "$PROJECT_PATH/.vig-os" DEVKIT_ORG || true)"
MANIFEST_REPO="$(read_manifest_value "$PROJECT_PATH/.vig-os" DEVKIT_REPO || true)"
# The OWNER/REPO placeholder (persisted when no origin was resolvable) must
# not mask a now-detectable git origin.
[ "$MANIFEST_REPO" = "OWNER/REPO" ] && MANIFEST_REPO=""

case "$MANIFEST_MODE" in
    ""|devcontainer|direnv|both|bare) ;;
    *)
        err "Invalid DEVKIT_MODE in $PROJECT_PATH/.vig-os: $MANIFEST_MODE"
        exit 1
        ;;
esac

# Mode switching is destructive and never happens implicitly (#885): an
# explicit --mode contradicting the persisted DEVKIT_MODE refuses. --preview
# (report-only) stays available to inspect the would-be switch first.
if [ -n "$MODE" ] && [ -n "$MANIFEST_MODE" ] && [ "$MODE" != "$MANIFEST_MODE" ] \
    && [ -z "$PREVIEW" ] && [ -z "$SMOKE_TEST" ]; then
    err "requested --mode $MODE contradicts the persisted DEVKIT_MODE=$MANIFEST_MODE in $PROJECT_PATH/.vig-os"
    echo "  Mode switching reshapes the workspace and must be deliberate:"
    echo "  1. Inspect the would-be change first:  install.sh --preview --mode $MODE $PROJECT_PATH"
    echo "  2. Keep the persisted mode by omitting --mode, or"
    echo "  3. Switch deliberately: set DEVKIT_MODE=$MODE in .vig-os on a dedicated,"
    echo "     clean upgrade branch (the preflight guard flow) and re-run."
    exit 1
fi

if [ -z "$MODE" ] && [ -n "$MANIFEST_MODE" ] && [ -z "$SMOKE_TEST" ]; then
    MODE="$MANIFEST_MODE"
    info "Delivery mode from .vig-os manifest: $MODE"
fi

# Workflow model (#1205): resolve --workflow > persisted DEVKIT_WORKFLOW >
# gitflow default, mirroring how MODE is handled above. init-workspace.sh is the
# single source of truth for the render; install.sh only forwards/guards.
MANIFEST_WORKFLOW="$(read_manifest_value "$PROJECT_PATH/.vig-os" DEVKIT_WORKFLOW || true)"

case "$MANIFEST_WORKFLOW" in
    ""|gitflow|trunk) ;;
    *)
        err "Invalid DEVKIT_WORKFLOW in $PROJECT_PATH/.vig-os: $MANIFEST_WORKFLOW"
        exit 1
        ;;
esac

# Switching the workflow model reshapes the release topology and never happens
# implicitly (#1205): an explicit --workflow contradicting the persisted
# DEVKIT_WORKFLOW refuses. --preview (report-only) inspects the switch first.
if [ -n "$WORKFLOW_MODEL" ] && [ -n "$MANIFEST_WORKFLOW" ] && [ "$WORKFLOW_MODEL" != "$MANIFEST_WORKFLOW" ] \
    && [ -z "$PREVIEW" ] && [ -z "$SMOKE_TEST" ]; then
    err "requested --workflow $WORKFLOW_MODEL contradicts the persisted DEVKIT_WORKFLOW=$MANIFEST_WORKFLOW in $PROJECT_PATH/.vig-os"
    echo "  Switching the workflow model reshapes the release topology and must be deliberate:"
    echo "  1. Inspect the would-be change first:  install.sh --preview --workflow $WORKFLOW_MODEL $PROJECT_PATH"
    echo "  2. Keep the persisted model by omitting --workflow, or"
    echo "  3. Switch deliberately: set DEVKIT_WORKFLOW=$WORKFLOW_MODEL in .vig-os on a dedicated,"
    echo "     clean upgrade branch and re-run."
    exit 1
fi

if [ -z "$WORKFLOW_MODEL" ] && [ -n "$MANIFEST_WORKFLOW" ] && [ -z "$SMOKE_TEST" ]; then
    WORKFLOW_MODEL="$MANIFEST_WORKFLOW"
    info "Workflow model from .vig-os manifest: $WORKFLOW_MODEL"
fi

# Derive project name: --name > persisted DEVKIT_PROJECT > folder name (#885)
if [ -z "$PROJECT_NAME" ] && [ -n "$MANIFEST_PROJECT" ]; then
    PROJECT_NAME="$MANIFEST_PROJECT"
    info "Project name from .vig-os manifest: $PROJECT_NAME"
fi
if [ -z "$PROJECT_NAME" ]; then
    PROJECT_NAME="$(basename "$PROJECT_PATH")"
fi
PROJECT_NAME=$(sanitize_name "$PROJECT_NAME")

# Organization: --org > persisted DEVKIT_ORG > default (#885)
if [ -z "$ORG_NAME" ] && [ -n "$MANIFEST_ORG" ]; then
    ORG_NAME="$MANIFEST_ORG"
    info "Organization name from .vig-os manifest: $ORG_NAME"
fi
ORG_NAME="${ORG_NAME:-vigOS}"
# Sanitize ORG_NAME for security (remove shell metacharacters) but preserve capitalization
ORG_NAME=$(sanitize_for_security "$ORG_NAME")

# GITHUB_REPOSITORY for init-workspace --no-prompts (Renovate extends in
# renovate.json): --repo > persisted DEVKIT_REPO > git origin > OWNER/REPO
GITHUB_REPOSITORY="$GITHUB_REPO_OVERRIDE"
if [ -z "$GITHUB_REPOSITORY" ] && [ -n "$MANIFEST_REPO" ]; then
    GITHUB_REPOSITORY="$MANIFEST_REPO"
    info "GitHub repository from .vig-os manifest: $GITHUB_REPOSITORY"
fi
GITHUB_REPOSITORY=$(sanitize_for_security "$GITHUB_REPOSITORY")
if [ -z "$GITHUB_REPOSITORY" ] && [ -d "$PROJECT_PATH/.git" ]; then
    url=$(git -C "$PROJECT_PATH" remote get-url origin 2>/dev/null || true)
    if [ -n "$url" ]; then
        if repo=$(parse_github_remote "$url"); then
            GITHUB_REPOSITORY=$(sanitize_for_security "$repo")
        fi
    fi
fi
if [ -z "$GITHUB_REPOSITORY" ]; then
    GITHUB_REPOSITORY="OWNER/REPO"
fi

# The release every mode scaffolds (#1871, #2139): an explicit --version wins,
# even "latest"; otherwise an existing .vig-os pin, so an upgrade re-applies the
# repo's own release and never crosses to a newer major unasked (GHCR :latest
# moves to the newest final of any major). Without either, VERSION stays
# "latest". A pin is held to the release-tag charset, since it reaches an image
# ref, a flake ref and a sed replacement. Runs before the preflight guards, so
# the upgrade branch they suggest is named after the pinned release.
major_of() {
    local version="${1#v}"
    version="${version%%.*}"
    if [[ "$version" =~ ^[0-9]+$ ]]; then
        echo "$version"
    fi
}
announce_override() {
    local pinned="$1" from to
    if [ "$VERSION" = "latest" ]; then
        warn "--version latest overrides the .vig-os pin $pinned and may cross to a newer major"
        return 0
    fi
    from="$(major_of "$pinned")"
    to="$(major_of "$VERSION")"
    if [ -n "$from" ] && [ -n "$to" ] && [ "$from" != "$to" ]; then
        warn "--version $VERSION is crossing major $from → $to (.vig-os pins $pinned); read the release notes and MIGRATION.md first"
    fi
}
apply_manifest_pin() {
    local pinned
    pinned="$(read_manifest_value "$PROJECT_PATH/.vig-os" DEVKIT_VERSION || true)"
    if [ -z "$pinned" ] || [ "$pinned" = "latest" ]; then
        return 0
    fi
    if ! [[ "$pinned" =~ ^[0-9A-Za-z._-]+$ ]]; then
        if [ "$VERSION_EXPLICIT" = true ]; then
            return 0
        fi
        err "Invalid DEVKIT_VERSION '$pinned' in $PROJECT_PATH/.vig-os (expected a release tag: [0-9A-Za-z._-]+)"
        echo "  Fix the pin, or pass an exact release: --version <tag>"
        exit 1
    fi
    if [ "$VERSION_EXPLICIT" = true ]; then
        announce_override "$pinned"
        return 0
    fi
    VERSION="$pinned"
    info "Devkit version from .vig-os manifest: $VERSION"
}
apply_manifest_pin

# Default-branch preflight (#1283): a non-`main` default branch (legacy master)
# would let the scaffold succeed silently, then block every commit via the
# branch-name hook. Runs on fresh installs too (first-time adoption is the core
# case); --smoke-test and --skip-preflight skip it, --preview only warns.
if [ -z "$SMOKE_TEST" ] && [ "$SKIP_PREFLIGHT" = false ]; then
    check_default_branch "$PROJECT_PATH"
fi

# Preflight-gate --force upgrades (#886). Exemptions:
# - --smoke-test: the downstream release gate runs `install.sh --version <tag>
#   --smoke-test --force --docker .` headless on a CI checkout;
# - --preview: report-only, exits before mutating anything (#885 mode switches
#   point users at it first, so it must work from any branch/tree state);
# - fresh installs (no --force): the "workspace not empty" refusal in
#   init-workspace.sh already covers accidental re-runs.
if [ -n "$FORCE" ] && [ -z "$SMOKE_TEST" ] && [ -z "$PREVIEW" ] \
    && [ "$SKIP_PREFLIGHT" = false ]; then
    run_preflight_guard "$PROJECT_PATH"
fi

# The host scaffold needs a concrete release (#1871): with no pin and no
# --version, or an explicit --version latest, the newest X.Y.Z release tag on
# the devkit remote. The result reaches a
# flake ref and a sed replacement, so it is held to the release-tag charset.
# Dry runs resolve no remote tag; that resolution is deferred.
resolve_host_version() {
    local tag="$VERSION"
    if [ "$tag" = "latest" ]; then
        if [ "$DRY_RUN" = true ]; then
            info "Latest release resolution deferred until execution; pass --version for an exact plan"
        else
            tag="$(git ls-remote --tags --refs https://github.com/vig-os/devkit 2>/dev/null \
                | sed -n 's|.*refs/tags/||p' | grep -E '^[0-9]+\.[0-9]+\.[0-9]+$' \
                | sort -t. -k1,1n -k2,2n -k3,3n | tail -n1 || true)"
            if [ -z "$tag" ]; then
                err "Could not resolve the latest devkit release (git ls-remote github.com/vig-os/devkit failed or listed no X.Y.Z tag)"
                echo "  Pass an exact release: --version <tag>"
                exit 1
            fi
            info "Latest devkit release: $tag"
        fi
    fi
    if ! [[ "$tag" =~ ^[0-9A-Za-z._-]+$ ]]; then
        err "Invalid devkit version '$tag' (expected a release tag: [0-9A-Za-z._-]+)"
        exit 1
    fi
    VERSION="$tag"
}

# Container-free scaffold (#1871). Fetch the devkit flake source at $VERSION via
# nix (read-only store path), copy its assets/ writable into a scratch dir, replay
# the image's bake steps (flake.nix `bootstrap`: stamp the pin into the template
# .vig-os, record the built tag in VERSION), and run init-workspace.sh on the
# host against $PROJECT_PATH. `bash <script>`, not the shebang: it is /bin/bash,
# absent on NixOS and bash 3.2 on macOS. Same approach as ci.yml's drift check
# (#1861); keep the two in step.
host_scaffold() {
    local tag="$VERSION" src scratch tool rc=0
    for tool in nix jq rsync; do
        if ! command -v "$tool" >/dev/null 2>&1; then
            err "direnv mode needs '$tool' on PATH to scaffold without a container"
            return 1
        fi
    done
    scratch="$(mktemp -d "${TMPDIR:-/tmp}/devkit-scaffold.XXXXXX")" || return 1
    info "Fetching devkit $tag via nix..."
    if ! src="$(nix --extra-experimental-features "nix-command flakes" \
        flake prefetch --json "github:vig-os/devkit/$tag" | jq -er .storePath)"; then
        err "Could not fetch github:vig-os/devkit/$tag via nix"
        rm -rf "$scratch"
        return 1
    fi
    if ! { cp -R "$src/assets" "$scratch/assets" \
        && chmod -R u+w "$scratch/assets" \
        && sed "s/[{][{]IMAGE_TAG[}][}]/$tag/g" "$scratch/assets/workspace/.vig-os" \
            >"$scratch/vig-os.stamped" \
        && mv "$scratch/vig-os.stamped" "$scratch/assets/workspace/.vig-os" \
        && printf '%s\n' "$tag" >"$scratch/assets/VERSION"; }; then
        err "Could not prepare the devkit assets from the flake source"
        rm -rf "$scratch"
        return 1
    fi
    # A pin older than #1826 ignores DEVKIT_PREFLIGHT_UNTRACKED: refuse as the
    # image path does rather than lose the untracked-path guard.
    if [ -n "$PREFLIGHT_UNTRACKED" ] \
        && ! grep -q DEVKIT_PREFLIGHT_UNTRACKED "$scratch/assets/init-workspace.sh"; then
        err "preflight: refusing to upgrade on a dirty tree."
        echo "  devkit $tag predates the untracked-path check (#1826), so these untracked"
        echo "  paths cannot be matched against the upgraded .gitignore:"
        printf '%s\n' "$PREFLIGHT_UNTRACKED" | head -10 | sed 's/^/    /'
        echo "  Commit, remove or ignore them, or re-run with --allow-untracked or --skip-preflight."
        rm -rf "$scratch"
        return 1
    fi
    # Run inside the pinned release's own dev-shell (GNU sed, bash >= 4, ...):
    # init-workspace.sh needs them, and a macOS host (BSD sed, bash 3.2) would
    # otherwise fail half-way after writing files, which the container never did.
    # `env -i` gives it the clean environment the container run had: only the
    # variables below (PATH is the dev-shell's, expanded inside it, host's appended).
    # shellcheck disable=SC2016  # $PATH must expand inside the dev-shell, not here
    # Started from the scratch dir, never the caller's cwd: the dev-shell hooks
    # (core.hooksPath, the version-skew warning) act on the repo they start in.
    (cd "$scratch" && nix --extra-experimental-features "nix-command flakes" develop "path:$src" -c \
        sh -c 'exec env -i PATH="$PATH" "$@"' sh HOME="$HOME" TERM="${TERM:-dumb}" "${UPGRADE_ENV[@]}" \
        ${LANG:+LANG="$LANG"} ${TMPDIR:+TMPDIR="$TMPDIR"} \
        SHORT_NAME="$PROJECT_NAME" ORG_NAME="$ORG_NAME" \
        GITHUB_REPOSITORY="$GITHUB_REPOSITORY" VIG_OS_VERSION="$tag" \
        DEVKIT_PREFLIGHT_UNTRACKED="$PREFLIGHT_UNTRACKED" \
        TEMPLATE_DIR="$scratch/assets/workspace" VERSION_FILE="$scratch/assets/VERSION" \
        WORKSPACE_DIR="$PROJECT_PATH" \
        bash "$scratch/assets/init-workspace.sh" "${INIT_ARGS[@]}") || rc=$?
    chmod -R u+w "$scratch" 2>/dev/null || true
    rm -rf "$scratch"
    return "$rc"
}

# direnv mode is container-free (#1871): the pinned scaffold runs on the host
# straight from the devkit flake source (same replay as the CI drift check,
# #1861), so no docker/podman is detected, required or touched. Every other mode
# keeps the image path below.
HOST_SCAFFOLD=false
if [ "$MODE" = "direnv" ]; then
    HOST_SCAFFOLD=true
    if [ -n "$RUNTIME" ]; then
        warn "--$RUNTIME is ignored in direnv mode (no container runtime is used)"
    fi
    resolve_host_version
fi

# Detect container runtime
if [ "$HOST_SCAFFOLD" = false ]; then
    if [ "$DRY_RUN" = true ] && [ -z "$RUNTIME" ]; then
        info "dry-run: runtime chosen from PATH only; a real run probes and may fall back"
    fi
    RUNTIME=$(detect_runtime)
    if [ -z "$RUNTIME" ]; then
        err "No container runtime found!"
        OS=$(detect_os)
        show_install_instructions "$OS"
        exit 1
    fi

    # Verify runtime is actually working
    if [ "$DRY_RUN" = false ] && ! $RUNTIME info >/dev/null 2>&1; then
        OS=$(detect_os)
        err "$RUNTIME is installed but not running!"
        echo ""
        case "$OS" in
            macos)
                if [ "$RUNTIME" = "podman" ]; then
                    echo "Start the Podman machine:"
                    echo "  podman machine start"
                    echo ""
                    echo "If no machine exists, create one first:"
                    echo "  podman machine init"
                    echo "  podman machine start"
                else
                    echo "Start Docker Desktop from your Applications folder,"
                    echo "or run: open -a Docker"
                fi
                ;;
            windows)
                echo "Make sure Docker Desktop or Podman Desktop is running."
                echo "Check the system tray for the container icon."
                ;;
            *)
                if [ "$RUNTIME" = "docker" ]; then
                    echo "Start the Docker daemon:"
                    echo "  sudo systemctl start docker"
                    echo ""
                    echo "To enable on boot:"
                    echo "  sudo systemctl enable docker"
                else
                    echo "Podman should work without a daemon on Linux."
                    echo "Try running: podman info"
                    echo ""
                    echo "If using rootless podman, ensure your user session is set up:"
                    echo "  podman system migrate"
                fi
                ;;
        esac
        echo ""
        exit 1
    fi
fi

IMAGE="$REGISTRY:$VERSION"

if [ "$HOST_SCAFFOLD" = true ]; then
    info "direnv mode: scaffolding on the host from the devkit flake source (no container runtime)"
else
    info "Using $RUNTIME with image $IMAGE"
fi
info "Target directory: $PROJECT_PATH"
info "Project name: $PROJECT_NAME"

# Forward an explicitly requested version so init-workspace pins it in the
# scaffolded .vig-os (#852). The image's baked pin is the release the image
# was built from, which is stale for release candidates (the repo pin only
# advances at finalize). "latest" is not a concrete tag: keep the baked pin.
# (The ${arr[@]+...} idiom keeps empty-array expansion safe under set -u on
# bash 3.2, e.g. macOS.)
declare -a VERSION_ENV=()
if [ "$VERSION" != "latest" ]; then
    VERSION_ENV=(-e "VIG_OS_VERSION=$VERSION")
fi

# Flags shared by both scaffold paths, as an array for safe execution.
# --no-prompts: non-interactive, since the container run has no tty (-it) and the
# host path must behave identically.
declare -a INIT_ARGS=(--no-prompts)

if [ -n "$FORCE" ]; then
    INIT_ARGS+=(--force)
fi

if [ -n "$SMOKE_TEST" ]; then
    INIT_ARGS+=(--smoke-test)
fi

if [ -n "$PREVIEW" ]; then
    INIT_ARGS+=(--preview)
fi

if [ -n "$MODE" ]; then
    INIT_ARGS+=(--mode "$MODE")
fi

if [ -n "$WORKFLOW_MODEL" ]; then
    INIT_ARGS+=(--workflow "$WORKFLOW_MODEL")
fi

if [ -n "$PRUNE_DEVCONTAINER" ]; then
    INIT_ARGS+=(--prune-devcontainer)
fi

# Container path: use --rm to cleanup container after run; no -it since we use
# --no-prompts (non-interactive). Pass SHORT_NAME and ORG_NAME as environment
# variables to the container.
declare -a CMD=(
    "$RUNTIME" run --rm
    "${UPGRADE_CONTAINER_ENV[@]}"
    -e "SHORT_NAME=$PROJECT_NAME"
    -e "ORG_NAME=$ORG_NAME"
    -e "GITHUB_REPOSITORY=$GITHUB_REPOSITORY"
    ${VERSION_ENV[@]+"${VERSION_ENV[@]}"}
    ${PREFLIGHT_UNTRACKED:+-e "DEVKIT_PREFLIGHT_UNTRACKED=$PREFLIGHT_UNTRACKED"}
    -v "$PROJECT_PATH:/workspace"
    "$IMAGE"
    /root/assets/init-workspace.sh "${INIT_ARGS[@]}"
)

if [ "$DRY_RUN" = true ]; then
    if [ "$HOST_SCAFFOLD" = true ]; then
        info "dry-run: remote branch checks deferred until execution"
    else
        info "dry-run: remote branch checks and runtime health checks deferred until execution"
    fi
    info "Would execute:"
    if [ "$HOST_SCAFFOLD" = true ]; then
        # Host path: nix fetches the pinned flake source; init-workspace.sh runs
        # from its assets/ against the target. No container runtime involved.
        PLAN_VERSION="$VERSION"
        if [ "$PLAN_VERSION" = latest ]; then
            PLAN_VERSION="<latest-release>"
            info "<latest-release> is a placeholder; use --preview to resolve it before execution"
        fi
        printf '  nix flake prefetch --json github:vig-os/devkit/%s | jq -er .storePath\n' "$PLAN_VERSION"
        printf '  SHORT_NAME=%q ORG_NAME=%q GITHUB_REPOSITORY=%q VIG_OS_VERSION=%q ' \
            "$PROJECT_NAME" "$ORG_NAME" "$GITHUB_REPOSITORY" "$PLAN_VERSION"
        printf 'WORKSPACE_DIR=%q bash <flake-source>/assets/init-workspace.sh' "$PROJECT_PATH"
        printf ' %q' "${INIT_ARGS[@]}"
        printf '\n'
        exit 0
    fi
    # Derive the shown command from the real CMD array (built above, including
    # --force/--smoke-test/--mode) via printf '%q' so it is shell-safe and stays
    # in sync with what would actually run — no hand-maintained duplicate string.
    printf '  '
    printf '%q ' "${CMD[@]}"
    printf '\n'
    exit 0
fi

# Record whether the target was empty BEFORE the container scaffolds it. The git
# step below only auto-commits a freshly scaffolded tree, so it never sweeps a
# pre-populated directory into a misleading "initial scaffold" commit (#759).
TARGET_WAS_EMPTY=false
if [ -z "$(ls -A "$PROJECT_PATH" 2>/dev/null)" ]; then
    TARGET_WAS_EMPTY=true
fi

# Check if terminal is interactive (needed for init-workspace.sh prompts)
# When piped via curl, stdin is the script - use /dev/tty for user input
# Only check this when actually running (not in dry-run mode)
if [ ! -t 0 ]; then
    if [ ! -e /dev/tty ]; then
        err "This script requires an interactive terminal"
        echo ""
        echo "Try running directly instead of piping:"
        echo "  curl -sSfL https://raw.githubusercontent.com/vig-os/devkit/main/install.sh -o install.sh"
        echo "  bash install.sh $PROJECT_PATH"
        exit 1
    fi
fi

if [ "$HOST_SCAFFOLD" = false ]; then
    # Pull image first (better UX - shows progress separately)
    if [ "$SKIP_PULL" = false ]; then
        info "Pulling image $IMAGE..."
        if ! $RUNTIME pull "$IMAGE" >/dev/null 2>&1; then
            err "Failed to pull image $IMAGE"
            echo ""
            echo "Check your internet connection and that the image exists:"
            echo "  $REGISTRY:$VERSION"
            exit 1
        fi
    else
        # Verify image exists locally when skipping pull
        if ! $RUNTIME image inspect "$IMAGE" >/dev/null 2>&1; then
            err "Image $IMAGE not found locally (--skip-pull was specified)"
            exit 1
        fi
        info "Using local image $IMAGE (skipping pull)"
    fi

    # An image older than #1826 ignores DEVKIT_PREFLIGHT_UNTRACKED, so with `--version
    # <old>` the forwarded paths would go unchecked and the #886 untracked guard would
    # be lost. Ask the image whether its init-workspace.sh knows the variable, and if
    # not, refuse here exactly as the host-side guard used to.
    if [ -n "$PREFLIGHT_UNTRACKED" ] \
        && ! $RUNTIME run --rm "$IMAGE" grep -q DEVKIT_PREFLIGHT_UNTRACKED \
            /root/assets/init-workspace.sh >/dev/null 2>&1; then
        err "preflight: refusing to upgrade on a dirty tree."
        echo "  Image $IMAGE predates the untracked-path check (#1826), so these untracked"
        echo "  paths cannot be matched against the upgraded .gitignore:"
        printf '%s\n' "$PREFLIGHT_UNTRACKED" | head -10 | sed 's/^/    /'
        echo "  Commit, remove or ignore them, or re-run with --allow-untracked or --skip-preflight."
        exit 1
    fi
fi

# Capture the consumer's pin before the target scaffold overwrites .vig-os (#1856).
PREVIOUS_DEVKIT_VERSION="$(read_manifest_value "$PROJECT_PATH/.vig-os" DEVKIT_VERSION || true)"

# Run the initialization
if [ -n "$PREVIEW" ]; then
    info "Previewing upgrade (no files will be changed)..."
else
    info "Initializing workspace..."
fi
echo ""

if [ "$HOST_SCAFFOLD" = true ]; then
    # Container-free scaffold (#1871): files are created as the invoking user.
    host_scaffold || { err "Failed to initialize workspace"; exit 1; }
else
    # Execute the container using array expansion (safe from shell injection)
    if ! "${CMD[@]}"; then
        err "Failed to initialize workspace"
        exit 1
    fi
fi

# Preview mode: init-workspace.sh printed the file report and exited before
# mutating anything — skip all post-initialization (user conf, git setup).
if [ -n "$PREVIEW" ]; then
    echo ""
    success "Preview complete — no files were changed in $PROJECT_PATH"
    exit 0
fi

# ── Restore scaffold ownership (observed state) ───────────────────────────────
# Under real docker the scaffold container runs as root, so its bind-mounted
# output lands root-owned on the host and the host-side git phase below can't
# write to it (#1235). The host user usually can't chown root-owned files back
# directly, so reuse the same image in a throwaway container to chown the tree
# to the invoking user. Rootless podman — in ANY flavor, including a `docker`
# CLI compat shim — maps container-root to the invoking user, so its output is
# already correctly owned, and running the in-container chown there would flip
# the tree to an unmapped subuid (#1248). The repair therefore keys on the
# OBSERVED post-scaffold state, never on the CLI name (RUNTIME): it runs only
# when the scaffolded tree contains files not owned by the invoking user. The
# probe uses find(1) primaries portable across GNU and BSD (macOS bash 3.2 must
# work — no GNU-only `stat -c`). Warn-not-fail to match the git phase's
# CI/fresh-machine-friendly posture.
if [ "$HOST_SCAFFOLD" = false ] \
    && [ -n "$(find "$PROJECT_PATH" ! -user "$(id -un)" -print -quit)" ]; then
    HOST_UID="$(id -u)"
    HOST_GID="$(id -g)"
    info "Restoring ownership of scaffolded files to ${HOST_UID}:${HOST_GID}..."
    if ! "$RUNTIME" run --rm \
        -v "$PROJECT_PATH:/workspace" \
        "$IMAGE" \
        chown -R "${HOST_UID}:${HOST_GID}" /workspace; then
        warn "Could not restore ownership of $PROJECT_PATH (non-fatal)"
        echo "  Scaffolded files may remain root-owned. Fix manually with:"
        echo "    sudo chown -R ${HOST_UID}:${HOST_GID} $PROJECT_PATH"
    fi
fi

# ── Post-initialization: host-side setup ──────────────────────────────────────

echo ""
info "Running post-initialization setup..."

# 1. Copy host user configuration (git, ssh, gh) into .devcontainer/.conf/
# Non-fatal: warnings about missing SSH keys or GH CLI are expected on CI/fresh machines.
# direnv and bare modes scaffold no .devcontainer/, so the host-user-conf step
# (a devcontainer-only concern) does not apply — skip it rather than emit a
# misleading "script not found" warning (#738, #885).
if [ "$MODE" = "direnv" ] || [ "$MODE" = "bare" ]; then
    info "$MODE mode: skipping host user-conf copy (no .devcontainer/)"
else
    run_user_conf "$PROJECT_PATH" || true
fi

# 2. Git repository setup (init, initial commit, dev branch)
# Runs on the host (not in container) so that SSH agent is available for commit signing
info "Setting up git repository..."

setup_git_repo() {
    local workspace_dir="$1"
    local created_repo=false

    echo "Verifying git repository..."
    cd "$workspace_dir"

    # Initialize git repo if missing
    if [ ! -d ".git" ]; then
        echo "No git repository found, initializing..."
        git init -b main
        created_repo=true
        echo "Git repository initialized with 'main' branch"
    fi

    # Create initial commit if repo has no commits (enables branch creation).
    # Only auto-commit when we scaffolded an empty target; never sweep a
    # pre-populated directory into a misleading "initial scaffold" commit (#759).
    if ! git rev-parse HEAD >/dev/null 2>&1; then
        if [ "${TARGET_WAS_EMPTY:-false}" = true ]; then
            echo "Creating initial commit..."
            git add -A
            git commit -m "chore: initial project scaffold" --allow-empty
            created_repo=true
            echo "Initial commit created"
        else
            echo "Existing files detected; skipping the automatic scaffold commit."
            echo "  Review and commit your files yourself, e.g.:"
            echo "    git add -A && git commit -m 'chore: initial commit'"
            created_repo=false
        fi
    fi

    # Verify or create branches. The gitflow default carries a long-lived 'dev'
    # branch; the trunk workflow model (#1205) works straight on 'main', so its
    # dev creation/warning/push-hint are skipped ('git init -b main' is common).
    if [ "$created_repo" = true ]; then
        # New repo: create dev branch from main (gitflow only).
        if [ "$WORKFLOW_MODEL" != "trunk" ] \
            && ! git rev-parse --verify dev >/dev/null 2>&1; then
            echo "Creating 'dev' branch..."
            git branch dev
            echo "'dev' branch created"
        fi
    else
        # Existing repo: warn about missing branches
        if ! git rev-parse --verify main >/dev/null 2>&1; then
            echo "Warning: Branch 'main' not found in existing repository"
            echo "  The project workflow expects a 'main' branch."
        fi
        if [ "$WORKFLOW_MODEL" != "trunk" ] \
            && ! git rev-parse --verify dev >/dev/null 2>&1; then
            echo "Warning: Branch 'dev' not found in existing repository"
            echo "  The project workflow expects a 'dev' branch."
            echo "  Create it with: git branch dev"
        fi
    fi

    echo ""
    echo "Git repository setup complete."
    echo ""
    echo "You can set a remote origin with:"
    echo "  git remote add origin <your-repo-url>"
    if [ "$WORKFLOW_MODEL" = "trunk" ]; then
        echo "Then push your branch with:"
        echo "  git push -u origin main"
    else
        echo "Then push your branches with:"
        echo "  git push -u origin main dev"
    fi
    echo ""
}

if ! setup_git_repo "$PROJECT_PATH"; then
    warn "Git repository setup failed (non-fatal)"
    echo "  You can set up the repository manually with:"
    echo "    cd $PROJECT_PATH && git init -b main && git add -A && git commit -m 'chore: initial project scaffold'"
fi

# 3. Floating devkit flake-lock advance (#1263, name-agnostic since #1497)
# An upgrade advances .vig-os DEVKIT_VERSION (scaffold + image), but a FLOATING
# devkit input's dev shell is governed by flake.lock, which stays wherever the
# last `nix flake update <input>` left it — so the direnv toolchain (vig-utils,
# hook sets) silently keeps running the previous release. Advance the lock
# here, on the host, after the ownership repair and git phase: a direnv
# consumer has nix by definition, and the scaffold container must not write the
# lock (network dependence + root-owned output hazards, #1235/#1248). Release
# pins follow the tri-state policy below; a missing flake.lock (fresh scaffold)
# locks current content on first shell
# entry anyway. Upgrades only (--force): the skew needs a pre-existing lock to
# lag behind. Non-fatal on failure (e.g. offline): print the manual step.
#
# flake.nix is a PRESERVE_FILE, so the input may be named anything and may pin
# a ref in either form (?ref=X, or the /X path suffix). The advance is keyed
# on the URL, not on a literal `vigos` name (#1497), and EVERY outcome prints
# one plain `flake-bump:` line — a silent decline left the weekly upgrade
# green while the flake input stayed frozen; the upgrade workflow surfaces the
# line in the adoption PR. One-liner `<name>.url = "..."` declarations are
# recognized; the anchored grep never matches the doc-comment example (#1110).
#
# A PINNED input advances by default when it matched the pre-upgrade version
# (#1856). false opts out; true advances any release pin (#1752):
# a RELEASE pin moves to the new .vig-os DEVKIT_VERSION (written by the
# scaffold above), preserving the URL form and refs/tags/ but removing v,
# atomically with the lock — on any failure
# flake.nix and flake.lock are restored, so flake.nix never runs ahead of it.
#
# Broad detector: matches a floating OR pinned devkit input. A different
# detector from the narrow pinned-only regex shared by init-workspace.sh's
# lagging-pin WARNING and ci.yml's `Check flake pin lockstep` step.
DEVKIT_INPUT_RE='^[[:space:]]*(inputs\.)?[A-Za-z0-9_-]+\.url[[:space:]]*=[[:space:]]*"github:vig-os/devkit["/?]'

# Compare release spellings by version, without treating branch/revision pins
# as releases. Published devkit tags use bare X.Y.Z, never a leading v (#1856).
normalize_release_ref() {
    local ref="${1#refs/tags/}"
    printf '%s\n' "${ref#v}"
}

# Check the actual retained pin after every outcome, including atomic rollback.
# Keep this outside the flake-bump report so there is exactly one report line.
warn_incomplete_pin_upgrade() {
    local ref
    ref="$(grep -E "$DEVKIT_INPUT_RE" "$PROJECT_PATH/flake.nix" | head -n1 \
        | sed -E 's|.*"github:vig-os/devkit[/?](ref=)?([^"]+)".*|\2|' || true)"
    ref="$(normalize_release_ref "$ref")"
    if [[ "$ref" =~ $RELEASE_RE ]] && [ "$ref" != "$NEW_DEVKIT_VERSION" ]; then
        echo "  Upgrade incomplete: hooks may fail and CI will reject the pin/version mismatch."
        echo "  To advance the pin: point it at the new release, then run 'nix flake update $DEVKIT_INPUT_NAME'."
    fi
}

# Lock the devkit input $1 of the flake at $2 to its current flake.nix URL.
advance_flake_lock() {
    nix --extra-experimental-features "nix-command flakes" \
        flake update "$1" --flake "$2"
}

# Rewrite the pinned devkit input $1 from release $2 to release $3 in
# $PROJECT_PATH/flake.nix (form preserved) and lock it. Atomic: on any failure
# flake.nix and flake.lock are left (or restored) byte-identical. Temp files
# live in one mktemp -d dir under $TMPDIR, never in the project (a stray file
# there would trip the next upgrade's dirty-tree preflight), removed on every
# path. Prints exactly one `flake-bump:` line; every abort path (no line, no
# temp dir, bad rewrite, failed backup) prints its line and returns 0.
advance_pinned_input() {
    local name="$1" old="$2" new="$3" flake="$PROJECT_PATH/flake.nix"
    local lock="$PROJECT_PATH/flake.lock" line_no old_esc new_esc new_re tmpd
    local flake_tmp flake_orig lock_orig note="${4:-}"
    # `|| true`: a no-match grep would abort the upgrade under pipefail.
    line_no="$(grep -nE "$DEVKIT_INPUT_RE" "$flake" | head -n1 | cut -d: -f1 || true)"
    if [ -z "$line_no" ]; then
        echo "flake-bump: failed — internal error locating the pinned input line; pin left at '$old'"
        return 0
    fi
    old_esc="$(printf '%s' "$old" | sed 's/[.[\*^$]/\\&/g')"
    new_re="$(printf '%s' "$new" | sed 's/[.[\*^$]/\\&/g')"
    new_esc="$(printf '%s' "$new" | sed 's/[&/\]/\\&/g')"
    if ! tmpd="$(mktemp -d)"; then
        echo "flake-bump: failed — internal error creating temp files; pin left at '$old'"
        return 0
    fi
    flake_tmp="$tmpd/flake.nix" flake_orig="$tmpd/flake.nix.orig" lock_orig="$tmpd/flake.lock.orig"
    if ! sed -E "${line_no}s|(github:vig-os/devkit[/?](ref=)?)${old_esc}\"|\1${new_esc}\"|" \
        "$flake" >"$flake_tmp" \
        || ! sed -n "${line_no}p" "$flake_tmp" \
        | grep -qE "github:vig-os/devkit[/?](ref=)?${new_re}\""; then
        echo "flake-bump: failed — internal error rewriting flake.nix; pin left at '$old'"
        rm -rf "$tmpd"
        return 0
    fi
    if ! { cp "$flake" "$flake_orig" && cp "$lock" "$lock_orig"; }; then
        echo "flake-bump: failed — internal error backing up flake.nix/flake.lock; pin left at '$old'"
        rm -rf "$tmpd"
        return 0
    fi
    cat "$flake_tmp" >"$flake"
    info "Advancing the pinned '$name' flake input $old -> $new (nix flake update $name)..."
    if advance_flake_lock "$name" "$PROJECT_PATH"; then
        echo "flake-bump: advanced pinned input '$name' $old -> $new (flake.nix + flake.lock)${note:+; $note}; review and commit both with the upgrade"
    else
        cat "$flake_orig" >"$flake" || true
        cat "$lock_orig" >"$lock" || true
        echo "flake-bump: failed — nix flake update $name did not succeed; pin '$name' left at $old (non-fatal)"
        echo "  Advance it manually: edit flake.nix to the new release, then:"
        echo "    cd $PROJECT_PATH && nix flake update $name"
    fi
    rm -rf "$tmpd"
}

if [ -n "$FORCE" ] && { [ "$MODE" = "direnv" ] || [ "$MODE" = "both" ]; } \
    && [ -f "$PROJECT_PATH/flake.nix" ] && [ -f "$PROJECT_PATH/flake.lock" ]; then
    DEVKIT_INPUT_LINE="$(grep -E "$DEVKIT_INPUT_RE" \
        "$PROJECT_PATH/flake.nix" | head -n1 || true)"
    if [ -z "$DEVKIT_INPUT_LINE" ]; then
        echo "flake-bump: no devkit input recognized in flake.nix; nothing to advance"
    else
        DEVKIT_INPUT_NAME="$(printf '%s' "$DEVKIT_INPUT_LINE" \
            | sed -E 's/^[[:space:]]*(inputs\.)?([A-Za-z0-9_-]+)\.url.*/\2/')"
        DEVKIT_INPUT_URL="$(printf '%s' "$DEVKIT_INPUT_LINE" \
            | sed -E 's/.*"(github:vig-os\/devkit[^"]*)".*/\1/')"
        if [ "$DEVKIT_INPUT_URL" = "github:vig-os/devkit" ]; then
            if command -v nix >/dev/null 2>&1; then
                info "Advancing the floating '$DEVKIT_INPUT_NAME' flake input (nix flake update $DEVKIT_INPUT_NAME)..."
                if advance_flake_lock "$DEVKIT_INPUT_NAME" "$PROJECT_PATH"; then
                    echo "flake-bump: advanced input '$DEVKIT_INPUT_NAME'; review and commit flake.lock with the upgrade"
                else
                    echo "flake-bump: failed — nix flake update $DEVKIT_INPUT_NAME did not succeed (non-fatal)"
                    echo "  The dev-shell toolchain still points at the previously locked release."
                    echo "  Advance it manually:"
                    echo "    cd $PROJECT_PATH && nix flake update $DEVKIT_INPUT_NAME"
                fi
            else
                echo "flake-bump: skipped — nix not found on PATH; the dev-shell toolchain keeps the previously locked release"
                echo "  Advance it from a machine with nix:"
                echo "    cd $PROJECT_PATH && nix flake update $DEVKIT_INPUT_NAME"
            fi
        else
            DEVKIT_PINNED_REF="$(printf '%s' "$DEVKIT_INPUT_URL" \
                | sed -E 's|^github:vig-os/devkit[/?](ref=)?||')"
            PIN_ADVANCE="$(read_manifest_value "$PROJECT_PATH/.vig-os" DEVKIT_FLAKE_PIN_ADVANCE || true)"
            NEW_DEVKIT_VERSION="$(read_manifest_value "$PROJECT_PATH/.vig-os" DEVKIT_VERSION || true)"
            RELEASE_RE='^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$'
            PIN_VERSION="$(normalize_release_ref "$DEVKIT_PINNED_REF")"
            PREVIOUS_PIN_VERSION="$(normalize_release_ref "$PREVIOUS_DEVKIT_VERSION")"
            TARGET_PIN_REF="$NEW_DEVKIT_VERSION"
            case "$DEVKIT_PINNED_REF" in
                refs/tags/*) TARGET_PIN_REF="refs/tags/$NEW_DEVKIT_VERSION" ;;
            esac
            PIN_REF_NOTE=""
            case "${DEVKIT_PINNED_REF#refs/tags/}" in
                v*) PIN_REF_NOTE="removed v prefix to use published bare tag '$NEW_DEVKIT_VERSION'" ;;
            esac
            if [ "$PIN_ADVANCE" != "true" ] && { [ "$PIN_ADVANCE" = "false" ] \
                || [ "$PIN_VERSION" != "$PREVIOUS_PIN_VERSION" ]; }; then
                if [ "$PIN_ADVANCE" = "false" ]; then
                    PIN_SKIP_REASON="explicit opt-out: DEVKIT_FLAKE_PIN_ADVANCE=false"
                elif [ -z "$PREVIOUS_DEVKIT_VERSION" ]; then
                    PIN_SKIP_REASON="pre-upgrade DEVKIT_VERSION is empty; cannot establish lockstep"
                else
                    PIN_SKIP_REASON="not in lockstep with pre-upgrade DEVKIT_VERSION '$PREVIOUS_DEVKIT_VERSION'"
                fi
                echo "flake-bump: skipped — input '$DEVKIT_INPUT_NAME' is pinned to '$DEVKIT_PINNED_REF' ($PIN_SKIP_REASON)"
            elif ! [[ "$NEW_DEVKIT_VERSION" =~ $RELEASE_RE ]]; then
                echo "flake-bump: skipped — DEVKIT_VERSION '$NEW_DEVKIT_VERSION' in .vig-os is not a release version; pin '$DEVKIT_PINNED_REF' left as is"
            elif ! [[ "$PIN_VERSION" =~ $RELEASE_RE ]]; then
                echo "flake-bump: skipped — input '$DEVKIT_INPUT_NAME' is pinned to '$DEVKIT_PINNED_REF', not a release version; DEVKIT_FLAKE_PIN_ADVANCE applies to release pins only"
            elif [ "$DEVKIT_PINNED_REF" = "$TARGET_PIN_REF" ]; then
                echo "flake-bump: input '$DEVKIT_INPUT_NAME' already pinned to '$NEW_DEVKIT_VERSION'; nothing to advance"
            elif ! command -v nix >/dev/null 2>&1; then
                echo "flake-bump: skipped — nix not found on PATH; pin '$DEVKIT_INPUT_NAME' $DEVKIT_PINNED_REF -> $NEW_DEVKIT_VERSION not advanced"
                echo "  Run: edit flake.nix, then 'nix flake update $DEVKIT_INPUT_NAME'"
            else
                advance_pinned_input "$DEVKIT_INPUT_NAME" "$DEVKIT_PINNED_REF" "$TARGET_PIN_REF" "$PIN_REF_NOTE"
            fi
            warn_incomplete_pin_upgrade
        fi
    fi
fi

# ── Done ──────────────────────────────────────────────────────────────────────

echo ""
success "Devcontainer deployed to $PROJECT_PATH"
echo ""
echo "Next steps:"
echo "  1. cd $PROJECT_PATH"
# The next step is mode-specific: only the container modes scaffold a
# .devcontainer/ for VS Code to detect, so direnv (which scaffolds only the
# flake + .envrc) must be pointed at its own entrypoint instead (#1015).
case "$MODE" in
    bare)
        echo "  2. Run 'just help' to list the shipped recipes (host-native: no container)"
        ;;
    direnv)
        echo "  2. Run 'direnv allow' to load the flake dev-shell (or 'nix develop' without direnv)"
        ;;
    both)
        echo "  2. Open in VS Code - it will detect .devcontainer/ and offer to reopen in container"
        echo "     (or run 'direnv allow' on the host to load the flake dev-shell)"
        ;;
    *)
        echo "  2. Open in VS Code - it will detect .devcontainer/ and offer to reopen in container"
        ;;
esac
echo ""
