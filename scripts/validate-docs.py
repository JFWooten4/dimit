"""Validate tracked documentation links and shared product metadata."""

import argparse
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
import re
import subprocess
import tempfile
import unicodedata
import unittest
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

from markdown_it import MarkdownIt
import yaml


MARKDOWN = MarkdownIt("commonmark").enable("table")
ORIGINAL_WEBSITE = "https://azakapro.github.io/dimit/"


class HTMLReferences(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.anchors = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        for key in ("href", "src"):
            if attrs.get(key):
                self.links.append(attrs[key])
        if attrs.get("id"):
            self.anchors.add(attrs["id"])
        if tag == "a" and attrs.get("name"):
            self.anchors.add(attrs["name"])


def slug(value):
    return "".join(
        "-" if char == " " else char
        for char in value.lower()
        if char in " -_" or unicodedata.category(char)[0] in "LMN"
    )


def document(path, content):
    html = HTMLReferences()
    headings = set()
    counts = Counter()
    if path.suffix.lower() == ".html":
        html.feed(content)
        return html.links, html.anchors

    tokens = MARKDOWN.parse(content)
    for index, token in enumerate(tokens):
        if token.type == "heading_open":
            children = tokens[index + 1].children or []
            title = "".join(
                child.content
                for child in children
                if child.type in ("text", "code_inline", "image")
            )
            base = slug(title)
            anchor = base
            while anchor in headings:
                counts[base] += 1
                anchor = f"{base}-{counts[base]}"
            headings.add(anchor)
        if token.type == "html_block":
            html.feed(token.content)
        for child in token.children or []:
            if child.type == "html_inline":
                html.feed(child.content)
            if child.type in ("link_open", "image"):
                target = child.attrGet("href" if child.type == "link_open" else "src")
                if target:
                    html.links.append(target)
    return html.links, headings | html.anchors


def local_error(root, source, target, tracked, parsed):
    parts = urlsplit(target)
    if parts.scheme or parts.netloc:
        return None
    relative = unquote(parts.path)
    destination = (
        root / relative.lstrip("/")
        if relative.startswith("/")
        else source.parent / relative if relative else source
    ).resolve()
    if not destination.is_relative_to(root):
        return "destination escapes repository"
    if destination not in tracked and not any(
        file.is_relative_to(destination) for file in tracked
    ):
        return "destination is not tracked"
    if parts.fragment and destination in parsed:
        if unquote(parts.fragment) not in parsed[destination][1]:
            return "heading or HTML anchor does not exist"
    return None


def tracked_documents(root):
    raw = subprocess.check_output(["git", "ls-files", "-z"], cwd=root)
    tracked = {root / name.decode() for name in raw.split(b"\0") if name}
    docs = {
        path: document(path, path.read_text(encoding="utf-8"))
        for path in sorted(tracked)
        if path.suffix.lower() in (".md", ".markdown") or path == root / "docs/index.html"
    }
    return tracked, docs


def check_links(root, external=False):
    tracked, parsed = tracked_documents(root)
    failures = []
    public = {}
    for source, (links, _) in parsed.items():
        for target in links:
            parts = urlsplit(target)
            if parts.scheme in ("http", "https") or parts.netloc:
                url = ("https:" + target if not parts.scheme else target).split("#")[0]
                public.setdefault(url, set()).add(str(source.relative_to(root)))
            elif not external:
                error = local_error(root, source, target, tracked, parsed)
                if error:
                    failures.append(f"{source.relative_to(root)}: {target}: {error}")
    if external:
        for url, sources in sorted(public.items()):
            origin = ", ".join(sorted(sources))
            # HEAD avoids downloading release archives. GET is used only if HEAD
            # is unsupported; only response headers are read.
            for method in ("HEAD", "GET"):
                try:
                    request = Request(url, method=method, headers={
                        "User-Agent": "Dimit documentation link check",
                        "Range": "bytes=0-0",
                    })
                    with urlopen(request, timeout=10):
                        print(f"OK {url}")
                    break
                except HTTPError as error:
                    if method == "HEAD" and error.code in (403, 405, 501):
                        continue
                    if error.code in (404, 410):
                        failures.append(f"{origin}: HTTP {error.code}: {url}")
                    else:
                        print(f"UNVERIFIED {origin}: HTTP {error.code}: {url}")
                    break
                except (URLError, TimeoutError, OSError) as error:
                    print(f"UNVERIFIED {origin}: {url}: {error}")
                    break
        print(f"Checked {len(public)} unique external destinations.")
    else:
        print(f"Checked local links in {len(parsed)} tracked documents.")
    return failures


def consistency_errors(project, readme, contributing, landing):
    errors = []
    target = project["targets"]["Dimit"]
    minimum = str(target["deploymentTarget"]).split(".")[0]
    swift = str(project["settings"]["base"]["SWIFT_VERSION"]).split(".")[0]
    if not re.search(r"Requires \*\*macOS " + re.escape(minimum) + r" or later\*\*", readme):
        errors.append("README minimum macOS version differs from project.yml")
    for name, text in (("README", readme), ("CONTRIBUTING", contributing)):
        if not re.search(r"Swift (?:\*\*)?" + re.escape(swift) + r" language mode", text):
            errors.append(f"{name} Swift language mode differs from project.yml")
    requirements = re.findall(r'<span class="req">(.*?)</span>', landing, re.S)
    if len(requirements) != 3 or any(
        not re.search(r"\bmacOS " + re.escape(minimum) + r"\b", entry)
        for entry in requirements
    ):
        errors.append("Landing page minimum macOS version must match in all three languages")
    downloads = re.findall(r'<a class="cta" href="([^"]+)">', landing)
    if ORIGINAL_WEBSITE not in readme or downloads != [ORIGINAL_WEBSITE] * 3:
        errors.append("README and all three landing pages must link to the original Dimit website")
    return errors


def check_consistency(root):
    return consistency_errors(
        yaml.safe_load((root / "project.yml").read_text()),
        (root / "README.md").read_text(),
        (root / "CONTRIBUTING.md").read_text(),
        (root / "docs/index.html").read_text(),
    )


class ValidationTests(unittest.TestCase):
    def test_markdown_links_and_anchors(self):
        links, anchors = document(Path("README.md"), (
            "# Hello, World!\n# Hello, World!\n"
            "[ref][id]\n\n[id]: docs/a.md#hello\n\n"
            "![image](pic.png)\n\n"
            "<img src=\"other.png\" id=\"example\">\n\n"
            "\x60\x60\x60\n[ignored](missing.md)\n\x60\x60\x60\n"
        ))
        self.assertEqual(links, ["docs/a.md#hello", "pic.png", "other.png"])
        self.assertEqual(anchors, {"hello-world", "hello-world-1", "example"})

    def test_missing_target_and_fragment(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source, dest = root / "README.md", root / "guide.md"
            tracked = {source, dest}
            parsed = {dest: ([], {"valid"})}
            self.assertIsNone(local_error(root, source, "guide.md#valid", tracked, parsed))
            self.assertIsNotNone(local_error(root, source, "guide.md#missing", tracked, parsed))
            self.assertIsNotNone(local_error(root, source, "missing.md", tracked, parsed))
            self.assertIsNotNone(local_error(root, source, "../outside.md", tracked, parsed))

    def test_metadata_drift(self):
        project = {"targets": {"Dimit": {"deploymentTarget": "13.0"}},
                   "settings": {"base": {"SWIFT_VERSION": "5.0"}}}
        readme = f"Requires **macOS 13 or later**. Swift 5 language mode. [Releases]({ORIGINAL_WEBSITE})"
        contributing = "Swift 5 language mode"
        landing = ('<span class="req">macOS 13</span>'
                   f'<a class="cta" href="{ORIGINAL_WEBSITE}">Releases</a>') * 3
        self.assertEqual(consistency_errors(project, readme, contributing, landing), [])
        self.assertTrue(consistency_errors(project, readme.replace("macOS 13", "macOS 14"),
                                           contributing, landing))
        self.assertTrue(consistency_errors(project, readme, contributing,
                                           landing.replace(ORIGINAL_WEBSITE, "https://github.com/JFWooten4/dimit/releases", 1)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    for option in ("links", "external", "consistency", "self-test"):
        mode.add_argument("--" + option, action="store_true")
    args = parser.parse_args()
    if args.self_test:
        result = unittest.TextTestRunner(verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(ValidationTests)
        )
        return 0 if result.wasSuccessful() else 1
    root = Path(__file__).resolve().parent.parent
    errors = check_consistency(root) if args.consistency else check_links(root, args.external)
    for error in errors:
        print(f"ERROR: {error}")
    if not errors:
        print("Documentation validation passed.")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
