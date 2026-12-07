#!/usr/bin/env bats
# BATS tests for scripts/consumer-matrix/render-cell.sh (#1762): the cell list
# the CI job loops over, and each cell's seed -> rendered .vig-os contract. The
# gates themselves run in CI's consumer-matrix job; here only the cheap,
# hermetic half is pinned (no prek, no zizmor, no network).

bats_require_minimum_version 1.5.0

setup() {
    load test_helper
    RENDER_CELL="$PROJECT_ROOT/scripts/consumer-matrix/render-cell.sh"
    # init-workspace.sh ends with `just sync` in devcontainer/both modes; stub
    # just, as init-workspace.bats does, so a render stays hermetic.
    STUB_BIN="$BATS_TEST_TMPDIR/stub-bin"
    mkdir -p "$STUB_BIN"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$STUB_BIN/just"
    chmod +x "$STUB_BIN/just"
}

# Value of KEY $2 in the .vig-os of workspace $1 (empty when absent).
_manifest() {
    sed -n "s/^$2=//p" "$1/.vig-os"
}

@test "list prints exactly the cells, one per line" {
    run "$RENDER_CELL" list
    assert_success
    assert_output "$(printf '%s\n' direnv devcontainer bare trunk \
        features-disabled ci-runner runner-key-only runner-gitflow tag-prefix language-guard \
        python node rust direnv-flake rust-flake)"
}

@test "an unknown cell is refused, naming the known cells" {
    run "$RENDER_CELL" seed no-such-cell
    assert_failure
    assert_output --partial "unknown cell 'no-such-cell'"
    assert_output --partial "language-guard"
}

@test "mode and workflow cells pre-seed nothing" {
    local cell
    for cell in direnv devcontainer bare trunk python node rust direnv-flake rust-flake; do
        run "$RENDER_CELL" seed "$cell"
        assert_success
        assert_output ""
    done
}

@test "features-disabled seeds every default-on feature group init-workspace.sh knows (#2122)" {
    local registry valid
    registry="$(sed -n 's/^FEATURE_GROUPS=(\(.*\))$/\1/p' "$PROJECT_ROOT/assets/init-workspace.sh")"
    [[ -n "$registry" ]]
    # Only default-on groups have an opt-out: a default-off group in
    # DEVKIT_FEATURES_DISABLED aborts the scaffold (#2122).
    valid="$(tr ' ' '\n' <<<"$registry" | sed -n 's/:on$//p' | paste -sd, -)"
    [[ -n "$valid" ]]
    [[ ",$valid," == *",release,"* && ",$valid," != *",harness,"* ]]
    run "$RENDER_CELL" seed features-disabled
    assert_success
    assert_output "DEVKIT_FEATURES_DISABLED=$valid"
}

@test "knob cells seed their knob" {
    # Mode `both`: the variables place lanes only with the opt-in (#2045).
    run "$RENDER_CELL" seed ci-runner
    assert_output "DEVKIT_CI_CONTAINER_RUNNERS=true"
    run "$RENDER_CELL" seed tag-prefix
    assert_output "DEVKIT_TAG_PREFIX=v"
    run "$RENDER_CELL" seed language-guard
    assert_output "DEVKIT_LANGUAGES=python"
}

@test "every seeded knob survives a first-scaffold render into .vig-os" {
    local cell ws line
    for cell in features-disabled ci-runner tag-prefix language-guard; do
        ws="$BATS_TEST_TMPDIR/$cell"
        PATH="$STUB_BIN:$PATH" run "$RENDER_CELL" render "$cell" "$ws"
        assert_success
        assert_equal "$(_manifest "$ws" DEVKIT_MODE)" both
        while IFS= read -r line; do
            run grep -qxF -- "$line" "$ws/.vig-os"
            assert_success
        done < <("$RENDER_CELL" seed "$cell")
    done
}

@test "language-guard renders a declared language with no marker file (#1466)" {
    local ws="$BATS_TEST_TMPDIR/language-guard"
    PATH="$STUB_BIN:$PATH" run "$RENDER_CELL" render language-guard "$ws"
    assert_success
    assert_equal "$(_manifest "$ws" DEVKIT_LANGUAGES)" python
    assert_file_not_exists "$ws/pyproject.toml"
}

