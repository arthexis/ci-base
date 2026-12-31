import base64
import hashlib
from pathlib import Path
import unittest

import yaml

import audit_triggers as audit


class AuditTests(unittest.TestCase):
    def run_audit(self, source, *, mode="100644", partial=False, allowed=(), corrupt=False):
        raw = source.encode()
        digest = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
        responses = {
            "sample": dict(full_name="arthexis/sample", private=False, archived=False,
                           fork=False, default_branch="stable"),
            "sample/git/ref/heads/stable": {"object": {"sha": "a"*40}},
            "sample/git/trees/" + "a"*40 + "?recursive=1": {
                "truncated": partial, "tree": [
                    dict(path=".github/workflows/job.yaml", type="blob", mode=mode,
                         sha=digest, size=len(raw))]},
            "sample/git/blobs/" + digest: dict(
                content=base64.b64encode(b"" if corrupt else raw).decode(), encoding="base64"),
        }
        return audit.audit("sample", allowed, responses.__getitem__)

    def test_policy(self):
        self.assertFalse(self.run_audit("on: [pull_request, workflow_dispatch]")[1])
        source = "name: CI\non: push"
        key = ("arthexis/sample", ".github/workflows/job.yaml", "CI", "push", "main")
        row, problem = self.run_audit(source, allowed={key})
        self.assertTrue(problem)
        self.assertIn("push stable", row)
        self.assertNotIn("push main", row)
        self.assertIn("push main", self.run_audit(source, allowed={("other", *key[1:])})[0])

    def test_incomplete(self):
        for options in (dict(mode="120000"), dict(partial=True), dict(corrupt=True)):
            self.assertIn("unverified", self.run_audit("on: pull_request", **options)[0])
        self.assertIn("unverified", self.run_audit("on: workflow_run")[0])
        self.assertTrue(audit.audit("sample", (), {}.__getitem__)[1])

    def test_workflow(self):
        path = Path(__file__).resolve().parents[1] / ".github/workflows/audit-triggers.yml"
        spec = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
        self.assertEqual(spec["on"], {"workflow_dispatch": ""})
        self.assertEqual(spec["permissions"], {"contents": "read"})
        self.assertEqual(len(audit.ACTIVE), len(set(audit.ACTIVE)))
