# Dependency inventory

The dependency inventory workflow generates a CycloneDX 1.5 software bill of
materials (SBOM) and machine-readable dependency reports. Download the
`dimit-dependencies-declared-*` artifact from a pull request or main-branch
workflow run. Main-branch pushes and manual runs also produce a
`dimit-dependencies-resolved-*` artifact after Xcode resolves Swift packages.

Each artifact contains:

- `dimit.cdx.json`: application and Swift package components, direct
  dependency references, and the source commit.
- `dependencies.json`: package versions, resolved revisions when available,
  direct or transitive classification, and workflow action references.
- `swift-packages.csv`: a tabular inventory of the Swift packages.

The declared inventory uses the exact versions in `project.yml`; resolved
mode also reads the generated SwiftPM lock file and rejects missing or
mismatched direct pins. Neither report claims to be a complete binary SBOM:
system frameworks, runner tools, workflow action internals, and the
package-to-package dependency graph are not inspected.

To generate the declared reports locally, run from the repository root
with Python 3.10 or newer and Ruby with Psych and JSON available:

    python3 scripts/dependency-inventory.py --self-test
    python3 scripts/dependency-inventory.py --output build/dependencies

For resolved reports, generate the Xcode project and resolve its packages,
then pass the resulting `Package.resolved` using `--resolved`.

The workflow uploads reports as temporary Actions artifacts only, with
read-only repository permissions. It does not sign, notarize, or publish
a release.
