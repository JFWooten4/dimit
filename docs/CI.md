# Automated CI and manual hardware verification

CI checks software behavior and build artifacts. A successful run is not a
certification of display hardware support, physical light output, flicker
elimination, or compatibility with every supported macOS version. Consult
the [QA matrix](QA.md) for dated evidence and the
[tester checklist](TESTING_CHECKLIST.md) for live test steps.

## Automated coverage

The workflow definitions are the source of truth for current runner
availability, triggers, configurations, and checks. The following describes
their scope, not a claim that every workflow has passed on a particular build.

| Workflow | Evidence produced |
|---|---|
| [XCTest](../.github/workflows/ci.yml) | Independent State, Schedule, Solar, Display, PWM, Rendering, and Utilities test groups; test-group inventory validation; individual and combined coverage reports and result bundles. |
| [Compilation](../.github/workflows/compilation.yml) | Debug and Release compilation for arm64 and x86_64 on the configured Xcode and macOS runners; executable architecture and deployment target checks. Compilation alone does not prove runtime compatibility on older systems. |
| [Swift analysis](../.github/workflows/swift-analysis.yml) | Compiler concurrency diagnostics and Xcode static analyzer diagnostics. |
| [Address Sanitizer](../.github/workflows/address-sanitizer.yml) and [Thread Sanitizer](../.github/workflows/thread-sanitizer.yml) | Independent instrumented XCTest runs for memory and threading defects on exercised paths. Absence of a report is not proof that all races or memory errors are absent. |
| [Application smoke tests](../.github/workflows/smoke.yml) | AppKit launch readiness, process survival, and clean termination via AppKit and SIGTERM in a disposable graphical session; diagnostic logs. A missing graphical session limits this evidence. |
| [Release packaging](../.github/workflows/release-packaging.yml) | Ad-hoc Release build, signature and architecture checks, ZIP and DMG contents, and installer artwork and layout files. This is not Developer ID notarization or end-user Gatekeeper verification. |
| [Shell scripts](../.github/workflows/shell-scripts.yml) | Bash syntax, ShellCheck, and fixture-based bootstrap, build, packaging, signing guard, and appcast regression tests without real signing or uploads. |
| [Project generation](../.github/workflows/project-reproducibility.yml), [resources](../.github/workflows/resources.yml), and [localization](../.github/workflows/localization.yml) | Project generation checks, configuration and bundle validation, asset compilation, and string and localized resource integrity. |
| [Documentation](../.github/workflows/documentation.yml), [website](../.github/workflows/website.yml), [repository hygiene](../.github/workflows/repository-hygiene.yml), and [workflow security](../.github/workflows/workflow-security.yml) | Static content, structure, links, appcast, repository hygiene, and workflow policy checks. None exercises a physical display or proves a release was published. |
| [License compliance](../.github/workflows/license-compliance.yml) | Verifies preserved license texts, third-party notices, and resolved Swift dependency license compatibility. Release packaging checks the bundled notices. These checks are not a legal compliance determination. |

Inspect the Actions run for the exact commit, including failed, cancelled,
skipped, and queued jobs. Use the XCTest result bundles and coverage reports
to identify exercised code, not as evidence of hardware behavior. An
unavailable runner or skipped hardware-related check is not a passing result.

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
    python3 scripts/check-licenses.py
    python3 scripts/test-license-compliance.py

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
    mkdir -p build
    bash scripts/bootstrap.sh
    xcodebuild -resolvePackageDependencies -project Dimit.xcodeproj -scheme Dimit
    xcodebuild test -project Dimit.xcodeproj -scheme Dimit -configuration Debug \
      -destination 'platform=macOS' -parallel-testing-enabled NO \
      -enableCodeCoverage YES -resultBundlePath build/local-tests.xcresult
    xcrun xccov view --report build/local-tests.xcresult

Use a fresh result bundle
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

## Execution policy

Automatic CI runs on pull requests targeting main and pushes to main. Open a
draft pull request for checks before review; use manual dispatch for a
standalone branch. This avoids duplicate feature-branch push and pull-request
runs. Scheduled and repository dispatch events remain where already supported.
Concurrency groups use the workflow file name, event, and ref, so unrelated
workflows cannot cancel one another even when they share a display name.

