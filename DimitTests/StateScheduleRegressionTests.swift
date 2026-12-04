import XCTest
@testable import Dimit

final class StatePersistenceRegressionTests: XCTestCase {
    func test_corruptSnapshotFallsBackAndCanBeReplacedWithoutLosingOnboarding() throws {
        let suite = "test.state.\(UUID().uuidString)"
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let persistence = Persistence(suiteName: suite)
        persistence.hasCompletedOnboarding = true

        for corrupt in [Data("not json".utf8), Data(#"{"brightness":"invalid"}"#.utf8)] {
            defaults.set(corrupt, forKey: "state.v1")
            XCTAssertEqual(persistence.load(), .defaults)
            XCTAssertTrue(persistence.hasCompletedOnboarding)
        }

        var restored = PersistedState.defaults
        restored.isOn = true
        restored.brightness = 0.35
        restored.ddcEnabled = true
        persistence.save(restored)
        let reopened = Persistence(suiteName: suite)
        XCTAssertEqual(reopened.load(), restored)
        XCTAssertTrue(reopened.hasCompletedOnboarding)
        reopened.hasCompletedOnboarding = false
        XCTAssertEqual(reopened.load(), restored)
    }

    func test_nestedLegacyScheduleMigratesWithoutResettingOtherSettings() throws {
        let suite = "test.state.\(UUID().uuidString)"
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        defaults.set(Data(#"""
        {"isOn":true,"warmthK":1500,"brightness":0.45,"locale":"uz",
         "presetOverrides":{"night":{"warmthK":1500,"brightness":0.45}},
         "scheduleConfig":{"mode":"fixedTimes","fixedDayStart":{"hour":8,"minute":15},
                           "location":{"latitude":41.3},"rampMinutes":0}}
        """#.utf8), forKey: "state.v1")
        let persistence = Persistence(suiteName: suite)
        var expected = PersistedState.defaults
        expected.isOn = true
        expected.warmthK = 1500
        expected.brightness = 0.45
        expected.locale = "uz"
        expected.presetOverrides = ["night": PresetValues(warmthK: 1500, brightness: 0.45)]
        expected.scheduleConfig.mode = .fixedTimes
        expected.scheduleConfig.fixedDayStart = TimeOfDay(hour: 8, minute: 15)
        expected.scheduleConfig.location = Coordinate(latitude: 41.3, longitude: 0)
        expected.scheduleConfig.rampMinutes = 0
        XCTAssertEqual(persistence.load(), expected)
        persistence.save(persistence.load())
        XCTAssertEqual(Persistence(suiteName: suite).load(), expected)
    }

    func test_presetWireFormatAndFactoryValuesRemainStable() throws {
        let expected: [String: PresetValues] = [
            "day": PresetValues(warmthK: 4000, brightness: 1),
            "evening": PresetValues(warmthK: 2700, brightness: 0.8),
            "night": PresetValues(warmthK: 0, brightness: 0.4),
        ]
        XCTAssertEqual(PresetID.allCases.map(\.rawValue), ["day", "evening", "night"])
        for (key, values) in expected {
            let preset = try JSONDecoder().decode(PresetID.self, from: Data("\"\(key)\"".utf8))
            XCTAssertEqual(preset.defaultValues, values)
            XCTAssertEqual(try JSONDecoder().decode(PresetValues.self, from: JSONEncoder().encode(values)), values)
            XCTAssertEqual(String(decoding: try JSONEncoder().encode(preset), as: UTF8.self), "\"\(key)\"")
        }
    }

    @MainActor
    func test_flushReloadAndResetPreserveIndependentStateAndScheduleSettings() throws {
        let suite = "test.state.\(UUID().uuidString)"
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let persistence = Persistence(suiteName: suite)
        var config = ScheduleConfig.defaults
        config.mode = .bellCurve
        config.timeBasis = .login
        config.loginPeakMinutes = 240
        config.loginEveningMinutes = 600
        config.loginBedMinutes = 900
        config.fixedDayStart = TimeOfDay(hour: 8, minute: 15)
        config.lowBrightness = 0.25
        config.peakBrightness = 0.85
        config.location = Coordinate(latitude: 27.7, longitude: 85.3)
        config.selectedCityID = "custom"

        let day = PresetValues(warmthK: 4500, brightness: 0.9)
        let night = PresetValues(warmthK: 500, brightness: 0.3)
        do {
            let state = AppState(persistence: persistence)
            state.isOn = true
            state.pwmSafe = true
            state.ddcEnabled = true
            state.updateChecksEnabled = true
            state.locale = "ru"
            state.scheduleConfig = config
            state.setPresetValues(day, for: .day)
            state.setPresetValues(night, for: .night)
            state.apply(preset: .night)
            state.flush()
        }
        do {
            let reopened = AppState(persistence: persistence)
            XCTAssertEqual(reopened.activePreset, .night)
            XCTAssertEqual(reopened.values(for: .night), night)
            XCTAssertEqual(reopened.renderState, RenderState(isOn: true, warmthK: 500, brightness: 0.3, pwmSafe: true))
            XCTAssertEqual(reopened.scheduleConfig, config)
            XCTAssertTrue(reopened.ddcEnabled)
            XCTAssertTrue(reopened.updateChecksEnabled)
            XCTAssertEqual(reopened.locale, "ru")
            reopened.resetPreset(.night)
            XCTAssertEqual(reopened.activePreset, .night)
            XCTAssertEqual(reopened.warmthK, PresetID.night.defaultValues.warmthK)
            XCTAssertEqual(reopened.brightness, PresetID.night.defaultValues.brightness)
            reopened.cycleToNextPreset()
            XCTAssertEqual(reopened.activePreset, .day)
            XCTAssertEqual(reopened.warmthK, day.warmthK)
            XCTAssertEqual(reopened.brightness, day.brightness)
            reopened.flush()
        }
        let saved = persistence.load()
        XCTAssertEqual(saved.presetOverrides, ["day": day])
        XCTAssertEqual(saved.activePreset, "day")
        XCTAssertEqual(saved.scheduleConfig, config)
        XCTAssertTrue(saved.ddcEnabled)
        XCTAssertTrue(saved.updateChecksEnabled)
        XCTAssertTrue(saved.isOn)
        XCTAssertTrue(saved.pwmSafe)
        XCTAssertEqual(saved.locale, "ru")
    }

    @MainActor
    func test_unknownPresetIdentifiersDoNotDiscardKnownOverridesOrOtherState() throws {
        let suite = "test.state.\(UUID().uuidString)"
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let persistence = Persistence(suiteName: suite)
        var saved = PersistedState.defaults
        saved.activePreset = "future-preset"
        saved.isOn = true
        saved.warmthK = 2100
        saved.brightness = 0.55
        let known = PresetValues(warmthK: 1200, brightness: 0.6)
        saved.presetOverrides = ["future-preset": known, "evening": known]
        persistence.save(saved)

        let state = AppState(persistence: persistence)
        XCTAssertNil(state.activePreset)
        XCTAssertTrue(state.isOn)
        XCTAssertEqual(state.warmthK, 2100)
        XCTAssertEqual(state.brightness, 0.55)
        XCTAssertEqual(state.presetOverrides, [.evening: known])
        state.apply(preset: .evening)
        XCTAssertEqual(state.warmthK, known.warmthK)
        XCTAssertEqual(state.brightness, known.brightness)
    }
}

final class ScheduleTimezoneRegressionTests: XCTestCase {
    private func calendar(_ zone: String) throws -> Calendar {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = try XCTUnwrap(TimeZone(identifier: zone))
        return calendar
    }

    private func instant(_ value: String) throws -> Date {
        try XCTUnwrap(ISO8601DateFormatter().date(from: value))
    }

    func test_fixedClockScheduleKeepsLocalHoursAcrossBothDSTTransitions() throws {
        let local = try calendar("America/New_York")
        var config = ScheduleConfig.defaults
        config.mode = .fixedTimes
        config.fixedDayStart = TimeOfDay(hour: 7, minute: 0)
        config.fixedEveningStart = TimeOfDay(hour: 18, minute: 0)
        config.bedtime = TimeOfDay(hour: 22, minute: 0)
        config.rampMinutes = 0

        for (day, expectedMorning, expectedEvening) in [
            ("2026-03-07", "12:00:00Z", "23:00:00Z"),
            ("2026-03-08", "11:00:00Z", "22:00:00Z"),
            ("2026-10-31", "11:00:00Z", "22:00:00Z"),
            ("2026-11-01", "12:00:00Z", "23:00:00Z"),
        ] {
            let noon = try instant(day + "T16:00:00Z")
            let phases = ScheduleEngine.phases(coveringDayOf: noon, mode: .fixedTimes, config: config, calendar: local)
            let morning = try instant(day + "T" + expectedMorning)
            let evening = try instant(day + "T" + expectedEvening)
            XCTAssertEqual(phases.count, 6)
            XCTAssertEqual(phases[3].start, morning)
            XCTAssertEqual(phases[4].start, evening)
            let before = try XCTUnwrap(ScheduleEngine.target(at: morning.addingTimeInterval(-1), phases: phases) { $0.defaultValues })
            XCTAssertEqual(before.settledPreset, .night)
            let after = try XCTUnwrap(ScheduleEngine.target(at: morning, phases: phases) { $0.defaultValues })
            XCTAssertFalse(after.isOn)
            let custom = PresetValues(warmthK: 1850, brightness: 0.65)
            let eveningTarget = try XCTUnwrap(ScheduleEngine.target(at: evening, phases: phases) { _ in custom })
            XCTAssertEqual(eveningTarget.settledPreset, .evening)
            XCTAssertEqual(eveningTarget.warmthK, custom.warmthK)
            XCTAssertEqual(eveningTarget.brightness, custom.brightness)
        }
    }

    func test_loginScheduleUsesElapsedHoursDuringDSTGapAndRepeatedHour() throws {
        var config = ScheduleConfig.defaults
        config.mode = .fixedTimes
        config.timeBasis = .login
        config.loginEveningMinutes = 60
        config.loginBedMinutes = 120
        config.rampMinutes = 0
        let local = try calendar("America/New_York")
        for (startText, eveningText, nightText, expectedEveningHour) in [
            ("2026-03-08T06:30:00Z", "2026-03-08T07:30:00Z", "2026-03-08T08:30:00Z", 3),
            ("2026-11-01T05:30:00Z", "2026-11-01T06:30:00Z", "2026-11-01T07:30:00Z", 1),
        ] {
            let start = try instant(startText)
            let evening = try instant(eveningText)
            let night = try instant(nightText)
            let phases = ScheduleEngine.phases(forSessionStartingAt: start, mode: .fixedTimes, config: config)
            XCTAssertEqual(phases.map(\.start), [start, evening, night])
            XCTAssertEqual(local.component(.hour, from: evening), expectedEveningHour)
            let before = try XCTUnwrap(ScheduleEngine.target(at: evening.addingTimeInterval(-1), phases: phases) { $0.defaultValues })
            XCTAssertFalse(before.isOn)
            let target = try XCTUnwrap(ScheduleEngine.target(at: night, phases: phases) { $0.defaultValues })
            XCTAssertEqual(target.settledPreset, .night)
        }
    }

    func test_solarEventsUseLocalCalendarDayAcrossUTCDateBoundary() throws {
        for (zone, latitude, longitude, localMorning, localEvening, expectedRiseUTC, expectedSetUTC) in [
            ("Asia/Tokyo", 35.6762, 139.6503, "2026-09-07T15:30:00Z", "2026-09-08T12:00:00Z", 7, 8),
            ("Pacific/Honolulu", 21.3069, -157.8583, "2026-09-08T10:30:00Z", "2026-09-09T06:00:00Z", 8, 9),
            ("Asia/Kathmandu", 27.7172, 85.3240, "2026-09-07T19:00:00Z", "2026-09-08T13:00:00Z", 8, 8),
        ] {
            let local = try calendar(zone)
            let utc = try calendar("UTC")
            let coordinate = Coordinate(latitude: latitude, longitude: longitude)
            let morning = try instant(localMorning)
            let evening = try instant(localEvening)
            let sunrise = try XCTUnwrap(SolarCalculator.sunrise(for: morning, at: coordinate, timeZone: local.timeZone))
            let sunset = try XCTUnwrap(SolarCalculator.sunset(for: morning, at: coordinate, timeZone: local.timeZone))
            XCTAssertEqual(SolarCalculator.sunrise(for: evening, at: coordinate, timeZone: local.timeZone), sunrise, zone)
            XCTAssertEqual(SolarCalculator.sunset(for: evening, at: coordinate, timeZone: local.timeZone), sunset, zone)
            XCTAssertTrue(local.isDate(sunrise, inSameDayAs: morning), zone)
            XCTAssertTrue(local.isDate(sunset, inSameDayAs: morning), zone)
            XCTAssertEqual(utc.component(.day, from: sunrise), expectedRiseUTC, zone)
            XCTAssertEqual(utc.component(.day, from: sunset), expectedSetUTC, zone)
            XCTAssertGreaterThan(sunset.timeIntervalSince(sunrise), 11 * 3600, zone)
            XCTAssertLessThan(sunset.timeIntervalSince(sunrise), 14 * 3600, zone)
        }
    }

    func test_polarDayAndNightDoNotInventScheduleTargets() throws {
        let local = try calendar("Europe/Oslo")
        var config = ScheduleConfig.defaults
        config.mode = .sunsetToSunrise
        config.location = Coordinate(latitude: 69.6, longitude: 18.9)
        for text in ["2026-06-21T12:00:00Z", "2026-12-21T12:00:00Z"] {
            let date = try instant(text)
            let phases = ScheduleEngine.phases(coveringDayOf: date, mode: .sunsetToSunrise, config: config, calendar: local)
            XCTAssertTrue(phases.isEmpty)
            XCTAssertNil(ScheduleEngine.target(at: date, phases: phases) { $0.defaultValues })
        }
    }
}
