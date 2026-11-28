import os
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path

from app.render_engine.archive import ArchiveError, safe_extract, sha256_file, zip_folder
from app.render_engine.github_callback import CallbackError, sign, verify

NOW = 1_800_000_000


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def make_zip(self, entries, name="a.zip"):
        path = self.root / name
        with zipfile.ZipFile(path, "w") as archive:
            for entry, data in entries.items():
                archive.writestr(entry, data)
        return path

    def test_a_folder_survives_a_round_trip_and_the_checksum_matches_the_file(self):
        src = self.root / "src"
        (src / "audio").mkdir(parents=True)
        (src / "a.json").write_text('{"x": 1}')
        (src / "audio" / "s.wav").write_bytes(b"RIFF" + os.urandom(2000))
        digest = zip_folder(src, self.root / "p.zip")
        self.assertEqual(digest, sha256_file(self.root / "p.zip"))
        names = safe_extract(self.root / "p.zip", self.root / "out")
        self.assertEqual(sorted(names), ["a.json", "audio/s.wav"])
        self.assertEqual((self.root / "out" / "audio" / "s.wav").read_bytes(), (src / "audio" / "s.wav").read_bytes())

    def test_an_empty_folder_is_refused(self):
        (self.root / "empty").mkdir()
        with self.assertRaises(ArchiveError):
            zip_folder(self.root / "empty", self.root / "e.zip")

    def test_paths_that_leave_the_folder_are_refused_and_nothing_is_written_outside(self):
        for bad in ("../evil.txt", "a/../../evil.txt", "/abs/evil.txt", "C:/evil.txt", "a\\..\\evil.txt"):
            with self.subTest(bad):
                path = self.make_zip({bad: "x"}, name="bad.zip")
                with self.assertRaisesRegex(ArchiveError, "unsafe path"):
                    safe_extract(path, self.root / "out")
        self.assertFalse((self.root / "evil.txt").exists())

    def test_a_symbolic_link_is_refused(self):
        path = self.root / "link.zip"
        with zipfile.ZipFile(path, "w") as archive:
            info = zipfile.ZipInfo("shortcut")
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(info, "/etc/passwd")
        with self.assertRaisesRegex(ArchiveError, "link"):
            safe_extract(path, self.root / "out")

    def test_too_many_files_and_too_many_bytes_are_refused(self):
        path = self.make_zip({f"f{i}": "x" for i in range(5)})
        with self.assertRaisesRegex(ArchiveError, "files"):
            safe_extract(path, self.root / "o1", max_files=3)
        big = self.make_zip({"big": "0" * 5000}, name="big.zip")
        with self.assertRaisesRegex(ArchiveError, "size"):
            safe_extract(big, self.root / "o2", max_bytes=1000)

    def test_a_file_whose_header_lies_about_its_size_is_reported_as_damaged(self):
        path = self.make_zip({"big": "0" * 5000}, name="liar.zip")
        data = bytearray(path.read_bytes())
        for marker, offset in ((b"PK\x03\x04", 22), (b"PK\x01\x02", 24)):  # the uncompressed size, in both headers
            index = data.find(marker)
            data[index + offset:index + offset + 4] = (10).to_bytes(4, "little")
        path.write_bytes(bytes(data))
        with self.assertRaisesRegex(ArchiveError, "damaged"):
            safe_extract(path, self.root / "out", max_bytes=1000)

    def test_something_that_is_not_a_zip_is_reported_plainly(self):
        path = self.root / "x.zip"
        path.write_bytes(b"this is not a zip")
        with self.assertRaisesRegex(ArchiveError, "cannot be read"):
            safe_extract(path, self.root / "out")


class CallbackSigningTests(unittest.TestCase):
    BODY = b'{"job_id":"abc","stage":"frames","progress":0.5}'

    def good(self, **over):
        args = {"secret": "s3cret", "timestamp": str(NOW), "body": self.BODY}
        args.update(over)
        signature = over.pop("signature", None) or sign(args["secret"], args["timestamp"], args["body"])
        return args["secret"], args["timestamp"], signature, args["body"]

    def test_a_correctly_signed_callback_passes(self):
        secret, stamp, sig, body = self.good()
        verify(secret, stamp, sig, body, now=NOW + 5)

    def test_a_wrong_secret_a_changed_body_or_a_changed_time_fail(self):
        _, stamp, sig, body = self.good()
        for kwargs in ({"secret": "other"}, {"body": self.BODY + b" "}, {"timestamp": str(NOW + 1)}):
            with self.subTest(kwargs):
                args = {"secret": "s3cret", "timestamp": stamp, "signature": sig, "body": body}
                args.update(kwargs)
                with self.assertRaises(CallbackError):
                    verify(args["secret"], args["timestamp"], args["signature"], args["body"], now=NOW)

    def test_old_and_future_timestamps_fail_but_a_little_clock_difference_does_not(self):
        secret, stamp, sig, body = self.good()
        verify(secret, stamp, sig, body, now=NOW + 599)
        verify(secret, stamp, sig, body, now=NOW - 599)
        for now in (NOW + 601, NOW - 601):
            with self.assertRaises(CallbackError):
                verify(secret, stamp, sig, body, now=now)

    def test_missing_or_malformed_parts_fail(self):
        secret, stamp, sig, body = self.good()
        for t, s in ((None, sig), (stamp, None), ("", sig), ("soon", sig), (stamp, ""), (stamp, "sha256=00")):
            with self.subTest((t, s)):
                with self.assertRaises(CallbackError):
                    verify(secret, t, s, body, now=NOW)

    def test_without_a_secret_callbacks_are_off_whatever_is_sent(self):
        with self.assertRaisesRegex(CallbackError, "not enabled"):
            verify("", str(NOW), sign("", str(NOW), self.BODY), self.BODY, now=NOW)

    def test_the_message_never_says_which_part_was_wrong(self):
        _, stamp, sig, body = self.good()
        messages = set()
        for t, s in ((str(NOW - 5000), sig), (stamp, "sha256=ab"), ("x", sig), (stamp, None)):
            try:
                verify("s3cret", t, s, body, now=NOW)
            except CallbackError as exc:
                messages.add(str(exc))
        self.assertEqual(messages, {"The callback is not authentic."})


if __name__ == "__main__":
    unittest.main()
