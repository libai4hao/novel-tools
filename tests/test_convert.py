from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from novel_tools.convert import (
    available_configs,
    convert_text,
    detect_script,
    load_protect_words,
    preview_pairs,
    resolve_config,
)

TRAD = "我有一扇穿界門，作者妖怪閒者，走進酒館點了一碗麵。"
SIMP = "我有一扇穿界门，作者妖怪闲者，走进酒馆点了一碗面。"


class ConvertTest(unittest.TestCase):
    def test_t2s_basic(self):
        out = convert_text(TRAD, "t2s")
        self.assertEqual(out, "我有一扇穿界门，作者妖怪闲者，走进酒馆点了一碗面。")

    def test_phrase_context(self):
        # 词级转换，不能只做字形映射
        self.assertEqual(convert_text("頭髮長，幹活累。", "t2s"), "头发长，干活累。")
        self.assertEqual(convert_text("頭髮長，幹活累。", "s2t"), "頭髮長，幹活累。")

    def test_protect_words(self):
        out = convert_text(TRAD, "t2s", protect=["穿界門", "妖怪閒者"])
        self.assertIn("穿界門", out)
        self.assertIn("妖怪閒者", out)
        self.assertIn("走进酒馆", out)

    def test_protect_keeps_surrounding_context(self):
        out = convert_text("他推開穿界門走了進去。", "t2s", protect=["穿界門"])
        self.assertEqual(out, "他推开穿界門走了进去。")

    def test_protect_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "protect.txt"
            path.write_text("# 专名\n穿界門\n\n妖怪閒者\n", encoding="utf-8")
            words = load_protect_words(path)
            self.assertEqual(words, ["穿界門", "妖怪閒者"])

    def test_s2t_ambiguous_char(self):
        # 简体「干」在繁体里对应「乾 / 幹」，交给 OpenCC 的短语表处理
        self.assertIn("乾", convert_text("干燥", "s2t"))
        self.assertIn("幹", convert_text("干活", "s2t"))

    def test_resolve_matrix(self):
        self.assertEqual(resolve_config("t", "s"), "t2s")
        self.assertEqual(resolve_config("s", "tw"), "s2tw")
        with self.assertRaises(ValueError):
            resolve_config("tw", "hk")

    def test_detect_script(self):
        self.assertEqual(detect_script(TRAD), "t")
        self.assertEqual(detect_script(SIMP), "s")

    def test_preview_pairs(self):
        pairs = preview_pairs("甲\n乙\n", "甲\n丙\n")
        self.assertEqual(pairs, [("乙", "丙")])

    def test_configs_available(self):
        configs = available_configs()
        for name in ("t2s", "s2t", "s2tw", "tw2s"):
            self.assertIn(name, configs)


if __name__ == "__main__":
    unittest.main()
