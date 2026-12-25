"""Validate the optional schema using the established jsonschema library."""
import importlib.util
import json
from pathlib import Path
import unittest

PROJECT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(importlib.util.find_spec("jsonschema"), "optional jsonschema not installed")
class SchemaTests(unittest.TestCase):
    def setUp(self):
        from jsonschema import Draft202012Validator
        schema = json.loads((PROJECT / "suocheck.schema.json").read_text())
        Draft202012Validator.check_schema(schema)
        self.validator = Draft202012Validator(schema)

    def test_project_rule_file_validates(self):
        self.validator.validate(json.loads((PROJECT / "suocheck.json").read_text()))
        self.validator.validate({"version": 1})

    def test_invalid_structural_config_rejected(self):
        cases = [
            {"version": 2},
            {"version": 1, "unknown": []},
            {"version": 1, "exists": [{"id": "x", "path": "../outside"}]},
            {"version": 1, "exists": [{"id": "x", "path": "a/.Git/config"}]},
            {"version": 1, "exists": [{"id": "x", "path": "a//b"}]},
            {"version": 1, "exists": [{"id": "x", "path": "C:/a"}]},
            {"version": 1, "impact": [{"id": "x", "watch": [], "require": ["README.md"], "message": "review"}]},
            {"version": 1, "equal": [{"id": "x", "left": {"file": "a", "pattern": ""}, "right": {"file": "b", "pattern": "(x)"}}]},
        ]
        for config in cases:
            with self.subTest(config=config):
                self.assertFalse(self.validator.is_valid(config))

    def test_structural_schema_not_semantic_authority(self):
        from suocheck.cli import parse_config, CheckError
        cfg = {"version": 1, "exists": [{"id": "x", "path": "a"}, {"id": "x", "path": "b"}]}
        self.assertTrue(self.validator.is_valid(cfg))
        with self.assertRaises(CheckError):
            parse_config(json.dumps(cfg))
