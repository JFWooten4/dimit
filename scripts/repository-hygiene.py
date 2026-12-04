#!/usr/bin/env python3
"""Check committed Git blobs without following symlinks or reading local files."""

import hashlib
import json
import plistlib
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath

MAX_BYTES = 5 * 1024 * 1024
GENERATED_NAMES = {"build", "deriveddata", ".build", ".swiftpm", "pods", "xcuserdata", ".ds_store"}
GENERATED_SUFFIXES = (".xcodeproj", ".xcarchive", ".xcresult", ".app", ".dsym", ".dsym.zip",
                      ".ipa", ".dmg", ".o", ".hmap", ".swiftmodule", ".xcuserstate", ".moved-aside")
BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".icns", ".ico", ".pdf", ".webp", ".tiff"}
SECRET_SUFFIXES = {".p8", ".p12", ".pem", ".key", ".pfx"}
CONFLICT = re.compile(r"^(?:<{7,}(?:\s|$)|>{7,}(?:\s|$)|\|{7,}(?:\s|$)|={7,}$)")
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# The upstream Sparkle license has separator lines and trailing spaces.
# Only the exact, independently verified upstream blob is exempt from style checks.
VERBATIM_LICENSES = {
    "Licenses/Sparkle.txt": "abe6e04c37e0b94e3a25078b6fd4abdafc299af4",
}


def git(*args, cwd=None):
  return subprocess.check_output(["git", *args], cwd=cwd)


