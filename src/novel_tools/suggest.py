"""保护词候选：扫描残留的繁体证据字，统计其周围的 2–4 字片段。"""

from __future__ import annotations

from collections import Counter

from .detect import _is_cjk, char_sets

# 片段两端是这些虚词/动词时，基本不是专名，直接跳过
EDGE_CHARS = frozenset(
    "的了是在有和就不人都一这中大为上个国我以要他时来用们生到作地于出会可也对于能下而过天去"
    "走说道笑着看过想问站坐躺喊叫便才却竟还正将把被让给向从又"
)

WINDOW_SIZES = (2, 3, 4)


def collect_candidates(text: str) -> Counter[str]:
    """统计包含残留繁体证据字的 2–4 字片段。"""
    trad_only, _ = char_sets()
    length = len(text)
    # 预热 CJK 判定，避免在同一窗口里对同一字符反复做范围比较
    cjk_flags = [_is_cjk(ord(ch)) for ch in text]
    counts: Counter[str] = Counter()
    seen_windows: set[int] = set()
    for index, char in enumerate(text):
        if char not in trad_only:
            continue
        for size in WINDOW_SIZES:
            for offset in range(size):
                start = index - offset
                end = start + size
                if start < 0 or end > length:
                    continue
                key = start * 8 + size  # 一个起点最多对应 3 种窗口，乘 8 足够区分
                if key in seen_windows:
                    continue
                seen_windows.add(key)
                if not all(cjk_flags[start:end]):
                    continue
                window = text[start:end]
                if window[0] in EDGE_CHARS or window[-1] in EDGE_CHARS:
                    continue
                counts[window] += 1
    return counts


def rank_candidates(counts: Counter[str], min_count: int = 2, top: int = 20) -> list[tuple[str, int]]:
    """次数过滤 + 「同次数长片段覆盖短片段」。

    覆盖判定按次数分组、先把已保留片段的子串登记进集合，再查表剔除，
    复杂度从「每个候选扫一遍全部已保留项」（O(n²)，4.5 万候选要 100 秒以上）
    降到与候选数线性相关。
    """
    by_count: dict[int, list[str]] = {}
    for word, count in counts.items():
        if count >= min_count:
            by_count.setdefault(count, []).append(word)

    suppressed: dict[int, set[str]] = {}
    kept: list[tuple[str, int]] = []
    for count, words in by_count.items():
        bucket = suppressed.setdefault(count, set())
        for word in sorted(words, key=lambda w: (-len(w), w)):
            if word in bucket:
                continue
            kept.append((word, count))
            # 同次数的更长片段包含本片段时，短片段不再单独输出
            for size in range(1, len(word)):
                for start in range(len(word) - size + 1):
                    bucket.add(word[start : start + size])

    kept.sort(key=lambda item: (-item[1], -len(item[0]), item[0]))
    return kept[:top]


def suggest_candidates(text: str, min_count: int = 2, top: int = 20) -> list[tuple[str, int]]:
    """返回 `(候选片段, 次数)`，按次数与长度排序。

    只扫描 `char_sets()` 里的繁体专属字（转换后仍残留的字），因此建议对
    转换后的文件使用；已被 OpenCC 正确转换的专名不会出现在候选里。
    """
    return rank_candidates(collect_candidates(text), min_count, top)
