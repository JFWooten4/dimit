import Foundation

// Compile with the production calculation sources and -O; no application
// startup, hardware APIs, current clock, random inputs, or network access.
@main
struct ComputationalBenchmarks {
    struct Sample: Codable {
        let operations: Int
        let nanoseconds: UInt64
        let checksum: Double
    }

    static func measure(operations: Int, work: () -> Double) -> Sample {
        let start = DispatchTime.now().uptimeNanoseconds
        let checksum = work()
        let elapsed = DispatchTime.now().uptimeNanoseconds - start
        precondition(checksum.isFinite && elapsed > 0)
        return Sample(operations: operations, nanoseconds: elapsed, checksum: checksum)
    }

    static func gamma() -> Sample {
        let tables = [256, 1024, 4096].map { size in
            let ramp = (0..<size).map { Float($0) / Float(size - 1) }
            return GammaMath.Table(red: ramp, green: ramp, blue: ramp)
        }
        let factors = (0..<131).map { WarmthCurve.rgb(kelvin: Double($0 * 50)) }
        let iterations = 1200
        let check = GammaMath.apply(baseline: tables[0], multiplier: .init(r: 1, g: 0.5, b: 0), dim: 0.5)
        precondition(check.red.last == 0.5 && check.green.last == 0.25 && check.blue.last == 0)
        return measure(operations: iterations) {
            var checksum = 0.0
            for i in 0..<iterations {
                let table = tables[i % tables.count]
                let result = GammaMath.apply(
                    baseline: table, multiplier: factors[i % factors.count],
                    dim: Double(i % 71 + 30) / 100
                )
                let index = (i * 17) % table.red.count
                precondition(result.red.count == table.red.count &&
                             result.green.count == table.green.count &&
                             result.blue.count == table.blue.count)
                checksum += Double(result.red[index]) + Double(result.green[index]) + Double(result.blue[index])
            }
            return checksum
        }
    }

    static func rendering() -> Sample {
        let displays = (1...8).map { DisplayInfo(id: UInt32($0), uuid: "mock-\($0)", name: "Mock \($0)") }
        let states = (0..<262).map { i in
            RenderState(isOn: i % 11 != 0, warmthK: Double(i % 131 * 50),
                        brightness: Double(i % 101) / 100, pwmSafe: i % 2 == 0)
        }
        let iterations = 20000
        let off = Renderer.render(.init(isOn: false, warmthK: 0, brightness: 0.1, pwmSafe: true),
                                  displays: displays)
        precondition(off.count == displays.count && off.allSatisfy { $0.gamma == nil && $0.overlayAlpha == 0 })
        return measure(operations: iterations * displays.count) {
            var checksum = 0.0
            for i in 0..<iterations {
                let commands = Renderer.render(states[i % states.count], displays: displays)
                precondition(commands.count == displays.count)
                for command in commands {
                    checksum += Double(command.displayID) + command.overlayAlpha + (command.hardwareBrightness ?? 0)
                    if let gamma = command.gamma {
                        checksum += gamma.dim + gamma.multiplier.r + gamma.multiplier.g + gamma.multiplier.b
                    }
                }
            }
            return checksum
        }
    }

    static func scheduling() -> Sample {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(secondsFromGMT: 0)!
        let start = Date(timeIntervalSince1970: 1788825600)
        var config = ScheduleConfig.defaults
        config.location = Coordinate(latitude: 41.3, longitude: 69.2)
        let modes: [ScheduleMode] = [.fixedTimes, .sunsetToSunrise, .bellCurve]
        let iterations = 720
        precondition(ScheduleEngine.phases(for: start, mode: .fixedTimes, config: config,
                                           calendar: calendar).count == 3)
        return measure(operations: iterations) {
            var checksum = 0.0
            for i in 0..<iterations {
                let now = start.addingTimeInterval(Double(i) * 3701)
                let mode = modes[i % modes.count]
                let phases: [SchedulePhase]
                if i % 4 == 0 && mode != .sunsetToSunrise {
                    phases = ScheduleEngine.phases(forSessionStartingAt: start, mode: mode, config: config)
                } else {
                    phases = ScheduleEngine.phases(coveringDayOf: now, mode: mode, config: config, calendar: calendar)
                }
                guard let result = ScheduleEngine.target(at: now, phases: phases, values: { $0.defaultValues }) else {
                    preconditionFailure("Expected a schedule resolution")
                }
                precondition(result.brightness.isFinite && result.warmthK.isFinite)
                checksum += Double(phases.count) + result.brightness + result.warmthK / 6500
                checksum += result.isOn ? 1 : 0
            }
            return checksum
        }
    }

    static func main() throws {
        let samples = ["gamma": gamma(), "rendering": rendering(), "scheduling": scheduling()]
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]
        print(String(decoding: try encoder.encode(samples), as: UTF8.self))
    }
}
