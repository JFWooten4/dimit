#!/usr/bin/env python3
"""Generate source or SwiftPM-resolved dependency reports, never release assets."""

import argparse
import csv
import json
import re
import subprocess
import unittest
from pathlib import Path
from urllib.parse import quote


PUBLIC_REPO = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?/?\Z", re.I)
REVISION = re.compile(r"[0-9a-f]{40}\Z", re.I)


def read_yaml(path):
  return json.loads(subprocess.check_output([
      "ruby", "-rpsych", "-rjson", "-e",
      "puts JSON.generate(Psych.safe_load(STDIN.read, aliases: false))",
  ], input=path.read_bytes()))


def repository(url):
  match = PUBLIC_REPO.fullmatch(url)
  if not match:
    raise ValueError("Expected a public GitHub package URL")
  return "/".join(match.groups()).lower()


def collect_packages(project, lock=None):
  declared = {}
  for name, package in project["packages"].items():
    repo = repository(package["url"])
    version = package.get("exactVersion")
    if not isinstance(version, str) or not version:
      raise ValueError(f"{name}: expected exactVersion")
    if repo in declared:
      raise ValueError(f"Duplicate package: {repo}")
    declared[repo] = {"name": name, "repository": repo, "version": version,
                      "revision": "", "relationship": "direct"}
  if not declared:
    raise ValueError("No declared packages")
  if lock is None:
    return sorted(declared.values(), key=lambda p: p["repository"])
  resolved = {}
  # SwiftPM lock formats 2 and 3 both expose top-level pins.
  if lock.get("version") not in (2, 3) or not isinstance(lock.get("pins"), list):
    raise ValueError("Unsupported Package.resolved format")
  for pin in lock["pins"]:
    repo = repository(pin["location"])
    state = pin["state"]
    revision = state.get("revision")
    if not isinstance(revision, str) or not REVISION.fullmatch(revision):
      raise ValueError(f"{repo}: missing or invalid resolved revision")
    if repo in resolved:
      raise ValueError(f"Duplicate resolved package: {repo}")
    version = state.get("version")
    if repo in declared and version != declared[repo]["version"]:
      raise ValueError(f"{repo}: resolved version differs from project.yml")
    resolved[repo] = {"name": declared.get(repo, {}).get("name", pin["identity"]),
                      "repository": repo, "version": version or revision,
                      "revision": revision, "relationship": "direct" if repo in declared else "transitive"}
  if missing := declared.keys() - resolved.keys():
    raise ValueError(f"Missing declared packages: {sorted(missing)}")
  return sorted(resolved.values(), key=lambda p: p["repository"])


def action_refs(document):
  if isinstance(document, dict):
    for key, value in document.items():
      if key == "uses" and isinstance(value, str):
        yield value
      else:
        yield from action_refs(value)
  elif isinstance(document, list):
    for value in document:
      yield from action_refs(value)


def build_reports(project, packages, workflows, commit, resolved):
  scope = "resolved" if resolved else "declared"
  version = str(project["targets"]["Dimit"]["settings"]["base"]["MARKETING_VERSION"])
  root = "dimit:" + commit
  components = []
  direct = []
  for package in packages:
    ref = "pkg:github/" + package["repository"] + "@" + quote(package["version"], safe="")
    component = {"type": "library", "bom-ref": ref, "name": package["name"],
                 "version": package["version"], "purl": ref,
                 "externalReferences": [{"type": "vcs", "url": "https://github.com/" + package["repository"]}]}
    if package["revision"]:
      component["properties"] = [{"name": "dimit:swiftpm:revision", "value": package["revision"]}]
    components.append(component)
    if package["relationship"] == "direct":
      direct.append(ref)
  bom = {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
         "metadata": {"component": {"type": "application", "bom-ref": root, "name": "Dimiit v2", "version": version},
                      "properties": [{"name": "dimit:source:commit", "value": commit},
                                     {"name": "dimit:inventory:scope", "value": scope}]},
         "components": components,
         "dependencies": [{"ref": root, "dependsOn": direct}],
         "compositions": [{"aggregate": "incomplete", "assemblies": [root]}]}
  actions = [{"workflow": path, "reference": ref} for path, document in sorted(workflows.items())
             for ref in sorted(set(action_refs(document)))]
  inventory = {"sourceCommit": commit, "scope": scope, "swiftPackages": packages,
               "workflowActions": actions,
               "limitations": ["Not a binary scan; system frameworks and runner tools are excluded.",
                               "Workflow action internals and package-to-package edges are not inspected.",
                               "Declared mode does not discover transitive packages."]}
  return bom, inventory


