from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("check_docs", ROOT / "scripts" / "check_docs.py")
assert _spec and _spec.loader
check_docs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_docs)


class DocsConsistencyTest(unittest.TestCase):
    def test_symbol_index_matches_code(self):
        self.assertEqual(check_docs.run_checks(), [])

    def test_every_source_module_indexed(self):
        entries = check_docs.parse_symbol_index(check_docs.CODE_MAP.read_text(encoding="utf-8"))
        indexed = {path for path, _ in entries}
        sources = {
            p.relative_to(ROOT).as_posix() for p in (ROOT / "src").rglob("*.py")
        }
        self.assertTrue(sources.issubset(indexed), f"未登记模块: {sources - indexed}")

    def test_version_matches_package(self):
        project, package = check_docs.declared_versions()
        self.assertTrue(project)
        self.assertEqual(check_docs.check_version(project, package), [])

    def test_version_mismatch_is_reported(self):
        issues = check_docs.check_version("0.0.1", "0.0.2")
        self.assertEqual(len(issues), 1, issues)
        self.assertIn("版本号不一致", issues[0])

    def test_cli_options_documented(self):
        subcommands, options, _ = check_docs.cli_surface()
        self.assertIn("convert", subcommands)
        self.assertIn("--in-place", options)

    def test_index_parse_does_not_bleed_sections(self):
        entries = check_docs.parse_symbol_index(check_docs.CODE_MAP.read_text(encoding="utf-8"))
        self.assertTrue(all(path.startswith("src/") for path, _ in entries))

    def test_checker_detects_bogus_symbol(self):
        entries = check_docs.parse_symbol_index(check_docs.CODE_MAP.read_text(encoding="utf-8"))
        entries.append(("src/novel_tools/cli.py", "fake_fn"))
        issues = check_docs.check_symbol_index(entries)
        self.assertTrue(any("fake_fn" in issue for issue in issues))

    def test_checker_detects_bad_option_command_and_link(self):
        issues = check_docs.check_docs_text(
            "fake.md",
            "novel convert --fake-opt\nnovel explode\ndocs/NOPE.md",
            options={"--to"},
            subcommands={"convert", "detect"},
        )
        self.assertEqual(len(issues), 3, issues)


if __name__ == "__main__":
    unittest.main()
