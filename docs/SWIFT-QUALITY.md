# Swift quality checks

The Swift quality workflow runs independently of the build and XCTest workflow.
All four tools are development-only; the application dependencies, Swift 5
language mode, and macOS 13 deployment target remain unchanged.

| Check | Actionable failures | Advisory findings |
| --- | --- | --- |
| SwiftLint | Duplicate imports, enforced with strict mode | Other default lint rules, reported with lenient mode |
| SwiftFormat | Missing final line break or trailing whitespace | Other formatting differences, reported without rewriting files |
| Periphery | Installation, build, or scan failure | Potentially unused declarations |
| jscpd | Installation or scan failure | Clones of at least 10 lines and 70 tokens |

The initial blocking rule set is deliberately small to avoid an unrelated
style rewrite. Neither lint tool modifies files in CI. Broader style,
dead-code, and clone findings are visible in job logs or annotations; assess
them before deleting declarations or consolidating code, particularly when
SwiftUI, Objective-C callbacks, or test fixtures are involved. Increase the
blocking rule set only after reviewing and resolving existing findings.

All scans target Dimit and DimitTests rather than generated projects,
dependencies, release tooling, or build output. Periphery uses the generated
Dimit scheme so it can inspect compiler index data. The Homebrew formula
installs the open-source Periphery 3.x version without an account or signing
secrets; the installed version is printed in CI. SwiftLint and SwiftFormat
versions are also logged; jscpd is pinned to 5.4.0.

To reproduce the checks, install the three macOS tools with Homebrew, run
`bash scripts/bootstrap.sh`, and run the corresponding commands in
`.github/workflows/swift-quality.yml`. Node.js/npm is needed for jscpd.
