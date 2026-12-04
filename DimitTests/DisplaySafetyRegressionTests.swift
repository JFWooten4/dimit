import Combine
import XCTest
@testable import Dimit

/// Fixed regression vectors, including non-linear and asymmetric baselines.
/// No real display, gamma table, or hardware brightness API is involved.
final class DisplayMathRegressionTests: XCTestCase {
    func test_asymmetricCalibrationRetainsChannelAndSampleOrder() {
        let baseline = GammaMath.Table(
            red: [0, 0.25, 0.75, 1],
            green: [0.125, 0.5, 0.625, 0.875],
            blue: [0, 0.125, 0.5, 0.75]
        )
        let result = GammaMath.apply(baseline: baseline, multiplier: .init(r: 1, g: 0.5, b: 0.25), dim: 0.5)
        XCTAssertEqual(result.red, [0, 0.125, 0.375, 0.5])
        XCTAssertEqual(result.green, [0.03125, 0.125, 0.15625, 0.21875])
        XCTAssertEqual(result.blue, [0, 0.015625, 0.0625, 0.09375])
        XCTAssertEqual(
            GammaMath.apply(baseline: baseline, multiplier: .init(r: 1, g: 1, b: 1), dim: 1),
            baseline,
            "A new render must be computed from the unchanged calibration"
        )
    }

    func test_gammaClampsActualUnderflowAndOverflow() {
        let baseline = GammaMath.Table(red: [-0.25, 0.5, 1.25], green: [-1, 0.25, 2], blue: [-0.5, 0.75, 3])
        let result = GammaMath.apply(baseline: baseline, multiplier: .init(r: 1, g: 1, b: 1), dim: 1)
        XCTAssertEqual(result.red, [0, 0.5, 1])
        XCTAssertEqual(result.green, [0, 0.25, 1])
        XCTAssertEqual(result.blue, [0, 0.75, 1])
    }

    func test_gammaHandlesEmptyAndSingleSampleTables() {
        let empty = GammaMath.Table(red: [], green: [], blue: [])
        XCTAssertEqual(GammaMath.apply(baseline: empty, multiplier: .init(r: 1, g: 0.5, b: 0), dim: 0.5), empty)
        let single = GammaMath.Table(red: [0.5], green: [0.75], blue: [1])
        let result = GammaMath.apply(baseline: single, multiplier: .init(r: 1, g: 0.5, b: 0), dim: 0.5)
        XCTAssertEqual(result, .init(red: [0.25], green: [0.1875], blue: [0]))
    }

    func test_warmthInterpolationAtInteriorPoints() {
        // Midpoints of the documented calibrated segments, including sub-1000 K.
        let samples: [(Double, Double, Double)] = [
            (500, 0.225, 0.04),
            (1450, 0.5175, 0.165),
            (2300, 0.6675, 0.375),
            (3350, 0.8, 0.6),
            (5250, 0.925, 0.85)
        ]
        for (kelvin, green, blue) in samples {
            let rgb = WarmthCurve.rgb(kelvin: kelvin)
            XCTAssertEqual(rgb.r, 1)
            XCTAssertEqual(rgb.g, green, accuracy: 1e-9)
            XCTAssertEqual(rgb.b, blue, accuracy: 1e-9)
        }
    }

    func test_allFiftyKelvinStepsRemainFiniteAndBounded() {
        for kelvin in stride(from: 0.0, through: 6500.0, by: 50) {
            let rgb = WarmthCurve.rgb(kelvin: kelvin)
            for channel in [rgb.r, rgb.g, rgb.b] {
                XCTAssertTrue(channel.isFinite)
                XCTAssertTrue((0...1).contains(channel))
            }
        }
    }

    func test_renderPreservesDisplayOrderAndSeparatesSoftwareFromHardwareBrightness() throws {
        let displays = [
            DisplayInfo(id: 81, uuid: "external", name: "External"),
            DisplayInfo(id: 19, uuid: "internal", name: "Internal", isBuiltin: true, isAppleDisplay: true)
        ]
        // Exercise both sides of the gamma floor, the exact boundary, and endpoints.
        for (brightness, dim, alpha) in [(0.0, 0.3, 1.0), (0.15, 0.3, 0.5), (0.3, 0.3, 0.0), (0.31, 0.31, 0.0), (1.0, 1.0, 0.0)] {
            for pwm in [false, true] {
                let state = RenderState(isOn: true, warmthK: 0, brightness: brightness, pwmSafe: pwm)
                let commands = Renderer.render(state, displays: displays)
                XCTAssertEqual(commands.map(\.displayID), [81, 19])
                for command in commands {
                    let gamma = try XCTUnwrap(command.gamma)
                    XCTAssertEqual(gamma.dim, dim, accuracy: 1e-9)
                    XCTAssertEqual(gamma.multiplier, .init(r: 1, g: 0, b: 0))
                    XCTAssertEqual(command.overlayAlpha, alpha, accuracy: 1e-9)
                    XCTAssertEqual(command.hardwareBrightness, pwm ? 1.0 : nil)
                }
                XCTAssertEqual(Renderer.render(state, displays: []), [])
            }
        }
    }
}

