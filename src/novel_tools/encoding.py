"""文本文件编码 / BOM / 换行符的嗅探与读写。

小说 txt 常见的坑：GB18030 老文本、带 BOM 的 UTF-8、CRLF 混写。
读写全程按二进制处理，避免 Python 文本模式在 Windows 上偷偷改写换行符。
"""

from __future__ import annotations

import errno
import os
import stat
import tempfile
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

_BOMS: tuple[tuple[bytes, str], ...] = (
    (b"\xef\xbb\xbf", "utf-8"),
    (b"\xff\xfe", "utf-16-le"),
    (b"\xfe\xff", "utf-16-be"),
)
_UNSUPPORTED_BOMS: tuple[tuple[bytes, str], ...] = (
    (b"\xff\xfe\x00\x00", "utf-32-le"),
    (b"\x00\x00\xfe\xff", "utf-32-be"),
)

# UTF-16 只按 BOM 识别：无 BOM 时任何字节流都能“解码成功”，误判代价太高
LEGACY_CANDIDATES = ("gb18030", "big5", "shift_jis")
SNIFF_BYTES = 1 << 20  # 1 MiB 采样足够判断编码
FULLWIDTH_KANA_BONUS = 1.5  # 全角假名占比对 Shift-JIS 的加分权重
HALFWIDTH_KANA_PENALTY = 1.5  # 半角假名几乎只出现在字节误解码里

# 输入 / 输出编码别名：统一在编码层归一，避免 CLI 与 IO 各自维护一份
ENCODING_ALIASES = {
    "utf8": "utf-8",
    "utf-8-sig": "utf-8",
    "gbk": "gb18030",
    "gb2312": "gb18030",
    "gb-2312": "gb18030",
    "sjis": "shift_jis",
    "shift-jis": "shift_jis",
    "cp932": "shift_jis",
    "utf16": "utf-16",
    "utf-16le": "utf-16-le",
    "utf-16be": "utf-16-be",
}


@dataclass
class TextMeta:
    """一次读取得到的文件元信息。"""

    encoding: str
    bom: bool
    eol: str  # "lf" | "crlf" | "cr" | "mixed"
    size: int
    lines: int

    def as_dict(self) -> dict:
        return {
            "encoding": self.encoding,
            "bom": self.bom,
            "eol": self.eol,
            "size": self.size,
            "lines": self.lines,
        }


def _cjk_ratio(text: str) -> float:
    """中日韩字符占比，用于在多个候选编码中择优。"""
    if not text:
        return 0.0
    cjk = 0
    other = 0
    for ch in text:
        code = ord(ch)
        if (
            0x4E00 <= code <= 0x9FFF
            or 0x3400 <= code <= 0x4DBF
            or 0x20000 <= code <= 0x2FA1F
            or 0x3000 <= code <= 0x303F
            or 0xFF00 <= code <= 0xFFEF
        ):
            cjk += 1
        elif ch in "\r\n\t":
            continue
        elif unicodedata.category(ch) in ("Cn", "Co", "Cs"):
            other += 2  # 未分配/私用区字符，几乎肯定是错判编码
        else:
            other += 1
    return cjk / (cjk + other)


def _kana_ratios(text: str) -> tuple[float, float]:
    """返回 (全角假名占比, 半角假名占比)，空白不计入分母。"""
    chars = [ch for ch in text if ch not in "\r\n\t"]
    if not chars:
        return 0.0, 0.0
    total = len(chars)
    fullwidth = sum(1 for ch in chars if 0x3040 <= ord(ch) <= 0x30FF or 0x31F0 <= ord(ch) <= 0x31FF)
    halfwidth = sum(1 for ch in chars if 0xFF61 <= ord(ch) <= 0xFF9F)
    return fullwidth / total, halfwidth / total


def _legacy_score(encoding: str, text: str) -> float:
    """候选编码的可信度打分：CJK 占比是主判据，假名只在 Shift-JIS 下加分。

    早期实现把「是否含全角假名」当成最高优先级，结果 Big5 文本被 gb18030 误解码出
    零星假名后会反超正确的 big5（CJK 占比 0.18 vs 1.00），整本书静默变乱码。
    这里把假名改成按占比加分/扣分：真日文的假名占比通常在 0.2 以上，
    而误解码产出的假名既少又常夹半角片假名。
    """
    score = _cjk_ratio(text)
    fullwidth, halfwidth = _kana_ratios(text)
    score -= HALFWIDTH_KANA_PENALTY * halfwidth
    if encoding == "shift_jis":
        score += FULLWIDTH_KANA_BONUS * fullwidth
    return score


