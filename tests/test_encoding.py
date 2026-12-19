from __future__ import annotations

import errno
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from novel_tools.encoding import (
    DEFAULT_FILE_MODE,
    SNIFF_BYTES,
    TextMeta,
    _cjk_ratio,
    _decode_prefix,
    _kana_ratios,
    _legacy_score,
    _replace_with_retry,
    encode_text,
    normalize_encoding,
    read_text,
    sniff_encoding,
    sniff_eol,
    write_text,
)

# 8 条真实繁体句，编码成 Big5 后必须全部识别为 big5（曾被误判成 gb18030 而静默乱码）
BIG5_SENTENCES = (
    "她說：「你來了。」我點頭，走進屋裡坐下。",
    "外頭的雨下得很大，街上沒什麼人。",
    "他拿起那本舊書，翻了幾頁，忽然想起少年時的事。",
    "繁體中文測試，這是一段用來檢查編碼判斷的句子。",
    "第一章　開端\n　　夜色漸深，風從山谷裡吹過來，帶著一點涼意。",
    "我有一扇穿界門，門後的酒館裡有人在唱戲。",
    "這件事說來話長，你先坐下喝杯茶慢慢聽。",
    "她把信摺好放進抽屜，轉身看著窗外的樹影。",
)

FIXTURE = Path(__file__).parent / "fixtures" / "繁体样例.txt"