Compilation, instrumented tests, coverage shards, packaging, and lifecycle
checks retain their distinct coverage. The workflow security job enforces
the trigger and concurrency policy. Queued or cancelled native jobs are not
passing results.

## Hardware verification matrix

| Area | Automated evidence | Manual evidence still needed |
|---|---|---|
| Gamma and warmth | Gamma math, clamping, interpolation, render commands, mock application and restoration, and retry behavior. | On each target panel, visibly verify neutral white, warmth changes, pure red at 0K, and restoration on OFF. Record auto-brightness ON and OFF, especially on macOS 26 and newer. |
| DDC/CI | Protocol checksum vectors, reply validation, default-disabled and built-in display guards, and unsupported paths. | Test actual brightness reads and writes on supported external monitors with DDC enabled; verify the correct panel changes, the previous value restores, and unsupported or ambiguous configurations remain untouched. Record monitor, connection, and adapter. |
| PWM-Safe and brightness | Fake backend pin, retry, drift, callback, rate limit, restoration, and unsupported behavior. | Verify hardware brightness reaches and holds maximum, keyboard brightness changes are corrected, and disable and quit restore the original setting. Test different built-in and external panels and auto-brightness conditions. |
| Display topology | Mock display removal, UUID changes, reconfiguration, and independent per-display application and restoration. | Connect and disconnect USB-C and HDMI displays while ON; test multiple displays, clamshell, mirroring, resolution changes, and reconnection. Verify the correct screens change and restore without crashes. |
| Sleep and wake | Simulated wake and reconfiguration events, reapplication and overlay recreation. | Perform real sleep, lid close, wake, and display sleep on physical Macs with the filter and PWM-Safe active. Verify tint, brightness, overlays, and recovery after wake. |
| Quit and crash recovery | Mock restore paths and real process lifecycle checks on a hosted macOS session. | Verify actual panel colors and hardware brightness on OFF, menu quit, SIGTERM, force quit, and relaunch. A clean process exit does not establish restoration of a physical panel. |
| Extreme dim and capture | Render math, dim floor, and off-screen layout checks. | At brightness below 30%, check physical dimming, overlay coverage across displays and Spaces, fullscreen and HDR content, and unaffected screenshots, recordings, and screen sharing. |
| UI and OS integration | Off-screen layout and contrast tests, state persistence, schedule logic, and update-controller tests. | Check the live menu bar and popover, keyboard navigation, VoiceOver in all three languages, global hotkeys, permissions, logout/login and reboot, and real scheduled transitions. Verify translations with fluent speakers. |
| Performance and compatibility | Automated tests and build configurations exercise selected workloads and toolchains. | Measure idle CPU over five minutes, popover opening, and slider-to-screen latency on target systems. Exercise actual installations on the supported macOS releases and Intel and Apple Silicon hardware. |

Gamma API success and read-back describe the stored lookup table, not the
light emitted by the display. The operating system may accept the table while
the panel ignores it. Screenshots and recordings capture the image before the
gamma lookup table, so they cannot establish that the physical tint changed.
Observe the panel directly; use an external camera or suitable measurement
instrument if needed. Screen capture tests answer a separate question: whether
other viewers receive the unmodified image.

Similarly, a reported brightness value of 100% or a successful simulated pin
does not prove the panel stops using PWM. If making a physical flicker claim,
measure the panel's light output with an appropriate optical sensor and record
the method and conditions. Without that evidence, report the brightness pin
only, not verified absence of flicker.

## Recording manual results

- Run the relevant steps in the [tester checklist](TESTING_CHECKLIST.md) and
  the acceptance criteria in [CLAUDE.md](../CLAUDE.md). On a physical Mac,
  run the gamma spike before trusting changes to the display path.
- Record the date, commit or build, Mac model and architecture, macOS version,
  display models and connection types, and relevant brightness or display
  settings. Record expected and observed results and how each was measured.
- Add the results to the [QA matrix](QA.md) as dated rows. Label observations
  as pass, fail, partial, pending, or not applicable, and explain limitations.
  Preserve older evidence; never promote a historical or simulated result
  to a new physical-hardware pass.
- If hardware is unavailable, leave the corresponding check pending. Do not
  include serial numbers, private location information, or other sensitive
  details in diagnostics.

The existing release acceptance criteria still apply. CI supplements manual
QA; it does not replace it.
