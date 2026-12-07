#!/usr/bin/env bats
# BATS tests for init-workspace.sh
#
# Behavioral scaffold/upgrade/preview tests (the _scaffold/_upgrade/_preview
# helpers run the real script against temp workspaces) plus a small set of
# structural pins where a behavior cannot be exercised host-side.

bats_require_minimum_version 1.5.0

setup() {
    load test_helper
    INIT_WORKSPACE_SH="$PROJECT_ROOT/assets/init-workspace.sh"
    PARSE_GITHUB_REMOTE_LIB="$PROJECT_ROOT/assets/parse-github-remote-lib.sh"
    TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace"
}

# Shared read-only per-mode scaffolds (#1417): rendered ONCE per file run and
# reused by every test that only reads a rendered tree — tests that mutate a
# workspace (upgrades, seeds, previews, prunes) keep their per-test scaffolds.
setup_file() {
    local root stub
    root="$(cd "$(dirname "$BATS_TEST_FILENAME")/../.." && pwd)"
    stub="$BATS_FILE_TMPDIR/shared-stub-bin"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/just"

    # Render $BATS_FILE_TMPDIR/shared-<fixture> exactly as _scaffold /
    # _scaffold_ex would: same stubbed `just`, same TEMPLATE_DIR/SHORT_NAME/
    # GITHUB_REPOSITORY, same --force --no-prompts --mode, plus any extra args.
    # Output goes to the fixture's own log; the caller reports the failures
    # (#1695), so this stays a plain command a background job can be waited on.
    _render_shared() {
        local fixture="$1" mode="$2" ws
        shift 2
        ws="$BATS_FILE_TMPDIR/shared-$fixture"
        mkdir -p "$ws"
        env PATH="$stub:$PATH" \
            TEMPLATE_DIR="$root/assets/workspace" \
            WORKSPACE_DIR="$ws" \
            SHORT_NAME=testproj \
            GITHUB_REPOSITORY=test/repo \
            bash "$root/assets/init-workspace.sh" --force --no-prompts \
            --mode "$mode" "$@" >"$ws.log" 2>&1
    }

    # Seed marker file $2 (content $3) into fixture $1 before its render, so the
    # fixture carries the marker exactly as the per-test scaffolds it replaces
    # did (#1687).
    _seed_shared() {
        local fixture="$1" rel="$2" ws
        ws="$BATS_FILE_TMPDIR/shared-$fixture"
        mkdir -p "$ws/$(dirname "$rel")"
        printf '%s\n' "$3" >"$ws/$rel"
    }

    _seed_shared node-both package.json '{ "name": "probe" }'
    _seed_shared python-both pyproject.toml $'[project]\nname = "probe"'
    _seed_shared cargo-both Cargo.toml $'[package]\nname = "probe"'
    _seed_shared cargo-direnv Cargo.toml $'[package]\nname = "probe"'
    _seed_shared nix-module-both nix/module.nix '{ }'

    # One line per fixture: <name> <mode> [extra args…]. Keep it declarative —
    # the next cluster that needs a shared tree adds a line here instead of a
    # per-test render.
    local -a fixtures=(
        'devcontainer devcontainer'
        'direnv direnv'
        'both both'
        'bare bare'
        'node-both both'
        'python-both both'
        'trunk-both both --workflow trunk'
        'cargo-both both'
        'cargo-direnv direnv'
        'nix-module-both both'
    )

    # Render them concurrently (#1695). Each fork writes its own log, so the
    # only thing that was ever serial is the `|| return 1` short-circuit — and
    # this prologue is pure critical path: no test in the file can start until
    # it finishes, while the other cores idle. Every failed fixture's log is
    # dumped, not just the first.
    local -a pids=() names=() failed=() spec_argv
    local spec i name
    for spec in "${fixtures[@]}"; do
        read -ra spec_argv <<<"$spec"
        _render_shared "${spec_argv[@]}" &
        pids+=("$!")
        names+=("${spec_argv[0]}")
    done
    for i in "${!pids[@]}"; do
        wait "${pids[i]}" || failed+=("${names[i]}")
    done
    if ((${#failed[@]} > 0)); then
        for name in "${failed[@]}"; do
            echo "shared $name scaffold failed:" >&2
            cat "$BATS_FILE_TMPDIR/shared-$name.log" >&2
        done
        return 1
    fi
}

# Path of the shared read-only scaffold fixture $1 (#1417). Fixture names are
# the four delivery modes plus the seeded/flagged variants rendered by
# setup_file above (node-both, python-both, trunk-both, cargo-both,
# cargo-direnv, nix-module-both).
_shared_tree() { printf '%s/shared-%s' "$BATS_FILE_TMPDIR" "$1"; }

# Copy the setup_file-rendered fixture $1 into the absent-or-empty workspace $2
# instead of re-rendering it (#1687). `cp -a` is ~36ms against ~1770ms for a
# render.
#
# CONTRACT: the clone is byte- and permission-identical to what the fixture's
# own invocation (`_scaffold <mode>`, or the seed + flags recorded next to it in
# setup_file) would have produced in an empty directory. This holds because the
# render is path-independent — .vig-os carries no absolute path, and two renders
# into different directories are `diff -r` clean with identical modes.
#
# The same holds for `_upgrade <mode>` rendered into an EMPTY directory (#1696).
# The two helpers differ only in their stubs: `_scaffold` stubs `just`, so the
# tail `just sync` never runs, while `_upgrade` keeps the real `just` with `uv`
# stubbed, so the recipe runs and no-ops. Rendered into empty directories three
# times over, the trees are `diff -r` clean with identical
# `find -printf '%m %y %p'` listings; the only difference is on stdout (the
# extra `just sync: no pyproject.toml — skipping` line). So a pure-setup
# `_upgrade both` site may clone the `both` fixture as well.
#
# So this is valid ONLY as a pure-setup replacement. A test whose subject is the
# scaffold run itself — it asserts on that run's $output/$stderr, or on a
# failure — or which seeds files the shared render did not, or passes flags it
# did not, must keep its real invocation.
_clone_shared() {
    local fixture="$1" ws="$2" src
    src="$(_shared_tree "$fixture")"
    if [[ ! -d "$src" ]]; then
        echo "_clone_shared: no shared fixture '$fixture'" >&2
        return 1
    fi
    if [[ -d "$ws" ]] && [[ -n "$(ls -A "$ws")" ]]; then
        echo "_clone_shared: refusing to clobber non-empty '$ws'" >&2
        return 1
    fi
    mkdir -p "$ws" || return 1
    cp -a "$src/." "$ws/"
}

# ── Claude-native template scaffold (#629) ────────────────────────────────────
# init-workspace.sh rsyncs assets/workspace/ verbatim into a new workspace, so
# asserting on the template tree is a faithful, build-free proxy for "what new
# workspaces scaffold".

@test "template scaffolds .claude/ directory" {
    run test -d "$TEMPLATE_DIR/.claude"
    assert_success
}

@test "template scaffolds .claude/skills/" {
    run test -d "$TEMPLATE_DIR/.claude/skills"
    assert_success
}

@test "template does NOT scaffold .cursor/ directory" {
    run test -e "$TEMPLATE_DIR/.cursor"
    assert_failure
}

@test "template carries no Cursor editor glue (#629 scope)" {
    # #629 owns: the cursor-remote-ssh socket glob and the `command -v cursor`
    # editor launch. The remaining `cursor-agent` worktree-pipeline references
    # are owned by #627; the AI blocklist's "cursor" entries by #630.
    # Exclude CHANGELOG.md: released/Unreleased prose legitimately names the
    # removed glue when describing the change.
    run grep -rn --exclude=CHANGELOG.md \
        'cursor-remote\|command -v cursor' "$TEMPLATE_DIR"
    assert_failure
}

# ── direnv / flake stub (#640) ────────────────────────────────────────────────
# The downstream minimal flake stub + .envrc let a new repo `direnv allow` /
# `nix develop` into the shared toolchain. They are never-overwritten on
# upgrade (the user owns the extraPackages block).

@test "template scaffolds the downstream flake.nix stub (#640)" {
    run test -f "$TEMPLATE_DIR/flake.nix"
    assert_success
}

@test "template scaffolds the .envrc (use flake) stub (#640)" {
    run test -f "$TEMPLATE_DIR/.envrc"
    assert_success
}

@test "downstream flake stub consumes the vigos toolchain SSoT (#640)" {
    run grep -q 'vigos.lib.mkProjectShell' "$TEMPLATE_DIR/flake.nix"
    assert_success
    run grep -q 'vigos/nixpkgs' "$TEMPLATE_DIR/flake.nix"
    assert_success
}

@test "downstream flake stub references the renamed github:vig-os/devkit input (#1009)" {
    # #781 renamed the repo devcontainer -> devkit; the old URL only works via
    # GitHub's redirect, so the scaffolded stub (a preserved file) must point new
    # consumers at the canonical name — both the active input and the pin example.
    run grep -q 'vigos.url = "github:vig-os/devkit"' "$TEMPLATE_DIR/flake.nix"
    assert_success
    run grep -q 'github:vig-os/devkit?ref=<tag>' "$TEMPLATE_DIR/flake.nix"
    assert_success
    run grep -q 'github:vig-os/devcontainer' "$TEMPLATE_DIR/flake.nix"
    assert_failure
}

# ── opt-in local dev services (#795) ─────────────────────────────────────────
# mkProjectServices (process-compose + services-flake) is opt-in for consumers:
# the flake stub documents the wiring in a commented block, and justfile.project
# ships a commented `services` recipe. Both files are preserved on upgrade, so
# existing consumers are untouched by construction.

@test "downstream flake stub documents the opt-in mkProjectServices block (#795)" {
    run grep -q 'vigos.lib.mkProjectServices' "$TEMPLATE_DIR/flake.nix"
    assert_success
    run grep -q 'nix run .#services' "$TEMPLATE_DIR/flake.nix"
    assert_success
}

@test "justfile.project ships the commented opt-in services recipe (#795)" {
    run grep -q 'nix run .#services' "$TEMPLATE_DIR/justfile.project"
    assert_success
}

@test "devcontainer verbs carry the devc- prefix, freeing generic names (#795)" {
    # The compose-stack verbs are namespaced devc-* so a services verb (and
    # future generic verbs) cannot collide with them. Guard both directions:
    # devc-up exists, bare `up:`/`down:` recipes do not.
    run grep -qE '^devc-up:' "$TEMPLATE_DIR/.devcontainer/justfile.devc"
    assert_success
    run grep -qE '^(up|down|status|logs|shell|restart|open) *[a-z*]*:' \
        "$TEMPLATE_DIR/.devcontainer/justfile.devc"
    assert_failure
}

# ── justfile audit (#806) ─────────────────────────────────────────────────────
# Post-#795 completion of the devc-* namespacing, and the worktree recipes are
# reachable in consumers (the scaffold ships justfile.worktree AND .claude
# skills that invoke `just worktree-start`, so the root justfile must import it).

@test "remaining devcontainer verb is devc-namespaced: check (#806); upgrade removed (#1421)" {
    run grep -qE '^devc-check' "$TEMPLATE_DIR/.devcontainer/justfile.devc"
    assert_success
    run grep -qE '^(check|devcontainer-upgrade|devc-upgrade) *[a-z*]*:' \
        "$TEMPLATE_DIR/.devcontainer/justfile.devc"
    assert_failure
}

@test "scaffold justfile imports the shipped worktree recipes (#806)" {
    run grep -qF "import? '.devcontainer/justfile.worktree'" "$TEMPLATE_DIR/justfile"
    assert_success
}

@test "scaffold devcontainer README documents the live compose layering (#806)" {
    # The override-file workflow was replaced by docker-compose.project.yaml /
    # docker-compose.local.yaml; the shipped README must not resurrect it.
    run grep -q 'docker-compose.override' "$TEMPLATE_DIR/.devcontainer/README.md"
    assert_failure
    run grep -q 'docker-compose.project.yaml' "$TEMPLATE_DIR/.devcontainer/README.md"
    assert_success
}

# ── delivery-mode picker (#641) ───────────────────────────────────────────────
# init-workspace.sh scaffolds the template, then prunes to the chosen mode:
#   devcontainer -> .devcontainer/ only (no flake.nix/.envrc)
#   direnv       -> flake.nix + .envrc only (no .devcontainer/)
#   both         -> everything (default, current behaviour)
# The flag, its validation, and the prune are all proven end to end by the
# _scaffold tests below; only the flag-less default (which every e2e helper
# bypasses by passing --mode) is asserted structurally.

@test "init-workspace.sh defaults to 'both' under --no-prompts (#641)" {
    # shellcheck disable=SC2016
    run grep -A4 'if \[\[ -z "\$MODE" \]\]' "$INIT_WORKSPACE_SH"
    assert_success
    assert_output --partial 'MODE="both"'
}

# ── delivery-mode scaffold, end to end (#641) ─────────────────────────────────
# The tests above assert the prune in isolation; these run init-workspace.sh
# itself (arg-parse → rsync → prune → placeholder substitution) against a temp
# workspace and assert the real scaffold. TEMPLATE_DIR/WORKSPACE_DIR are
# overridden to host paths and `just` is stubbed so the final `just sync` step
# is a fast no-op rather than a real `uv sync`.

# Run the real script in delivery mode $1, scaffolding into the empty dir $2.
_scaffold() {
    local mode="$1" ws="$2"
    local stub="$BATS_TEST_TMPDIR/stub-bin"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/just"
    env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts --mode "$mode"
}

@test "init-workspace --mode=devcontainer scaffolds .devcontainer only (#641)" {
    ws="$(_shared_tree devcontainer)"
    run test -d "$ws/.devcontainer"
    assert_success
    run test -e "$ws/flake.nix"
    assert_failure
    run test -e "$ws/.envrc"
    assert_failure
}

@test "init-workspace --mode=direnv scaffolds flake.nix + .envrc only (#641)" {
    ws="$(_shared_tree direnv)"
    run test -f "$ws/flake.nix"
    assert_success
    run test -f "$ws/.envrc"
    assert_success
    run test -e "$ws/.devcontainer"
    assert_failure
}

@test "init-workspace --mode=both scaffolds everything (#641)" {
    ws="$(_shared_tree both)"
    run test -d "$ws/.devcontainer"
    assert_success
    run test -f "$ws/flake.nix"
    assert_success
    run test -f "$ws/.envrc"
    assert_success
}

@test "upgrade delivers same-size template changes on epoch-mtime trees (#1344)" {
    # A consumer scaffolded by a previous nix-image devkit carries managed files
    # whose mtimes rsync -t stamped to the store's canonical epoch+1 — the same
    # mtime every later template ships. A template change that keeps the byte
    # count identical (a digest-for-digest action bump, #1330) then matches the
    # consumer copy on BOTH size and mtime, and rsync's quick-check silently
    # skips the transfer: the upgrade claims success but never delivers the
    # change. Caught live by the scaffold-drift gate on 4 of 5 1.6.0-rc1 lanes.
    tmpl="$BATS_TEST_TMPDIR/tmpl-1344"
    cp -r "$PROJECT_ROOT/assets/workspace" "$tmpl"
    ws="$BATS_TEST_TMPDIR/ws-1344"
    mkdir -p "$ws"
    stub="$BATS_TEST_TMPDIR/stub-bin"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/just"

    # First scaffold: the consumer adopts the current template.
    env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$tmpl" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts --mode direnv
    assert [ -f "$ws/.github/workflows/scorecard.yml" ]

    # Upstream ships a same-length change to a managed file (digest swap class).
    sed -i 's/sarif_file/sarif_fil3/' "$tmpl/.github/workflows/scorecard.yml"
    run diff "$tmpl/.github/workflows/scorecard.yml" "$ws/.github/workflows/scorecard.yml"
    assert_failure

    # Both sides sit at the Nix store's epoch+1 — template by construction,
    # consumer stamped by the previous scaffold's rsync -t.
    touch -d '@1' "$tmpl/.github/workflows/scorecard.yml" \
        "$ws/.github/workflows/scorecard.yml"

    # Second scaffold (the upgrade) must still deliver the change.
    env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$tmpl" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts --mode direnv
    run diff "$tmpl/.github/workflows/scorecard.yml" "$ws/.github/workflows/scorecard.yml"
    assert_success
}

@test "init-workspace --mode=direnv yields a justfile that still loads (#641)" {
    # Regression guard: direnv mode prunes .devcontainer/, so the scaffolded
    # justfile's .devcontainer imports must be optional or `just` fails to parse.
    real_just="$(command -v just)"
    ws="$BATS_TEST_TMPDIR/e2e-direnv-just"
    mkdir -p "$ws"
    run _clone_shared direnv "$ws"
    assert_success
    run bash -c "cd '$ws' && '$real_just' --list"
    assert_success
}

@test "init-workspace rejects an invalid --mode (#641)" {
    ws="$BATS_TEST_TMPDIR/e2e-bad"
    mkdir -p "$ws"
    run _scaffold bogus "$ws"
    assert_failure
    assert_output --partial "Invalid --mode"
}

# ── direnv (re)scaffold must not clobber a populated consumer repo (#738) ──────
# `install.sh --mode direnv --force` on an existing project deployed the full
# template over it: overwrote a real pyproject.toml and deleted a populated
# .devcontainer/. direnv mode must only ADD the Nix/direnv stub.

@test "init-workspace --mode=direnv --force preserves a populated pyproject.toml (#738)" {
    ws="$BATS_TEST_TMPDIR/e2e-direnv-keep-pyproject"
    mkdir -p "$ws"
    printf '# SENTINEL-738 real consumer pyproject\n[project]\nname = "real_consumer"\n' \
        >"$ws/pyproject.toml"
    run _scaffold direnv "$ws"
    assert_success
    run grep -q 'SENTINEL-738 real consumer pyproject' "$ws/pyproject.toml"
    assert_success
    # ...and the Nix/direnv stub was still added.
    run test -f "$ws/flake.nix"
    assert_success
    run test -f "$ws/.envrc"
    assert_success
}

@test "init-workspace --mode=direnv --force preserves a populated .devcontainer/ (#738)" {
    ws="$BATS_TEST_TMPDIR/e2e-direnv-keep-devcontainer"
    mkdir -p "$ws/.devcontainer"
    printf '{ "name": "SENTINEL-738 real devcontainer" }\n' \
        >"$ws/.devcontainer/devcontainer.json"
    run _scaffold direnv "$ws"
    assert_success
    run test -f "$ws/.devcontainer/devcontainer.json"
    assert_success
    run grep -q 'SENTINEL-738 real devcontainer' "$ws/.devcontainer/devcontainer.json"
    assert_success
}

# ── direnv defaults to flake-generated pre-commit hooks (#1167) ────────────────
# The direnv CI lane runs on the bare host runner (resolve-toolchain emits an
# empty container image). A fresh direnv scaffold therefore defaults to the
# shared flake-generated hook set, which is resolved entirely from the Nix store
# — including pymarkdown, now a flake system hook (#1170) — rather than building
# the committed YAML's remote pre-commit repo hook envs per runner. Container/both
# keep the hand-managed YAML; a consumer's own preserved flake.nix/config is
# never rewritten.

@test "direnv scaffold drops the hand-managed .pre-commit-config.yaml (#1167)" {
    ws="$BATS_TEST_TMPDIR/e2e-direnv-hooks-drop"
    mkdir -p "$ws"
    run _clone_shared direnv "$ws"
    assert_success
    run test -e "$ws/.pre-commit-config.yaml"
    assert_failure
}

@test "direnv scaffold activates flake-generated hooks in flake.nix (#1167)" {
    ws="$BATS_TEST_TMPDIR/e2e-direnv-hooks-flake"
    mkdir -p "$ws"
    run _clone_shared direnv "$ws"
    assert_success
    run grep -Eq '^[[:space:]]*hooks = \{ \};' "$ws/flake.nix"
    assert_success
}

@test "direnv scaffold gitignores the generated .pre-commit-config.yaml (#1167)" {
    ws="$BATS_TEST_TMPDIR/e2e-direnv-hooks-gitignore"
    mkdir -p "$ws"
    run _clone_shared direnv "$ws"
    assert_success
    run grep -qxF '.pre-commit-config.yaml' "$ws/.gitignore"
    assert_success
}

@test "devcontainer scaffold keeps the hand-managed .pre-commit-config.yaml (#1167)" {
    ws="$BATS_TEST_TMPDIR/e2e-devc-hooks-keep"
    mkdir -p "$ws"
    run _clone_shared devcontainer "$ws"
    assert_success
    run test -f "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "both scaffold keeps the YAML and leaves flake hooks opt-in (#1167)" {
    ws="$BATS_TEST_TMPDIR/e2e-both-hooks-opt-in"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run test -f "$ws/.pre-commit-config.yaml"
    assert_success
    run grep -Eq '^[[:space:]]*hooks = \{ \};' "$ws/flake.nix"
    assert_failure
}

@test "direnv --force preserves a consumer's own flake.nix and config (#1167)" {
    ws="$BATS_TEST_TMPDIR/e2e-direnv-hooks-preserve"
    mkdir -p "$ws"
    printf '# SENTINEL-1167 consumer flake\n{ }\n' >"$ws/flake.nix"
    printf '# SENTINEL-1167 consumer config\nrepos: []\n' >"$ws/.pre-commit-config.yaml"
    run _scaffold direnv "$ws"
    assert_success
    # A preserved consumer flake is never rewritten with the default hooks line...
    run grep -Eq '^[[:space:]]*hooks = \{ \};' "$ws/flake.nix"
    assert_failure
    # ...and their committed config survives.
    run grep -q 'SENTINEL-1167 consumer config' "$ws/.pre-commit-config.yaml"
    assert_success
}

# ── upgrade never deploys the template YAML over flake-generated hooks (#1255) ─
# On a flake-hooks consumer the generated .pre-commit-config.yaml is a
# gitignored /nix/store symlink, so in a fresh checkout/worktree the file is
# ABSENT — the preserve list cannot protect it, and the upgrade deployed the
# scaffold template YAML. git-hooks.nix generation refuses to overwrite an
# existing file, so the template silently SHADOWED the consumer's flake hook
# customizations. The opt-in is detectable without the file: an ACTIVE
# (uncommented) hooks/hooksExcludes argument in the preserved flake.nix —
# exactly mkProjectShell's generation trigger.

# A consumer flake.nix with an active flake-hooks opt-in, as #1167 activates it.
_flake_hooks_consumer_flake() {
    cat >"$1/flake.nix" <<'EOF'
# SENTINEL-1255 consumer flake
{
  outputs = { self, vigos }: {
    devShells.default = vigos.lib.mkProjectShell {
      extraPackages = [ ];
      hooks = { };
    };
  };
}
EOF
}

@test "upgrade does not deploy the template YAML over an absent flake-generated config (#1255)" {
    ws="$BATS_TEST_TMPDIR/e2e-1255-no-deploy"
    mkdir -p "$ws"
    _flake_hooks_consumer_flake "$ws"
    run _scaffold direnv "$ws"
    assert_success
    # The generated config stays absent (the flake materializes it on shell
    # entry); the consumer's flake is preserved untouched.
    run test -e "$ws/.pre-commit-config.yaml"
    assert_failure
    run grep -q 'SENTINEL-1255' "$ws/flake.nix"
    assert_success
}

@test "upgrade keeps the .pre-commit-config.yaml ignore for a flake-hooks consumer with absent config (#1255)" {
    ws="$BATS_TEST_TMPDIR/e2e-1255-gitignore"
    mkdir -p "$ws"
    _flake_hooks_consumer_flake "$ws"
    run _scaffold direnv "$ws"
    assert_success
    # The #1092 seed must fire even though neither the store symlink exists nor
    # the #1167 fresh-scaffold default applies (the flake pre-existed).
    run grep -qxF '.pre-commit-config.yaml' "$ws/.gitignore"
    assert_success
}

@test "a hooksExcludes-only opt-in is detected as a flake-hooks consumer (#1255)" {
    ws="$BATS_TEST_TMPDIR/e2e-1255-excludes-only"
    mkdir -p "$ws"
    cat >"$ws/flake.nix" <<'EOF'
# SENTINEL-1255 consumer flake (hooksExcludes only)
{
  outputs = { self, vigos }: {
    devShells.default = vigos.lib.mkProjectShell {
      hooksExcludes = [ "^dist/" ];
    };
  };
}
EOF
    run _scaffold direnv "$ws"
    assert_success
    run test -e "$ws/.pre-commit-config.yaml"
    assert_failure
}

@test "a flake with only the COMMENTED template opt-in still receives the template YAML (#1255)" {
    ws="$BATS_TEST_TMPDIR/e2e-1255-commented"
    mkdir -p "$ws"
    # The scaffold template ships the opt-in commented out; that must never
    # count as a flake-hooks consumer, or every direnv upgrade of a
    # hand-managed-YAML repo would stop shipping the template config.
    cat >"$ws/flake.nix" <<'EOF'
# SENTINEL-1255 consumer flake (opt-in NOT active)
{
  outputs = { self, vigos }: {
    devShells.default = vigos.lib.mkProjectShell {
      extraPackages = [ ];
      #   hooks = {
      #     typos.enable = false;
      #   };
      #   hooksExcludes = [ "^data/" ];
    };
  };
}
EOF
    run _scaffold direnv "$ws"
    assert_success
    run test -f "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "--preview does not advertise .pre-commit-config.yaml as ADDED for a flake-hooks consumer (#1255)" {
    ws="$BATS_TEST_TMPDIR/e2e-1255-preview"
    mkdir -p "$ws"
    _flake_hooks_consumer_flake "$ws"
    local stub="$BATS_TEST_TMPDIR/stub-bin"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/just"
    run env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --preview --no-prompts --mode direnv
    assert_success
    refute_line '  +  .pre-commit-config.yaml'
}

# ── opt-in .devcontainer/ prune on container-less mode upgrade (#990) ──────────
# The #738 default is non-destructive: a container→direnv/bare re-scaffold keeps
# a populated pre-existing .devcontainer/. On a real container→direnv migration
# that strands a stale container next to the new flake, so `--prune-devcontainer`
# opts into removing it. The flag applies only to direnv/bare modes; in
# devcontainer/both it is rejected loudly. The default (no flag) stays #738.

# Like _scaffold, but forwards extra args (e.g. --prune-devcontainer).
_scaffold_ex() {
    local mode="$1" ws="$2"
    shift 2
    local stub="$BATS_TEST_TMPDIR/stub-bin"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/just"
    env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts --mode "$mode" "$@"
}

@test "init-workspace --mode=direnv --prune-devcontainer removes a pre-existing .devcontainer/ (#990)" {
    ws="$BATS_TEST_TMPDIR/e2e-990-direnv-prune"
    mkdir -p "$ws/.devcontainer"
    printf '{ "name": "stale devcontainer" }\n' >"$ws/.devcontainer/devcontainer.json"
    run _scaffold_ex direnv "$ws" --prune-devcontainer
    assert_success
    run test -e "$ws/.devcontainer"
    assert_failure
    # ...and the direnv stub was still scaffolded.
    run test -f "$ws/flake.nix"
    assert_success
}

@test "init-workspace --mode=bare --prune-devcontainer removes a pre-existing .devcontainer/ (#990)" {
    ws="$BATS_TEST_TMPDIR/e2e-990-bare-prune"
    mkdir -p "$ws/.devcontainer"
    printf '{ "name": "stale devcontainer" }\n' >"$ws/.devcontainer/devcontainer.json"
    run _scaffold_ex bare "$ws" --prune-devcontainer
    assert_success
    run test -e "$ws/.devcontainer"
    assert_failure
}

@test "init-workspace --mode=direnv without the flag still preserves .devcontainer/ (#990 keeps #738)" {
    ws="$BATS_TEST_TMPDIR/e2e-990-direnv-keep"
    mkdir -p "$ws/.devcontainer"
    printf '{ "name": "SENTINEL-990 kept" }\n' >"$ws/.devcontainer/devcontainer.json"
    run _scaffold direnv "$ws"
    assert_success
    run grep -q 'SENTINEL-990 kept' "$ws/.devcontainer/devcontainer.json"
    assert_success
}

@test "init-workspace --prune-devcontainer is rejected in devcontainer mode (#990)" {
    ws="$BATS_TEST_TMPDIR/e2e-990-reject-devc"
    mkdir -p "$ws"
    run _scaffold_ex devcontainer "$ws" --prune-devcontainer
    assert_failure
    assert_output --partial "--prune-devcontainer only applies to direnv/bare modes"
}

@test "init-workspace --prune-devcontainer is rejected in both mode (#990)" {
    ws="$BATS_TEST_TMPDIR/e2e-990-reject-both"
    mkdir -p "$ws"
    run _scaffold_ex both "$ws" --prune-devcontainer
    assert_failure
    assert_output --partial "--prune-devcontainer only applies to direnv/bare modes"
}

@test "init-workspace prompts to prune a pre-existing .devcontainer/ in a container-less mode (#990)" {
    # Interactive runs (no --no-prompts) prompt once, default No = preserve; the
    # prompt is guarded to direnv/bare, a pre-existing .devcontainer/, and no
    # explicit flag. Asserted structurally (the suite has no pty harness).
    run grep -q 'Prune existing .devcontainer/? (y/N)' "$INIT_WORKSPACE_SH"
    assert_success
}

@test "init-workspace --preview --prune-devcontainer lists .devcontainer/ as DELETED without deleting (#990)" {
    ws="$BATS_TEST_TMPDIR/e2e-990-preview-prune"
    mkdir -p "$ws/.devcontainer"
    printf '{ "name": "stale devcontainer" }\n' >"$ws/.devcontainer/devcontainer.json"
    run _preview "$ws" --mode direnv --prune-devcontainer
    assert_success
    assert_output --partial "DELETED"
    assert_output --partial ".devcontainer/"
    # side-effect-free: the preview left the dir in place
    run test -d "$ws/.devcontainer"
    assert_success
}

@test "init-workspace --preview without the flag lists a pre-existing .devcontainer/ as PRESERVED (#990)" {
    ws="$BATS_TEST_TMPDIR/e2e-990-preview-keep"
    mkdir -p "$ws/.devcontainer"
    printf '{ "name": "stale devcontainer" }\n' >"$ws/.devcontainer/devcontainer.json"
    run _preview "$ws" --mode direnv
    assert_success
    assert_output --partial "PRESERVED"
    assert_output --partial "pre-existing, kept"
}

# ── upgrade preview/report follows template symlinks (#949) ───────────────────
# The Nix image bakes assets/workspace as a tree of symlinks into the nix store,
# so the --preview/--force classifier's `find -type f` matched ZERO files and the
# OVERWRITTEN/ADDED report was always empty. The real copy uses `rsync -avL`
# (follows symlinks), so only the report was blind. The classifier must follow
# symlinks (find -L) to match the copy semantics.

# Build a TEMPLATE_DIR whose files are symlinks into a store-like dir (mirrors
# the baked Nix image), then run the --preview report against workspace $1 and
# echo it. `just` is stubbed so nothing external is required.
_preview_symlinked_template() {
    local ws="$1"
    local tmpl="$BATS_TEST_TMPDIR/tmpl-949"
    local store="$BATS_TEST_TMPDIR/store-949"
    mkdir -p "$tmpl" "$store"
    printf 'template overwrite body\n' >"$store/overwrite-src"
    printf 'template add body\n' >"$store/add-src"
    # Symlinked template files (as the nix store bakes them), not regular files.
    ln -s "$store/overwrite-src" "$tmpl/sentinel-overwrite.txt"
    ln -s "$store/add-src" "$tmpl/sentinel-add.txt"
    local stub="$BATS_TEST_TMPDIR/stub-bin-949"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/just"
    env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$tmpl" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --preview --force --no-prompts --mode both
}

@test "upgrade preview lists a symlinked template file that conflicts under OVERWRITTEN (#949)" {
    ws="$BATS_TEST_TMPDIR/e2e-preview-overwrite"
    mkdir -p "$ws"
    # A workspace file the symlinked template would overwrite.
    printf 'consumer body\n' >"$ws/sentinel-overwrite.txt"
    run _preview_symlinked_template "$ws"
    assert_success
    refute_output --partial "No existing files would be overwritten"
    assert_output --partial "will be OVERWRITTEN"
    assert_output --partial "sentinel-overwrite.txt"
}

@test "upgrade preview lists a symlinked, workspace-absent template file under ADDED (#949)" {
    ws="$BATS_TEST_TMPDIR/e2e-preview-add"
    mkdir -p "$ws"
    printf 'consumer body\n' >"$ws/sentinel-overwrite.txt"
    run _preview_symlinked_template "$ws"
    assert_success
    refute_output --partial "No new files would be added"
    assert_output --partial "will be ADDED"
    assert_output --partial "sentinel-add.txt"
}

# ── upgrade preview must not over-report the baked .venv symlink tree (#951) ───
# The #949 fix switched the report classifier to `find -L`, which correctly
# follows the store-symlink template. But `find -L` also descends the baked
# .venv symlink tree, so the ADDED section listed phantom
# .venv/.../site-packages/* files the real rsync copy never writes — the copy
# excludes .git, .venv, docs/issues/ and docs/pull-requests/. The report `find`
# must mirror those static excludes so ADDED matches what the upgrade will do.

# Build a TEMPLATE_DIR that contains both a normal symlinked template file and a
# symlinked file inside a baked .venv tree (mirrors the Nix image), then run the
# --preview report against workspace $1 and echo it.
_preview_symlinked_template_venv() {
    local ws="$1"
    local tmpl="$BATS_TEST_TMPDIR/tmpl-951"
    local store="$BATS_TEST_TMPDIR/store-951"
    mkdir -p "$tmpl/.venv/lib/python3.12/site-packages" "$store"
    printf 'template add body\n' >"$store/add-src"
    printf 'phantom venv body\n' >"$store/venv-src"
    # A normal symlinked template file that must still be reported as ADDED...
    ln -s "$store/add-src" "$tmpl/sentinel-add.txt"
    # ...and a symlinked file inside the baked .venv tree that must NOT be.
    ln -s "$store/venv-src" \
        "$tmpl/.venv/lib/python3.12/site-packages/phantom-venv-pkg.py"
    local stub="$BATS_TEST_TMPDIR/stub-bin-951"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/just"
    env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$tmpl" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --preview --force --no-prompts --mode both
}

@test "upgrade preview omits the baked .venv symlink tree from ADDED (#951)" {
    ws="$BATS_TEST_TMPDIR/e2e-preview-venv"
    mkdir -p "$ws"
    run _preview_symlinked_template_venv "$ws"
    assert_success
    # The real symlinked template file is still reported as ADDED...
    assert_output --partial "will be ADDED"
    assert_output --partial "sentinel-add.txt"
    # ...but the baked .venv tree the rsync copy excludes is not over-reported.
    refute_output --partial "phantom-venv-pkg.py"
    refute_output --partial "site-packages"
}

# ── the preview prunes .git/.venv by NAME, as the copy does (#1716) ────────────
# The #951 fix gave the report `find` path-form excludes (`! -path "*/.venv/*"`),
# which skip only the CONTENTS of a directory with that name. The copy step
# prunes by BASENAME (rsync `--exclude=.venv`, COPY_PRUNE_NAMES), so a template
# *file* named `.git` or `.venv` at any depth was reported as ADDED and then
# never copied. The preview walks the shared candidate emitter, whose prunes are
# the copy's own single source of truth.

@test "--preview prunes template entries named .git/.venv like the copy (#1716)" {
    tmpl="$BATS_TEST_TMPDIR/tmpl-1716"
    cp -r "$PROJECT_ROOT/assets/workspace" "$tmpl"
    # Files, not directories: `! -path "*/.git/*"` never matched these.
    printf 'gitdir: ../elsewhere\n' >"$tmpl/.git"
    mkdir -p "$tmpl/pkg"
    printf 'x\n' >"$tmpl/pkg/.venv"
    ws="$BATS_TEST_TMPDIR/ws-1716"
    mkdir -p "$ws"
    stub="$BATS_TEST_TMPDIR/stub-bin-1716"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/just"

    run env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$tmpl" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --preview --force --no-prompts --mode direnv
    assert_success
    # A real ADDED row first, so the two refutations below cannot pass merely
    # because the report's row format changed.
    assert_line '  +  .vig-os'
    # refute_line, never `refute_output --partial ".git"`: every `.github/...`
    # row of the report contains that substring.
    refute_line '  +  .git'
    refute_line '  +  pkg/.venv'

    # ...and the real run agrees: rsync's basename excludes never write them.
    run env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$tmpl" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts --mode direnv
    assert_success
    run test -e "$ws/.git"
    assert_failure
    run test -e "$ws/pkg/.venv"
    assert_failure
}

# ── script structure ──────────────────────────────────────────────────────────

@test "init-workspace.sh is an executable bash script" {
    run test -x "$INIT_WORKSPACE_SH"
    assert_success
    run head -1 "$INIT_WORKSPACE_SH"
    assert_output "#!/bin/bash"
}

# ── language-neutral scaffold (#929) ─────────────────────────────────────────

@test "template ships no Python package starter (#929)" {
    # The copied scaffold is language-neutral: no pyproject.toml, src/ or
    # tests/. Python is opt-in via `nix flake init -t ...#python` (#930).
    run test -e "$TEMPLATE_DIR/pyproject.toml"
    assert_failure
    run test -e "$TEMPLATE_DIR/src"
    assert_failure
    run test -e "$TEMPLATE_DIR/tests"
    assert_failure
}

@test "init-workspace.sh no longer renames a template Python package (#929)" {
    run grep -q 'template_project' "$INIT_WORKSPACE_SH"
    assert_failure
}

@test "init-workspace.sh uses rsync without fallback" {
    run grep 'rsync -av' "$INIT_WORKSPACE_SH"
    assert_success

    run grep 'if command -v rsync' "$INIT_WORKSPACE_SH"
    assert_failure
}

@test "init-workspace.sh excludes preserved files only when they exist" {
    # shellcheck disable=SC2016
    run grep -A3 'for preserved in "${PRESERVE_FILES\[@\]}"' "$INIT_WORKSPACE_SH"
    assert_success
    # path_present (not -e) so a dangling store symlink is still excluded (#1117).
    # shellcheck disable=SC2016
    assert_output --partial 'if path_present "$WORKSPACE_DIR/$preserved"; then'
    # shellcheck disable=SC2016
    assert_output --partial 'EXCLUDE_ARGS+=("--exclude=/$preserved")'
}

# ── preserve excludes must be root-anchored, not basename-matched (#953) ──────
# PRESERVE_FILES lists bare names (README.md/CHANGELOG.md) to protect the
# consumer's ROOT docs. Built as `--exclude=$preserved` (no leading slash),
# rsync matches by basename at EVERY depth, silently dropping devkit-authored
# NESTED docs (.devcontainer/README.md, .claude/skills/*/README.md). The preview
# classifies via the exact rel-path is_preserved_file, so it promised those
# nested docs as ADDED while the copy never wrote them. Root-anchoring the
# excludes (--exclude=/$preserved) restores the exact-path semantics.

@test "upgrade copies devkit-authored nested docs while preserving root docs (#953)" {
    ws="$BATS_TEST_TMPDIR/e2e-953-nested"
    mkdir -p "$ws"
    # consumer's pre-existing ROOT docs: must survive the upgrade untouched
    printf '# SENTINEL-953 consumer root readme\n' >"$ws/README.md"
    printf '# SENTINEL-953 consumer root changelog\n' >"$ws/CHANGELOG.md"
    run _upgrade both "$ws"
    assert_success
    # root docs preserved (PRESERVE_FILES, exact root-relative match)
    run grep -q 'SENTINEL-953 consumer root readme' "$ws/README.md"
    assert_success
    run grep -q 'SENTINEL-953 consumer root changelog' "$ws/CHANGELOG.md"
    assert_success
    # devkit-authored NESTED docs are copied, not dropped by an unanchored
    # basename exclude that matched the root docs' names at every depth
    run test -f "$ws/.devcontainer/README.md"
    assert_success
    run test -f "$ws/.devcontainer/CHANGELOG.md"
    assert_success
    run test -f "$ws/.claude/skills/inception_explore/README.md"
    assert_success
}

@test "init-workspace.sh uses SCRIPT_DIR smoke-test assets path" {
    # shellcheck disable=SC2016
    run grep 'SMOKE_TEST_DIR="$SCRIPT_DIR/smoke-test"' "$INIT_WORKSPACE_SH"
    assert_success
}

@test "init-workspace.sh smoke mode implies --no-prompts" {
    # shellcheck disable=SC2016
    run grep -A4 'if \[\[ "\$SMOKE_TEST" == "true" \]\]' "$INIT_WORKSPACE_SH"
    assert_success
    # shellcheck disable=SC2016
    assert_output --partial 'NO_PROMPTS=true'
}

@test "init-workspace.sh smoke mode implies --force" {
    # shellcheck disable=SC2016
    run grep -A4 'if \[\[ "\$SMOKE_TEST" == "true" \]\]' "$INIT_WORKSPACE_SH"
    assert_success
    # shellcheck disable=SC2016
    assert_output --partial 'FORCE=true'
}

@test "init-workspace.sh never deletes on a smoke deploy (#1466)" {
    # --delete removed the consumer's own payload, not just stale scaffold.
    # Retirement is the #1348 manifest's job; see the smoke-deploy tests below.
    run grep -E '^[[:space:]]*rsync .*--delete' "$INIT_WORKSPACE_SH"
    assert_failure
}

# ── Smoke deploys preserve the consumer's root CHANGELOG (#1403) ───────────────
# The smoke rsync used to clobber the consumer's root CHANGELOG.md and then cp
# devkit's own changelog over it; the `prepare-changelog unprepare` safety valve
# no-ops since #590 (first heading is always ## Unreleased), so devkit's dated
# `## [X.Y.Z](…devkit…)` headings replaced the consumer's frozen
# `## [X.Y.Z] - TBD` heading — a guaranteed main<->dev sync conflict whenever
# the versions coincide (structural for devkit-smoke-test). The root changelog
# is consumer state: root-anchored exclude preserves it (and shields it from
# --delete); the scaffold skeleton is bootstrapped only when the file is absent.

_smoke_deploy() {
    local ws="$1"
    local stub="$BATS_TEST_TMPDIR/stub-smoke-bin"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/uv"
    chmod +x "$stub/just" "$stub/uv"
    env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --smoke-test --mode both
}

@test "smoke deploy preserves the consumer's root CHANGELOG.md (#1403)" {
    ws="$BATS_TEST_TMPDIR/e2e-1403-preserve"
    mkdir -p "$ws"
    cat >"$ws/CHANGELOG.md" <<'EOF'
# Changelog

SENTINEL-1403 consumer changelog body

## Unreleased

### Changed

## [9.9.9] - TBD

### Changed

- **Smoke-test deploy of 9.9.8** -- previous deploy entry
EOF
    run _smoke_deploy "$ws"
    assert_success
    # consumer content survives byte-relevant intact: sentinel + frozen heading
    run grep -q 'SENTINEL-1403 consumer changelog body' "$ws/CHANGELOG.md"
    assert_success
    run grep -q '^## \[9\.9\.9\] - TBD$' "$ws/CHANGELOG.md"
    assert_success
    # no devkit release history leaked into the consumer file
    run grep -q 'releases/tag' "$ws/CHANGELOG.md"
    assert_failure
}

@test "smoke deploy bootstraps the scaffold CHANGELOG.md when absent (#1403)" {
    ws="$BATS_TEST_TMPDIR/e2e-1403-bootstrap"
    mkdir -p "$ws"
    run _smoke_deploy "$ws"
    assert_success
    run test -f "$ws/CHANGELOG.md"
    assert_success
    # scaffold skeleton: first ## heading is Unreleased, no release sections
    first_h2=$(grep -m1 '^## ' "$ws/CHANGELOG.md")
    [ "$first_h2" = "## Unreleased" ]
    run grep -E '^## \[[0-9]+\.[0-9]+\.[0-9]+\]' "$ws/CHANGELOG.md"
    assert_failure
}

# ── Smoke deploys keep the consumer's own payload (#1466) ─────────────────────
# The smoke rsync used to carry --delete, which removes every tracked path the
# template does not ship — including the smoke repo's own Python project. That
# was invisible while commit-action built the deploy tree additively; once
# #1443 started publishing `git ls-files --deleted`, the 1.8.0-rc3 deploy
# committed the deletion of pyproject.toml, uv.lock, src/ and tests/.
#
# Retirement is expressed by the #1348 manifest, not by --delete, and the
# scaffold-drift gate re-scaffolds in NORMAL mode (which never deletes). Smoke
# mode now matches that path, so gate and deploy agree by construction.

@test "smoke deploy preserves the consumer's own project payload (#1466)" {
    ws="$BATS_TEST_TMPDIR/e2e-1466-payload"
    mkdir -p "$ws/src/demo_pkg" "$ws/tests"
    printf '[project]\nname = "demo"\n' >"$ws/pyproject.toml"
    printf 'version = 1\n' >"$ws/uv.lock"
    printf '# SENTINEL-1466 package\n' >"$ws/src/demo_pkg/__init__.py"
    printf '# SENTINEL-1466 test\n' >"$ws/tests/test_demo.py"

    run _smoke_deploy "$ws"
    assert_success

    # The template ships none of these; a smoke deploy must not remove them.
    run test -f "$ws/pyproject.toml"
    assert_success
    run test -f "$ws/uv.lock"
    assert_success
    run grep -q 'SENTINEL-1466 package' "$ws/src/demo_pkg/__init__.py"
    assert_success
    run grep -q 'SENTINEL-1466 test' "$ws/tests/test_demo.py"
    assert_success
}

@test "smoke deploy still prunes retired scaffold paths (#1466/#1348)" {
    ws="$BATS_TEST_TMPDIR/e2e-1466-retired"
    mkdir -p "$ws/.github/workflows"
    # Pin predates the 1.8.0 retirement, so the prune is in scope.
    printf 'DEVKIT_VERSION=1.7.0\n' >"$ws/.vig-os"
    printf 'name: retired\n' >"$ws/.github/workflows/renovate-changelog-build.yml"
    printf 'name: retired\n' >"$ws/.github/workflows/renovate-changelog-commit.yml"

    run _smoke_deploy "$ws"
    assert_success

    # Dropping --delete must not cost the #1443 retirement behaviour: the
    # #1348 prune is what removes these, in smoke mode as in normal mode.
    run test -e "$ws/.github/workflows/renovate-changelog-build.yml"
    assert_failure
    run test -e "$ws/.github/workflows/renovate-changelog-commit.yml"
    assert_failure
}

# ── Nix-image scaffold: real, writable files (#664) ───────────────────────────
# The Nix image bakes the template as read-only /nix/store symlinks. The scaffold
# rsync must --copy-links (-L) so a new workspace gets real files (not dangling
# symlinks on the host), and must restore writability (the store mode is 0444).

@test "init-workspace.sh dereferences store symlinks when scaffolding (#664)" {
    # Every template/asset rsync must copy referents, not symlinks.
    run grep -nE 'rsync -avL' "$INIT_WORKSPACE_SH"
    assert_success
    # ...and none may scaffold with a plain `rsync -av ` (symlinks-as-symlinks).
    run grep -nE 'rsync -av ' "$INIT_WORKSPACE_SH"
    assert_failure
}

@test "init-workspace.sh makes the scaffold user-writable (#664/#1480)" {
    # Scoped to template-derived paths since #1480 (behavior covered in
    # tests/bats/upgrade-atomicity.bats); the blanket -R over the whole
    # workspace must not come back — it walked .git and consumer build trees.
    # shellcheck disable=SC2016
    run grep -F 'sweep_scaffold_writable "$TEMPLATE_DIR"' "$INIT_WORKSPACE_SH"
    assert_success
    # shellcheck disable=SC2016
    run grep -E 'chmod -R u\+w "\$WORKSPACE_DIR"' "$INIT_WORKSPACE_SH"
    assert_failure
}

# ── parse-github-remote-lib (#509) ─────────────────────────────────────────

@test "parse_github_remote parses HTTPS github.com URL" {
    run bash -c "source \"$PARSE_GITHUB_REMOTE_LIB\" && parse_github_remote 'https://github.com/org/repo.git'"
    assert_success
    assert_output "org/repo"
}

@test "parse_github_remote parses HTTPS URL with trailing slash" {
    run bash -c "source \"$PARSE_GITHUB_REMOTE_LIB\" && parse_github_remote 'https://github.com/org/repo/'"
    assert_success
    assert_output "org/repo"
}

@test "parse_github_remote parses git@github.com SSH URL" {
    run bash -c "source \"$PARSE_GITHUB_REMOTE_LIB\" && parse_github_remote 'git@github.com:acme/widget.git'"
    assert_success
    assert_output "acme/widget"
}

@test "parse_github_remote parses ssh://git@github.com URL" {
    run bash -c "source \"$PARSE_GITHUB_REMOTE_LIB\" && parse_github_remote 'ssh://git@github.com/foo/bar.git'"
    assert_success
    assert_output "foo/bar"
}

@test "parse_github_remote fails for non-GitHub URL" {
    run bash -c "source \"$PARSE_GITHUB_REMOTE_LIB\" && parse_github_remote 'https://gitlab.com/a/b.git'"
    assert_failure
}

@test "parse_github_remote rejects owner/repo outside GitHub slug charset" {
    run bash -c "source \"$PARSE_GITHUB_REMOTE_LIB\" && parse_github_remote 'https://github.com/or;g/re\$po.git'"
    assert_failure
}

@test "resolve_github_repository uses GITHUB_REPOSITORY when set" {
    run bash -c "source \"$PARSE_GITHUB_REMOTE_LIB\" && GITHUB_REPOSITORY=vig-os/app resolve_github_repository"
    assert_success
    assert_output --partial "vig-os/app (from environment)"
}

@test "resolve_github_repository rejects invalid GITHUB_REPOSITORY from environment" {
    run bash -c "source \"$PARSE_GITHUB_REMOTE_LIB\" && GITHUB_REPOSITORY='bad repo/name' NO_PROMPTS=true resolve_github_repository"
    assert_failure
    assert_output --partial "GITHUB_REPOSITORY must be owner/repo"
}

@test "resolve_github_repository parses origin from git workspace" {
    git_fixture=$(mktemp -d)
    git init -q "$git_fixture"
    git -C "$git_fixture" remote add origin https://github.com/acme/widget.git
    # CI sets GITHUB_REPOSITORY (e.g. vig-os/devcontainer); clear it so origin is used.
    run bash -c "source \"$PARSE_GITHUB_REMOTE_LIB\" && GITHUB_REPOSITORY= WORKSPACE_DIR=\"$git_fixture\" NO_PROMPTS=true resolve_github_repository"
    assert_success
    assert_output --partial "acme/widget (from git remote origin)"
    rm -rf "$git_fixture"
}

@test "resolve_github_repository fails no-prompts without github.com origin" {
    git_fixture=$(mktemp -d)
    git init -q "$git_fixture"
    git -C "$git_fixture" remote add origin https://gitlab.com/x/y.git
    # CI sets GITHUB_REPOSITORY; clear it so non-GitHub origin is exercised.
    run bash -c "source \"$PARSE_GITHUB_REMOTE_LIB\" && GITHUB_REPOSITORY= WORKSPACE_DIR=\"$git_fixture\" NO_PROMPTS=true resolve_github_repository"
    assert_failure
    rm -rf "$git_fixture"
}

# ── .vig-os version-pin override (#852) ───────────────────────────────────────
# The image bakes the release it was built from into the scaffolded .vig-os,
# which is correct for finals but stale for release candidates. install.sh
# forwards the explicitly requested --version as VIG_OS_VERSION so the scaffold
# pins the image actually installed — proven end to end below (#921 tests).

# ── .vig-os pin from the image built-tag record (#921) ────────────────────────
# A raw `podman run ... init-workspace.sh` upgrade forwards no VIG_OS_VERSION
# (only install.sh does), so without a fallback the scaffold stays pinned to the
# baked template pin — stale for RC images. The image bakes its true built tag as
# an authoritative record (/root/assets/VERSION, VERSION_FILE); init reads it when
# no explicit override is present. VERSION_FILE/TEMPLATE_DIR/WORKSPACE_DIR are
# overridden to host paths and `just` is stubbed so `just sync` is a no-op.

# Scaffold in $mode into $ws with VERSION_FILE=$verfile and no VIG_OS_VERSION.
_scaffold_with_version_file() {
    local mode="$1" ws="$2" verfile="$3"
    local stub="$BATS_TEST_TMPDIR/stub-bin"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/just"
    env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace" \
        WORKSPACE_DIR="$ws" \
        VERSION_FILE="$verfile" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts --mode "$mode"
}

@test "init-workspace stamps .vig-os from the image VERSION record when no override is set (#921)" {
    ws="$BATS_TEST_TMPDIR/e2e-921-record"
    mkdir -p "$ws"
    verfile="$BATS_TEST_TMPDIR/VERSION-record"
    printf '0.5.0-rc3\n' >"$verfile"
    run _scaffold_with_version_file bare "$ws" "$verfile"
    assert_success
    run grep '^DEVKIT_VERSION=' "$ws/.vig-os"
    assert_output "DEVKIT_VERSION=0.5.0-rc3"
}

@test "init-workspace migrates a legacy DEVCONTAINER_VERSION pin to DEVKIT_VERSION (#781)" {
    ws="$BATS_TEST_TMPDIR/e2e-781-migrate"
    mkdir -p "$ws"
    # Pre-seed a legacy version-only manifest: a --force upgrade overwrites
    # .vig-os from the template (which now carries DEVKIT_VERSION), so the stale
    # legacy key must be gone and the renamed key pinned to the new version.
    printf '# vig-os devcontainer configuration\nDEVCONTAINER_VERSION=0.3.9\n' \
        > "$ws/.vig-os"
    verfile="$BATS_TEST_TMPDIR/VERSION-781"
    printf '1.0.0\n' >"$verfile"
    run _scaffold_with_version_file bare "$ws" "$verfile"
    assert_success
    run grep '^DEVCONTAINER_VERSION=' "$ws/.vig-os"
    assert_failure
    run grep '^DEVKIT_VERSION=' "$ws/.vig-os"
    assert_output "DEVKIT_VERSION=1.0.0"
}

@test "init-workspace leaves the baked pin untouched when no VERSION record exists (#921)" {
    ws="$BATS_TEST_TMPDIR/e2e-921-absent"
    mkdir -p "$ws"
    # A non-existent record must not trigger stamping — behavior unchanged, so
    # the template's baked placeholder survives (no image build happened here).
    run _scaffold_with_version_file bare "$ws" "$BATS_TEST_TMPDIR/does-not-exist"
    assert_success
    run grep '^DEVKIT_VERSION=' "$ws/.vig-os"
    assert_output "DEVKIT_VERSION={{IMAGE_TAG}}"
}

@test "init-workspace prefers an explicit VIG_OS_VERSION over the VERSION record (#921)" {
    ws="$BATS_TEST_TMPDIR/e2e-921-override-wins"
    mkdir -p "$ws"
    verfile="$BATS_TEST_TMPDIR/VERSION-loser"
    printf '0.5.0-rc3\n' >"$verfile"
    stub="$BATS_TEST_TMPDIR/stub-bin"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/just"
    run env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace" \
        WORKSPACE_DIR="$ws" \
        VERSION_FILE="$verfile" \
        VIG_OS_VERSION="1.2.3" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts --mode bare
    assert_success
    run grep '^DEVKIT_VERSION=' "$ws/.vig-os"
    assert_output "DEVKIT_VERSION=1.2.3"
}

# ── flake pin / DEVKIT_VERSION lockstep skew warning (#1093) ──────────────────
# The scaffold (keyed to DEVKIT_VERSION) and the pinned `vigos` flake input ship
# coupled halves of a change (e.g. #1053's JSONC banner + its check-json exclude).
# A --force upgrade that advances the scaffold but leaves a stale pinned flake ref
# behind silently breaks every commit for a direnv/flake consumer. init warns when
# a pinned vigos ref in the consumer's flake.nix differs from the DEVKIT_VERSION
# being written. A floating (unpinned) input is intentional and never warns.

# Pre-seed $ws/flake.nix carrying a $url devkit input (named $4, default
# vigos — the input name is the consumer's choice, #1497), then --force
# upgrade the direnv scaffold to $target (via the image built-tag record).
_upgrade_direnv_with_flake_url() {
    local ws="$1" target="$2" url="$3" name="${4:-vigos}"
    mkdir -p "$ws"
    cat >"$ws/flake.nix" <<EOF
{
  inputs = {
    $name.url = "$url";
    nixpkgs.follows = "$name/nixpkgs";
  };
}
EOF
    local verfile="$BATS_TEST_TMPDIR/VERSION-1093-$RANDOM"
    printf '%s\n' "$target" >"$verfile"
    _scaffold_with_version_file direnv "$ws" "$verfile"
}

@test "init-workspace warns when a pinned vigos flake ref lags the DEVKIT_VERSION target (#1093)" {
    run _upgrade_direnv_with_flake_url "$BATS_TEST_TMPDIR/e2e-1093-skew" 1.2.0 "github:vig-os/devkit?ref=1.1.0"
    assert_success
    assert_output --partial "pinned vigos flake input is still 1.1.0"
    assert_output --partial "nix flake update vigos"
}

@test "init-workspace is silent when the pinned vigos flake ref matches the target (#1093)" {
    run _upgrade_direnv_with_flake_url "$BATS_TEST_TMPDIR/e2e-1093-match" 1.2.0 "github:vig-os/devkit?ref=1.2.0"
    assert_success
    refute_output --partial "pinned vigos flake input is still"
}

@test "init-workspace is silent when the vigos flake input floats unpinned (#1093)" {
    run _upgrade_direnv_with_flake_url "$BATS_TEST_TMPDIR/e2e-1093-float" 1.2.0 "github:vig-os/devkit"
    assert_success
    refute_output --partial "flake input is still"
}

# ── the skew warning is name-agnostic and knows both pin forms (#1497) ────────
# flake.nix is a PRESERVE_FILE: an input named `devkit`, or pinned with the
# `/ref` path suffix instead of `?ref=`, is a legitimate consumer choice — the
# field case carried `devkit.url = "github:vig-os/devkit/dev"` and got neither
# a bump nor a warning from any mechanism.

@test "init-workspace warns on a path-ref pin that lags the target (#1497)" {
    run _upgrade_direnv_with_flake_url "$BATS_TEST_TMPDIR/e2e-1497-pathref" 1.2.0 "github:vig-os/devkit/1.1.0"
    assert_success
    assert_output --partial "flake input is still 1.1.0"
}

@test "init-workspace warns on a renamed pinned input, naming it (#1497)" {
    run _upgrade_direnv_with_flake_url "$BATS_TEST_TMPDIR/e2e-1497-renamed" 1.2.0 "github:vig-os/devkit?ref=1.1.0" devkit
    assert_success
    assert_output --partial "pinned devkit flake input is still 1.1.0"
    assert_output --partial "nix flake update devkit"
}

@test "init-workspace stays silent on an aligned path-ref pin (#1497)" {
    run _upgrade_direnv_with_flake_url "$BATS_TEST_TMPDIR/e2e-1497-aligned" 1.2.0 "github:vig-os/devkit/1.2.0"
    assert_success
    refute_output --partial "flake input is still"
}

# ── skew warning reads the real pin, not the doc-comment (#1110) ──────────────
# The standard-layout scaffold flake.nix ships a doc-comment EXAMPLE line
# (`#   vigos.url = "github:vig-os/devkit?ref=<tag>";`) ABOVE the real input
# line. The #1093 extractor must read the real pin, not the comment: reading the
# comment reports the literal `<tag>` and false-fires even on an aligned pin.

# Pre-seed $ws/flake.nix carrying the doc-comment example line AND a real $url
# vigos input (mirroring the real template shape), then --force upgrade the
# direnv scaffold to $target.
_upgrade_direnv_with_documented_flake_url() {
    local ws="$1" target="$2" url="$3"
    mkdir -p "$ws"
    cat >"$ws/flake.nix" <<EOF
{
  inputs = {
    # This scaffold deliberately FLOATS on the default branch. Once you depend
    # on stability, pin a release tag instead and bump deliberately:
    #   vigos.url = "github:vig-os/devkit?ref=<tag>";
    vigos.url = "$url";
    nixpkgs.follows = "vigos/nixpkgs";
  };
}
EOF
    local verfile="$BATS_TEST_TMPDIR/VERSION-1110-$RANDOM"
    printf '%s\n' "$target" >"$verfile"
    _scaffold_with_version_file direnv "$ws" "$verfile"
}

@test "init-workspace reports the real pin, not the <tag> doc-comment, when it lags (#1110)" {
    run _upgrade_direnv_with_documented_flake_url "$BATS_TEST_TMPDIR/e2e-1110-skew" 1.2.0 "github:vig-os/devkit?ref=1.1.0"
    assert_success
    assert_output --partial "pinned vigos flake input is still 1.1.0"
    refute_output --partial "pinned vigos flake input is still <tag>"
}

@test "init-workspace is silent on an aligned pin despite the <tag> doc-comment (#1110)" {
    run _upgrade_direnv_with_documented_flake_url "$BATS_TEST_TMPDIR/e2e-1110-match" 1.2.0 "github:vig-os/devkit?ref=1.2.0"
    assert_success
    refute_output --partial "pinned vigos flake input is still"
}

@test "template ships .typos.toml alongside the typos hook (#855)" {
    # The scaffold's .pre-commit-config.yaml runs the typos hook; without the
    # exception config, scaffold-shipped content (version-check.sh's Nd
    # duration syntax, the synced changelog's "unexcepted" policy term) fails
    # every consumer's lint out of the box.
    run test -f "$TEMPLATE_DIR/.typos.toml"
    assert_success
}

# ── 0.4.0-rc4 field-validation fixes (#859) ──────────────────────────────────

@test "scaffolded githooks use env-based bash shebangs (#859)" {
    for hook in pre-commit commit-msg prepare-commit-msg; do
        run head -1 "$TEMPLATE_DIR/.githooks/$hook"
        assert_output "#!/usr/bin/env bash"
    done
}

@test "scaffolded githooks accept the nix dev-shell as sanctioned (#859)" {
    # direnv mode has no container; the guard must not require IN_CONTAINER
    # when the commit happens inside the flake dev-shell (IN_NIX_SHELL).
    for hook in pre-commit commit-msg prepare-commit-msg; do
        run grep -F 'IN_NIX_SHELL' "$TEMPLATE_DIR/.githooks/$hook"
        assert_success
    done
}

@test "scaffolded lifecycle scripts keep the BASH_SOURCE pipe-safety fallback (#859)" {
    # Regression caught by a consumer's own tests: bare ${BASH_SOURCE[0]}
    # dies with "unbound variable" under `set -u` when piped (curl | bash).
    for script in initialize post-create post-attach version-check; do
        # shellcheck disable=SC2016
        run grep -F '${BASH_SOURCE[0]:-$0}' "$TEMPLATE_DIR/.devcontainer/scripts/$script.sh"
        assert_success
        # and no bare form remains
        # shellcheck disable=SC2016
        run grep -F '${BASH_SOURCE[0]}"' "$TEMPLATE_DIR/.devcontainer/scripts/$script.sh"
        assert_failure
    done
}

@test "init-workspace devcontainer-mode prune keeps pre-existing flake.nix and .envrc (#859)" {
    # The prune deleted hyrr's and talys' own nix-direnv setup. Only files the
    # scaffold itself created may be pruned.
    ws=$(mktemp -d)
    printf '# my own flake\n' > "$ws/flake.nix"
    printf 'use flake .#custom\n' > "$ws/.envrc"
    TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace" WORKSPACE_DIR="$ws" \
        SHORT_NAME=probe ORG_NAME=Probe GITHUB_REPOSITORY=probe/probe \
        run bash "$INIT_WORKSPACE_SH" --no-prompts --force --mode devcontainer
    assert_success
    run cat "$ws/flake.nix"
    assert_output "# my own flake"
    run cat "$ws/.envrc"
    assert_output "use flake .#custom"
    rm -rf "$ws"
}

@test "init-workspace tolerates a preserved justfile.project without a sync recipe (#859)" {
    # Old-generation consumers (pre-sync recipe) made the installer exit 1
    # after an otherwise complete scaffold (hyrr). Must warn, not fail.
    run grep -n 'just sync' "$INIT_WORKSPACE_SH"
    assert_success
    # the invocation must be non-fatal
    run grep -E 'just sync.*\|\||if.*just.*--show.*sync|just --show sync' "$INIT_WORKSPACE_SH"
    assert_success
}

# ── post-scaffold dependency sync is mode-aware and non-fatal (#1118) ──────────
# The trailing `just sync` runs AFTER the scaffold is complete. In direnv/bare
# mode the consumer's host nix/direnv shell owns dependency install, so a
# container-side sync must be skipped entirely (it would write wrong-platform,
# wrong-owner node_modules into the bind mount). Where it does run
# (devcontainer/both), a failure must warn-and-continue so a misleading "Failed
# to initialize workspace" no longer masks a successful scaffold.

# Scaffold in $mode into $ws with a `just` stub that logs every invocation to
# $BATS_TEST_TMPDIR/just.log and exits $3 when run as `just sync`.
_scaffold_synclog() {
    local mode="$1" ws="$2" sync_exit="$3"
    local stub="$BATS_TEST_TMPDIR/stub-bin"
    local log="$BATS_TEST_TMPDIR/just.log"
    mkdir -p "$stub"
    : > "$log"
    {
        printf '#!/usr/bin/env bash\n'
        # $* and $1 are literals for the generated stub, not this shell (SC2016).
        # shellcheck disable=SC2016
        printf 'printf "%%s\\n" "$*" >> %q\n' "$log"
        # shellcheck disable=SC2016
        printf 'if [[ "$1" == sync ]]; then exit %s; fi\n' "$sync_exit"
        printf 'exit 0\n'
    } >"$stub/just"
    chmod +x "$stub/just"
    env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts --mode "$mode"
}

@test "init-workspace --mode=direnv skips the container-side dependency sync (#1118)" {
    ws="$BATS_TEST_TMPDIR/e2e-1118-direnv"
    mkdir -p "$ws"
    run _scaffold_synclog direnv "$ws" 0
    assert_success
    assert_output --partial "Skipping dependency sync"
    # `just sync` must never be invoked in direnv mode.
    run grep -Fxq 'sync' "$BATS_TEST_TMPDIR/just.log"
    assert_failure
}

@test "init-workspace warns and continues when 'just sync' fails (#1118)" {
    ws="$BATS_TEST_TMPDIR/e2e-1118-syncfail"
    mkdir -p "$ws"
    # devcontainer mode DOES run sync; a failing recipe must not abort init.
    run _scaffold_synclog devcontainer "$ws" 1
    assert_success
    assert_output --partial "Warning: dependency sync failed"
    # sync was actually attempted (guards against silently skipping it too).
    run grep -Fxq 'sync' "$BATS_TEST_TMPDIR/just.log"
    assert_success
}

@test "typos hook passes --force-exclude in repo and template configs (#859)" {
    # prek passes staged filenames explicitly; without --force-exclude, typos
    # ignores [files] extend-exclude and scans binary artifacts (three
    # consumer repos hit garbage findings on PDFs/SVGs/bin fixtures).
    run grep -F 'entry: typos --force-exclude' "$PROJECT_ROOT/.pre-commit-config.yaml"
    assert_success
    run grep -F 'entry: typos --force-exclude' "$TEMPLATE_DIR/.pre-commit-config.yaml"
    assert_success
}

# ── upgrade must deliver the CI-contract base recipes (#877) ──────────────────
# 0.4.0 relocated the base recipes (lint/format/precommit/test/test-cov/sync/
# update) from the retired .devcontainer/justfile.base into justfile.project,
# which is preserved on upgrade — so a 0.3.x consumer never received them while
# the shipped ci.yml calls `just sync` / `just precommit` / `just test` (CI
# failed with "justfile does not contain recipe 'sync'"). The upgrade must
# append whichever contract recipes the preserved file does not resolve, and
# drop the stale .devcontainer/justfile.base.

# Run the real script as an upgrade: real `just` stays on PATH (the repair
# probes recipes via `just --show`), `uv` is stubbed so the trailing
# `just sync` is a fast no-op instead of a real dependency sync.
_upgrade() {
    local mode="$1" ws="$2"
    local stub="$BATS_TEST_TMPDIR/stub-uv"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/uv"
    chmod +x "$stub/uv"
    env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts --mode "$mode"
}

# A pre-0.4.0 consumer justfile.project: team recipes, no base recipes.
_pre040_project_justfile() {
    cat > "$1/justfile.project" <<'EOF'
# SENTINEL-877 pre-0.4.0 consumer recipes (no base recipes)
project := "consumer877"

[group('info')]
info:
    @echo "Project: {{ project }}"
EOF
}

@test "upgrade appends missing CI-contract recipes to a preserved justfile.project (#877)" {
    real_just="$(command -v just)"
    ws="$BATS_TEST_TMPDIR/e2e-877-repair"
    mkdir -p "$ws"
    _pre040_project_justfile "$ws"
    run _upgrade both "$ws"
    assert_success
    # consumer content is preserved, not overwritten
    run grep -q 'SENTINEL-877' "$ws/justfile.project"
    assert_success
    # every CI-contract recipe resolves after the upgrade
    for r in lint format precommit test test-cov sync update; do
        run bash -c "cd '$ws' && '$real_just' --show $r"
        assert_success
    done
}

@test "justfile.project repair keeps customized recipes and is idempotent (#877)" {
    real_just="$(command -v just)"
    ws="$BATS_TEST_TMPDIR/e2e-877-idem"
    mkdir -p "$ws"
    _pre040_project_justfile "$ws"
    cat >> "$ws/justfile.project" <<'EOF'

# consumer-customized test runner
test *args:
    @echo "SENTINEL-877-custom-test"
EOF
    run _upgrade both "$ws"
    assert_success
    run _upgrade both "$ws"
    assert_success
    # still parses (a duplicate append would be a just parse error)...
    run bash -c "cd '$ws' && '$real_just' --list"
    assert_success
    # ...the customized recipe wins over the template one...
    run bash -c "cd '$ws' && '$real_just' --show test"
    assert_output --partial 'SENTINEL-877-custom-test'
    # ...and each appended recipe appears exactly once
    run bash -c "grep -Ec '^sync[ :]' '$ws/justfile.project'"
    assert_output "1"
}

@test "repair skips with a warning when the justfile graph does not parse (#877)" {
    # A syntax error in the preserved justfile.project makes `just --show`
    # fail for EVERY recipe, so the probe would misread all of them as
    # missing and append duplicates on each --force run — turning a fixable
    # parse error into hard "recipe redefined" failures. The repair must
    # detect the broken graph, warn, and skip all appends (non-fatally).
    ws="$BATS_TEST_TMPDIR/e2e-877-broken"
    mkdir -p "$ws"
    cat > "$ws/justfile.project" <<'EOF'
# SENTINEL-877 broken consumer file: defines sync but has a syntax error
sync:
    @echo "SENTINEL-877-consumer-sync"

this line is not valid justfile syntax
EOF
    run _upgrade both "$ws"
    assert_success
    assert_output --partial 'skipping base-recipe repair'
    run _upgrade both "$ws"
    assert_success
    # nothing was appended: sync still defined exactly once, no repair banner
    run bash -c "grep -Ec '^sync[ :]' '$ws/justfile.project'"
    assert_output "1"
    run grep -q 'BASE RECIPES appended' "$ws/justfile.project"
    assert_failure
}

@test "upgrade removes the retired .devcontainer/justfile.base (#877)" {
    ws="$BATS_TEST_TMPDIR/e2e-877-stale"
    mkdir -p "$ws/.devcontainer"
    printf '# retired 0.3.x base recipes\n' >"$ws/.devcontainer/justfile.base"
    run _upgrade both "$ws"
    assert_success
    run test -e "$ws/.devcontainer/justfile.base"
    assert_failure
}

@test "direnv-mode upgrade leaves a pre-existing .devcontainer untouched, incl. justfile.base (#877)" {
    # A consumer-owned .devcontainer/ is never modified in direnv mode (#738);
    # the stale-file cleanup must respect that boundary.
    ws="$BATS_TEST_TMPDIR/e2e-877-direnv"
    mkdir -p "$ws/.devcontainer"
    printf '# consumer-owned devcontainer file\n' >"$ws/.devcontainer/justfile.base"
    run _upgrade direnv "$ws"
    assert_success
    run test -f "$ws/.devcontainer/justfile.base"
    assert_success
}

@test "init-workspace verifies the root justfile scaffold import block (#877)" {
    # One field consumer (talys) ended up with a root justfile carrying no
    # `import?` lines at all, so even present recipes were unreachable. The
    # script must check for the scaffold import block and warn when absent.
    run grep -F "import? 'justfile.project'" "$INIT_WORKSPACE_SH"
    assert_success
}

# ── upgrade must not clobber a customized .pre-commit-config.yaml (#878) ──────
# The scaffold upgrade replaced the consumer's .pre-commit-config.yaml
# wholesale, silently dropping the repo-specific global `exclude:` block and
# per-hook `exclude:` keys (hyrr: the hook suite then "fixed" ~45 physics data
# files it must never touch, and detect-private-key false-flagged a file with
# PEM marker literals). Like justfile.project (#877), the consumer owns the
# file: it is preserved on upgrade, the upgrade prints a diff against the
# template so hook-stack evolution stays visible, and a prek parse gate warns
# when the preserved config would break every commit in the new image.

# A consumer .pre-commit-config.yaml: global + per-hook excludes (hyrr shape).
_custom_precommit_config() {
    cat > "$1/.pre-commit-config.yaml" <<'EOF'
# SENTINEL-878 consumer hook config
exclude: ^data/stopping/|\.dat$
repos:
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: cef0300fd0fc4d2a87a85fa2093c6b283ea36f4b  # v5.0.0
    hooks:
      - id: detect-private-key
        exclude: ^worker/src/index\.ts$
EOF
}

@test "upgrade preserves a customized .pre-commit-config.yaml (#878)" {
    ws="$BATS_TEST_TMPDIR/e2e-878-preserve"
    mkdir -p "$ws"
    _custom_precommit_config "$ws"
    run _upgrade both "$ws"
    assert_success
    # the consumer file survives verbatim: global exclude + per-hook exclude
    run grep -q 'SENTINEL-878' "$ws/.pre-commit-config.yaml"
    assert_success
    run grep -q '^exclude: \^data/stopping/' "$ws/.pre-commit-config.yaml"
    assert_success
    run grep -q 'worker/src/index' "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "upgrade prints a template diff hint for a preserved .pre-commit-config.yaml (#878)" {
    ws="$BATS_TEST_TMPDIR/e2e-878-diff"
    mkdir -p "$ws"
    _custom_precommit_config "$ws"
    run _upgrade both "$ws"
    assert_success
    assert_output --partial 'Preserved .pre-commit-config.yaml differs from the template'
    # the hint shows template evolution the preserved file lacks
    assert_output --partial 'default_language_version'
}

@test "no .pre-commit-config.yaml diff hint when it matches the template (#878)" {
    # Fresh scaffold delivers the template file; re-running the upgrade must
    # stay silent (no spurious warning on every upgrade of a stock consumer).
    ws="$BATS_TEST_TMPDIR/e2e-878-stock"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run _upgrade both "$ws"
    assert_success
    refute_output --partial 'Preserved .pre-commit-config.yaml differs from the template'
}

@test "upgrade warns when the preserved .pre-commit-config.yaml does not validate (#878)" {
    # A preserved config prek cannot load breaks every commit in the new
    # image; the upgrade must warn loudly — and stay non-fatal (#877 parse
    # gate precedent).
    ws="$BATS_TEST_TMPDIR/e2e-878-invalid"
    mkdir -p "$ws"
    cat > "$ws/.pre-commit-config.yaml" <<'EOF'
# SENTINEL-878 broken consumer config
repos: this-is-not-a-repo-list
EOF
    run _upgrade both "$ws"
    assert_success
    assert_output --partial 'does not validate'
    # and the broken file is still preserved, not clobbered
    run grep -q 'SENTINEL-878' "$ws/.pre-commit-config.yaml"
    assert_success
}

# ── upgrade must flag preserved files still invoking `pre-commit` (#881) ──────
# The 0.4.0 image ships `prek` only (#778); a one-cycle `pre-commit` shim
# covers 0.4.x. Preserved consumer files (justfile.project recipes, extra
# .githooks scripts, .pre-commit-config.yaml entries) that still invoke the
# retired binary would otherwise exit 127 at first use — the upgrade must
# scan them and warn with file:line, non-fatally (#877/#878 precedent).

@test "upgrade warns file:line when preserved files still invoke pre-commit (#881)" {
    ws="$BATS_TEST_TMPDIR/e2e-881-hit"
    mkdir -p "$ws/.githooks"
    # vault shape: preserved recipe calls the retired binary
    cat > "$ws/justfile.project" <<'EOF'
# SENTINEL-881 consumer recipes
sync:
    uv sync

precommit:
    uv run pre-commit run --all-files

test:
    @echo test
EOF
    # consumer-owned hook outside the template set survives the rsync
    cat > "$ws/.githooks/pre-push" <<'EOF'
#!/bin/bash
pre-commit run --all-files
EOF
    chmod +x "$ws/.githooks/pre-push"
    run _upgrade both "$ws"
    assert_success
    assert_output --partial "retired 'pre-commit' binary"
    # file:line listing for both surfaces
    assert_output --regexp 'justfile\.project:[0-9]+'
    assert_output --regexp '\.githooks/pre-push:[0-9]+'
    # points at the migration doc and the drop-in runner
    assert_output --partial 'MIGRATION.md'
    assert_output --partial 'prek'
}

@test "no pre-commit-reference warning on a stock scaffold (#881)" {
    ws="$BATS_TEST_TMPDIR/e2e-881-stock"
    mkdir -p "$ws"
    run _upgrade both "$ws"
    assert_success
    refute_output --partial "retired 'pre-commit' binary"
    run _upgrade both "$ws"
    assert_success
    refute_output --partial "retired 'pre-commit' binary"
}

@test "pre-commit scan skips filenames, repo URLs, stage names, prek (#881)" {
    # False-positive guard: none of these are invocations of the retired
    # binary — the config filename, pre-commit-hooks repo URLs, YAML stage
    # names, comments, and the prek runner itself must not trip the warning.
    ws="$BATS_TEST_TMPDIR/e2e-881-clean"
    mkdir -p "$ws"
    cat > "$ws/.pre-commit-config.yaml" <<'EOF'
# SENTINEL-881 clean consumer config: mentions .pre-commit-config.yaml
default_stages: [pre-commit]
repos:
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: cef0300fd0fc4d2a87a85fa2093c6b283ea36f4b  # v5.0.0
    hooks:
      - id: end-of-file-fixer
        stages:
          - pre-commit
EOF
    cat > "$ws/justfile.project" <<'EOF'
# SENTINEL-881 clean consumer recipes (see https://pre-commit.com)
sync:
    uv sync

precommit:
    prek run --all-files

test:
    @echo test
EOF
    run _upgrade both "$ws"
    assert_success
    refute_output --partial "retired 'pre-commit' binary"
}

# ── known-bad blocks in a preserved .pre-commit-config.yaml (#1652) ───────────
# A preserved file never receives template evolution (#878) — which is right for
# a consumer's `exclude:` patterns and wrong for a hook FIX: the repos carrying
# the broken block are exactly the ones the fix never reaches. The pre-#1170
# `jackdewinter/pymarkdown` hook is the case in point. Its `language: python`
# venv builds on prek's own base interpreter while the flake toolchain's
# pymarkdownlnt targets `default_language_version`, so the C-extension import
# fails at first use and breaks `just precommit`, markdown commits, and the
# devkit-upgrade commit step alike — invisibly, until someone enters the new
# shell. The scaffold therefore scans the preserved file against a table of
# known-bad blocks and warns with file:line, plus one machine-readable
# `preserved-hook-drift:` line on stdout that devkit-upgrade.yml lifts into the
# adoption PR body (the `flake-bump:` channel, #1497).

# A consumer .pre-commit-config.yaml carrying the pre-#1170 pymarkdown hook.
_stale_pymarkdown_config() {
    cat > "$1/.pre-commit-config.yaml" <<'EOF'
# SENTINEL-1652 consumer hook config (pre-#1170 shape)
exclude: ^docs/generated/
repos:
  - repo: https://github.com/jackdewinter/pymarkdown
    rev: 8f8c2f2b0a6b4b0d9d3f6a1a0c4e2d7b9e5a1c3d  # v0.9.29
    hooks:
      - id: pymarkdown
        args: ["-c", ".pymarkdown", "fix"]
EOF
}

@test "upgrade warns file:line for the pre-#1170 pymarkdown hook (#1652)" {
    ws="$BATS_TEST_TMPDIR/e2e-1652-hit"
    mkdir -p "$ws"
    _stale_pymarkdown_config "$ws"
    run _upgrade both "$ws"
    assert_success
    # human warning: what is wrong, where, and what to replace it with
    assert_output --partial 'the template retired'
    assert_output --regexp '\.pre-commit-config\.yaml:[0-9]+'
    assert_output --partial 'language: system'
    assert_output --partial 'MIGRATION.md'
    # machine line for devkit-upgrade.yml to lift into the adoption PR body
    assert_output --partial 'preserved-hook-drift: pymarkdown-pre-1170'
    # the file stays the consumer's: warned about, never rewritten
    run grep -q 'SENTINEL-1652' "$ws/.pre-commit-config.yaml"
    assert_success
    run grep -q 'jackdewinter/pymarkdown' "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "the drift marker rides stdout, the warning stderr (#1652)" {
    # The channel depends on the split: devkit-upgrade.yml captures STDOUT only
    # (`install.sh … | tee install.log`) and greps the marker out of that log,
    # while the human warning rides stderr like every other preserved-file
    # guard. Merged into one stream (bats\' default `run`) the two are
    # indistinguishable, so pin them apart.
    ws="$BATS_TEST_TMPDIR/e2e-1652-streams"
    mkdir -p "$ws"
    _stale_pymarkdown_config "$ws"
    run --separate-stderr _upgrade both "$ws"
    assert_success
    assert_output --partial 'preserved-hook-drift: pymarkdown-pre-1170'
    [[ "$stderr" == *"the template retired"* ]]
    [[ "$stderr" != *"preserved-hook-drift:"* ]]
}

@test "the known-bad scan sees a quoted repo URL (#1652)" {
    # Quoting a `repo:` URL is unusual but legal YAML — and a consumer whose
    # config quotes it is no less broken.
    ws="$BATS_TEST_TMPDIR/e2e-1652-quoted"
    mkdir -p "$ws"
    cat > "$ws/.pre-commit-config.yaml" <<'EOF'
# SENTINEL-1652 quoted consumer config
repos:
  - repo: "https://github.com/jackdewinter/pymarkdown"
    rev: 8f8c2f2b0a6b4b0d9d3f6a1a0c4e2d7b9e5a1c3d  # v0.9.29
    hooks:
      - id: pymarkdown
EOF
    run _upgrade both "$ws"
    assert_success
    assert_output --partial 'preserved-hook-drift: pymarkdown-pre-1170'
}

@test "no known-bad hook warning on a stock scaffold (#1652)" {
    # The template ships the fixed hook, so a stock consumer must stay silent —
    # on the first scaffold and on every later upgrade of the preserved copy.
    ws="$BATS_TEST_TMPDIR/e2e-1652-stock"
    mkdir -p "$ws"
    run _upgrade both "$ws"
    assert_success
    refute_output --partial 'preserved-hook-drift:'
    run _upgrade both "$ws"
    assert_success
    refute_output --partial 'preserved-hook-drift:'
}

@test "the known-bad scan skips comments and the migrated hook (#1652)" {
    # False-positive guard: a consumer who already folded #1170 in keeps a
    # `language: system` hook, and a comment may still name the retired repo.
    # Neither is a hit.
    ws="$BATS_TEST_TMPDIR/e2e-1652-clean"
    mkdir -p "$ws"
    cat > "$ws/.pre-commit-config.yaml" <<'EOF'
# SENTINEL-1652 clean consumer config
# migrated off repo: https://github.com/jackdewinter/pymarkdown (see #1170)
default_language_version:
  python: python3.14
repos:
  - repo: local
    hooks:
      - id: pymarkdown
        name: pymarkdown
        entry: pymarkdown
        language: system
        types: [markdown]
        args: ["-c", ".pymarkdown", "fix"]
EOF
    run _upgrade both "$ws"
    assert_success
    refute_output --partial 'preserved-hook-drift:'
}

@test "--preview surfaces the known-bad preserved hook (#1652)" {
    # The preflight preview is where a consumer looks BEFORE upgrading; the scan
    # reads the preserved file, which the copy never touches, so the preview can
    # report it truthfully and side-effect-free.
    ws="$BATS_TEST_TMPDIR/e2e-1652-preview"
    mkdir -p "$ws"
    _stale_pymarkdown_config "$ws"
    run _preview "$ws" --mode both
    assert_success
    assert_output --partial 'preserved-hook-drift: pymarkdown-pre-1170'
    assert_output --partial 'Preview complete'
    run grep -q 'jackdewinter/pymarkdown' "$ws/.pre-commit-config.yaml"
    assert_success
}

# ── preserved-file diff preview must use git, not diff(1) (#916) ──────────────
# The image ships git but no diff(1)/cmp(1); the #878 preview called `diff`,
# which prints "diff: command not found" and an empty box in-container. Render
# the divergence with `git diff --no-index` (its --quiet form gates the block;
# --no-index exits 1 when files differ, which is the expected signal).

@test "preserved-file diff preview never calls diff(1)/cmp(1) (#916)" {
    # No bare diff(1) short-flag or cmp(1) invocation survives (both absent
    # from the image); the sanctioned `git diff --no-index` path is proven by
    # the rendered-content e2e test below.
    run grep -nE '(^|[[:space:]])diff -[a-z]|(^|[[:space:]])cmp[[:space:]]' "$INIT_WORKSPACE_SH"
    assert_failure
}

@test "preserved .pre-commit-config.yaml diff preview renders real content, not 'command not found' (#916)" {
    ws="$BATS_TEST_TMPDIR/e2e-916-gitdiff"
    mkdir -p "$ws"
    _custom_precommit_config "$ws"
    run _upgrade both "$ws"
    assert_success
    refute_output --partial 'command not found'
    assert_output --partial 'Preserved .pre-commit-config.yaml differs from the template'
    # a real hunk line from the template the preserved file lacks
    assert_output --partial 'default_language_version'
}

# ── preserved diff must survive a foreign/broken .git in the cwd (#1197) ──────
# When init-workspace.sh runs via a bare `podman run -v <worktree>:/workspace`
# and the mounted workspace is a git WORKTREE, its `.git` is a FILE pointing at
# `gitdir: <path outside the mount>`. In-container git discovers that `.git`
# from the cwd, fails to resolve the gitdir, and `git diff --no-index` aborts
# with `fatal: not a git repository: (null)` BEFORE diffing — swallowed by
# `|| true`, so the operator lost the preserved-file divergence and the log
# gained a `fatal:` line per file. The no-index diff needs no repo, so it must
# ignore repo discovery entirely.

@test "preserved diff survives a foreign-git worktree cwd (#1197)" {
    ws="$BATS_TEST_TMPDIR/e2e-1197-worktree"
    mkdir -p "$ws"
    # Simulate a worktree whose real gitdir is unreachable (outside the mount).
    printf 'gitdir: /nonexistent/path/outside\n' >"$ws/.git"
    _custom_precommit_config "$ws"
    # Run with cwd INSIDE the workspace so git discovers the broken `.git`.
    # Stub uv AND just (like _scaffold): the trailing sync step is a fast no-op,
    # and stubbing just keeps just's own `git rev-parse` (an out-of-scope code
    # path) from muddying the assertion — the only git call left is the
    # preserved-template diff under test.
    local stub="$BATS_TEST_TMPDIR/stub-1197"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/uv"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/uv" "$stub/just"
    run env -C "$ws" PATH="$stub:$PATH" \
        TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts --mode both
    assert_success
    # The broken-repo abort must never surface...
    refute_output --partial 'fatal:'
    refute_output --partial 'not a git repository'
    # ...and the divergence diff is still produced.
    assert_output --partial 'Preserved .pre-commit-config.yaml differs from the template'
    assert_output --partial 'default_language_version'
}

# ── preserved diff must dereference a symlinked template file (#1349) ─────────
# In the shipped image the devkit assets are /nix/store SYMLINKS, so
# `git diff --no-index <template-link> <consumer-file>` compares the LINK
# against a regular file: git renders a typechange (deleted mode 120000 /
# new file 100644) whose only "content" is the store path the link points at,
# and the operator never sees the template evolution the preview exists for.
# Observed live on the vig-os/scitadel 0.3.3 -> 1.6.0 migration. The template
# side must be dereferenced so the diff compares CONTENT.

@test "preserved diff dereferences a symlinked template file (#1349)" {
    ws="$BATS_TEST_TMPDIR/e2e-1349-ws"
    tpl="$BATS_TEST_TMPDIR/e2e-1349-tpl"
    store="$BATS_TEST_TMPDIR/e2e-1349-store"
    mkdir -p "$ws" "$store"
    # Image-shaped template tree: a copy of the real one whose preserved file
    # is a symlink to content living elsewhere (stand-in for /nix/store).
    cp -a "$PROJECT_ROOT/assets/workspace" "$tpl"
    cat > "$store/pre-commit-config.yaml" <<'EOF'
# SENTINEL-1349 template hook config
default_language_version:
    python: python3.12
repos: []
EOF
    ln -sfn "$store/pre-commit-config.yaml" "$tpl/.pre-commit-config.yaml"
    _custom_precommit_config "$ws"
    local stub="$BATS_TEST_TMPDIR/stub-1349"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/uv"
    chmod +x "$stub/uv"
    run env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$tpl" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts --mode both
    assert_success
    assert_output --partial 'Preserved .pre-commit-config.yaml differs from the template'
    # the template CONTENT is what shows...
    assert_output --partial 'SENTINEL-1349 template hook config'
    assert_output --partial 'default_language_version'
    # ...not a typechange rendering the link target as the whole diff.
    refute_output --partial '120000'
    refute_output --partial "$store/pre-commit-config.yaml"
}

# ── upgrade must preserve a customized .typos.toml, no dual configs (#913) ────
# The typos hook reads a project's spell-check exceptions; a consumer curates
# repo-specific extend-words/extend-exclude that a template overwrite silently
# destroyed (their lint then flags legitimate domain terms). Preserve it like
# .pre-commit-config.yaml (#878) and print the template diff. The `typos` tool
# also reads the legacy `_typos.toml`, so a consumer carrying that must NOT also
# receive the template `.typos.toml` — two active configs would collide.

@test "upgrade with a legacy _typos.toml does not leave dual typos configs (#913)" {
    # vault scenario: consumer carries _typos.toml and no .typos.toml. Shipping
    # the template .typos.toml alongside it would give two active configs.
    ws="$BATS_TEST_TMPDIR/e2e-913-legacy"
    mkdir -p "$ws"
    printf '# SENTINEL-913 legacy typos config\n[default.extend-words]\nmyterm = "myterm"\n' \
        >"$ws/_typos.toml"
    run _upgrade both "$ws"
    assert_success
    # legacy config preserved verbatim
    run grep -q 'SENTINEL-913' "$ws/_typos.toml"
    assert_success
    # template .typos.toml NOT shipped -> single active config
    run test -e "$ws/.typos.toml"
    assert_failure
}

@test "--preview does not list template .typos.toml as ADDED under a legacy _typos.toml (#1196)" {
    # Regression (#1196): the real copy rsync-excludes the
    # template .typos.toml when the consumer carries _typos.toml (and no
    # .typos.toml), yet --preview reported it as ADDED — advertising a file the
    # upgrade then silently skips. Preview must mirror the copy's exclude set.
    ws="$BATS_TEST_TMPDIR/e2e-1196-preview-typos"
    mkdir -p "$ws"
    printf '# SENTINEL-1196 legacy typos config\n' >"$ws/_typos.toml"
    run _preview "$ws" --mode both
    assert_success
    # the copy skips template .typos.toml here, so preview must not add it
    refute_output --partial "+  .typos.toml"
}

# ── the undotted `typos.toml` spelling gets the same guard as _typos.toml (#1280) ─
# The `typos` tool reads .typos.toml, _typos.toml AND undotted typos.toml. The
# #913 guard only covered _typos.toml; a consumer carrying undotted typos.toml
# (and no .typos.toml) still received the template .typos.toml alongside it,
# leaving two active configs (the curated allowlist silently shadowed). Treat
# undotted typos.toml exactly like the legacy _typos.toml case.

@test "upgrade with an undotted typos.toml does not leave dual typos configs (#1280)" {
    # consumer carries typos.toml and no .typos.toml. Shipping the template
    # .typos.toml alongside it would give two active configs.
    ws="$BATS_TEST_TMPDIR/e2e-1280-undotted"
    mkdir -p "$ws"
    printf '# SENTINEL-1280 undotted typos config\n[default.extend-words]\nmyterm = "myterm"\n' \
        >"$ws/typos.toml"
    run _upgrade both "$ws"
    assert_success
    # undotted config preserved verbatim
    run grep -q 'SENTINEL-1280' "$ws/typos.toml"
    assert_success
    # template .typos.toml NOT shipped -> single active config
    run test -e "$ws/.typos.toml"
    assert_failure
}

@test "--preview does not list template .typos.toml as ADDED under an undotted typos.toml (#1280)" {
    # Preview must mirror the copy's exclude set: the real copy skips the
    # template .typos.toml when the consumer carries undotted typos.toml (and no
    # .typos.toml), so --preview must not advertise it as ADDED.
    ws="$BATS_TEST_TMPDIR/e2e-1280-preview-undotted"
    mkdir -p "$ws"
    printf '# SENTINEL-1280 undotted typos config\n' >"$ws/typos.toml"
    run _preview "$ws" --mode both
    assert_success
    refute_output --partial "+  .typos.toml"
}

@test "upgrade surface message names the undotted typos.toml (#1280)" {
    # The otherwise-silent skip is surfaced so the consumer knows their undotted
    # typos.toml stands as the single config.
    ws="$BATS_TEST_TMPDIR/e2e-1280-message"
    mkdir -p "$ws"
    printf '# SENTINEL-1280 undotted typos config\n' >"$ws/typos.toml"
    run _upgrade both "$ws"
    assert_success
    assert_output --partial 'typos.toml'
    assert_output --partial 'not shipping template .typos.toml'
    assert_output --partial '#1280'
}

@test "upgrade with BOTH typos.toml and .typos.toml preserves .typos.toml, no misfire (#1280)" {
    # When a curated .typos.toml IS present it takes precedence: it is preserved
    # via the preserve list (#913) and the undotted-file exclusion must not
    # misfire (the guard is gated on .typos.toml being absent).
    ws="$BATS_TEST_TMPDIR/e2e-1280-combo"
    mkdir -p "$ws"
    printf '# SENTINEL-1280-DOTTED curated typos config\n' >"$ws/.typos.toml"
    printf '# SENTINEL-1280-UNDOTTED stale typos config\n' >"$ws/typos.toml"
    run _upgrade both "$ws"
    assert_success
    # curated .typos.toml preserved verbatim (preserve-list path)
    run grep -q 'SENTINEL-1280-DOTTED' "$ws/.typos.toml"
    assert_success
    # the undotted-file exclusion did not misfire
    refute_output --partial 'not shipping template .typos.toml'
}

# ── upgrade must preserve customized consumer-owned configs ──────────────────
# Same class across incidents #913 (.typos.toml), #1099 (.yamllint,
# .pymarkdown.config.md, .pymarkdown), #1054 (justfile.local) and #1092
# (.gitignore.project): fully-managed scaffold files a consumer legitimately
# customizes. A template overwrite silently destroyed those edits. Each file is
# preserved on upgrade, and (where a template counterpart ships rules) the
# template diff is printed so hook-rule evolution stays visible. Table-driven:
# one _upgrade per file, the echoed file name attributes any failure.

# Seed $ws/$file with sentinel consumer content ("custom") or a minimal stub
# lacking the template's rules ("minimal").
_seed_preserved_config() {
    local ws="$1" file="$2" kind="$3"
    case "$file:$kind" in
        .typos.toml:custom)
            printf '# SENTINEL consumer typos config\n[default.extend-words]\nfoo = "foo"\n' ;;
        .typos.toml:minimal)
            printf '# SENTINEL minimal consumer typos config\n' ;;
        .yamllint:custom)
            printf '# SENTINEL consumer yamllint config\nrules:\n  line-length: enable\n' ;;
        .yamllint:minimal)
            printf '# SENTINEL minimal consumer yamllint config\n' ;;
        .pymarkdown.config.md:custom)
            printf '# SENTINEL consumer pymarkdown notes\n\nMy repo-specific rules.\n' ;;
        .pymarkdown.config.md:minimal)
            printf '# SENTINEL minimal consumer pymarkdown notes\n' ;;
        .pymarkdown:custom)
            printf '{ "SENTINEL": true, "plugins": { "md013": { "line_length": 999 } } }\n' ;;
        .pymarkdown:minimal)
            printf '{ "SENTINEL": true }\n' ;;
        justfile.local:custom)
            printf '# SENTINEL personal recipes\nmy-local:\n\t@echo mine\n' ;;
        .gitignore.project:custom)
            printf '# SENTINEL consumer root ignores\n/scratch-local/\n' ;;
    esac >"$ws/$file"
}

