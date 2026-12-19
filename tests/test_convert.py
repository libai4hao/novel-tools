from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from novel_tools.convert import (
    _converter,
    available_configs,
    changed_lines,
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

    def test_s2t_roundtrip(self):
        # 不含异体字的句子应能原样往返；「麵/麪」这类异体会归一到词典首选字形
        text = "我有一扇穿界門。他走進酒館。"
        self.assertEqual(convert_text(convert_text(text, "t2s"), "s2t"), text)

    def test_s2t_ambiguous_char(self):
        # 简体「干」在繁体里对应「乾 / 幹」，交给 OpenCC 的短语表处理
        self.assertIn("乾", convert_text("干燥", "s2t"))
        self.assertIn("幹", convert_text("干活", "s2t"))

    def test_s2tw_vocabulary(self):
        self.assertEqual(convert_text("头发长，里面有人。", "s2tw"), "頭髮長，裡面有人。")

    def test_empty_text(self):
        self.assertEqual(convert_text("", "t2s"), "")
        self.assertEqual(convert_text("", "t2s", protect=["穿界門"]), "")

    def test_ascii_untouched(self):
        self.assertEqual(convert_text("Chapter 1: OK!", "t2s"), "Chapter 1: OK!")

    def test_protect_words(self):
        out = convert_text(TRAD, "t2s", protect=["穿界門", "妖怪閒者"])
        self.assertIn("穿界門", out)
        self.assertIn("妖怪閒者", out)
        self.assertIn("走进酒馆", out)

    def test_protect_keeps_surrounding_context(self):
        out = convert_text("他推開穿界門走了進去。", "t2s", protect=["穿界門"])
        self.assertEqual(out, "他推开穿界門走了进去。")

    def test_protect_longest_match_wins(self):
        # 短词先匹配会把「後」转成「后」，导致长词被拆坏
        out = convert_text("穿界門後的酒館", "t2s", protect=["穿界門", "穿界門後"])
        self.assertIn("穿界門後", out)
        self.assertIn("酒馆", out)
        self.assertNotIn("穿界门", out)

    def test_protect_regex_metacharacters(self):
        out = convert_text("A+B(測試)与酒館", "t2s", protect=["A+B(測試)"])
        self.assertIn("A+B(測試)", out)
        self.assertIn("酒馆", out)

    def test_protect_repeated_and_boundary(self):
        out = convert_text("門門門", "t2s", protect=["門"])
        self.assertEqual(out, "門門門")
        out = convert_text("門與酒館", "t2s", protect=["門"])
        self.assertEqual(out, "門与酒馆")

    def test_protect_empty_list(self):
        self.assertEqual(convert_text(TRAD, "t2s", protect=[""]), convert_text(TRAD, "t2s"))
        self.assertEqual(convert_text(TRAD, "t2s", protect=[]), convert_text(TRAD, "t2s"))

    def test_protect_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "protect.txt"
            path.write_bytes(
                "\ufeff# 专名\r\n穿界門\r\n\r\n妖怪閒者\r\n".encode("utf-8")
            )
            self.assertEqual(load_protect_words(path), ["穿界門", "妖怪閒者"])

    def test_resolve_matrix(self):
        self.assertEqual(resolve_config("t", "s"), "t2s")
        self.assertEqual(resolve_config("s", "tw"), "s2tw")
        self.assertEqual(resolve_config("tw", "sp"), "tw2sp")
        self.assertEqual(resolve_config("hk", "s"), "hk2s")

    def test_resolve_rejects_unknown_combo(self):
        with self.assertRaises(ValueError) as ctx:
            resolve_config("tw", "hk")
        self.assertIn("支持的组合", str(ctx.exception))

    def test_resolve_identity_needs_no_conversion(self):
        # 同向不是错误：已简体的输入在 --to s 下应跳过，而不是让整批失败
        for code in ("s", "t"):
            with self.subTest(code=code):
                self.assertIsNone(resolve_config(code, code))

    def test_bad_opencc_config(self):
        with self.assertRaises(ValueError) as ctx:
            _converter("t2jp")
        self.assertIn("不支持", str(ctx.exception))

    def test_detect_script(self):
        self.assertEqual(detect_script(TRAD), "t")
        self.assertEqual(detect_script(SIMP), "s")
        self.assertEqual(detect_script("天地人"), "t")
        self.assertEqual(detect_script("門门"), "t")

    def test_detect_script_sample_window(self):
        text = "門" * 4 + "进" * 1000
        self.assertEqual(detect_script(text, sample_chars=4), "t")
        self.assertEqual(detect_script(text, sample_chars=1004), "s")

    def test_preview_pairs(self):
        pairs = preview_pairs("甲\n乙\n", "甲\n丙\n")
        self.assertEqual(pairs, [("乙", "丙")])

    def test_preview_pairs_limit(self):
        old = "\n".join(f"行{i}" for i in range(10))
        new = "\n".join(f"列{i}" for i in range(10))
        self.assertEqual(len(preview_pairs(old, new, limit=3)), 3)

    def test_preview_pairs_no_change(self):
        self.assertEqual(preview_pairs("甲\n乙", "甲\n乙"), [])

    def test_changed_lines_reports_total_beyond_limit(self):
        # --dry-run 以前把 5 条上限当总数，实际改 50 行也只报“5 处变化”
        old = "\n".join(f"行{i}" for i in range(50))
        new = "\n".join(f"列{i}" for i in range(50))
        total, pairs = changed_lines(old, new, limit=5)
        self.assertEqual(total, 50)
        self.assertEqual(len(pairs), 5)
        self.assertEqual(changed_lines("甲\n乙", "甲\n丙", limit=None), (1, [("乙", "丙")]))

    def test_configs_available(self):
        configs = available_configs()
        self.assertEqual(configs, sorted(configs))
        for name in ("t2s", "s2t", "s2tw", "tw2s", "tw2sp"):
            self.assertIn(name, configs)
        self.assertNotIn("t2jp", configs)


if __name__ == "__main__":
    unittest.main()
