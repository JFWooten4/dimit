#!/usr/bin/env python3
"""Validate localized property lists without requiring macOS."""

import plistlib
import subprocess
import sys
import unittest
from pathlib import Path


class UniqueDictionary(dict):
  def __setitem__(self, key, value):
    if key in self:
      raise ValueError(f"duplicate property-list key: {key}")
    super().__setitem__(key, value)


def parse(data):
  result = plistlib.loads(data, dict_type=UniqueDictionary)
  if not isinstance(result, dict) or not result:
    raise ValueError("expected a nonempty property-list dictionary")
  return result


def check(files):
  errors = []
  groups = {}
  for path, data in files.items():
    try:
      entries = parse(data)
      if path.suffix == ".stringsdict":
        groups.setdefault(path.name, {})[path.parent.name] = set(entries)
    except (ValueError, TypeError, OverflowError, EOFError, IndexError) as error:
      errors.append(f"{path}: {error}")
  for name, group in groups.items():
    all_keys = set().union(*group.values())
    for language in ("en.lproj", "ru.lproj", "uz.lproj"):
      missing = all_keys - group.get(language, set())
      if missing:
        errors.append(f"{language}/{name}: missing keys {sorted(missing)}")
  return errors


class LocalizationPlistTests(unittest.TestCase):
  def test_valid_formats(self):
    for fmt in (plistlib.FMT_XML, plistlib.FMT_BINARY):
      self.assertEqual(parse(plistlib.dumps({"key": {"value": "text"}}, fmt=fmt)),
                       {"key": {"value": "text"}})

  def test_malformed_and_duplicate(self):
    for data in (b"not a plist", b'<plist><dict><key>x</key><string>a</string><key>x</key><string>b</string></dict></plist>'):
      self.assertTrue(check({Path("en.lproj/Info.plist"): data}))

  def test_missing_plural_key(self):
    files = {Path(language + ".lproj/Localizable.stringsdict"): plistlib.dumps({"key": "value"})
             for language in ("en", "ru", "uz")}
    self.assertEqual(check(files), [])
    files[Path("ru.lproj/Localizable.stringsdict")] = plistlib.dumps({"other": "value"})
    self.assertTrue(any("ru.lproj" in error and "key" in error for error in check(files)))


if __name__ == "__main__":
  if sys.argv[1:] == ["--self-test"]:
    unittest.main(argv=[sys.argv[0]])
  elif not sys.argv[1:]:
    paths = subprocess.check_output(["git", "ls-files", "-z", "--", "Dimit/Resources"]).decode().split("\0")
    files = {Path(path): Path(path).read_bytes() for path in paths
             if path and any(part.endswith(".lproj") for part in Path(path).parts)
             and Path(path).suffix in {".plist", ".stringsdict"}}
    errors = check(files)
    for error in errors:
      print(error, file=sys.stderr)
    print(f"Localized property lists: {len(files)} checked, {len(errors)} error(s)")
    sys.exit(bool(errors))
  else:
    sys.exit("Usage: validate-localized-plists.py [--self-test]")
