import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PACKAGE = Path(__file__).resolve().parents[1]


class CLITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.git("init", "-q")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.rule = {
            "version": 1,
            "impact": [{"id": "code-docs", "watch": ["src/**"], "require": ["README.md", "docs/**/*.md"],
                        "message": "Review README and docs"}],
            "equal": [{"id": "version", "left": {"file": "src/pkg.txt", "pattern": "^version=(.*)$"},
                       "right": {"file": "README.md", "pattern": "^Version: (.*)$"}}],
            "exists": [{"id": "config-exists", "path": "settings.json"}],
        }
        self.put("suocheck.json", json.dumps(self.rule))
        self.put("src/pkg.txt", "version=0.1.0\n")
        self.put("README.md", "# Project\nVersion: 0.1.0\n")
        self.put("docs/guide.md", "# Guide\n")
        self.put("settings.json", "{}")
        self.commit("initial")

    def put(self, name, body):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.root), *args], stderr=subprocess.STDOUT).decode().strip()

    def commit(self, msg):
        self.git("add", "-A")
        self.git("commit", "-qm", msg)

    def run_cli(self, *args, json_format=True, extra_env=None):
        env = os.environ.copy()
        env["PYTHONPATH"] = str(PACKAGE)
        env.update(extra_env or {})
        return subprocess.run([sys.executable, "-m", "suocheck", "--root", str(self.root),
                               *(["--format", "json"] if json_format else []), *args],
                              env=env, text=True, capture_output=True, check=False)

    def assert_result(self, command, code, mismatch, review):
        self.assertEqual(command.returncode, code, command.stdout + command.stderr)
        doc = json.loads(command.stdout)
        self.assertEqual(doc["summary"], {"mismatch": mismatch, "needs_review": review})
        return doc

    def test_clean(self):
        self.assert_result(self.run_cli(), 0, 0, 0)

    def test_changed_code_no_docs(self):
        self.put("src/pkg.txt", "version=0.1.0\nfeature=true\n")
        doc = self.assert_result(self.run_cli(), 0, 0, 1)
        self.assertEqual(doc["changed"], ["src/pkg.txt"])
        self.assertEqual(self.run_cli("--strict").returncode, 1)
        self.assertEqual(doc["findings"][0]["evidence"]["missing_companion_changes"], ["README.md", "docs/**/*.md"])

    def test_version_mismatch_then_synchronized(self):
        self.put("src/pkg.txt", "version=0.2.0\n")
        doc = self.assert_result(self.run_cli(), 1, 1, 1)
        evidence = doc["findings"][1]["evidence"]
        self.assertEqual(evidence["left"], {"file": "src/pkg.txt", "line": 1})
        self.assertNotIn("0.2.0", json.dumps(doc))
        self.put("README.md", "# Project\nVersion: 0.2.0\n")
        self.put("docs/nested/guide.md", "# New guide\n")
        self.assert_result(self.run_cli("--strict"), 0, 0, 0)

    def test_staged_reads_index_not_worktree(self):
        self.put("src/pkg.txt", "version=0.2.0\n")
        self.git("add", "src/pkg.txt")
        self.put("README.md", "# Project\nVersion: 0.2.0\n")
        self.put("docs/guide.md", "# Changed\n")
        self.assert_result(self.run_cli("--staged"), 1, 1, 1)
        self.assert_result(self.run_cli("--strict"), 0, 0, 0)

    def test_hook_rejects_nonstandard_index(self):
        alt = self.root / ".git" / "alternate-index"
        result = self.run_cli("--staged", extra_env={"GIT_INDEX_FILE": str(alt)})
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("alternate Git index", json.loads(result.stdout)["error"])
        self.assertFalse(alt.exists())
        self.assert_result(self.run_cli("--staged", extra_env={
            "GIT_INDEX_FILE": str(self.root / ".git" / "index")
        }), 0, 0, 0)

    def test_committed_snapshot_not_worktree(self):
        base = self.git("rev-parse", "HEAD")
        self.put("src/pkg.txt", "version=0.2.0\n")
        self.commit("mismatch")
        head = self.git("rev-parse", "HEAD")
        self.put("README.md", "Version: 0.2.0\n")
        doc = self.assert_result(self.run_cli("--base", base, "--head", head), 1, 1, 1)
        self.assertEqual(doc["snapshot"], "commit")
        self.assertEqual(self.run_cli("--base", base).returncode, 0)

    def test_missing_path_detected(self):
        (self.root / "settings.json").unlink()
        self.assert_result(self.run_cli(), 1, 1, 0)

    def test_missing_capture_not_claimed_mismatch(self):
        self.put("README.md", "# Project\n")
        doc = self.assert_result(self.run_cli(), 0, 0, 1)
        self.assertIn("could not evaluate", doc["findings"][0]["message"])

    def test_ambiguous_capture_needs_review(self):
        self.put("README.md", "Version: 0.1.0\nVersion: 9.9.9\n")
        self.assert_result(self.run_cli(), 0, 0, 1)

    def test_invalid_pattern(self):
        self.rule["equal"][0]["left"]["pattern"] = "^version=.*$"
        self.put("suocheck.json", json.dumps(self.rule))
        doc = self.run_cli()
        self.assertEqual(doc.returncode, 2)
        self.assertIn("exactly one", json.loads(doc.stdout)["error"])

    def test_invalid_path_rejected(self):
        for name in ("../secret", "/etc/passwd", "C:/temp/file", ".git/config", "foo/../bar"):
            with self.subTest(name=name):
                self.rule["exists"][0]["path"] = name
                self.put("suocheck.json", json.dumps(self.rule))
                doc = self.run_cli()
                self.assertEqual(doc.returncode, 2)
                self.assertIn("invalid repository-relative path", json.loads(doc.stdout)["error"])

    @unittest.skipUnless(hasattr(os, "symlink"), "symlinks unavailable")
    def test_symlink_paths_rejected(self):
        try:
            (self.root / "external").symlink_to(self.root.parent, target_is_directory=True)
        except OSError:
            self.skipTest("symlink not permitted")
        self.rule["exists"][0]["path"] = "external/secret"
        self.put("suocheck.json", json.dumps(self.rule))
        doc = self.run_cli()
        self.assertEqual(doc.returncode, 2)
        self.assertIn("symlink", json.loads(doc.stdout)["error"])

    def test_deleted_companion_does_not_satisfy_requirement(self):
        self.put("src/pkg.txt", "version=0.1.0\nfeature=true\n")
        (self.root / "docs/guide.md").unlink()
        self.put("README.md", "Version: 0.1.0\nupdated\n")
        doc = self.assert_result(self.run_cli(), 0, 0, 1)
        self.assertEqual(doc["findings"][0]["evidence"]["missing_companion_changes"], ["docs/**/*.md"])

    def test_config_invalid_and_no_head(self):
        self.put("suocheck.json", '{"version":1,"version":1}')
        self.assertEqual(self.run_cli().returncode, 2)
        self.assertEqual(self.run_cli("--head", "HEAD").returncode, 2)

    def test_invalid_ref_is_error(self):
        self.assertEqual(self.run_cli("--base", "--not-a-ref").returncode, 2)

    def test_text_report(self):
        self.put("src/pkg.txt", "version=0.2.0\n")
        r = self.run_cli(json_format=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("MISMATCH [version]", r.stdout)
        self.assertIn("REVIEW [code-docs]", r.stdout)


if __name__ == "__main__":
    unittest.main()
