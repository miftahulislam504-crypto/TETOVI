"""Phase 12.6 / 12.7: a track is usable only with a CC0 record, a matching SHA-256 and the user's approval."""
import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from app.render_engine.asset_manifest import ManifestError, check_folder, entry_problems, load_entries

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("fetch_assets", ROOT / "scripts" / "fetch_assets.py")
fetch_assets = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fetch_assets)

DATA = b"fake-audio-bytes"


def entry(name="calm.mp3", **over):
    base = {"file": name, "title": "Calm", "author": "A", "mood": "calm", "license": "CC0-1.0",
            "license_url": "https://example.org/license", "license_checked": "2026-12-05",
            "source_url": "https://example.org/calm", "sha256": hashlib.sha256(DATA).hexdigest(), "approved": True}
    base.update(over)
    return base


class ManifestTests(unittest.TestCase):
    def folder(self, entries=None, files=("calm.mp3",), raw=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        for name in files:
            (folder / name).write_bytes(DATA)
        if raw is not None:
            (folder / "manifest.json").write_text(raw, encoding="utf-8")
        elif entries is not None:
            (folder / "manifest.json").write_text(json.dumps({"tracks": entries}), encoding="utf-8")
        return folder

    def test_a_complete_approved_record_is_usable(self):
        usable, blocked = check_folder(self.folder([entry()]))
        self.assertEqual(([t.file for t in usable], blocked), (["calm.mp3"], {}))
        self.assertEqual(usable[0].license, "CC0-1.0")

    def test_a_file_without_a_record_is_blocked_with_a_reason(self):
        usable, blocked = check_folder(self.folder([]))
        self.assertEqual(usable, [])
        self.assertIn("no licence record", blocked["calm.mp3"])
        self.assertIn("no licence record", check_folder(self.folder(None))[1]["calm.mp3"])  # no manifest at all

    def test_a_missing_or_unlisted_licence_is_blocked(self):
        for bad, text in (({"license": "CC-BY-4.0"}, "not allowed"), ({"license": "all rights reserved"}, "not allowed"),
                          ({"license_url": ""}, "'license_url' is missing"), ({"license_url": "ftp://x"}, "web address"),
                          ({"license_checked": ""}, "'license_checked' is missing"), ({"source_url": ""}, "'source_url'")):
            usable, blocked = check_folder(self.folder([entry(**bad)]))
            self.assertEqual(usable, [], bad)
            self.assertIn(text, blocked["calm.mp3"], bad)

    def test_public_domain_is_allowed(self):
        self.assertEqual(entry_problems(entry(license="PUBLIC-DOMAIN")), [])

    def test_a_changed_file_is_blocked(self):
        folder = self.folder([entry()])
        (folder / "calm.mp3").write_bytes(DATA + b"x")
        usable, blocked = check_folder(folder)
        self.assertEqual(usable, [])
        self.assertIn("SHA-256 differs", blocked["calm.mp3"])

    def test_an_unapproved_track_is_blocked_until_approved(self):
        for value in (False, None, "yes"):
            usable, blocked = check_folder(self.folder([entry(approved=value)]))
            self.assertEqual(usable, [], value)
            self.assertIn("not approved", blocked["calm.mp3"])

    def test_an_entry_whose_file_is_missing_is_reported(self):
        usable, blocked = check_folder(self.folder([entry()], files=()))
        self.assertIn("missing", blocked["calm.mp3"])

    def test_an_unreadable_manifest_blocks_every_file_and_says_so(self):
        usable, blocked = check_folder(self.folder(files=("a.mp3", "b.wav"), raw="{broken"))
        self.assertEqual(usable, [])
        self.assertEqual(set(blocked), {"a.mp3", "b.wav"})
        self.assertIn("could not be read", blocked["a.mp3"])
        with self.assertRaises(ManifestError):
            load_entries(self.folder(raw="[]"))

    def test_entry_must_name_a_plain_audio_file(self):
        self.assertTrue(entry_problems(entry(file="../x.mp3")))
        self.assertTrue(entry_problems(entry(file="notes.txt")))
        self.assertTrue(entry_problems("text"))

    def test_the_committed_manifests_are_valid_and_empty_of_unlicensed_tracks(self):
        for kind in ("music", "sfx"):
            entries = load_entries(ROOT / "assets" / kind)
            for item in entries:
                self.assertEqual(entry_problems(item), [], item)


class FetchScriptTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "origin.mp3"
        self.src.write_bytes(DATA)
        self.music = self.root / "music"
        self._saved = dict(fetch_assets.KINDS), fetch_assets.ROOT
        fetch_assets.ROOT = self.root
        fetch_assets.KINDS = {"music": "music", "sfx": "sfx"}
        self.addCleanup(self._restore)

    def _restore(self):
        fetch_assets.KINDS, fetch_assets.ROOT = self._saved

    def source(self, **over):
        item = {"file": "calm.mp3", "url": self.src.as_uri(), "title": "Calm", "author": "A", "mood": "calm",
                "license": "CC0-1.0", "license_url": "https://example.org/license", "license_checked": "2026-12-05",
                "source_url": "https://example.org/calm"}
        item.update(over)
        path = self.root / "sources.json"
        path.write_text(json.dumps({"music": [item], "sfx": []}), encoding="utf-8")
        return str(path)

    def run_main(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = fetch_assets.main(list(args))
        return code, out.getvalue()

    def test_fetch_records_the_hash_and_leaves_the_track_unapproved(self):
        code, text = self.run_main("--sources", self.source())
        self.assertEqual(code, 0, text)
        record = load_entries(self.music)[0]
        self.assertEqual(record["sha256"], hashlib.sha256(DATA).hexdigest())
        self.assertIs(record["approved"], False)
        self.assertIn("not approved", check_folder(self.music)[1]["calm.mp3"])

    def test_the_sfx_id_of_a_sound_effect_is_carried_into_the_record_and_read_back(self):
        sfx_dir = self.root / "sfx"
        item = {"file": "door.mp3", "url": self.src.as_uri(), "title": "Door", "author": "A", "mood": "calm",
                "sfx": "door", "license": "CC0-1.0", "license_url": "https://example.org/license",
                "license_checked": "2026-12-05", "source_url": "https://example.org/door"}
        path = self.root / "sources.json"
        path.write_text(json.dumps({"music": [], "sfx": [item]}), encoding="utf-8")
        self.assertEqual(self.run_main("--sources", str(path))[0], 0)
        self.assertEqual(load_entries(sfx_dir)[0]["sfx"], "door")
        self.run_main("--approve", "door.mp3")
        usable, _ = check_folder(sfx_dir)
        self.assertEqual([(t.file, t.sfx) for t in usable], [("door.mp3", "door")])

    def test_a_sfx_id_that_is_not_text_is_a_problem(self):
        self.assertTrue(any("vocabulary id" in p for p in entry_problems(entry(sfx=3))))

    def test_approve_makes_it_usable_and_a_refetch_keeps_the_approval(self):
        self.run_main("--sources", self.source())
        self.assertEqual(self.run_main("--approve", "calm.mp3")[0], 0)
        self.assertEqual([t.file for t in check_folder(self.music)[0]], ["calm.mp3"])
        self.assertEqual(self.run_main("--sources", self.source())[0], 0)
        self.assertEqual([t.file for t in check_folder(self.music)[0]], ["calm.mp3"])

    def test_a_licence_that_is_not_cc0_is_refused_and_nothing_is_downloaded(self):
        code, text = self.run_main("--sources", self.source(license="CC-BY-4.0"))
        self.assertEqual(code, 1)
        self.assertIn("REFUSED", text)
        self.assertFalse((self.music / "calm.mp3").exists())

    def test_an_entry_without_a_licence_page_is_refused(self):
        code, text = self.run_main("--sources", self.source(license_url=""))
        self.assertEqual(code, 1)
        self.assertIn("license_url", text)

    def test_a_file_that_changed_after_it_was_recorded_is_refused(self):
        self.run_main("--sources", self.source())
        (self.music / "calm.mp3").write_bytes(b"something else")
        code, text = self.run_main("--sources", self.source())
        self.assertEqual(code, 1)
        self.assertIn("SHA-256 differs", text)

    def test_a_failed_download_is_reported_not_hidden(self):
        code, text = self.run_main("--sources", self.source(url=(self.root / "nope.mp3").as_uri()))
        self.assertEqual(code, 1)
        self.assertIn("FAILED", text)

    def test_dry_run_changes_nothing(self):
        code, text = self.run_main("--sources", self.source(), "--dry-run")
        self.assertEqual(code, 0)
        self.assertFalse(self.music.exists() and any(self.music.iterdir()))

    def test_approving_an_unknown_file_says_so(self):
        code, text = self.run_main("--approve", "ghost.mp3")
        self.assertEqual(code, 1)
        self.assertIn("not in any manifest", text)

    def test_list_shows_why_a_file_is_blocked(self):
        self.run_main("--sources", self.source())
        code, text = self.run_main("--list", "--kind", "music")
        self.assertEqual(code, 0)
        self.assertIn("BLOCKED  calm.mp3", text)


if __name__ == "__main__":
    unittest.main()