@test "upgrade preserves customized consumer configs (#913, #1099, #1054, #1092)" {
    local files=(.typos.toml .yamllint .pymarkdown.config.md .pymarkdown
        justfile.local .gitignore.project)
    for file in "${files[@]}"; do
        echo "file: $file"
        ws="$BATS_TEST_TMPDIR/e2e-preserve-${file//[^a-zA-Z0-9]/_}"
        mkdir -p "$ws"
        _seed_preserved_config "$ws" "$file" custom
        run _upgrade both "$ws"
        assert_success
        run grep -q 'SENTINEL' "$ws/$file"
        assert_success
    done
}

@test "upgrade prints a template diff hint for preserved configs (#913, #1099)" {
    # file:template-marker table — a template rule the minimal consumer copy
    # lacks must show in the rendered diff.
    local table=(
        '.typos.toml:unexcepted'
        '.yamllint:comments-indentation'
        '.pymarkdown.config.md:MD013'
        '.pymarkdown:siblings_only'
    )
    for entry in "${table[@]}"; do
        file="${entry%%:*}"
        marker="${entry#*:}"
        echo "file: $file marker: $marker"
        ws="$BATS_TEST_TMPDIR/e2e-diffhint-${file//[^a-zA-Z0-9]/_}"
        mkdir -p "$ws"
        _seed_preserved_config "$ws" "$file" minimal
        run _upgrade both "$ws"
        assert_success
        refute_output --partial 'command not found'
        assert_output --partial "Preserved $file differs from the template"
        assert_output --partial "$marker"
    done
}

