# CI and local checks

The [Actions dashboard](https://github.com/JFWooten4/dimit/actions) lists
independent workflows; a green badge for one workflow does not imply that
all checks passed. README badges show main-branch push status.

## Consolidated report

Open the [CI report workflow](https://github.com/JFWooten4/dimit/actions/workflows/ci-report.yml)
and select a run, then open its job summary. It lists the latest observed
run of every workflow for one commit and trigger event, including pending,
failed, cancelled, skipped, and not observed results. Run links lead to
individual jobs, logs, coverage, and downloadable artifacts. A JSON copy is
available as the temporary report artifact.

Reports run on main pushes and pull requests, and refresh when the XCTest
workflow completes. To refresh after other workflows finish, manually run
the report with the full subject commit SHA and the original trigger event.
A missing run is not a pass; branch and event filters may explain its absence.
The report's own badge indicates collection success, not aggregate check
success. It never changes the result of an existing check or posts PR
comments. For a fork PR, the completion-triggered report uses trusted
default-branch code and does not download or execute PR artifacts.

With GitHub CLI authenticated for read access, reproduce a snapshot locally:

    python3 scripts/ci-report.py --self-test
    python3 scripts/ci-report.py --commit "$(git rev-parse HEAD)" --event push

Use `--event pull_request` for a PR head commit. The report queries Actions
metadata, not application data. Do not share authentication credentials.

## Portable checks

Run from a clean repository root with Python 3, Ruby with Psych and JSON,
Node.js, Go, Bash, ShellCheck, and Git installed. Use a Python virtual
environment for the documentation and workflow-security tools.

    python3 -m pip install codespell==2.4.1 markdown-it-py==3.0.0 PyYAML==6.0.2
    python3 scripts/repository-hygiene.py --self-test
    python3 scripts/repository-hygiene.py
    python3 scripts/test-validate-resources.py
    python3 scripts/validate-resources.py
    node scripts/validate-localization.mjs --self-test
    node scripts/validate-localization.mjs
    python3 scripts/validate-localized-plists.py --self-test
    python3 scripts/validate-localized-plists.py
    python3 scripts/test-validate-website.py
    python3 scripts/validate-website.py
    python3 tests/test-shell-scripts.py -v
    python3 scripts/test-workflow-security.py
    python3 scripts/workflow-security.py
    python3 scripts/test-check-project.py -v
    python3 scripts/dependency-inventory.py --self-test

See the [documentation checks](DOCUMENTATION.md) and
[dependency inventory](DEPENDENCY-INVENTORY.md) for their full commands.

Install actionlint and run the same workflow syntax check as CI:

    go install github.com/rhysd/actionlint/cmd/actionlint@v1.7.7
    "$(go env GOPATH)/bin/actionlint" -color -shellcheck= -pyflakes=

For shell syntax and lint, use the tracked script list and the same two
narrow exceptions as [Shell scripts](../.github/workflows/shell-scripts.yml):

    while IFS= read -r -d '' script; do
      bash -n "$script" || exit 1
      case "$script" in
        scripts/lib.sh) shellcheck -x -P . --exclude=SC2034 "$script" || exit 1 ;;
        scripts/make_appcast.sh) shellcheck -x -P . --exclude=SC2012 "$script" || exit 1 ;;
        *) shellcheck -x -P . "$script" || exit 1 ;;
      esac
    done < <(git ls-files -z -- '*.sh')

## Native macOS checks

Install Xcode 26 or newer, select the matching CI version where available,
and run the following commands. The compilation matrix covers multiple
Xcode versions and native arm64 and x86_64 runners; a single Mac does not
reproduce every matrix entry. Use separate derived data directories for
instrumented builds. Run the project generation check in a clean checkout
before generating the project.

    bash scripts/check-project.sh
    bash scripts/bootstrap.sh
    xcodebuild -resolvePackageDependencies -project Dimit.xcodeproj -scheme Dimit
    xcodebuild test -project Dimit.xcodeproj -scheme Dimit -configuration Debug \
      -destination 'platform=macOS' -parallel-testing-enabled NO \
      -enableCodeCoverage YES -resultBundlePath build/local-tests.xcresult
    xcrun xccov view --report build/local-tests.xcresult

Create the build directory first if needed, and use a fresh result bundle
path for each run. CI distributes XCTest classes across independent jobs
and merges their result bundles for combined coverage. To reproduce one
class, add `-only-testing:DimitTests/ClassName` to the test command.

    xcodebuild build -project Dimit.xcodeproj -scheme Dimit \
      -configuration Debug -destination 'platform=macOS'
    xcodebuild build -project Dimit.xcodeproj -scheme Dimit \
      -configuration Release -destination 'platform=macOS' \
      -derivedDataPath build/local-resources
    plutil -lint Dimit.xcodeproj/project.pbxproj
    python3 scripts/validate-resources.py --bundle \
      build/local-resources/Build/Products/Release/Dimit.app

For instrumented tests, use the same flags as the separate sanitizer jobs:

    xcodebuild test -project Dimit.xcodeproj -scheme Dimit -configuration Debug \
      -destination 'platform=macOS' -parallel-testing-enabled NO \
      -derivedDataPath build/local-address -enableAddressSanitizer YES \
      -enableThreadSanitizer NO ENABLE_HARDENED_RUNTIME=NO
    xcodebuild test -project Dimit.xcodeproj -scheme Dimit -configuration Debug \
      -destination 'platform=macOS' -parallel-testing-enabled NO \
      -derivedDataPath build/local-thread -enableAddressSanitizer NO \
      -enableThreadSanitizer YES ENABLE_HARDENED_RUNTIME=NO

For static analysis and stricter concurrency diagnostics:

    xcodebuild build-for-testing -project Dimit.xcodeproj -scheme Dimit \
      -configuration Debug -destination 'platform=macOS' \
      SWIFT_STRICT_CONCURRENCY=complete SWIFT_TREAT_WARNINGS_AS_ERRORS=NO
    xcodebuild analyze -project Dimit.xcodeproj -scheme Dimit \
      -configuration Debug -destination 'platform=macOS'

For native smoke testing and packaging, quit running Dimit instances and
use a disposable graphical login session. Do not sign, notarize, or publish
anything as part of local validation:

    DIMIT_SIGN_IDENTITY='' DIMIT_TEAM_ID='' bash scripts/build.sh
    DIMIT_SIGN_IDENTITY='' DIMIT_TEAM_ID='' bash scripts/build_dmg.sh

The [smoke workflow](../.github/workflows/smoke.yml) also exercises launch,
normal quit, and termination; its helper reports unavailable graphical
sessions explicitly. The [packaging workflow](../.github/workflows/release-packaging.yml)
verifies both architectures, signatures, archives, and the mounted disk
image. See [hardware QA](QA.md) for physical display checks that automation
cannot establish. Review the workflow definitions for exact toolchain
versions, runner-specific settings, artifact names, and newly added checks.
