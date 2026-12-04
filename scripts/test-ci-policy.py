"""Exercise the CI event and concurrency policy."""

from pathlib import Path
import runpy
import unittest

audit = runpy.run_path(str(Path(__file__).with_name("ci-policy.py")))["audit"]


def workflow(stem):
  return {
    "on": {"push": {"branches": ["main"]},
           "pull_request": {"branches": ["main"]},
           "workflow_dispatch": ""},
    "concurrency": {
      "group": stem + "-$" + "{{ github.event_name }}-$" + "{{ github.ref }}",
      "cancel-in-progress": "true",
    },
  }


class PolicyTests(unittest.TestCase):
  def test_valid_independent_workflows(self):
    first, second = workflow("first"), workflow("second")
    first["name"] = second["name"] = "same display name"
    first["on"]["schedule"] = [{"cron": "0 0 * * 1"}]
    second["on"]["repository_dispatch"] = ""
    self.assertEqual(audit({"first.yml": first, "second.yml": second}), [])

  def test_duplicate_branch_execution(self):
    value = workflow("test")
    value["on"]["push"]["branches"] = ["**"]
    self.assertTrue(any("push must target main" in x for x in audit({"test.yml": value})))

  def test_missing_pr_or_manual(self):
    value = workflow("test")
    del value["on"]["pull_request"]
    del value["on"]["workflow_dispatch"]
    self.assertEqual(len(audit({"test.yml": value})), 2)

  def test_colliding_concurrency(self):
    first, second = workflow("first"), workflow("first")
    self.assertTrue(any("also used" in x for x in audit({
      "first.yml": first, "second.yml": second,
    })))

  def test_missing_concurrency(self):
    value = workflow("test")
    del value["concurrency"]
    self.assertEqual(len(audit({"test.yml": value})), 1)

  def test_cancel_disabled(self):
    value = workflow("test")
    value["concurrency"]["cancel-in-progress"] = "false"
    self.assertEqual(len(audit({"test.yml": value})), 1)


if __name__ == "__main__":
  unittest.main()
