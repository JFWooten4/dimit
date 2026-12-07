#!/usr/bin/env python3
"""Regression fixtures for the offline website validator."""
from pathlib import Path
import runpy
import struct
import tempfile
import unittest
import zlib

validate = runpy.run_path(str(Path(__file__).with_name("validate-website.py")))["validate"]
PAGE = '<!DOCTYPE html><html lang="en"><head><title>Dimit</title></head><body><h1 id="top">Dimit</h1><a href="#top">Top</a><img src="image.png" alt="Dimit"><button>Copy</button></body></html>'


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
        self.write(PAGE)
        (self.root / "image.png").write_bytes(PNG)

    def write(self, page):
        (self.root / "index.html").write_text(page, encoding="utf-8")

    def test_valid_page(self):
        self.assertEqual(validate(self.root), [])

    def test_html_accessibility_and_links(self):
        cases = [
            (PAGE.replace("</h1>", "</h2>"), "unexpected closing tag"),
            (PAGE.replace(' lang="en"', ""), "document language"),
            (PAGE.replace(' alt="Dimit"', ""), "missing alt"),
            (PAGE.replace(">Copy<", "><"), "accessible name"),
            (PAGE.replace("#top", "#missing"), "missing fragment"),
            (PAGE.replace("image.png", "missing.png"), "missing local resource"),
            (PAGE.replace('id="top"', 'id="top" id="other"'), "duplicate attribute"),
            (PAGE.replace("<button>", '<button aria-controls="missing">'), "missing id"),
            (PAGE.replace("image.png", "../image.png"), "path escapes site"),
        ]
        for page, expected in cases:
            with self.subTest(expected=expected):
                self.write(page)
                self.assertIn(expected, "\n".join(validate(self.root)))

    def test_same_site_absolute_resource(self):
        self.write(PAGE.replace("image.png", "https://jfwooten4.github.io/dimit/image.png"))
        self.assertEqual(validate(self.root), [])

    def test_external_link_not_fetched(self):
        self.write(PAGE.replace("#top", "https://example.invalid/no-network"))
        self.assertEqual(validate(self.root), [])

    def test_corrupt_image(self):
        (self.root / "image.png").write_bytes(PNG[:-1])
        self.assertIn("PNG", "\n".join(validate(self.root)))

    def test_legacy_jpeg_and_format_mismatch(self):
        images = self.root / "images"
        images.mkdir()
        screenshot = images / "popover-off.png"
        screenshot.write_bytes(JPEG)
        self.write(PAGE.replace("image.png", "images/popover-off.png"))
        self.assertEqual(validate(self.root), [])
        screenshot.write_bytes(JPEG[:-1])
        self.assertIn("JPEG", "\n".join(validate(self.root)))
        self.write(PAGE)
        (self.root / "image.png").write_bytes(JPEG)
        self.assertIn("invalid PNG signature", "\n".join(validate(self.root)))
        (self.root / "image.jpg").write_bytes(JPEG)
        self.write(PAGE.replace("image.png", "image.jpg"))
        self.assertEqual(validate(self.root), [])

if __name__ == "__main__":
    unittest.main()
