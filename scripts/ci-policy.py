"""Check CI trigger and concurrency interoperability without executing workflows."""

from pathlib import Path
import sys

import yaml


def audit(workflows):
  findings = []
  groups = {}
  for path, workflow in sorted(workflows.items()):
    if not isinstance(workflow, dict):
      findings.append(f"{path}: expected a workflow mapping")
      continue
    events = workflow.get("on", {})
    if not isinstance(events, dict):
      findings.append(f"{path}: expected explicit event configuration")
      continue
    for event in ("push", "pull_request"):
      config = events.get(event)
      if not isinstance(config, dict) or config.get("branches") != ["main"]:
        findings.append(f"{path}: {event} must target main only")
    if "workflow_dispatch" not in events:
      findings.append(f"{path}: preserve manual dispatch")
    concurrency = workflow.get("concurrency")
    expected = f"{Path(path).stem}-" + "$" + "{{ github.event_name }}-" + "$" + "{{ github.ref }}"
    if not isinstance(concurrency, dict) or concurrency.get("group") != expected:
      findings.append(f"{path}: use a workflow-file-specific concurrency group")
    elif concurrency.get("cancel-in-progress") != "true":
      findings.append(f"{path}: cancel superseded runs for the same event and ref")
    if isinstance(concurrency, dict):
      group = concurrency.get("group")
      if isinstance(group, str):
        key = group.casefold()
        if key in groups:
          findings.append(f"{path}: concurrency group also used by {groups[key]}")
        groups[key] = path
  return findings


def main(root):
  directory = root / ".github" / "workflows"
  paths = sorted(set(directory.glob("*.yml")) | set(directory.glob("*.yaml")))
  if not paths:
    print("No workflows found", file=sys.stderr)
    return 1
  workflows = {}
  for path in paths:
    try:
      if path.is_symlink():
        raise ValueError("workflow symlinks are not supported")
      workflows[str(path.relative_to(root))] = yaml.load(
        path.read_text(), Loader=yaml.BaseLoader
      )
    except (OSError, ValueError, yaml.YAMLError) as error:
      print(f"{path}: {error}", file=sys.stderr)
      return 1
  findings = audit(workflows)
  for finding in findings:
    print(finding, file=sys.stderr)
  if not findings:
    print(f"CI interoperability policy passed for {len(paths)} workflows.")
  return int(bool(findings))


if __name__ == "__main__":
  sys.exit(main(Path(__file__).resolve().parents[1]))
