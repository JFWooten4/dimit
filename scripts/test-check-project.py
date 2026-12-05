"""Exercise project generation guards with temporary repositories and a fake generator."""

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


CHECK = Path(__file__).with_name("check-project.sh")
BOOTSTRAP = """#!/bin/bash
set -eu
mkdir -p Dimit.xcodeproj/xcshareddata/xcschemes
printf 'project\\n' > Dimit.xcodeproj/project.pbxproj
printf 'scheme\\n' > Dimit.xcodeproj/xcshareddata/xcschemes/Dimit.xcscheme
"""


class ProjectGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "scripts").mkdir()
        (self.root / "Dimit").mkdir()
        shutil.copyfile(CHECK, self.root / "scripts/check-project.sh")
        (self.root / "Dimit/Info.plist").write_text("original plist\n")
        (self.root / "project.yml").write_text("name: Dimit\n")
        (self.root / ".gitignore").write_text("/Dimit.xcodeproj/\n/.counter\n")
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def run_guard(self, extra="", prepare=None):
        (self.root / "scripts/bootstrap.sh").write_text(BOOTSTRAP + extra)
        self.git("add", ".")
        self.git("commit", "-qm", "Fixture")
        if prepare:
            prepare()
        return subprocess.run(
            ["bash", "scripts/check-project.sh"], cwd=self.root,
            capture_output=True, text=True,
        )

    def assert_rejected(self, result, message):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(message, result.stderr)

    def test_identical_generation(self):
        result = self.run_guard()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("two identical generations", result.stdout)

    def test_plist_overwrite(self):
        self.assert_rejected(self.run_guard("echo changed > Dimit/Info.plist\n"),
                             "handwritten Info.plist changed")

    def test_other_tracked_change(self):
        self.assert_rejected(self.run_guard("echo changed >> project.yml\n"),
                             "unexpected repository changes (first generation)")

    def test_unexpected_untracked_file(self):
        self.assert_rejected(self.run_guard("touch unexpected.txt\n"),
                             "unexpected repository changes (first generation)")

    def test_nondeterministic_generation(self):
        extra = """if [[ -e .counter ]]; then
    echo changed >> Dimit.xcodeproj/project.pbxproj
fi
touch .counter
"""
        self.assert_rejected(self.run_guard(extra), "generated projects differ")

    def test_existing_project_is_preserved(self):
        existing = self.root / "Dimit.xcodeproj"
        def prepare():
            existing.mkdir()
            (existing / "user.txt").write_text("keep me")
        self.assert_rejected(self.run_guard(prepare=prepare), "use a fresh checkout")
        self.assertEqual((existing / "user.txt").read_text(), "keep me")

    def test_missing_scheme(self):
        extra = "rm Dimit.xcodeproj/xcshareddata/xcschemes/Dimit.xcscheme\n"
        self.assert_rejected(self.run_guard(extra), "missing shared Dimit scheme")

    def test_second_generation_mutation(self):
        extra = """if [[ -e .counter ]]; then
    echo changed >> project.yml
fi
touch .counter
"""
        self.assert_rejected(self.run_guard(extra),
                             "unexpected repository changes (second generation)")


if __name__ == "__main__":
    unittest.main()
