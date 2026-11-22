from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from novel_tools import memory


class MemoryCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _file(self, size: int) -> Path:
        path = self.dir / "book.txt"
        path.write_bytes(b"a" * size)
        return path

    def test_estimates(self):
        self.assertEqual(memory.estimate_peak_bytes(1024), 1024 * 15)
        self.assertAlmostEqual(memory.estimate_seconds(1_000_000), 0.65)

    def test_small_file_is_silent(self):
        path = self._file(10)
        buf = io.StringIO()
        self.assertTrue(memory.check_file_size(path, strict=True, stream=buf))
        self.assertEqual(buf.getvalue(), "")

    def test_threshold_is_inclusive(self):
        path = self._file(10)
        buf = io.StringIO()
        with patch.object(memory, "LARGE_FILE_BYTES", 10):
            self.assertTrue(memory.check_file_size(path, strict=False, stream=buf))
        self.assertEqual(buf.getvalue(), "")

    def test_large_file_warns_but_continues(self):
        path = self._file(100)
        buf = io.StringIO()
        with patch.object(memory, "LARGE_FILE_BYTES", 10):
            self.assertTrue(memory.check_file_size(path, strict=False, stream=buf))
        out = buf.getvalue()
        self.assertIn("⚠", out)
        self.assertIn("15 倍", out)
        self.assertIn("--strict-memory", out)

    def test_strict_mode_refuses_large_file(self):
        path = self._file(100)
        buf = io.StringIO()
        with patch.object(memory, "LARGE_FILE_BYTES", 10):
            self.assertFalse(memory.check_file_size(path, strict=True, stream=buf))
        out = buf.getvalue()
        self.assertIn("✗", out)
        self.assertIn("严格模式中止", out)


if __name__ == "__main__":
    unittest.main()
