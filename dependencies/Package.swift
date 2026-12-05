// swift-tools-version: 5.10
import PackageDescription

// Dependabot-readable mirror of the exact requirements in project.yml.
// The generated Xcode project remains the application build.
let package = Package(
  name: "DimitDependencies",
  platforms: [.macOS(.v13)],
  dependencies: [
    .package(url: "https://github.com/sindresorhus/KeyboardShortcuts", exact: "1.9.4"),
    .package(url: "https://github.com/sparkle-project/Sparkle", exact: "2.9.6"),
  ]
)
