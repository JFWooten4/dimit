"""Enforce the repository's read-only, immutable GitHub Actions policy."""

import re
import sys
from pathlib import Path

import yaml

SHA = re.compile(r"[^@\s]+@[0-9a-fA-F]{40}\Z")
DIGEST = re.compile(r"docker://[^@\s]+@sha256:[0-9a-fA-F]{64}\Z")


def audit(document):
  findings = []

  def fail(location, message):
    findings.append(f"{location}: {message}")

  def permissions(value, location):
    if not isinstance(value, dict) or any(scope != "read" for scope in value.values()):
      fail(location, "declare explicit, individual read-only permissions (or {})")

  def visit(value, location):
    if isinstance(value, dict):
      for key, item in value.items():
        where = f"{location}.{key}"
        if key == "uses":
          if not isinstance(item, str) or not (
            DIGEST.fullmatch(item) if item.startswith("docker://") else
            SHA.fullmatch(item) if not item.startswith("./") else False
          ):
            fail(where, "pin remote actions and reusable workflows to a full commit SHA or image digest; local actions require policy support")
        if key in ("run", "script") and isinstance(item, str) and "${{" in item:
          fail(where, "do not interpolate expressions into executable scripts; pass values through env and quote expansions")
        visit(item, where)
    elif isinstance(value, list):
      for index, item in enumerate(value):
        visit(item, f"{location}[{index}]")

  if not isinstance(document, dict):
    return ["workflow: expected a YAML mapping"]
  permissions(document.get("permissions"), "workflow.permissions")
  jobs = document.get("jobs") or {}
  if not isinstance(jobs, dict):
    return findings + ["workflow.jobs: expected a YAML mapping"]
  for name, job in jobs.items():
    if isinstance(job, dict) and "permissions" in job:
      permissions(job["permissions"], f"jobs.{name}.permissions")
  visit(document, "workflow")
  return findings


def main(root):
  directory = root / ".github" / "workflows"
  paths = sorted(set(directory.glob("*.yml")) | set(directory.glob("*.yaml")))
  if not paths:
    print("No workflows found", file=sys.stderr)
    return 1
  failed = False
  for path in paths:
    try:
      if path.is_symlink():
        raise ValueError("workflow symlinks are not supported")
      findings = audit(yaml.load(path.read_text(), Loader=yaml.BaseLoader))
    except (OSError, ValueError, yaml.YAMLError) as error:
      findings = [str(error)]
    for finding in findings:
      print(f"{path.relative_to(root)}: {finding}", file=sys.stderr)
      failed = True
  if not failed:
    print(f"Security policy passed for {len(paths)} workflows")
  return int(failed)


if __name__ == "__main__":
  sys.exit(main(Path(__file__).resolve().parents[1]))