# ── pre-commit reference scan must cover preserved workflows (#916) ────────────
# The #881 scan only looked at justfile.project and .githooks/, but a consumer
# CI workflow that still invokes the retired `pre-commit` binary breaks the same
# way. Extend the scan to preserved .github/workflows/*.yml. A YAML `name:` step
# description or a comment mention must NOT be flagged; only real invocations.

@test "pre-commit scan flags a real invocation in a consumer workflow (#916)" {
    ws="$BATS_TEST_TMPDIR/e2e-916-workflow-hit"
    mkdir -p "$ws/.github/workflows"
    # consumer-owned workflow (not in the template set) survives the rsync
    cat > "$ws/.github/workflows/consumer-ci.yml" <<'EOF'
name: Consumer CI
on: [push]
jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      # pre-commit MENTIONONLY: migrate to prek before 0.5
      - name: Run pre-commit hooks
        run: uv run pre-commit run --all-files
EOF
    run _upgrade both "$ws"
    assert_success
    assert_output --partial "retired 'pre-commit' binary"
    # the real invocation line is flagged with file:line
    assert_output --regexp '\.github/workflows/consumer-ci\.yml:[0-9]+'
    # neither the comment mention nor the step `name:` description is flagged
    refute_output --partial 'MENTIONONLY'
    refute_output --partial 'Run pre-commit hooks'
}

@test "no pre-commit warning for a workflow that only mentions it (#916)" {
    ws="$BATS_TEST_TMPDIR/e2e-916-workflow-clean"
    mkdir -p "$ws/.github/workflows"
    cat > "$ws/.github/workflows/consumer-clean.yml" <<'EOF'
name: Consumer CI
on: [push]
jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      # pre-commit was replaced by prek
      - name: Run pre-commit hooks
        run: uv run prek run --all-files
EOF
    run _upgrade both "$ws"
    assert_success
    refute_output --partial "retired 'pre-commit' binary"
}

# ── origin must resolve before any filesystem mutation (#916) ─────────────────
# Under --no-prompts, the GITHUB_REPOSITORY resolution ran AFTER the rsync copy,
# so an abort left a half-scaffolded tree behind. Resolve (and validate) the
# origin BEFORE the first filesystem mutation so a failure leaves the workspace
# untouched.

@test "no-prompts without a derivable origin aborts before mutating the workspace (#916)" {
    ws="$BATS_TEST_TMPDIR/e2e-916-no-origin"
    mkdir -p "$ws"
    # no .git origin and GITHUB_REPOSITORY unset (cleared: CI may export it)
    run env -u GITHUB_REPOSITORY \
        TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=probe \
        bash "$INIT_WORKSPACE_SH" --no-prompts --mode both
    assert_failure
    assert_output --partial 'GITHUB_REPOSITORY is required'
    # the workspace was never scaffolded: still empty (no template files copied)
    run bash -c "ls -A '$ws'"
    assert_output ""
}

# ── --preview: report-only upgrade preview (#886) ─────────────────────────────
# `--preview` runs the existing conflict-report machinery (OVERWRITTEN /
# PRESERVED), extended with the mode-prune DELETED listing and the ADDED
# listing, then exits 0 before mutating anything. install.sh forwards it; a
# preview is by definition of an upgrade, so it must ride the --force report
# path without requiring --force.

# Run the real script in preview mode against workspace $1 (extra args pass
# through, e.g. --mode). `uv` is stubbed like _upgrade for consistency; a
# correct preview never reaches the `just sync` step anyway.
_preview() {
    local ws="$1"
    shift
    local stub="$BATS_TEST_TMPDIR/stub-uv-886"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/uv"
    chmod +x "$stub/uv"
    env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --preview --no-prompts "$@"
}

@test "init-workspace --preview exits 0 and prints the file report (#886)" {
    ws="$BATS_TEST_TMPDIR/e2e-886-report"
    mkdir -p "$ws"
    _clone_shared both "$ws"
    run _preview "$ws" --mode both
    assert_success
    assert_output --partial "OVERWRITTEN"
    assert_output --partial "PRESERVED"
    assert_output --partial "Preview complete"
}

@test "init-workspace --preview leaves the tree byte-identical (#886)" {
    ws="$BATS_TEST_TMPDIR/e2e-886-intact"
    mkdir -p "$ws"
    _clone_shared both "$ws"
    cp -a "$ws" "$ws.before"
    run _preview "$ws" --mode both
    assert_success
    run diff -r "$ws" "$ws.before"
    assert_success
}

@test "init-workspace --preview lists prune deletions without deleting (#886)" {
    # The retired .devcontainer/justfile.base is removed on a real upgrade
    # (#877); the preview must list it as DELETED and leave it in place.
    ws="$BATS_TEST_TMPDIR/e2e-886-deletions"
    mkdir -p "$ws/.devcontainer"
    printf '# retired 0.3.x base recipes\n' >"$ws/.devcontainer/justfile.base"
    run _preview "$ws" --mode both
    assert_success
    assert_output --partial "DELETED"
    assert_output --partial ".devcontainer/justfile.base"
    run test -f "$ws/.devcontainer/justfile.base"
    assert_success
}

@test "init-workspace --preview lists the direnv-mode .devcontainer prune (#886)" {
    # direnv mode prunes a .devcontainer/ that did not pre-exist with content
    # (#738); the preview must list the removal and leave the dir in place.
    ws="$BATS_TEST_TMPDIR/e2e-886-direnv-prune"
    mkdir -p "$ws/.devcontainer"
    run _preview "$ws" --mode direnv
    assert_success
    assert_output --partial "DELETED"
    assert_output --partial ".devcontainer/"
    run test -d "$ws/.devcontainer"
    assert_success
}

@test "init-workspace --preview works without --force on a populated tree (#886)" {
    # install.sh forwards --preview on its own; the preview must not trip the
    # "Workspace is not empty" refusal nor require an explicit --force.
    ws="$BATS_TEST_TMPDIR/e2e-886-no-force"
    mkdir -p "$ws"
    _clone_shared both "$ws"
    run _preview "$ws" --mode both
    assert_success
    refute_output --partial "Workspace is not empty"
}

@test "init-workspace --preview lists template files new to the tree as ADDED (#886)" {
    ws="$BATS_TEST_TMPDIR/e2e-886-added"
    mkdir -p "$ws"
    _clone_shared both "$ws"
    rm "$ws/justfile"
    run _preview "$ws" --mode both
    assert_success
    assert_output --partial "ADDED"
    assert_output --partial "justfile"
    # ...and the preview did not scaffold it back
    run test -e "$ws/justfile"
    assert_failure
}

# ── .vig-os project manifest (#885) ───────────────────────────────────────────
# .vig-os is the project's declarative manifest: the delivery mode and the
# project identity (short name, org, GitHub repo) are persisted on every
# (re)scaffold and read back before prompting — precedence flag/env > .vig-os >
# prompt/default — so a manifest-bearing repo upgrades with `--force` and no
# mode/identity flags while keeping its shape and names. `DEVKIT_MODULES` is
# reserved for the capability-module declaration (#884) and survives upgrades.

# Re-run the real script as an upgrade with NO mode/identity flags or env:
# everything must resolve from the workspace's own .vig-os manifest.
_upgrade_no_flags() {
    local ws="$1"
    local stub="$BATS_TEST_TMPDIR/stub-bin-885"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/just"
    env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace" \
        WORKSPACE_DIR="$ws" \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts
}

@test "template .vig-os carries the manifest key set (#885)" {
    for key in DEVKIT_VERSION DEVKIT_MODE DEVKIT_PROJECT DEVKIT_ORG \
        DEVKIT_REPO DEVKIT_MODULES; do
        run grep -E "^${key}=" "$TEMPLATE_DIR/.vig-os"
        assert_success
    done
}

@test "template .vig-os ships no baked-in delivery mode (#885)" {
    # The template value lands verbatim in the consumer's .vig-os between the
    # rsync overwrite and the resolved write-back. A non-empty DEVKIT_MODE in
    # that window is a mode nobody chose: an abort inside it would persist the
    # template's mode and legitimize a reshape on the next run. Empty is
    # treated as unset by every parser, so ship it empty.
    run grep -x 'DEVKIT_MODE=' "$TEMPLATE_DIR/.vig-os"
    assert_success
}

@test "fresh scaffold persists resolved mode and identity in .vig-os (#885)" {
    ws="$BATS_TEST_TMPDIR/e2e-885-writeback"
    mkdir -p "$ws"
    run _clone_shared direnv "$ws"
    assert_success
    run grep -x 'DEVKIT_MODE=direnv' "$ws/.vig-os"
    assert_success
    run grep -x 'DEVKIT_PROJECT=testproj' "$ws/.vig-os"
    assert_success
    # _scaffold sets no ORG_NAME, so the org is derived from the
    # GITHUB_REPOSITORY owner segment (test/repo -> test), #954.
    run grep -x 'DEVKIT_ORG=test' "$ws/.vig-os"
    assert_success
    run grep -x 'DEVKIT_REPO=test/repo' "$ws/.vig-os"
    assert_success
}

# ── imageless --no-prompts must not default the org to a bogus literal (#954) ─
# On --no-prompts with no ORG_NAME env and no manifest DEVKIT_ORG, ORG_NAME
# defaulted to the hardcoded literal "vigOS/devc" — a bogus org (contains '/')
# that gets sed-substituted into {{ORG_NAME}} in generated files (e.g. the
# LICENSE copyright line). GITHUB_REPOSITORY (owner/repo) is available on this
# path (DEVKIT_REPO uses it), so derive the org from its owner segment instead.

@test "no-prompts derives DEVKIT_ORG from the repo owner, not a bogus literal (#954)" {
    ws="$BATS_TEST_TMPDIR/e2e-954-org"
    mkdir -p "$ws"
    stub="$BATS_TEST_TMPDIR/stub-bin-954"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/just"
    # no ORG_NAME env, no manifest DEVKIT_ORG: the org must come from the owner
    # segment of GITHUB_REPOSITORY, not the hardcoded slash-bearing literal.
    run env -u ORG_NAME PATH="$stub:$PATH" \
        TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=some-org/repo \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts --mode both
    assert_success
    # persisted org is the owner segment, never the bogus '/'-bearing literal
    run grep -x 'DEVKIT_ORG=some-org' "$ws/.vig-os"
    assert_success
    run grep -q 'vigOS/devc' "$ws/.vig-os"
    assert_failure
    # the org substitution into generated files carries no '/'-bearing org
    run grep -q 'Copyright 2025 some-org' "$ws/LICENSE"
    assert_success
    run grep -q 'vigOS/devc' "$ws/LICENSE"
    assert_failure
}

