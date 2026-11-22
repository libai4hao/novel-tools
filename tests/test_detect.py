from __future__ import annotations

import unittest
from pathlib import Path

from novel_tools.detect import analyze, char_sets

FIXTURE = Path(__file__).parent / "fixtures" / "繁体样例.txt"


class CharSetTest(unittest.TestCase):
    def test_sets_not_empty(self):
        trad, simp = char_sets()
        self.assertGreater(len(trad), 2000)
        self.assertGreater(len(simp), 2000)
        self.assertIn("門", trad)
        self.assertIn("门", simp)


class AnalyzeTest(unittest.TestCase):
    def test_traditional_fixture(self):
        report = analyze(FIXTURE, FIXTURE.read_text(encoding="utf-8"))
        self.assertEqual(report.encoding, "utf-8")
        self.assertGreater(report.cjk, 50)
        self.assertGreater(report.chapters, 0)
        self.assertGreater(report.trad_hits, report.simp_hits)
        self.assertIn("繁", report.verdict)
        self.assertGreaterEqual(report.indent_paragraphs, 3)

    def test_simplified_text(self):
        text = "他走进酒馆，点了一碗面，看着窗外的风景，心里想着明天的路程。"
        report = analyze("memory", text)
        self.assertLess(report.trad_hits, report.simp_hits)
        self.assertIn("简", report.verdict)

    def test_empty_text(self):
        report = analyze("memory", "")
        self.assertEqual(report.cjk, 0)
        self.assertEqual(report.verdict, "无中文内容")


if __name__ == "__main__":
    unittest.main()
