#!/usr/bin/env python3
"""Offline validation of the GitHub Pages source, not a deployment."""
import argparse
import base64
import binascii
from html.parser import HTMLParser
from pathlib import Path
import re
import struct
import sys
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET
import zlib

SITE = "jfwooten4.github.io"
PREFIX = "/dimit/"
SPARKLE = "{http://www.andymatuschak.org/xml-namespaces/sparkle}"
RELEASES = "https://github.com/JFWooten4/dimit/releases"
VOID = set("area base br col embed hr img input link meta param source track wbr".split())


class Page(HTMLParser):
    """Require explicit, balanced markup for this small, hand-written site."""

    def __init__(self, path, errors):
        super().__init__(convert_charrefs=True)
        self.path = path
        self.errors = errors
        self.stack = []
        self.ids = set()
        self.references = []
        self.aria = []
        self.doctype = False
        self.seen = set()
        self.title = False

    def fail(self, message):
        self.errors.append(f"{self.path}:{self.getpos()[0]}: {message}")

    def handle_decl(self, decl):
        if decl.lower() != "doctype html" or self.doctype or self.seen:
            self.fail("expected one leading HTML5 doctype")
        self.doctype = True

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if len(attrs) != len(attributes):
            self.fail(f"duplicate attribute on <{tag}>")
        if tag in {"html", "head", "body", "title"} and tag in self.seen:
            self.fail(f"duplicate <{tag}>")
        self.seen.add(tag)
        if tag == "html" and not re.fullmatch(r"[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]+)*", attrs.get("lang") or ""):
            self.fail("missing or invalid document language")
        if "lang" in attrs and not attrs["lang"]:
            self.fail("empty language attribute")
        if "id" in attrs:
            ident = attrs["id"]
            if not ident or re.search(r"\s", ident) or ident in self.ids:
                self.fail(f"empty, invalid, or duplicate id: {ident!r}")
            self.ids.add(ident)
        for attr in ("aria-labelledby", "aria-describedby", "aria-controls"):
            if attr in attrs:
                if not attrs[attr]:
                    self.fail(f"empty {attr}")
                self.aria.extend((attr, ident) for ident in (attrs[attr] or "").split())
        if tag == "img":
            if attrs.get("alt") is None:
                self.fail("image missing alt attribute")
            if not attrs.get("src"):
                self.fail("image missing src")
            if self.stack and attrs.get("alt"):
                self.stack[-1][2].append(attrs["alt"])
        if tag == "a" and not attrs.get("href"):
            self.fail("link missing href")
        if tag == "button" and any(frame[0] in {"button", "a"} for frame in self.stack):
            self.fail("nested interactive control")
        if tag == "a" and any(frame[0] in {"button", "a"} for frame in self.stack):
            self.fail("nested interactive control")
        for attr in ("href", "src", "poster"):
            if attr in attrs:
                is_image = tag == "img" or attr == "poster" or (
                    tag == "link" and "icon" in (attrs.get("rel") or "").split()
                )
                self.references.append((attrs[attr], is_image, self.getpos()[0]))
        if tag == "meta" and attrs.get("property") in {"og:image", "og:url"}:
            self.references.append((attrs.get("content"), attrs["property"] == "og:image", self.getpos()[0]))
        if tag not in VOID:
            self.stack.append((tag, attrs, []))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.fail(f"self-closing non-void element <{tag}>")
            self.handle_endtag(tag)

    def handle_data(self, data):
        if self.stack:
            self.stack[-1][2].append(data)

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1][0] != tag:
            self.fail(f"unexpected closing tag </{tag}>")
            return
        _, attrs, parts = self.stack.pop()
        content = "".join(parts).strip()
        if tag == "title":
            self.title = bool(content)
        if tag in {"button", "a"} and not (content or (attrs.get("aria-label") or "").strip() or attrs.get("aria-labelledby")):
            self.fail(f"<{tag}> has no accessible name")
        if self.stack and tag not in {"script", "style"}:
            self.stack[-1][2].append(content)

    def finish(self):
        self.close()
        if self.stack:
            self.fail("unclosed elements: " + ", ".join(frame[0] for frame in self.stack))
        if not self.doctype or not self.title or not {"html", "head", "body", "h1"} <= self.seen:
            self.fail("missing doctype, document structure, title, or primary heading")
        for attr, ident in self.aria:
            if ident not in self.ids:
                self.fail(f"{attr} references missing id {ident!r}")


