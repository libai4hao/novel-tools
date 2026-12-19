"""繁简 / 地区用字转换，带“保护词”能力。

保护词解决小说专名问题：人名、功法名、地名里的字（如「乾」「後」）如果被整篇转掉，
读者就对不上号了。做法是把原文按保护词切开，只对切出来的普通片段调用 OpenCC。
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

# (source, target) -> OpenCC config
CONFIG_MATRIX: dict[tuple[str, str], str] = {
    ("t", "s"): "t2s",
    ("t", "tw"): "t2tw",
    ("t", "hk"): "t2hk",
    ("s", "t"): "s2t",
    ("s", "tw"): "s2tw",
    ("s", "hk"): "s2hk",
    ("tw", "s"): "tw2s",
    ("tw", "sp"): "tw2sp",  # 台湾正体 -> 简体（含大陆词汇替换）
    ("hk", "s"): "hk2s",
}

TARGET_NAMES = {
    "s": "简体中文",
    "t": "繁体中文（通用）",
    "tw": "台湾正体",
    "hk": "香港繁体",
    "sp": "简体中文（含大陆词汇，仅用于 --from tw）",
}

SOURCE_ALIASES = {"auto": "auto", "t": "t", "s": "s", "tw": "tw", "hk": "hk"}


@lru_cache(maxsize=16)
def _converter(config: str):
    from opencc import OpenCC

    try:
        return OpenCC(config)
    except Exception as exc:  # noqa: BLE001 - 统一转成可读错误
        raise ValueError(
            f"不支持的 OpenCC 配置 {config!r}；可用配置见 `novel configs`。原始错误: {exc}"
        ) from exc


def resolve_config(source: str, target: str) -> str | None:
    """返回 OpenCC 配置；源语与目标语相同时返回 None，表示无需转换。

    同向（s→s、t→t、tw→tw）以前会抛「不支持的组合」，让已经简体的输入
    在 `--to s` 下直接失败，混排目录还会拖垮整批。这里显式建模为「无需转换」。
    """
    if source == target:
        return None
    key = (source, target)
    if key not in CONFIG_MATRIX:
        supported = ", ".join(f"{s}->{t}" for s, t in CONFIG_MATRIX)
        raise ValueError(f"不支持从 {source} 转到 {target}；支持的组合: {supported}")
    return CONFIG_MATRIX[key]


def available_configs() -> list[str]:
    import opencc

    cfg_dir = Path(opencc.__file__).parent / "config"
    return sorted(p.stem for p in cfg_dir.glob("*.json"))


def load_protect_words(path: str | Path) -> list[str]:
    """读取保护词表：一行一词，空行与 # 注释忽略。"""
    words = []
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            words.append(line)
    return words


def convert_text(text: str, config: str, protect: list[str] | None = None) -> str:
    """按配置转换整段文本。"""
    conv = _converter(config)
    if not protect:
        return conv.convert(text)

    words = sorted({w for w in protect if w}, key=len, reverse=True)
    if not words:
        return conv.convert(text)
    pattern = re.compile("|".join(re.escape(w) for w in words))

    out: list[str] = []
    last = 0
    for match in pattern.finditer(text):
        start, end = match.span()
        if start > last:
            out.append(conv.convert(text[last:start]))
        out.append(match.group(0))
        last = end
    if last < len(text):
        out.append(conv.convert(text[last:]))
    return "".join(out)


def detect_script(text: str, sample_chars: int = 200_000) -> str:
    """粗判源文本倾向，供 --from auto 使用：t / s。"""
    from .detect import char_sets

    trad_only, simp_only = char_sets()
    sample = text[:sample_chars]
    trad = sum(1 for ch in sample if ch in trad_only)
    simp = sum(1 for ch in sample if ch in simp_only)
    if trad >= 3 and trad > simp * 3:
        return "t"
    if simp >= 3 and simp > trad:
        return "s"
    if trad > simp:
        return "t"
    if simp > trad:
        return "s"
    return "t"


def changed_lines(old: str, new: str, limit: int | None = None) -> tuple[int, list[tuple[str, str]]]:
    """一次扫描同时得到「变化行总数」与前 `limit` 行对照。

    `--dry-run` 以前把 `preview_pairs` 的 5 条上限当成总数打印（实际改了 50 行也报“5 处”），
    这里把总数和样本分开返回。
    """
    total = 0
    pairs: list[tuple[str, str]] = []
    for before, after in zip(old.splitlines(), new.splitlines()):
        if before == after:
            continue
        total += 1
        if limit is None or len(pairs) < limit:
            pairs.append((before, after))
    return total, pairs


def preview_pairs(old: str, new: str, limit: int = 5) -> list[tuple[str, str]]:
    """挑出前几行真正发生变化的对照，用于 --dry-run。"""
    return changed_lines(old, new, limit)[1]