@test "manifest-bearing upgrade keeps each mode's shape and names, no flags (#885)" {
    # One _scaffold + _upgrade per mode; the echoed mode attributes failures.
    # bare additionally pins the mode-aware ci.yml render (#991).
    for mode in devcontainer direnv both bare; do
        echo "mode: $mode"
        ws="$BATS_TEST_TMPDIR/e2e-885-up-$mode"
        mkdir -p "$ws"
        run _scaffold "$mode" "$ws"
        assert_success
        run _upgrade_no_flags "$ws"
        assert_success
        assert_output --partial "from .vig-os manifest"
        case "$mode" in
        devcontainer)
            run test -d "$ws/.devcontainer"
            assert_success
            run test -e "$ws/flake.nix"
            assert_failure
            run test -e "$ws/.envrc"
            assert_failure
            ;;
        direnv)
            run test -e "$ws/.devcontainer"
            assert_failure
            run test -f "$ws/flake.nix"
            assert_success
            ;;
        both)
            run test -d "$ws/.devcontainer"
            assert_success
            run test -f "$ws/flake.nix"
            assert_success
            ;;
        bare)
            run test -e "$ws/.devcontainer"
            assert_failure
            run test -e "$ws/flake.nix"
            assert_failure
            # the upgraded ci.yml stays mode-aware: resolve-toolchain wired,
            # no hardcoded devcontainer image literal (#991)
            run grep -q 'resolve-toolchain' "$ws/.github/workflows/ci.yml"
            assert_success
            run grep -q 'ghcr.io/vig-os/devcontainer' "$ws/.github/workflows/ci.yml"
            assert_failure
            ;;
        esac
        run test -f "$ws/justfile.project"
        assert_success
        run grep -x "DEVKIT_MODE=$mode" "$ws/.vig-os"
        assert_success
        run grep -x 'DEVKIT_PROJECT=testproj' "$ws/.vig-os"
        assert_success
    done
}

@test "persisted-mode vs requested-mode mismatch refuses, pointing at --preview (#885)" {
    # Mode switching is destructive (e.g. both -> bare deletes .devcontainer/)
    # and out of scope here: it must never happen implicitly. A --mode that
    # contradicts the persisted DEVKIT_MODE refuses instead of reshaping.
    ws="$BATS_TEST_TMPDIR/e2e-885-mismatch"
    mkdir -p "$ws"
    run _clone_shared direnv "$ws"
    assert_success
    stub="$BATS_TEST_TMPDIR/stub-bin-885"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/just"
    run env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace" \
        WORKSPACE_DIR="$ws" \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts --mode both
    assert_failure
    assert_output --partial "DEVKIT_MODE"
    assert_output --partial "--preview"
    # the tree was not reshaped
    run test -e "$ws/.devcontainer"
    assert_failure
}

@test "--preview is exempt from the mode-mismatch refusal (#885)" {
    # Preview is report-only, so it is exactly how a user inspects a would-be
    # mode switch before deciding.
    ws="$BATS_TEST_TMPDIR/e2e-885-mismatch-preview"
    mkdir -p "$ws"
    run _clone_shared direnv "$ws"
    assert_success
    run _preview "$ws" --mode both
    assert_success
    assert_output --partial "Preview complete"
    run test -e "$ws/.devcontainer"
    assert_failure
}

@test "matching --mode proceeds against a persisted DEVKIT_MODE (#885)" {
    ws="$BATS_TEST_TMPDIR/e2e-885-match"
    mkdir -p "$ws"
    run _clone_shared direnv "$ws"
    assert_success
    run _scaffold direnv "$ws"
    assert_success
    run test -e "$ws/.devcontainer"
    assert_failure
}

# ── persisted .vig-os knob round-trips ────────────────────────────────────────
# .vig-os is a managed file, so every consumer-set knob must be read before the
# template overwrite and written back — else an upgrade silently resets it
# (module declarations #885, tag scheme #1116 — release-integrity regression
# observed 1.2.0 -> 1.2.1 —, self-hosted CI runner #1173, drift-check opt-out
# #1295, feature opt-outs #1284). One scaffold+upgrade with ALL knobs set: the
# write-backs are per-key independent, and a combined manifest matches real
# consumer state. Sibling loops below cover ships-empty and invalid values.
# The dev-shell gcroot path (#1601) rides along: same shape, same failure mode —
# an upgrade that drops it silently re-roots CI's dev-shell in RUNNER_TEMP.

@test "upgrade writes back every persisted .vig-os knob (#885, #1116, #1173, #1295, #1284, #1601, #1752, #2122)" {
    ws="$BATS_TEST_TMPDIR/e2e-knob-writeback"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    local rows=(
        'DEVKIT_MODULES="native rust"'
        'DEVKIT_TAG_PREFIX=v'
        'DEVKIT_FLOATING_TAGS=major,minor'
        'DEVKIT_CI_RUNNER=self-hosted,pool-s'
        'DEVKIT_DEV_PROFILE_PATH=/var/lib/devkit/gcroots/dev-profile'
        'DEVKIT_DRIFT_CHECK=false'
        'DEVKIT_FEATURES_DISABLED=renovate,scanning'
        'DEVKIT_FEATURES_ENABLED=harness'
        'DEVKIT_REFS_OPTIONAL_TYPES=chore,build'
        'DEVKIT_LICENSE=none'
        'DEVKIT_FLAKE_PIN_ADVANCE=true'
    )
    for row in "${rows[@]}"; do
        key="${row%%=*}"
        sed -i "s#^${key}=.*#${row}#" "$ws/.vig-os"
    done
    run _upgrade_no_flags "$ws"
    assert_success
    for row in "${rows[@]}"; do
        echo "knob: $row"
        run grep -x "$row" "$ws/.vig-os"
        assert_success
    done
}

@test "template .vig-os ships every optional knob key empty (#1173, #1228, #1282, #1295, #1284, #1431, #1432, #1601, #1633, #2122)" {
    local keys=(DEVKIT_CI_RUNNER DEVKIT_DEV_PROFILE_PATH DEVKIT_SYNC_TARGET
        DEVKIT_SYNC_SCHEDULE DEVKIT_REFS_POLICY DEVKIT_DRIFT_CHECK
        DEVKIT_FEATURES_DISABLED DEVKIT_FEATURES_ENABLED DEVKIT_COMMIT_TYPES
        DEVKIT_BRANCH_TYPES DEVKIT_REFS_OPTIONAL_TYPES DEVKIT_LICENSE)
    for key in "${keys[@]}"; do
        echo "key: $key"
        run grep -x "${key}=" "$TEMPLATE_DIR/.vig-os"
        assert_success
    done
}

# ── sync-issues target/schedule knobs (#1228) ─────────────────────────────────
# Two optional .vig-os keys, realized at scaffold time, steer sync-issues.yml.
# DEVKIT_SYNC_TARGET overrides the commit target branch (a protected-main mirror,
# #1227) and injects a branch-bootstrap step; DEVKIT_SYNC_SCHEDULE overrides the
# schedule cron. Both are guarded loudly and persisted like DEVKIT_CI_RUNNER.

@test "template .vig-os ships the sync-issues keys empty (#1228)" {
    run grep -x 'DEVKIT_SYNC_TARGET=' "$TEMPLATE_DIR/.vig-os"
    assert_success
    run grep -x 'DEVKIT_SYNC_SCHEDULE=' "$TEMPLATE_DIR/.vig-os"
    assert_success
}

@test "a custom DEVKIT_SYNC_TARGET renders the mirror branch + bootstrap step (#1228)" {
    ws="$BATS_TEST_TMPDIR/e2e-1228-target"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's#^DEVKIT_SYNC_TARGET=.*#DEVKIT_SYNC_TARGET=sync/issue-mirror#' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -qF "default: 'sync/issue-mirror'" "$ws/.github/workflows/sync-issues.yml"
    assert_success
    run grep -qF "Bootstrap sync target branch if absent" "$ws/.github/workflows/sync-issues.yml"
    assert_success
    # The custom target is written back so the next upgrade preserves it.
    run grep -x 'DEVKIT_SYNC_TARGET=sync/issue-mirror' "$ws/.vig-os"
    assert_success
}

@test "the bootstrap step routes the target input through env, not inline (#1279)" {
    # zizmor flags a template-injection (High) when the workflow_dispatch input
    # is interpolated straight into the run: block. The bootstrap step must
    # instead forward the input via an env var and reference it as a shell
    # parameter expansion, matching the template's existing TARGET_BRANCH pattern.
    ws="$BATS_TEST_TMPDIR/e2e-1279-env-indirection"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's#^DEVKIT_SYNC_TARGET=.*#DEVKIT_SYNC_TARGET=sync/issue-mirror#' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    si="$ws/.github/workflows/sync-issues.yml"
    # (a) the bootstrap step forwards the dispatch input via env
    # shellcheck disable=SC2016  # literal GitHub expression, not a shell expansion
    run grep -qF 'TARGET_INPUT: ${{ github.event.inputs.target-branch }}' "$si"
    assert_success
    # (b) the run body no longer interpolates the input directly into the shell
    run grep -qF "TARGET=\"\${{ github.event.inputs" "$si"
    assert_failure
    # (c) the scaffold-time default still lands, via shell parameter expansion
    # shellcheck disable=SC2016  # literal shell parameter expansion in rendered YAML
    run grep -qF 'TARGET="${TARGET_INPUT:-sync/issue-mirror}"' "$si"
    assert_success
}

@test "a custom DEVKIT_SYNC_SCHEDULE overrides the sync cron (#1228)" {
    ws="$BATS_TEST_TMPDIR/e2e-1228-schedule"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's#^DEVKIT_SYNC_SCHEDULE=.*#DEVKIT_SYNC_SCHEDULE=0 5 * * 0#' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -qF "cron: '0 5 * * 0'" "$ws/.github/workflows/sync-issues.yml"
    assert_success
    run grep -qF "cron: '0 2 * * *'" "$ws/.github/workflows/sync-issues.yml"
    assert_failure
}

@test "invalid or hostile .vig-os knob values fail the scaffold loudly (#1228, #1282, #1295, #1284, #1431, #1432, #1633, #1752, #2122)" {
    # KEY|VALUE table of rejected values, each asserted against the clean
    # "Invalid <KEY>" message. The hostile SYNC_TARGET row: git
    # check-ref-format alone accepts quotes/$/backticks/;/|/# — values that
    # would render invalid YAML or inject commands into the bootstrap step's
    # double-quoted shell assignment at sync runtime (with the App token in
    # scope); the allowlist guard must refuse them. One scaffold, copied per
    # row (a refused upgrade must not dirty the base fixture).
    base="$BATS_TEST_TMPDIR/e2e-knob-invalid-base"
    mkdir -p "$base"
    run _clone_shared both "$base"
    assert_success
    # shellcheck disable=SC2016  # literal $(id) is the hostile payload, not an expansion
    local rows=(
        'DEVKIT_SYNC_TARGET|bad..name'
        'DEVKIT_SYNC_TARGET|x$(id)y'
        'DEVKIT_SYNC_SCHEDULE|0 2 * *'
        'DEVKIT_REFS_POLICY|garbage'
        'DEVKIT_DRIFT_CHECK|garbage'
        'DEVKIT_FEATURES_DISABLED|renovate,bogus'
        'DEVKIT_FEATURES_ENABLED|harness,bogus'
        # The commit-types values are spliced into sed replacement text and
        # YAML by render_commit_types, so the charset allowlist must refuse
        # case/punctuation, not just hostile shell (#1431).
        'DEVKIT_COMMIT_TYPES|feat,Bad-Type'
        'DEVKIT_COMMIT_TYPES|feat;rm -rf /'
        # Branch-type values additionally land inside a regex alternation, so
        # the same allowlist guards render_branch_types (#1432).
        'DEVKIT_BRANCH_TYPES|feature,Bad-Type'
        'DEVKIT_BRANCH_TYPES|feature|record'
        # Refs-optional types are spliced into the same sed replacement text,
        # so the same charset allowlist applies; and an entry outside the
        # resolved DEVKIT_COMMIT_TYPES is a manifest bug (#1633).
        'DEVKIT_REFS_OPTIONAL_TYPES|chore,Bad-Type'
        'DEVKIT_REFS_OPTIONAL_TYPES|chore,record'
        # The license knob selects a template variant, so only the three known
        # values may pass — a typo must never silently fall back to Apache on a
        # repo that asked for a proprietary notice (#1651).
        'DEVKIT_LICENSE|bsd-3-clause'
        # The flake-pin knob gates a host-side rewrite of flake.nix, so a typo
        # must refuse loudly rather than silently leave the pin behind (#1752).
        'DEVKIT_FLAKE_PIN_ADVANCE|maybe'
    )
    local i=0
    for row in "${rows[@]}"; do
        key="${row%%|*}"
        value="${row#*|}"
        echo "row: $key = $value"
        ws="$BATS_TEST_TMPDIR/e2e-knob-invalid-$((i++))"
        cp -a "$base" "$ws"
        sed -i "s#^${key}=.*#${key}=${value}#" "$ws/.vig-os"
        run _upgrade_no_flags "$ws"
        assert_failure
        assert_output --partial "Invalid ${key}"
    done
}

# ── sync-mirror release fold (#1424) ──────────────────────────────────────────
# In mirror mode (DEVKIT_SYNC_TARGET set) the release train is the mirror's
# integration point: release-core's final-leg sync dispatch targets the MIRROR
# (never the release branch — a release-branch run advances the shared
# incremental-state cutoff and the mirror permanently misses the inter-sync
# window), a fold lands the mirror's snapshot archive on the release branch,
# and promote force-resets the mirror onto main so divergence stays bounded.

@test "DEVKIT_SYNC_TARGET retargets the release-time sync dispatch to the mirror (#1424)" {
    ws="$BATS_TEST_TMPDIR/e2e-1424-retarget"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's#^DEVKIT_SYNC_TARGET=.*#DEVKIT_SYNC_TARGET=sync/issue-mirror#' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    rc="$ws/.github/workflows/release-core.yml"
    run grep -qF -- '-f "target-branch=sync/issue-mirror"' "$rc"
    assert_success
    # No release-branch-targeted dispatch survives in mirror mode.
    # shellcheck disable=SC2016  # literal shell variable in rendered YAML
    run grep -qF -- '-f "target-branch=release/$VERSION"' "$rc"
    assert_failure
}

@test "DEVKIT_SYNC_TARGET renders the fold steps between pull and finalize SHA (#1424)" {
    ws="$BATS_TEST_TMPDIR/e2e-1424-fold"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's#^DEVKIT_SYNC_TARGET=.*#DEVKIT_SYNC_TARGET=sync/issue-mirror#' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    rc="$ws/.github/workflows/release-core.yml"
    run grep -qF 'name: Stage sync mirror archive for fold' "$rc"
    assert_success
    run grep -qF 'name: Commit folded archive to the release branch' "$rc"
    assert_success
    run grep -qF 'name: Re-pull release branch and verify the fold landed' "$rc"
    assert_success
    # commit-action parses FILE_PATHS as a COMMA-separated list and returns
    # SUCCESS when it resolves nothing, so a newline-joined value folds
    # silently (#1502). The output must be a single-line comma list — no
    # heredoc framing.
    run grep -qF 'PATHS_EOF' "$rc"
    assert_failure
    # Ordering: Pull < fold staging < finalize SHA, so the fold commit is on
    # origin before the local reset that feeds `git rev-parse HEAD` (the tag
    # target) — a fold after the SHA capture would ship an untagged commit.
    pull_ln=$(grep -n 'name: Pull sync-issues changes' "$rc" | cut -d: -f1)
    fold_ln=$(grep -n 'name: Stage sync mirror archive for fold' "$rc" | cut -d: -f1)
    sha_ln=$(grep -n 'name: Output finalize SHA' "$rc" | cut -d: -f1)
    echo "pull=$pull_ln fold=$fold_ln sha=$sha_ln"
    [ "$pull_ln" -lt "$fold_ln" ]
    [ "$fold_ln" -lt "$sha_ln" ]
}

@test "DEVKIT_SYNC_TARGET renders the promote-time mirror reset job (#1424)" {
    ws="$BATS_TEST_TMPDIR/e2e-1424-reset"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's#^DEVKIT_SYNC_TARGET=.*#DEVKIT_SYNC_TARGET=sync/issue-mirror#' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    prom="$ws/.github/workflows/promote-release.yml"
    run grep -qF 'reset-sync-mirror:' "$prom"
    assert_success
    # Ref mutation goes via git push, never the REST refs API (#1157, #1377).
    run grep -qF 'git push --force' "$prom"
    assert_success
    run grep -qF ':refs/heads/sync/issue-mirror' "$prom"
    assert_success
}

@test "DEVKIT_SYNC_TARGET checks the mirror reset job out as the Commit App (#1503)" {
    ws="$BATS_TEST_TMPDIR/e2e-1503-token"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's#^DEVKIT_SYNC_TARGET=.*#DEVKIT_SYNC_TARGET=sync/issue-mirror#' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    prom="$ws/.github/workflows/promote-release.yml"
    # The token must reach git through CHECKOUT, not a push URL: checkout's
    # persisted http.<host>.extraheader outranks URL userinfo, so an unowned
    # checkout pushes as github-actions[bot] and 403s under `contents: read`
    # (#1503). Token generation therefore precedes checkout in this job.
    token_ln=$(grep -n 'id: commit_app_token' "$prom" | tail -1 | cut -d: -f1)
    checkout_ln=$(awk -v s="$token_ln" 'NR > s && /name: Checkout repository/ { print NR; exit }' "$prom")
    echo "token=$token_ln checkout=$checkout_ln"
    [ -n "$checkout_ln" ]
    # Scoped to the rendered job: other jobs in the base template legitimately
    # build a push URL this way.
    reset_ln=$(grep -n '^  reset-sync-mirror:' "$prom" | cut -d: -f1)
    run awk -v s="$reset_ln" 'NR >= s' "$prom"
    refute_output --partial 'x-access-token:'
    # The push is gated on the archive guard, never unconditional (#1503).
    run grep -qF "if: \${{ steps.archive_guard.outputs.safe == 'true' }}" "$prom"
    assert_success
    run grep -qF 'name: Verify main carries the mirror archive' "$prom"
    assert_success
}

@test "unset DEVKIT_SYNC_TARGET leaves release-core + promote-release byte-identical (#1424)" {
    ws="$BATS_TEST_TMPDIR/e2e-1424-noop"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run _upgrade_no_flags "$ws"
    assert_success
    run cmp "$ws/.github/workflows/release-core.yml" \
        "$TEMPLATE_DIR/.github/workflows/release-core.yml"
    assert_success
    run cmp "$ws/.github/workflows/promote-release.yml" \
        "$TEMPLATE_DIR/.github/workflows/promote-release.yml"
    assert_success
}

@test "actionlint passes over the mirror-rendered workflows (#1424, #995)" {
    # The fold steps and reset job only exist in a mirror-mode render, so the
    # default-render actionlint fixtures (#995) never see them; lint the
    # knob-set render explicitly.
    ws="$BATS_TEST_TMPDIR/al-1424-mirror"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's#^DEVKIT_SYNC_TARGET=.*#DEVKIT_SYNC_TARGET=sync/issue-mirror#' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    (
        cd "$ws" &&
            git init -q &&
            actionlint
    )
}

# ── Refs policy knob (#1282) ──────────────────────────────────────────────────
# DEVKIT_REFS_POLICY steers the validate-commit-msg hook's --refs-optional-types
# arg at scaffold time (the CI validate-commit-range surface is driven from the
# same key via resolve-toolchain, covered in tests/test_ci_runner.py). Values:
# chore-optional (default, byte-identical) | optional (full types list) |
# required (a `none` sentinel type => every real type requires Refs). Persisted
# like DEVKIT_CI_RUNNER; invalid values fail the scaffold loudly.

