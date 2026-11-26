"""保护词候选：扫描残留的繁体证据字，统计其周围的 2–4 字片段。"""

from __future__ import annotations

import re
from collections import Counter

from .detect import char_sets

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")

# 片段两端是这些虚词/动词时，基本不是专名，直接跳过
EDGE_CHARS = frozenset(
    "的了是在有和就不人都一这中大为上个国我以要他时来用们生到作地于出会可也对于能下而过天去"
    "走说道笑着看过想问站坐躺喊叫便才却竟还正将把被让给向从又"
)

WINDOW_SIZES = (2, 3, 4)


def _is_cjk(text: str) -> bool:
    return bool(CJK_RE.match(text))


def collect_candidates(text: str) -> Counter[str]:
    """统计包含残留繁体证据字的 2–4 字片段。"""
    trad_only, _ = char_sets()
    counts: Counter[str] = Counter()
    seen_windows: set[tuple[int, int]] = set()
    for index, char in enumerate(text):
        if char not in trad_only:
            continue
        for size in WINDOW_SIZES:
            for offset in range(size):
                start = index - offset
                end = start + size
                if start < 0 or end > len(text):
                    continue
                key = (start, size)
                if key in seen_windows:
                    continue
                seen_windows.add(key)
                window = text[start:end]
                if not all(_is_cjk(c) for c in window):
                    continue
                if window[0] in EDGE_CHARS or window[-1] in EDGE_CHARS:
                    continue
                counts[window] += 1
    return counts


def rank_candidates(counts: Counter[str], min_count: int = 2, top: int = 20) -> list[tuple[str, int]]:
    candidates = [(word, count) for word, count in counts.items() if count >= min_count]
    # 次数相同时，长片段覆盖短片段（穿界門 602 次 vs 界門 602 次）
    kept: list[tuple[str, int]] = []
    for word, count in sorted(candidates, key=lambda item: (-len(item[0]), -item[1])):
        if any(word != other and word in other and count == other_count for other, other_count in kept):
            continue
        kept.append((word, count))
    kept.sort(key=lambda item: (-item[1], -len(item[0]), item[0]))
    return kept[:top]


def suggest_candidates(text: str, min_count: int = 2, top: int = 20) -> list[tuple[str, int]]:
    """返回 `(候选片段, 次数)`，按次数与长度排序。

    只扫描 `char_sets()` 里的繁体专属字（转换后仍残留的字），因此建议对
    转换后的文件使用；已被 OpenCC 正确转换的专名不会出现在候选里。
    """
    return rank_candidates(collect_candidates(text), min_count, top)
