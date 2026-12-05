"""Regression tests for update configuration and release consistency."""
import base64
import copy
from pathlib import Path
import runpy
import tempfile
import unittest

check = runpy.run_path(str(Path(__file__).with_name("validate-updates.py")))
KEY = base64.b64encode(bytes(range(32))).decode()
INFO = {
  "SUFeedURL": check["FEED"],
  "SUPublicEDKey": KEY,
  "SUEnableAutomaticChecks": False,
  "CFBundleIdentifier": "$(PRODUCT_BUNDLE_IDENTIFIER)",
  "CFBundleShortVersionString": "$(MARKETING_VERSION)",
  "CFBundleVersion": "$(CURRENT_PROJECT_VERSION)",
}
PROJECT = {
  "targets": {"Dimit": {
    "settings": {"base": {
      "PRODUCT_BUNDLE_IDENTIFIER": check["BUNDLE"], "INFOPLIST_FILE": "Dimit/Info.plist",
      "MARKETING_VERSION": "0.6", "CURRENT_PROJECT_VERSION": "1",
    }},
    "dependencies": [{"package": "Sparkle"}],
  }},
  "packages": {"Sparkle": {"url": "https://github.com/sparkle-project/Sparkle"}},
}
CONFIG = '    static let bundleID = "app.dimit.mac"'
SIGNATURE = base64.b64encode(bytes(64)).decode()


def entry(version, build):
  return (f'<item><sparkle:version>{build}</sparkle:version>'
          f'<sparkle:shortVersionString>{version}</sparkle:shortVersionString>'
          f'<enclosure url="{check["RELEASES"]}/download/v{version}/Dimit-{version}.zip" '
          f'length="100" sparkle:edSignature="{SIGNATURE}" /></item>')


class UpdateTests(unittest.TestCase):
  def test_valid_metadata(self):
    self.assertEqual(check["check_metadata"](PROJECT, INFO, CONFIG), "0.6")

  def test_insecure_settings(self):
    for key, value in (
      ("SUFeedURL", "http://azakapro.github.io/dimit/appcast.xml"),
      ("SUFeedURL", "https://example.com/appcast.xml"),
      ("SUPublicEDKey", "invalid"),
      ("SUEnableAutomaticChecks", True),
      ("SUAutomaticallyUpdate", True),
      ("NSAppTransportSecurity", {"NSAllowsArbitraryLoads": True}),
      ("SUPublicDSAKeyFile", "legacy.pem"),
    ):
      with self.subTest(key=key, value=value), self.assertRaises(ValueError):
        check["check_update_settings"]({**INFO, key: value})

  def test_bundle_drift(self):
    with self.assertRaises(ValueError):
      check["check_metadata"](PROJECT, INFO, CONFIG.replace("app.dimit.mac", "app.other"))
    project = copy.deepcopy(PROJECT)
    project["targets"]["Dimit"]["settings"]["base"]["PRODUCT_BUNDLE_IDENTIFIER"] = "app.other"
    with self.assertRaises(ValueError):
      check["check_metadata"](project, INFO, CONFIG)
    built = {**INFO, "CFBundleIdentifier": check["BUNDLE"],
             "CFBundleShortVersionString": "0.6", "CFBundleVersion": "1"}
    check["check_metadata"](PROJECT, INFO, CONFIG, built)
    for key, value in (("CFBundleVersion", "2"), ("CFBundleShortVersionString", "0.7"),
                       ("SUPublicEDKey", base64.b64encode(bytes(32)).decode())):
      with self.subTest(key=key), self.assertRaises(ValueError):
        check["check_metadata"](PROJECT, INFO, CONFIG, {**built, key: value})

  def test_landing(self):
    html = (f'<a class="cta" href="{check["RELEASES"]}/download/v0.6/Dimit-0.6.dmg">Download</a>'
            '<span class="req">v0.6 beta</span>') * 3
    check["check_landing"](html, "0.6")
    for stale in (html.replace("v0.6 beta", "v0.5 beta", 1),
                  html.replace("Dimit-0.6.dmg", "Dimit-0.5.dmg", 1)):
      with self.assertRaises(ValueError):
        check["check_landing"](stale, "0.6")

  def test_feed(self):
    with tempfile.TemporaryDirectory() as directory:
      path = Path(directory) / "appcast.xml"
      for items, valid in (
        ("", True), (entry("0.5", "100"), True),
        (entry("0.6", "200") + entry("0.5", "100"), True),
        (entry("0.7", "200"), False),
        (entry("0.6", "100") + entry("0.5", "200"), False),
        (entry("0.5", "0"), False),
        (entry("0.5", "100").replace("https://", "http://"), False),
      ):
        path.write_text(f'<rss version="2.0" xmlns:sparkle="{check["SPARKLE"][1:-1]}">'
                        f'<channel><title>Dimit</title><link>{check["RELEASES"]}</link>'
                        f'<description>Updates</description>{items}</channel></rss>')
        with self.subTest(items=items):
          if valid:
            check["check_feed"](path, "0.6")
          else:
            with self.assertRaises(ValueError):
              check["check_feed"](path, "0.6")


if __name__ == "__main__":
  unittest.main()
