"""文本体检：繁简倾向、章节数、段落缩进等。

繁简判断不靠猜：OpenCC 自带 TSCharacters（繁→简字形表）与 STCharacters（简→繁字形表），
取两张表里“只此一家”的字形作为证据字，按每千字命中率下结论。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

CHAPTER_RE = re.compile(r"^\s{0,4}第\s*[0-9零一二三四五六七八九十百千万两]{1,9}\s*[章節节回話话卷集部篇]", re.MULTILINE)
INDENT_RE = re.compile(r"^\u3000\u3000", re.MULTILINE)
SAMPLE_LIMIT = 40  # 样例只展示前 40 个不同证据字


def _is_cjk(code: int) -> bool:
    """汉字判定：BMP 基本区 / 扩展 A / 兼容区 / 扩展 B 及以后。

    证据字表里含 354 个 BMP 之外的繁体字；分母只数 BMP 会让每千字命中率超过 1000。
    """
    return (
        0x3400 <= code <= 0x4DBF
        or 0x4E00 <= code <= 0x9FFF
        or 0xF900 <= code <= 0xFAFF
        or 0x20000 <= code <= 0x3FFFF
    )


def _dict_dir() -> Path:
    import opencc

    return Path(opencc.__file__).parent / "dictionary"


def _load_pairs(name: str) -> dict[str, set[str]]:
    table: dict[str, set[str]] = {}
    path = _dict_dir() / name
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        key, _, values = line.partition("\t")
        if not values:
            continue
        table[key.strip()] = {v for v in values.split() if v}
    return table


@lru_cache(maxsize=1)
def char_sets() -> tuple[frozenset[str], frozenset[str]]:
    """返回 (繁体专属字, 简体专属字)。"""
    ts = _load_pairs("TSCharacters.txt")  # 繁体 -> 简体
    st = _load_pairs("STCharacters.txt")  # 简体 -> 繁体
    trad_only = frozenset(k for k, v in ts.items() if k not in v)
    simp_only = frozenset(k for k, v in st.items() if k not in v)
    return trad_only, simp_only


@dataclass
class Report:
    path: str
    encoding: str
    bom: bool
    eol: str
    size: int
    chars: int
    cjk: int
    lines: int
    indent_paragraphs: int
    chapters: int
    trad_hits: int
    simp_hits: int
    verdict: str
    sample: str = ""

    def as_dict(self) -> dict:
        return {
            "path": self.path,
            "encoding": self.encoding,
            "bom": self.bom,
            "eol": self.eol,
            "size": self.size,
            "chars": self.chars,
            "cjk": self.cjk,
            "lines": self.lines,
            "indent_paragraphs": self.indent_paragraphs,
            "chapters": self.chapters,
            "trad_hits": self.trad_hits,
            "simp_hits": self.simp_hits,
            "trad_per_k": round(self.trad_hits * 1000 / self.cjk, 2) if self.cjk else 0.0,
            "simp_per_k": round(self.simp_hits * 1000 / self.cjk, 2) if self.cjk else 0.0,
            "verdict": self.verdict,
        }


def _verdict(cjk: int, trad: int, simp: int) -> str:
    if cjk == 0:
        return "无中文内容"
    trad_k = trad * 1000 / cjk
    simp_k = simp * 1000 / cjk
    if trad_k >= 8 and simp_k < 3:
        return "繁体为主"
    if simp_k >= 8 and trad_k < 3:
        return "简体为主"
    if trad_k >= 8 and simp_k >= 8:
        return "繁简混杂"
    if trad_k < 3 and simp_k < 3:
        return "繁简特征不明显（可能以中性字形为主）"
    if trad_k > simp_k:
        return "偏繁体（含少量简体字）"
    return "偏简体（含少量繁体字）"


def analyze(path: str | Path, text: str, meta=None) -> Report:
    from .encoding import TextMeta

    if meta is None:
        meta = TextMeta(
            encoding="utf-8",
            bom=False,
            eol="lf",
            size=len(text.encode("utf-8", errors="replace")),
            lines=text.count("\n") + (0 if text.endswith("\n") or not text else 1),
        )

    trad_only, simp_only = char_sets()
    cjk = 0
    trad = simp = 0
    sample: list[str] = []
    seen_sample: set[str] = set()
    for ch in text:
        if _is_cjk(ord(ch)):
            cjk += 1
        if ch in trad_only:
            trad += 1
            if ch not in seen_sample and len(seen_sample) < SAMPLE_LIMIT:
                seen_sample.add(ch)
                sample.append(ch)
        elif ch in simp_only:
            simp += 1

    return Report(
        path=str(path),
        encoding=meta.encoding,
        bom=meta.bom,
        eol=meta.eol,
        size=meta.size,
        chars=len(text),
        cjk=cjk,
        lines=meta.lines,
        indent_paragraphs=len(INDENT_RE.findall(text)),
        chapters=len(CHAPTER_RE.findall(text)),
        trad_hits=trad,
        simp_hits=simp,
        verdict=_verdict(cjk, trad, simp),
        sample="".join(sample) + ("…" if len(seen_sample) >= SAMPLE_LIMIT else ""),
    )