@test "mode cells render their mode; trunk renders the trunk model in both mode" {
    local cell ws
    for cell in direnv devcontainer bare; do
        ws="$BATS_TEST_TMPDIR/$cell"
        PATH="$STUB_BIN:$PATH" run "$RENDER_CELL" render "$cell" "$ws"
        assert_success
        assert_equal "$(_manifest "$ws" DEVKIT_MODE)" "$cell"
        assert_equal "$(_manifest "$ws" DEVKIT_WORKFLOW)" ""
    done
    # `both`, not direnv: direnv ships no .pre-commit-config.yaml, so only a
    # mode with the scaffolded hook config runs the trunk branch guard.
    ws="$BATS_TEST_TMPDIR/trunk"
    PATH="$STUB_BIN:$PATH" run "$RENDER_CELL" render trunk "$ws"
    assert_success
    assert_equal "$(_manifest "$ws" DEVKIT_MODE)" both
    assert_equal "$(_manifest "$ws" DEVKIT_WORKFLOW)" trunk
    assert_file_exists "$ws/.pre-commit-config.yaml"
}

@test "render refuses a non-empty workspace" {
    local ws="$BATS_TEST_TMPDIR/busy"
    mkdir -p "$ws"
    touch "$ws/keep"
    run "$RENDER_CELL" render direnv "$ws"
    assert_failure
    assert_output --partial "refusing to render into non-empty"
}

@test "language cells render their fixture and the scaffold detects the language" {
    local lang ws marker
    for lang in python node rust; do
        case "$lang" in
            python) marker=pyproject.toml ;;
            node) marker=package.json ;;
            rust) marker=Cargo.toml ;;
        esac
        ws="$BATS_TEST_TMPDIR/$lang"
        PATH="$STUB_BIN:$PATH" run "$RENDER_CELL" render "$lang" "$ws"
        assert_success
        assert_file_exists "$ws/$marker"
        assert_equal "$(_manifest "$ws" DEVKIT_LANGUAGES)" "$lang"
        assert_equal "$(_manifest "$ws" DEVKIT_MODE)" bare
    done
}

@test "the node cell gets the npm-mapped justfile.project" {
    local ws="$BATS_TEST_TMPDIR/node"
    PATH="$STUB_BIN:$PATH" run "$RENDER_CELL" render node "$ws"
    assert_success
    run grep -q 'npm test' "$ws/justfile.project"
    assert_success
}

@test "the rust cell gets the cargo justfile.project (#1496)" {
    local ws="$BATS_TEST_TMPDIR/rust"
    PATH="$STUB_BIN:$PATH" run "$RENDER_CELL" render rust "$ws"
    assert_success
    run grep -q 'cargo test --workspace' "$ws/justfile.project"
    assert_success
}

@test "rust-flake renders the rust fixture in direnv mode on the mkRustProject flake (#1496)" {
    local ws="$BATS_TEST_TMPDIR/rust-flake"
    PATH="$STUB_BIN:$PATH" run "$RENDER_CELL" render rust-flake "$ws"
    assert_success
    assert_equal "$(_manifest "$ws" DEVKIT_MODE)" direnv
    assert_equal "$(_manifest "$ws" DEVKIT_LANGUAGES)" rust
    assert_file_exists "$ws/Cargo.lock"
    run grep -q 'vigos.lib.mkRustProject' "$ws/flake.nix"
    assert_success
}

@test "every language fixture test can prove it ran" {
    local lang
    for lang in python node rust; do
        run grep -rq CONSUMER_MATRIX_SENTINEL "$PROJECT_ROOT/tests/fixtures/consumer/$lang"
        assert_success
    done
}

@test "direnv-flake renders direnv mode with a flake and flake-generated hooks" {
    local ws="$BATS_TEST_TMPDIR/direnv-flake"
    PATH="$STUB_BIN:$PATH" run "$RENDER_CELL" render direnv-flake "$ws"
    assert_success
    assert_equal "$(_manifest "$ws" DEVKIT_MODE)" direnv
    assert_file_exists "$ws/flake.nix"
    assert_file_not_exists "$ws/.pre-commit-config.yaml"
}

# ── Strict expected-fail (#1496) ─────────────────────────────────────────────
# The verdict logic is sourced and called directly: the gates themselves need
# prek/uv/nix, but whether a cell's outcome is an accepted known defect is pure.

_source_render_cell() {
    # shellcheck source=/dev/null
    source "$RENDER_CELL"
}

# No cell carries a marker today (#1496 removed the last); the mechanism is
# exercised through a synthetic one so it stays tested for the next defect.
_mark_demo() {
    _source_render_cell
    # shellcheck disable=SC2034 # read by cell_verdict, sourced above
    EXPECTED_FAIL["demo"]="test #0"
}

