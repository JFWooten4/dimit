#!/usr/bin/env python3
"""Regression tests for the license compliance gate."""

import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


SPEC = importlib.util.spec_from_file_location(
    "check_licenses", Path(__file__).with_name("check-licenses.py"))
CHECK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECK)


class LicenseTests(unittest.TestCase):
    def setUp(self):
        self.manifest = CHECK.load_manifest(CHECK.ROOT)
        self.project = {"packages": {
            entry["name"]: {"url": entry["location"], "exactVersion": entry["version"]}
            for entry in self.manifest.values()
        }}
        self.resolved = {"version": 3, "pins": [
            {"identity": identity, "kind": "remoteSourceControl",
             "location": entry["location"],
             "state": {"version": entry["version"], "revision": "a" * 40}}
            for identity, entry in self.manifest.items()
        ]}

    def test_reviewed_inventory(self):
        CHECK.verify_sources(CHECK.ROOT, self.manifest)
        CHECK.verify_project(self.project, self.manifest)
        CHECK.verify_pins(self.resolved, self.manifest)

    def test_changed_upstream_notice(self):
        with tempfile.TemporaryDirectory() as directory:
            notice = Path(directory) / "LICENSE"
            notice.write_bytes(b"Original notice\n")
            expected = CHECK.blob_id(notice.read_bytes())
            CHECK.verify_text(notice, expected)
            notice.write_bytes(b"Removed copyright\n")
            with self.assertRaisesRegex(ValueError, "License text changed"):
                CHECK.verify_text(notice, expected)
            notice.unlink()
            with self.assertRaisesRegex(ValueError, "Missing notice"):
                CHECK.verify_text(notice, expected)

    def test_new_declared_dependency(self):
        self.project["packages"]["Unreviewed"] = {"url": "https://example.invalid"}
        with self.assertRaisesRegex(ValueError, "inventory differs"):
            CHECK.verify_project(self.project, self.manifest)

    def test_changed_declared_version(self):
        self.project["packages"]["KeyboardShortcuts"]["exactVersion"] = "99.0.0"
        with self.assertRaisesRegex(ValueError, "version changed"):
            CHECK.verify_project(self.project, self.manifest)

    def test_unreviewed_transitive_dependency(self):
        pin = copy.deepcopy(self.resolved["pins"][0])
        pin["identity"] = "transitive"
        self.resolved["pins"].append(pin)
        with self.assertRaisesRegex(ValueError, "unreviewed"):
            CHECK.verify_pins(self.resolved, self.manifest)

    def test_changed_resolved_version(self):
        self.resolved["pins"][0]["state"]["version"] = "99.0.0"
        with self.assertRaisesRegex(ValueError, "resolved version changed"):
            CHECK.verify_pins(self.resolved, self.manifest)

    def test_unreviewed_license(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "Licenses").mkdir()
            self.manifest["keyboardshortcuts"]["license"] = "Unknown"
            (root / "Licenses/manifest.json").write_text(json.dumps(self.manifest))
            with self.assertRaisesRegex(ValueError, "unreviewed license"):
                CHECK.load_manifest(root)

    def test_missing_bundle_attribution(self):
        with tempfile.TemporaryDirectory() as directory:
            bundle = Path(directory) / "Dimit.app"
            resources = bundle / "Contents/Resources"
            (resources / "Licenses").mkdir(parents=True)
            for name in CHECK.ROOT_LICENSES:
                (resources / name).write_bytes((CHECK.ROOT / name).read_bytes())
            for path in (CHECK.ROOT / "Licenses").iterdir():
                (resources / "Licenses" / path.name).write_bytes(path.read_bytes())
            CHECK.verify_bundle(CHECK.ROOT, bundle, self.manifest)
            (resources / "Licenses/KeyboardShortcuts.txt").unlink()
            with self.assertRaisesRegex(ValueError, "Missing packaged notice"):
                CHECK.verify_bundle(CHECK.ROOT, bundle, self.manifest)


if __name__ == "__main__":
    unittest.main()
