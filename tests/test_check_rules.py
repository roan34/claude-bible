"""Small, self-contained CLI fixtures for scripts/check_rules.py."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
CHECKER = REPOSITORY_ROOT / "scripts" / "check_rules.py"
GOOD_RULE = """---
title: \"A test rule\"
type: reglament
date_established: 2026-01-02
status: active
origin: owner
authored_by: contributor
audience: both
---
Rule body.
"""


class CheckRulesTests(unittest.TestCase):
    def run_checker(self, *arguments: str | Path, script: Path = CHECKER) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(script), *(str(argument) for argument in arguments)],
            cwd=script.resolve().parent.parent,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_frontmatter_accepts_good_rule_and_counts_skipped_file(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            rules = Path(temporary)
            (rules / "good.md").write_text(GOOD_RULE, encoding="utf-8")
            (rules / "no-frontmatter.md").write_text("Plain prose.\n", encoding="utf-8")

            result = self.run_checker("frontmatter", rules)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("1 checked, 1 skipped, 0 error(s)", result.stdout)

    def test_frontmatter_reports_missing_authored_by(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            rules = Path(temporary)
            (rules / "missing.md").write_text(
                GOOD_RULE.replace("authored_by: contributor\n", ""), encoding="utf-8"
            )
            result = self.run_checker("frontmatter", rules)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("authored_by: missing required field", result.stderr)

    def test_frontmatter_rejects_unknown_status(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            rules = Path(temporary)
            (rules / "bad-status.md").write_text(
                GOOD_RULE.replace("status: active", "status: unknown"), encoding="utf-8"
            )
            result = self.run_checker("frontmatter", rules)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("status: unknown value 'unknown'", result.stderr)

    def test_pointers_resolve_extensionless_and_explicit_md_names(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            rules = root / "rules"
            rules.mkdir()
            (rules / "one.md").write_text("one\n", encoding="utf-8")
            (rules / "two.md").write_text("two\n", encoding="utf-8")
            index = root / "index.md"
            index.write_text("Canon: `one`\nCanon: `two.md`\n", encoding="utf-8")
            result = self.run_checker("pointers", index, rules)

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("2 pointers, 2 resolved", result.stdout)

    def test_pointers_fail_when_one_pointer_is_dead(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            rules = root / "rules"
            rules.mkdir()
            (rules / "exists.md").write_text("ok\n", encoding="utf-8")
            index = root / "index.md"
            index.write_text("Canon: `exists`\nCanon: `missing`\n", encoding="utf-8")
            result = self.run_checker("pointers", index, rules)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("2 pointers, 1 resolved", result.stdout)
        self.assertIn("unresolved Canon pointer 'missing'", result.stderr)

    def test_pointers_fail_when_index_has_no_pointers(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            rules = root / "rules"
            rules.mkdir()
            index = root / "index.md"
            index.write_text("No pointers here.\n", encoding="utf-8")
            result = self.run_checker("pointers", index, rules)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("0 pointers, 0 resolved", result.stdout)

    def make_mirror_fixture(self, root: Path) -> Path:
        script_dir = root / "scripts"
        docs_dir = root / "docs"
        plugin_root = root / "plugin" / "skills" / "rules-as-files"
        source_templates = root / "templates"
        plugin_templates = plugin_root / "templates"
        for directory in (script_dir, docs_dir, plugin_templates, source_templates):
            directory.mkdir(parents=True, exist_ok=True)

        (docs_dir / "SPEC.md").write_bytes(b"spec\n")
        (plugin_root / "SPEC.md").write_bytes(b"spec\n")
        for name in (
            "decision-memo-template.md",
            "declined-decisions-template.md",
            "rule-template.md",
        ):
            (source_templates / name).write_bytes(b"template\n")
            (plugin_templates / name).write_bytes(b"template\n")
        (source_templates / "project-agent-instructions.md").write_bytes(b"root-only\n")
        script = script_dir / "check_rules.py"
        shutil.copyfile(CHECKER, script)
        return script

    def test_mirror_passes_on_repository(self) -> None:
        result = self.run_checker("mirror")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Mirror check passed", result.stdout)

    def test_mirror_detects_spec_copy_drift(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            script = self.make_mirror_fixture(root)
            (root / "plugin" / "skills" / "rules-as-files" / "SPEC.md").write_bytes(
                b"changed spec\n"
            )
            result = self.run_checker("mirror", script=script)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SPEC.md: differs", result.stderr)

    def test_mirror_detects_plugin_template_drift(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            script = self.make_mirror_fixture(root)
            (root / "plugin" / "skills" / "rules-as-files" / "templates" / "rule-template.md").write_bytes(
                b"changed template\n"
            )
            result = self.run_checker("mirror", script=script)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("rule-template.md: differs", result.stderr)

    def test_mirror_detects_missing_plugin_template(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            script = self.make_mirror_fixture(root)
            (root / "plugin" / "skills" / "rules-as-files" / "templates" / "rule-template.md").unlink()
            result = self.run_checker("mirror", script=script)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("rule-template.md: mirror file is missing", result.stderr)


if __name__ == "__main__":
    unittest.main()
