#!/usr/bin/env python3
"""Validate tracked configuration and resources, then optionally a built app."""

import argparse
import json
import plistlib
import re
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def require(condition, message):
  if not condition:
    raise ValueError(message)


def unique_object(pairs):
  result = {}
  for key, value in pairs:
    require(key not in result, f"duplicate JSON key: {key}")
    result[key] = value
  return result


def invalid_constant(value):
  raise ValueError(f"invalid JSON constant: {value}")


def read_json(path):
  return json.loads(path.read_text(encoding="utf-8"),
                    object_pairs_hook=unique_object, parse_constant=invalid_constant)


def read_project(path):
  # Ruby/Psych is available on macOS runners. Use safe_load, not YAML.load.
  output = subprocess.check_output([
    "ruby", "-ryaml", "-rjson", "-e",
    "puts JSON.generate(YAML.safe_load(File.read(ARGV[0]), aliases: true))",
    str(path),
  ], text=True)
  return json.loads(output)


def read_plist(path):
  with path.open("rb") as stream:
    return plistlib.load(stream)


def tracked_paths():
  # Limit discovery to public project configuration and resource directories.
  output = subprocess.check_output([
    "git", "ls-files", "-z", "--", "project.yml", ".github/workflows",
    ".github/ISSUE_TEMPLATE", "Dimit/Info.plist", "Dimit/Resources", "docs/appcast.xml",
  ])
  return [Path(p.decode("utf-8")) for p in output.split(b"\0") if p]


def filenames(value):
  if isinstance(value, dict):
    for key, child in value.items():
      if key == "filename":
        yield child
      else:
        yield from filenames(child)
  elif isinstance(value, list):
    for child in value:
      yield from filenames(child)


def validate_manifest(path, tracked):
  manifest = read_json(path)
  require(isinstance(manifest, dict), f"{path}: expected an object")
  info = manifest.get("info", {})
  require(info.get("version") == 1 and info.get("author"),
          f"{path}: invalid asset catalog info")
  for filename in filenames(manifest):
    require(isinstance(filename, str) and filename and Path(filename).name == filename,
            f"{path}: invalid asset filename {filename!r}")
    resource = path.parent / filename
    require(resource in tracked and resource.is_file() and not resource.is_symlink(),
            f"{path}: missing tracked asset {filename}")
  return manifest


def png_dimensions(path):
  with path.open("rb") as stream:
    header = stream.read(24)
  require(len(header) == 24 and header[:8] == b"\x89PNG\r\n\x1a\n"
          and header[8:16] == b"\x00\x00\x00\rIHDR", f"{path}: invalid PNG header")
  return struct.unpack(">II", header[16:24])


def validate_icons(path, tracked):
  manifest = validate_manifest(path, tracked)
  expected = {(f"{size}x{size}", scale) for size in (16, 32, 128, 256, 512)
              for scale in ("1x", "2x")}
  seen = set()
  for image in manifest["images"]:
    slot = (image["size"], image["scale"])
    require(image.get("idiom") == "mac" and slot in expected and slot not in seen,
            f"{path}: unexpected or duplicate icon slot {slot}")
    seen.add(slot)
    filename = image.get("filename")
    require(filename and filename.endswith(".png"), f"{path}: missing PNG for {slot}")
    pixels = int(slot[0].split("x")[0]) * int(slot[1][0])
    resource = path.parent / filename
    require(png_dimensions(resource) == (pixels, pixels),
            f"{resource}: expected {pixels}x{pixels} pixels")
  require(seen == expected, f"{path}: missing icon slots {expected - seen}")


