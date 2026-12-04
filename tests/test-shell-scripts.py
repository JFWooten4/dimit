"""Exercise real shell entry points in disposable repositories with fake tools.

Run on Linux or macOS. On Linux, redirect only the absolute PlistBuddy path
in the disposable copy to a fixture implementation; macOS uses the real tool.
Native packaging and launch are covered separately by release-packaging.yml.
No signing, keychain access, uploads, or Finder automation are performed here.
"""
import base64
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SPARKLE = "http://www.andymatuschak.org/xml-namespaces/sparkle"
PUBLIC_KEY = base64.b64encode(b"p" * 32).decode()


class ShellScripts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="dimit scripts ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        scripts = self.root / "scripts"
        scripts.mkdir()
        for script in (ROOT / "scripts").glob("*.sh"):
            shutil.copy2(script, scripts)
        shutil.copy2(ROOT / "scripts/render_dmg_background.swift", scripts)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        # The production library uses an absolute macOS tool path. Only in
        # the disposable Linux fixture, redirect it to an equivalent reader.
        if not Path("/usr/libexec/PlistBuddy").is_file():
            library = scripts / "lib.sh"
            source = library.read_text(encoding="utf-8")
            self.assertIn("/usr/libexec/PlistBuddy", source)
            library.write_text(source.replace("/usr/libexec/PlistBuddy", "PlistBuddy"), encoding="utf-8")
            buddy = self.bin / "PlistBuddy"
            buddy.write_text(
                "#!/usr/bin/python3\n"
                "import plistlib, sys\n"
                "assert len(sys.argv) == 4 and sys.argv[1] == '-c'\n"
                "command, key = sys.argv[2].split(' :', 1)\n"
                "assert command == 'Print'\n"
                "with open(sys.argv[3], 'rb') as stream:\n"
                "    print(plistlib.load(stream)[key])\n",
                encoding="utf-8",
            )
            buddy.chmod(0o755)
        self.log = self.root / "calls"
        self.log.touch()
        self.home = self.root / "home"
        self.home.mkdir()
        self.env = {
            "PATH": f"{self.bin}:/usr/bin:/bin:/usr/sbin:/sbin",
            "HOME": str(self.home),
            "LANG": "en_US.UTF-8",
            "MOCK_LOG": str(self.log),
            "MOCK_BIN": str(self.bin),
            "DIMIT_BUILD_NUMBER": "202612040001",
        }
        # Fail closed if a test unexpectedly reaches a platform/release tool.
        for name in ("brew", "xcodebuild", "codesign", "ditto", "xcrun",
                     "hdiutil", "osascript", "swift", "pgrep", "spctl", "lipo"):
            self.mock(name, "exit 97")
        self.mock("xcodegen", "exit 0")
        self.out = self.root / "build/release"
        self.app = self.out / "DimitV2.app"
        self.zip = self.out / "DimitV2-1.2.zip"
        self.feed = self.root / "docs/appcast.xml"

    def mock(self, name, body, directory=None):
        path = (directory or self.bin) / name
        path.write_text(
            '#!/bin/bash\nset -eu\n'
            'printf "%s" "' + name + '" >> "$MOCK_LOG"\n'
            'printf " <%s>" "$@" >> "$MOCK_LOG"\n'
            'printf "\\n" >> "$MOCK_LOG"\n' + body + '\n',
            encoding="utf-8",
        )
        path.chmod(0o755)
        return path

    def run_script(self, name, *args):
        return subprocess.run(
            ["/bin/bash", str(self.root / "scripts" / name), *args],
            cwd=self.home, env=self.env, capture_output=True, text=True,
            timeout=15,
        )

    def assert_failure(self, result, message=None, status=None):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        if status is not None:
            self.assertEqual(result.returncode, status, result.stderr)
        if message is not None:
            self.assertIn(message, result.stderr + result.stdout)

    def calls(self):
        return self.log.read_text().splitlines()

    def fixture_app(self, version="1.2", build="202612040001"):
        contents = self.app / "Contents"
        contents.mkdir(parents=True, exist_ok=True)
        (contents / "Info.plist").write_bytes(plistlib.dumps({
            "CFBundleShortVersionString": version,
            "CFBundleVersion": build,
            "SUPublicEDKey": PUBLIC_KEY,
        }))

    def signature(self, developer=True, runtime=True, entitlements=False):
        authority = "Authority=Developer ID Application: Fixture" if developer else "Signature=adhoc"
        flags = "flags=0x10000(runtime)" if runtime else "flags=0x2(adhoc)"
        ent = "echo '<key>fixture</key>'" if entitlements else ":"
        self.mock("codesign", f'''
case "$1" in
  -dvv) printf '%s\n' '{authority}' '{flags}' >&2 ;;
  -d) {ent} ;;
  --verify) : ;;
  *) exit 98 ;;
esac
''')

    def test_bootstrap_repeated_generation_without_install(self):
        for _ in range(2):
            result = self.run_script("bootstrap.sh")
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), ["xcodegen <generate>"] * 2)

    def test_bootstrap_installs_only_when_missing(self):
        (self.bin / "xcodegen").rename(self.bin / "xcodegen-template")
        self.mock("brew", 'test "$*" = "install xcodegen"\ncp "$MOCK_BIN/xcodegen-template" "$MOCK_BIN/xcodegen"')
        for _ in range(2):
            result = self.run_script("bootstrap.sh")
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [
            "brew <install> <xcodegen>", "xcodegen <generate>", "xcodegen <generate>",
        ])

    def test_bootstrap_install_failure_stops_generation(self):
        (self.bin / "xcodegen").unlink()
        self.mock("brew", "exit 23")
        self.assert_failure(self.run_script("bootstrap.sh"), status=23)
        self.assertEqual(self.calls(), ["brew <install> <xcodegen>"])

    def test_build_failure_is_propagated_before_packaging(self):
        self.mock("xcodebuild", "exit 42")
        self.assert_failure(self.run_script("build.sh"), status=42)
        calls = self.calls()
        self.assertEqual(calls[0], "xcodegen <generate>")
        self.assertEqual(len(calls), 2)
        self.assertIn("xcodebuild <build>", calls[1])
        self.assertIn("<ARCHS=arm64 x86_64>", calls[1])
        self.assertIn("<CURRENT_PROJECT_VERSION=202612040001>", calls[1])
        self.assertIn("<CODE_SIGN_IDENTITY=->", calls[1])
        self.assertIn("<ENABLE_HARDENED_RUNTIME=NO>", calls[1])

    def test_build_signed_mode_requires_team(self):
        self.env["DIMIT_SIGN_IDENTITY"] = "Developer ID Application: Fixture"
        self.assert_failure(self.run_script("build.sh"), "DIMIT_TEAM_ID")
        self.assertEqual(self.calls(), ["xcodegen <generate>"])

    def test_build_signed_archive_arguments_and_failure(self):
        self.env.update(DIMIT_SIGN_IDENTITY="Developer ID Application: Fixture",
                        DIMIT_TEAM_ID="FAKETEAM")
        self.mock("xcodebuild", "exit 42")
        self.assert_failure(self.run_script("build.sh"), status=42)
        calls = self.calls()
        self.assertEqual(len(calls), 2)
        self.assertIn("xcodebuild <archive>", calls[1])
        self.assertIn("<CODE_SIGN_STYLE=Manual>", calls[1])
        self.assertIn("<DEVELOPMENT_TEAM=FAKETEAM>", calls[1])
        self.assertNotIn("ENABLE_HARDENED_RUNTIME=NO", calls[1])

    def test_packaging_missing_app_stops_before_native_tools(self):
        self.assert_failure(self.run_script("build_dmg.sh"), "no app at")
        self.assertEqual(self.calls(), [])

    def test_packaging_renderer_failure_stops_before_image_creation(self):
        self.fixture_app()
        self.mock("swift", "exit 31")
        self.assert_failure(self.run_script("build_dmg.sh"), status=31)
        self.assertEqual(self.calls(), [
            "swift <scripts/render_dmg_background.swift> <build/release/dmgroot/.background/dmg-background.png>",
        ])
        stage = self.out / "dmgroot"
        self.assertEqual(os.readlink(stage / "Applications"), "/Applications")
        self.assertTrue((stage / "DimitV2.app/Contents/Info.plist").is_file())

    def test_notarize_rejects_adhoc_without_credentials(self):
        self.fixture_app()
        self.signature(developer=False, runtime=False)
        self.assert_failure(self.run_script("notarize.sh"), "not Developer-ID signed")
        self.assertEqual(len(self.calls()), 1)
        self.assertTrue(self.calls()[0].startswith("codesign <-dvv>"))

    def test_notarize_checks_credentials_before_upload(self):
        self.fixture_app()
        self.signature()
        self.env["DIMIT_NOTARY_PROFILE"] = "fixture-only"
        self.assert_failure(self.run_script("notarize.sh"), "no notarytool credentials")
        self.assertEqual(self.calls()[-1], "xcrun <notarytool> <history> <--keychain-profile> <fixture-only>")
        self.assertEqual(len(self.calls()), 2)

    def test_notarize_failed_submission_does_not_staple_or_package(self):
        self.fixture_app()
        self.signature()
        self.mock("ditto", 'touch "$5"')
        self.mock("xcrun", '''
case "$2" in
  history) exit 0 ;;
  submit) exit 37 ;;
  *) exit 98 ;;
esac
''')
        self.assert_failure(self.run_script("notarize.sh"), status=37)
        self.assertEqual(len(self.calls()), 4)
        self.assertIn("xcrun <notarytool> <submit>", self.calls()[-1])
        self.assertFalse(self.zip.exists())

    def test_signature_modes_and_entitlements(self):
        for developer, runtime, entitlements, mode, expected in [
            (True, True, False, "developer-id", 0),
            (True, False, False, "developer-id", 1),
            (False, False, False, "adhoc", 0),
            (False, True, False, "adhoc", 1),
            (True, True, True, "developer-id", 1),
            (True, True, False, "unknown", 1),
        ]:
            with self.subTest(mode=mode, runtime=runtime, entitlements=entitlements):
                self.signature(developer, runtime, entitlements)
                result = subprocess.run(
                    ["/bin/bash", "-c",
                     'set -euo pipefail; source scripts/lib.sh; assert_release_signature "$APP" "$1"',
                     "fixture", mode], cwd=self.root, env=self.env,
                    capture_output=True, text=True, timeout=10,
                )
                self.assertEqual(result.returncode, expected, result.stderr)

    def test_appcast_rejects_invalid_metadata_and_missing_archive(self):
        for version, build, error in [
            ("bad", "123", "invalid release version"),
            ("1.2", "bad", "invalid build number"),
            ("1.2", "123", "missing build/release/DimitV2-1.2.zip"),
        ]:
            with self.subTest(version=version, build=build):
                self.fixture_app(version, build)
                self.assert_failure(self.run_script("make_appcast.sh"), error)
        self.assertEqual(self.calls(), [])
        self.assertFalse(self.feed.exists())

    def test_appcast_rejects_adhoc(self):
        self.fixture_app()
        self.zip.write_bytes(b"fixture archive")
        self.signature(developer=False, runtime=False)
        self.assert_failure(self.run_script("make_appcast.sh"), "not Developer-ID signed")
        self.assertFalse(self.feed.exists())

    def setup_appcast(self, valid_signature):
        self.fixture_app()
        self.signature()
        self.zip.write_bytes(b"fixture archive")
        self.feed.parent.mkdir()
        self.feed.write_text("<rss><channel/></rss>", encoding="utf-8")
        self.mock("ditto", 'test "$1" = "-x"; cp -R build/release/DimitV2.app "$4/"')
        bin_dir = self.out / "DerivedData/SourcePackages/artifacts/sparkle/Sparkle/bin"
        bin_dir.mkdir(parents=True)
        root = ET.Element("rss")
        item = ET.SubElement(ET.SubElement(root, "channel"), "item")
        ET.SubElement(item, f"{{{SPARKLE}}}version").text = "202612040001"
        ET.SubElement(item, f"{{{SPARKLE}}}shortVersionString").text = "1.2"
        ET.SubElement(item, "enclosure", {
            "url": "https://github.com/JFWooten4/dimit/releases/download/v1.2/DimitV2-1.2.zip",
            "length": str(self.zip.stat().st_size),
            f"{{{SPARKLE}}}edSignature": base64.b64encode(b"x" * 64).decode() if valid_signature else "",
        })
        generated = self.root / "generated.xml"
        generated.write_bytes(ET.tostring(root))
        self.env["MOCK_GENERATED"] = str(generated)
        self.mock("generate_appcast", 'for arg in "$@"; do directory="$arg"; done\ncp "$MOCK_GENERATED" "$directory/appcast.xml"', bin_dir)
        self.mock("generate_keys", f'test "$*" = "--account dimit-v2 -p"; echo "{PUBLIC_KEY}"', bin_dir)
        self.mock("sign_update", 'test "$1" = "--verify"', bin_dir)
        return generated

    def test_appcast_rejects_a_different_signing_key(self):
        self.setup_appcast(True)
        info = self.app / "Contents/Info.plist"
        metadata = plistlib.loads(info.read_bytes())
        metadata["SUPublicEDKey"] = ""
        info.write_bytes(plistlib.dumps(metadata))
        original = self.feed.read_bytes()
        self.assert_failure(self.run_script("make_appcast.sh"), "rebuild with DIMIT_SPARKLE_PUBLIC_KEY")
        self.assertEqual(self.feed.read_bytes(), original)
        self.assertFalse(any(call.startswith("generate_appcast ") for call in self.calls()))

    def test_appcast_rejects_unsigned_feed_atomically(self):
        self.setup_appcast(False)
        original = self.feed.read_bytes()
        self.assert_failure(self.run_script("make_appcast.sh"), "appcast validation failed")
        self.assertEqual(self.feed.read_bytes(), original)
        self.assertFalse(any(call.startswith("sign_update ") for call in self.calls()))
        self.assertEqual(list(self.feed.parent.glob(".appcast.*")), [])

    def test_appcast_valid_feed_is_verified_and_replaced(self):
        generated = self.setup_appcast(True)
        result = self.run_script("make_appcast.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.feed.read_bytes(), generated.read_bytes())
        self.assertTrue(self.calls()[-1].startswith("sign_update <--verify> <--account> <dimit-v2>"))
        self.assertEqual(list(self.feed.parent.glob(".appcast.*")), [])


if __name__ == "__main__":
    unittest.main()