def local_target(root, page, value):
    """Return the local path and fragment; never request a remote URL."""
    if not value:
        raise ValueError("empty resource URL")
    url = urlsplit(value)
    if url.scheme not in {"", "http", "https", "mailto", "tel", "data"}:
        raise ValueError(f"unsupported URL scheme: {url.scheme}")
    if url.netloc and url.hostname != SITE or url.scheme in {"mailto", "tel", "data"}:
        return None, ""
    if url.scheme and not url.netloc:
        raise ValueError("absolute HTTP URL lacks a host")
    path = unquote(url.path)
    if path.startswith("/"):
        if not path.startswith(PREFIX):
            raise ValueError(f"path outside published site: {value}")
        target = root / path[len(PREFIX):]
    elif path:
        target = page.parent / path
    else:
        target = page
    target = target.resolve()
    if not target.is_relative_to(root):
        raise ValueError(f"path escapes site: {value}")
    if target.is_dir():
        target = target / "index.html"
    if not target.is_file():
        raise ValueError(f"missing local resource: {value}")
    return target, unquote(url.fragment)


def check_png(path):
    """Check PNG signature, chunk framing/CRCs, dimensions, and image stream."""
    data = path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("invalid PNG signature")
    offset = 8
    chunks = []
    image_data = []
    while offset + 12 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, offset)
        end = offset + 12 + length
        if end > len(data):
            raise ValueError("truncated PNG chunk")
        payload = data[offset + 8:end - 4]
        crc, = struct.unpack_from(">I", data, end - 4)
        if zlib.crc32(kind + payload) != crc:
            raise ValueError("PNG chunk CRC mismatch")
        chunks.append(kind)
        if kind == b"IHDR":
            if length != 13 or not all(struct.unpack_from(">II", payload)):
                raise ValueError("invalid PNG dimensions/header")
        if kind == b"IDAT":
            image_data.append(payload)
        offset = end
        if kind == b"IEND":
            if length:
                raise ValueError("invalid PNG end chunk")
            break
    if (not chunks or chunks[0] != b"IHDR" or chunks.count(b"IHDR") != 1
            or chunks[-1] != b"IEND" or offset != len(data) or not image_data):
        raise ValueError("incomplete PNG")
    decoder = zlib.decompressobj()
    if not decoder.decompress(b"".join(image_data)) or not decoder.eof or decoder.unused_data:
        raise ValueError("invalid PNG image stream")


def check_jpeg(path):
    """Validate JPEG marker framing, frame dimensions, scans, and end marker."""
    data = path.read_bytes()
    if not data.startswith(b"\xff\xd8"):
        raise ValueError("invalid JPEG signature")
    offset = 2
    frame = scan = False
    in_scan = False
    while offset < len(data):
        if in_scan:
            offset = data.find(b"\xff", offset)
            if offset == -1:
                break
        if data[offset] != 0xff:
            raise ValueError("invalid JPEG marker framing")
        while offset < len(data) and data[offset] == 0xff:
            offset += 1
        if offset == len(data):
            break
        marker = data[offset]
        offset += 1
        if in_scan and (marker == 0 or 0xd0 <= marker <= 0xd7):
            continue
        in_scan = False
        if marker == 0xd9:
            if frame and scan and offset == len(data):
                return
            raise ValueError("incomplete JPEG or trailing data")
        if marker in {0, 0xd8} or 0xd0 <= marker <= 0xd7 or offset + 2 > len(data):
            raise ValueError("invalid JPEG marker")
        length, = struct.unpack_from(">H", data, offset)
        end = offset + length
        if length < 2 or end > len(data):
            raise ValueError("truncated JPEG segment")
        if marker in {0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7,
                      0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf}:
            if length < 8 or not all(struct.unpack_from(">HH", data, offset + 3)):
                raise ValueError("invalid JPEG frame dimensions")
            frame = True
        if marker == 0xda:
            if not frame or length < 6:
                raise ValueError("invalid JPEG scan")
            scan = in_scan = True
        offset = end
    raise ValueError("missing JPEG end marker")


