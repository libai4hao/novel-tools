from __future__ import annotations

import unittest

from novel_tools.suggest import collect_candidates, rank_candidates, suggest_candidates


class SuggestTest(unittest.TestCase):
    def test_counts_context_around_traditional_char(self):
        text = "哪吒走了。哪吒又来了。"
        self.assertEqual(suggest_candidates(text), [("哪吒", 2)])

    def test_longer_candidate_suppresses_equal_count_substring(self):
        text = "穿界門。穿界門。穿界門。"
        self.assertEqual(suggest_candidates(text), [("穿界門", 3)])

    def test_min_count_filters(self):
        text = "哪吒走了。妖怪閒者来了。"
        self.assertEqual(suggest_candidates(text, min_count=2), [])
        self.assertEqual(suggest_candidates(text, min_count=1), [("妖怪閒者", 1), ("哪吒", 1)])

    def test_window_is_counted_once_per_occurrence(self):
        self.assertEqual(collect_candidates("酒館裏")["酒館裏"], 1)
        self.assertEqual(suggest_candidates("酒館裏", min_count=2), [])
        self.assertEqual(collect_candidates("酒館裏。酒館裏。")["酒館裏"], 2)

    def test_window_stops_at_punctuation(self):
        counts = collect_candidates("前吒，林穹")
        self.assertIn("前吒", counts)
        self.assertNotIn("吒林", counts)

    def test_no_traditional_chars_returns_empty(self):
        self.assertEqual(suggest_candidates("这是一段简体文本。"), [])

    def test_rank_orders_by_count_then_length(self):
        counts = {"哪吒": 5, "穿界門": 5, "妖怪閒者": 2}
        self.assertEqual(
            rank_candidates(counts, min_count=1),
            [("穿界門", 5), ("哪吒", 5), ("妖怪閒者", 2)],
        )


if __name__ == "__main__":
    unittest.main()
