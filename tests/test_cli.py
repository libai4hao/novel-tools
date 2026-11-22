from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from novel_tools.cli import main
from novel_tools.encoding import read_text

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

    def test_detect_json(self):
        code, output = run_cli(["detect", str(FIXTURE), "--json"])
        self.assertEqual(code, 0)
        data = json.loads(output)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["encoding"], "utf-8")
        self.assertIn("繁", data[0]["verdict"])

    def test_missing_input(self):
        code, _ = run_cli(["detect", str(self.dir / "nope.txt")])
        self.assertNotEqual(code, 0)

    def test_configs(self):
        code, output = run_cli(["configs"])
        self.assertEqual(code, 0)
        self.assertIn("t2s", output)


if __name__ == "__main__":
    unittest.main()

