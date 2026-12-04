"""Verify deterministic result checks and advisory reporting without a timer."""

import runpy
import unittest
from pathlib import Path

module = runpy.run_path(str(Path(__file__).with_name("benchmark-performance.py")))
summarize = module["summarize"]
report = module["report"]
WORKLOADS = module["WORKLOADS"]


def sample(timing, checksum=42):
    return {name: {"operations": 10, "nanoseconds": timing, "checksum": checksum}
            for name in WORKLOADS}


class BenchmarkReportTests(unittest.TestCase):
    def test_median_and_paired_change(self):
        base = summarize([sample(100), sample(200), sample(300)])
        head = summarize([sample(110), sample(220), sample(330)])
        self.assertEqual(head["gamma"]["median_ns_per_operation"], 22)
        self.assertIn("+10.0% (slower)", report(head, base))
        self.assertIn("-9.1%", report(base, head))

    def test_checksum_change_is_reported(self):
        base = summarize([sample(100)])
        head = summarize([sample(100, 43)])
        self.assertIn("checksum changed; review", report(head, base))

    def test_nondeterministic_checksum_rejected(self):
        with self.assertRaises(ValueError):
            summarize([sample(100), sample(100, 43)])

    def test_head_only(self):
        self.assertIn("repeatable", report(summarize([sample(100)])))


if __name__ == "__main__":
    unittest.main()
