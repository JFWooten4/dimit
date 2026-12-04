#!/bin/bash
# Run only in a fresh checkout; never delete or overwrite a developer's project.
set -euo pipefail
cd "$(dirname "$0")/.."

project=Dimit.xcodeproj
plist=Dimit/Info.plist

fail() {
    echo "Project reproducibility: $*" >&2
    exit 1
}

assert_clean() {
    local status
    status=$(git status --porcelain=v1 --untracked-files=all)
    if [[ -n "$status" ]]; then
        printf '%s\n' "$status" >&2
        fail "unexpected repository changes ($1)"
    fi
}

assert_clean "before generation"
[[ ! -e "$project" && ! -L "$project" ]] || fail "use a fresh checkout without $project"
[[ -z "$(git ls-files -- "$project")" ]] || fail "generated project must not be tracked"
git check-ignore -q -- "$project/" || fail "generated project must be ignored"

scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
git show "HEAD:$plist" > "$scratch/Info.plist"

check_generation() {
    bash scripts/bootstrap.sh
    [[ -s "$project/project.pbxproj" ]] || fail "missing generated project"
    [[ -s "$project/xcshareddata/xcschemes/Dimit.xcscheme" ]] || fail "missing shared Dimit scheme"
    cmp -s "$scratch/Info.plist" "$plist" || fail "handwritten Info.plist changed ($1)"
    assert_clean "$1"
}

check_generation "first generation"
mv "$project" "$scratch/first.xcodeproj"
check_generation "second generation"
diff -r "$scratch/first.xcodeproj" "$project" || fail "generated projects differ"
echo "Project reproducibility passed: two identical generations, unchanged Info.plist, clean Git status."
