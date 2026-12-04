"""Regression checks for malformed resource metadata and icon files."""
import importlib.util
import json
import struct
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
  "validate_resources", Path(__file__).with_name("validate-resources.py"))
validator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validator)


class ResourceValidationTests(unittest.TestCase):
  def setUp(self):
    self.temp = tempfile.TemporaryDirectory()
    self.addCleanup(self.temp.cleanup)
    self.root = Path(self.temp.name)

  def test_duplicate_json_keys(self):
    path = self.root / "Contents.json"
    path.write_text('{"info": {}, "info": {}}')
    with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
      validator.read_json(path)

  def test_missing_asset(self):
    path = self.root / "Contents.json"
    path.write_text(json.dumps({
      "info": {"author": "xcode", "version": 1},
      "images": [{"filename": "missing.png"}],
    }))
    with self.assertRaisesRegex(ValueError, "missing tracked asset"):
      validator.validate_manifest(path, {path})

  def test_missing_icon_slot(self):
    path = self.root / "Contents.json"
    path.write_text(json.dumps({
      "info": {"author": "xcode", "version": 1}, "images": [],
    }))
    with self.assertRaisesRegex(ValueError, "missing icon slots"):
      validator.validate_icons(path, {path})

  def test_wrong_icon_dimensions(self):
    path = self.root / "Contents.json"
    icon = self.root / "icon.png"
    icon.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + struct.pack(">II", 32, 32))
    path.write_text(json.dumps({
      "info": {"author": "xcode", "version": 1},
      "images": [{"filename": icon.name, "idiom": "mac", "size": "16x16", "scale": "1x"}],
    }))
    with self.assertRaisesRegex(ValueError, "expected 16x16"):
      validator.validate_icons(path, {path, icon})

  def test_invalid_png_header(self):
    path = self.root / "icon.png"
    path.write_bytes(b"not a png")
    with self.assertRaisesRegex(ValueError, "invalid PNG header"):
      validator.png_dimensions(path)


if __name__ == "__main__":
  unittest.main()
