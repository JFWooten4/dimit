#!/bin/bash
# This helper is bundled in the running app; execute new source only after consent.
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export GIT_TERMINAL_PROMPT=0
export GIT_SSH_COMMAND="${GIT_SSH_COMMAND:-ssh -o BatchMode=yes}"
fail() { echo "$*" >&2; exit 1; }
clean_checkout() {
    cd "$1"
    [ "$(git rev-parse --show-toplevel)" = "$(pwd -P)" ] || fail "Select the checkout root"
    [ -f scripts/build.sh ] || fail "Not a Dimit checkout"
    [ -z "$(git status --porcelain --untracked-files=normal)" ] || fail "Checkout has local changes"
    git symbolic-ref --quiet HEAD >/dev/null || fail "Detached checkout"
}
mode=$1
shift
case "$mode" in
    check)
        clean_checkout "$1"
        git fetch --quiet >&2
        target=$(git rev-parse '@{upstream}')
        git merge-base --is-ancestor HEAD "$target" || fail "Local branch is ahead or diverged"
        if [ "$target" != "$2" ]; then printf '%s\n' "$target"; fi
        ;;
    prepare)
        repo=$1
        target=$2
        destination=$3
        clean_checkout "$repo"
        [[ "$target" =~ ^[0-9a-f]{40}$ ]] || fail "Invalid revision"
        [ "$(git rev-parse '@{upstream}')" = "$target" ] || fail "Remote changed; check again"
        git merge-base --is-ancestor HEAD "$target" || fail "Local branch diverged"
        [[ "$destination" = /*/Dimit.app && -d "$destination" && ! -L "$destination" ]] || fail "Invalid destination"
        parent=$(dirname "$destination")
        [ -w "$parent" ] || fail "Application folder is not writable"
        stage=$(mktemp -d "$parent/.dimit-update.XXXXXX")
        work="$stage/source"
        success=0
        cleanup() {
            git -C "$repo" worktree remove --force "$work" >/dev/null 2>&1 || true
            if [ "$success" = 0 ]; then rm -rf "$stage"; fi
        }
        trap cleanup EXIT
        branch=$(git symbolic-ref HEAD)
        git worktree add --detach "$work" "$target" >&2
        # The existing app is still running. The installer smoke-tests after quit.
        (cd "$work"; DIMIT_STAGE_UPDATE=1 DIMIT_SIGN_IDENTITY='' DIMIT_TEAM_ID='' bash scripts/build.sh) >&2
        /usr/bin/codesign --verify --deep --strict "$work/build/release/Dimit.app"
        [ "$(/usr/libexec/PlistBuddy -c "Print :DimitSourceRevision" "$work/build/release/Dimit.app/Contents/Info.plist")" = "$target" ] || fail "Built app revision mismatch"
        /usr/bin/ditto "$work/build/release/Dimit.app" "$stage/Dimit.app"
        cp "$0" "$stage/source-update.sh"
        clean_checkout "$repo"
        [ "$(git symbolic-ref HEAD)" = "$branch" ] || fail "Branch changed during build"
        [ "$(git rev-parse '@{upstream}')" = "$target" ] || fail "Remote changed during build"
        git merge-base --is-ancestor HEAD "$target" || fail "Branch diverged during build"
        git merge --ff-only "$target" >&2
        success=1
        printf '%s\n' "$stage"
        ;;
    install)
        stage=$1
        destination=$2
        pid=$3
        [[ "$stage" = "$(dirname "$destination")"/.dimit-update.* && -d "$stage/Dimit.app" ]] || fail "Invalid staging folder"
        [[ "$pid" =~ ^[0-9]+$ ]] || fail "Invalid process ID"
        for ((i=0; i<60; i++)); do
            if ! kill -0 "$pid" 2>/dev/null; then break; fi
            sleep 1
        done
        if kill -0 "$pid" 2>/dev/null; then rm -rf "$stage"; exit 1; fi
        # Never launch two copies that could fight over display settings.
        if pgrep -x Dimit >/dev/null; then rm -rf "$stage"; exit 1; fi
        # Smoke test the staged app before moving the original.
        "$stage/Dimit.app/Contents/MacOS/Dimit" >/dev/null 2>&1 &
        probe=$!
        sleep 3
        if ! kill -0 "$probe" 2>/dev/null; then
            rm -rf "$stage"; /usr/bin/open "$destination"; exit 1
        fi
        kill -TERM "$probe" 2>/dev/null || true
        for ((i=0; i<10; i++)); do
            if ! kill -0 "$probe" 2>/dev/null; then break; fi
            sleep 1
        done
        if kill -0 "$probe" 2>/dev/null; then
            kill -KILL "$probe" 2>/dev/null || true
            rm -rf "$stage"; /usr/bin/open "$destination"; exit 1
        fi
        if ! mv "$destination" "$stage/previous.app"; then
            /usr/bin/open "$destination"; exit 1
        fi
        if mv "$stage/Dimit.app" "$destination" && /usr/bin/open "$destination"; then
            rm -rf "$stage"
        else
            if [ -e "$destination" ]; then mv "$destination" "$stage/failed.app"; fi
            mv "$stage/previous.app" "$destination"
            /usr/bin/open "$destination"
            rm -rf "$stage"
            exit 1
        fi
        ;;
    *) fail "Unknown update operation" ;;
esac