class SniffTest(unittest.TestCase):
    def test_utf8_without_bom(self):
        raw = "我有一扇穿界門".encode("utf-8")
        self.assertEqual(sniff_encoding(raw), ("utf-8", False))

    def test_utf8_with_bom(self):
        raw = b"\xef\xbb\xbf" + "繁體測試".encode("utf-8")
        self.assertEqual(sniff_encoding(raw), ("utf-8", True))

    def test_gb18030(self):
        raw = "我有一扇穿界门，繁体转简体。".encode("gb18030")
        enc, bom = sniff_encoding(raw)
        self.assertEqual(enc, "gb18030")
        self.assertFalse(bom)

    def test_shift_jis_with_kana(self):
        raw = "日本語の文章です。\n".encode("shift_jis")
        self.assertEqual(sniff_encoding(raw), ("shift_jis", False))

    def test_shift_jis_without_dominant_kana(self):
        # 假名占比不高的日文仍要靠假名特征取胜，不能被 gb18030 的“高 CJK 占比”抢走
        raw = "彼は古い本を手に取って、何ページかめくった。".encode("shift_jis")
        self.assertEqual(sniff_encoding(raw)[0], "shift_jis")

    def test_big5_is_not_misread_as_gb18030(self):
        # 回归：全角假名布尔项压过 CJK 占比时，6/8 句 Big5 会被 gb18030 静默误解码
        for sentence in BIG5_SENTENCES:
            with self.subTest(sentence=sentence[:8]):
                raw = sentence.encode("big5")
                self.assertEqual(sniff_encoding(raw), ("big5", False))

    def test_big5_file_reads_back_intact(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "big5.txt"
            src.write_bytes(BIG5_SENTENCES[0].encode("big5"))
            text, meta = read_text(src)
        self.assertEqual(meta.encoding, "big5")
        self.assertEqual(text, BIG5_SENTENCES[0])

    def test_legacy_score_prefers_correct_decode(self):
        raw = BIG5_SENTENCES[0].encode("big5")
        gb_text = raw.decode("gb18030")
        big5_text = raw.decode("big5")
        self.assertGreater(_legacy_score("big5", big5_text), _legacy_score("gb18030", gb_text))
        self.assertEqual(_legacy_score("big5", big5_text), 1.0)

    def test_halfwidth_kana_is_penalised(self):
        # 半角片假名几乎只出现在 Big5 字节被 Shift-JIS 误解码的结果里
        self.assertEqual(_kana_ratios("あア漢"), (2 / 3, 0.0))
        self.assertEqual(_kana_ratios("ｱｲ漢"), (0.0, 2 / 3))
        self.assertEqual(_kana_ratios(""), (0.0, 0.0))
        self.assertEqual(_kana_ratios("\r\n\t"), (0.0, 0.0))
        self.assertLess(_legacy_score("shift_jis", "ｱｲ漢字"), _legacy_score("shift_jis", "漢字"))

    def test_utf32_bom_is_rejected(self):
        for bom, encoding in ((b"\xff\xfe\x00\x00", "utf-32-le"), (b"\x00\x00\xfe\xff", "utf-32-be")):
            with self.subTest(encoding=encoding):
                raw = bom + "中文".encode(encoding)
                with self.assertRaisesRegex(ValueError, "UTF-32"):
                    sniff_encoding(raw)

    def test_truncated_sample_still_utf8(self):
        # 采样被 1 MiB 截断时不能误判成 UTF-16 之类的编码
        raw = ("繁體中文測試。" * 200_000).encode("utf-8")
        enc, bom = sniff_encoding(raw)
        self.assertEqual((enc, bom), ("utf-8", False))

    def test_undecodable_sample_falls_back_to_utf8(self):
        # 样本中部有非法字节，所有候选都失败时不应返回空编码名
        raw = ("中文" * 100).encode("utf-8") + b"\xff\x80" + ("中文" * 100).encode("utf-8")
        self.assertEqual(sniff_encoding(raw), ("utf-8", False))

    def test_eol_styles(self):
        self.assertEqual(sniff_eol(b"a\r\nb\r\n"), "crlf")
        self.assertEqual(sniff_eol(b"a\nb\n"), "lf")
        self.assertEqual(sniff_eol(b"a\rb\r"), "cr")
        self.assertEqual(sniff_eol(b"no newline"), "lf")

    def test_mixed_eol(self):
        self.assertEqual(sniff_eol(b"a\r\nb\nc\r\nd\n"), "mixed")

    def test_single_stray_line_ending_not_mixed(self):
        body = b"\n".join(b"line" for _ in range(200))
        self.assertEqual(sniff_eol(body + b"\r\nlast\r\n"), "lf")

    def test_cjk_ratio(self):
        self.assertEqual(_cjk_ratio(""), 0.0)
        self.assertEqual(_cjk_ratio("纯中文测试"), 1.0)
        self.assertLess(_cjk_ratio("abc"), 0.5)

    def test_private_use_chars_penalised(self):
        self.assertLess(_cjk_ratio("中文\ue000ab"), _cjk_ratio("中文ab"))

    def test_decode_prefix_drops_truncated_tail(self):
        text = "我有一扇穿界門" * 100
        raw = text.encode("utf-8") + b"\xe7"
        self.assertEqual(_decode_prefix(raw, "utf-8"), text)

    def test_decode_prefix_never_empties_short_sample(self):
        # 回归：短样本被剥空后会“解码成功”成空串，让 GB18030 的「你」冒充 UTF-8
        with self.assertRaises(UnicodeDecodeError):
            _decode_prefix(b"\xc4\xe3", "utf-8")
        self.assertEqual(_decode_prefix(b"", "utf-8"), "")
        self.assertEqual(_decode_prefix(b"\xc4\xe3", "gb18030"), "你")

    def test_short_gb18030_sample_detected(self):
        self.assertEqual(sniff_encoding(b"\xc4\xe3"), ("gb18030", False))


class ReadWriteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_preserve_gb18030_and_crlf(self):
        src = self.dir / "gbk.txt"
        src.write_bytes("第一行\r\n第二行\r\n".encode("gb18030"))
        text, meta = read_text(src)
        self.assertEqual(meta.encoding, "gb18030")
        self.assertEqual(meta.eol, "crlf")
        self.assertEqual(text, "第一行\r\n第二行\r\n")

        dst = self.dir / "gbk.out.txt"
        write_text(dst, text, meta.encoding, meta.bom, meta.eol)
        self.assertEqual(dst.read_bytes(), src.read_bytes())

    def test_bom_and_eol_rewrite(self):
        data = encode_text("甲\n乙\n", "utf-8", bom=True, eol="crlf")
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(data, b"\xef\xbb\xbf" + "甲\r\n乙\r\n".encode("utf-8"))

    def test_eol_cr(self):
        self.assertEqual(encode_text("甲\n乙", "utf-8", bom=False, eol="cr"), b"\xe7\x94\xb2\r\xe4\xb9\x99")

    def test_eol_lf(self):
        self.assertEqual(encode_text("甲\r\n乙", "utf-8", bom=False, eol="lf"), "甲\n乙".encode("utf-8"))

    def test_bom_for_utf16(self):
        self.assertEqual(encode_text("甲", "utf-16-le", bom=True), b"\xff\xfe" + "甲".encode("utf-16-le"))
        self.assertEqual(encode_text("甲", "utf-16-be", bom=True), b"\xfe\xff" + "甲".encode("utf-16-be"))

    def test_bom_rejected_for_gb18030(self):
        with self.assertRaises(ValueError):
            encode_text("中文", "gb18030", bom=True)

    def test_utf16_alias_does_not_smuggle_bom(self):
        # Python 的 utf-16 编解码器自带 BOM，必须归一成 LE 才能让 --bom no 名副其实
        self.assertEqual(encode_text("甲", "utf16", bom=False), "甲".encode("utf-16-le"))
        self.assertEqual(encode_text("甲", "utf16", bom=True), b"\xff\xfe" + "甲".encode("utf-16-le"))
        self.assertEqual(encode_text("甲", "utf-16", bom=True), b"\xff\xfe" + "甲".encode("utf-16-le"))

    def test_normalize_encoding_aliases(self):
        self.assertEqual(normalize_encoding("utf8"), "utf-8")
        self.assertEqual(normalize_encoding("GBK"), "gb18030")
        self.assertEqual(normalize_encoding("sjis"), "shift_jis")
        self.assertEqual(normalize_encoding(" utf16 "), "utf-16")
        self.assertEqual(normalize_encoding("big5"), "big5")

    def test_read_fixture(self):
        text, meta = read_text(FIXTURE)
        self.assertIn("穿界門", text)
        self.assertEqual(meta.encoding, "utf-8")
        self.assertGreater(meta.lines, 5)

    def test_explicit_encoding_aliases(self):
        src = self.dir / "alias.txt"
        src.write_text("简体测试", encoding="gb18030")
        _, meta = read_text(src, "gbk")
        self.assertEqual(meta.encoding, "gb18030")
        self.assertFalse(meta.bom)

    def test_explicit_utf8_with_bom(self):
        src = self.dir / "bom.txt"
        src.write_bytes(b"\xef\xbb\xbf" + "带BOM".encode("utf-8"))
        text, meta = read_text(src, "utf8")
        self.assertEqual(text, "带BOM")
        self.assertTrue(meta.bom)
        self.assertEqual(meta.encoding, "utf-8")

    def test_eol_detection_uses_full_text(self):
        src = self.dir / "late-crlf.txt"
        src.write_bytes(b"a" * SNIFF_BYTES + b"\r\nsecond\r\n")
        _, meta = read_text(src)
        self.assertEqual(meta.eol, "crlf")

    def test_cr_only_line_count(self):
        src = self.dir / "cr-only.txt"
        for raw in (b"a\rb\r", b"a\rb"):
            with self.subTest(raw=raw):
                src.write_bytes(raw)
                _, meta = read_text(src)
                self.assertEqual(meta.lines, 2)
                self.assertEqual(meta.eol, "cr")

    def test_unknown_encoding_raises_value_error(self):
        src = self.dir / "utf8.txt"
        src.write_text("中文", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "不支持的编码"):
            read_text(src, "no-such-codec")

    def test_utf16_le_roundtrip(self):
        src = self.dir / "utf16.txt"
        src.write_bytes(b"\xff\xfe" + "第一行\r\n第二行".encode("utf-16-le"))
        text, meta = read_text(src)
        self.assertEqual((meta.encoding, meta.bom, meta.eol), ("utf-16-le", True, "crlf"))
        self.assertEqual(text, "第一行\r\n第二行")
        dst = self.dir / "utf16.out.txt"
        write_text(dst, text, meta.encoding, meta.bom, meta.eol)
        self.assertEqual(dst.read_bytes(), src.read_bytes())

    def test_utf16_alias_resolves_byte_order_from_bom(self):
        for bom, codec in ((b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
            with self.subTest(codec=codec):
                src = self.dir / f"{codec}.txt"
                src.write_bytes(bom + "繁體".encode(codec))
                text, meta = read_text(src, "utf16")
                self.assertEqual((text, meta.encoding, meta.bom), ("繁體", codec, True))

    def test_utf16_alias_without_bom_is_rejected(self):
        src = self.dir / "utf16-nobom.txt"
        src.write_bytes("繁體".encode("utf-16-le"))
        with self.assertRaisesRegex(ValueError, "BOM"):
            read_text(src, "utf16")

    def test_decode_failure_message(self):
        src = self.dir / "broken.txt"
        src.write_bytes(b"\xff\xfe\x00\x00")
        with self.assertRaises(ValueError) as ctx:
            read_text(src, "gb18030")
        self.assertIn("--encoding", str(ctx.exception))

    def test_empty_file(self):
        src = self.dir / "empty.txt"
        src.write_bytes(b"")
        text, meta = read_text(src)
        self.assertEqual(text, "")
        self.assertEqual(meta.lines, 0)
        self.assertEqual(meta.eol, "lf")
        self.assertEqual(meta.as_dict()["size"], 0)

    def test_no_overwrite(self):
        dst = self.dir / "exists.txt"
        dst.write_text("旧", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            write_text(dst, "新", "utf-8", overwrite=False)

    def test_overwrite_replaces_atomically(self):
        dst = self.dir / "out.txt"
        write_text(dst, "第一版", "utf-8")
        write_text(dst, "第二版", "utf-8", overwrite=True)
        self.assertEqual(dst.read_text(encoding="utf-8"), "第二版")
        self.assertEqual(list(self.dir.glob("*.tmp")), [])

    @unittest.skipIf(os.name == "nt", "POSIX file mode semantics")
    def test_overwrite_preserves_file_mode(self):
        dst = self.dir / "mode.txt"
        dst.write_text("旧", encoding="utf-8")
        dst.chmod(0o640)
        write_text(dst, "新", "utf-8", overwrite=True)
        self.assertEqual(stat.S_IMODE(dst.stat().st_mode), 0o640)

    @unittest.skipIf(os.name == "nt", "POSIX file mode semantics")
    def test_new_file_uses_umask_not_mkstemp_0600(self):
        # mkstemp 建的是 0600；新产出不该变成仅属主可读
        dst = self.dir / "fresh.txt"
        write_text(dst, "新", "utf-8")
        self.assertEqual(stat.S_IMODE(dst.stat().st_mode), DEFAULT_FILE_MODE)
        self.assertTrue(DEFAULT_FILE_MODE & 0o044, oct(DEFAULT_FILE_MODE))

    def test_meta_as_dict(self):
        meta = TextMeta(encoding="utf-8", bom=False, eol="lf", size=10, lines=2)
        self.assertEqual(
            meta.as_dict(),
            {"encoding": "utf-8", "bom": False, "eol": "lf", "size": 10, "lines": 2},
        )


class AtomicWriteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _tmp_files(self) -> list[Path]:
        return [p for p in self.dir.iterdir() if p.suffix == ".tmp"]

    def test_failure_keeps_target_and_cleans_temp(self):
        target = self.dir / "book.txt"
        target.write_text("原稿", encoding="utf-8")
        with patch("novel_tools.encoding.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                write_text(target, "新稿", "utf-8", overwrite=True)
        self.assertEqual(target.read_text(encoding="utf-8"), "原稿")
        self.assertEqual(self._tmp_files(), [])

    def test_replace_retries_then_succeeds(self):
        src = self.dir / "src.tmp"
        dst = self.dir / "dst.txt"
        src.write_text("新", encoding="utf-8")
        with patch(
            "novel_tools.encoding.os.replace",
            side_effect=[PermissionError("sharing violation"), None],
        ) as mocked:
            _replace_with_retry(src, dst, attempts=2, delay=0)
        self.assertEqual(mocked.call_count, 2)

    def test_replace_retry_exhausted(self):
        src = self.dir / "src.tmp"
        dst = self.dir / "dst.txt"
        src.write_text("新", encoding="utf-8")
        with patch("novel_tools.encoding.os.replace", side_effect=PermissionError("locked")):
            with self.assertRaises(PermissionError):
                _replace_with_retry(src, dst, attempts=2, delay=0)

    def test_concurrent_overwrite_ends_with_complete_file(self):
        target = self.dir / "shared.txt"
        payloads = [f"{i}-" + "甲" * 300_000 for i in range(6)]
        barrier = threading.Barrier(len(payloads))

        def writer(text: str) -> None:
            barrier.wait()
            write_text(target, text, "utf-8", overwrite=True)

        with ThreadPoolExecutor(max_workers=len(payloads)) as pool:
            list(pool.map(writer, payloads))

        data = target.read_text(encoding="utf-8")
        self.assertIn(data, payloads)
        self.assertEqual(self._tmp_files(), [])

    def test_no_overwrite_is_atomic_under_race(self):
        target = self.dir / "once.txt"
        payloads = [f"{i}-" + "乙" * 200_000 for i in range(6)]
        barrier = threading.Barrier(len(payloads))
        results: list[str] = []

        def writer(text: str) -> None:
            barrier.wait()
            try:
                write_text(target, text, "utf-8", overwrite=False)
                results.append("ok")
            except FileExistsError:
                results.append("exists")

        with ThreadPoolExecutor(max_workers=len(payloads)) as pool:
            list(pool.map(writer, payloads))

        self.assertEqual(results.count("ok"), 1, results)
        self.assertIn(target.read_text(encoding="utf-8"), payloads)
        self.assertEqual(self._tmp_files(), [])

    def test_no_overwrite_falls_back_when_link_unsupported(self):
        target = self.dir / "fat32.txt"
        with patch(
            "novel_tools.encoding.os.link",
            side_effect=OSError(errno.EPERM, "operation not permitted"),
        ):
            write_text(target, "回退写入", "utf-8", overwrite=False)

        self.assertEqual(target.read_text(encoding="utf-8"), "回退写入")
        self.assertEqual(self._tmp_files(), [])

    def test_link_error_other_than_unsupported_is_reraised(self):
        target = self.dir / "link-io-error.txt"
        with patch(
            "novel_tools.encoding.os.link",
            side_effect=OSError(errno.EIO, "i/o error"),
        ):
            with self.assertRaises(OSError):
                write_text(target, "新稿", "utf-8", overwrite=False)

        self.assertFalse(target.exists())
        self.assertEqual(self._tmp_files(), [])

    def test_fallback_still_refuses_existing_target(self):
        target = self.dir / "fat32-exists.txt"
        target.write_text("旧稿", encoding="utf-8")
        with patch(
            "novel_tools.encoding.os.link",
            side_effect=OSError(errno.EPERM, "operation not permitted"),
        ):
            with self.assertRaises(FileExistsError):
                write_text(target, "新稿", "utf-8", overwrite=False)

        self.assertEqual(target.read_text(encoding="utf-8"), "旧稿")
        self.assertEqual(self._tmp_files(), [])

    def test_fallback_removes_placeholder_when_replace_fails(self):
        target = self.dir / "fat32-fail.txt"
        with patch(
            "novel_tools.encoding.os.link",
            side_effect=OSError(errno.EPERM, "operation not permitted"),
        ), patch(
            "novel_tools.encoding.os.replace",
            side_effect=OSError(errno.EIO, "disk full"),
        ):
            with self.assertRaises(OSError):
                write_text(target, "新稿", "utf-8", overwrite=False)

        self.assertFalse(target.exists())
        self.assertEqual(self._tmp_files(), [])

    def test_fallback_exclusive_claim_under_race(self):
        target = self.dir / "fat32-race.txt"
        payloads = [f"{i}-" + "戊" * 150_000 for i in range(4)]
        barrier = threading.Barrier(len(payloads))
        results: list[str] = []

        def writer(text: str) -> None:
            barrier.wait()
            try:
                write_text(target, text, "utf-8", overwrite=False)
                results.append("ok")
            except FileExistsError:
                results.append("exists")

        with patch(
            "novel_tools.encoding.os.link",
            side_effect=OSError(errno.EPERM, "operation not permitted"),
        ), ThreadPoolExecutor(max_workers=len(payloads)) as pool:
            list(pool.map(writer, payloads))

        self.assertEqual(results.count("ok"), 1, results)
        self.assertIn(target.read_text(encoding="utf-8"), payloads)
        self.assertEqual(self._tmp_files(), [])

    def _start_process(self, target: Path, payload: Path, start_at: float, overwrite: bool):
        src = Path(__file__).resolve().parents[1] / "src"
        # 子进程输出与父进程解码都必须钉死 UTF-8，否则受 locale（GBK）影响 reader 线程解码崩溃
        return subprocess.Popen(
            [
                sys.executable,
                "-c",
                _MP_CHILD,
                str(src),
                str(target),
                str(payload),
                str(start_at),
                "1" if overwrite else "0",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )

    def test_multiprocess_overwrite_ends_with_one_complete_file(self):
        target = self.dir / "mp-shared.txt"
        payloads = ["A-" + "甲" * 300_000, "B-" + "乙" * 300_000]
        files = []
        for i, text in enumerate(payloads):
            path = self.dir / f"payload-{i}.txt"
            path.write_text(text, encoding="utf-8")
            files.append(path)

        start_at = time.time() + 2
        procs = [self._start_process(target, path, start_at, True) for path in files]
        outputs = [proc.communicate(timeout=60) for proc in procs]

        self.assertEqual([proc.returncode for proc in procs], [0, 0], outputs)
        self.assertIn(target.read_text(encoding="utf-8"), payloads)
        self.assertEqual(self._tmp_files(), [])

    def test_multiprocess_no_overwrite_only_one_wins(self):
        target = self.dir / "mp-once.txt"
        payloads = ["C-" + "丙" * 200_000, "D-" + "丁" * 200_000]
        files = []
        for i, text in enumerate(payloads):
            path = self.dir / f"payload-{i}.txt"
            path.write_text(text, encoding="utf-8")
            files.append(path)

        start_at = time.time() + 2
        procs = [self._start_process(target, path, start_at, False) for path in files]
        outputs = [proc.communicate(timeout=60) for proc in procs]

        codes = sorted(proc.returncode for proc in procs)
        self.assertEqual(codes, [0, 3], outputs)
        loser = outputs[[proc.returncode for proc in procs].index(3)][0]
        self.assertIn("FileExistsError", loser)
        self.assertIn(target.read_text(encoding="utf-8"), payloads)
        self.assertEqual(self._tmp_files(), [])


_MP_CHILD = """
import sys, time
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from novel_tools.encoding import write_text

target, payload, start_at, overwrite = sys.argv[2], sys.argv[3], float(sys.argv[4]), sys.argv[5] == "1"
text = Path(payload).read_text(encoding="utf-8")
delay = start_at - time.time()
if delay > 0:
    time.sleep(delay)
try:
    write_text(target, text, "utf-8", False, "lf", overwrite=overwrite)
except Exception as exc:
    print(f"{type(exc).__name__}: {exc}", flush=True)
    sys.exit(3)
"""


if __name__ == "__main__":
    unittest.main()
