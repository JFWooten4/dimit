"""Report the latest observed Actions runs for one commit and event."""
import argparse
from datetime import datetime, timezone
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest


REPORT = ".github/workflows/ci-report.yml"
ROOT = Path(__file__).resolve().parents[1]


def cell(value):
  return html.escape(str(value)).replace("|", "&#124;").replace("\r", " ").replace("\n", " ")


def summarize(runs, paths, sha, event):
  latest = {}
  for run in runs:
    path = run["path"].split("@", 1)[0]
    if path == REPORT or run["head_sha"] != sha or run["event"] != event:
      continue
    previous = latest.get(path)
    if previous is None or (run["id"], run["run_attempt"]) > (
      previous["id"], previous["run_attempt"]
    ):
      latest[path] = run
  rows = []
  for path in sorted((set(paths) | set(latest)) - {REPORT}):
    run = latest.get(path)
    if run is None:
      rows.append({"path": path, "status": "not observed", "run_id": None})
      continue
    rows.append({
      "path": path,
      "status": (run["conclusion"] or "unknown") if run["status"] == "completed" else run["status"],
      "run_id": run["id"],
      "attempt": run["run_attempt"],
    })
  return rows


def render(rows, repo, sha, event):
  counts = {}
  for row in rows:
    status = row["status"]
    counts[status] = counts.get(status, 0) + 1
  lines = [
    "# CI report",
    "",
    f"Commit: [\x60{sha}\x60](https://github.com/{repo}/commit/{sha})",
    f"Event: \x60{cell(event)}\x60",
    f"Snapshot: {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
    "",
    "Observed status: " + ", ".join(f"{cell(status)}: {count}" for status, count in sorted(counts.items())),
    "",
    "| Workflow | Status | Run / diagnostics |",
    "| --- | --- | --- |",
  ]
  for row in rows:
    path = cell(row["path"].removeprefix(".github/workflows/"))
    run = row["run_id"]
    link = f"[Run {run}, attempt {row['attempt']}](https://github.com/{repo}/actions/runs/{run})" if run else "—"
    lines.append(f"| {path} | {cell(row['status'])} | {link} |")
  lines += [
    "",
    "This is a snapshot, not a merge gate. Not observed may mean a workflow has not",
    "started, is disabled, or does not run for this event or branch. The inventory",
    "uses workflow files in the report checkout, which may differ from the subject",
    "commit for a completion-triggered report. Existing checks retain their own",
    "results. Open each run for individual jobs, coverage, logs, and artifacts.",
    "",
  ]
  return "\n".join(lines)


def api_runs(repo, sha, event):
  command = [
    "gh", "api", "--method", "GET", "--paginate", "--slurp",
    f"repos/{repo}/actions/runs", "-f", f"head_sha={sha}",
    "-f", f"event={event}", "-F", "per_page=100",
  ]
  pages = json.loads(subprocess.check_output(command, text=True))
  return [run for page in pages for run in page["workflow_runs"]]


def subject(payload, trigger, sha, requested_event):
  if trigger == "pull_request":
    return payload["pull_request"]["head"]["sha"], trigger
  if trigger == "workflow_run":
    run = payload["workflow_run"]
    return run["head_sha"], run["event"]
  if trigger == "workflow_dispatch":
    return payload.get("inputs", {}).get("commit") or sha, requested_event
  return sha, trigger


class ReportTests(unittest.TestCase):
  def run_record(self, path, number=1, status="completed", conclusion="success",
                 event="push", sha="a" * 40, attempt=1):
    return dict(path=path, id=number, status=status, conclusion=conclusion,
                event=event, head_sha=sha, run_attempt=attempt)

  def test_latest_attempt_and_event_isolation(self):
    path = ".github/workflows/ci.yml"
    runs = [self.run_record(path, 2, "queued", None),
            self.run_record(path, 1),
            self.run_record(path, 2, "in_progress", None, attempt=2),
            self.run_record(path, 3, event="pull_request"),
            self.run_record(path, 4, sha="b" * 40)]
    self.assertEqual(summarize(runs, [path], "a" * 40, "push"), [
      dict(path=path, status="in_progress", run_id=2, attempt=2)])

  def test_missing_and_self_exclusion(self):
    path = ".github/workflows/missing.yml"
    self.assertEqual(summarize([self.run_record(REPORT)], [path, REPORT], "a" * 40, "push"),
                     [dict(path=path, status="not observed", run_id=None)])

  def test_failed_cancelled_and_skipped_are_not_success(self):
    statuses = ["failure", "cancelled", "skipped", "success"]
    runs = [self.run_record(f".github/workflows/{status}.yml", conclusion=status)
            for status in statuses]
    rows = summarize(runs, [], "a" * 40, "push")
    self.assertEqual({row["status"] for row in rows}, set(statuses))
    report = render(rows, "JFWooten4/dimit", "a" * 40, "push")
    self.assertIn("failure: 1", report)
    self.assertIn("cancelled: 1", report)
    self.assertIn("/actions/runs/1", report)

  def test_subjects(self):
    self.assertEqual(subject({"pull_request": {"head": {"sha": "head"}}}, "pull_request",
                             "merge", "push"), ("head", "pull_request"))
    self.assertEqual(subject({"workflow_run": {"head_sha": "head", "event": "pull_request"}},
                             "workflow_run", "main", "push"), ("head", "pull_request"))
    self.assertEqual(subject({"inputs": {"commit": "other"}}, "workflow_dispatch", "main",
                             "push"), ("other", "push"))
    self.assertEqual(subject({}, "push", "head", "push"), ("head", "push"))

  def test_escape_markdown_table(self):
    self.assertEqual(cell("<x>|a\nb"), "&lt;x&gt;&#124;a b")


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("--self-test", action="store_true")
  parser.add_argument("--commit", help="full subject commit SHA (local override)")
  parser.add_argument("--event", default="push")
  parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "JFWooten4/dimit"))
  parser.add_argument("--json", type=Path, help="write a machine-readable snapshot")
  args = parser.parse_args()
  if args.self_test:
    result = unittest.TextTestRunner(verbosity=2).run(
      unittest.defaultTestLoader.loadTestsFromTestCase(ReportTests))
    return not result.wasSuccessful()
  event_path = os.environ.get("GITHUB_EVENT_PATH")
  payload = json.loads(Path(event_path).read_text()) if event_path else {}
  trigger = os.environ.get("GITHUB_EVENT_NAME", "workflow_dispatch")
  sha, event = subject(payload, trigger, os.environ.get("GITHUB_SHA", ""), args.event)
  if args.commit:
    sha, event = args.commit, args.event
  if not re.fullmatch("[0-9a-f]{40}", sha):
    parser.error("provide a full 40-character commit SHA")
  if not re.fullmatch(r"[a-z_]+", event) or not re.fullmatch(r"[\w.-]+/[\w.-]+", args.repo):
    parser.error("invalid event or repository")
  paths = [str(path.relative_to(ROOT)) for path in (ROOT / ".github/workflows").iterdir()
           if path.suffix in (".yml", ".yaml")]
  rows = summarize(api_runs(args.repo, sha, event), paths, sha, event)
  report = render(rows, args.repo, sha, event)
  print(report)
  if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as output:
      output.write(report)
  if args.json:
    args.json.write_text(json.dumps(dict(commit=sha, event=event, workflows=rows), indent=2) + "\n")
  return 0


if __name__ == "__main__":
  sys.exit(main())
