from __future__ import annotations

import contextlib
import errno
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from novel_tools import __version__
from novel_tools.cli import _configure_stdio, main
from novel_tools.encoding import read_text, write_text

FIXTURE = Path(__file__).parent / "fixtures" / "繁体样例.txt"


def run_cli(argv: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        code = main(argv)
    return code, buf.getvalue()


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, name: str, content: str, encoding: str = "utf-8", newline: str = "\n") -> Path:
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        text = content.replace("\n", newline)
        path.write_bytes(text.encode(encoding))
        return path

    # ---------- convert ----------

    def test_convert_writes_simplified(self):
        out_dir = self.dir / "out"
        code, output = run_cli(["convert", str(FIXTURE), "--to", "s", "-o", str(out_dir), "--force"])
        self.assertEqual(code, 0)
        dst = out_dir / (FIXTURE.stem + ".simp.txt")
        self.assertTrue(dst.exists())
        text, meta = read_text(dst)
        self.assertIn("穿界门", text)
        self.assertNotIn("穿界門", text)
        self.assertEqual(meta.encoding, "utf-8")
        self.assertIn("t2s", output)

    def test_default_output_naming_simplified(self):
        src = self._write("a/繁体.txt", "我有一扇穿界門。")
        code, _ = run_cli(["convert", str(src), "--to", "s"])
        self.assertEqual(code, 0)
        self.assertTrue((src.parent / "繁体.simp.txt").exists())

    def test_default_output_naming_traditional(self):
        src = self._write("a/简体.txt", "他走进酒馆。")
        code, _ = run_cli(["convert", str(src), "--to", "t"])
        self.assertEqual(code, 0)
        dst = src.parent / "简体.trad.txt"
        self.assertTrue(dst.exists())
        self.assertEqual(dst.read_text(encoding="utf-8"), "他走進酒館。")

    def test_config_overrides_naming_tag(self):
        src = self._write("a/简体.txt", "头发长，里面有人。")
        code, _ = run_cli(["convert", str(src), "--config", "s2tw"])
        self.assertEqual(code, 0)
        dst = src.parent / "简体.tw.txt"
        self.assertTrue(dst.exists())
        self.assertEqual(dst.read_text(encoding="utf-8"), "頭髮長，裡面有人。")

    def test_in_place_with_bom_and_eol(self):
        src = self.dir / "crlf.txt"
        src.write_bytes(b"\xef\xbb\xbf" + "第一行\r\n第二行\r\n".encode("utf-8"))
        code, _ = run_cli(["convert", str(src), "--to", "s", "--in-place", "--force"])
        self.assertEqual(code, 0)
        text, meta = read_text(src)
        self.assertTrue(meta.bom)
        self.assertEqual(meta.eol, "crlf")

    def test_dry_run_does_not_write(self):
        code, output = run_cli(["convert", str(FIXTURE), "--to", "s", "--dry-run"])
        self.assertEqual(code, 0)
        self.assertIn("预览", output)
        self.assertFalse((self.dir / "x").exists())

    def test_no_overwrite_without_force(self):
        out_dir = self.dir / "out"
        out_dir.mkdir()
        dst = out_dir / (FIXTURE.stem + ".simp.txt")
        dst.write_text("占位", encoding="utf-8")
        code, output = run_cli(["convert", str(FIXTURE), "--to", "s", "-o", str(out_dir)])
        self.assertEqual(code, 2)
        self.assertIn("已存在", output)
        self.assertEqual(dst.read_text(encoding="utf-8"), "占位")

    def test_single_output_file_path(self):
        dst = self.dir / "result.txt"
        code, _ = run_cli(["convert", str(FIXTURE), "--to", "s", "-o", str(dst)])
        self.assertEqual(code, 0)
        self.assertIn("穿界门", dst.read_text(encoding="utf-8"))

    def test_directory_flat_and_recursive(self):
        novels = self.dir / "novels"
        self._write("novels/a.txt", "穿界門。")
        self._write("novels/b.md", "酒館。")
        self._write("novels/c.bin", "穿界門。")
        self._write("novels/sub/d.txt", "麵。")

        out_flat = self.dir / "out-flat"
        code, _ = run_cli(["convert", str(novels), "--to", "s", "-o", str(out_flat), "--force"])
        self.assertEqual(code, 0)
        names = sorted(p.name for p in out_flat.iterdir())
        self.assertEqual(names, ["a.simp.txt", "b.simp.md"])

        out_rec = self.dir / "out-rec"
        code, _ = run_cli(["convert", str(novels), "--to", "s", "-o", str(out_rec), "-r", "--force"])
        self.assertEqual(code, 0)
        self.assertIn("d.simp.txt", {p.name for p in out_rec.iterdir()})

    def test_multiple_inputs_into_output_dir(self):
        a = self._write("a.txt", "穿界門。")
        b = self._write("b.txt", "酒館。")
        out = self.dir / "out"
        code, _ = run_cli(["convert", str(a), str(b), "--to", "s", "-o", str(out), "--force"])
        self.assertEqual(code, 0)
        self.assertEqual({p.name for p in out.iterdir()}, {"a.simp.txt", "b.simp.txt"})

    def test_empty_directory_errors(self):
        empty = self.dir / "empty"
        empty.mkdir()
        code, output = run_cli(["convert", str(empty), "--to", "s"])
        self.assertEqual(code, 2)
        self.assertIn("没有匹配", output)

    def test_protect_via_cli(self):
        protect = self._write("protect.txt", "# 专名\n穿界門\n")
        out = self.dir / "out"
        code, _ = run_cli(
            ["convert", str(FIXTURE), "--to", "s", "--protect", str(protect), "-o", str(out), "--force"]
        )
        self.assertEqual(code, 0)
        text = (out / (FIXTURE.stem + ".simp.txt")).read_text(encoding="utf-8")
        self.assertIn("穿界門", text)
        self.assertIn("走进酒馆", text)

    def test_gb18030_roundtrip(self):
        src = self._write("gbk.txt", "繁體測試\n第二行\n", encoding="gb18030", newline="\r\n")
        out = self.dir / "out"
        code, _ = run_cli(["convert", str(src), "--to", "s", "-o", str(out), "--force"])
        self.assertEqual(code, 0)
        dst = out / "gbk.simp.txt"
        text, meta = read_text(dst)
        self.assertEqual(meta.encoding, "utf-8")
        self.assertEqual(meta.eol, "crlf")
        self.assertFalse(meta.bom)
        self.assertEqual(text, "繁体测试\r\n第二行\r\n")

    def test_output_encoding_keep_preserves_source(self):
        src = self._write("gbk.txt", "繁體測試\n第二行\n", encoding="gb18030", newline="\r\n")
        out = self.dir / "out"
        code, _ = run_cli(
            ["convert", str(src), "--to", "s", "-o", str(out), "--force", "--output-encoding", "keep"]
        )
        self.assertEqual(code, 0)
        text, meta = read_text(out / "gbk.simp.txt")
        self.assertEqual(meta.encoding, "gb18030")
        self.assertEqual(meta.eol, "crlf")
        self.assertFalse(meta.bom)
        self.assertEqual(text, "繁体测试\r\n第二行\r\n")

    def test_transcode_drops_source_bom(self):
        src = self.dir / "utf16.txt"
        src.write_bytes(b"\xff\xfe" + "繁體測試\r\n".encode("utf-16-le"))
        out = self.dir / "out"
        code, _ = run_cli(["convert", str(src), "--to", "s", "-o", str(out), "--force"])
        self.assertEqual(code, 0)
        text, meta = read_text(out / "utf16.simp.txt")
        self.assertEqual(meta.encoding, "utf-8")
        self.assertFalse(meta.bom)
        self.assertEqual(text, "繁体测试\r\n")

    def test_bom_requested_on_gb18030_fails(self):
        src = self._write("gbk.txt", "繁體測試\n", encoding="gb18030")
        code, output = run_cli(
            ["convert", str(src), "--to", "s", "--bom", "yes", "--force", "--output-encoding", "keep"]
        )
        self.assertEqual(code, 2)
        self.assertIn("不支持 BOM", output)

    def test_bom_yes_with_utf8_output_succeeds(self):
        src = self._write("gbk.txt", "繁體測試\n", encoding="gb18030")
        out = self.dir / "out"
        code, _ = run_cli(["convert", str(src), "--to", "s", "-o", str(out), "--force", "--bom", "yes"])
        self.assertEqual(code, 0)
        _text, meta = read_text(out / "gbk.simp.txt")
        self.assertEqual(meta.encoding, "utf-8")
        self.assertTrue(meta.bom)

    def test_invalid_output_encoding_rejected(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            main(["convert", str(FIXTURE), "--to", "s", "--output-encoding", "latin-1"])

    def test_utf16_output_encoding_alias_normalized(self):
        # 输出端不许出现无字节序的 utf-16（写出后无法自描述）
        from novel_tools.cli import _output_encoding

        self.assertEqual(_output_encoding("utf16"), "utf-16-le")
        self.assertEqual(_output_encoding("UTF-16"), "utf-16-le")
        self.assertEqual(_output_encoding("sjis"), "shift_jis")
        self.assertEqual(_output_encoding("keep"), "keep")

    def test_mixed_eol_preserved(self):
        src = self.dir / "mixed.txt"
        src.write_bytes("第一行\r\n第二行\n第三行\r\n".encode("utf-8"))
        code, _ = run_cli(["convert", str(src), "--to", "s", "--in-place", "--force"])
        self.assertEqual(code, 0)
        data = src.read_bytes()
        self.assertIn(b"\r\n", data)
        self.assertIn("第二行\n".encode("utf-8"), data)
        _, meta = read_text(src)
        self.assertEqual(meta.eol, "mixed")

    def test_keep_eol_preserves_late_crlf(self):
        raw = b"a" * (1 << 20) + b"\r\nsecond\r\n"
        src = self.dir / "late-crlf.txt"
        src.write_bytes(raw)
        code, _ = run_cli(["convert", str(src), "--from", "t", "--to", "s"])
        self.assertEqual(code, 0)
        self.assertEqual((self.dir / "late-crlf.simp.txt").read_bytes(), raw)

    def test_keep_eol_preserves_minority_eol(self):
        raw = b"line\n" * 200 + b"last\r\n"
        src = self.dir / "minority-eol.txt"
        src.write_bytes(raw)
        code, _ = run_cli(["convert", str(src), "--from", "t", "--to", "s"])
        self.assertEqual(code, 0)
        self.assertEqual((self.dir / "minority-eol.simp.txt").read_bytes(), raw)

    def test_to_sp_from_tw(self):
        src = self._write("tw.txt", "裏面有人，網路連線。")
        out = self.dir / "out"
        code, _ = run_cli(["convert", str(src), "--from", "tw", "--to", "sp", "-o", str(out), "--force"])
        self.assertEqual(code, 0)
        self.assertIn("里面", (out / "tw.simp.txt").read_text(encoding="utf-8"))

    def test_to_sp_requires_tw_source(self):
        src = self._write("t.txt", "穿界門。")
        code, output = run_cli(["convert", str(src), "--to", "sp"])
        self.assertEqual(code, 2)
        self.assertIn("不支持从", output)

    def test_same_direction_file_is_skipped_in_batch(self):
        # 回归：已简体的文件让 resolve_config 抛错，曾把整批打成 exit 2 且只写半个目录
        trad = self._write("a.txt", "他拿起那本舊書，翻了幾頁。")
        simp = self._write("b.txt", "他拿起那本旧书，翻了几页。")
        trad2 = self._write("c.txt", "她說：「你來了。」我點頭。")
        out = self.dir / "out"
        code, output = run_cli(["convert", str(trad), str(simp), str(trad2), "-o", str(out), "--force"])
        self.assertEqual(code, 0)
        self.assertIn("已是简体中文，跳过", output)
        self.assertEqual({p.name for p in out.iterdir()}, {"a.simp.txt", "c.simp.txt"})
        self.assertIn("跳过", output.splitlines()[-1])

    def test_default_convert_on_simplified_input_succeeds(self):
        src = self._write("简体书.txt", "他走进酒馆，点了一碗面。")
        code, output = run_cli(["convert", str(src)])
        self.assertEqual(code, 0)
        self.assertIn("跳过", output)
        self.assertFalse((src.parent / "简体书.simp.txt").exists())

    def test_utf16_output_carries_bom_and_reads_back(self):
        src = self._write("u.txt", "繁體測試。")
        out = self.dir / "out"
        code, _ = run_cli(["convert", str(src), "-o", str(out), "--output-encoding", "utf-16-le", "--force"])
        self.assertEqual(code, 0)
        dst = out / "u.simp.txt"
        self.assertTrue(dst.read_bytes().startswith(b"\xff\xfe"))
        text, meta = read_text(dst)
        self.assertEqual((meta.encoding, meta.bom, text), ("utf-16-le", True, "繁体测试。"))

    def test_utf16_output_rejects_explicit_no_bom(self):
        src = self._write("u.txt", "繁體測試。")
        out = self.dir / "out"
        code, output = run_cli(
            ["convert", str(src), "-o", str(out), "--output-encoding", "utf-16-be", "--bom", "no", "--force"]
        )
        self.assertEqual(code, 2)
        self.assertIn("UTF-16 输出必须带 BOM", output)
        self.assertFalse(out.exists())

    def test_dry_run_reports_total_not_preview_limit(self):
        body = "\n".join(f"第{i}行 這個問題很大" for i in range(40)) + "\n"
        src = self._write("dry.txt", body)
        code, output = run_cli(["convert", str(src), "--dry-run", "--from", "t", "--to", "s"])
        self.assertEqual(code, 0)
        self.assertIn("预览 40 处变化", output)
        self.assertIn("仅显示前 5 处", output)

    def test_rerun_over_directory_ignores_generated_outputs(self):
        novels = self.dir / "novels"
        self._write("novels/卷一.txt", "第一章　開端\n　　夜色漸深。")
        self._write("novels/卷二.txt", "第二章　風起\n　　山雨欲來。")
        for _ in range(2):
            code, output = run_cli(["convert", str(novels), "-r", "--force"])
            self.assertEqual(code, 0, output)
        self.assertEqual(
            {p.name for p in novels.iterdir()}, {"卷一.txt", "卷一.simp.txt", "卷二.txt", "卷二.simp.txt"}
        )

    def test_explicit_generated_name_still_processed(self):
        # 跳过只作用于目录扫描：用户点名要转的文件照常处理
        src = self._write("a.simp.txt", "舊書翻了幾頁。")
        code, _ = run_cli(["convert", str(src), "--from", "t", "--to", "s", "--force"])
        self.assertEqual(code, 0)
        self.assertTrue((src.parent / "a.simp.simp.txt").exists())

    def test_batch_continues_after_failure(self):
        good = self._write("good.txt", "穿界門。", encoding="gb18030")
        bad = self.dir / "bad.txt"
        bad.write_bytes(b"\xff\xfe\x00\x00")
        out = self.dir / "out"
        code, output = run_cli(
            ["convert", str(good), str(bad), "--encoding", "gb18030", "--to", "s", "-o", str(out), "--force"]
        )
        self.assertEqual(code, 2)
        self.assertIn("共 1 个文件", output)

    def test_batch_continues_after_read_oserror(self):
        bad = self._write("a.txt", "穿界門。")
        good = self._write("b.txt", "酒館。")

        def flaky_read(path, encoding="auto"):
            if Path(path) == bad:
                raise OSError(errno.EIO, "simulated read failure")
            return read_text(path, encoding)

        with patch("novel_tools.cli.read_text", side_effect=flaky_read):
            code, output = run_cli(["convert", str(bad), str(good), "--from", "t", "--to", "s"])

        self.assertEqual(code, 2)
        self.assertIn("simulated read failure", output)
        self.assertFalse((self.dir / "a.simp.txt").exists())
        self.assertTrue((self.dir / "b.simp.txt").exists())

    def test_batch_continues_after_write_oserror(self):
        first = self._write("a.txt", "穿界門。")
        second = self._write("b.txt", "酒館。")
        failed_output = self.dir / "a.simp.txt"

        def flaky_write(path, *args, **kwargs):
            if Path(path) == failed_output:
                raise OSError(errno.EIO, "simulated write failure")
            return write_text(path, *args, **kwargs)

        with patch("novel_tools.cli.write_text", side_effect=flaky_write):
            code, output = run_cli(["convert", str(first), str(second), "--from", "t", "--to", "s"])

        self.assertEqual(code, 2)
        self.assertIn("simulated write failure", output)
        self.assertFalse(failed_output.exists())
        self.assertTrue((self.dir / "b.simp.txt").exists())

    def test_duplicate_output_names_rejected(self):
        self._write("a/x.txt", "穿界門。")
        self._write("b/x.txt", "酒館。")
        out = self.dir / "out"
        code, output = run_cli(
            ["convert", str(self.dir / "a" / "x.txt"), str(self.dir / "b" / "x.txt"), "--to", "s", "-o", str(out)]
        )
        self.assertEqual(code, 2)
        self.assertIn("重名", output)
        self.assertFalse(out.exists())

    def test_batch_rejects_output_that_is_another_input(self):
        first = self._write("a.txt", "穿界門。")
        second = self._write("a.simp.txt", "酒館。")
        code, output = run_cli(
            ["convert", str(first), str(second), "--from", "t", "--to", "s", "--force"]
        )
        self.assertEqual(code, 2)
        self.assertIn("覆盖输入文件", output)
        self.assertEqual(second.read_text(encoding="utf-8"), "酒館。")
        self.assertFalse((self.dir / "a.simp.simp.txt").exists())

    def test_gbk_stdout_does_not_abort_batch(self):
        first = self._write("first.txt", "穿界門。")
        second = self._write("second.txt", "酒館。")
        root = Path(__file__).resolve().parents[1]
        env = {**os.environ, "PYTHONPATH": str(root / "src"), "PYTHONIOENCODING": "gbk"}
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "novel_tools.cli",
                "convert",
                str(first),
                str(second),
                "--from",
                "t",
                "--to",
                "s",
            ],
            cwd=root,
            env=env,
            capture_output=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("gbk", errors="replace"))
        self.assertTrue((self.dir / "first.simp.txt").exists())
        self.assertTrue((self.dir / "second.simp.txt").exists())

    def test_preflight_refuses_batch_when_target_exists(self):
        a = self._write("a.txt", "穿界門。")
        b = self._write("b.txt", "酒館。")
        out = self.dir / "out"
        out.mkdir()
        (out / "a.simp.txt").write_text("占位", encoding="utf-8")
        code, output = run_cli(["convert", str(a), str(b), "--to", "s", "-o", str(out)])
        self.assertEqual(code, 2)
        self.assertIn("已存在", output)
        self.assertFalse((out / "b.simp.txt").exists())

    def test_force_overwrites_existing_output(self):
        src = self._write("a.txt", "穿界門。")
        out = self.dir / "out"
        out.mkdir()
        target = out / "a.simp.txt"
        target.write_text("占位", encoding="utf-8")
        code, _ = run_cli(["convert", str(src), "--to", "s", "-o", str(out), "--force"])
        self.assertEqual(code, 0)
        self.assertIn("穿界门", target.read_text(encoding="utf-8"))

    def test_same_input_twice_is_deduped(self):
        src = self._write("a.txt", "穿界門。")
        out = self.dir / "out"
        code, _ = run_cli(["convert", str(src), str(src), "--to", "s", "-o", str(out), "--force"])
        self.assertEqual(code, 0)
        self.assertEqual([p.name for p in out.iterdir()], ["a.simp.txt"])

    def test_out_and_in_place_are_mutually_exclusive(self):
        with self.assertRaises(SystemExit) as ctx, contextlib.redirect_stderr(io.StringIO()):
            main(["convert", str(FIXTURE), "--to", "s", "--in-place", "-o", str(self.dir / "out")])
        self.assertEqual(ctx.exception.code, 2)

    def test_large_sample_with_protect(self):
        body = "　　他推開穿界門走了進去，酒館裏有人，桌上擺着一碗麪。\n"
        src = self._write("book.txt", body * 2000)
        protect = self._write("protect.txt", "穿界門\n")
        out = self.dir / "out"
        code, _ = run_cli(
            ["convert", str(src), "--to", "s", "--protect", str(protect), "-o", str(out), "--force"]
        )
        self.assertEqual(code, 0)
        result = (out / "book.simp.txt").read_text(encoding="utf-8")
        self.assertEqual(result.count("穿界門"), 2000)
        self.assertEqual(result.count("酒馆"), 2000)
        self.assertNotIn("穿界门", result)
        self.assertEqual(len(result.splitlines()), 2000)

    def test_large_input_warns_but_continues(self):
        src = self._write("big.txt", "穿界門。")
        out = self.dir / "out"
        with patch("novel_tools.memory.LARGE_FILE_BYTES", 1):
            code, output = run_cli(["convert", str(src), "--to", "s", "-o", str(out)])
        self.assertEqual(code, 0)
        self.assertIn("⚠", output)
        self.assertIn("预计峰值内存", output)
        self.assertTrue((out / "big.simp.txt").exists())

    def test_strict_memory_aborts_before_writing(self):
        src = self._write("big.txt", "穿界門。")
        out = self.dir / "out"
        with patch("novel_tools.memory.LARGE_FILE_BYTES", 1):
            code, output = run_cli(["convert", str(src), "--to", "s", "-o", str(out), "--strict-memory"])
        self.assertEqual(code, 2)
        self.assertIn("严格模式中止", output)
        self.assertFalse((out / "big.simp.txt").exists())

    def test_help_mentions_strict_memory(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            with self.assertRaises(SystemExit) as ctx:
                main(["convert", "--help"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("--strict-memory", buf.getvalue())

    # ---------- suggest ----------

    def test_suggest_plain_output(self):
        src = self._write("book.txt", "穿界門。穿界門。")
        code, output = run_cli(["suggest", str(src), "--plain"])
        self.assertEqual(code, 0)
        self.assertEqual(output.strip(), "穿界門")

    def test_suggest_table_has_counts(self):
        src = self._write("book.txt", "穿界門。穿界門。")
        code, output = run_cli(["suggest", str(src), "--min-count", "1", "--top", "5"])
        self.assertEqual(code, 0)
        self.assertIn("2\t穿界門", output)
        self.assertIn("# 1 个候选", output)

    def test_suggest_without_candidates(self):
        src = self._write("plain.txt", "这全是简体文本。")
        code, output = run_cli(["suggest", str(src)])
        self.assertEqual(code, 0)
        self.assertIn("未发现", output)

    def test_suggest_decode_failure_returns_2(self):
        path = self.dir / "broken.txt"
        path.write_bytes(b"\xff\xfe\x00\x00bad")
        code, output = run_cli(["suggest", str(path), "--encoding", "utf-8"])
        self.assertEqual(code, 2)
        self.assertIn("✗", output)

    def test_suggest_continues_after_read_oserror(self):
        bad = self._write("a.txt", "穿界門。")
        good = self._write("b.txt", "穿界門。穿界門。")

        def flaky_read(path, encoding="auto"):
            if Path(path) == bad:
                raise OSError(errno.EIO, "simulated read failure")
            return read_text(path, encoding)

        with patch("novel_tools.cli.read_text", side_effect=flaky_read):
            code, output = run_cli(["suggest", str(bad), str(good), "--plain"])

        self.assertEqual(code, 2)
        self.assertIn("simulated read failure", output)
        self.assertIn("穿界門", output)

    def test_suggest_failure_does_not_print_no_candidates(self):
        path = self.dir / "broken.txt"
        path.write_bytes(b"\xff\xfe\x00\x00bad")
        code, output = run_cli(["suggest", str(path), "--encoding", "utf-8"])
        self.assertEqual(code, 2)
        self.assertIn("✗", output)
        self.assertNotIn("未发现", output)

    def test_missing_protect_file_clean_error(self):
        code, output = run_cli(
            ["convert", str(FIXTURE), "--to", "s", "--protect", str(self.dir / "nope.txt")]
        )
        self.assertEqual(code, 2)
        self.assertIn("错误:", output)
        self.assertNotIn("Traceback", output)

    def test_suggest_rejects_non_positive_top(self):
        with self.assertRaises(SystemExit) as ctx, contextlib.redirect_stderr(io.StringIO()):
            main(["suggest", str(FIXTURE), "--top", "0"])
        self.assertEqual(ctx.exception.code, 2)

    def test_suggest_rejects_negative_min_count(self):
        with self.assertRaises(SystemExit) as ctx, contextlib.redirect_stderr(io.StringIO()):
            main(["suggest", str(FIXTURE), "--min-count", "-1"])
        self.assertEqual(ctx.exception.code, 2)

    # ---------- detect ----------

    def test_detect_json(self):
        code, output = run_cli(["detect", str(FIXTURE), "--json"])
        self.assertEqual(code, 0)
        data = json.loads(output)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["encoding"], "utf-8")
        self.assertIn("繁", data[0]["verdict"])

    def test_detect_text_output(self):
        code, output = run_cli(["detect", str(FIXTURE)])
        self.assertEqual(code, 0)
        self.assertIn("结论:", output)
        self.assertIn("编码 utf-8", output)
        self.assertIn("样例繁体字", output)

    def test_detect_english_file(self):
        src = self._write("en.txt", "Hello world.\nChapter 1\n")
        code, output = run_cli(["detect", str(src)])
        self.assertEqual(code, 0)
        self.assertIn("无中文内容", output)

    def test_detect_decode_failure_returns_2(self):
        bad = self.dir / "bad.txt"
        bad.write_bytes(b"\xff\xfe\x00\x00")
        code, output = run_cli(["detect", str(bad), "--encoding", "gb18030"])
        self.assertEqual(code, 2)
        self.assertIn("无法按", output)

    def test_detect_continues_after_read_oserror(self):
        bad = self._write("a.txt", "穿界門。")
        good = self._write("b.txt", "他走进酒馆。")

        def flaky_read(path, encoding="auto"):
            if Path(path) == bad:
                raise OSError(errno.EIO, "simulated read failure")
            return read_text(path, encoding)

        with patch("novel_tools.cli.read_text", side_effect=flaky_read):
            code, output = run_cli(["detect", str(bad), str(good)])

        self.assertEqual(code, 2)
        self.assertIn("simulated read failure", output)
        self.assertIn(str(good), output)
        self.assertIn("结论:", output)

    def test_invalid_input_encoding_returns_clean_error(self):
        src = self._write("a.txt", "中文")
        code, output = run_cli(["detect", str(src), "--encoding", "no-such-codec"])
        self.assertEqual(code, 2)
        self.assertIn("不支持的编码", output)
        self.assertNotIn("Traceback", output)

    def test_detect_warns_on_large_file(self):
        src = self._write("big.txt", "穿界門。")
        with patch("novel_tools.memory.LARGE_FILE_BYTES", 1):
            code, output = run_cli(["detect", str(src)])
        self.assertEqual(code, 0)
        self.assertIn("预计峰值内存", output)
        self.assertIn("结论:", output)

    def test_suggest_warns_on_large_file(self):
        src = self._write("big.txt", "穿界門。")
        with patch("novel_tools.memory.LARGE_FILE_BYTES", 1):
            code, output = run_cli(["suggest", str(src), "--plain"])
        self.assertEqual(code, 0)
        self.assertIn("预计峰值内存", output)

    def test_detect_directory_json_multiple(self):
        a = self._write("d/a.txt", "穿界門。")
        self._write("d/b.txt", "他走进酒馆。")
        code, output = run_cli(["detect", str(a.parent), "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(output)), 2)

    def test_missing_input(self):
        code, output = run_cli(["detect", str(self.dir / "nope.txt")])
        self.assertEqual(code, 2)
        self.assertIn("找不到输入", output)

    # ---------- configs / parser ----------

    def test_configs(self):
        code, output = run_cli(["configs"])
        self.assertEqual(code, 0)
        self.assertIn("t2s", output)
        self.assertIn("s -> tw: s2tw", output)
        self.assertNotIn("jp", output)

    def test_version(self):
        buf = io.StringIO()
        with self.assertRaises(SystemExit) as ctx, contextlib.redirect_stdout(buf):
            main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn(__version__, buf.getvalue())

    def test_stdio_configuration_ignores_reconfigure_errors(self):
        class UnsupportedStream:
            def reconfigure(self, **_kwargs):
                raise OSError("unsupported")

        with patch("novel_tools.cli.sys.stdout", UnsupportedStream()), patch(
            "novel_tools.cli.sys.stderr", UnsupportedStream()
        ):
            _configure_stdio()

    def test_invalid_to_choice_rejected_by_parser(self):
        with self.assertRaises(SystemExit) as ctx, contextlib.redirect_stderr(io.StringIO()):
            main(["convert", str(FIXTURE), "--to", "jp"])
        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