@test "default scaffold keeps the chore-optional refs-optional-types arg (#1282)" {
    # No DEVKIT_REFS_POLICY key => the template default is untouched, so the
    # validate-commit-msg hook keeps its byte-identical `chore` arg.
    ws="$BATS_TEST_TMPDIR/e2e-1282-default"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run grep -qF '"--refs-optional-types", "chore",' "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "DEVKIT_REFS_POLICY=optional renders the full types list + writes back (#1282)" {
    ws="$BATS_TEST_TMPDIR/e2e-1282-optional"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's/^DEVKIT_REFS_POLICY=.*/DEVKIT_REFS_POLICY=optional/' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -qF '"--refs-optional-types", "feat,fix,docs,chore,refactor,perf,test,ci,build,revert,style",' "$ws/.pre-commit-config.yaml"
    assert_success
    run grep -x 'DEVKIT_REFS_POLICY=optional' "$ws/.vig-os"
    assert_success
}

@test "DEVKIT_REFS_POLICY=required renders the none sentinel + writes back (#1282)" {
    # required means every real type requires Refs. The CLI treats an empty
    # --refs-optional-types as falsy and reverts to the {chore} default, so the
    # renderer emits a `none` sentinel type (no real commit is type `none`).
    ws="$BATS_TEST_TMPDIR/e2e-1282-required"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's/^DEVKIT_REFS_POLICY=.*/DEVKIT_REFS_POLICY=required/' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -qF '"--refs-optional-types", "none",' "$ws/.pre-commit-config.yaml"
    assert_success
    run grep -x 'DEVKIT_REFS_POLICY=required' "$ws/.vig-os"
    assert_success
}

@test "DEVKIT_REFS_POLICY composes with the trunk workflow render (#1282)" {
    # render_workflow_model (trunk) and render_refs_policy both sed
    # .pre-commit-config.yaml on distinct anchors — they must compose.
    ws="$BATS_TEST_TMPDIR/e2e-1282-compose-trunk"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's/^DEVKIT_WORKFLOW=.*/DEVKIT_WORKFLOW=trunk/' "$ws/.vig-os"
    sed -i 's/^DEVKIT_REFS_POLICY=.*/DEVKIT_REFS_POLICY=optional/' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    # (a) the refs policy rendered the full types list
    run grep -qF '"--refs-optional-types", "feat,fix,docs,chore,refactor,perf,test,ci,build,revert,style",' "$ws/.pre-commit-config.yaml"
    assert_success
    # (b) the trunk render still set the branch guard's model on the same file
    run grep -qF -- '- --workflow=trunk' "$ws/.pre-commit-config.yaml"
    assert_success
}

# ── Commit types knob (#1431) ─────────────────────────────────────────────────
# DEVKIT_COMMIT_TYPES replaces the approved-commit-types list in the
# validate-commit-msg hook's --types arg at scaffold time (the CI
# validate-commit-range surface is driven from the same key via
# resolve-toolchain, covered in tests/test_ci_runner.py). Empty (default) keeps
# the 11 stock types byte-identical; the refs-policy `optional` expansion
# follows the resolved list so the two knobs compose. Persisted like
# DEVKIT_REFS_POLICY; invalid values fail the scaffold loudly (knob loop above).

@test "default scaffold keeps the stock --types arg (#1431)" {
    # No DEVKIT_COMMIT_TYPES key => the template default is untouched, so the
    # validate-commit-msg hook keeps its byte-identical types list.
    ws="$BATS_TEST_TMPDIR/e2e-1431-default"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run grep -qF '"--types", "feat,fix,docs,chore,refactor,perf,test,ci,build,revert,style",' "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "DEVKIT_COMMIT_TYPES renders the custom list + writes back (#1431)" {
    ws="$BATS_TEST_TMPDIR/e2e-1431-custom"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's/^DEVKIT_COMMIT_TYPES=.*/DEVKIT_COMMIT_TYPES=feat,fix,docs,chore,refactor,perf,test,ci,build,revert,style,record/' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -qF '"--types", "feat,fix,docs,chore,refactor,perf,test,ci,build,revert,style,record",' "$ws/.pre-commit-config.yaml"
    assert_success
    # The default refs policy is untouched by a types-only override.
    run grep -qF '"--refs-optional-types", "chore",' "$ws/.pre-commit-config.yaml"
    assert_success
    run grep -x 'DEVKIT_COMMIT_TYPES=feat,fix,docs,chore,refactor,perf,test,ci,build,revert,style,record' "$ws/.vig-os"
    assert_success
}

@test "DEVKIT_REFS_POLICY=optional mirrors a custom DEVKIT_COMMIT_TYPES (#1431)" {
    # `optional` marks every approved type Refs-optional — "every" must mean
    # the RESOLVED list, not the hardcoded default, or the hook would require
    # Refs for a type it just accepted (#1282 composition).
    ws="$BATS_TEST_TMPDIR/e2e-1431-compose-refs"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's/^DEVKIT_COMMIT_TYPES=.*/DEVKIT_COMMIT_TYPES=feat,fix,record/' "$ws/.vig-os"
    sed -i 's/^DEVKIT_REFS_POLICY=.*/DEVKIT_REFS_POLICY=optional/' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -qF '"--types", "feat,fix,record",' "$ws/.pre-commit-config.yaml"
    assert_success
    run grep -qF '"--refs-optional-types", "feat,fix,record",' "$ws/.pre-commit-config.yaml"
    assert_success
}

# ── Refs-optional types knob (#1633) ──────────────────────────────────────────
# DEVKIT_REFS_OPTIONAL_TYPES names the exempt set directly, generalizing the
# DEVKIT_REFS_POLICY enum whose "some types exempt" case is the literal `chore`.
# The narrower key wins over the policy; entries must be a subset of the
# resolved DEVKIT_COMMIT_TYPES (guarded loudly in the knob loop above). Empty
# (default) leaves the policy mapping — and so the default scaffold — untouched.

@test "default scaffold is unchanged by the absent refs-optional-types key (#1633)" {
    ws="$BATS_TEST_TMPDIR/e2e-1633-default"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run grep -qF '"--refs-optional-types", "chore",' "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "DEVKIT_REFS_OPTIONAL_TYPES renders the named set + writes back (#1633)" {
    # The motivating case: a custom `record` type whose commits are
    # legitimately issue-less, exempted WITHOUT exempting every type.
    ws="$BATS_TEST_TMPDIR/e2e-1633-named-set"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's/^DEVKIT_COMMIT_TYPES=.*/DEVKIT_COMMIT_TYPES=feat,fix,chore,build,record/' "$ws/.vig-os"
    sed -i 's/^DEVKIT_REFS_OPTIONAL_TYPES=.*/DEVKIT_REFS_OPTIONAL_TYPES=chore,record/' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -qF '"--refs-optional-types", "chore,record",' "$ws/.pre-commit-config.yaml"
    assert_success
    # feat/fix keep the Refs requirement — the thing the policy exists to protect.
    run grep -qF '"--types", "feat,fix,chore,build,record",' "$ws/.pre-commit-config.yaml"
    assert_success
    run grep -x 'DEVKIT_REFS_OPTIONAL_TYPES=chore,record' "$ws/.vig-os"
    assert_success
}

@test "narrowing DEVKIT_REFS_OPTIONAL_TYPES re-renders the hook arg (#1633)" {
    # .pre-commit-config.yaml is PRESERVED across upgrades (never template-
    # overwritten), so the render must gate on the KEYS, not on the resolved
    # value: a consumer narrowing its exempt set back to the `chore` default
    # would otherwise keep the previous, wider arg locally while CI resolves
    # the narrow one — the local/CI divergence #1633 exists to prevent.
    ws="$BATS_TEST_TMPDIR/e2e-1633-narrowing"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's/^DEVKIT_REFS_OPTIONAL_TYPES=.*/DEVKIT_REFS_OPTIONAL_TYPES=chore,build/' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -qF '"--refs-optional-types", "chore,build",' "$ws/.pre-commit-config.yaml"
    assert_success
    sed -i 's/^DEVKIT_REFS_OPTIONAL_TYPES=.*/DEVKIT_REFS_OPTIONAL_TYPES=chore/' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -qF '"--refs-optional-types", "chore",' "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "DEVKIT_REFS_OPTIONAL_TYPES wins over DEVKIT_REFS_POLICY (#1633)" {
    # Documented precedence: the narrower key wins. The enum stays sugar.
    ws="$BATS_TEST_TMPDIR/e2e-1633-precedence"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's/^DEVKIT_REFS_POLICY=.*/DEVKIT_REFS_POLICY=required/' "$ws/.vig-os"
    sed -i 's/^DEVKIT_REFS_OPTIONAL_TYPES=.*/DEVKIT_REFS_OPTIONAL_TYPES=chore,build/' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    # Asserted before any other `run` — it would clobber $output.
    assert_output --partial "Notice: DEVKIT_REFS_OPTIONAL_TYPES overrides DEVKIT_REFS_POLICY"
    run grep -qF '"--refs-optional-types", "chore,build",' "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "dropping the bot commit types prints a notice, never aborts (#1431)" {
    # Renovate commits `chore(deps)` and devkit-upgrade commits `build(devkit)`
    # in consumer repos; a replacement list omitting them makes those bot PRs
    # fail commit-checks. Deliberate is allowed — but never silent (mirrors the
    # #1284 contradiction notice).
    ws="$BATS_TEST_TMPDIR/e2e-1431-bot-notice"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's/^DEVKIT_COMMIT_TYPES=.*/DEVKIT_COMMIT_TYPES=feat,fix,record/' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    assert_output --partial "Notice: DEVKIT_COMMIT_TYPES omits"
}

# ── Clearing a knob restores the default render (#1640) ───────────────────────
# .pre-commit-config.yaml is PRESERVED across upgrades, so it accumulates past
# renders. A render that early-returns on an empty key means "don't touch it",
# not "restore the default" — so a consumer who sets a knob and later CLEARS it
# keeps the previous render locally while CI, which re-derives from .vig-os on
# every run, resolves the default. The renders must be unconditional and
# idempotent: always write the resolved value (a no-op write of identical bytes
# for an unset knob, so a default scaffold stays byte-identical).

# Scaffold, render a custom value for KEY, then clear KEY and re-upgrade.
# Leaves the workspace at $ws for the caller's assertions.
_render_then_clear() {
    local ws="$1" key="$2" value="$3"
    mkdir -p "$ws"
    _scaffold both "$ws" || return 1
    sed -i "s#^${key}=.*#${key}=${value}#" "$ws/.vig-os" || return 1
    _upgrade_no_flags "$ws" || return 1
    sed -i "s#^${key}=.*#${key}=#" "$ws/.vig-os" || return 1
    _upgrade_no_flags "$ws" || return 1
}

@test "clearing DEVKIT_COMMIT_TYPES restores the stock --types list (#1640)" {
    ws="$BATS_TEST_TMPDIR/e2e-1640-commit-types"
    run _render_then_clear "$ws" DEVKIT_COMMIT_TYPES feat,fix,chore,build,record
    assert_success
    run grep -qF '"--types", "feat,fix,docs,chore,refactor,perf,test,ci,build,revert,style",' "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "clearing DEVKIT_BRANCH_TYPES restores the stock branch types (#1640)" {
    # The render needs a GENERIC anchor as well as an unconditional call — once
    # a custom set is in the file a stock-literal anchor could never match again.
    ws="$BATS_TEST_TMPDIR/e2e-1640-branch-types"
    run _render_then_clear "$ws" DEVKIT_BRANCH_TYPES feature,bugfix,record
    assert_success
    run grep -qxF -- "${STOCK_BRANCH_TYPES_ARG}" "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "clearing DEVKIT_REFS_OPTIONAL_TYPES restores the chore default (#1640)" {
    ws="$BATS_TEST_TMPDIR/e2e-1640-refs-optional"
    run _render_then_clear "$ws" DEVKIT_REFS_OPTIONAL_TYPES chore,build
    assert_success
    run grep -qF '"--refs-optional-types", "chore",' "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "clearing DEVKIT_REFS_POLICY restores the chore default (#1640)" {
    ws="$BATS_TEST_TMPDIR/e2e-1640-refs-policy"
    run _render_then_clear "$ws" DEVKIT_REFS_POLICY required
    assert_success
    run grep -qF '"--refs-optional-types", "chore",' "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "a symlinked .pre-commit-config.yaml is never rewritten in place (#1640)" {
    # A flake-hooks consumer's config is a gitignored /nix/store symlink
    # (#883/#1167) that only materializes on shell entry. `[[ -f ]]` is true for
    # a symlink and GNU `sed -i` REPLACES it with a regular file — which would
    # shadow the generated config with a frozen copy. Making the renders
    # unconditional multiplies the chances of hitting that, so every render must
    # refuse a symlink outright.
    ws="$BATS_TEST_TMPDIR/e2e-1640-symlink"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    # Stand in for the store path: an out-of-tree target the render must not touch.
    local store="$BATS_TEST_TMPDIR/e2e-1640-store-config.yaml"
    mv "$ws/.pre-commit-config.yaml" "$store"
    ln -s "$store" "$ws/.pre-commit-config.yaml"
    local before
    before="$(sha256sum "$store" | cut -d" " -f1)"
    sed -i 's/^DEVKIT_COMMIT_TYPES=.*/DEVKIT_COMMIT_TYPES=feat,fix,chore,build,record/' "$ws/.vig-os"
    sed -i 's/^DEVKIT_REFS_OPTIONAL_TYPES=.*/DEVKIT_REFS_OPTIONAL_TYPES=chore,record/' "$ws/.vig-os"
    sed -i 's/^DEVKIT_BRANCH_TYPES=.*/DEVKIT_BRANCH_TYPES=feature,bugfix,record/' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    # Still a symlink, and the target is byte-identical.
    run test -L "$ws/.pre-commit-config.yaml"
    assert_success
    assert_equal "$(sha256sum "$store" | cut -d" " -f1)" "$before"
}

# ── The branch-guard model render is bidirectional (#1642) ────────────────────
# render_workflow_model applies the gitflow -> trunk retarget one-way. Every
# file it touches but .pre-commit-config.yaml is MANAGED, so the template
# overwrite restores the gitflow shape and the one-way render is harmless there.
# .pre-commit-config.yaml is PRESERVED, so switching a consumer back to gitflow
# left the dev-branch guard silently stripped — the branch guard stopped
# allowing commits on `dev` on a repo whose manifest says gitflow. The model
# (validate-branch-name's --workflow arg since #1760) must be rendered FROM the
# resolved model in both directions, and idempotently. Last instance of the
# #1640 class.

# Flip DEVKIT_WORKFLOW in a scaffolded workspace and re-upgrade.
_switch_workflow() {
    local ws="$1" model="$2"
    sed -i "s#^DEVKIT_WORKFLOW=.*#DEVKIT_WORKFLOW=${model}#" "$ws/.vig-os" || return 1
    _upgrade_no_flags "$ws" || return 1
}

@test "switching trunk -> gitflow restores the dev-branch guard (#1642)" {
    ws="$BATS_TEST_TMPDIR/e2e-1642-roundtrip"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run _switch_workflow "$ws" trunk
    assert_success
    # Trunk renders its model (the direction that already worked).
    run grep -qxF -- '          - --workflow=trunk' "$ws/.pre-commit-config.yaml"
    assert_success
    run _switch_workflow "$ws" gitflow
    assert_success
    # ... and switching back restores the gitflow model.
    run grep -qxF -- '          - --workflow=gitflow' "$ws/.pre-commit-config.yaml"
    assert_success
    run grep -qF -- '--workflow=trunk' "$ws/.pre-commit-config.yaml"
    assert_failure
}

@test "the restored branch guard matches the template byte for byte (#1642)" {
    # A managed file self-heals to the template on switch-back; the preserved
    # config must land on exactly the same two lines, not an approximation.
    ws="$BATS_TEST_TMPDIR/e2e-1642-template-parity"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run _switch_workflow "$ws" trunk
    assert_success
    run _switch_workflow "$ws" gitflow
    assert_success
    run diff "$TEMPLATE_DIR/.pre-commit-config.yaml" "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "the gitflow branch-guard render is idempotent (#1642)" {
    # Re-running gitflow must not double-render the model arg.
    ws="$BATS_TEST_TMPDIR/e2e-1642-idempotent"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run _switch_workflow "$ws" gitflow
    assert_success
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -c -- '--workflow=' "$ws/.pre-commit-config.yaml"
    assert_success
    assert_output "1"
    run diff "$TEMPLATE_DIR/.pre-commit-config.yaml" "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "the branch-guard model render refuses a symlinked config (#1642)" {
    # Same store-symlink hazard as #1640: this render must go through
    # precommit_render_target, not its own `[[ -f ]]` test.
    ws="$BATS_TEST_TMPDIR/e2e-1642-symlink"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    local store="$BATS_TEST_TMPDIR/e2e-1642-store-config.yaml"
    mv "$ws/.pre-commit-config.yaml" "$store"
    ln -s "$store" "$ws/.pre-commit-config.yaml"
    local before
    before="$(sha256sum "$store" | cut -d" " -f1)"
    run _switch_workflow "$ws" trunk
    assert_success
    run test -L "$ws/.pre-commit-config.yaml"
    assert_success
    assert_equal "$(sha256sum "$store" | cut -d" " -f1)" "$before"
}

# ── Branch types knob (#1432) ─────────────────────────────────────────────────
# DEVKIT_BRANCH_TYPES replaces the issue-numbered branch-type set in the
# validate-branch-name hook's --types arg at scaffold time (#1760; the CI
# branch-name gate is driven from the same key via resolve-toolchain, covered
# in tests/test_ci_runner.py; the flake consumer surface in
# tests/test_flake_hooks.py). Empty (default) keeps the stock set
# byte-identical; the renovate/worktree/release shapes are never knob-driven.
# Persisted like DEVKIT_COMMIT_TYPES; invalid values fail loudly (knob loop
# above).

STOCK_BRANCH_TYPES_ARG='          - --types=feature,bugfix,hotfix,release,docs,test,refactor'

@test "default scaffold keeps the stock branch types (#1432)" {
    ws="$BATS_TEST_TMPDIR/e2e-1432-default"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run grep -qxF -- "${STOCK_BRANCH_TYPES_ARG}" "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "DEVKIT_BRANCH_TYPES renders the custom types + writes back (#1432)" {
    ws="$BATS_TEST_TMPDIR/e2e-1432-custom"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's/^DEVKIT_BRANCH_TYPES=.*/DEVKIT_BRANCH_TYPES=feature,bugfix,hotfix,release,docs,test,refactor,record/' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -qxF -- "${STOCK_BRANCH_TYPES_ARG},record" "$ws/.pre-commit-config.yaml"
    assert_success
    # The stock set is gone (replaced, not duplicated).
    run grep -qxF -- "${STOCK_BRANCH_TYPES_ARG}" "$ws/.pre-commit-config.yaml"
    assert_failure
    run grep -x 'DEVKIT_BRANCH_TYPES=feature,bugfix,hotfix,release,docs,test,refactor,record' "$ws/.vig-os"
    assert_success
}

@test "DEVKIT_BRANCH_TYPES composes with the trunk workflow render (#1432)" {
    # render_branch_guard_model sets --workflow; render_branch_types sets
    # --types — distinct args of the same hook, both must apply.
    ws="$BATS_TEST_TMPDIR/e2e-1432-trunk"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's/^DEVKIT_WORKFLOW=.*/DEVKIT_WORKFLOW=trunk/' "$ws/.vig-os"
    sed -i 's/^DEVKIT_BRANCH_TYPES=.*/DEVKIT_BRANCH_TYPES=feature,bugfix,record/' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -qxF -- '          - --types=feature,bugfix,record' "$ws/.pre-commit-config.yaml"
    assert_success
    run grep -qxF -- '          - --workflow=trunk' "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "dropping the release branch type prints a notice, never aborts (#1432)" {
    # The release train forks release/X.Y.Z branches; a maintainer using
    # release-typed topic branches loses them from the local guard. Deliberate
    # is allowed — but never silent (mirrors the #1431 bot-type notice).
    ws="$BATS_TEST_TMPDIR/e2e-1432-release-notice"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's/^DEVKIT_BRANCH_TYPES=.*/DEVKIT_BRANCH_TYPES=feature,bugfix,record/' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    assert_output --partial "Notice: DEVKIT_BRANCH_TYPES omits"
}

# ── Issue-less branch form per Refs-optional type (#1767) ─────────────────────
# Every type in the resolved Refs-optional set also gets an issue-less
# `<type>/<summary>` branch form; the old hardcoded `(chore)` clause is the
# default case. Derived from DEVKIT_REFS_OPTIONAL_TYPES / DEVKIT_REFS_POLICY
# (never its own key), with `chore` as a floor because the bot branches are
# `chore/<slug>`. The CI gate mirrors it via resolve-toolchain
# (tests/test_ci_runner.py); the flake surface via nix/hooks.nix
# (tests/test_flake_hooks.py).

@test "DEVKIT_REFS_OPTIONAL_TYPES adds the issue-less branch form (#1767)" {
    ws="$BATS_TEST_TMPDIR/e2e-1767-docs"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's/^DEVKIT_REFS_OPTIONAL_TYPES=.*/DEVKIT_REFS_OPTIONAL_TYPES=chore,docs/' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -qxF -- '          - --issueless-types=chore,docs' "$ws/.pre-commit-config.yaml"
    assert_success
    # The issue-numbered set is untouched.
    run grep -qxF -- "${STOCK_BRANCH_TYPES_ARG}" "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "the issue-less branch set keeps chore as a floor (#1767)" {
    # The sync-main-to-dev and devkit-upgrade bot branches are chore/<slug>;
    # neither a list without chore nor DEVKIT_REFS_POLICY=required drops them.
    ws="$BATS_TEST_TMPDIR/e2e-1767-floor"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's/^DEVKIT_REFS_OPTIONAL_TYPES=.*/DEVKIT_REFS_OPTIONAL_TYPES=docs/' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -qxF -- '          - --issueless-types=chore,docs' "$ws/.pre-commit-config.yaml"
    assert_success
    sed -i 's/^DEVKIT_REFS_OPTIONAL_TYPES=.*/DEVKIT_REFS_OPTIONAL_TYPES=/' "$ws/.vig-os"
    sed -i 's/^DEVKIT_REFS_POLICY=.*/DEVKIT_REFS_POLICY=required/' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -qxF -- '          - --issueless-types=chore' "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "clearing DEVKIT_REFS_OPTIONAL_TYPES restores the chore branch clause (#1767)" {
    # Preserved file, unconditional render (#1640): the generic anchor must
    # match a previously rendered custom set, and the default must land back
    # on the template byte for byte.
    ws="$BATS_TEST_TMPDIR/e2e-1767-clear"
    run _render_then_clear "$ws" DEVKIT_REFS_OPTIONAL_TYPES chore,docs
    assert_success
    run diff "$TEMPLATE_DIR/.pre-commit-config.yaml" "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "a custom issue-less set survives a trunk -> gitflow switch (#1767)" {
    # render_branch_guard_model and render_issueless_branch_types rewrite
    # neighbouring args of the same hook; neither may clobber the other.
    ws="$BATS_TEST_TMPDIR/e2e-1767-trunk"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's/^DEVKIT_REFS_OPTIONAL_TYPES=.*/DEVKIT_REFS_OPTIONAL_TYPES=chore,docs/' "$ws/.vig-os"
    run _switch_workflow "$ws" trunk
    assert_success
    run _switch_workflow "$ws" gitflow
    assert_success
    run grep -qxF -- '          - --issueless-types=chore,docs' "$ws/.pre-commit-config.yaml"
    assert_success
    run grep -qxF -- '          - --workflow=gitflow' "$ws/.pre-commit-config.yaml"
    assert_success
}

# ── scaffold-drift opt-out knob (#1295) ───────────────────────────────────────
# DEVKIT_DRIFT_CHECK is a pure runtime gate for the ci.yml scaffold-drift job
# (empty/absent => enabled). It steers no scaffold render — the CI job reads it
# via resolve-toolchain (covered in tests/test_scaffold_drift.py). init-workspace
# only guards its value and persists it across upgrades (see the knob loops
# above).

# ── cache-cleanup retry fallback shim (#1278) ─────────────────────────────────
# The "Delete old cache" cleanup step runs `if: always()` and calls the `retry`
# wrapper, which only exists after toolchain setup. A job that dies before setup
# leaves the shim absent, so the step must define a one-shot fallback so the
# `retry ... | head -1` assignment cannot silently mask a `command not found`.

@test "sync-issues cleanup step guards against a missing retry shim (#1278)" {
    ws="$BATS_TEST_TMPDIR/e2e-1278-retry-fallback"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run grep -qF 'command -v retry >/dev/null 2>&1 || retry()' "$ws/.github/workflows/sync-issues.yml"
    assert_success
}

# ── legacy mode inference (#885) ──────────────────────────────────────────────
# Consumers scaffolded before the manifest carry a version-only .vig-os (or
# none): an upgrade without --mode must infer the delivery mode from the tree
# shape — conservatively (the wider mode on ambiguity), transparently (the
# inference is printed), and without ever reshaping the repo. The inferred
# mode is persisted so the file self-documents from the first upgrade on.

# Strip the workspace manifest back to the pre-#885 version-only form.
_make_legacy_manifest() {
    printf '# vig-os devcontainer configuration\nDEVCONTAINER_VERSION=0.3.9\n' \
        > "$1/.vig-os"
}

# Upgrade with identity env but NO --mode: the legacy path under test.
_upgrade_legacy() {
    local ws="$1"
    local stub="$BATS_TEST_TMPDIR/stub-bin-885L"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/just"
    env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts
}

@test "legacy upgrade infers the delivery mode from the tree shape (#885)" {
    # One scaffolded tree per mode, stripped back to a version-only manifest;
    # the echoed mode attributes failures. No reshape: the inferred mode's
    # absent halves must stay absent.
    for mode in devcontainer direnv both; do
        echo "mode: $mode"
        ws="$BATS_TEST_TMPDIR/e2e-885-infer-$mode"
        mkdir -p "$ws"
        run _clone_shared "$mode" "$ws"
        assert_success
        _make_legacy_manifest "$ws"
        run _upgrade_legacy "$ws"
        assert_success
        assert_output --partial "Inferred delivery mode '$mode'"
        case "$mode" in
        devcontainer)
            run test -d "$ws/.devcontainer"
            assert_success
            run test -e "$ws/flake.nix"
            assert_failure
            ;;
        direnv)
            run test -e "$ws/.devcontainer"
            assert_failure
            run test -f "$ws/flake.nix"
            assert_success
            ;;
        both)
            run test -d "$ws/.devcontainer"
            assert_success
            run test -f "$ws/flake.nix"
            assert_success
            ;;
        esac
        run grep -x "DEVKIT_MODE=$mode" "$ws/.vig-os"
        assert_success
    done
}

@test "ambiguous legacy tree (consumer flake + .devcontainer) widens to both (#885)" {
    # The #859 combination: a devcontainer-mode repo whose owners added their
    # own nix-direnv setup. Resolve to the WIDER mode, print the inference,
    # and keep the consumer files bit-identical (they are PRESERVE_FILES).
    ws="$BATS_TEST_TMPDIR/e2e-885-infer-ambiguous"
    mkdir -p "$ws"
    run _clone_shared devcontainer "$ws"
    assert_success
    _make_legacy_manifest "$ws"
    printf '# SENTINEL-885 my own flake\n' > "$ws/flake.nix"
    printf 'use flake .#custom\n' > "$ws/.envrc"
    run _upgrade_legacy "$ws"
    assert_success
    assert_output --partial "Inferred delivery mode 'both'"
    run test -d "$ws/.devcontainer"
    assert_success
    run cat "$ws/flake.nix"
    assert_output "# SENTINEL-885 my own flake"
    run cat "$ws/.envrc"
    assert_output "use flake .#custom"
    run grep -x 'DEVKIT_MODE=both' "$ws/.vig-os"
    assert_success
}

@test "aborted legacy upgrade does not poison DEVKIT_MODE for the next run (#885)" {
    # Torn-state window: the template rsync overwrites .vig-os before the
    # resolved values are written back, and resolve_github_repository sits
    # inside that window — under --no-prompts it exits 1 on a legacy tree
    # whose origin is not github.com. The abort must leave no mode the repo
    # never chose, or the NEXT --force run trusts the persisted value and
    # silently re-adds .devcontainer/ to a direnv-shaped repo.
    ws="$BATS_TEST_TMPDIR/e2e-885-torn"
    mkdir -p "$ws"
    run _clone_shared direnv "$ws"
    assert_success
    _make_legacy_manifest "$ws"
    git init -q "$ws"
    git -C "$ws" remote add origin https://gitlab.example.com/acme/legacy.git

    # First run: no GITHUB_REPOSITORY env, non-github origin -> aborts after
    # the template overwrite, before the late write-back.
    stub="$BATS_TEST_TMPDIR/stub-bin-885T"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/just"
    # `env -u GITHUB_REPOSITORY`: GitHub Actions exports the variable
    # globally, which would satisfy the resolver in CI and mask the abort.
    run env -u GITHUB_REPOSITORY PATH="$stub:$PATH" \
        TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts
    assert_failure
    assert_output --partial "GITHUB_REPOSITORY"

    # The torn manifest must not claim the template's mode...
    run grep -x 'DEVKIT_MODE=both' "$ws/.vig-os"
    assert_failure
    # ...and the mode resolved BEFORE the abort is already persisted (early
    # write-back), so the manifest never lies even mid-run.
    run grep -x 'DEVKIT_MODE=direnv' "$ws/.vig-os"
    assert_success

    # The second (repaired) run keeps the direnv shape instead of silently
    # re-adding .devcontainer/.
    run _upgrade_legacy "$ws"
    assert_success
    run test -e "$ws/.devcontainer"
    assert_failure
    run grep -x 'DEVKIT_MODE=direnv' "$ws/.vig-os"
    assert_success
}

# ── bare delivery mode (#885) ─────────────────────────────────────────────────
# `bare` ships the standards layer only — justfiles, hooks config, .github CI,
# .vig-os — and prunes every container/flake artifact
# (.devcontainer/, flake.nix, .envrc) with the same #738/#859 pre-existence
# guards as the other modes. The shipped ci.yml is replaced by a host-native
# variant: no resolve-image, no container jobs — the runner sets up uv
# directly and drives the same `just sync|precommit|test` contract.

@test "init-workspace --mode=bare scaffolds the standards layer only (#885)" {
    ws="$BATS_TEST_TMPDIR/e2e-bare"
    mkdir -p "$ws"
    run _clone_shared bare "$ws"
    assert_success
    # pruned: container and flake machinery
    run test -e "$ws/.devcontainer"
    assert_failure
    run test -e "$ws/flake.nix"
    assert_failure
    run test -e "$ws/.envrc"
    assert_failure
    # shipped: the standards layer
    for f in justfile justfile.project justfile.local .pre-commit-config.yaml \
        .github/workflows/ci.yml .vig-os; do
        run test -e "$ws/$f"
        assert_success
    done
    run grep -x 'DEVKIT_MODE=bare' "$ws/.vig-os"
    assert_success
}

@test "fresh bare workspace resolves the CI-contract recipes (#885)" {
    # The shipped host-native ci.yml calls `just sync|precommit|test`; the
    # root justfile's .devcontainer imports are optional (import?), so the
    # graph must load and every contract recipe must resolve without any
    # .devcontainer/ recipe file.
    real_just="$(command -v just)"
    ws="$BATS_TEST_TMPDIR/e2e-bare-just"
    mkdir -p "$ws"
    run _clone_shared bare "$ws"
    assert_success
    run bash -c "cd '$ws' && '$real_just' --list"
    assert_success
    for r in sync precommit test; do
        run bash -c "cd '$ws' && '$real_just' --show $r"
        assert_success
    done
}

# ── mode-aware unified ci.yml (#991) ──────────────────────────────────────────
# #991 collapsed the three per-mode ci.yml overlays (container / direnv / bare)
# into ONE managed file that selects its toolchain at runtime: a leading
# `resolve-toolchain` job outputs the delivery mode + image, every job runs
# `container: image: ${{ needs.resolve-toolchain.outputs.image }}` (inert on the
# host when empty, ADR Option A), and the `setup-devkit-toolchain` composite is
# each job's first step. The rendered ci.yml is therefore IDENTICAL across every
# mode — the per-mode overlay dirs are gone.

@test "rendered ci.yml is mode-aware and identical across modes (#991)" {
    for mode in devcontainer direnv bare both; do
        ws="$(_shared_tree "$mode")"
        f="$ws/.github/workflows/ci.yml"
        # both mode-aware composites are wired
        run grep -q './.github/actions/resolve-toolchain' "$f"
        assert_success
        run grep -q './.github/actions/setup-devkit-toolchain' "$f"
        assert_success
        # the container is selected by the resolved-image expression
        # shellcheck disable=SC2016  # literal GitHub expression, not a shell one
        run grep -Fq 'image: ${{ needs.resolve-toolchain.outputs.image }}' "$f"
        assert_success
        # no hardcoded devcontainer image literal anywhere (only the expression)
        run grep -q 'ghcr.io/vig-os/devcontainer' "$f"
        assert_failure
        # the retired resolve-image action is gone from ci.yml
        run grep -q 'resolve-image' "$f"
        assert_failure
        # provisioning is delegated to the composite: no inline nix develop, no
        # job-level container-only env, no inline prek skew guard
        run grep -q 'nix develop' "$f"
        assert_failure
        run grep -E 'PREK_HOME|UV_PROJECT_ENVIRONMENT' "$f"
        assert_failure
        run grep -q 'command -v prek' "$f"
        assert_failure
        # scorecard-conform: every EXTERNAL action reference is SHA-pinned
        # (local ./ composite refs are exempt, like check-action-pins)
        run bash -c "grep -E '^[[:space:]]*uses:' '$f' | grep -vE 'uses:[[:space:]]*\\./' | grep -vE '@[0-9a-f]{40}'"
        assert_failure
    done
}

@test "init-workspace no longer deploys per-mode ci.yml overlays (#991)" {
    run grep -E 'workspace-direnv|workspace-bare' "$INIT_WORKSPACE_SH"
    assert_failure
}

@test "bare scaffold preserves a pre-existing .devcontainer/, flake.nix and .envrc (#885)" {
    # Same guards as #738/#859: bare never deletes consumer-owned machinery,
    # even though a stock bare workspace ships none.
    ws="$BATS_TEST_TMPDIR/e2e-bare-guards"
    mkdir -p "$ws/.devcontainer"
    printf '# SENTINEL-885 consumer compose\n' > "$ws/.devcontainer/docker-compose.yml"
    printf '# SENTINEL-885 my own flake\n' > "$ws/flake.nix"
    printf 'use flake .#custom\n' > "$ws/.envrc"
    run _scaffold bare "$ws"
    assert_success
    run grep -q 'SENTINEL-885 consumer compose' "$ws/.devcontainer/docker-compose.yml"
    assert_success
    run cat "$ws/flake.nix"
    assert_output "# SENTINEL-885 my own flake"
    run cat "$ws/.envrc"
    assert_output "use flake .#custom"
}

# (the bare-mode upgrade shape is covered by the per-mode manifest-bearing
# upgrade loop earlier in this file)

@test "preview lists a pre-existing .devcontainer/ as preserved in direnv/bare modes (#885)" {
    # A populated consumer .devcontainer/ is kept by the #738 guard but was
    # silently absent from the preview report — the mode-switch UX needs the
    # explicit "preserved" line.
    ws="$BATS_TEST_TMPDIR/e2e-885-preview-preserved"
    mkdir -p "$ws/.devcontainer"
    printf '# consumer-owned\n' > "$ws/.devcontainer/docker-compose.yml"
    run _preview "$ws" --mode direnv
    assert_success
    assert_output --partial ".devcontainer/ (pre-existing"
}

@test "prepare-release.yml resolves the toolchain inline, no latest fallback (#854, #991)" {
    wf="$TEMPLATE_DIR/.github/workflows/prepare-release.yml"
    # #991 converts the resolve-image ACTION to the mode-aware resolve-toolchain
    # composite, used inline in the host `validate` job (it is a composite action
    # usable as a step). The #854 no-silent-`latest` guarantee is retained by the
    # resolve-toolchain action itself.
    run grep -q 'uses: ./.github/actions/resolve-toolchain' "$wf"
    assert_success
    run grep -q 'resolve-image' "$wf"
    assert_failure
    # the forked inline awk resolver + silent `latest` fallback is gone
    run grep -q 'TAG="latest"' "$wf"
    assert_failure
}

# ── actionlint over the per-mode RENDERED workflows (#995) ─────────────────────
# Each mode scaffolds a full .github/workflows/ tree (reusable release
# choreography + the mode-specific ci.yml). actionlint validates the rendered
# YAML semantically — job/needs/outputs wiring, expression syntax, action
# inputs — so a broken render fails here in the devkit, not silently in a
# consumer repo. Linting the templates in-place is impossible (actionlint
# resolves `./.github/workflows/<reusable>` against the devkit root, where the
# reusable release files do not exist); the faithful check is over the fully
# rendered tree, which is what these fixtures do.
#
# The invocation runs actionlint's bundled shellcheck over the run-block scripts
# (#1003); the template run blocks are hardened to pass it. A `workflow_call`
# workflow has a CLOSED secrets set: every `secrets.X` it reads must appear in
# its `on.workflow_call.secrets:` block, otherwise actionlint reports
# `property "x" is not defined` — and a scaffolded consumer inherits that dirty
# lint. So the run is unsuppressed (#1016): no `-ignore`.
_actionlint_rendered() {
    local mode="$1" ws="$2"
    mkdir -p "$ws"
    _scaffold "$mode" "$ws" || return 1
    # actionlint locates the project root (for reusable-workflow resolution)
    # via git; a scaffolded consumer repo is a git repo, so mirror that.
    (
        cd "$ws" &&
            git init -q &&
            actionlint
    )
}

# Secret names declared under a workflow's `on.workflow_call.secrets:` block.
_declared_call_secrets() {
    awk '
        /^    secrets:[[:space:]]*$/ { in_s = 1; next }
        in_s && /^      [A-Za-z_][A-Za-z0-9_-]*:[[:space:]]*$/ {
            sub(/:[[:space:]]*$/, ""); gsub(/^[[:space:]]+/, ""); print; next
        }
        in_s && /^    [A-Za-z]/ { in_s = 0 }
    ' "$1"
}

# Secret names a workflow reads via ${{ secrets.X }} (GITHUB_TOKEN is automatic).
_referenced_secrets() {
    grep -oE 'secrets\.[A-Za-z_][A-Za-z0-9_-]*' "$1" |
        sed 's/^secrets\.//' | grep -vx 'GITHUB_TOKEN' | sort -u
}

@test "scaffolded workflow_call workflows declare every secret they reference (#1016)" {
    local wf declared ref missing=""
    for wf in "$TEMPLATE_DIR"/.github/workflows/*.yml; do
        grep -qE '^  workflow_call:[[:space:]]*$' "$wf" || continue
        declared="$(_declared_call_secrets "$wf")"
        while IFS= read -r ref; do
            [ -n "$ref" ] || continue
            printf '%s\n' "$declared" | grep -Fqx -- "$ref" ||
                missing+="  $(basename "$wf"): secrets.$ref is read but not declared"$'\n'
        done < <(_referenced_secrets "$wf")
    done
    [ -z "$missing" ] || fail "undeclared workflow_call secrets:"$'\n'"$missing"
}

@test "actionlint passes over the devcontainer-mode rendered workflows (#995)" {
    run _actionlint_rendered devcontainer "$BATS_TEST_TMPDIR/al-devcontainer"
    assert_success
}

@test "actionlint passes over the direnv-mode rendered workflows (#995)" {
    run _actionlint_rendered direnv "$BATS_TEST_TMPDIR/al-direnv"
    assert_success
}

@test "actionlint passes over the bare-mode rendered workflows (#995)" {
    run _actionlint_rendered bare "$BATS_TEST_TMPDIR/al-bare"
    assert_success
}

@test "actionlint passes over the both-mode rendered workflows (#995)" {
    run _actionlint_rendered both "$BATS_TEST_TMPDIR/al-both"
    assert_success
}

@test "actionlint passes over the trunk-rendered workflows (#1479)" {
    # The per-mode fixtures above all render the gitflow default. The trunk
    # render substitutes a ${{ }} expression into workflow env values (the
    # CHANGELOG freeze target and the ref the #617 wait watches it on, #1479),
    # a render class only actionlint can validate — a malformed expression, or
    # one landing in a job without `needs: validate`, would otherwise reach a
    # consumer's release train unlinted.
    local ws="$BATS_TEST_TMPDIR/al-trunk"
    mkdir -p "$ws"
    run _clone_shared trunk-both "$ws"
    assert_success
    run bash -c "cd '$ws' && git init -q && actionlint"
    assert_success
}

@test "actionlint passes over the smoke-test workflow templates (#995)" {
    # The smoke-test overlay ships standalone workflows (no reusable siblings),
    # so they are linted in-place by explicit path from the repo root. The repo
    # actionlint hook is scoped to ^.github/workflows/, so this test is the only
    # actionlint coverage the overlay workflows get in the devkit (#1194).
    run actionlint \
        "$PROJECT_ROOT/assets/smoke-test/.github/workflows/repository-dispatch.yml" \
        "$PROJECT_ROOT/assets/smoke-test/.github/workflows/direnv-smoke.yml"
    assert_success
}

# ── #994: shared resolve-toolchain + setup-devkit-toolchain composites ─────────
# Two mode-aware composite actions ship (managed) in
# assets/workspace/.github/actions/ for EVERY delivery mode. resolve-toolchain
# evolves resolve-image: it emits `mode` + `image` (empty string for the host
# modes per the Option-A ADR) + `image-tag`. setup-devkit-toolchain is the
# step-level toolchain preamble branching on DEVKIT_MODE. These are structural
# render assertions only — the host branches are exercised on real runners by
# #991; here we prove the files ship, are SHA-pinned, and wire each mode branch.

@test "resolve-toolchain and setup-devkit-toolchain ship in every mode (#994)" {
    for mode in devcontainer direnv both bare; do
        ws="$(_shared_tree "$mode")"
        run test -f "$ws/.github/actions/resolve-toolchain/action.yml"
        assert_success
        run test -f "$ws/.github/actions/setup-devkit-toolchain/action.yml"
        assert_success
    done
}

@test "composite toolchain actions SHA-pin every action reference (#994)" {
    # scorecard/check-action-pins conform: no floating `uses:` in either file.
    for f in resolve-toolchain setup-devkit-toolchain; do
        af="$TEMPLATE_DIR/.github/actions/$f/action.yml"
        run bash -c "grep 'uses:' '$af' | grep -vE '@[0-9a-f]{40}'"
        assert_failure
    done
}

@test "resolve-toolchain emits an explicit empty image for direnv/bare (#994)" {
    f="$TEMPLATE_DIR/.github/actions/resolve-toolchain/action.yml"
    # host modes get an explicit empty-string image (ADR Option A: always emit,
    # never omit — an empty container image makes the job run on the host).
    run grep -Eq 'IMAGE=""' "$f"
    assert_success
    # container-ish modes get the ghcr devcontainer image.
    run grep -q 'ghcr.io/vig-os/devcontainer:' "$f"
    assert_success
    # emits mode + image + image-tag outputs.
    for o in 'mode:' 'image:' 'image-tag:'; do
        run grep -q "$o" "$f"
        assert_success
    done
}

@test "resolve-toolchain retains the manifest-inspect accessibility probe (#994)" {
    f="$TEMPLATE_DIR/.github/actions/resolve-toolchain/action.yml"
    run grep -q 'docker manifest inspect' "$f"
    assert_success
    # tolerant .vig-os parsing preserved: DEVKIT_VERSION with legacy fallback.
    run grep -q 'DEVCONTAINER_VERSION' "$f"
    assert_success
}

@test "setup-devkit-toolchain gates every branch on the mode input (#994)" {
    f="$TEMPLATE_DIR/.github/actions/setup-devkit-toolchain/action.yml"
    run grep -q "inputs.mode == 'devcontainer'" "$f"
    assert_success
    run grep -q "inputs.mode == 'direnv'" "$f"
    assert_success
    run grep -q "inputs.mode == 'bare'" "$f"
    assert_success
}

@test "setup-devkit-toolchain container branch reproduces the in-image env (#994)" {
    f="$TEMPLATE_DIR/.github/actions/setup-devkit-toolchain/action.yml"
    run grep -q 'PREK_HOME' "$f"
    assert_success
    run grep -q 'UV_PROJECT_ENVIRONMENT' "$f"
    assert_success
    run grep -q 'safe.directory' "$f"
    assert_success
}

@test "setup-devkit-toolchain direnv branch uses Nix + the repo dev-shell (#994)" {
    f="$TEMPLATE_DIR/.github/actions/setup-devkit-toolchain/action.yml"
    run grep -q 'cachix/install-nix-action' "$f"
    assert_success
    run grep -q 'nix develop' "$f"
    assert_success
    # host-side prek version-skew guard points at `nix flake update vigos` (#854).
    run grep -q 'nix flake update vigos' "$f"
    assert_success
}

@test "setup-devkit-toolchain bare branch installs the host toolchain incl vig-utils (#994)" {
    f="$TEMPLATE_DIR/.github/actions/setup-devkit-toolchain/action.yml"
    run grep -q 'astral-sh/setup-uv' "$f"
    assert_success
    run grep -q 'uv tool install' "$f"
    assert_success
    run grep -q 'vig-utils' "$f"
    assert_success
}

@test "setup-devkit-toolchain embeds a self-contained retry shim for host modes (#994)" {
    f="$TEMPLATE_DIR/.github/actions/setup-devkit-toolchain/action.yml"
    # BASH_ENV mechanism replicated inline (the scaffold cannot source a
    # devkit-internal script), gated to the host modes only.
    run grep -q 'BASH_ENV' "$f"
    assert_success
    run grep -q 'retry()' "$f"
    assert_success
}

@test "setup-devkit-toolchain gates the python/uv env on pyproject.toml (#1028)" {
    # The uv/CPython plumbing (UV_PROJECT_ENVIRONMENT, the Nix-CPython PATH
    # filter, and the UV_PYTHON_DOWNLOADS_JSON_URL forward) only applies on a
    # Python consumer; presence of pyproject.toml is the gate, so the composite
    # is a no-op for those steps on a non-Python repo.
    f="$TEMPLATE_DIR/.github/actions/setup-devkit-toolchain/action.yml"
    # The pyproject.toml gate is present in more than one branch (container env
    # + the direnv PATH/URL plumbing).
    run bash -lc "[ \"\$(grep -c 'pyproject.toml' '$f')\" -ge 2 ]"
    assert_success
    # UV_PROJECT_ENVIRONMENT and the uv download URL are still exported — only
    # behind the gate now.
    run grep -q 'UV_PROJECT_ENVIRONMENT' "$f"
    assert_success
    run grep -q 'UV_PYTHON_DOWNLOADS_JSON_URL' "$f"
    assert_success
}

@test "resolve-toolchain rejects an unknown DEVKIT_MODE loudly (#994)" {
    # A typo'd manifest value (e.g. a misspelled `container`) must fail the
    # resolve step, not
    # silently fall through to the host branch (empty image) and flip a
    # container repo's CI onto host runners. Mirrors the init-workspace.sh
    # corrupt-persisted-mode guard.
    f="$TEMPLATE_DIR/.github/actions/resolve-toolchain/action.yml"
    run grep -q 'Invalid DEVKIT_MODE' "$f"
    assert_success
    # the image case statement is closed: an explicit direnv|bare arm, no
    # catch-all that would classify unknown modes as host.
    run grep -q 'direnv|bare)' "$f"
    assert_success
}

# ── #991: release/automation workflow set converted to the mode-aware pattern ──
# The release/automation workflows (orchestrator, reusable core/publish, and the
# standalone automation set) are converted off the container-only `resolve-image`
# job onto the Option-A mode-aware pattern (ADR-conditional-container-toolchain):
# a leading `resolve-toolchain` job (or inline composite step) selects the image
# — empty in host modes so the job runs on the runner — and every job runs the
# `setup-devkit-toolchain` composite as its toolchain preamble. release-extension
# stays project-owned/host-native and is intentionally NOT converted. This is a
# toolchain-provisioning refactor only: the release choreography is unchanged.

# The converted set (release-extension.yml is deliberately excluded).
_RELEASE_SET_991=(
    release.yml
    release-core.yml
    release-publish.yml
    prepare-release.yml
    promote-release.yml
    sync-main-to-dev.yml
    sync-issues.yml
)

# The subset that resolves the toolchain itself (a `resolve-toolchain` job, or —
# for prepare-release — the composite used inline in the host validate job). The
# reusable workflows (release-core/publish) receive the resolved values as
# workflow_call inputs instead and must NOT run their own resolve job.
_RELEASE_RESOLVERS_991=(
    release.yml
    prepare-release.yml
    promote-release.yml
    sync-main-to-dev.yml
    sync-issues.yml
)

@test "release/automation workflows carry no hardcoded devcontainer job image (#991)" {
    # Only the resolve-toolchain composite may build the ghcr devcontainer ref;
    # no converted workflow may pin `container: ghcr.io/vig-os/devcontainer:<tag>`.
    for wf in "${_RELEASE_SET_991[@]}"; do
        run grep -q 'ghcr.io/vig-os/devcontainer:' "$TEMPLATE_DIR/.github/workflows/$wf"
        assert_failure
    done
}

@test "release/automation workflows drop the resolve-image action (#991)" {
    for wf in "${_RELEASE_SET_991[@]}"; do
        run grep -q 'resolve-image' "$TEMPLATE_DIR/.github/workflows/$wf"
        assert_failure
    done
}

@test "release/automation workflows provision via setup-devkit-toolchain (#991)" {
    for wf in "${_RELEASE_SET_991[@]}"; do
        run grep -q 'setup-devkit-toolchain' "$TEMPLATE_DIR/.github/workflows/$wf"
        assert_success
    done
}

@test "release/automation resolvers use the resolve-toolchain composite (#991)" {
    for wf in "${_RELEASE_RESOLVERS_991[@]}"; do
        run grep -Eq 'uses: ./(.devkit-resolve/)?.github/actions/resolve-toolchain' "$TEMPLATE_DIR/.github/workflows/$wf"
        assert_success
    done
}

@test "reusable release workflows declare the toolchain_* inputs (#991)" {
    # release-core/publish are workflow_call reusables: the orchestrator resolves
    # ONCE and threads mode/image/version in; they must not re-resolve.
    for wf in release-core.yml release-publish.yml; do
        f="$TEMPLATE_DIR/.github/workflows/$wf"
        for input in 'toolchain_mode:' 'toolchain_image:' 'devkit_version:'; do
            run grep -q "$input" "$f"
            assert_success
        done
        # no own resolve-toolchain job in a reusable workflow.
        run grep -q 'resolve-toolchain' "$f"
        assert_failure
    done
}

@test "release orchestrator threads toolchain_* into the reusable calls (#991)" {
    f="$TEMPLATE_DIR/.github/workflows/release.yml"
    run grep -q 'uses: ./.devkit-resolve/.github/actions/resolve-toolchain' "$f"
    assert_success
    for input in 'toolchain_mode:' 'toolchain_image:' 'devkit_version:'; do
        run grep -q "$input" "$f"
        assert_success
    done
}

@test "release/CI workflows carry no stale python-shaped step labels (#1029)" {
    # The sync/test steps run language-neutral `just` recipes; their labels and
    # comments must not name Python (misleading on a Node/TS consumer).
    run grep -q 'Sync Python dependencies' "$TEMPLATE_DIR/.github/workflows/release-core.yml"
    assert_failure
    run grep -q 'Pytest' "$TEMPLATE_DIR/.github/workflows/ci.yml"
    assert_failure
}

@test "release-core builds+commits an opt-in bundle when a bundle recipe exists (#1029)" {
    # A repo that ships a committed build artifact (e.g. a JS action's ncc
    # dist/) defines a `bundle` just recipe; the release finalize flow detects
    # it via `just --summary`, runs `just bundle`, and commits the bundle as
    # part of the finalization commit. Language-neutral: no bundle recipe -> no-op.
    # The detect+build logic lives in the shared build-bundle action, which
    # prepare-release.yml also calls at prepare time (#1745).
    a="$TEMPLATE_DIR/.github/actions/build-bundle/action.yml"
    run grep -q 'just --summary' "$a"
    assert_success
    run grep -q 'just bundle' "$a"
    assert_success
    # Only the non-ignored dist/ files join CHANGELOG.md in the finalization
    # commit's FILE_PATHS -- the whole `dist` dir would force-add the gitignored
    # tsc/ncc emit via commit-action (#1159). The action computes the set
    # with git-add/.gitignore semantics and exposes it as an output.
    run grep -q 'git ls-files -co --exclude-standard -- dist' "$a"
    assert_success
    f="$TEMPLATE_DIR/.github/workflows/release-core.yml"
    run grep -q 'uses: ./.github/actions/build-bundle' "$f"
    assert_success
    run grep -q 'steps.artifact.outputs.dist_paths' "$f"
    assert_success
    run grep -q 'CHANGELOG.md,dist' "$f"
    assert_failure
}

@test "resolve-image action is removed from every rendered mode tree (#991)" {
    for mode in devcontainer direnv both bare; do
        ws="$(_shared_tree "$mode")"
        # the retired action directory must not be scaffolded into consumers.
        run test -d "$ws/.github/actions/resolve-image"
        assert_failure
        # and no converted workflow in the rendered tree references it.
        for wf in "${_RELEASE_SET_991[@]}"; do
            run grep -q 'resolve-image' "$ws/.github/workflows/$wf"
            assert_failure
        done
    done
}

# ── #989: container-only artifacts are mode-filtered out of direnv/bare ────────
# docs/container-ci-quirks.md documents in-image CI behavior (PREK_HOME cache,
# GHCR credential quirks) and is dead weight in the container-less modes. The
# scaffold filters it exactly like .devcontainer/: excluded from the copy,
# pruned on upgrade, and reflected truthfully in the preview report.

@test "container-ci-quirks.md ships in devcontainer/both but not direnv/bare (#989)" {
    for mode in devcontainer both; do
        ws="$(_shared_tree "$mode")"
        run test -f "$ws/docs/container-ci-quirks.md"
        assert_success
    done
    for mode in direnv bare; do
        ws="$(_shared_tree "$mode")"
        run test -f "$ws/docs/container-ci-quirks.md"
        assert_failure
    done
}

@test "direnv/bare upgrade prunes a previously scaffolded container-ci-quirks.md (#989)" {
    for mode in direnv bare; do
        ws="$BATS_TEST_TMPDIR/e2e-989-prune-$mode"
        mkdir -p "$ws/docs"
        printf '# stale container notes\n' >"$ws/docs/container-ci-quirks.md"
        run _scaffold "$mode" "$ws"
        assert_success
        run test -f "$ws/docs/container-ci-quirks.md"
        assert_failure
    done
}

@test "preview lists container-ci-quirks.md as DELETED on a direnv upgrade (#989)" {
    ws="$BATS_TEST_TMPDIR/e2e-989-preview-del"
    mkdir -p "$ws/docs"
    printf '# stale container notes\n' >"$ws/docs/container-ci-quirks.md"
    run _preview "$ws" --mode direnv
    assert_success
    assert_output --partial "DELETED"
    assert_output --partial "docs/container-ci-quirks.md"
    # side-effect-free: the preview left the file in place
    run test -f "$ws/docs/container-ci-quirks.md"
    assert_success
}

@test "preview does not list container-ci-quirks.md as ADDED on a fresh direnv scaffold (#989)" {
    ws="$BATS_TEST_TMPDIR/e2e-989-preview-add"
    mkdir -p "$ws"
    run _preview "$ws" --mode direnv
    assert_success
    refute_output --partial "docs/container-ci-quirks.md"
}

# ── language-aware managed .gitignore (#1024) ─────────────────────────────────
# .gitignore is a managed/overwritten scaffold file, so a consumer's hand-fix
# never survives an upgrade. The stock Python template blanket-ignored dist/
# (which breaks a JS Action that commits its bundled dist/index.js) and shipped
# no Node ignores at all. init-workspace.sh now detects the consumer language
# from marker files (package.json → node, pyproject.toml → python, Cargo.toml →
# rust) and assembles a language-neutral base + the matching per-language
# fragment on every (re)scaffold, so the correct ignore set is upgrade-persistent.

@test "scaffold .gitignore for a Node consumer ignores node_modules et al, never dist/ (#1024)" {
    ws="$BATS_TEST_TMPDIR/e2e-1024-node-gi"
    mkdir -p "$ws"
    run _clone_shared node-both "$ws"
    assert_success
    run cat "$ws/.gitignore"
    assert_success
    assert_line 'node_modules/'
    assert_line '*.tsbuildinfo'
    assert_line 'coverage/'
    assert_line '.nyc_output/'
    # A JS Action commits its bundled dist/index.js — no blanket dist/ ignore.
    refute_line 'dist/'
}

@test "scaffold .gitignore for a Python consumer keeps the Python ignores incl. dist/ (#1024)" {
    ws="$BATS_TEST_TMPDIR/e2e-1024-py-gi"
    mkdir -p "$ws"
    run _clone_shared python-both "$ws"
    assert_success
    run cat "$ws/.gitignore"
    assert_success
    assert_line 'dist/'
    assert_line '__pycache__/'
    # Python must not receive the Node-only ignore set.
    refute_line 'node_modules/'
}

@test "scaffold .gitignore for a language-neutral consumer is base-only (#1024)" {
    ws="$BATS_TEST_TMPDIR/e2e-1024-neutral-gi"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run cat "$ws/.gitignore"
    assert_success
    # Base entries every repo gets, regardless of language.
    assert_line '.direnv/'
    assert_line 'justfile.local'
    # No language-specific leakage without a marker file.
    refute_line 'node_modules/'
    refute_line 'dist/'
}

# ── language-aware codeql matrix (#1025) ──────────────────────────────────────
# .github/workflows/codeql.yml is a managed/overwritten scaffold file whose
# matrix was hardcoded to ['python', 'actions']. On a repo with no Python the
# python leg fails ("no source code seen"). init-workspace.sh now rewrites the
# matrix from the SAME language detection as the .gitignore (#1024): python →
# python, node → javascript-typescript, rust → omitted (CodeQL rust caveat);
# `actions` is always analyzed. The conflict with GitHub's default code-scanning
# setup is documented in the rendered workflow.

@test "scaffold codeql matrix for a Node consumer is javascript-typescript + actions (#1025)" {
    ws="$BATS_TEST_TMPDIR/e2e-1025-node-cq"
    mkdir -p "$ws"
    run _clone_shared node-both "$ws"
    assert_success
    run grep -E '^[[:space:]]*language:' "$ws/.github/workflows/codeql.yml"
    assert_success
    assert_output --partial "'javascript-typescript'"
    assert_output --partial "'actions'"
    refute_output --partial "'python'"
}

@test "scaffold codeql matrix for a Python consumer is python + actions (#1025)" {
    ws="$BATS_TEST_TMPDIR/e2e-1025-py-cq"
    mkdir -p "$ws"
    run _clone_shared python-both "$ws"
    assert_success
    run grep -E '^[[:space:]]*language:' "$ws/.github/workflows/codeql.yml"
    assert_success
    assert_output --partial "'python'"
    assert_output --partial "'actions'"
    refute_output --partial "'javascript-typescript'"
}

@test "scaffold codeql matrix for a Rust consumer omits the language leg, keeps actions (#1025)" {
    ws="$BATS_TEST_TMPDIR/e2e-1025-rust-cq"
    mkdir -p "$ws"
    run _clone_shared cargo-both "$ws"
    assert_success
    run grep -E '^[[:space:]]*language:' "$ws/.github/workflows/codeql.yml"
    assert_success
    assert_output --partial "'actions'"
    refute_output --partial "'rust'"
    refute_output --partial "'python'"
}

@test "scaffold codeql.yml documents the GitHub default code-scanning conflict (#1025)" {
    ws="$BATS_TEST_TMPDIR/e2e-1025-doc"
    mkdir -p "$ws"
    run _clone_shared node-both "$ws"
    assert_success
    run cat "$ws/.github/workflows/codeql.yml"
    assert_success
    assert_output --partial "default code-scanning setup"
}

# ── language-aware codeql push paths filter (#1142) ───────────────────────────
# The push-to-main trigger's `paths:` filter was hardcoded to '**.py' alongside
# the '.github/workflows/**' catch-all, so on a Node consumer a push touching
# only TS/JS never triggered the post-merge CodeQL scan (only the unfiltered PR
# trigger caught it). init-workspace.sh now renders the push `paths:` from the
# SAME language detection as the matrix (#1025): python → '**.py'; node →
# '**.ts'/'**.js'/'**.mjs'/'**.cjs'; rust omits its source globs; the
# '.github/workflows/**' catch-all is always kept. Because codeql.yml is a
# managed file, this stops consumer hand-fixes being reverted on upgrade.

@test "scaffold codeql push paths for a Node consumer are TS/JS globs + workflows (#1142)" {
    ws="$BATS_TEST_TMPDIR/e2e-1142-node-paths"
    mkdir -p "$ws"
    run _clone_shared node-both "$ws"
    assert_success
    run cat "$ws/.github/workflows/codeql.yml"
    assert_success
    assert_output --partial "'**.ts'"
    assert_output --partial "'**.js'"
    assert_output --partial "'**.mjs'"
    assert_output --partial "'**.cjs'"
    assert_output --partial "'.github/workflows/**'"
    refute_output --partial "'**.py'"
}

@test "scaffold codeql push paths for a Python consumer are '**.py' + workflows (#1142)" {
    ws="$BATS_TEST_TMPDIR/e2e-1142-py-paths"
    mkdir -p "$ws"
    run _clone_shared python-both "$ws"
    assert_success
    run cat "$ws/.github/workflows/codeql.yml"
    assert_success
    assert_output --partial "'**.py'"
    assert_output --partial "'.github/workflows/**'"
    refute_output --partial "'**.ts'"
}

@test "scaffold codeql push paths for a Rust consumer are workflows-only (#1142)" {
    ws="$BATS_TEST_TMPDIR/e2e-1142-rust-paths"
    mkdir -p "$ws"
    run _clone_shared cargo-both "$ws"
    assert_success
    run cat "$ws/.github/workflows/codeql.yml"
    assert_success
    assert_output --partial "'.github/workflows/**'"
    refute_output --partial "'**.py'"
    refute_output --partial "'**.ts'"
}

@test "scaffold codeql push paths for a marker-less consumer are workflows-only (#1142)" {
    ws="$BATS_TEST_TMPDIR/e2e-1142-bare-paths"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run cat "$ws/.github/workflows/codeql.yml"
    assert_success
    assert_output --partial "'.github/workflows/**'"
    refute_output --partial "'**.py'"
    refute_output --partial "'**.ts'"
}

# ── nix consumer detection + gitignore fragment (#1171) ───────────────────────
# A repo is nix-oriented when it carries *.nix files BEYOND the scaffold-managed
# ./flake.nix (which every direnv scaffold ships — so flake.nix alone cannot be
# the marker without false-positiving on every direnv consumer at re-scaffold
# time). The beyond-flake.nix rule is deterministic and re-scaffold-safe. A
# detected nix repo appends the nix.gitignore fragment (result/result-* build
# symlinks). nix is NOT a CodeQL language, so the matrix is unchanged (same
# treatment as rust: the language leg is omitted).

@test "scaffold .gitignore for a nix consumer ignores result symlinks (#1171)" {
    ws="$BATS_TEST_TMPDIR/e2e-1171-nix-gi"
    # The fixture seeds a *.nix file beyond the managed root flake.nix, which is
    # what marks the repo as nix; `_clone_shared` needs the target empty.
    mkdir -p "$ws"
    run _clone_shared nix-module-both "$ws"
    assert_success
    run cat "$ws/.gitignore"
    assert_success
    assert_line 'result'
    assert_line 'result-*'
}

@test "scaffold .gitignore for a flake.nix-only consumer is not nix (#1171)" {
    # Re-scaffold trap: every direnv consumer ships ./flake.nix. flake.nix alone
    # must NOT trigger nix detection, or re-scaffold would false-positive on all
    # of them. Pre-place ONLY the root flake.nix (no other *.nix).
    ws="$BATS_TEST_TMPDIR/e2e-1171-flake-only"
    mkdir -p "$ws"
    printf '{ outputs = _: { }; }\n' >"$ws/flake.nix"
    run _scaffold both "$ws"
    assert_success
    run cat "$ws/.gitignore"
    assert_success
    refute_line 'result'
    refute_line 'result-*'
}

@test "scaffold codeql matrix for a nix consumer omits the language leg, keeps actions (#1171)" {
    ws="$BATS_TEST_TMPDIR/e2e-1171-nix-cq"
    mkdir -p "$ws"
    run _clone_shared nix-module-both "$ws"
    assert_success
    run grep -E '^[[:space:]]*language:' "$ws/.github/workflows/codeql.yml"
    assert_success
    assert_output --partial "'actions'"
    refute_output --partial "'nix'"
    refute_output --partial "'python'"
}

# ── first-scaffold npm justfile.project recipes for Node consumers (#1027) ─────
# justfile.project is a PRESERVE_FILE: the stock template ships uv/pyproject
# recipes, which no-op for a Node repo whose CI still calls `just sync|test`.
# On the FIRST scaffold of a Node consumer (package.json present, no existing
# justfile.project) init-workspace.sh seeds npm-mapped recipes instead of the
# default template, so `just sync` = `npm ci`, plus lint/test/build/bundle. An
# EXISTING justfile.project is consumer-owned and never touched.

@test "first scaffold of a Node consumer seeds npm justfile.project recipes (#1027)" {
    ws="$BATS_TEST_TMPDIR/e2e-1027-node-seed"
    mkdir -p "$ws"
    run _clone_shared node-both "$ws"
    assert_success
    run cat "$ws/justfile.project"
    assert_success
    # sync = npm ci (the CI contract recipe every mode calls).
    assert_output --partial 'npm ci'
    # The npm-mapped quality/build recipes are present by name.
    assert_output --partial 'sync'
    assert_output --partial 'test'
    assert_output --partial 'build'
    assert_output --partial 'bundle'
    # ncc (bundle) and tsc (build) are the Action-runtime mappings.
    assert_output --partial 'ncc'
    # The Python default template must NOT have been used.
    refute_output --partial 'uv sync'
}

@test "first scaffold of a Node consumer substitutes the project placeholder (#1027)" {
    ws="$BATS_TEST_TMPDIR/e2e-1027-node-subst"
    mkdir -p "$ws"
    run _clone_shared node-both "$ws"
    assert_success
    run cat "$ws/justfile.project"
    assert_success
    # The seed carries the {{SHORT_NAME}} token, resolved by the substitution
    # pass like every managed file (SHORT_NAME=testproj in the _scaffold helper).
    assert_output --partial 'testproj'
    refute_output --partial '{{SHORT_NAME}}'
}

@test "an existing justfile.project is never replaced by the Node seed (#1027)" {
    ws="$BATS_TEST_TMPDIR/e2e-1027-node-preserve"
    mkdir -p "$ws"
    printf '{ "name": "probe" }\n' >"$ws/package.json"
    printf '# consumer-owned recipes\nmy-custom-recipe:\n\t@echo mine\n' \
        >"$ws/justfile.project"
    run _scaffold both "$ws"
    assert_success
    run cat "$ws/justfile.project"
    assert_success
    # The consumer file is preserved verbatim — the seed must not clobber it.
    assert_output --partial 'my-custom-recipe'
    refute_output --partial 'npm ci'
}

@test "first scaffold of a Python consumer keeps the uv template, not npm (#1027)" {
    ws="$BATS_TEST_TMPDIR/e2e-1027-py-notseeded"
    mkdir -p "$ws"
    run _clone_shared python-both "$ws"
    assert_success
    run cat "$ws/justfile.project"
    assert_success
    # No package.json marker, so the Node seed must not apply.
    assert_output --partial 'uv sync'
    refute_output --partial 'npm ci'
}

@test "first scaffold of a language-neutral consumer keeps the default template (#1027)" {
    ws="$BATS_TEST_TMPDIR/e2e-1027-neutral-notseeded"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run cat "$ws/justfile.project"
    assert_success
    refute_output --partial 'npm ci'
}

# ── the Node justfile.project seed carries the preserved banner (#1055) ────────
# The node.justfile.project seed lives outside assets/workspace/, so the #1036
# banner pass never touched it — a first-scaffold Node justfile.project lacked
# the preserved banner every other consumer-owned file carries (and that the uv
# template it replaces does carry). The banner is stamped into the seed by the
# sync-manifest banner pass, so a first-scaffolded Node justfile.project opens
# with it.

@test "a first-scaffolded Node justfile.project carries the preserved banner (#1055)" {
    ws="$BATS_TEST_TMPDIR/e2e-1055-node-banner"
    mkdir -p "$ws"
    run _clone_shared node-both "$ws"
    assert_success
    run head -1 "$ws/justfile.project"
    assert_success
    assert_output --partial 'Seeded by vigOS devkit'
}

# ── Rust cold adoption: justfile, tool configs, flake (#1496, #1810) ──────────
# A Rust repo used to get the Python justfile.project, whose recipes skip
# without a pyproject.toml, so `just lint` / `just test` compiled nothing and
# CI went green on a build of nothing. The first scaffold of a Rust consumer
# now seeds cargo recipes (L4), the pack's base tool configs (L1) and, on a
# fresh direnv scaffold, a flake on lib.mkRustProject.

@test "first scaffold of a Rust consumer seeds cargo justfile.project recipes (#1496)" {
    ws="$BATS_TEST_TMPDIR/e2e-1496-rust-seed"
    mkdir -p "$ws"
    run _clone_shared cargo-both "$ws"
    assert_success
    run cat "$ws/justfile.project"
    assert_success
    assert_output --partial 'cargo test --workspace'
    assert_output --partial 'cargo clippy --workspace --all-targets'
    assert_output --partial 'cargo fmt --all --check'
    assert_output --partial 'cargo fetch'
    # The Python template must NOT have been used: its recipes skip without a
    # pyproject.toml, which is the silent no-op this seed exists to end.
    refute_output --partial 'uv sync'
    refute_output --partial 'npm ci'
    # Placeholder resolved like every other managed file.
    assert_output --partial 'testproj'
    refute_output --partial '{{SHORT_NAME}}'
}

@test "the Rust justfile.project seed carries the preserved banner (#1496)" {
    ws="$BATS_TEST_TMPDIR/e2e-1496-rust-banner"
    mkdir -p "$ws"
    run _clone_shared cargo-both "$ws"
    assert_success
    run head -1 "$ws/justfile.project"
    assert_output --partial 'Seeded by vigOS devkit'
}

@test "an existing justfile.project is never replaced by the Rust seed (#1496)" {
    ws="$BATS_TEST_TMPDIR/e2e-1496-rust-preserve"
    mkdir -p "$ws"
    printf '[package]\nname = "probe"\n' >"$ws/Cargo.toml"
    printf '# consumer-owned recipes\nmy-custom-recipe:\n\t@echo mine\n' \
        >"$ws/justfile.project"
    run _scaffold both "$ws"
    assert_success
    run cat "$ws/justfile.project"
    assert_output --partial 'my-custom-recipe'
    refute_output --partial 'cargo test'
}

@test "a Rust consumer gets the pack's base tool configs (#1496)" {
    ws="$BATS_TEST_TMPDIR/e2e-1496-rust-statics"
    mkdir -p "$ws"
    run _clone_shared cargo-both "$ws"
    assert_success
    local f
    for f in rustfmt.toml clippy.toml deny.toml; do
        assert_file_exists "$ws/$f"
        run head -1 "$ws/$f"
        assert_output --partial 'Seeded by vigOS devkit'
    done
    # deny.toml is what turns on mkRustProject's `deny` check; it must not fail
    # an unpublished crate (the consumer-matrix fixture has no license field).
    run grep -A4 '^\[licenses\.private\]' "$ws/deny.toml"
    assert_output --partial 'ignore = true'
}

@test "the Rust tool configs are scaffold-once: an existing one is never replaced (#1496)" {
    ws="$BATS_TEST_TMPDIR/e2e-1496-rust-statics-preserve"
    mkdir -p "$ws"
    printf '[package]\nname = "probe"\n' >"$ws/Cargo.toml"
    printf '# mine\n[bans]\nmultiple-versions = "deny"\n' >"$ws/deny.toml"
    run _scaffold both "$ws"
    assert_success
    run cat "$ws/deny.toml"
    assert_output $'# mine\n[bans]\nmultiple-versions = "deny"'
    # The configs it did not have are still seeded.
    assert_file_exists "$ws/rustfmt.toml"
    assert_file_exists "$ws/clippy.toml"
}

@test "an existing Rust consumer's upgrade seeds no tool configs (#1496)" {
    # rust is already DECLARED: the repo owns its Rust policy. Dropping a
    # deny.toml into it would silently switch on mkRustProject's `deny` check
    # (it keys on the file's presence) and turn the upgrade PR red.
    ws="$BATS_TEST_TMPDIR/e2e-1496-rust-upgrade-no-statics"
    mkdir -p "$ws"
    printf '[package]\nname = "probe"\n' >"$ws/Cargo.toml"
    printf 'DEVKIT_LANGUAGES=rust\n' >"$ws/.vig-os"
    run _scaffold both "$ws"
    assert_success
    assert_file_not_exists "$ws/deny.toml"
    assert_file_not_exists "$ws/rustfmt.toml"
    assert_file_not_exists "$ws/clippy.toml"
}

@test "a dot-prefixed or .cargo/ tool config counts as present (#1496)" {
    ws="$BATS_TEST_TMPDIR/e2e-1496-rust-alias-configs"
    mkdir -p "$ws/.cargo"
    printf '[package]\nname = "probe"\n' >"$ws/Cargo.toml"
    printf 'max_width = 100\n' >"$ws/.rustfmt.toml"
    printf '[bans]\n' >"$ws/.cargo/deny.toml"
    run _scaffold both "$ws"
    assert_success
    assert_file_not_exists "$ws/rustfmt.toml"
    assert_file_not_exists "$ws/deny.toml"
    assert_file_exists "$ws/clippy.toml"
}

@test "--preview lists the Rust tool configs it would seed, and seeds nothing (#1496)" {
    ws="$BATS_TEST_TMPDIR/e2e-1496-preview-statics"
    mkdir -p "$ws"
    printf '[package]\nname = "probe"\n' >"$ws/Cargo.toml"
    printf 'max_width = 100\n' >"$ws/.rustfmt.toml"
    printf 'DEVKIT_MODE=both\n' >"$ws/.vig-os"
    run _preview "$ws" --force
    assert_success
    assert_output --partial '+  deny.toml (rust pack base config)'
    assert_output --partial '+  clippy.toml (rust pack base config)'
    # .rustfmt.toml is an equivalent: not offered.
    refute_output --partial 'rustfmt.toml (rust pack base config)'
    assert_file_not_exists "$ws/deny.toml"
}

@test "a non-Rust consumer gets none of the Rust tool configs (#1496)" {
    ws="$BATS_TEST_TMPDIR/e2e-1496-neutral-no-statics"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    assert_file_not_exists "$ws/rustfmt.toml"
    assert_file_not_exists "$ws/clippy.toml"
    assert_file_not_exists "$ws/deny.toml"
}

@test "a fresh direnv scaffold of a Rust consumer seeds the mkRustProject flake (#1496)" {
    ws="$BATS_TEST_TMPDIR/e2e-1496-rust-flake"
    mkdir -p "$ws"
    run _clone_shared cargo-direnv "$ws"
    assert_success
    run cat "$ws/flake.nix"
    assert_success
    assert_output --partial 'vigos.lib.mkRustProject'
    refute_output --partial 'vigos.lib.mkProjectShell'
    # statix-clean output wiring (#1810).
    assert_output --partial 'inherit (rust) checks packages;'
    # The #1167 flake-hooks default still lands: its anchor line exists in the
    # Rust flake too, so `hooks = { };` was inserted.
    assert_output --partial 'hooks = { };'
}

@test "the Rust flake forwards every .vig-os hook setting (#1810)" {
    ws="$BATS_TEST_TMPDIR/e2e-1810-rust-flake-knobs"
    mkdir -p "$ws"
    run _clone_shared cargo-direnv "$ws"
    assert_success
    local arg
    for arg in workflow branchTypes commitTypes refsPolicy refsOptionalTypes; do
        run grep -c "builtins.functionArgs vigos.lib.mkRustProject ? $arg" "$ws/flake.nix"
        assert_output 1
    done
}

@test "an existing flake.nix is never replaced by the Rust flake (#1496)" {
    ws="$BATS_TEST_TMPDIR/e2e-1496-rust-flake-preserve"
    mkdir -p "$ws"
    printf '[package]\nname = "probe"\n' >"$ws/Cargo.toml"
    printf '{ outputs = _: { }; }\n' >"$ws/flake.nix"
    run _scaffold direnv "$ws"
    assert_success
    run cat "$ws/flake.nix"
    assert_output '{ outputs = _: { }; }'
}

# ── upgrade preflight: untracked build output the upgrade will ignore (#1826) ─
# install.sh forwards the tree's untracked paths as DEVKIT_PREFLIGHT_UNTRACKED.
# A path the UPGRADED root .gitignore covers (template base + the detected
# languages' fragments + .gitignore.project) is left in place; anything else
# refuses the upgrade before a single file is written.

@test "preflight: a Rust repo's untracked target/ does not block the upgrade (#1826)" {
    ws="$BATS_TEST_TMPDIR/e2e-1826-target"
    mkdir -p "$ws/target/debug"
    printf '[package]\nname = "probe"\n' >"$ws/Cargo.toml"
    DEVKIT_PREFLIGHT_UNTRACKED=$'Cargo.toml\ntarget/' run _scaffold both "$ws"
    assert_failure
    # Cargo.toml is a real untracked change: it is named, target/ is not.
    assert_output --partial 'refusing to upgrade on a dirty tree'
    assert_output --partial '    Cargo.toml'
    refute_output --partial '    target/'

    ws="$BATS_TEST_TMPDIR/e2e-1826-target-only"
    mkdir -p "$ws/target/debug"
    printf '[package]\nname = "probe"\n' >"$ws/Cargo.toml"
    DEVKIT_PREFLIGHT_UNTRACKED='target/' run _scaffold both "$ws"
    assert_success
    assert_output --partial 'left in place: target/'
    assert_file_exists "$ws/.vig-os"
}

@test "preflight: an untracked path the upgrade will not ignore refuses before writing anything (#1826)" {
    ws="$BATS_TEST_TMPDIR/e2e-1826-refuse"
    mkdir -p "$ws"
    printf '[package]\nname = "probe"\n' >"$ws/Cargo.toml"
    printf 'wip\n' >"$ws/notes.txt"
    DEVKIT_PREFLIGHT_UNTRACKED=$'notes.txt\ntarget/' run _scaffold both "$ws"
    assert_failure
    assert_output --partial '    notes.txt'
    assert_output --partial '--allow-untracked'
    assert_output --partial '--skip-preflight'
    assert_file_not_exists "$ws/.vig-os"
    assert_file_not_exists "$ws/justfile"
}

@test "preflight: build output of an undetected language is not excused (#1826)" {
    ws="$BATS_TEST_TMPDIR/e2e-1826-undetected"
    mkdir -p "$ws/node_modules/x"
    # No package.json: the Node fragment will not be in the upgraded
    # .gitignore, so node_modules/ would land in the upgrade's diff.
    DEVKIT_PREFLIGHT_UNTRACKED='node_modules/' run _scaffold both "$ws"
    assert_failure
    assert_output --partial '    node_modules/'
}

@test "preflight: a flake-hooks consumer's untracked store symlink counts as covered (#1826)" {
    # render_gitignore adds `.pre-commit-config.yaml` for a /nix/store symlink
    # (#1092); the guard must assemble the same rules, not a hand-copied subset.
    ws="$BATS_TEST_TMPDIR/e2e-1826-store-symlink"
    mkdir -p "$ws"
    ln -s /nix/store/00000000000000000000000000000000-pre-commit-config.json "$ws/.pre-commit-config.yaml"
    DEVKIT_PREFLIGHT_UNTRACKED='.pre-commit-config.yaml' run _scaffold direnv "$ws"
    assert_success
    assert_output --partial 'left in place: .pre-commit-config.yaml'
}

@test "preflight: .gitignore.project entries count as covered (#1826)" {
    ws="$BATS_TEST_TMPDIR/e2e-1826-project-ignore"
    mkdir -p "$ws/scratch"
    printf 'scratch/\n' >"$ws/.gitignore.project"
    DEVKIT_PREFLIGHT_UNTRACKED='scratch/' run _scaffold both "$ws"
    assert_success
    assert_output --partial 'left in place: scratch/'
}

# ── a Rust repo whose preserved files bypass the pack is told so (#1831) ─────
# flake.nix and justfile.project are PRESERVE_FILES, so a repo that was
# scaffolded before it had a Cargo.toml (or before #1496) keeps a flake that
# never reaches lib.mkRustProject and recipes that never run cargo. The scaffold
# cannot rewrite them; it names the gap and the doc section that closes it.

@test "a Rust repo with a preserved non-pack flake.nix is pointed at mkRustProject (#1831)" {
    ws="$BATS_TEST_TMPDIR/e2e-1831-flake-notice"
    mkdir -p "$ws"
    printf '[package]\nname = "probe"\n' >"$ws/Cargo.toml"
    printf '{ outputs = _: { }; }\n' >"$ws/flake.nix"
    run _scaffold direnv "$ws"
    assert_success
    assert_output --partial 'flake.nix does not use vigos.lib.mkRustProject'
    assert_output --partial 'docs/MIGRATION.md#rust-projects-the-rust-pack'
}

@test "a Rust repo with a preserved non-cargo justfile.project is told its recipes skip Rust (#1831)" {
    ws="$BATS_TEST_TMPDIR/e2e-1831-justfile-notice"
    mkdir -p "$ws"
    printf '[package]\nname = "probe"\n' >"$ws/Cargo.toml"
    printf '# consumer-owned recipes\ntest:\n\t@echo none\n' >"$ws/justfile.project"
    run _scaffold both "$ws"
    assert_success
    assert_output --partial 'justfile.project never runs cargo'
    assert_output --partial 'docs/MIGRATION.md#rust-projects-the-rust-pack'
}

@test "a justfile.project that mentions cargo only in a comment still gets the notice (#1831)" {
    ws="$BATS_TEST_TMPDIR/e2e-1831-justfile-comment"
    mkdir -p "$ws"
    printf '[package]\nname = "probe"\n' >"$ws/Cargo.toml"
    printf '# TODO: switch these to cargo\ntest:\n\t@echo none\n' >"$ws/justfile.project"
    run _scaffold both "$ws"
    assert_success
    assert_output --partial 'justfile.project never runs cargo'
}

@test "a fresh Rust scaffold gets no bypass notice (#1831)" {
    ws="$BATS_TEST_TMPDIR/e2e-1831-no-notice"
    mkdir -p "$ws"
    printf '[package]\nname = "probe"\n' >"$ws/Cargo.toml"
    run _scaffold direnv "$ws"
    assert_success
    refute_output --partial 'does not use vigos.lib.mkRustProject'
    refute_output --partial 'never runs cargo'
}

@test "a fresh direnv scaffold of a non-Rust consumer keeps the mkProjectShell flake (#1496)" {
    ws="$BATS_TEST_TMPDIR/e2e-1496-neutral-flake"
    mkdir -p "$ws"
    run _clone_shared direnv "$ws"
    assert_success
    run cat "$ws/flake.nix"
    assert_output --partial 'vigos.lib.mkProjectShell'
    refute_output --partial 'mkRustProject'
}

# ── consumer-owned durable root ignores: .gitignore.project (#1092) ────────────
# The managed root .gitignore is overwritten on every upgrade, and git honors a
# repo-ROOT ignore only from that root .gitignore — so consumers had no durable
# committed home for root-level ignores. .gitignore.project is a PRESERVE_FILE
# (mirroring justfile.project) whose contents init-workspace.sh appends to the
# regenerated .gitignore after the per-language fragments, so root-level consumer
# ignores survive every regeneration.

@test "template ships a .gitignore.project (#1092)" {
    run test -f "$TEMPLATE_DIR/.gitignore.project"
    assert_success
}

# (upgrade preservation of a customized .gitignore.project is covered by the
# table-driven preserved-configs test above)

@test "rendered .gitignore appends the consumer .gitignore.project contents (#1092)" {
    ws="$BATS_TEST_TMPDIR/e2e-1092-append"
    mkdir -p "$ws"
    printf '# SENTINEL-1092 consumer root ignores\n/scratch-local/\n' \
        >"$ws/.gitignore.project"
    run _scaffold both "$ws"
    assert_success
    run cat "$ws/.gitignore"
    assert_success
    # The consumer's durable root ignore is folded into the regenerated file.
    assert_line '/scratch-local/'
}

@test "scaffold .gitignore ignores dist/src/ byproducts but keeps dist/index.js tracked (#1092)" {
    ws="$BATS_TEST_TMPDIR/e2e-1092-node-dist"
    mkdir -p "$ws"
    run _clone_shared node-both "$ws"
    assert_success
    run cat "$ws/.gitignore"
    assert_success
    # tsc/ncc declaration output under dist/src/ is ignored ...
    assert_line 'dist/src/'
    # ... but no blanket dist/ ignore (the committed bundle must stay tracked).
    refute_line 'dist/'
    # Behavioral proof: git honors the ignore for dist/src/ output, not the bundle.
    git -C "$ws" init -q
    mkdir -p "$ws/dist/src"
    printf 'x\n' >"$ws/dist/index.js"
    printf 'x\n' >"$ws/dist/src/index.d.ts"
    run git -C "$ws" check-ignore dist/src/index.d.ts
    assert_success
    run git -C "$ws" check-ignore dist/index.js
    assert_failure
}

# ── flake-hooks opt-in seeds the .pre-commit-config.yaml ignore (#1092) ────────
# A consumer that opts into flake-generated hooks (hooks = { } in flake.nix) gets
# .pre-commit-config.yaml installed as a /nix/store symlink, which must be
# gitignored (committing it pushes a machine-local, broken symlink). The seed is
# gated STRICTLY on the store-symlink condition, so a hand-managed consumer that
# commits a real .pre-commit-config.yaml file is never affected.

@test "flake-hooks store-symlink seeds the .pre-commit-config.yaml ignore (#1092)" {
    ws="$BATS_TEST_TMPDIR/e2e-1092-flakehooks"
    mkdir -p "$ws"
    # A real /nix/store-shaped target so the preserve exclude keeps the symlink
    # (the exclude guard uses -e, which follows the link) and readlink sees the
    # /nix/store/ path the seed gates on.
    store="$BATS_TEST_TMPDIR/nix/store/abc123-hooks"
    mkdir -p "$store"
    printf 'repos: []\n' >"$store/pre-commit-config.yaml"
    ln -s "$store/pre-commit-config.yaml" "$ws/.pre-commit-config.yaml"
    run _scaffold both "$ws"
    assert_success
    run cat "$ws/.gitignore"
    assert_success
    assert_line '.pre-commit-config.yaml'
}

@test "a hand-managed real .pre-commit-config.yaml is NOT seeded into .gitignore (#1092)" {
    ws="$BATS_TEST_TMPDIR/e2e-1092-realconfig"
    mkdir -p "$ws"
    # A committed regular file (not a store symlink): the consumer owns it and
    # tracks it, so it must never be auto-ignored.
    printf 'repos: []\n' >"$ws/.pre-commit-config.yaml"
    run _scaffold both "$ws"
    assert_success
    run cat "$ws/.gitignore"
    assert_success
    refute_line '.pre-commit-config.yaml'
}

# ── migrate hand-added root ignores into .gitignore.project (#1111) ────────────
# The #1092 fix made .gitignore.project the durable home for repo-root ignores,
# but the upgrade that INTRODUCES it seeds it empty — so any ignores a consumer
# had hand-added directly to the managed (regenerated) root .gitignore were
# silently dropped. init-workspace snapshots the pre-overwrite root .gitignore
# and migrates its consumer-added, non-managed lines into .gitignore.project,
# whence render_gitignore folds them back into the regenerated root .gitignore.

@test "upgrade migrates consumer-added root .gitignore lines into .gitignore.project (#1111)" {
    ws="$BATS_TEST_TMPDIR/e2e-1111-migrate"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    # Consumer hand-adds root ignores to the managed root .gitignore, as they had
    # to before .gitignore.project existed (#1092).
    printf '.DS_Store\nmy-secret-dir/\n' >>"$ws/.gitignore"
    run _upgrade both "$ws"
    assert_success
    # The upgrade note (fix variant (b)) lists what was rescued.
    assert_output --partial 'Migrated 2 consumer line'
    # Hand-added lines are recovered into the durable, preserved home ...
    run grep -qxF '.DS_Store' "$ws/.gitignore.project"
    assert_success
    run grep -qxF 'my-secret-dir/' "$ws/.gitignore.project"
    assert_success
    # ... and stay effective in the regenerated root .gitignore.
    run grep -qxF '.DS_Store' "$ws/.gitignore"
    assert_success
    run grep -qxF 'my-secret-dir/' "$ws/.gitignore"
    assert_success
}

@test "a second upgrade does not re-migrate already-migrated root ignores (#1111)" {
    ws="$BATS_TEST_TMPDIR/e2e-1111-idempotent"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    printf '.DS_Store\nmy-secret-dir/\n' >>"$ws/.gitignore"
    run _upgrade both "$ws"
    assert_success
    run _upgrade both "$ws"
    assert_success
    # The second upgrade migrates nothing new (idempotent) ...
    refute_output --partial 'Migrated'
    # ... and the migrated line appears exactly once in .gitignore.project.
    run grep -cxF '.DS_Store' "$ws/.gitignore.project"
    assert_output '1'
}

@test "managed template/fragment ignore lines are never migrated into .gitignore.project (#1111)" {
    ws="$BATS_TEST_TMPDIR/e2e-1111-managed"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    # Add one genuinely consumer-owned line to the managed root .gitignore.
    printf 'consumer-only-dir/\n' >>"$ws/.gitignore"
    run _upgrade both "$ws"
    assert_success
    # The consumer's own line migrates ...
    run grep -qxF 'consumer-only-dir/' "$ws/.gitignore.project"
    assert_success
    # ... but a managed template-base line (justfile.local) is NOT copied in:
    # it is already provided by the regenerated root .gitignore.
    run grep -qxF 'justfile.local' "$ws/.gitignore.project"
    assert_failure
}

# ── never migrate scaffold-committed or template gitignore lines (#1145) ──────
# Field report: the sync-issues-action 1.3.0 deploy (vig-os/sync-issues-action
# #106 / PR #108) showed migrate_root_gitignore copying (1) `.envrc` — a
# scaffold-COMMITTED file (#640) — into .gitignore.project, silently keeping the
# scaffolded .envrc untracked on every clone, and (2) ~90 lines of stale Python
# template junk into a Node repo's consumer-owned file, because the managed set
# only included the DETECTED languages' fragments.

@test "scaffold-committed .envrc is never migrated into .gitignore.project (#1145)" {
    ws="$BATS_TEST_TMPDIR/e2e-1145-envrc"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    # The old Python-template root .gitignore shipped an `.envrc` entry; in
    # direnv mode .envrc is a scaffold-committed file, so migrating the entry
    # would shadow it and break nix-direnv onboarding on every clone.
    printf '.envrc\nconsumer-only-dir/\n' >>"$ws/.gitignore"
    run _upgrade both "$ws"
    assert_success
    # The scaffold-committed file's entry is NOT migrated ...
    run grep -qxF '.envrc' "$ws/.gitignore.project"
    assert_failure
    # ... while the genuine consumer line IS.
    run grep -qxF 'consumer-only-dir/' "$ws/.gitignore.project"
    assert_success
    # And the scaffolded .envrc is not git-ignored after the upgrade.
    git init -q "$ws"
    run git -C "$ws" check-ignore .envrc
    assert_failure
}

@test "stale lines from a NON-detected language fragment are never migrated (#1145)" {
    ws="$BATS_TEST_TMPDIR/e2e-1145-crosslang"
    mkdir -p "$ws"
    # Node-only marker: python is NOT among the detected languages.
    run _clone_shared node-both "$ws"
    assert_success
    # The repo once used the Python-flavored managed template; its old root
    # .gitignore still carries Python fragment lines. Those are devkit template
    # material, not consumer-authored — they must not be migrated.
    printf '__pycache__/\nconsumer-only-dir/\n' >>"$ws/.gitignore"
    run _upgrade both "$ws"
    assert_success
    run grep -qxF '__pycache__/' "$ws/.gitignore.project"
    assert_failure
    run grep -qxF 'consumer-only-dir/' "$ws/.gitignore.project"
    assert_success
}

# ── dangling /nix/store symlink is preserved and seeds the ignore (#1117) ──────
# In direnv mode the flake generates .pre-commit-config.yaml as a symlink into
# the HOST /nix/store, which is NOT mounted inside the devcontainer image where
# init-workspace runs. So the symlink is DANGLING from the container's view: `-e`
# (which follows the link) reports it absent, the preserve/exclude gate emits no
# --exclude, and `rsync -avL` copies the template over it — destroying the
# flake-generated config AND skipping the #1092 ignore seed. The presence gates
# must treat a symlink of any kind (even dangling) as present.

@test "a dangling /nix/store .pre-commit-config.yaml symlink survives upgrade and seeds the ignore (#1117)" {
    ws="$BATS_TEST_TMPDIR/e2e-1117-dangling"
    mkdir -p "$ws"
    # A /nix/store-shaped target that does NOT exist (the host store is not
    # mounted): the symlink is dangling from the container's viewpoint.
    target="/nix/store/0000000000000000000000000000000-hooks/pre-commit-config.yaml"
    ln -s "$target" "$ws/.pre-commit-config.yaml"
    run _scaffold both "$ws"
    assert_success
    # (1) The symlink survives untouched — the template was NOT written over it.
    run test -L "$ws/.pre-commit-config.yaml"
    assert_success
    run readlink "$ws/.pre-commit-config.yaml"
    assert_success
    assert_output "$target"
    # (2) The #1092 ignore seed still fires (the symlink was present at seed time).
    run cat "$ws/.gitignore"
    assert_success
    assert_line '.pre-commit-config.yaml'
}

@test "--preview classifies a dangling /nix/store .pre-commit-config.yaml symlink as PRESERVED (#1117)" {
    ws="$BATS_TEST_TMPDIR/e2e-1117-dangling-preview"
    mkdir -p "$ws"
    target="/nix/store/0000000000000000000000000000000-hooks/pre-commit-config.yaml"
    ln -s "$target" "$ws/.pre-commit-config.yaml"
    local stub="$BATS_TEST_TMPDIR/stub-bin"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/just"
    run env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --preview --no-prompts --mode both
    assert_success
    assert_line '  ✓  .pre-commit-config.yaml'
}

# ── scaffold chmod scope for consumer .sh files (#1195) ───────────────────────
# The post-copy "restore executable permissions" sweep must set +x only on the
# scaffold-delivered script set (the template's .sh files), never on a
# consumer's own sourced-only .sh libraries. A blanket `find … -name '*.sh'`
# re-dirtied preserved consumer libs (mode 644 → 755) on every --force
# re-scaffold — observed in a consumer repo (#1195).

@test "scaffold chmod +x skips a consumer's pre-existing sourced .sh lib (#1195)" {
    ws="$BATS_TEST_TMPDIR/e2e-1195-chmod-scope"
    mkdir -p "$ws/lib"
    # Consumer-owned, sourced-only library: not a template path, intentionally
    # non-executable (644). The scaffold must leave its mode untouched.
    printf '#!/usr/bin/env bash\n# sourced, never executed\n' >"$ws/lib/consumer-lib.sh"
    chmod 644 "$ws/lib/consumer-lib.sh"
    run _scaffold both "$ws"
    assert_success
    # (a) the consumer's sourced lib keeps its non-executable mode
    run test -x "$ws/lib/consumer-lib.sh"
    assert_failure
    # (b) a template-delivered script IS made executable
    run test -x "$ws/.devcontainer/scripts/post-create.sh"
    assert_success
}

# ── workflow model: trunk scaffold shape (#1205) ──────────────────────────────
# The DEVKIT_WORKFLOW knob (gitflow default | trunk) is realized entirely at
# scaffold time: trunk works straight on 'main', so the gitflow 'dev' branch and
# its sync-main-to-dev.yml bridge disappear. These end-to-end tests run the real
# init-workspace.sh (via _scaffold_ex / _preview) and assert the trunk shape and
# its guards. The exhaustive dev->main render is pinned in
# tests/test_workflow_model.py; here we cover the scaffold-file invariants and
# the upgrade/guard paths that the bats harness exercises naturally.
# TEMPLATE_DIR is the gitflow template throughout, so the #991 assertions above
# (which read TEMPLATE_DIR) are unaffected.

@test "trunk scaffold omits sync-main-to-dev.yml (#1205)" {
    ws="$BATS_TEST_TMPDIR/e2e-1205-trunk-no-sync"
    mkdir -p "$ws"
    run _clone_shared trunk-both "$ws"
    assert_success
    run test -f "$ws/.github/workflows/sync-main-to-dev.yml"
    assert_failure
    # the gitflow bridge is gone, but the rest of the workflow set still ships
    run test -f "$ws/.github/workflows/prepare-release.yml"
    assert_success
}

@test "rendered trunk prepare-release.yml still satisfies the #991 invariants (#1205)" {
    # The trunk render only retargets dev -> main; it must not disturb the #991
    # mode-aware toolchain shape: no hardcoded devcontainer image pin, no retired
    # resolve-image action, and the setup-devkit-toolchain composite is present.
    ws="$BATS_TEST_TMPDIR/e2e-1205-trunk-991"
    mkdir -p "$ws"
    run _clone_shared trunk-both "$ws"
    assert_success
    wf="$ws/.github/workflows/prepare-release.yml"
    run grep -q 'ghcr.io/vig-os/devcontainer:' "$wf"
    assert_failure
    run grep -q 'resolve-image' "$wf"
    assert_failure
    run grep -q 'setup-devkit-toolchain' "$wf"
    assert_success
    # and the release base really is main, not dev
    run grep -q 'ref: main' "$wf"
    assert_success
    run grep -q 'heads/dev' "$wf"
    assert_failure
}

@test "--preview lists sync-main-to-dev.yml under DELETIONS on a gitflow->trunk upgrade (#1205)" {
    # Seed a gitflow scaffold (which ships sync-main-to-dev.yml), then preview a
    # trunk upgrade: the now-excluded bridge is reported as a deletion, and the
    # preview is side-effect-free (the file stays in place).
    ws="$BATS_TEST_TMPDIR/e2e-1205-preview-delete"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run test -f "$ws/.github/workflows/sync-main-to-dev.yml"
    assert_success
    run _preview "$ws" --mode both --workflow trunk
    assert_success
    assert_output --partial "DELETED"
    assert_output --partial "sync-main-to-dev.yml"
    # side-effect-free: the preview left the bridge in place
    run test -f "$ws/.github/workflows/sync-main-to-dev.yml"
    assert_success
}

@test "contradiction guard refuses --workflow trunk against a persisted gitflow .vig-os (#1205)" {
    # Seed a gitflow scaffold and pin DEVKIT_WORKFLOW=gitflow in its manifest;
    # an explicit --workflow trunk then contradicts the persisted value and is
    # refused outside --preview / --smoke-test (the topology switch is deliberate).
    ws="$BATS_TEST_TMPDIR/e2e-1205-contradict-gitflow"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's/^DEVKIT_WORKFLOW=$/DEVKIT_WORKFLOW=gitflow/' "$ws/.vig-os"
    run _scaffold_ex both "$ws" --workflow trunk
    assert_failure
    assert_output --partial "contradicts the persisted DEVKIT_WORKFLOW"
}

@test "contradiction guard refuses --workflow gitflow against a persisted trunk .vig-os (#1205)" {
    # The reverse direction: a trunk scaffold persists DEVKIT_WORKFLOW=trunk, so
    # a later --workflow gitflow contradicts it and is refused.
    ws="$BATS_TEST_TMPDIR/e2e-1205-contradict-trunk"
    mkdir -p "$ws"
    run _clone_shared trunk-both "$ws"
    assert_success
    run grep -q '^DEVKIT_WORKFLOW=trunk$' "$ws/.vig-os"
    assert_success
    run _scaffold_ex both "$ws" --workflow gitflow
    assert_failure
    assert_output --partial "contradicts the persisted DEVKIT_WORKFLOW"
}

@test "--preview bypasses the workflow contradiction guard (inspect the switch first) (#1205)" {
    # --preview is the sanctioned way to inspect a would-be topology switch, so
    # it must not trip the contradiction guard even against a persisted value.
    ws="$BATS_TEST_TMPDIR/e2e-1205-preview-bypass"
    mkdir -p "$ws"
    run _clone_shared trunk-both "$ws"
    assert_success
    run _preview "$ws" --mode both --workflow gitflow
    assert_success
    refute_output --partial "contradicts the persisted DEVKIT_WORKFLOW"
}

# ── manifest-driven scaffold feature opt-outs (#1284) ─────────────────────────
# DEVKIT_FEATURES_DISABLED is a comma-separated, whitespace-tolerant list of
# scaffold feature groups (release, renovate, sync-issues, scanning,
# gh-templates, skills, worktree). A disabled group is never scaffolded, pruned
# if a prior scaffold left it, truthfully reported by --preview, and stable
# across --force upgrades. Absent/empty => byte-identical scaffold to today;
# unknown name => loud abort. Round-trips like DEVKIT_TAG_PREFIX (#1116).

# Seed a manifest key=value into an already-scaffolded workspace .vig-os.
_seed_features_disabled() {
    local ws="$1" value="$2"
    sed -i "s#^DEVKIT_FEATURES_DISABLED=.*#DEVKIT_FEATURES_DISABLED=${value}#" "$ws/.vig-os"
}

# Fresh scaffold with DEVKIT_FEATURES_DISABLED pre-seeded in .vig-os BEFORE the
# first copy: the key is read before the rsync overwrite, so the disabled paths
# are never scaffolded (copy-exclude only — no prune involved).
_scaffold_seeded() {
    local mode="$1" ws="$2" value="$3"
    printf 'DEVKIT_FEATURES_DISABLED=%s\n' "$value" >"$ws/.vig-os"
    _scaffold "$mode" "$ws"
}

# (ships-empty, unknown-name abort and write-back for DEVKIT_FEATURES_DISABLED
# are covered by the .vig-os knob loops earlier in this file)

# ── LICENSE / CHANGELOG opt-out for private, release-less consumers (#1651) ───
# Both files are add-if-absent PRESERVE_FILES: never overwritten, but re-added
# by every `--force` upgrade — so deleting them was not durable and a private
# repo had to carry an Apache-2.0 notice that actively mislabels confidential
# material, plus a changelog it never writes. The root CHANGELOG is release
# machinery (only the release-group workflows read it), so it joins that feature
# group; the license needs a VALUE, not an on/off, so it gets its own knob.

# Seed DEVKIT_LICENSE into an already-scaffolded workspace .vig-os.
_seed_license() {
    local ws="$1" value="$2"
    sed -i "s#^DEVKIT_LICENSE=.*#DEVKIT_LICENSE=${value}#" "$ws/.vig-os"
}

@test "the release feature group covers the root CHANGELOG.md (#1651)" {
    ws="$BATS_TEST_TMPDIR/e2e-1651-changelog-fresh"
    mkdir -p "$ws"
    run _scaffold_seeded both "$ws" "release"
    assert_success
    run test -e "$ws/CHANGELOG.md"
    assert_failure
    # root-anchored: devkit's own changelog mirror inside .devcontainer/ stays
    run test -f "$ws/.devcontainer/CHANGELOG.md"
    assert_success
}

@test "a deleted CHANGELOG.md stays deleted with release disabled (#1651)" {
    # The durability property: without the feature-group exclude, the next
    # --force re-added the file and the consumer had to delete it again.
    ws="$BATS_TEST_TMPDIR/e2e-1651-changelog-sticky"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run test -f "$ws/CHANGELOG.md"
    assert_success
    _seed_features_disabled "$ws" "release"
    rm -f "$ws/CHANGELOG.md"
    run _upgrade_no_flags "$ws"
    assert_success
    run test -e "$ws/CHANGELOG.md"
    assert_failure
}

@test "an existing CHANGELOG.md survives the release opt-out (#1651)" {
    # Preserved-class carve-out: a changelog is the repo's own history, so the
    # prune never deletes it — it says so and leaves it alone.
    ws="$BATS_TEST_TMPDIR/e2e-1651-changelog-kept"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    printf '\n<!-- SENTINEL-1651 -->\n' >>"$ws/CHANGELOG.md"
    _seed_features_disabled "$ws" "release"
    run _upgrade_no_flags "$ws"
    assert_success
    assert_output --partial "CHANGELOG.md left in place (preserved)"
    run grep -q 'SENTINEL-1651' "$ws/CHANGELOG.md"
    assert_success
}

@test "an absent DEVKIT_LICENSE scaffolds the Apache-2.0 template (#1651)" {
    # Default is byte-for-byte today's behavior.
    ws="$(_shared_tree both)"
    run grep -q 'Apache License' "$ws/LICENSE"
    assert_success
    run grep -q '{{ORG_NAME}}' "$ws/LICENSE"
    assert_failure
}

@test "DEVKIT_LICENSE=none keeps LICENSE out of a fresh scaffold (#1651)" {
    ws="$BATS_TEST_TMPDIR/e2e-1651-license-none-fresh"
    mkdir -p "$ws"
    printf 'DEVKIT_LICENSE=none\n' >"$ws/.vig-os"
    run _scaffold both "$ws"
    assert_success
    run test -e "$ws/LICENSE"
    assert_failure
}

@test "a deleted LICENSE stays deleted under DEVKIT_LICENSE=none (#1651)" {
    ws="$BATS_TEST_TMPDIR/e2e-1651-license-none-sticky"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    _seed_license "$ws" none
    rm -f "$ws/LICENSE"
    run _upgrade_no_flags "$ws"
    assert_success
    run test -e "$ws/LICENSE"
    assert_failure
    # and the opt-out round-trips, so the next upgrade does not re-add it
    run grep -x 'DEVKIT_LICENSE=none' "$ws/.vig-os"
    assert_success
}

@test "DEVKIT_LICENSE=none never deletes an existing LICENSE (#1651)" {
    # `none` means "devkit does not manage this file", not "remove it": a
    # license file is the consumer's legal record, like their CHANGELOG.
    ws="$BATS_TEST_TMPDIR/e2e-1651-license-none-keep"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    _seed_license "$ws" none
    run _upgrade_no_flags "$ws"
    assert_success
    run test -f "$ws/LICENSE"
    assert_success
}

@test "DEVKIT_LICENSE=proprietary replaces the stock Apache copy (#1651)" {
    # The repair path for the repo in the issue: Apache already landed, and
    # the file is untouched scaffold output, so the knob can fix it.
    ws="$BATS_TEST_TMPDIR/e2e-1651-license-proprietary"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    _seed_license "$ws" proprietary
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -q 'All rights reserved' "$ws/LICENSE"
    assert_success
    run grep -q 'Apache License' "$ws/LICENSE"
    assert_failure
    # the org placeholder is resolved, and resolved to THIS repo's org
    run grep -q '{{ORG_NAME}}' "$ws/LICENSE"
    assert_failure
    run grep -q '^Copyright test\.' "$ws/LICENSE"
    assert_success
}

@test "DEVKIT_LICENSE=proprietary renders on a fresh scaffold (#1651)" {
    # The absent-LICENSE branch: a brand-new private repo never sees the Apache
    # notice at all, and the rendered file must be writable — the scaffold
    # assets are read-only /nix/store files in the image.
    ws="$BATS_TEST_TMPDIR/e2e-1651-license-proprietary-fresh"
    mkdir -p "$ws"
    printf 'DEVKIT_LICENSE=proprietary\n' >"$ws/.vig-os"
    run _scaffold both "$ws"
    assert_success
    run grep -q '^Copyright test\.' "$ws/LICENSE"
    assert_success
    run grep -q 'Apache License' "$ws/LICENSE"
    assert_failure
    run test -w "$ws/LICENSE"
    assert_success
    # and the choice round-trips, so the next upgrade does not re-add Apache
    run grep -x 'DEVKIT_LICENSE=proprietary' "$ws/.vig-os"
    assert_success
}

@test "--preview names what proprietary will do to LICENSE (#1651)" {
    # The copy-exclude keeps LICENSE out of the ADDED/OVERWRITTEN listings, so
    # the preview must say the render is coming — a preview that is silent
    # about a mutation is the one thing it may never be.
    ws="$BATS_TEST_TMPDIR/e2e-1651-license-preview-proprietary"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    _seed_license "$ws" proprietary
    run _preview "$ws" --mode both
    assert_success
    assert_output --partial "License: proprietary"
    assert_output --partial "will be REPLACED"
    # side-effect-free: the Apache copy is still there afterwards
    run grep -q 'Apache License' "$ws/LICENSE"
    assert_success
}

@test "DEVKIT_LICENSE=proprietary is quiet and stable on re-upgrade (#1651)" {
    # Once rendered, the file is no longer the stock Apache copy — the guard
    # must recognize its own output instead of nagging on every upgrade.
    ws="$BATS_TEST_TMPDIR/e2e-1651-license-proprietary-idempotent"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    _seed_license "$ws" proprietary
    run _upgrade_no_flags "$ws"
    assert_success
    run _upgrade_no_flags "$ws"
    assert_success
    refute_output --partial "LICENSE left in place"
    run grep -q 'All rights reserved' "$ws/LICENSE"
    assert_success
}

@test "DEVKIT_LICENSE=proprietary leaves a hand-edited LICENSE alone (#1651)" {
    # Anything but the untouched scaffold copy is the consumer's own legal
    # text — report it, never overwrite it.
    ws="$BATS_TEST_TMPDIR/e2e-1651-license-proprietary-custom"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    printf '\nSENTINEL-1651 consumer addendum\n' >>"$ws/LICENSE"
    _seed_license "$ws" proprietary
    run _upgrade_no_flags "$ws"
    assert_success
    assert_output --partial "LICENSE left in place"
    run grep -q 'SENTINEL-1651' "$ws/LICENSE"
    assert_success
    run grep -q 'Apache License' "$ws/LICENSE"
    assert_success
}

@test "--preview reports the license selection truthfully (#1651)" {
    ws="$BATS_TEST_TMPDIR/e2e-1651-license-preview"
    mkdir -p "$ws"
    printf 'DEVKIT_LICENSE=none\n' >"$ws/.vig-os"
    run _preview "$ws" --mode both
    assert_success
    assert_output --partial "License: none"
    refute_output --partial "+  LICENSE"
}

@test "a whitespace-padded feature list is accepted (#1284)" {
    ws="$BATS_TEST_TMPDIR/e2e-1284-whitespace"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    _seed_features_disabled "$ws" " renovate ,  scanning "
    run _upgrade_no_flags "$ws"
    assert_success
    refute_output --partial "Invalid DEVKIT_FEATURES_DISABLED"
}

@test "an absent DEVKIT_FEATURES_DISABLED scaffolds every feature group (#1284)" {
    ws="$BATS_TEST_TMPDIR/e2e-1284-absent"
    mkdir -p "$ws"
    run _scaffold both "$ws"
    assert_success
    refute_output --partial "disabled feature"
    # A representative file from each of the eight groups is present.
    run test -f "$ws/.github/workflows/devkit-upgrade.yml"
    assert_success
    run test -f "$ws/.github/workflows/release.yml"
    assert_success
    run test -f "$ws/renovate.json"
    assert_success
    run test -f "$ws/.github/workflows/sync-issues.yml"
    assert_success
    run test -f "$ws/.github/workflows/codeql.yml"
    assert_success
    run test -d "$ws/.github/ISSUE_TEMPLATE"
    assert_success
    run test -d "$ws/.claude/skills/tdd"
    assert_success
    run test -d "$ws/.claude/skills/worktree_execute"
    assert_success
    # The default-off harness group stays out (#2122); only its unconditional
    # .harness/ ignore line reaches this consumer.
    run test -e "$ws/justfile.harness"
    assert_failure
    run test -e "$ws/docs/process"
    assert_failure
    run grep -qxF '.harness/' "$ws/.gitignore"
    assert_success
}

@test "disabling a feature keeps its files out of the scaffold (#1284)" {
    ws="$BATS_TEST_TMPDIR/e2e-1284-absent-files"
    mkdir -p "$ws"
    run _scaffold_seeded both "$ws" "release,renovate,sync-issues,scanning,gh-templates,devkit-upgrade"
    assert_success
    # devkit-upgrade
    run test -e "$ws/.github/workflows/devkit-upgrade.yml"
    assert_failure
    # release
    run test -e "$ws/.github/workflows/release.yml"
    assert_failure
    run test -e "$ws/.github/workflows/prepare-release.yml"
    assert_failure
    run test -e "$ws/docs/DOWNSTREAM_RELEASE.md"
    assert_failure
    # renovate
    run test -e "$ws/.github/renovate-default.json"
    assert_failure
    # sync-issues
    run test -e "$ws/.github/workflows/sync-issues.yml"
    assert_failure
    run test -e "$ws/.github/label-taxonomy.toml"
    assert_failure
    # scanning
    run test -e "$ws/.github/workflows/codeql.yml"
    assert_failure
    run test -e "$ws/.github/workflows/scorecard.yml"
    assert_failure
    # gh-templates
    run test -e "$ws/.github/ISSUE_TEMPLATE"
    assert_failure
    run test -e "$ws/.github/pull_request_template.md"
    assert_failure
    # untouched: ci.yml stays atomic (v1 scope), and a non-disabled workflow
    run test -f "$ws/.github/workflows/ci.yml"
    assert_success
}

@test "disabling worktree keeps the other skill dirs (dir-granularity, #1284)" {
    ws="$BATS_TEST_TMPDIR/e2e-1284-worktree-only"
    mkdir -p "$ws"
    run _scaffold_seeded both "$ws" "worktree"
    assert_success
    run test -e "$ws/.claude/skills/worktree_execute"
    assert_failure
    run test -e "$ws/.devcontainer/justfile.worktree"
    assert_failure
    # non-worktree skills survive
    run test -d "$ws/.claude/skills/tdd"
    assert_success
    run test -d "$ws/.claude/skills/code_review"
    assert_success
}

@test "disabling skills keeps the worktree_* dirs (dir-granularity, #1284)" {
    ws="$BATS_TEST_TMPDIR/e2e-1284-skills-only"
    mkdir -p "$ws"
    run _scaffold_seeded both "$ws" "skills"
    assert_success
    run test -e "$ws/.claude/skills/tdd"
    assert_failure
    run test -e "$ws/.claude/skills/branch-naming"
    assert_failure
    # worktree_* skills survive, as does justfile.worktree
    run test -d "$ws/.claude/skills/worktree_execute"
    assert_success
    run test -f "$ws/.devcontainer/justfile.worktree"
    assert_success
}

@test "disabling both skills and worktree empties .claude/skills/ (#1284)" {
    ws="$BATS_TEST_TMPDIR/e2e-1284-skills-worktree"
    mkdir -p "$ws"
    run _scaffold_seeded both "$ws" "skills,worktree"
    assert_success
    # no skill directories remain (the parent dir may be absent or empty)
    run bash -c 'shopt -s nullglob; d=("'"$ws"'"/.claude/skills/*/); echo "${#d[@]}"'
    assert_output "0"
}

@test "--preview never lists a disabled feature's files as ADDED and names the disabled set (#1284)" {
    ws="$BATS_TEST_TMPDIR/e2e-1284-preview-added"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    _seed_features_disabled "$ws" "scanning"
    # Remove the group's files so they WOULD be re-added by an ordinary upgrade.
    rm -f "$ws/.github/workflows/codeql.yml" "$ws/.github/workflows/scorecard.yml"
    run _preview "$ws" --mode both
    assert_success
    assert_output --partial "Disabled features"
    assert_output --partial "scanning"
    # the disabled files are not advertised as additions
    refute_output --partial "+  .github/workflows/codeql.yml"
    refute_output --partial "+  .github/workflows/scorecard.yml"
}

@test "adding the key on an upgrade prunes a previously scaffolded feature (#1284)" {
    ws="$BATS_TEST_TMPDIR/e2e-1284-upgrade-prune"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run test -f "$ws/.github/workflows/release.yml"
    assert_success
    run test -f "$ws/.github/workflows/abandon-release.yml"
    assert_success
    run test -f "$ws/.github/actions/build-bundle/action.yml"
    assert_success
    _seed_features_disabled "$ws" "release,skills"
    run _upgrade_no_flags "$ws"
    assert_success
    assert_output --partial "Pruning"
    run test -e "$ws/.github/workflows/release.yml"
    assert_failure
    run test -e "$ws/.github/workflows/promote-release.yml"
    assert_failure
    run test -e "$ws/.github/workflows/abandon-release.yml"
    assert_failure
    # the shared bundle action is release-only (#1745)
    run test -e "$ws/.github/actions/build-bundle"
    assert_failure
    run test -e "$ws/.claude/skills/tdd"
    assert_failure
    # written back so the prune is stable on the next upgrade
    run grep -x 'DEVKIT_FEATURES_DISABLED=release,skills' "$ws/.vig-os"
    assert_success
}

@test "--preview lists a pre-existing disabled feature's files under DELETIONS (#1284)" {
    ws="$BATS_TEST_TMPDIR/e2e-1284-preview-delete"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    _seed_features_disabled "$ws" "scanning"
    run _preview "$ws" --mode both
    assert_success
    assert_output --partial "DELETED"
    assert_output --partial ".github/workflows/codeql.yml"
    # side-effect-free: the preview left the file in place
    run test -f "$ws/.github/workflows/codeql.yml"
    assert_success
}

@test "a preserved-class extension seam survives a disabled feature with a notice (#1284)" {
    ws="$BATS_TEST_TMPDIR/e2e-1284-preserved"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    # Consumer customization sentinel in the extension seam + renovate.json.
    printf '# SENTINEL-EXT\n' >>"$ws/.github/workflows/release-extension.yml"
    printf '{ "SENTINEL": true }\n' >"$ws/renovate.json"
    _seed_features_disabled "$ws" "release,renovate"
    # preview: the seam is reported as left-in-place, never under DELETIONS
    run _preview "$ws" --mode both
    assert_success
    assert_output --partial "left in place (preserved)"
    refute_output --partial "✗  .github/workflows/release-extension.yml"
    refute_output --partial "✗  renovate.json"
    # a real upgrade keeps the seam + its sentinel, and does not prune it
    run _upgrade_no_flags "$ws"
    assert_success
    assert_output --partial "left in place (preserved)"
    run grep -qF "SENTINEL-EXT" "$ws/.github/workflows/release-extension.yml"
    assert_success
    run grep -qF '"SENTINEL": true' "$ws/renovate.json"
    assert_success
    # but the non-preserved release workflows are gone
    run test -e "$ws/.github/workflows/release.yml"
    assert_failure
}

@test "clearing the key re-ships a previously disabled feature (#1284)" {
    ws="$BATS_TEST_TMPDIR/e2e-1284-reenable"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    _seed_features_disabled "$ws" "scanning"
    run _upgrade_no_flags "$ws"
    assert_success
    run test -e "$ws/.github/workflows/codeql.yml"
    assert_failure
    # clear the opt-out and upgrade again — the feature returns
    _seed_features_disabled "$ws" ""
    run _upgrade_no_flags "$ws"
    assert_success
    run test -f "$ws/.github/workflows/codeql.yml"
    assert_success
    run test -f "$ws/.github/workflows/scorecard.yml"
    assert_success
}

@test "disabling sync-issues with a sync target set warns but does not abort (#1284)" {
    ws="$BATS_TEST_TMPDIR/e2e-1284-contradiction"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's#^DEVKIT_SYNC_TARGET=.*#DEVKIT_SYNC_TARGET=sync/issue-mirror#' "$ws/.vig-os"
    _seed_features_disabled "$ws" "sync-issues"
    run _upgrade_no_flags "$ws"
    assert_success
    assert_output --partial "will have no effect"
    # the sync workflow really is gone, and no sed error tripped the scaffold
    run test -e "$ws/.github/workflows/sync-issues.yml"
    assert_failure
    refute_output --partial "No such file or directory"
    refute_output --partial "Rendered sync-issues settings"
}

# Mirror mode's only fold-back is the release train (#1424): a disabled release
# group prunes release-core.yml, so the trunk's archive freezes at the switch.
# Deliberate is allowed — but never silent (#1758).
@test "mirror mode with a disabled release feature warns but does not abort (#1758)" {
    ws="$BATS_TEST_TMPDIR/e2e-1758-no-fold"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's#^DEVKIT_SYNC_TARGET=.*#DEVKIT_SYNC_TARGET=sync/issue-mirror#' "$ws/.vig-os"
    _seed_features_disabled "$ws" "release"
    run _upgrade_no_flags "$ws"
    assert_success
    assert_output --partial "Notice: DEVKIT_SYNC_TARGET mirror has no fold-back"
}

@test "the no-fold-back notice stays quiet when it does not apply (#1758)" {
    # release enabled: the fold is rendered, nothing to warn about
    ws="$BATS_TEST_TMPDIR/e2e-1758-fold"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's#^DEVKIT_SYNC_TARGET=.*#DEVKIT_SYNC_TARGET=sync/issue-mirror#' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    refute_output --partial "mirror has no fold-back"
    # sync-issues disabled too: the target is inert, the #1284 notice covers it
    _seed_features_disabled "$ws" "release,sync-issues"
    run _upgrade_no_flags "$ws"
    assert_success
    assert_output --partial "will have no effect"
    refute_output --partial "mirror has no fold-back"
}

@test "trunk workflow plus a disabled release feature compose without double-reporting (#1284)" {
    ws="$BATS_TEST_TMPDIR/e2e-1284-compose"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run test -f "$ws/.github/workflows/sync-main-to-dev.yml"
    assert_success
    _seed_features_disabled "$ws" "release"
    # preview a gitflow->trunk switch with release disabled: sync-main-to-dev.yml
    # is a member of BOTH the trunk deletion and the release group, yet it must
    # be listed exactly once and the preview must not error.
    run _preview "$ws" --mode both --workflow trunk
    assert_success
    count="$(printf '%s\n' "$output" | grep -c 'sync-main-to-dev.yml')"
    assert_equal "$count" "1"
    # and a real upgrade composes the prunes without error
    sed -i 's/^DEVKIT_WORKFLOW=$/DEVKIT_WORKFLOW=trunk/' "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    run test -e "$ws/.github/workflows/sync-main-to-dev.yml"
    assert_failure
    run test -e "$ws/.github/workflows/release.yml"
    assert_failure
}

# ── test/test-cov tolerate pytest's no-tests-collected exit (#1281) ───────────
# A Python consumer with a pyproject.toml but no test suite runs `uv run pytest`
# → exit 5 ("no tests collected"). "Nothing to test" is not a failure: `just
# test` / `just test-cov` must no-op green, matching how non-Python consumers
# silently skip. Every OTHER nonzero pytest exit must still fail the recipe.
# Exercised with the real `just` binary against a scaffolded workspace, so the
# recipe runs under the root justfile's pipefail shell (#854).

# Scaffold a Python workspace ($2) and drop a stub `uv` that exits $3 on any
# invocation, simulating pytest's exit code. Leaves the stub in $2/stub-bin.
_py_ws_uv_exit() {
    local mode="$1" ws="$2" code="$3"
    mkdir -p "$ws"
    _scaffold "$mode" "$ws"
    printf '# SENTINEL-1281 minimal project, no test suite\n' >"$ws/pyproject.toml"
    local stub="$ws/stub-bin"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit %s\n' "$code" >"$stub/uv"
    chmod +x "$stub/uv"
}

@test "just test succeeds on a Python repo with zero collected tests (#1281)" {
    real_just="$(command -v just)"
    ws="$BATS_TEST_TMPDIR/e2e-1281-test-nocollect"
    _py_ws_uv_exit both "$ws" 5
    run bash -c "cd '$ws' && PATH='$ws/stub-bin:$PATH' '$real_just' test"
    assert_success
}

@test "just test still fails on a genuinely failing suite (#1281)" {
    real_just="$(command -v just)"
    ws="$BATS_TEST_TMPDIR/e2e-1281-test-fail"
    _py_ws_uv_exit both "$ws" 1
    run bash -c "cd '$ws' && PATH='$ws/stub-bin:$PATH' '$real_just' test"
    assert_failure 1
}

@test "just test-cov succeeds on a Python repo with zero collected tests (#1281)" {
    real_just="$(command -v just)"
    ws="$BATS_TEST_TMPDIR/e2e-1281-cov-nocollect"
    _py_ws_uv_exit both "$ws" 5
    run bash -c "cd '$ws' && PATH='$ws/stub-bin:$PATH' '$real_just' test-cov"
    assert_success
}

@test "just test-cov still fails on a genuinely failing suite (#1281)" {
    real_just="$(command -v just)"
    ws="$BATS_TEST_TMPDIR/e2e-1281-cov-fail"
    _py_ws_uv_exit both "$ws" 1
    run bash -c "cd '$ws' && PATH='$ws/stub-bin:$PATH' '$real_just' test-cov"
    assert_failure 1
}

# ── actionlint shipped to consumers: hook + label config (#1660) ──────────────
# actionlint has been in the toolchain since #995 (nix/devtools.nix), but the
# prek hook that runs it stayed devkit-only — so a consumer's workflows were
# linted by nothing. The hook ships here in the `shellcheck` idiom (same
# toolchain SSoT, same language: system form, already a shipped consumer hook).
#
# The hook needs a companion: actionlint rejects any LITERAL runs-on label
# missing from its built-in list, and only an actionlint.yaml declaring
# self-hosted-runner.labels can teach it one. `ubuntu-26.04` is the live case —
# a real hosted runner that actionlint 1.7.12 (the latest release, 2026-03-30)
# predates. Expression forms (`${{ fromJSON(...) }}`, how DEVKIT_CI_RUNNER
# reaches runs-on) are skipped by actionlint and need no entry.
#
# Adoption is new-repos-only: .pre-commit-config.yaml is preserved (#878), so an
# existing consumer meets the hook through the #878 template diff and folds it
# in by hand. That is the split #1652's own table documents — it is for blocks
# the template retired because they BREAK, never for ordinary drift.

@test "the scaffold ships an actionlint hook to consumers (#1660)" {
    ws="$(_shared_tree both)"
    run grep -q 'id: actionlint' "$ws/.pre-commit-config.yaml"
    assert_success
    # The shellcheck idiom: toolchain binary off PATH, not a prek-built env.
    run grep -q 'entry: actionlint' "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "the scaffold ships a .github/actionlint.yaml alongside the hook (#1660)" {
    ws="$(_shared_tree both)"
    run test -f "$ws/.github/actionlint.yaml"
    assert_success
    run grep -q 'self-hosted-runner:' "$ws/.github/actionlint.yaml"
    assert_success
}

@test "the shipped label config carries the ubuntu-26.04 baseline (#1660)" {
    # The labels that make the #1658 runner bump lintable; actionlint 1.7.12
    # knows neither. Both are needed: the arm variant is a distinct label.
    ws="$(_shared_tree both)"
    run grep -q 'ubuntu-26.04' "$ws/.github/actionlint.yaml"
    assert_success
    run grep -q 'ubuntu-26.04-arm' "$ws/.github/actionlint.yaml"
    assert_success
}

@test "the label config is seeded, not managed — a consumer edit survives (#1660)" {
    # Same class as .yamllint / .pymarkdown / .typos.toml (#1099/#913): the
    # consumer owns their lint exceptions, so the file carries the PRESERVED
    # banner and an upgrade never overwrites it. The managed banner's
    # "local edits are lost / customize in justfile.project" is wrong here —
    # there is no justfile route to an actionlint label.
    ws="$BATS_TEST_TMPDIR/e2e-1660-preserved"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run grep -q 'upgrades never overwrite this file' "$ws/.github/actionlint.yaml"
    assert_success
    run grep -q 'local edits are lost' "$ws/.github/actionlint.yaml"
    assert_failure
    # The durability property the banner promises.
    printf '\n# SENTINEL-1660\n' >>"$ws/.github/actionlint.yaml"
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -q 'SENTINEL-1660' "$ws/.github/actionlint.yaml"
    assert_success
}

# The opt-out has to take BOTH halves or it is incoherent: a repo left with the
# hook but no label config would lint with actionlint's bare built-in list and
# fail on any label the scaffold renders that it does not know.

@test "DEVKIT_FEATURES_DISABLED=actionlint ships neither half (#1660)" {
    ws="$BATS_TEST_TMPDIR/e2e-1660-optout-fresh"
    mkdir -p "$ws"
    run _scaffold_seeded both "$ws" "actionlint"
    assert_success
    run test -e "$ws/.github/actionlint.yaml"
    assert_failure
    run grep -q 'id: actionlint' "$ws/.pre-commit-config.yaml"
    assert_failure
}

@test "the actionlint opt-out leaves the rest of the hook stack intact (#1660)" {
    # Block removal must take exactly its own block — the neighbouring
    # hooks (shellcheck above, pymarkdown below) bracket it in the render.
    ws="$BATS_TEST_TMPDIR/e2e-1660-optout-neighbours"
    mkdir -p "$ws"
    run _scaffold_seeded both "$ws" "actionlint"
    assert_success
    run grep -q 'id: shellcheck' "$ws/.pre-commit-config.yaml"
    assert_success
    run grep -q 'id: pymarkdown' "$ws/.pre-commit-config.yaml"
    assert_success
    # Still valid YAML after the excision, and no orphaned repo block: the
    # sentinels bracket a whole `- repo: local` entry, so a sloppy range would
    # leave a hooks list with no owner and still grep clean above.
    run python3 -c "
import sys, yaml
cfg = yaml.safe_load(open(sys.argv[1]))
ids = [h['id'] for r in cfg['repos'] for h in r['hooks']]
assert 'actionlint' not in ids, ids
assert 'shellcheck' in ids and 'pymarkdown' in ids, ids
" "$ws/.pre-commit-config.yaml"
    assert_success
}

@test "the actionlint opt-out leaves no double blank line behind (#1800)" {
    # The sentinel range deletion left the blank lines on BOTH sides of the
    # block in place, so excising the block between them produced two adjacent
    # blank lines — "too many blank lines (2 > 1)" under the scaffold's own
    # .yamllint (empty-lines: max: 1). Assert the blank-line shape directly
    # (no two consecutive blank lines anywhere in the rendered file), and, if
    # yamllint happens to be on PATH (it is a prek-managed hook, not part of
    # the devkit dev shell, so this is opportunistic rather than guaranteed),
    # also run it over the rendered file with the scaffold's own config for
    # the strongest proof.
    ws="$BATS_TEST_TMPDIR/e2e-1800-optout-blank-lines"
    mkdir -p "$ws"
    run _scaffold_seeded both "$ws" "actionlint"
    assert_success

    run awk '
        /^[[:space:]]*$/ { if (prev) exit 1; prev = 1; next }
        { prev = 0 }
    ' "$ws/.pre-commit-config.yaml"
    assert_success

    if command -v yamllint >/dev/null 2>&1; then
        run yamllint -c "$ws/.yamllint" "$ws/.pre-commit-config.yaml"
        assert_success
    fi
}

@test "an existing label config survives the actionlint opt-out (#1660)" {
    # Preserved-class carve-out (#1284): the consumer's own declarations are
    # never deleted by a feature prune, only reported.
    ws="$BATS_TEST_TMPDIR/e2e-1660-optout-kept"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    printf '\n# SENTINEL-1660-OPTOUT\n' >>"$ws/.github/actionlint.yaml"
    _seed_features_disabled "$ws" "actionlint"
    run _upgrade_no_flags "$ws"
    assert_success
    assert_output --partial ".github/actionlint.yaml left in place (preserved)"
    run grep -q 'SENTINEL-1660-OPTOUT' "$ws/.github/actionlint.yaml"
    assert_success
}

# ── release recipes follow the release feature group (#1656) ──────────────────
# #1651 put the root CHANGELOG.md in the `release` group, so a release-disabled
# consumer no longer gets one — but the managed .devcontainer/justfile.gh kept
# shipping the release-dispatch recipes, and `just reset-changelog` then failed
# on a missing FILE instead of a missing workflow. The whole set was already
# dead in such a repo: every other recipe dispatches a workflow the release
# group copy-excludes.
#
# The fix follows the group, like every other half of a disabled feature: the
# recipes are excised from the managed file (sentinel-bracketed block, the
# #1660 idiom) so `just --list` stops advertising commands the repo cannot run.
# justfile.gh is MANAGED — rewritten from the template on every upgrade — so
# the excision is re-applied each run and re-enabling the feature restores it.

@test "DEVKIT_FEATURES_DISABLED=release drops the release recipes (#1656)" {
    ws="$BATS_TEST_TMPDIR/e2e-1656-optout-fresh"
    mkdir -p "$ws"
    run _scaffold_seeded both "$ws" "release"
    assert_success
    # The recipe the issue reports: it references a CHANGELOG.md the same
    # feature group now withholds.
    run grep -q 'reset-changelog' "$ws/.devcontainer/justfile.gh"
    assert_failure
    # ...and the rest of the set, each dispatching a copy-excluded workflow.
    for recipe in changelog-preview prepare-release prepare-hotfix \
        finalize-release promote-release publish-candidate abandon-release; do
        run grep -q "$recipe" "$ws/.devcontainer/justfile.gh"
        assert_failure
    done
}

@test "the release opt-out keeps the rest of justfile.gh intact (#1656)" {
    ws="$BATS_TEST_TMPDIR/e2e-1656-optout-neighbours"
    mkdir -p "$ws"
    run _scaffold_seeded both "$ws" "release"
    assert_success
    # The github/git groups are not release machinery and must survive.
    run grep -qE '^gh-issues:' "$ws/.devcontainer/justfile.gh"
    assert_success
    run grep -qE '^gh-log:' "$ws/.devcontainer/justfile.gh"
    assert_success
    run grep -qE '^gh-branch:' "$ws/.devcontainer/justfile.gh"
    assert_success
    # Still a parseable justfile after the excision — a sloppy range would cut
    # into the alias or a recipe body and break `just` entirely for the repo.
    run just -f "$ws/.devcontainer/justfile.gh" -d "$ws" --summary
    assert_success
    assert_output --partial "gh-issues"
    refute_output --partial "reset-changelog"
    # The block is the file's tail, so its removal must not strand a trailing
    # blank line: end-of-file-fixer would rewrite the managed file on the
    # consumer's next commit, and the next upgrade would put it back.
    run bash -c "test -n \"\$(tail -n 1 '$ws/.devcontainer/justfile.gh')\""
    assert_success
}

@test "a default scaffold still ships every release recipe (#1656)" {
    # The opt-out must cost nothing when the feature is on: the sentinels are
    # comments, and the block stays.
    ws="$(_shared_tree both)"
    run grep -qE '^reset-changelog:' "$ws/.devcontainer/justfile.gh"
    assert_success
    run grep -qE '^changelog-preview:' "$ws/.devcontainer/justfile.gh"
    assert_success
    run grep -q 'gh workflow run prepare-release.yml' "$ws/.devcontainer/justfile.gh"
    assert_success
}

@test "the release-recipe excision is idempotent across upgrades (#1656)" {
    ws="$BATS_TEST_TMPDIR/e2e-1656-optout-idempotent"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    run grep -qE '^reset-changelog:' "$ws/.devcontainer/justfile.gh"
    assert_success
    _seed_features_disabled "$ws" "release"
    run _upgrade_no_flags "$ws"
    assert_success
    assert_output --partial "release recipes"
    run grep -q 'reset-changelog' "$ws/.devcontainer/justfile.gh"
    assert_failure
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -q 'reset-changelog' "$ws/.devcontainer/justfile.gh"
    assert_failure
    run just -f "$ws/.devcontainer/justfile.gh" -d "$ws" --summary
    assert_success
}

# ── Placeholder substitution scope (#1693) ────────────────────────────────────
# The substitution pass resolves {{SHORT_NAME}}/{{ORG_NAME}}/{{GITHUB_REPOSITORY}}
# in the files devkit ships. A file carrying one of those literal tokens that
# devkit did NOT ship is the consumer's, and rewriting it is data loss: the
# whole-workspace `grep -r` walk this scopes reached the consumer's entire repo —
# in the image that is the mounted repo, `.venv`/`node_modules` included.

# Seed two consumer-owned files the template never ships, each carrying all
# three tokens: one under a directory the template does ship (docs/), one under
# .venv/ (excluded from the copy, but baked in the image and mounted in CI).
_seed_consumer_tokens_1693() {
    local ws="$1"
    mkdir -p "$ws/docs" "$ws/.venv/lib"
    printf 'name: {{SHORT_NAME}}\norg: {{ORG_NAME}}\nrepo: {{GITHUB_REPOSITORY}}\n' \
        >"$ws/docs/my-template.tmpl"
    printf 'cached: {{SHORT_NAME}} {{ORG_NAME}} {{GITHUB_REPOSITORY}}\n' \
        >"$ws/.venv/lib/consumer-tokens.txt"
}

# Both seeded files must come back byte-identical: tokens still literal, and no
# trace of the run's SHORT_NAME/GITHUB_REPOSITORY values.
_assert_consumer_tokens_intact_1693() {
    local ws="$1"
    run cat "$ws/docs/my-template.tmpl"
    assert_success
    assert_output --partial '{{SHORT_NAME}}'
    assert_output --partial '{{ORG_NAME}}'
    assert_output --partial '{{GITHUB_REPOSITORY}}'
    refute_output --partial 'testproj'
    refute_output --partial 'test/repo'
    run cat "$ws/.venv/lib/consumer-tokens.txt"
    assert_success
    assert_output --partial '{{SHORT_NAME}}'
    assert_output --partial '{{ORG_NAME}}'
    assert_output --partial '{{GITHUB_REPOSITORY}}'
    refute_output --partial 'testproj'
    refute_output --partial 'test/repo'
}

@test "a first scaffold leaves consumer-owned placeholder tokens alone (#1693)" {
    ws="$BATS_TEST_TMPDIR/e2e-1693-scaffold"
    mkdir -p "$ws"
    _seed_consumer_tokens_1693 "$ws"
    run _scaffold both "$ws"
    assert_success
    # The managed files still resolve — this is a scope fix, not an opt-out.
    run grep -q 'testproj' "$ws/justfile.project"
    assert_success
    _assert_consumer_tokens_intact_1693 "$ws"
}

@test "an upgrade leaves consumer-owned placeholder tokens alone (#1693)" {
    ws="$BATS_TEST_TMPDIR/e2e-1693-upgrade"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    _seed_consumer_tokens_1693 "$ws"
    run _upgrade both "$ws"
    assert_success
    run grep -q 'testproj' "$ws/justfile.project"
    assert_success
    _assert_consumer_tokens_intact_1693 "$ws"
}

@test "a TEMPLATE_DIR with a trailing slash still substitutes placeholders (#1693)" {
    # The candidate walk maps template paths to workspace paths by stripping the
    # source prefix, so a trailing slash in TEMPLATE_DIR turns `$src_dir/` into
    # `…/workspace//`, which `find` output never starts with. Every relative path
    # then stays absolute, no destination resolves, and the pass exits 0 having
    # substituted NOTHING — a silent, total failure that ships 13 files with live
    # tokens. install.sh does not pass a trailing slash today; nothing stops a
    # consumer, a wrapper or a future caller from doing so.
    ws="$BATS_TEST_TMPDIR/e2e-1693-trailing-slash"
    mkdir -p "$ws"
    stub="$BATS_TEST_TMPDIR/stub-bin-trailing"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/just"
    run env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$PROJECT_ROOT/assets/workspace/" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts --mode both
    assert_success
    run cat "$ws/justfile.project"
    assert_success
    assert_output --partial 'testproj'
    refute_output --partial '{{SHORT_NAME}}'
}

@test "a trailing TEMPLATE_DIR slash still sweeps, +x's and reports the tree (#1703)" {
    # #1693 fixed the substitution walk's `${src_dir%/}` normalisation, but the
    # u+w sweep, the +x sweep and the --preview classifier all read the global
    # TEMPLATE_DIR the same way: `find` never emits a trailing slash, so a
    # `…/workspace//` prefix strips nothing, every `rel` stays ABSOLUTE, no
    # destination resolves, and each walk exits 0 having done nothing at all.
    tmpl="$BATS_TEST_TMPDIR/tmpl-1703-slash"
    cp -r "$PROJECT_ROOT/assets/workspace" "$tmpl"
    # A template-shipped, NON-executable shell script: only the +x sweep can flip
    # its mode (rsync -a would carry an already-executable source bit over).
    mkdir -p "$tmpl/pkg"
    printf '#!/usr/bin/env bash\ntrue\n' >"$tmpl/pkg/lib.sh"
    chmod 0644 "$tmpl/pkg/lib.sh"

    ws="$BATS_TEST_TMPDIR/e2e-1703-slash"
    mkdir -p "$ws"
    # A PRESERVED template path: the copy excludes it, so its read-only mode
    # survives rsync and only the u+w sweep can lift it.
    printf 'consumer readme\n' >"$ws/README.md"
    chmod 0444 "$ws/README.md"

    stub="$BATS_TEST_TMPDIR/stub-bin-1703"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/just"

    run env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$tmpl/" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts --mode both
    assert_success
    # The u+w sweep reached the read-only preserved destination...
    run test -w "$ws/README.md"
    assert_success
    # ...and the +x sweep reached the template-shipped script.
    run test -x "$ws/pkg/lib.sh"
    assert_success

    # The --preview classifier maps the same tree: the workspace just scaffolded
    # from it conflicts with every managed file, so nothing is new and the
    # OVERWRITTEN report cannot be empty.
    run env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$tmpl/" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --preview --force --no-prompts --mode both
    assert_success
    refute_output --partial "No existing files would be overwritten"
    assert_output --partial "will be OVERWRITTEN"
    assert_output --partial "No new files would be added"
}

@test "the candidate walk prunes .git/.venv at any depth, like the copy rsync (#1693)" {
    # The copy rsync excludes `.git` and `.venv` by BASENAME, so it skips them at
    # any depth; the candidate walk must agree, or the pass reaches destinations
    # the copy never wrote. A path-prefix exclusion only covers the top level, so
    # a NESTED `.venv` leaked through and its workspace counterpart — a real
    # virtualenv's own files, which the consumer owns — was substituted.
    tmpl="$BATS_TEST_TMPDIR/tmpl-1693-venv"
    cp -r "$PROJECT_ROOT/assets/workspace" "$tmpl"
    mkdir -p "$tmpl/.venv/lib" "$tmpl/pkg/.venv"
    printf 'prompt = {{SHORT_NAME}}\n' >"$tmpl/.venv/lib/pyvenv.cfg"
    printf 'prompt = {{SHORT_NAME}}\n' >"$tmpl/pkg/.venv/pyvenv.cfg"

    # The workspace carries the same two paths (as a consumer's real venvs do).
    ws="$BATS_TEST_TMPDIR/e2e-1693-venv"
    mkdir -p "$ws/.venv/lib" "$ws/pkg/.venv"
    printf 'prompt = {{SHORT_NAME}} {{ORG_NAME}} {{GITHUB_REPOSITORY}}\n' \
        >"$ws/.venv/lib/pyvenv.cfg"
    printf 'prompt = {{SHORT_NAME}} {{ORG_NAME}} {{GITHUB_REPOSITORY}}\n' \
        >"$ws/pkg/.venv/pyvenv.cfg"

    stub="$BATS_TEST_TMPDIR/stub-bin-venv"
    mkdir -p "$stub"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$stub/just"
    chmod +x "$stub/just"
    run env PATH="$stub:$PATH" \
        TEMPLATE_DIR="$tmpl" \
        WORKSPACE_DIR="$ws" \
        SHORT_NAME=testproj \
        GITHUB_REPOSITORY=test/repo \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts --mode both
    assert_success
    # Managed files still resolve...
    run grep -q 'testproj' "$ws/justfile.project"
    assert_success
    # ...and neither venv file was touched, at either depth.
    for venv_file in "$ws/.venv/lib/pyvenv.cfg" "$ws/pkg/.venv/pyvenv.cfg"; do
        run cat "$venv_file"
        assert_success
        assert_output --partial '{{SHORT_NAME}}'
        assert_output --partial '{{ORG_NAME}}'
        assert_output --partial '{{GITHUB_REPOSITORY}}'
        refute_output --partial 'testproj'
    done
}

# ── commit-App environment binding (#1710) ─────────────────────────────────────
# DEVKIT_COMMIT_APP_ENVIRONMENT renders `environment: <name>` onto the jobs that
# mint the commit App token, so the COMMIT_APP_* pair can live as environment
# secrets behind a deployment branch policy. tests/test_commit_app_environment.py
# pins WHICH jobs are bound (and that no other job is) and the `required: false`
# flip on release-core.yml's workflow_call declarations; these two cases add what
# only actionlint can judge — that the inserted key and the flipped secrets block
# are still valid, semantically consistent workflow YAML. The per-mode fixtures
# (#995) all render the knob unset, so they never see either shape.

@test "actionlint passes over the commit-App-environment-rendered workflows (#1710, #995)" {
    ws="$BATS_TEST_TMPDIR/al-1710-env"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's#^DEVKIT_COMMIT_APP_ENVIRONMENT=.*#DEVKIT_COMMIT_APP_ENVIRONMENT=commit-app#' \
        "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    assert_output --partial 'Rendered commit-App environment binding: commit-app'
    (
        cd "$ws" &&
            git init -q &&
            actionlint
    )
}

@test "actionlint passes over the mirror + commit-App-environment render (#1710, #1424)" {
    # Mirror mode RENDERS a ninth token-minting job into promote-release.yml, so
    # the two knobs together produce a job shape neither knob's own fixture has.
    ws="$BATS_TEST_TMPDIR/al-1710-mirror"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    sed -i 's#^DEVKIT_SYNC_TARGET=.*#DEVKIT_SYNC_TARGET=sync/issue-mirror#' "$ws/.vig-os"
    sed -i 's#^DEVKIT_COMMIT_APP_ENVIRONMENT=.*#DEVKIT_COMMIT_APP_ENVIRONMENT=commit-app#' \
        "$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    assert_output --partial 'Rendered commit-App environment binding: commit-app (9 token-minting job(s))'
    (
        cd "$ws" &&
            git init -q &&
            actionlint
    )
}


@test "lane sizes persist across force upgrades (#1927)" {
    ws="$BATS_TEST_TMPDIR/lane-sizes"
    mkdir -p "$ws"
    run _clone_shared direnv "$ws"
    assert_success
    grep -v '^DEVKIT_CI_LANE_SIZES=' "$ws/.vig-os" >"$BATS_TEST_TMPDIR/base"
    cp "$BATS_TEST_TMPDIR/base" "$ws/.vig-os"
    printf '\nDEVKIT_CI_LANE_SIZES=test=xlarge, lint=large\n' >>"$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -x 'DEVKIT_CI_LANE_SIZES=test=xlarge, lint=large' "$ws/.vig-os"
    assert_success
}

@test "lane sizes reject invalid values before writing (#1927)" {
    ws="$BATS_TEST_TMPDIR/lane-sizes-invalid"
    mkdir -p "$ws"
    run _clone_shared direnv "$ws"
    assert_success
    grep -v '^DEVKIT_CI_LANE_SIZES=' "$ws/.vig-os" >"$BATS_TEST_TMPDIR/original-manifest"
    local value
    for value in unknown=large test=huge small=large Test=large test=LARGE \
        test =large test= test==large 'test=large,' ,test=large \
        test=large,,lint=large 'test =large' 'test= large' \
        test=large,test=xlarge test=large,test=large; do
        cp "$BATS_TEST_TMPDIR/original-manifest" "$ws/.vig-os"
        printf '\nDEVKIT_CI_LANE_SIZES=%s\n' "$value" >>"$ws/.vig-os"
        cp "$ws/.vig-os" "$BATS_TEST_TMPDIR/before"
        run _upgrade_no_flags "$ws"
        assert_failure
        assert_output --partial 'DEVKIT_CI_LANE_SIZES'
        if [[ "$value" == test=large,test=* ]]; then
            assert_output --partial 'Duplicate'
            assert_output --partial 'test'
        fi
        run cmp "$BATS_TEST_TMPDIR/before" "$ws/.vig-os"
        assert_success
    done
}

@test "lane sizes template is empty and documented (#1927)" {
    run grep -x 'DEVKIT_CI_LANE_SIZES=' "$TEMPLATE_DIR/.vig-os"
    assert_success
}

@test "container runner opt-in persists across force upgrades (#2045)" {
    ws="$BATS_TEST_TMPDIR/container-runners"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    grep -v '^DEVKIT_CI_CONTAINER_RUNNERS=' "$ws/.vig-os" >"$BATS_TEST_TMPDIR/base"
    cp "$BATS_TEST_TMPDIR/base" "$ws/.vig-os"
    printf '\nDEVKIT_CI_CONTAINER_RUNNERS=true\n' >>"$ws/.vig-os"
    run _upgrade_no_flags "$ws"
    assert_success
    run grep -x 'DEVKIT_CI_CONTAINER_RUNNERS=true' "$ws/.vig-os"
    assert_success
}

@test "container runner opt-in rejects invalid values before writing (#2045)" {
    ws="$BATS_TEST_TMPDIR/container-runners-invalid"
    mkdir -p "$ws"
    run _clone_shared both "$ws"
    assert_success
    grep -v '^DEVKIT_CI_CONTAINER_RUNNERS=' "$ws/.vig-os" >"$BATS_TEST_TMPDIR/original-manifest"
    local value
    for value in yes True TRUE 1 on false,true maybe; do
        cp "$BATS_TEST_TMPDIR/original-manifest" "$ws/.vig-os"
        printf '\nDEVKIT_CI_CONTAINER_RUNNERS=%s\n' "$value" >>"$ws/.vig-os"
        cp "$ws/.vig-os" "$BATS_TEST_TMPDIR/before"
        run _upgrade_no_flags "$ws"
        assert_failure
        assert_output --partial 'Invalid DEVKIT_CI_CONTAINER_RUNNERS'
        assert_output --partial 'true | false'
        run cmp "$BATS_TEST_TMPDIR/before" "$ws/.vig-os"
        assert_success
    done
}

_runner_migration_upgrade() {
    local ws="$1"
    shift
    env "$@" TEMPLATE_DIR="$TEMPLATE_DIR" WORKSPACE_DIR="$ws" \
        bash "$INIT_WORKSPACE_SH" --force --no-prompts
}

# Migration runs the actual scaffold, with the default-branch workflow's env.
_runner_migration_seed() {
    ws="$BATS_TEST_TMPDIR/runner-migration"
    mkdir -p "$ws"
    _clone_shared direnv "$ws"
    grep -vE '^DEVKIT_CI_(RUNNER|LANE_SIZES)=' "$ws/.vig-os" >"$ws/manifest.tmp"
    mv "$ws/manifest.tmp" "$ws/.vig-os"
    unset DEVKIT_UPGRADE_CONTEXT DEVKIT_UPGRADE_CI_RUNNER_SMALL \
        DEVKIT_UPGRADE_CI_RUNNER_LARGE DEVKIT_UPGRADE_CI_RUNNER_XLARGE \
        DEVKIT_UPGRADE_LEGACY_RESOLVE_RUNNER DEVKIT_UPGRADE_REPO_PRIVATE
}

@test "runner migration strips only valid variables covering the effective map (#1929)" {
    _runner_migration_seed
    local -a migration_env=(DEVKIT_UPGRADE_CONTEXT=1 DEVKIT_UPGRADE_CI_RUNNER_SMALL=pool-s)
    local sizes large xlarge expected
    for spec in 'none|none|none|removed' 'test=large|pool-l|none|removed' \
        'test=xlarge,lint=large|pool-l|pool-x|removed' \
        'test=large|none|pool-x|kept' 'test=xlarge|pool-l|none|kept' \
        'none|unused|unused|removed'; do
        IFS='|' read -r sizes large xlarge expected <<<"$spec"
        [[ "$sizes" != none ]] || sizes=''
        migration_env=(DEVKIT_UPGRADE_CONTEXT=1 DEVKIT_UPGRADE_CI_RUNNER_SMALL=pool-s
            "DEVKIT_UPGRADE_CI_RUNNER_LARGE=${large/none/}" "DEVKIT_UPGRADE_CI_RUNNER_XLARGE=${xlarge/none/}")
        printf '\nDEVKIT_CI_RUNNER=private-pool\nDEVKIT_CI_LANE_SIZES=%s\n' "$sizes" >>"$ws/.vig-os"
        run _runner_migration_upgrade "$ws" ${migration_env[@]+"${migration_env[@]}"}
        assert_success
        assert_output --partial 'ci-runner-migration:'
        refute_output --partial 'private-pool'
        if [[ "$expected" == removed ]]; then
            run grep '^DEVKIT_CI_RUNNER=private-pool$' "$ws/.vig-os"
            assert_failure
        else
            assert_output --partial 'repository level'
            assert_output --partial 'N+2'
            run grep '^DEVKIT_CI_RUNNER=private-pool$' "$ws/.vig-os"
            assert_success
        fi
        # Remove duplicate keys before the next independent case.
        grep -vE '^DEVKIT_CI_(RUNNER|LANE_SIZES)=' "$ws/.vig-os" >"$ws/manifest.tmp"
        mv "$ws/manifest.tmp" "$ws/.vig-os"
    done
}

# In a container-ish mode the variables place lanes only with the opt-in key
# (#2045), so a legacy key is inert there only when the repo also opted in:
# stripping it otherwise would move every lane onto hosted runners.
@test "runner migration keeps the legacy key in a gated container mode (#2045)" {
    local repo="$BATS_TEST_TMPDIR/runner-migration-gated"
    mkdir -p "$repo"
    _clone_shared both "$repo"
    unset DEVKIT_UPGRADE_CI_RUNNER_LARGE DEVKIT_UPGRADE_CI_RUNNER_XLARGE \
        DEVKIT_UPGRADE_LEGACY_RESOLVE_RUNNER DEVKIT_UPGRADE_REPO_PRIVATE
    local opt_in expected
    for spec in 'none|kept' 'false|kept' 'true|removed'; do
        IFS='|' read -r opt_in expected <<<"$spec"
        grep -vE '^DEVKIT_CI_(RUNNER|LANE_SIZES|CONTAINER_RUNNERS)=' "$repo/.vig-os" >"$repo/manifest.tmp"
        mv "$repo/manifest.tmp" "$repo/.vig-os"
        printf '\nDEVKIT_CI_RUNNER=private-pool\n' >>"$repo/.vig-os"
        [[ "$opt_in" == none ]] || printf 'DEVKIT_CI_CONTAINER_RUNNERS=%s\n' "$opt_in" >>"$repo/.vig-os"
        run _runner_migration_upgrade "$repo" DEVKIT_UPGRADE_CONTEXT=1 DEVKIT_UPGRADE_CI_RUNNER_SMALL=pool-s
        assert_success
        refute_output --partial 'private-pool'
        if [[ "$expected" == removed ]]; then
            assert_output --partial 'ci-runner-migration: DEVKIT_CI_RUNNER removed'
            run grep '^DEVKIT_CI_RUNNER=private-pool$' "$repo/.vig-os"
            assert_failure
        else
            assert_output --partial 'ci-runner-migration: DEVKIT_CI_RUNNER kept'
            assert_output --partial 'DEVKIT_CI_CONTAINER_RUNNERS=true'
            run grep -x 'DEVKIT_CI_RUNNER=private-pool' "$repo/.vig-os"
            assert_success
        fi
    done
}

@test "runner migration keeps malformed missing and whitespace variables (#1929)" {
    _runner_migration_seed
    local -a migration_env=(DEVKIT_UPGRADE_CONTEXT=1)
    local value
    for value in '' ' ' ' pool-s' 'pool-s ' 'pool,s' '["pool-s"]' 'pool s' 'pool@'; do
        migration_env=(DEVKIT_UPGRADE_CONTEXT=1 "DEVKIT_UPGRADE_CI_RUNNER_SMALL=$value")
        printf '\nDEVKIT_CI_RUNNER=private-pool\n' >>"$ws/.vig-os"
        run _runner_migration_upgrade "$ws" ${migration_env[@]+"${migration_env[@]}"}
        assert_success
        assert_output --partial 'gh variable set CI_RUNNER_SMALL --body <label>'
        run grep -x 'DEVKIT_CI_RUNNER=private-pool' "$ws/.vig-os"
        assert_success
    done
}

@test "runner migration local force never strips even with variables (#1929)" {
    _runner_migration_seed
    local -a migration_env=(DEVKIT_UPGRADE_CI_RUNNER_SMALL=pool-s)
    printf '\nDEVKIT_CI_RUNNER=private-pool\n' >>"$ws/.vig-os"
    run _runner_migration_upgrade "$ws" ${migration_env[@]+"${migration_env[@]}"}
    assert_success
    assert_output --partial 'ci-runner-migration:'
    run grep -x 'DEVKIT_CI_RUNNER=private-pool' "$ws/.vig-os"
    assert_success
}

@test "runner migration adopt N+1 before releasing N to main keeps key (#1929)" {
    local -a migration_env=()
    _runner_migration_seed
    # main still has the pre-N install/PR-body steps: no upgrade env, and only
    # flake-bump/preserved-hook lines lifted. dev may already carry N's files.
    printf '\nDEVKIT_CI_RUNNER=private-pool\n' >>"$ws/.vig-os"
    run _runner_migration_upgrade "$ws" ${migration_env[@]+"${migration_env[@]}"}
    assert_success
    assert_output --partial 'ci-runner-migration:'
    local log="$output"
    run grep -x 'DEVKIT_CI_RUNNER=private-pool' "$ws/.vig-os"
    assert_success
    run bash -c 'printf "%s\n" "$1" | grep -E "^(flake-bump:|preserved-hook-(drift|fold|insert):)" | grep "ci-runner-migration:"' bash "$log"
    assert_failure
}

@test "runner migration no-key table legacy private public and configured (#1929)" {
    _runner_migration_seed
    local -a migration_env=(DEVKIT_UPGRADE_CONTEXT=1 DEVKIT_UPGRADE_LEGACY_RESOLVE_RUNNER=private-pool)
    run _runner_migration_upgrade "$ws" ${migration_env[@]+"${migration_env[@]}"}
    assert_success
    assert_output --partial 'ci-runner-migration:'
    assert_output --partial 'CI_RUNNER_SMALL'
    assert_output --partial 'delete'
    refute_output --partial 'private-pool'
    migration_env=(DEVKIT_UPGRADE_CONTEXT=1 DEVKIT_UPGRADE_REPO_PRIVATE=true)
    run _runner_migration_upgrade "$ws" ${migration_env[@]+"${migration_env[@]}"}
    assert_success
    assert_output --partial 'organization variables do not reach private repos on GitHub Free'
    assert_output --partial 'ubuntu-26.04'
    migration_env=(DEVKIT_UPGRADE_CONTEXT=1 DEVKIT_UPGRADE_REPO_PRIVATE=false)
    run _runner_migration_upgrade "$ws" ${migration_env[@]+"${migration_env[@]}"}
    assert_success
    refute_output --partial 'ci-runner-migration:'
    migration_env=(DEVKIT_UPGRADE_CONTEXT=1 DEVKIT_UPGRADE_REPO_PRIVATE=true DEVKIT_UPGRADE_CI_RUNNER_SMALL=ubuntu-26.04)
    run _runner_migration_upgrade "$ws" ${migration_env[@]+"${migration_env[@]}"}
    assert_success
    refute_output --partial 'ci-runner-migration:'
}

@test "runner migration reconciles each stock seeded job and preserves drift (#1929)" {
    local -a migration_env=(DEVKIT_UPGRADE_CONTEXT=1 DEVKIT_UPGRADE_CI_RUNNER_SMALL=pool-s)
    _runner_migration_seed
    local file
    for file in prepare-release-extension release-extension publish-release-extension; do
        cat >"$ws/.github/workflows/$file.yml" <<'YAML'
name: Consumer hook
on: workflow_call
jobs:
  stock:
    runs-on: ${{ vars.DEVKIT_CI_RESOLVE_RUNNER || 'ubuntu-26.04' }}
    steps: []
  custom:
    runs-on: custom-pool
    steps: []
  almost:
    runs-on: ${{ vars.CUSTOM_RUNNER || 'ubuntu-26.04' }} # custom
    steps: []
YAML
    done
    run _runner_migration_upgrade "$ws" ${migration_env[@]+"${migration_env[@]}"}
    assert_success
    assert_output --partial 'ci-runner-migration: Seeded hook reconciled: stock in .github/workflows/'
    assert_output --partial 'ci-runner-migration: Seeded hook drift: custom in .github/workflows/'
    assert_output --partial 'ci-runner-migration: Seeded hook drift: almost in .github/workflows/'
    for file in prepare-release-extension release-extension publish-release-extension; do
        run grep -F 'vars.CI_RUNNER_SMALL' "$ws/.github/workflows/$file.yml"
        assert_success
        assert_output --partial 'github.event.pull_request.head.repo.full_name != github.repository'
        run grep -F 'runs-on: custom-pool' "$ws/.github/workflows/$file.yml"
        assert_success
        run grep -F "}} # custom" "$ws/.github/workflows/$file.yml"
        assert_success
    done
    run _runner_migration_upgrade "$ws" ${migration_env[@]+"${migration_env[@]}"}
    assert_success
    refute_output --partial 'Seeded hook reconciled: stock'
}