def _decode_prefix(data: bytes, encoding: str) -> str:
    """解码采样前缀；末尾被截断的多字节字符最多回退 7 字节。

    回退不会把样本整个剥空：短样本被剥空后会“解码成功”成空串，
    让任何字节流都能冒充 UTF-8，进而给出错误的 `--encoding` 提示。
    """
    if not data:
        return ""
    last_error: UnicodeDecodeError | None = None
    for trim in range(min(8, len(data))):
        chunk = data[: len(data) - trim] if trim else data
        try:
            return chunk.decode(encoding)
        except UnicodeDecodeError as exc:
            last_error = exc
    assert last_error is not None
    raise last_error


def sniff_encoding(raw: bytes) -> tuple[str, bool]:
    """识别编码，返回 (编码名, 是否带 BOM)。"""
    for bom, enc in _UNSUPPORTED_BOMS:
        if raw.startswith(bom):
            raise ValueError(f"不支持的 {enc.upper()} BOM；请先转换为 UTF-8 或 UTF-16")
    for bom, enc in _BOMS:
        if raw.startswith(bom):
            return enc, True

    sample = raw[:SNIFF_BYTES]
    try:
        _decode_prefix(sample, "utf-8")
        return "utf-8", False
    except UnicodeDecodeError:
        pass

    best_enc, best_score = "", float("-inf")
    for enc in LEGACY_CANDIDATES:
        try:
            text = _decode_prefix(sample, enc)
        except (UnicodeDecodeError, LookupError):
            continue
        score = _legacy_score(enc, text)
        if score > best_score:
            best_enc, best_score = enc, score

    return (best_enc or "utf-8"), False


def _eol_from_counts(crlf: int, cr: int, lf: int) -> str:
    counts = {"crlf": crlf, "cr": cr, "lf": lf}
    total = crlf + cr + lf
    if total == 0:
        return "lf"
    styles = [name for name, count in counts.items() if count]
    if len(styles) > 1:
        dominant = max(counts.values())
        if (total - dominant) / total >= 0.01:
            return "mixed"
    return max(counts.items(), key=lambda kv: kv[1])[0]


def sniff_eol(raw: bytes) -> str:
    """按字节判断换行风格；两种以上风格各占 1% 以上时判为 mixed。"""
    sample = raw[:SNIFF_BYTES]
    crlf = sample.count(b"\r\n")
    return _eol_from_counts(crlf, sample.count(b"\r") - crlf, sample.count(b"\n") - crlf)


def sniff_eol_text(text: str) -> str:
    """按解码后的文本判断换行；UTF-16 等编码在字节层看不到 CRLF。"""
    crlf = text.count("\r\n")
    return _eol_from_counts(crlf, text.count("\r") - crlf, text.count("\n") - crlf)


def _line_count(text: str) -> int:
    if not text:
        return 0
    crlf = text.count("\r\n")
    breaks = crlf + (text.count("\r") - crlf) + (text.count("\n") - crlf)
    return breaks + (0 if text.endswith(("\r", "\n")) else 1)


def normalize_encoding(name: str) -> str:
    """把编码别名归一成内部名字；表里没有的只做小写直通。"""
    lowered = name.strip().lower()
    return ENCODING_ALIASES.get(lowered, lowered)


def _resolve_explicit(encoding: str, raw: bytes) -> tuple[str, bool]:
    """处理 `--encoding` 指定的编码：归一别名，并判定 BOM。

    `utf-16` 不带字节序信息，只能靠 BOM 定夺；无 BOM 时直接报错，
    而不是让某个平台默认值猜一个方向。
    """
    encoding = normalize_encoding(encoding)
    for candidate_bom, candidate_enc in _BOMS:
        if candidate_enc == encoding and raw.startswith(candidate_bom):
            return encoding, True
    if encoding == "utf-16":
        if raw.startswith(b"\xff\xfe"):
            return "utf-16-le", True
        if raw.startswith(b"\xfe\xff"):
            return "utf-16-be", True
        raise ValueError("utf-16 需要 BOM 才能确定字节序；请用 --encoding utf-16-le 或 utf-16-be")
    return encoding, False


def read_text(path: str | Path, encoding: str = "auto") -> tuple[str, TextMeta]:
    """读取全文，按需自动识别编码；解码失败时给出明确提示。"""
    path = Path(path)
    raw = path.read_bytes()
    bom = False
    if encoding == "auto":
        encoding, bom = sniff_encoding(raw)
    else:
        encoding, bom = _resolve_explicit(encoding, raw)

    try:
        text = raw.decode(encoding)
    except LookupError as exc:
        raise ValueError(f"不支持的编码 {encoding!r}") from exc
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"{path} 无法按 {encoding} 解码（字节位置 {exc.start}）。"
            f"可用 --encoding 指定，例如 --encoding gb18030"
        ) from exc

    if bom:
        text = text.lstrip("\ufeff")

    eol = sniff_eol_text(text)
    return text, TextMeta(
        encoding=encoding,
        bom=bom,
        eol=eol,
        size=len(raw),
        lines=_line_count(text),
    )


