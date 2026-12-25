"""Exercise the combined user-facing CLI against temporary artifact data."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]


class UnifiedTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.root = self.temp / "artifact"
        self.root.mkdir()
        (self.root / "a.txt").write_text("alpha", encoding="utf-8")
        (self.root / "b.txt").write_text("beta", encoding="utf-8")
        self.old = self.temp / "baseline.json"
        self.new = self.temp / "release.json"

    def cli(self, *args, module="suocheck"):
        return subprocess.run(
            [sys.executable, "-m", module, *map(str, args)],
            cwd=self.temp, env=dict(os.environ, PYTHONPATH=str(PROJECT)),
            text=True, capture_output=True, timeout=10,
        )

    def run_ok(self, *args, module="suocheck"):
        result = self.cli(*args, module=module)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def test_default_help_advertises_manifest(self):
        self.assertIn("manifest", self.run_ok("--help").stdout)
        self.assertIn("suocheck manifest", self.run_ok("manifest", "--help").stdout)
        self.assertEqual(self.run_ok("--version").stdout.strip(), "SuoCheck 0.2.0")
        self.assertEqual(self.run_ok("manifest", "--version").stdout.strip(), "suocheck manifest 0.2.0")

    def test_scan_verify_and_compare_through_unified_cli(self):
        self.run_ok("manifest", "scan", self.root, "-o", self.old)
        document = json.loads(self.old.read_text())
        self.assertEqual(document["format"], "suopack-manifest")
        self.assertEqual(document["files"][0]["sha256"], hashlib.sha256(b"alpha").hexdigest())
        verify = self.run_ok("manifest", "verify", self.root, "-m", self.old, "--json")
        self.assertTrue(json.loads(verify.stdout)["ok"])
        (self.root / "a.txt").write_text("ALPHA", encoding="utf-8")
        (self.root / "b.txt").unlink()
        (self.root / "c.txt").write_text("gamma", encoding="utf-8")
        verify = self.cli("manifest", "verify", self.root, "-m", self.old, "--json")
        self.assertEqual(verify.returncode, 1, verify.stderr)
        self.run_ok("manifest", "scan", self.root, "-o", self.new)
        compare = self.cli("manifest", "compare", self.old, self.new, "--json")
        self.assertEqual(compare.returncode, 1, compare.stderr)
        report = json.loads(compare.stdout)
        self.assertEqual(report, json.loads(verify.stdout))
        self.assertEqual([item["path"] for item in report["added"]], ["c.txt"])
        self.assertEqual([item["path"] for item in report["missing"]], ["b.txt"])
        self.assertEqual([item["path"] for item in report["changed"]], ["a.txt"])

    def test_old_and_new_entry_points_share_the_manifest_format(self):
        self.run_ok("scan", self.root, "-o", self.old, module="suopack")
        self.run_ok("manifest", "create", self.root, "-o", self.new)
        self.assertEqual(self.old.read_bytes(), self.new.read_bytes())
        report = self.run_ok("manifest", "compare", self.old, self.new, "--json")
        self.assertTrue(json.loads(report.stdout)["ok"])
        self.run_ok("verify", self.root, "-m", self.new, module="suopack")

    def test_invalid_or_unsafe_manifest_errors(self):
        self.run_ok("manifest", "scan", self.root, "-o", self.old)
        document = json.loads(self.old.read_text())
        document["files"][0]["path"] = "../outside"
        self.old.write_text(json.dumps(document), encoding="utf-8")
        result = self.cli("manifest", "verify", self.root, "-m", self.old, "--json")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("suocheck manifest:", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_default_consistency_cli_preserves_error_format(self):
        result = self.cli("--root", self.root, "--format", "json")
        self.assertEqual(result.returncode, 2)
        self.assertIn("error", json.loads(result.stdout))


if __name__ == "__main__":
    unittest.main()