@MainActor
final class DisplaySafetyRegressionTests: XCTestCase {
    private final class Displays: DisplayProviding {
        @Published var displays: [DisplayInfo]
        var displayUpdates: AnyPublisher<[DisplayInfo], Never> { $displays.eraseToAnyPublisher() }

        init(_ displays: [DisplayInfo]) { self.displays = displays }
    }

    private final class Gamma: GammaApplying {
        var events: [String] = []
        var retainedUUIDs: Set<String> = []
        var failingUUIDs: Set<String> = []
        var onApply: ((String) -> Void)?

        func apply(_ command: DisplayCommand, uuid: String) -> Bool {
            events.append("apply:" + uuid)
            onApply?(uuid)
            return !failingUUIDs.contains(uuid)
        }

        func restoreAll() { events.append("restore") }
        func evictBaselines(keepingOnly currentUUIDs: Set<String>) { retainedUUIDs = currentUUIDs }
    }

    private final class Overlay: OverlayDimming {
        var commands: [DisplayCommand] = []
        var removals = 0
        var recreations = 0
        var onSync: (() -> Void)?

        func sync(commands: [DisplayCommand], displays: [DisplayInfo]) {
            self.commands = commands
            onSync?()
        }

        func handleDisplaysChanged() { recreations += 1 }
        func removeAll() { removals += 1 }
    }

    private final class Backend: BrightnessBackend {
        let name: String
        var controllable: Set<String>
        var values: [String: Float]
        var writes: [String: [Float]] = [:]
        var failRestores = false

        init(_ name: String, values: [String: Float]) {
            self.name = name
            self.values = values
            self.controllable = Set(values.keys)
        }

        func canControl(_ display: DisplayInfo) -> Bool { controllable.contains(display.uuid) }
        func get(_ display: DisplayInfo) -> Float? { values[display.uuid] }
        func set(_ display: DisplayInfo, _ value: Float) -> BrightnessResult {
            writes[display.uuid, default: []].append(value)
            if failRestores && value != 1 { return .failed(-1) }
            values[display.uuid] = value
            return .ok
        }
    }

    private let first = DisplayInfo(id: 101, uuid: "first", name: "First")
    private let second = DisplayInfo(id: 102, uuid: "second", name: "Second")

    private func makeState() -> AppState {
        let state = AppState(persistence: Persistence(suiteName: "test.display-regression.\(UUID().uuidString)"))
        state.isOn = true
        state.warmthK = 2700
        state.brightness = 0.15
        return state
    }

    private func pwm(_ backends: [BrightnessBackend]) -> PWMSafeCoordinator {
        // These assertions concern synchronous pin/restore behavior. Keep
        // verification and polling outside the test window; no timed sleeps.
        PWMSafeCoordinator(backends: backends, pinVerifyDelay: 60, pollInterval: 60, minWriteInterval: 0)
    }

    func test_backendPriorityAndPerDisplayRestoreAreIndependent() {
        let primary = Backend("Primary", values: ["first": 0.25])
        let fallback = Backend("Fallback", values: ["first": 0.75, "second": 0.5])
        let coordinator = pwm([primary, fallback])
        let unsupported = DisplayInfo(id: 103, uuid: "third", name: "Third")

        XCTAssertEqual(coordinator.backendName(for: first), "Primary")
        XCTAssertEqual(coordinator.backendName(for: second), "Fallback")
        XCTAssertNil(coordinator.backendName(for: unsupported))
        coordinator.sync(pwmSafeRequested: true, displays: [first, second, unsupported])
        XCTAssertEqual(coordinator.states["third"], .unsupported)
        XCTAssertEqual(coordinator.summaryState, .pinning)
        XCTAssertEqual(primary.writes["first"], [1])
        XCTAssertNil(fallback.writes["first"])
        XCTAssertEqual(fallback.writes["second"], [1])

        // Turning off a backend's availability must not lose the original
        // backend responsible for undoing its successful write.
        primary.controllable.removeAll()
        coordinator.restoreAndDisable()
        XCTAssertEqual(primary.writes["first"], [1, 0.25])
        XCTAssertEqual(fallback.writes["second"], [1, 0.5])
        XCTAssertNil(fallback.writes["first"])
        XCTAssertTrue(coordinator.states.isEmpty)
        coordinator.restoreAndDisable()
        XCTAssertEqual(primary.writes["first"], [1, 0.25])
    }

    func test_failedRestoreRetainsOriginalValueForLaterRetry() {
        let backend = Backend("Fake", values: ["first": 0.375])
        let coordinator = pwm([backend])
        coordinator.sync(pwmSafeRequested: true, displays: [first])
        backend.failRestores = true
        coordinator.restoreAndDisable()
        XCTAssertEqual(backend.values["first"], 1)
        XCTAssertTrue(coordinator.states.isEmpty)

        backend.failRestores = false
        coordinator.restoreAndDisable()
        XCTAssertEqual(backend.values["first"], 0.375)
        XCTAssertEqual(backend.writes["first"], [1, 0.375, 0.375])
    }

