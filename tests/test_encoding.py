from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from novel_tools.encoding import encode_text, read_text, sniff_encoding, sniff_eol, write_text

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

    def test_eol_styles(self):
        self.assertEqual(sniff_eol(b"a\r\nb\r\n"), "crlf")
        self.assertEqual(sniff_eol(b"a\nb\n"), "lf")
        self.assertEqual(sniff_eol(b"a\rb\r"), "cr")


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

    def test_read_fixture(self):
        text, meta = read_text(FIXTURE)
        self.assertIn("穿界門", text)
        self.assertEqual(meta.encoding, "utf-8")
        self.assertGreater(meta.lines, 5)

    def test_no_overwrite(self):
        dst = self.dir / "exists.txt"
        dst.write_text("旧", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            write_text(dst, "新", "utf-8", overwrite=False)


if __name__ == "__main__":
    unittest.main()
