#!/usr/bin/env python3
"""Verify Dimit's license texts, dependency notices, and packaged resources."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
ROOT_LICENSES = {
    "LICENSE": "ca9b05510c243996cedb25e35b8ae9ddf0ac7188",
    "LICENSE-base": "26ec0503e9aca8ca288bddc9229865f6a907b6a7",
}
# Reviewed permissive licenses for the currently distributed dependencies.
# A new expression requires explicit review, not automatic approval.
APPROVED = {"MIT", "MIT AND BSD-2-Clause AND Zlib"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def blob_id(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def verify_text(path, expected):
    require(path.is_file() and not path.is_symlink(), f"Missing notice: {path}")
    require(blob_id(path.read_bytes()) == expected,
            f"License text changed: {path}; review the full upstream notice")


def normalize_location(value):
    return value.rstrip("/").removesuffix(".git").lower()


def load_manifest(root):
    manifest = json.loads((root / "Licenses/manifest.json").read_text())
    require(isinstance(manifest, dict) and manifest, "Empty license inventory")
    names = set()
    for identity, entry in manifest.items():
        require(identity == entry["name"].lower(), f"Invalid identity: {identity}")
        require(entry["license"] in APPROVED,
                f"{identity}: unreviewed license expression {entry['license']}")
        for key in ("notice", "checkoutNotice"):
            value = entry[key]
            require(value not in ("", ".", "..") and Path(value).name == value,
                    f"{identity}: invalid notice path")
        require(entry["notice"] not in names, "Duplicate third-party notice")
        names.add(entry["notice"])
    return manifest


def verify_sources(root, manifest):
    for name, expected in ROOT_LICENSES.items():
        verify_text(root / name, expected)
    directory = root / "Licenses"
    expected_names = {"NOTICE.md", "manifest.json"}
    notice = (directory / "NOTICE.md").read_text()
    for value in ("AGPL-3.0", "Copyright (c) 2026 Azizullo Temirov",
                  "LICENSE-base", "https://github.com/JFWooten4/dimit",
                  "https://github.com/azakapro/dimit"):
        require(value in notice, f"Missing attribution: {value}")
    for identity, entry in sorted(manifest.items()):
        expected_names.add(entry["notice"])
        verify_text(directory / entry["notice"], entry["blob"])
        for value in (entry["name"], entry["version"], entry["notice"], entry["location"]):
            require(value in notice, f"{identity}: missing attribution {value}")
        print(f"{entry['name']} {entry['version']}: {entry['license']} — compatible (reviewed)")
    require({path.name for path in directory.iterdir()} == expected_names,
            "Uninventoried or missing files in Licenses/")


def verify_project(project, manifest):
    packages = project.get("packages", {})
    require(set(packages) == {entry["name"] for entry in manifest.values()},
            "Declared Swift package inventory differs from license manifest")
    for identity, entry in manifest.items():
        package = packages[entry["name"]]
        require(normalize_location(package.get("url", "")) ==
                normalize_location(entry["location"]), f"{identity}: package URL changed")
        require(str(package.get("exactVersion", "")) == entry["version"],
                f"{identity}: exact package version changed; review its license")


def verify_pins(resolved, manifest):
    require(resolved.get("version") in (2, 3), "Unsupported Package.resolved schema")
    pins = resolved["pins"]
    by_identity = {pin["identity"].lower(): pin for pin in pins}
    require(len(by_identity) == len(pins), "Duplicate resolved package identity")
    require(set(by_identity) == set(manifest),
            f"Resolved inventory differs: unreviewed={sorted(set(by_identity) - set(manifest))}, "
            f"missing={sorted(set(manifest) - set(by_identity))}")
    for identity, pin in by_identity.items():
        entry = manifest[identity]
        require(pin.get("kind") == "remoteSourceControl", f"{identity}: unexpected package kind")
        require(normalize_location(pin["location"]) == normalize_location(entry["location"]),
                f"{identity}: resolved URL changed")
        require(pin["state"].get("version") == entry["version"],
                f"{identity}: resolved version changed")
        require(bool(pin["state"].get("revision")), f"{identity}: missing resolved revision")
    return by_identity


def verify_checkouts(checkouts, pins, manifest):
    directories = {path.name.lower(): path for path in checkouts.iterdir() if path.is_dir()}
    for identity, entry in manifest.items():
        require(identity in directories, f"{identity}: checkout missing")
        checkout = directories[identity]
        revision = subprocess.check_output(
            ["git", "-C", str(checkout), "rev-parse", "HEAD"], text=True).strip()
        require(revision == pins[identity]["state"]["revision"],
                f"{identity}: checkout differs from resolved revision")
        verify_text(checkout / entry["checkoutNotice"], entry["blob"])


def verify_bundle(root, bundle, manifest):
    resources = bundle / "Contents/Resources"
    for name, expected in ROOT_LICENSES.items():
        verify_text(resources / name, expected)
    directory = resources / "Licenses"
    names = {"NOTICE.md", "manifest.json"} | {entry["notice"] for entry in manifest.values()}
    for name in sorted(names):
        source = root / "Licenses" / name
        packaged = directory / name
        require(packaged.is_file() and not packaged.is_symlink(),
                f"Missing packaged notice: {packaged}")
        require(source.read_bytes() == packaged.read_bytes(),
                f"Packaged notice differs: {packaged}")
    require({path.name for path in directory.iterdir()} == names,
            "Packaged license directory differs from source inventory")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resolved", type=Path)
    parser.add_argument("--checkouts", type=Path)
    parser.add_argument("--bundle", type=Path)
    args = parser.parse_args()
    require(bool(args.resolved) == bool(args.checkouts),
            "Supply --resolved and --checkouts together")
    manifest = load_manifest(ROOT)
    verify_sources(ROOT, manifest)
    if args.bundle:
        verify_bundle(ROOT, args.bundle, manifest)
    else:
        require(not (ROOT / "Package.swift").exists(),
                "New root Swift package requires license inventory support")
        project = json.loads(subprocess.check_output(
            ["ruby", "-ryaml", "-rjson", "-e",
             "puts JSON.generate(YAML.safe_load(File.read(ARGV.fetch(0))))",
             str(ROOT / "project.yml")], text=True))
        verify_project(project, manifest)
    if args.resolved:
        pins = verify_pins(json.loads(args.resolved.read_text()), manifest)
        verify_checkouts(args.checkouts, pins, manifest)
    print("License and attribution checks passed")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        print(f"License compliance: {error}", file=sys.stderr)
        sys.exit(1)