def inspect_blob(path, data):
  suffix = path.suffix.lower()
  if suffix in BINARY_SUFFIXES:
    return []
  errors = []
  if suffix in {".plist", ".entitlements"} and data.startswith(b"bplist00"):
    try:
      plistlib.loads(data)
    except (ValueError, TypeError, OverflowError, EOFError):
      errors.append("malformed binary property list")
    return errors
  try:
    content = data.decode("utf-8")
  except UnicodeDecodeError:
    return ["invalid UTF-8 (unrecognized binary format or malformed text)"]
  expected = VERBATIM_LICENSES.get(path.as_posix())
  verbatim = expected == hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
  for number, line in enumerate(content.split("\n"), 1):
    line = line.removesuffix("\r")
    if not verbatim and CONFLICT.match(line):
      errors.append(f"line {number}: unresolved conflict marker")
    if not verbatim and line.endswith((" ", "\t")) and not (
        suffix == ".md" and re.search(r"[^ \t] {2}$", line)):
      errors.append(f"line {number}: trailing whitespace")
    if CONTROL.search(line) or "\r" in line:
      errors.append(f"line {number}: unexpected control character")
  try:
    if suffix in {".json", ".xcstrings"}:
      json.loads(content, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    elif suffix in {".plist", ".entitlements"}:
      plistlib.loads(data)
    elif suffix in {".xml", ".svg"}:
      ET.fromstring(data)
    elif suffix in {".yml", ".yaml"}:
      result = subprocess.run(["ruby", "-rpsych", "-e", "Psych.parse_stream(STDIN.read)"],
                              input=data, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
      if result.returncode:
        errors.append("malformed YAML")
  except (ValueError, TypeError, OverflowError, EOFError, ET.ParseError):
    errors.append(f"malformed {suffix} file")
  return errors


def check(repo=None):
  errors = []
  for entry in git("ls-tree", "-rlz", "HEAD", cwd=repo).split(b"\0"):
    if not entry:
      continue
    metadata, raw_path = entry.split(b"\t", 1)
    mode, kind, oid, size = metadata.split()
    try:
      path = PurePosixPath(raw_path.decode("utf-8"))
    except UnicodeDecodeError:
      errors.append("tracked path is not valid UTF-8")
      continue
    parts = [part.lower() for part in path.parts]
    if any(part in GENERATED_NAMES or part.endswith(GENERATED_SUFFIXES) for part in parts) or (
        parts[0] == "docs" and (parts[-1].startswith(".appcast.") or parts[-1].endswith(".zip"))):
      errors.append(f"{path}: generated build or Xcode artifact")
      continue
    if any(part == ".env" or part.startswith(".env.") for part in parts) or path.suffix.lower() in SECRET_SUFFIXES:
      errors.append(f"{path}: prohibited credential file path (contents not read)")
      continue
    if kind != b"blob":
      continue
    if int(size) > MAX_BYTES:
      errors.append(f"{path}: exceeds {MAX_BYTES} bytes ({int(size)} bytes)")
      continue
    if mode == b"120000":
      continue  # Do not follow or interpret symlink targets as structured files.
    for error in inspect_blob(path, git("cat-file", "blob", oid.decode("ascii"), cwd=repo)):
      errors.append(f"{path}: {error}")
  return errors


class HygieneTests(unittest.TestCase):
  def test_clean_and_malformed_text(self):
    self.assertEqual(inspect_blob(PurePosixPath("good.md"), b"hard break  \n"), [])
    self.assertEqual(inspect_blob(PurePosixPath("good.json"), b'{"value": 1}\n'), [])
    self.assertEqual(inspect_blob(PurePosixPath("good.plist"), plistlib.dumps({"x": 1}, fmt=plistlib.FMT_BINARY)), [])
    self.assertEqual(inspect_blob(PurePosixPath("good.yml"), b"name: test\n"), [])
    for filename, data, expected in [
        ("source.swift", b"let x = 1 \n", "trailing whitespace"),
        ("source.swift", b"<" * 7 + b" HEAD\n", "conflict marker"),
        ("source.swift", b"|" * 7 + b" base\n", "conflict marker"),
        ("source.swift", b"=" * 7 + b"\n", "conflict marker"),
        ("source.swift", b">" * 7 + b" branch\n", "conflict marker"),
        ("source.swift", b"\xff", "invalid UTF-8"),
        ("source.swift", b"a\x00b", "control character"),
        ("bad.json", b"{", "malformed"),
        ("bad.xcstrings", b"NaN", "malformed"),
        ("bad.xml", b"<root>", "malformed"),
        ("bad.plist", b"not a plist", "malformed"),
        ("bad.yml", b"key: [\n", "malformed YAML"),
    ]:
      with self.subTest(filename=filename, expected=expected):
        self.assertTrue(any(expected in error for error in inspect_blob(PurePosixPath(filename), data)))

  def test_verbatim_license_exception(self):
    path = PurePosixPath("Licenses/Sparkle.txt")
    data = (Path(__file__).resolve().parents[1] / path).read_bytes()
    self.assertEqual(inspect_blob(path, data), [])
    self.assertTrue(inspect_blob(path, data + b"changed \n"))
    self.assertTrue(inspect_blob(PurePosixPath("other.txt"), data + b"changed \n"))

  def test_tracked_snapshot(self):
    with tempfile.TemporaryDirectory() as directory:
      repo = Path(directory)
      git("init", "-q", cwd=repo)
      fixtures = {
          "Dimit.xcodeproj/project.pbxproj": b"generated",
          "nested/DerivedData/file": b"generated",
          "release/Dimit.dmg": b"generated",
          "large.png": b"x" * (MAX_BYTES + 1),
          "tracked.swift": b"bad \n",
          "image.png": b"\x89PNG\x00",
      }
      for name, data in fixtures.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
      git("add", ".", cwd=repo)
      git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture", cwd=repo)
      (repo / "tracked.swift").write_text("clean\n")
      (repo / "untracked.swift").write_text("ignored \n")
      errors = check(repo)
      self.assertEqual(len(errors), 5, errors)
      for name in list(fixtures)[:-1]:
        self.assertTrue(any(error.startswith(name + ":") for error in errors), errors)


if __name__ == "__main__":
  if sys.argv[1:] == ["--self-test"]:
    unittest.main(argv=[sys.argv[0]])
  elif not sys.argv[1:]:
    findings = check()
    for finding in findings:
      print(finding, file=sys.stderr)
    if findings:
      sys.exit(1)
    print("Repository hygiene checks passed.")
  else:
    sys.exit("Usage: repository-hygiene.py [--self-test]")
