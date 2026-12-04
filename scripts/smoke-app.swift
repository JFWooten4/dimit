// Run only in a disposable macOS login session. Dimit v2 restores display
// colours on launch and quit, and shares the gamma tables with Dimit.
import AppKit
import CoreGraphics
import Darwin
import Foundation

struct SmokeFailure: Error, CustomStringConvertible {
    let description: String
    init(_ description: String) { self.description = description }
}

func until(_ seconds: TimeInterval, _ condition: () -> Bool) -> Bool {
    let deadline = ProcessInfo.processInfo.systemUptime + seconds
    repeat {
        if condition() { return true }
        RunLoop.main.run(until: Date(timeIntervalSinceNow: 0.1))
    } while ProcessInfo.processInfo.systemUptime < deadline
    return condition()
}

func requireCleanExit(_ child: Process, phase: String) throws {
    child.waitUntilExit()
    guard child.terminationReason == .exit, child.terminationStatus == 0 else {
        throw SmokeFailure("\(phase): unexpected termination (\(child.terminationReason), status \(child.terminationStatus))")
    }
}

func exercise(_ executable: URL, _ output: URL, signal: Bool) throws {
    let phase = signal ? "SIGTERM" : "AppKit quit"
    let child = Process()
    child.executableURL = executable
    guard FileManager.default.createFile(atPath: output.path, contents: nil) else {
        throw SmokeFailure("Cannot create \(output.path)")
    }
    let handle = try FileHandle(forWritingTo: output)
    defer { try? handle.close() }
    child.standardOutput = handle
    child.standardError = handle
    try child.run()
    defer {
        if child.isRunning {
            // Signal only the child we launched.
            kill(child.processIdentifier, SIGKILL)
            child.waitUntilExit()
        }
    }

    // Mere PID survival is not readiness: wait for AppKit to finish launch.
    let ready = until(30) {
        !child.isRunning || NSRunningApplication(processIdentifier: child.processIdentifier)?.isFinishedLaunching == true
    }
    guard child.isRunning else {
        try requireCleanExit(child, phase: "\(phase) startup")
        throw SmokeFailure("\(phase): exited before finishing launch")
    }
    guard ready else { throw SmokeFailure("\(phase): AppKit launch timed out") }
    print("\(phase): AppKit finished launching (PID \(child.processIdentifier))")

    // Fail even if the process exits with status zero during the dwell period.
    if until(5, { !child.isRunning }) {
        try requireCleanExit(child, phase: "\(phase) dwell")
        throw SmokeFailure("\(phase): exited before termination was requested")
    }

    if signal {
        child.terminate() // Existing SIGTERM restore-and-exit handler.
    } else {
        guard let app = NSRunningApplication(processIdentifier: child.processIdentifier), app.terminate() else {
            throw SmokeFailure("AppKit quit request was rejected")
        }
    }
    guard until(15, { !child.isRunning }) else {
        throw SmokeFailure("\(phase): did not terminate within 15 seconds")
    }
    try requireCleanExit(child, phase: phase)
    print("\(phase): clean exit (status 0)")
}

// Check the exit-status oracle without deliberately crashing the real app.
func checkOracle() throws {
    for command in ["exit 0", "exit 7", "kill -TERM $$"] {
        let child = Process()
        child.executableURL = URL(fileURLWithPath: "/bin/sh")
        child.arguments = ["-c", command]
        try child.run()
        let passed: Bool
        do {
            try requireCleanExit(child, phase: "oracle")
            passed = true
        } catch {
            passed = false
        }
        guard passed == (command == "exit 0") else {
            throw SmokeFailure("Exit-status oracle misclassified: \(command)")
        }
    }
    print("Exit-status oracle: clean, nonzero, and signal exits classified correctly")
}

do {
    guard CommandLine.arguments.count == 3 else {
        throw SmokeFailure("Usage: smoke-app <DimitV2.app> <diagnostic-directory>")
    }
    try checkOracle()
    guard CGSessionCopyCurrentDictionary() != nil else {
        print("SKIP: no macOS graphical login session; AppKit smoke test unsupported")
        exit(77)
    }
    let displayAppIDs = ["app.dimit.v2.mac", "app.dimit.mac"]
    guard displayAppIDs.allSatisfy({ NSRunningApplication.runningApplications(withBundleIdentifier: $0).isEmpty }) else {
        throw SmokeFailure("An existing Dimit v2 or the original Dimit instance is running; refusing to interfere")
    }
    let app = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
    let diagnostics = URL(fileURLWithPath: CommandLine.arguments[2], isDirectory: true)
    let executable = app.appendingPathComponent("Contents/MacOS/DimitV2")
    try FileManager.default.createDirectory(at: diagnostics, withIntermediateDirectories: true)
    try exercise(executable, diagnostics.appendingPathComponent("appkit-quit.log"), signal: false)
    try exercise(executable, diagnostics.appendingPathComponent("sigterm.log"), signal: true)
} catch {
    fputs("ERROR: \(error)\n", stderr)
    exit(1)
}
