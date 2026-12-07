# Security checks

The Security audits workflow runs three independent, blocking checks on pushes
to main and pull requests targeting main, by manual or repository dispatch,
and every Monday at 05:23 UTC on the default branch. The checks require no signing credentials, app entitlements, or
paid security-scanning service.

- **Secrets:** Gitleaks scans Git history reachable from the checked-out
  commit with finding values redacted. Do not upload unredacted reports or
  paste findings into a PR. If a genuine credential is found, revoke or
  rotate it immediately; coordinate any history cleanup separately.
- **Dependencies:** XcodeGen and Xcode resolve the actual Swift package graph
  from `project.yml`. OSV-Scanner checks the generated `Package.resolved`,
  including transitive pins, against known advisories. A missing or empty
  lockfile fails the job. Advisory coverage is limited to published data;
  no findings does not prove the packages are secure.
- **Swift:** Semgrep runs repository-owned rules against app and utility Swift
  sources. Positive and negative fixtures verify the rules before scanning.
  The initial rules cover obsolete digests, literal HTTP URLs, and explicit
  legacy TLS minimums; they are not a comprehensive security review.
  Rules and fixtures are in `.github/security/`.

Review failed checks in Actions. Investigate findings before suppressing them;
document any justified exception narrowly, with a rationale and review date.
The scanner tools are CI-only and do not change the app's network policy or
runtime dependencies. The jobs use read-only repository permissions.
