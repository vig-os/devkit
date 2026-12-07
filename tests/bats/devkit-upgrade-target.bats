#!/usr/bin/env bats
# BATS tests for devkit-upgrade's target resolution and major guard (#2131).
#
# The scaffolded devkit-upgrade.yml delegates the version decision to
# .github/scripts/devkit-upgrade-target.sh so it can be executed here: a
# scheduled run stays within the pinned major; only an explicit dispatch may
# cross one, and says so. tests/test_workflow_devkit_upgrade.py pins the wiring.

bats_require_minimum_version 1.5.0

setup() {
    load test_helper
    HELPER="$PROJECT_ROOT/assets/workspace/.github/scripts/devkit-upgrade-target.sh"
    RELEASES="$BATS_TEST_TMPDIR/releases.json"
}

# Write a `gh api --paginate --slurp .../releases` response (an array of
# pages) from `tag[:prerelease|:draft]` arguments, split over two pages.
_releases() {
    local spec tag flag pre draft objs=()
    for spec in "$@"; do
        tag="${spec%%:*}"
        flag=""
        [[ "$spec" == *:* ]] && flag="${spec#*:}"
        pre=false
        draft=false
        [ "$flag" = prerelease ] && pre=true
        [ "$flag" = draft ] && draft=true
        objs+=("{\"tag_name\":\"$tag\",\"prerelease\":$pre,\"draft\":$draft}")
    done
    local IFS=,
    local half=$((${#objs[@]} / 2))
    printf '[[%s],[%s]]\n' "${objs[*]:0:half}" "${objs[*]:half}" >"$RELEASES"
}

_schedule() { bash "$HELPER" schedule "$1" <"$RELEASES"; }

# ── scheduled runs stay within the pinned major ──────────────────────────────

@test "schedule: 1.19.2 pinned resolves to 1.20.0, not 2.0.0 (#2131)" {
    _releases 1.19.2 1.20.0 2.0.0
    run --separate-stderr _schedule 1.19.2
    assert_success
    assert_line 'proceed=true'
    assert_line 'target=1.20.0'
    assert_line 'train=1.20.0'
    assert_line 'branch-suffix=1-20-0'
    assert_line 'major-crossing=false'
    # The newer major is named, with the way to cross it.
    [[ "$stderr" == *2.0.0* ]]
    [[ "$stderr" == *workflow_dispatch* ]]
}

@test "schedule: picks the newest in-major release regardless of list order (#2131)" {
    _releases 2.0.0 1.20.1 1.9.9 1.20.10 1.20.2
    run --separate-stderr _schedule 1.19.2
    assert_success
    assert_line 'target=1.20.10'
}

@test "schedule: accepts a v-prefixed tag (#2131)" {
    _releases v1.19.2 v1.20.0
    run --separate-stderr _schedule 1.19.2
    assert_success
    assert_line 'target=1.20.0'
}

@test "schedule: already at the newest in-major release is a no-op (#2131)" {
    _releases 1.19.2 1.20.0 2.0.0
    run --separate-stderr _schedule 1.20.0
    assert_success
    assert_output 'proceed=false'
    [[ "$stderr" == *no-op* ]]
}

@test "schedule: an rc of a newer train is never downgraded (#2131)" {
    _releases 1.19.2 1.20.0
    run --separate-stderr _schedule 1.21.0-rc1
    assert_success
    assert_output 'proceed=false'
}

@test "schedule: an rc pin moves to its own final (#2131)" {
    _releases 1.19.2 1.20.0
    run --separate-stderr _schedule 1.20.0-rc2
    assert_success
    assert_line 'target=1.20.0'
}

@test "schedule: no release in the pinned major is a no-op (#2131)" {
    _releases 2.0.0 2.1.0
    run --separate-stderr _schedule 3.0.0
    assert_success
    assert_output 'proceed=false'
}

@test "schedule: prereleases and drafts are ignored (#2131)" {
    _releases 1.19.2 1.21.0:prerelease 1.22.0:draft 1.23.0-rc1 1.20.0
    run --separate-stderr _schedule 1.19.2
    assert_success
    assert_line 'target=1.20.0'
}

@test "schedule: only prereleases and drafts newer than the pin is a no-op (#2131)" {
    _releases 1.19.2 1.20.0:prerelease 1.20.1:draft
    run --separate-stderr _schedule 1.19.2
    assert_success
    assert_output 'proceed=false'
}

@test "schedule: no final release at all is a no-op (#2131)" {
    _releases 1.20.0:prerelease 1.21.0-rc1 1.22.0:draft
    run --separate-stderr _schedule 1.19.2
    assert_success
    assert_output 'proceed=false'
}

@test "schedule: an empty release list is a no-op (#2131)" {
    printf '[[]]\n' >"$RELEASES"
    run --separate-stderr _schedule 1.19.2
    assert_success
    assert_output 'proceed=false'
}

@test "schedule: a garbage release tag is never selected (#2131)" {
    _releases 1.19.2 '1.99.0;rm' 1.20.0 'latest' '1.30' '01.98.0'
    run --separate-stderr _schedule 1.19.2
    assert_success
    assert_line 'target=1.20.0'
}

@test "schedule: a garbage pin fails closed (#2131)" {
    _releases 1.19.2 1.20.0
    run --separate-stderr _schedule 'next'
    assert_failure
    assert_output ''
    [[ "$stderr" == *'::error::'* ]]
}

@test "schedule: an unreadable release list fails closed (#2131)" {
    printf 'not json\n' >"$RELEASES"
    run --separate-stderr _schedule 1.19.2
    assert_failure
    assert_output ''
    [[ "$stderr" == *'::error::'* ]]
}

# ── an explicit dispatch may cross a major, and says so ──────────────────────

@test "dispatch: 2.0.0 from 1.19.2 resolves to 2.0.0 and flags the crossing (#2131)" {
    run --separate-stderr bash "$HELPER" dispatch 1.19.2 2.0.0
    assert_success
    assert_line 'proceed=true'
    assert_line 'target=2.0.0'
    assert_line 'train=2.0.0'
    assert_line 'branch-suffix=2-0-0'
    assert_line 'major-crossing=true'
    [[ "$stderr" == *"crosses"* ]]
}

@test "dispatch: an in-major version does not flag a crossing (#2131)" {
    run --separate-stderr bash "$HELPER" dispatch 1.19.2 v1.20.0-rc1
    assert_success
    assert_line 'target=1.20.0-rc1'
    assert_line 'train=1.20.0'
    assert_line 'major-crossing=false'
}

@test "dispatch: a garbage version fails closed (#2131)" {
    run --separate-stderr bash "$HELPER" dispatch 1.19.2 '2.0.0; rm -rf /'
    assert_failure
    assert_output ''
    [[ "$stderr" == *'::error::'* ]]
}

@test "dispatch: a garbage pin fails closed (#2131)" {
    run --separate-stderr bash "$HELPER" dispatch '' 2.0.0
    assert_failure
    assert_output ''
    [[ "$stderr" == *'::error::'* ]]
}

@test "an unknown mode fails closed (#2131)" {
    run --separate-stderr bash "$HELPER" latest 1.19.2
    assert_failure
    assert_output ''
    [[ "$stderr" == *'::error::'* ]]
}
