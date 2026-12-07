#!/usr/bin/env bash
# Managed by vigOS devkit — regenerated on upgrade; local edits are lost.
# Customize in justfile.project. Bugs / missing tools: https://github.com/vig-os/devkit/issues

# Resolve devkit-upgrade.yml's target version (#2131).
#
#   devkit-upgrade-target.sh schedule <current-pin>   < releases.json
#   devkit-upgrade-target.sh dispatch <current-pin> <requested-version>
#
# `schedule` reads the `gh api --paginate --slurp .../releases` response (an
# array of pages, or one flat array) and selects the newest published final
# release whose MAJOR equals the pin's: a new devkit major never arrives as a
# scheduled adoption PR. Crossing a major takes `dispatch` with an explicit
# version, which is adopted as given (final or prerelease, either direction)
# and reported as `major-crossing=true` when the majors differ.
#
# stdout carries only $GITHUB_OUTPUT lines (`proceed=false`, or `proceed=true`
# plus target, train, branch-suffix and major-crossing); log lines go to
# stderr. Fails closed: a malformed pin, requested version or release list
# exits non-zero with nothing on stdout, and a release tag that is not a strict
# X.Y.Z final is never selected.

set -euo pipefail

SEMVER_RE='^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$'
# Selectable releases: canonical SemVer finals, no leading zeros.
FINAL_RE='^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$'

log() { printf '%s\n' "$*" >&2; }

die() {
  log "::error::$*"
  exit 1
}

# Prerelease-aware semver compare: returns 0 (true) when $1 >= $2, treating a
# prerelease (X.Y.Z-rc1) as LOWER than its release (X.Y.Z). Load-bearing for
# the "current or ahead" no-op: a pin on an rc of a newer train must never be
# downgraded to the older final.
version_ge() {
  local a="$1" b="$2"
  local acore="${a%%-*}" bcore="${b%%-*}"
  local apre="" bpre=""
  [ "$a" != "$acore" ] && apre="${a#*-}"
  [ "$b" != "$bcore" ] && bpre="${b#*-}"
  local i ai bi
  local -a av bv
  IFS='.' read -ra av <<<"$acore"
  IFS='.' read -ra bv <<<"$bcore"
  for i in 0 1 2; do
    ai="$((10#${av[$i]:-0}))"
    bi="$((10#${bv[$i]:-0}))"
    if [ "$ai" -gt "$bi" ]; then return 0; fi
    if [ "$ai" -lt "$bi" ]; then return 1; fi
  done
  # Equal cores: release > prerelease; prerelease compared lexically.
  if [ -z "$apre" ] && [ -z "$bpre" ]; then return 0; fi
  if [ -z "$apre" ]; then return 0; fi
  if [ -z "$bpre" ]; then return 1; fi
  [ "$apre" = "$bpre" ] && return 0
  [ "$(printf '%s\n%s\n' "$apre" "$bpre" | LC_ALL=C sort | head -n1)" = "$bpre" ]
}

# Strip one leading `v` and require a strict X.Y.Z[-prerelease] shape: the
# value flows into later shell / gh / git commands, so a hostile dispatch input
# must stop here.
require_version() {
  local what="$1" value="${2#v}"
  [[ "$value" =~ $SEMVER_RE ]] || die "Refusing to act on malformed ${what}: '${2}'."
  printf '%s' "$value"
}

major_of() { printf '%s' "$((10#${1%%.*}))"; }

# Newest strict X.Y.Z final among the published (non-draft, non-prerelease)
# releases on stdin whose major is $1, or every major when $1 is empty.
newest_final() {
  local major="$1" tags
  tags="$(jq -r 'flatten | .[]
      | select((.draft | not) and (.prerelease | not))
      | .tag_name | ltrimstr("v")')" || die "Could not read the devkit release list."
  # No final at all is a valid answer (an empty line), not a failure.
  printf '%s\n' "$tags" | { grep -E "$FINAL_RE" || true; } \
    | awk -F. -v m="$major" 'm == "" || $1 + 0 == m + 0' \
    | sort -t. -k1,1n -k2,2n -k3,3n | tail -n1
}

emit_target() {
  local target="$1" crossing="$2" train="${1%%-*}"
  printf '%s\n' "proceed=true" "target=${target}" "train=${train}" \
    "branch-suffix=${train//./-}" "major-crossing=${crossing}"
}

resolve_schedule() {
  local current="$1" releases best newest
  releases="$(cat)"
  best="$(newest_final "$(major_of "$current")" <<<"$releases")"
  newest="$(newest_final "" <<<"$releases")"
  if [ -n "$newest" ] && [ "$(major_of "$newest")" != "$(major_of "$current")" ] \
    && ! version_ge "$current" "$newest"; then
    log "Newer major ${newest} is published; a scheduled run stays within major $(major_of "$current"). Cross it with a workflow_dispatch naming the version explicitly."
  fi
  if [ -z "$best" ] || version_ge "$current" "$best"; then
    log "Current pin ${current} is at or ahead of the newest major-$(major_of "$current") release${best:+ ${best}}; no-op."
    echo "proceed=false"
    return 0
  fi
  emit_target "$best" false
}

resolve_dispatch() {
  local current="$1" target="$2" crossing=false
  if [ "$(major_of "$current")" != "$(major_of "$target")" ]; then
    crossing=true
    log "::notice::Explicit dispatch crosses a devkit major: ${current} -> ${target}."
  fi
  emit_target "$target" "$crossing"
}

main() {
  local mode="${1:-}" current target
  case "$mode" in
    schedule)
      [ "$#" -eq 2 ] || die "usage: $0 schedule <current-pin> < releases.json"
      current="$(require_version "current pin" "$2")"
      resolve_schedule "$current"
      ;;
    dispatch)
      [ "$#" -eq 3 ] || die "usage: $0 dispatch <current-pin> <requested-version>"
      current="$(require_version "current pin" "$2")"
      target="$(require_version "target version" "$3")"
      resolve_dispatch "$current" "$target"
      ;;
    *)
      die "unknown mode '${mode}' (expected schedule or dispatch)"
      ;;
  esac
}

main "$@"