@test "no cell carries an expected-fail marker once #1496 is fixed" {
    _source_render_cell
    local cell
    for cell in $("$RENDER_CELL" list); do
        run expected_fail_spec "$cell"
        assert_output ""
    done
}

@test "expected-fail holds only for the exact silent-no-op failure" {
    _mark_demo
    run cell_verdict demo true test
    assert_success
    assert_output --partial "expected-fail (#0)"
}

@test "an expected-fail cell that passes fails, asking to drop the marker" {
    _mark_demo
    run cell_verdict demo false
    assert_failure
    assert_output --partial "demo now passes — remove the #0 expected-fail marker"
}

@test "an expected-fail cell failing any other way is still a failure" {
    _mark_demo
    run cell_verdict demo false test
    assert_failure
    run cell_verdict demo true test lint
    assert_failure
    run cell_verdict demo false lint
    assert_failure
}

@test "unmarked cells pass only with no failed gate" {
    _source_render_cell
    run cell_verdict python false
    assert_success
    run cell_verdict python true test
    assert_failure
}

# Release N runner gates execute the rendered action, without scheduling runners.
_render_runner() {
    local cell="$1"
    ws="$BATS_TEST_TMPDIR/$cell"
    PATH="$STUB_BIN:$PATH" run "$RENDER_CELL" render "$cell" "$ws"
    assert_success
    _source_render_cell
    cell_spec "$cell"
    cd "$ws" || return 1
}

@test "key-only cell renders the legacy key and checks the full per-run warning" {
    _render_runner runner-key-only
    assert_equal "$(_manifest "$ws" DEVKIT_CI_RUNNER)" pool-legacy
    run gate_runners
    assert_success
    assert_output --partial '::warning::DEVKIT_CI_RUNNER is deprecated and stops selecting runners in N+2.'
    assert_output --partial 'gh variable set CI_RUNNER_SMALL --body <label>'
    assert_output --partial 'MIGRATION.md#run-ci-on-self-hosted-runners'
    # Canary: a truncated warning must make the gate red.
    python3 - <<'PYEDIT'
from pathlib import Path
p = Path('.github/actions/resolve-toolchain/action.yml')
p.write_text(p.read_text().replace('Use repository-level variables on a private GitHub Free repo.', ''))
PYEDIT
    run gate_runners
    assert_failure
}

@test "variables-only cell takes a label parameter and checks all class outputs" {
    export CONSUMER_MATRIX_RUNNER_LABEL=pool-custom
    _render_runner ci-runner
    assert_equal "$(_manifest "$ws" DEVKIT_CI_RUNNER)" ""
    run gate_runners
    assert_success
    refute_output --partial '::warning::'
    assert_output --partial 'pool-custom'
    # Canary: substituting a hosted runner for the variable must fail.
    python3 - <<'PYEDIT'
from pathlib import Path
p = Path('.github/actions/resolve-toolchain/action.yml')
p.write_text(p.read_text().replace('--arg label "$raw"', '--arg label "ubuntu-26.04"'))
PYEDIT
    run gate_runners
    assert_failure
}

@test "gitflow adoption uses pre-N main with dev ahead and keeps the warning channel" {
    _render_runner runner-gitflow
    run git merge-base --is-ancestor main dev
    assert_success
    run git rev-list --count main..dev
    assert_output 1
    run git branch --show-current
    assert_output chore/adopt-devkit
    assert_equal "$(_manifest "$ws" DEVKIT_CI_RUNNER)" pool-legacy
    run gate_adoption
    assert_success
    run gate_runners
    assert_success
    assert_output --partial '::warning::DEVKIT_CI_RUNNER is deprecated'
    run cat .git/consumer-matrix/pr-body
    assert_output --partial 'Automated devkit upgrade'
    refute_output --partial 'CI runner migration'
    refute_output --partial 'ci-runner-migration:'
    # Canary: accidentally lifting the new channel must fail adoption proof.
    echo '### CI runner migration' >> .git/consumer-matrix/pr-body
    run gate_adoption
    assert_failure
}