    func test_unreadableBrightnessNeverProducesWriteEvenOnDisable() {
        let backend = Backend("Fake", values: ["first": 0.25])
        backend.values.removeAll()
        let coordinator = pwm([backend])
        coordinator.sync(pwmSafeRequested: true, displays: [first])
        XCTAssertEqual(coordinator.states["first"], .pinning)
        coordinator.restoreAndDisable()
        XCTAssertTrue(backend.writes.isEmpty)
        XCTAssertTrue(coordinator.states.isEmpty)
    }

    func test_pinVerificationPublishesMixedDisplaySummary() {
        let backend = Backend("Fake", values: ["first": 0.25])
        let coordinator = PWMSafeCoordinator(backends: [backend], pinVerifyDelay: 0, pollInterval: 60, minWriteInterval: 0)
        let pinned = expectation(description: "read-back verified pin")
        let observation = coordinator.$states
            .filter { $0["first"] == .pinned }
            .prefix(1)
            .sink { _ in pinned.fulfill() }

        coordinator.sync(pwmSafeRequested: true, displays: [first, second])
        wait(for: [pinned], timeout: 5)
        XCTAssertEqual(coordinator.states["second"], .unsupported)
        XCTAssertEqual(coordinator.summaryState, .pinned)
        coordinator.restoreAndDisable()
        XCTAssertNil(coordinator.summaryState)
        withExtendedLifetime(observation) {}
    }

    func test_panicRestoreIsSynchronousAcrossAllThreeOutputPaths() {
        let state = makeState()
        state.pwmSafe = true
        let displays = Displays([first, second])
        let gamma = Gamma()
        let overlay = Overlay()
        let backend = Backend("Fake", values: ["first": 0.25, "second": 0.5])
        let pwmCoordinator = pwm([backend])
        let coordinator = DisplayCoordinator(appState: state, displayManager: displays, gammaController: gamma,
            pwmSafeCoordinator: pwmCoordinator, overlayDimmer: overlay)

        XCTAssertEqual(gamma.events, ["apply:first", "apply:second"])
        XCTAssertEqual(overlay.commands.map(\.overlayAlpha), [0.5, 0.5])
        XCTAssertEqual(backend.values, ["first": 1, "second": 1])
        coordinator.restoreColours()
        XCTAssertFalse(state.isOn)
        XCTAssertEqual(gamma.events.last, "restore")
        XCTAssertEqual(overlay.removals, 1)
        XCTAssertEqual(backend.values, ["first": 0.25, "second": 0.5])
        XCTAssertTrue(pwmCoordinator.states.isEmpty)
    }

    func test_displayRemovalEvictsBaselineAndReappliesOnlySurvivor() {
        let state = makeState()
        let displays = Displays([first, second])
        let gamma = Gamma()
        let overlay = Overlay()
        var hookCalls = 0
        let coordinator = DisplayCoordinator(appState: state, displayManager: displays, gammaController: gamma,
            pwmSafeCoordinator: pwm([]), overlayDimmer: overlay, displaysChanged: { hookCalls += 1 })
        gamma.events.removeAll()

        let synced = expectation(description: "reconfiguration delivered")
        overlay.onSync = { synced.fulfill() }
        displays.displays = [second]
        wait(for: [synced], timeout: 5)
        XCTAssertEqual(gamma.events, ["restore", "apply:second"])
        XCTAssertEqual(gamma.retainedUUIDs, ["second"])
        XCTAssertEqual(overlay.commands.map(\.displayID), [102])
        XCTAssertEqual(overlay.recreations, 1)
        XCTAssertEqual(hookCalls, 1)
        withExtendedLifetime(coordinator) {}
    }

    func test_failedGammaOnOneDisplayRetriesWithoutRewritingSuccessfulDisplay() {
        let state = makeState()
        let displays = Displays([first, second])
        let gamma = Gamma()
        let overlay = Overlay()
        gamma.failingUUIDs = ["second"]
        let coordinator = DisplayCoordinator(appState: state, displayManager: displays, gammaController: gamma,
            pwmSafeCoordinator: pwm([]), overlayDimmer: overlay)
        XCTAssertEqual(gamma.events, ["apply:first", "apply:second"])
        gamma.events.removeAll()
        gamma.failingUUIDs.removeAll()

        let synced = expectation(description: "unchanged render retried")
        overlay.onSync = { synced.fulfill() }
        state.locale = "ru"
        wait(for: [synced], timeout: 5)
        XCTAssertEqual(gamma.events, ["apply:second"])
        XCTAssertEqual(overlay.commands.map(\.displayID), [101, 102])
        withExtendedLifetime(coordinator) {}
    }
}