def write_reports(output, bom, inventory):
  output.mkdir(parents=True, exist_ok=True)
  for name, document in [("dimit.cdx.json", bom), ("dependencies.json", inventory)]:
    (output / name).write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
  with (output / "swift-packages.csv").open("w", encoding="utf-8", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=["name", "repository", "version", "revision", "relationship"])
    writer.writeheader()
    writer.writerows(inventory["swiftPackages"])


class InventoryTests(unittest.TestCase):
  def setUp(self):
    self.project = {"packages": {"Example": {"url": "https://github.com/Owner/Example.git", "exactVersion": "1.2.3"}},
                    "targets": {"Dimit": {"settings": {"base": {"MARKETING_VERSION": "0.6"}}}}}
    self.pin = {"identity": "example", "location": "https://github.com/owner/example",
                "state": {"version": "1.2.3", "revision": "a" * 40}}

  def test_declared(self):
    packages = collect_packages(self.project)
    bom, inventory = build_reports(self.project, packages, {"ci.yml": {"jobs": {"build": {"steps": [{"uses": "actions/checkout@sha"}]}}}}, "b" * 40, False)
    self.assertEqual(bom["components"][0]["purl"], "pkg:github/owner/example@1.2.3")
    self.assertEqual(bom["dependencies"][0]["dependsOn"], [bom["components"][0]["bom-ref"]])
    self.assertEqual(inventory["workflowActions"], [{"workflow": "ci.yml", "reference": "actions/checkout@sha"}])
    self.assertEqual(inventory["scope"], "declared")

  def test_resolved(self):
    extra = {"identity": "extra", "location": "https://github.com/owner/extra", "state": {"revision": "c" * 40}}
    packages = collect_packages(self.project, {"version": 3, "pins": [extra, self.pin]})
    self.assertEqual([p["relationship"] for p in packages], ["direct", "transitive"])
    self.assertEqual(packages[0]["revision"], "a" * 40)
    self.assertEqual(packages[1]["version"], "c" * 40)

  def test_reject_invalid_lock(self):
    for pins in [[], [self.pin, self.pin], [{**self.pin, "state": {"version": "2.0", "revision": "a" * 40}}],
                 [{**self.pin, "state": {"version": "1.2.3"}}]]:
      with self.subTest(pins=pins), self.assertRaises(ValueError):
        collect_packages(self.project, {"version": 2, "pins": pins})

  def test_deterministic_output(self):
    import tempfile
    with tempfile.TemporaryDirectory() as directory:
      output = Path(directory)
      reports = build_reports(self.project, collect_packages(self.project), {}, "b" * 40, False)
      write_reports(output, *reports)
      first = {path.name: path.read_bytes() for path in output.iterdir()}
      write_reports(output, *reports)
      self.assertEqual(first, {path.name: path.read_bytes() for path in output.iterdir()})
      self.assertEqual(len(first), 3)


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("--self-test", action="store_true")
  parser.add_argument("--resolved", type=Path, help="Explicit path to generated Package.resolved")
  parser.add_argument("--output", type=Path)
  args = parser.parse_args()
  if args.self_test:
    unittest.main(argv=[__file__])
  if args.output is None:
    parser.error("--output is required")
  root = Path(__file__).resolve().parents[1]
  project = read_yaml(root / "project.yml")
  workflows = {path.relative_to(root).as_posix(): read_yaml(path) for path in
               sorted((root / ".github/workflows").glob("*.y*ml"))}
  lock = json.loads(args.resolved.read_text(encoding="utf-8")) if args.resolved else None
  commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
  packages = collect_packages(project, lock)
  write_reports(args.output, *build_reports(project, packages, workflows, commit, lock is not None))
  print(f"Wrote inventory and CycloneDX SBOM for {len(packages)} Swift packages")


if __name__ == "__main__":
  main()
