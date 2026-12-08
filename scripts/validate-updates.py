#!/usr/bin/env python3
"""Offline consistency checks for the Sparkle update contract.

An empty feed or one advertising an older signed release is legitimate:
the marketing version can advance before the next release is published.
No signing credentials, remote downloads, or publishing are required.
"""

import argparse
import base64
from html.parser import HTMLParser
from pathlib import Path
import plistlib
import re
import runpy
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
FEED = "https://azakapro.github.io/dimit/appcast.xml"
RELEASES = "https://github.com/azakapro/dimit/releases"
BUNDLE = "app.dimit.mac"
SPARKLE = "{http://www.andymatuschak.org/xml-namespaces/sparkle}"


def require(condition, message):
  if not condition:
    raise ValueError(message)


def version_tuple(value):
  require(isinstance(value, str) and re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", value),
          "invalid marketing version")
  parts = tuple(map(int, value.split(".")))
  return parts + (0,) * (3 - len(parts))


def build_number(value):
  require(isinstance(value, str) and re.fullmatch(r"[1-9][0-9]*", value),
          "invalid positive build number")
  return int(value)


def check_update_settings(info):
  require(info.get("SUFeedURL") == FEED, "unexpected or insecure Sparkle feed URL")
  require(info.get("SUEnableAutomaticChecks") is False,
          "Sparkle automatic checks must default to off")
  require(info.get("SUAllowsAutomaticUpdates", True) is True
          or info.get("SUAllowsAutomaticUpdates") is False,
          "invalid automatic update setting")
  require(info.get("SUAutomaticallyUpdate", False) is False,
          "Sparkle automatic installation must not default to on")
  key = info.get("SUPublicEDKey")
  require(isinstance(key, str), "missing Sparkle public EdDSA key")
  decoded = base64.b64decode(key, validate=True)
  require(len(decoded) == 32 and base64.b64encode(decoded).decode() == key,
          "invalid Sparkle public EdDSA key")
  require(not info.get("SUPublicDSAKey") and not info.get("SUPublicDSAKeyFile"),
          "legacy DSA signing must not replace EdDSA")
  require(not info.get("NSAppTransportSecurity"),
          "update configuration must not weaken App Transport Security")


class Landing(HTMLParser):
  def __init__(self):
    super().__init__(convert_charrefs=True)
    self.downloads = []
    self.labels = []
    self.in_label = False

  def handle_starttag(self, tag, attrs):
    attrs = dict(attrs)
    classes = (attrs.get("class") or "").split()
    if tag == "a" and "cta" in classes:
      self.downloads.append(attrs.get("href"))
    if tag == "span" and "req" in classes:
      self.labels.append("")
      self.in_label = True

  def handle_endtag(self, tag):
    if tag == "span":
      self.in_label = False

  def handle_data(self, data):
    if self.in_label:
      self.labels[-1] += data


def check_landing(html, version):
  page = Landing()
  page.feed(html)
  page.close()
  expected = f"{RELEASES}/download/v{version}/Dimit-{version}.dmg"
  require(page.downloads == [expected] * 3, "localized download URLs must match marketing version")
  require(len(page.labels) == 3 and all(
    re.findall(r"\bv([0-9]+(?:\.[0-9]+)+)\b", label) == [version]
    for label in page.labels), "localized release labels must match marketing version")


def check_feed(path, version):
  # Reuse the website check for XML integrity, full archives, immutable URLs,
  # positive lengths, and EdDSA signature encoding rather than duplicating it.
  runpy.run_path(str(ROOT / "scripts/validate-website.py"))["check_appcast"](path)
  items = []
  for item in ET.parse(path).getroot().findall("channel/item"):
    enclosure = item.find("enclosure")
    build = item.findtext(SPARKLE + "version") or enclosure.get(SPARKLE + "version")
    release = item.findtext(SPARKLE + "shortVersionString") or enclosure.get(SPARKLE + "shortVersionString")
    items.append((build_number(build), version_tuple(release)))
  ordered = sorted(items)
  require(all(left[1] < right[1] for left, right in zip(ordered, ordered[1:])),
          "marketing versions must increase with Sparkle build numbers")
  require(not ordered or ordered[-1][1] <= version_tuple(version),
          "appcast advertises a version newer than the project")


def check_metadata(project, info, config, built=None):
  settings = project["targets"]["Dimit"]["settings"]["base"]
  require(settings.get("PRODUCT_BUNDLE_IDENTIFIER") == BUNDLE, "unexpected application bundle ID")
  require(settings.get("INFOPLIST_FILE") == "Dimit/Info.plist", "unexpected application plist")
  require(re.findall(r'^\s*static let bundleID\s*=\s*"([^"]+)"', config, re.M) == [BUNDLE],
          "Swift bundle ID differs from project")
  version = settings["MARKETING_VERSION"]
  build = str(settings["CURRENT_PROJECT_VERSION"])
  version_tuple(version)
  build_number(build)
  expected = {
    "CFBundleIdentifier": "$(PRODUCT_BUNDLE_IDENTIFIER)",
    "CFBundleShortVersionString": "$(MARKETING_VERSION)",
    "CFBundleVersion": "$(CURRENT_PROJECT_VERSION)",
  }
  for key, value in expected.items():
    require(info.get(key) == value, f"source plist must use project setting for {key}")
  require("Sparkle" in project["packages"]
          and project["packages"]["Sparkle"].get("url") == "https://github.com/sparkle-project/Sparkle"
          and {"package": "Sparkle"} in project["targets"]["Dimit"]["dependencies"],
          "application must link the configured Sparkle package")
  check_update_settings(info)
  if built is not None:
    check_update_settings(built)
    for key, value in {
      "CFBundleIdentifier": BUNDLE,
      "CFBundleShortVersionString": version,
      "CFBundleVersion": build,
      "SUFeedURL": info["SUFeedURL"],
      "SUPublicEDKey": info["SUPublicEDKey"],
      "SUEnableAutomaticChecks": False,
    }.items():
      require(built.get(key) == value, f"built application differs for {key}")
  return version


def read_plist(path):
  with path.open("rb") as stream:
    return plistlib.load(stream)


def main(bundle=None):
  project = runpy.run_path(str(ROOT / "scripts/validate-resources.py"))["read_project"](ROOT / "project.yml")
  version = check_metadata(project, read_plist(ROOT / "Dimit/Info.plist"),
                           (ROOT / "Dimit/App/Config.swift").read_text(encoding="utf-8"),
                           read_plist(bundle / "Contents/Info.plist") if bundle else None)
  check_landing((ROOT / "docs/index.html").read_text(encoding="utf-8"), version)
  check_feed(ROOT / "docs/appcast.xml", version)
  print("Sparkle update configuration and release consistency passed.")


if __name__ == "__main__":
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("--bundle", type=Path, help="also check an Xcode Release build (without version overrides)")
  try:
    main(parser.parse_args().bundle)
  except (ValueError, OSError, KeyError, TypeError, ET.ParseError) as error:
    sys.exit(f"Update validation failed: {error}")
