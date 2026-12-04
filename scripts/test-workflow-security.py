"""Regression tests for the workflow security policy."""

import runpy
import unittest
from pathlib import Path

import yaml

audit = runpy.run_path(str(Path(__file__).with_name("workflow-security.py")))["audit"]


def check(source):
  return audit(yaml.load(source, Loader=yaml.BaseLoader))


class WorkflowSecurityTests(unittest.TestCase):
  def test_pinned_read_only_workflow(self):
    self.assertEqual(check("""
permissions: {contents: read}
jobs:
  audit:
    permissions: {}
    steps:
      - uses: actions/checkout@1111111111111111111111111111111111111111
      - uses: docker://alpine@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
      - env: {TITLE: '${{ github.event.pull_request.title }}'}
        run: echo "$TITLE"
"""), [])

  def test_mutable_action_and_reusable_workflow(self):
    self.assertEqual(len(check("""
permissions: {}
jobs:
  call:
    uses: example/repo/.github/workflows/ci.yml@main
  audit:
    steps:
      - uses: actions/checkout@v4
      - uses: docker://alpine:latest
      - uses: ./local-action
""")), 4)

  def test_missing_and_excessive_permissions(self):
    for permissions in ("", "permissions: write-all", "permissions: read-all", "permissions: {contents: write}"):
      with self.subTest(permissions=permissions):
        self.assertEqual(len(check(permissions + "\njobs: {}\n")), 1)
    self.assertEqual(len(check("""
permissions: {contents: read}
jobs:
  audit:
    permissions: {issues: write}
""")), 1)

  def test_inline_expression_in_shell_or_script(self):
    self.assertEqual(len(check("""
permissions: {}
jobs:
  audit:
    steps:
      - run: |
          echo '${{ github.event.issue.title }}'
      - with:
          script: console.log('${{ inputs.message }}')
""")), 2)

  def test_invalid_jobs(self):
    self.assertEqual(len(check("permissions: {}\njobs: invalid\n")), 1)


if __name__ == "__main__":
  unittest.main()