# Mutation copies keep the checkout and its immutable release tags untouched.
_mutant_runner() {
    local mutation="$1" copy="$BATS_TEST_TMPDIR/mutant"
    git clone -q --shared "$PROJECT_ROOT" "$copy"
    cp -a "$PROJECT_ROOT/scripts/consumer-matrix/." "$copy/scripts/consumer-matrix/"
    cp -a "$PROJECT_ROOT/tests/." "$copy/tests/"
    cp "$PROJECT_ROOT/install.sh" "$copy/install.sh"
    cp "$PROJECT_ROOT/assets/init-workspace.sh" "$copy/assets/init-workspace.sh"
    cp "$PROJECT_ROOT/assets/preserved-hooks.sh" "$copy/assets/preserved-hooks.sh"
    RENDER_CELL="$copy/scripts/consumer-matrix/render-cell.sh"
    python3 - "$copy" "$mutation" <<'PYEDIT'
import sys
from pathlib import Path
root, mutation = Path(sys.argv[1]), sys.argv[2]
if mutation == 'hook-drift':
    p = root / 'assets/init-workspace.sh'
    text = p.read_text().replace('\n', '\necho "preserved-hook-drift: DEVKIT_CI_RUNNER is deprecated; set CI_RUNNER_SMALL before N+2"\n', 1)
elif mutation == 'writeback':
    p = root / 'assets/init-workspace.sh'
    text = p.read_text().replace('cat "$tmp" > "$WORKSPACE_DIR/$path"', ':')
else:
    p = root / 'install.sh'
    text = p.read_text().replace('    DEVKIT_UPGRADE_CONTEXT\n', '')
p.write_text(text)
PYEDIT
}

@test "pre-N adoption body catches migration smuggled through hook drift" {
    _mutant_runner hook-drift
    _render_runner runner-gitflow
    run gate_adoption
    assert_failure
}

@test "gitflow gate exercises install context forwarding (M7)" {
    _mutant_runner context
    PATH="$STUB_BIN:$PATH" run "$RENDER_CELL" render runner-gitflow "$BATS_TEST_TMPDIR/adopt"
    assert_failure
    assert_output --partial 'migration context did not reach the scaffold'
}

@test "gitflow gate asserts the complete install migration finding" {
    _render_runner runner-gitflow
    python3 - <<'PYEDIT'
from pathlib import Path
p = Path('.git/consumer-matrix/install.log')
p.write_text(p.read_text().replace('Until N+2 the key keeps working;', ''))
PYEDIT
    run gate_adoption
    assert_failure
}

@test "gitflow render fails clearly without the required pre-N tag" {
    _mutant_runner context
    git -C "${RENDER_CELL%/scripts/consumer-matrix/render-cell.sh}" tag -d 1.18.0
    PATH="$STUB_BIN:$PATH" run "$RENDER_CELL" render runner-gitflow "$BATS_TEST_TMPDIR/adopt"
    assert_failure
    assert_output --partial 'required pre-N tag 1.18.0 missing'
}

@test "runner wiring rejects SMALL substituted for LARGE (M2)" {
    _render_runner ci-runner
    python3 - <<'PYEDIT'
from pathlib import Path
p = Path('.github/workflows/ci.yml')
p.write_text(p.read_text().replace('runner-large: ${{ vars.CI_RUNNER_LARGE }}', 'runner-large: ${{ vars.CI_RUNNER_SMALL }}'))
PYEDIT
    run gate_runners
    assert_failure
}

@test "runner wiring rejects test scheduled on LARGE (M3)" {
    _render_runner ci-runner
    python3 - <<'PYEDIT'
from pathlib import Path
p = Path('.github/workflows/ci.yml')
p.write_text(p.read_text().replace('fromJSON(needs.resolve-toolchain.outputs.runners).test', 'fromJSON(needs.resolve-toolchain.outputs.runners).large'))
PYEDIT
    run gate_runners
    assert_failure
}

@test "adoption replay reads BASE and HOOK_DRIFT from the shipped step env" {
    _render_runner runner-gitflow
    python3 - <<'PYEDIT'
from pathlib import Path
p = Path('.git/consumer-matrix/pre-n.yml')
p.write_text(p.read_text().replace('BASE: dev', 'BASE: main').replace('HOOK_DRIFT: ${{ steps.upgrade.outputs.hook-drift }}', 'HOOK_DRIFT: x'))
PYEDIT
    run adoption_body "$ws"
    assert_success
    run gate_adoption
    assert_failure
}

@test "migration checks the rewritten seeded files as well as reconcile logs" {
    _mutant_runner writeback
    PATH="$STUB_BIN:$PATH" run "$RENDER_CELL" render runner-gitflow "$BATS_TEST_TMPDIR/adopt"
    assert_failure
    assert_output --partial 'seeded runner was not rewritten'
}
