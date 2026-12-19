from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from novel_tools.detect import SAMPLE_LIMIT, _load_pairs, _verdict, analyze, char_sets

FIXTURE = Path(__file__).parent / "fixtures" / "繁体样例.txt"


class DictParseTest(unittest.TestCase):
    def test_load_pairs_skips_comments_and_blank_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "TSCharacters.txt"
            path.write_text("# 注释行\n\n門\t门 門\n缺值行\n乾\t干 幹\n", encoding="utf-8")
            with patch("novel_tools.detect._dict_dir", return_value=Path(tmp)):
                table = _load_pairs("TSCharacters.txt")
        self.assertEqual(table, {"門": {"门", "門"}, "乾": {"干", "幹"}})


class CharSetTest(unittest.TestCase):
    def test_sets_not_empty(self):
        trad, simp = char_sets()
        self.assertGreater(len(trad), 2000)
        self.assertGreater(len(simp), 2000)
        self.assertIn("門", trad)
        self.assertIn("门", simp)
        self.assertNotIn("门", trad)

    def test_sets_cached(self):
        self.assertIs(char_sets(), char_sets())


class VerdictTest(unittest.TestCase):
    def test_traditional(self):
        self.assertEqual(_verdict(1000, 300, 0), "繁体为主")

    def test_simplified(self):
        self.assertEqual(_verdict(1000, 0, 300), "简体为主")

    def test_mixed(self):
        self.assertEqual(_verdict(1000, 300, 300), "繁简混杂")

    def test_neutral(self):
        self.assertEqual(_verdict(1000, 1, 2), "繁简特征不明显（可能以中性字形为主）")

    def test_mostly_traditional_with_some_simplified(self):
        self.assertEqual(_verdict(1000, 300, 5), "偏繁体（含少量简体字）")

    def test_mostly_simplified_with_some_traditional(self):
        self.assertEqual(_verdict(1000, 5, 300), "偏简体（含少量繁体字）")

    def test_empty(self):
        self.assertEqual(_verdict(0, 0, 0), "无中文内容")


class AnalyzeTest(unittest.TestCase):
    def test_sample_is_plain_string(self):
        report = analyze("memory", "門門，酒館。走進。")
        self.assertIsInstance(report.sample, str)
        self.assertEqual(report.sample, "門館進")

    def test_sample_is_capped(self):
        # 真实繁体书会把全部不同证据字（最多 4098 个）挤进一行
        text = "".join(sorted(char_sets()[0])[: SAMPLE_LIMIT + 50]) * 2
        report = analyze("memory", text)
        self.assertTrue(report.sample.endswith("…"))
        self.assertEqual(len(report.sample), SAMPLE_LIMIT + 1)

    def test_dedupes_sample_by_first_occurrence(self):
        report = analyze("memory", "門門，館館。門")
        self.assertEqual(report.sample, "門館")

    def test_supplementary_plane_chars_count_as_cjk(self):
        # 证据字含 354 个 BMP 之外的繁体字；分母只数 BMP 会让每千字命中率超过 1000
        text = "𪙏" * 100 + "水" * 100
        report = analyze("memory", text)
        self.assertEqual(report.cjk, 200)
        self.assertLessEqual(report.trad_hits * 1000 / report.cjk, 1000)

    def test_traditional_fixture(self):
        report = analyze(FIXTURE, FIXTURE.read_text(encoding="utf-8"))
        self.assertEqual(report.encoding, "utf-8")
        self.assertGreater(report.cjk, 50)
        self.assertGreater(report.chapters, 0)
        self.assertGreater(report.trad_hits, report.simp_hits)
        self.assertIn("繁", report.verdict)
        self.assertGreaterEqual(report.indent_paragraphs, 3)
        self.assertTrue(report.sample)

    def test_simplified_text(self):
        text = "他走进酒馆，点了一碗面，看着窗外的风景，心里想着明天的路程。"
        report = analyze("memory", text)
        self.assertLess(report.trad_hits, report.simp_hits)
        self.assertIn("简", report.verdict)

    def test_mixed_text(self):
        report = analyze("memory", "門门" * 20)
        self.assertEqual(report.verdict, "繁简混杂")

    def test_neutral_text(self):
        report = analyze("memory", "山水日月天地人")
        self.assertEqual(report.trad_hits, 0)
        self.assertIn("不明显", report.verdict)

    def test_empty_text(self):
        report = analyze("memory", "")
        self.assertEqual(report.cjk, 0)
        self.assertEqual(report.verdict, "无中文内容")
        self.assertEqual(report.as_dict()["trad_per_k"], 0.0)

    def test_english_text_does_not_crash_as_dict(self):
        report = analyze("memory", "Chapter 1\nHello world.\n")
        data = report.as_dict()
        self.assertEqual(data["cjk"], 0)
        self.assertEqual(data["simp_per_k"], 0.0)

    def test_chapter_variants(self):
        text = (
            "第1章 开始\n"
            "第一百二十三回 归来\n"
            "第300话 决斗\n"
            "第12節 尾声\n"
            "第十二卷 外传\n"
            "番外 不属于章节统计\n"
        )
        self.assertEqual(analyze("memory", text).chapters, 5)

    def test_indent_paragraphs(self):
        text = "正文\n　　缩进一\n　　缩进二\n 半角缩进\n"
        self.assertEqual(analyze("memory", text).indent_paragraphs, 2)

    def test_lines_without_trailing_newline(self):
        report = analyze("memory", "第一行\n第二行")
        self.assertEqual(report.lines, 2)

    def test_lines_with_trailing_newline(self):
        report = analyze("memory", "第一行\n第二行\n")
        self.assertEqual(report.lines, 2)

    def test_as_dict_shape(self):
        report = analyze(FIXTURE, FIXTURE.read_text(encoding="utf-8"))
        data = report.as_dict()
        self.assertEqual(
            set(data),
            {
                "path",
                "encoding",
                "bom",
                "eol",
                "size",
                "chars",
                "cjk",
                "lines",
                "indent_paragraphs",
                "chapters",
                "trad_hits",
                "simp_hits",
                "trad_per_k",
                "simp_per_k",
                "verdict",
            },
        )
        self.assertEqual(data["encoding"], "utf-8")


if __name__ == "__main__":
    unittest.main()