def _apply_eol(text: str, eol: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if eol == "crlf":
        return text.replace("\n", "\r\n")
    if eol == "cr":
        return text.replace("\n", "\r")
    return text


BOM_ENCODINGS = ("utf-8", "utf-16-le", "utf-16-be")


def encode_text(text: str, encoding: str, bom: bool, eol: str = "keep") -> bytes:
    """按目标编码 / BOM / 换行规则产出字节串。

    只认带字节序的 UTF-16 名字：`utf-16` 交给 Python 编解码器会**自带 BOM**，
    与 `--bom no` 的语义冲突，因此在入口就归一成 LE/BE。
    """
    payload = text if eol == "keep" else _apply_eol(text, eol)
    codec = normalize_encoding(encoding)
    if codec == "utf-16":  # 无字节序信息，默认小端，与 BOM 字节序一致
        codec = "utf-16-le"
    if bom and codec not in BOM_ENCODINGS:
        raise ValueError(f"{codec} 不支持 BOM，请用 --bom no 或改用 UTF-8")
    data = payload.encode(codec)
    if not bom:
        return data
    if codec == "utf-8":
        return b"\xef\xbb\xbf" + data
    if codec == "utf-16-le":
        return b"\xff\xfe" + data
    return b"\xfe\xff" + data


def _replace_with_retry(src: Path, dst: Path, attempts: int = 20, delay: float = 0.02) -> None:
    """Windows 上多进程同时替换同一目标时偶发 PermissionError，短暂重试即可。"""
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(delay)


# 常见于 FAT32 / SMB / 部分容器卷：不支持硬链接，或不允许创建
LINK_UNSUPPORTED_ERRNOS = frozenset(
    code
    for code in (
        errno.EPERM,
        errno.EACCES,
        errno.EXDEV,
        errno.ENOSYS,
        errno.EINVAL,
        getattr(errno, "EOPNOTSUPP", None),
        getattr(errno, "ENOTSUP", None),
    )
    if code is not None
)


def _exists_error(path: Path) -> FileExistsError:
    return FileExistsError(f"{path} 已存在，使用 --force 覆盖")


def _read_umask() -> int:
    """读取进程 umask（不可避免要短暂改写全局值，放在导入期单线程完成）。"""
    current = os.umask(0o022)
    os.umask(current)
    return current


# `tempfile.mkstemp` 固定建 0600 的临时文件；新目标若直接沿用，产出会变成仅属主可读。
# 按 umask 还原常规权限，覆盖已有文件时仍然保留原模式。
DEFAULT_FILE_MODE = 0o666 & ~_read_umask()


def _claim_target(tmp: Path, path: Path) -> None:
    """不覆盖模式：优先硬链接原子抢占。

    文件系统不支持硬链接时，退化为 `O_CREAT|O_EXCL` 原子占位，再用临时文件替换占位符。
    占位期间目标是一个空文件，但只有抢占成功的一方会继续写；替换失败会删掉占位符。
    """
    try:
        os.link(tmp, path)  # 目标已存在时原子失败
        return
    except FileExistsError as exc:
        raise _exists_error(path) from exc
    except OSError as exc:
        if exc.errno not in LINK_UNSUPPORTED_ERRNOS:
            raise

    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0))
    except FileExistsError as exc:
        raise _exists_error(path) from exc
    try:
        os.close(fd)
        _replace_with_retry(tmp, path)
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def write_text(
    path: str | Path,
    text: str,
    encoding: str,
    bom: bool = False,
    eol: str = "keep",
    overwrite: bool = True,
) -> Path:
    """全量写出，原子替换。

    - 临时文件名随机（`.<目标名>.<随机>.tmp`），多进程写同一目标不会串写；
    - `overwrite=False` 用硬链接原子抢占，文件系统不支持硬链接时退化为 `O_EXCL` 占位；
    - 任何异常都会删除临时文件，原目标保持原状。
    """
    path = Path(path)
    if path.exists() and not overwrite:
        raise _exists_error(path)
    data = encode_text(text, encoding, bom, eol)
    original_mode = stat.S_IMODE(path.stat().st_mode) if overwrite and path.exists() else None
    path.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, original_mode if original_mode is not None else DEFAULT_FILE_MODE)
        if overwrite:
            _replace_with_retry(tmp, path)
        else:
            _claim_target(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return path