def check_image(root, target):
    # The two original screenshots are JPEGs with historical .png URLs.
    # Keep those URLs/content unchanged; reject format mismatches elsewhere.
    legacy = {"images/popover-off.png", "images/popover-on.png"}
    suffix = target.suffix.lower()
    if suffix in {".jpg", ".jpeg"}:
        check_jpeg(target)
    elif suffix == ".png":
        if target.relative_to(root).as_posix() in legacy:
            with target.open("rb") as stream:
                if stream.read(2) == b"\xff\xd8":
                    check_jpeg(target)
                    return
        check_png(target)
    else:
        raise ValueError(f"unsupported local image format: {target.name}")


def check_appcast(path):
    data = path.read_bytes()
    if re.search(rb"<!\s*(?:DOCTYPE|ENTITY)\b", data, re.I):
        raise ValueError("appcast must not contain a DTD or entity declaration")
    root = ET.fromstring(data)
    channels = root.findall("channel")
    if root.tag != "rss" or root.get("version") != "2.0" or len(channels) != 1:
        raise ValueError("expected RSS 2.0 with one channel")
    channel = channels[0]
    for field in ("title", "link", "description"):
        if len(channel.findall(field)) != 1 or not (channel.findtext(field) or "").strip():
            raise ValueError(f"missing or duplicate channel {field}")
    if channel.findtext("link") != RELEASES:
        raise ValueError("unexpected channel release URL")
    builds = set()
    versions = set()
    for item in channel.findall("item"):
        enclosures = item.findall("enclosure")
        if len(enclosures) != 1 or item.find(SPARKLE + "deltas") is not None:
            raise ValueError("expected one full archive and no deltas per item")
        enclosure = enclosures[0]

        def field(name):
            elements = item.findall(SPARKLE + name)
            attribute = enclosure.get(SPARKLE + name)
            if len(elements) > 1 or (elements and attribute is not None and elements[0].text != attribute):
                raise ValueError(f"conflicting Sparkle {name}")
            return (elements[0].text if elements else attribute) or ""

        build = field("version")
        version = field("shortVersionString")
        if not re.fullmatch(r"[0-9]+", build) or not re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", version):
            raise ValueError("invalid Sparkle version/build")
        if int(build) in builds or version in versions:
            raise ValueError("duplicate Sparkle build or release version")
        builds.add(int(build))
        versions.add(version)
        expected = f"{RELEASES}/download/v{version}/DimitV2-{version}.zip"
        if enclosure.get("url") != expected:
            raise ValueError(f"expected immutable archive URL: {expected}")
        length = enclosure.get("length", "")
        if not re.fullmatch(r"[0-9]+", length) or int(length) <= 0:
            raise ValueError("invalid enclosure length")
        signature = enclosure.get(SPARKLE + "edSignature", "")
        if len(base64.b64decode(signature, validate=True)) != 64:
            raise ValueError("missing or invalid EdDSA signature")


def validate(root):
    root = root.resolve()
    errors = []
    pages = {}
    for path in sorted(root.rglob("*.html")):
        parser = Page(path.relative_to(root), errors)
        try:
            parser.feed(path.read_text(encoding="utf-8"))
            parser.finish()
            pages[path.resolve()] = parser
        except (ValueError, OSError) as error:
            errors.append(f"{path}: {error}")
    if root / "index.html" not in pages:
        errors.append("missing landing page index.html")
    checked_images = set()
    for path, page in pages.items():
        for value, is_image, line in page.references:
            try:
                target, fragment = local_target(root, path, value)
                if target is None:
                    continue
                if fragment and target in pages and fragment not in pages[target].ids:
                    raise ValueError(f"missing fragment: {value}")
                if is_image and target not in checked_images:
                    check_image(root, target)
                    checked_images.add(target)
            except (ValueError, OSError, zlib.error) as error:
                errors.append(f"{page.path}:{line}: {error}")
    try:
        check_appcast(root / "appcast.xml")
    except (ValueError, OSError, ET.ParseError, binascii.Error) as error:
        errors.append(f"appcast.xml: {error}")
    return errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path,
                        default=Path(__file__).resolve().parents[1] / "docs")
    errors = validate(parser.parse_args().root)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        sys.exit(1)
    print("Website and appcast validation passed.")
