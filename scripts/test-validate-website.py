#!/usr/bin/env python3
"""Regression fixtures for the offline website validator."""
import base64
from pathlib import Path
import runpy
import struct
import tempfile
import unittest
import zlib

validate = runpy.run_path(str(Path(__file__).with_name("validate-website.py")))["validate"]
PAGE = '<!DOCTYPE html><html lang="en"><head><title>Dimiit v2</title></head><body><h1 id="top">Dimiit v2</h1><a href="#top">Top</a><img src="image.png" alt="Dimiit v2"><button>Copy</button></body></html>'
FEED = '<rss version="2.0" xmlns:sparkle="http://www.andymatuschak.org/xml-namespaces/sparkle"><channel><title>Dimiit v2</title><link>https://github.com/JFWooten4/dimit/releases</link><description>Updates</description>{}</channel></rss>'
SIGNATURE = base64.b64encode(bytes(64)).decode()
ITEM = f'<item><sparkle:version>1</sparkle:version><sparkle:shortVersionString>1.0</sparkle:shortVersionString><enclosure url="https://github.com/JFWooten4/dimit/releases/download/v1.0/Dimiit-1.0.zip" length="42" sparkle:edSignature="{SIGNATURE}"/></item>'


def chunk(kind, content):
    return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content))


PNG = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
       + chunk(b"IDAT", zlib.compress(b"\x00\xff")) + chunk(b"IEND", b""))


# Minimal marker-framing fixture (not a decoded photograph).
JPEG = (b"\xff\xd8\xff\xc0\x00\x0b\x08\x00\x01\x00\x01\x01\x01\x11\x00"
        b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00\x12\xff\x00\xff\xd9")


class WebsiteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.write(PAGE, FEED.format(""))
        (self.root / "image.png").write_bytes(PNG)

    def write(self, page, feed):
        (self.root / "index.html").write_text(page, encoding="utf-8")
        (self.root / "appcast.xml").write_text(feed, encoding="utf-8")

    def test_valid_empty_and_signed_feed(self):
        self.assertEqual(validate(self.root), [])
        self.write(PAGE, FEED.format(ITEM))
        self.assertEqual(validate(self.root), [])

    def test_html_accessibility_and_links(self):
        cases = [
            (PAGE.replace("</h1>", "</h2>"), "unexpected closing tag"),
            (PAGE.replace(' lang="en"', ""), "document language"),
            (PAGE.replace(' alt="Dimiit v2"', ""), "missing alt"),
            (PAGE.replace(">Copy<", "><"), "accessible name"),
            (PAGE.replace("#top", "#missing"), "missing fragment"),
            (PAGE.replace("image.png", "missing.png"), "missing local resource"),
            (PAGE.replace('id="top"', 'id="top" id="other"'), "duplicate attribute"),
            (PAGE.replace("<button>", '<button aria-controls="missing">'), "missing id"),
            (PAGE.replace("image.png", "../image.png"), "path escapes site"),
        ]
        for page, expected in cases:
            with self.subTest(expected=expected):
                self.write(page, FEED.format(""))
                self.assertIn(expected, "\n".join(validate(self.root)))

    def test_same_site_absolute_resource(self):
        self.write(PAGE.replace("image.png", "https://jfwooten4.github.io/dimit/image.png"), FEED.format(""))
        self.assertEqual(validate(self.root), [])

    def test_external_link_not_fetched(self):
        self.write(PAGE.replace("#top", "https://example.invalid/no-network"), FEED.format(""))
        self.assertEqual(validate(self.root), [])

    def test_corrupt_image(self):
        (self.root / "image.png").write_bytes(PNG[:-1])
        self.assertIn("PNG", "\n".join(validate(self.root)))

    def test_legacy_jpeg_and_format_mismatch(self):
        images = self.root / "images"
        images.mkdir()
        screenshot = images / "popover-off.png"
        screenshot.write_bytes(JPEG)
        self.write(PAGE.replace("image.png", "images/popover-off.png"), FEED.format(""))
        self.assertEqual(validate(self.root), [])
        screenshot.write_bytes(JPEG[:-1])
        self.assertIn("JPEG", "\n".join(validate(self.root)))
        self.write(PAGE, FEED.format(""))
        (self.root / "image.png").write_bytes(JPEG)
        self.assertIn("invalid PNG signature", "\n".join(validate(self.root)))
        (self.root / "image.jpg").write_bytes(JPEG)
        self.write(PAGE.replace("image.png", "image.jpg"), FEED.format(""))
        self.assertEqual(validate(self.root), [])

    def test_bad_appcasts(self):
        cases = [
            (FEED.format(ITEM)[:-1], "appcast.xml"),
            (FEED.format(ITEM + ITEM), "duplicate Sparkle"),
            (FEED.format(ITEM.replace('length="42"', 'length="0"')), "enclosure length"),
            (FEED.format(ITEM.replace(SIGNATURE, "AAAA")), "EdDSA signature"),
            (FEED.format(ITEM.replace("Dimiit-1.0.zip", "latest.zip")), "immutable archive URL"),
            (FEED.format(ITEM.replace("<sparkle:version>1", "<sparkle:version>abc")), "version/build"),
            ("<!DOCTYPE rss>" + FEED.format(""), "DTD"),
        ]
        for feed, expected in cases:
            with self.subTest(expected=expected):
                self.write(PAGE, feed)
                self.assertIn(expected, "\n".join(validate(self.root)))


if __name__ == "__main__":
    unittest.main()
