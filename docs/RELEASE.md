# Releasing Dimit

Build locally with Xcode 26 or later and XcodeGen. GitHub Releases may still
host optional DMGs and ZIP archives, but the app does not depend on them.

## Source updates

Install a source build once, then choose **Check for Updates…** in the menu.
Select the trusted local clone. The app fetches the branch's configured remote
and compares its commit to the revision embedded in the installed bundle.
Automatic checks are opt-in and run hourly while the app is running. Every
installation requires confirmation.

Updates refuse dirty, detached, ahead, or diverged checkouts. The updater
builds in a separate Git worktree, fast-forwards the source checkout, then
quits, smoke-tests the staged application, replaces the bundle, and relaunches.
A failed build leaves the installed application untouched. A failed smoke
test or replacement restores or reopens the original. The application folder
must be writable. Source updates use local ad-hoc signing; only use a clone
and remote you trust. Existing Git credentials are used noninteractively.

## Optional distribution archives

Run `scripts/build.sh` and `scripts/build_dmg.sh` for local ad-hoc builds.
For public distribution, configure a Developer ID Application certificate
and notarization credentials locally, set `DIMIT_SIGN_IDENTITY` and
`DIMIT_TEAM_ID`, run `scripts/build.sh`, and then `scripts/notarize.sh`.
Upload the resulting versioned DMG and ZIP to GitHub Releases if desired.
No GitHub Pages, update feed, or additional signing key is required.

Verify the universal architecture, code signature, startup and clean exit,
display restoration, and XCTest suite before distributing any build.
