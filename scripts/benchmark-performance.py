"""Paired, advisory benchmarks of production Swift calculations.

Run on macOS: python3 scripts/benchmark-performance.py
Pass --base REV to compile the same harness against a reference revision.
Timing never determines exit status; build, execution, and repeatability do.
"""

import argparse
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "scripts/benchmark-performance.swift"
SOURCES = (
    "Dimit/App/Config.swift",
    "Dimit/Support/Comparable+Clamped.swift",
    "Dimit/Display/WarmthCurve.swift",
    "Dimit/Display/GammaMath.swift",
    "Dimit/Display/DisplayModels.swift",
    "Dimit/Display/Renderer.swift",
    "Dimit/Features/PresetStore.swift",
    "Dimit/Features/SolarCalculator.swift",
    "Dimit/Features/ScheduleEngine.swift",
)
WORKLOADS = {"gamma", "rendering", "scheduling"}
ROUNDS = 7


def build(directory, revision=None):
    directory.mkdir()
    sources = []
    for path in SOURCES:
        if revision is None:
            source = ROOT / path
        else:
            source = directory / Path(path).name
            source.write_bytes(subprocess.check_output(
                ["git", "show", f"{revision}:{path}"], cwd=ROOT
            ))
        sources.append(str(source))
    binary = directory / "benchmark"
    subprocess.run(
        ["xcrun", "swiftc", "-O", "-swift-version", "5", *sources, str(HARNESS), "-o", str(binary)],
        check=True, cwd=ROOT,
    )
    return binary


def sample(binary):
    output = json.loads(subprocess.check_output([str(binary)], cwd=ROOT))
    if set(output) != WORKLOADS:
        raise ValueError("Unexpected benchmark workloads")
    for result in output.values():
        if (result["operations"] <= 0 or result["nanoseconds"] <= 0
                or not math.isfinite(result["checksum"])):
            raise ValueError("Invalid benchmark sample")
    return output


def summarize(samples):
    summary = {}
    for name in sorted(WORKLOADS):
        rows = [row[name] for row in samples]
        first = rows[0]
        if any(row["operations"] != first["operations"] or row["checksum"] != first["checksum"]
               for row in rows):
            raise ValueError(f"{name}: nondeterministic workload or checksum")
        timings = [row["nanoseconds"] / row["operations"] for row in rows]
        summary[name] = {
            "operations": first["operations"],
            "checksum": first["checksum"],
            "median_ns_per_operation": statistics.median(timings),
            "samples_ns_per_operation": timings,
        }
    return summary


def report(head, base=None):
    lines = [
        "## Computational benchmarks",
        "",
        "Optimized fixed workloads; median of seven samples after warm-up.",
        "Timing is advisory, not a pass/fail threshold. Positive changes mean slower.",
        "",
        "| Workload | Operations/sample | Head ns/op | Base ns/op | Paired change | Output |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for name, current in head.items():
        previous = base[name] if base else None
        baseline = "-"
        change = "-"
        output = "repeatable"
        if previous:
            baseline = f'{previous["median_ns_per_operation"]:.2f}'
            if current["operations"] != previous["operations"]:
                output = "workload changed"
            else:
                ratios = [
                    after / before - 1
                    for after, before in zip(current["samples_ns_per_operation"],
                                             previous["samples_ns_per_operation"])
                ]
                percent = statistics.median(ratios) * 100
                change = f"{percent:+.1f}%"
                if percent > 0:
                    change += " (slower)"
                if not math.isclose(current["checksum"], previous["checksum"],
                                    rel_tol=1e-9, abs_tol=1e-9):
                    output = "checksum changed; review"
        lines.append(
            f'| {name} | {current["operations"]} | {current["median_ns_per_operation"]:.2f} '
            f"| {baseline} | {change} | {output} |"
        )
    lines.extend(["", "Hosted-runner noise and intentional algorithm changes can affect comparisons. "
                  "Review the raw samples and reproduce on a controlled machine before concluding "
                  "that a timing change is a regression.", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default=os.environ.get("BASE_REVISION", ""))
    parser.add_argument("--output", type=Path, default=Path("benchmark-results.json"))
    args = parser.parse_args()
    revision = None
    if args.base:
        revision = subprocess.check_output(
            ["git", "rev-parse", "--verify", "--end-of-options", args.base + "^{commit}"],
            cwd=ROOT, text=True,
        ).strip()
    with tempfile.TemporaryDirectory(prefix="dimit-benchmark-") as temp:
        folder = Path(temp)
        binaries = {"head": build(folder / "head")}
        if revision:
            binaries["base"] = build(folder / "base", revision)
        for binary in binaries.values():
            sample(binary)  # Untimed warm-up process; exclude its measurements.
        samples = {name: [] for name in binaries}
        for i in range(ROUNDS):
            order = list(binaries) if i % 2 == 0 else list(reversed(binaries))
            for name in order:
                samples[name].append(sample(binaries[name]))
        results = {name: summarize(rows) for name, rows in samples.items()}
    summary = report(results["head"], results.get("base"))
    print(summary)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as handle:
            handle.write(summary)
    args.output.write_text(json.dumps({
        "head_revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "base_revision": revision,
        "results": results,
    }, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
