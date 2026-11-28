import tempfile
import unittest
from pathlib import Path

from app.audio_http import RangeNotSatisfiable, iter_file_range, parse_byte_range


class ByteRangeTests(unittest.TestCase):
    def test_no_header_means_whole_file(self):
        self.assertIsNone(parse_byte_range(None, 100))
        self.assertIsNone(parse_byte_range("", 100))

    def test_start_and_end(self):
        self.assertEqual(parse_byte_range("bytes=0-9", 100), (0, 9))
        self.assertEqual(parse_byte_range("bytes=10-", 100), (10, 99))
        self.assertEqual(parse_byte_range("bytes=90-500", 100), (90, 99))

    def test_suffix_range(self):
        self.assertEqual(parse_byte_range("bytes=-10", 100), (90, 99))
        self.assertEqual(parse_byte_range("bytes=-500", 100), (0, 99))

    def test_unsupported_forms_serve_the_whole_file(self):
        for header in ("bytes=0-1,5-6", "items=0-1", "bytes=-", "garbage"):
            self.assertIsNone(parse_byte_range(header, 100), header)

    def test_unsatisfiable(self):
        for header in ("bytes=100-", "bytes=50-10", "bytes=-0"):
            with self.assertRaises(RangeNotSatisfiable, msg=header):
                parse_byte_range(header, 100)


class IterFileRangeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "f.bin"
        self.path.write_bytes(bytes(range(256)) * 10)  # 2560 bytes

    def test_the_whole_file_in_small_blocks(self):
        blocks = list(iter_file_range(self.path, 0, 2559, chunk=1000))
        self.assertEqual([len(b) for b in blocks], [1000, 1000, 560])
        self.assertEqual(b"".join(blocks), self.path.read_bytes())

    def test_a_middle_range_is_inclusive_at_both_ends(self):
        self.assertEqual(b"".join(iter_file_range(self.path, 10, 19)), bytes(range(10, 20)))

    def test_a_range_past_the_end_stops_at_the_end(self):
        self.assertEqual(len(b"".join(iter_file_range(self.path, 2500, 9999))), 60)


if __name__ == "__main__":
    unittest.main()

