# Dependency maintenance

Dependabot checks GitHub Actions at the repository root and Swift packages in
this directory weekly. XcodeGen's `project.yml` remains the app's source of
truth; its generated Xcode project is intentionally not tracked. Dependabot
cannot read XcodeGen YAML directly, so `Package.swift` mirrors the existing
exact package requirements without introducing another app target.

For a Swift dependency update, review the upstream changes and update the
matching `exactVersion` in `project.yml` in the same pull request. The
Dependencies workflow rejects drift between these two manifests. Do not
merge a Dependabot Swift update until the app tests pass with the new pin.

On macOS with Xcode and XcodeGen, the workflow independently resolves the
Swift manifest and generated app project without shared dependency caches,
checks the requested exact versions and compares all resolved source
revisions, then replays both resolutions using the generated lockfiles.
The generated lockfiles remain ignored, so this verifies reproducibility
within a CI run rather than guaranteeing identical revisions across time
if an upstream tag is moved.