def validate_metadata(project, info, bundle=None):
  target = project["targets"]["Dimit"]
  settings = target["settings"]["base"]
  require(project["name"] == "Dimit" and target["type"] == "application"
          and target["platform"] == "macOS", "invalid XcodeGen application target")
  require(settings["INFOPLIST_FILE"] == "Dimit/Info.plist",
          "XcodeGen must use the checked-in Info.plist")
  require(target["productName"] == settings["PRODUCT_NAME"] == "DimitV2"
          and settings["PRODUCT_BUNDLE_IDENTIFIER"] == "app.dimit.v2.mac",
          "invalid product identity")
  for key in ("MARKETING_VERSION", "CURRENT_PROJECT_VERSION"):
    require(re.fullmatch(r"[0-9]+(?:\.[0-9]+){0,2}", str(settings[key])),
            f"invalid version setting: {key}")
  deployment = str(target["deploymentTarget"])
  require(str(project["options"]["deploymentTarget"]["macOS"]) == deployment
          and str(project["settings"]["base"]["MACOSX_DEPLOYMENT_TARGET"]) == deployment,
          "inconsistent deployment targets")
  expected = {
    "CFBundleName": "DimitV2", "CFBundleDisplayName": "Dimit v2",
    "CFBundlePackageType": "APPL", "LSUIElement": True,
    "LSMinimumSystemVersion": deployment, "NSPrincipalClass": "NSApplication",
    "CFBundleDevelopmentRegion": "en",
    "CFBundleExecutable": "$(EXECUTABLE_NAME)",
    "CFBundleIdentifier": "$(PRODUCT_BUNDLE_IDENTIFIER)",
    "CFBundleShortVersionString": "$(MARKETING_VERSION)",
    "CFBundleVersion": "$(CURRENT_PROJECT_VERSION)",
  }
  for key, value in expected.items():
    require(info.get(key) == value and type(info.get(key)) is type(value),
            f"source Info.plist: invalid {key}")
  if bundle is None:
    return
  built = read_plist(bundle / "Contents/Info.plist")
  expected.update({
    "CFBundleExecutable": settings["PRODUCT_NAME"],
    "CFBundleIdentifier": settings["PRODUCT_BUNDLE_IDENTIFIER"],
    "CFBundleShortVersionString": str(settings["MARKETING_VERSION"]),
    "CFBundleVersion": str(settings["CURRENT_PROJECT_VERSION"]),
  })
  for key, value in expected.items():
    require(built.get(key) == value and type(built.get(key)) is type(value),
            f"built Info.plist: invalid {key}")
  executable = bundle / "Contents/MacOS" / expected["CFBundleExecutable"]
  require(executable.is_file() and executable.stat().st_size > 0,
          f"missing bundle executable: {executable}")
  resources = bundle / "Contents/Resources"
  icon = built.get("CFBundleIconFile")
  if icon:
    require(Path(icon).name == icon, "invalid bundle icon filename")
    icon_path = resources / (icon if icon.endswith(".icns") else icon + ".icns")
    require(icon_path.is_file() and icon_path.stat().st_size > 0,
            f"missing compiled app icon: {icon_path}")
  else:
    require(built.get("CFBundleIconName") == "AppIcon"
            and (resources / "Assets.car").is_file(), "missing compiled app icon")


def validate(bundle):
  tracked = set(tracked_paths())
  for path in sorted(tracked):
    suffix = path.suffix.lower()
    if suffix not in {".yml", ".yaml", ".xml", ".plist", ".json"}:
      continue
    require(path.is_file() and not path.is_symlink(), f"missing regular file: {path}")
    print(f"Validating {path}", flush=True)
    if suffix in {".yml", ".yaml"}:
      subprocess.run(["ruby", "-ryaml", "-e", "Psych.parse_file(ARGV[0])", str(path)],
                     check=True)
    elif suffix == ".xml":
      ET.parse(path)
    elif suffix == ".plist":
      read_plist(path)
    else:
      read_json(path)
  catalog = Path("Dimit/Resources/Assets.xcassets")
  for path in sorted(tracked):
    if catalog in path.parents and path.name == "Contents.json":
      validate_manifest(path, tracked)
  # Every catalog/asset-set directory represented by tracked files needs metadata.
  for path in sorted(tracked):
    for parent in path.parents:
      if parent == catalog or (catalog in parent.parents and parent.suffix.endswith("set")):
        require(parent / "Contents.json" in tracked, f"{parent}: missing Contents.json")
  validate_icons(catalog / "AppIcon.appiconset/Contents.json", tracked)
  require(ET.parse("docs/appcast.xml").getroot().tag == "rss", "appcast must be RSS")
  validate_metadata(read_project(Path("project.yml")), read_plist(Path("Dimit/Info.plist")),
                    bundle)
  print("Configuration and resource validation passed.")


if __name__ == "__main__":
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("--bundle", type=Path, help="also validate the built DimitV2.app")
  args = parser.parse_args()
  try:
    validate(args.bundle)
  except (ValueError, OSError, KeyError, TypeError, AttributeError, ET.ParseError,
          subprocess.CalledProcessError) as error:
    sys.exit(f"Configuration validation failed: {error}")
