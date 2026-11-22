"""大文件预检：在读写之前提示内存与耗时，避免小内存机器 OOM。"""

from __future__ import annotations

import sys
from pathlib import Path

# 实测 30 MB / 116 MB 样本：峰值内存约为文件的 15 倍，耗时约 0.65 s/MB
LARGE_FILE_BYTES = 120 * 1024 * 1024
MEMORY_MULTIPLIER = 15
SECONDS_PER_MB = 0.65


def estimate_peak_bytes(size: int) -> int:
    return size * MEMORY_MULTIPLIER


def estimate_seconds(size: int) -> float:
    return size / 1_000_000 * SECONDS_PER_MB


def check_file_size(path: str | Path, strict: bool = False, stream=None) -> bool:
    """超过阈值时提示；strict 模式下直接拒绝。

    返回 False 表示调用方应中止；未超阈值时不输出任何内容。
    """
    stream = sys.stderr if stream is None else stream
    path = Path(path)
    size = path.stat().st_size
    if size <= LARGE_FILE_BYTES:
        return True

    peak_gib = estimate_peak_bytes(size) / 2**30
    seconds = estimate_seconds(size)
    detail = (
        f"{path.name}: {size / 2**20:.0f} MiB，预计峰值内存约 {peak_gib:.1f} GiB"
        f"（约 {MEMORY_MULTIPLIER} 倍）、耗时约 {seconds:.0f} s"
    )
    if strict:
        print(f"✗ {detail}；超过 {LARGE_FILE_BYTES / 2**20:.0f} MiB 阈值，严格模式中止。请先拆分文件。", file=stream)
        return False

    print(f"⚠ {detail}；可用内存不足时请先拆分文件（加 --strict-memory 可让超限文件直接报错）。", file=stream)
    return True
