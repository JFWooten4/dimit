import AppKit
import Combine
import Foundation

/// Checks a user-selected Git checkout, never a release feed.
@MainActor
final class UpdateController {
    private let state: AppState
    private let defaults: UserDefaults
    private var busy = false
    private var timer: Timer?
    private var cancellables = Set<AnyCancellable>()
    private let repositoryKey = "DimitSourceRepository"

    init(appState: AppState, defaults: UserDefaults = .standard) {
        state = appState
        self.defaults = defaults
        appState.$updateChecksEnabled.sink { [weak self] enabled in
            self?.configureTimer(enabled)
        }.store(in: &cancellables)
    }

    var canCheckForUpdates: Bool { !busy }

    private func configureTimer(_ enabled: Bool) {
        timer?.invalidate()
        timer = nil
        guard enabled else { return }
        timer = Timer.scheduledTimer(withTimeInterval: 3600, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.check(manual: false) }
        }
    }

    func checkForUpdates() { check(manual: true) }

    private func repository(manual: Bool) -> String? {
        if let path = defaults.string(forKey: repositoryKey),
           FileManager.default.fileExists(atPath: path + "/scripts/build.sh") {
            return path
        }
        guard manual else { return nil }
        let panel = NSOpenPanel()
        panel.message = "Choose your trusted local Dimit Git checkout. Updates build and run code from its tracked branch."
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        NSApp.activate(ignoringOtherApps: true)
        guard panel.runModal() == .OK, let path = panel.url?.path else { return nil }
        defaults.set(path, forKey: repositoryKey)
        return path
    }

    private func alert(_ title: String, _ detail: String) {
        let dialog = NSAlert()
        dialog.messageText = title
        dialog.informativeText = detail
        NSApp.activate(ignoringOtherApps: true)
        dialog.runModal()
    }

    private func check(manual: Bool) {
        guard !busy, manual || state.updateChecksEnabled,
              let repo = repository(manual: manual) else { return }
        guard let helper = Bundle.main.url(forResource: "source-update", withExtension: "sh") else {
            if manual { alert("Dimit update unavailable", "The bundled source updater is missing. Rebuild Dimit from the checkout.") }
            return
        }
        busy = true
        let installed = Bundle.main.object(forInfoDictionaryKey: "DimitSourceRevision") as? String ?? ""
        let destination = Bundle.main.bundleURL.path
        Task {
            defer { busy = false }
            do {
                let target = try await Self.run(helper, ["check", repo, installed])
                guard !target.isEmpty else {
                    if manual { alert("Dimit is up to date", "The installed source revision matches the tracked branch.") }
                    return
                }
                guard manual || state.updateChecksEnabled else { return }
                let dialog = NSAlert()
                dialog.messageText = "Build and install Dimit update?"
                dialog.informativeText = "Build commit " + String(target.prefix(12)) + " from your trusted checkout? Dimit will restart after the new build is ready."
                dialog.addButton(withTitle: "Update")
                dialog.addButton(withTitle: "Cancel")
                NSApp.activate(ignoringOtherApps: true)
                guard dialog.runModal() == .alertFirstButtonReturn else { return }
                let stage = try await Self.run(helper, ["prepare", repo, target, destination])
                let installer = Process()
                installer.executableURL = URL(fileURLWithPath: "/bin/bash")
                installer.arguments = [stage + "/source-update.sh", "install", stage, destination, String(ProcessInfo.processInfo.processIdentifier)]
                installer.standardInput = FileHandle.nullDevice
                installer.standardOutput = FileHandle.nullDevice
                installer.standardError = FileHandle.nullDevice
                try installer.run()
                NSApp.terminate(nil)
            } catch {
                if manual { alert("Dimit update failed", "Check that the checkout is clean, tracks a remote branch, and has Xcode and XcodeGen installed. The current app has not been replaced.") }
            }
        }
    }

    private nonisolated static func run(_ helper: URL, _ args: [String]) async throws -> String {
        try await withCheckedThrowingContinuation { continuation in
            DispatchQueue.global(qos: .utility).async {
                do {
                    let process = Process()
                    process.executableURL = URL(fileURLWithPath: "/bin/bash")
                    process.arguments = [helper.path] + args
                    let pipe = Pipe()
                    process.standardOutput = pipe
                    process.standardError = FileHandle.nullDevice
                    process.standardInput = FileHandle.nullDevice
                    try process.run()
                    let data = pipe.fileHandleForReading.readDataToEndOfFile()
                    process.waitUntilExit()
                    guard process.terminationStatus == 0 else {
                        throw NSError(domain: "DimitSourceUpdate", code: Int(process.terminationStatus))
                    }
                    continuation.resume(returning: String(decoding: data, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines))
                } catch { continuation.resume(throwing: error) }
            }
        }
    }
}
