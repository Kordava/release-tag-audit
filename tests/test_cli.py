"""Verify installed tag-audit behavior against local Git repositories."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipapp

from examples.demo import git, run, setup, snapshot


class TagAuditCliTests(unittest.TestCase):
    """Check discrepancies, successful releases, and error classification."""

    def setUp(self):
        """Install the command and generate standalone Git fixtures."""
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.cli = directory / "audit"
        zipapp.create_archive(Path(__file__).resolve().parents[1] / "src", self.cli,
                              interpreter=sys.executable)
        self.repos = directory / "repos"
        self.old, self.new = setup(self.repos)

    def test_audit_peels_exact_tags_and_preserves_refs(self):
        """Resolve annotated tags to commits and ignore a branch sharing a missing tag name."""
        catalog = self.repos / "catalog"
        self.assertEqual(git(catalog, "cat-file", "-t", "refs/tags/v1.4.0"), "tag")
        before = snapshot(self.repos, self.old)
        first = run(self.cli, self.repos / "release-1.json")
        self.assertEqual(first.returncode, 1, first.stderr)
        self.assertEqual(first.stdout.splitlines(), [
            f"catalog  match  {self.old[0]['commit']}",
            f"checkout  mismatch  expected {self.old[1]['commit']}, found {self.new[1]['commit']}",
            f"receipts  missing  expected {self.old[2]['commit']}",
        ])
        second = run(self.cli, self.repos / "release-2.json")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(second.stdout.splitlines(), [
            f"{entry['name']}  match  {entry['commit']}" for entry in self.new
        ])
        self.assertEqual(snapshot(self.repos, self.old), before)

    def test_non_commit_tag_does_not_hide_results_for_other_repositories(self):
        """Report a tag pointing to a tree as an audit error and keep auditing subsequent entries."""
        catalog = self.repos / "catalog"
        tree = git(catalog, "rev-parse", "refs/heads/main^{tree}")
        git(catalog, "update-ref", "refs/tags/v2.0.0", tree)
        result = run(self.cli, self.repos / "release-2.json")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertTrue(result.stdout.startswith("catalog  error  "), result.stdout)
        self.assertIn(f"receipts  match  {self.new[2]['commit']}", result.stdout)

    def test_subdirectory_cannot_silently_select_parent_repository(self):
        """Require each manifest path to name the repository root."""
        (self.repos / "checkout" / "subdirectory").mkdir()
        manifest = self.repos / "invalid.json"
        entry = self.new[1] | {"path": "checkout/subdirectory"}
        manifest.write_text(json.dumps({"tag": "v2.0.0", "repositories": [entry]}))
        result = run(self.cli, manifest)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, "checkout  error  path must identify the repository root\n")
