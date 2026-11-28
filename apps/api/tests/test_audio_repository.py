import tempfile
import unittest
from pathlib import Path

from app.database import connect, init_db
from app.repositories import audio as audio_repo
from app.repositories import projects as projects_repo


class AudioRepositoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "db.sqlite3"
        init_db(path)
        self.conn = connect(path)
        self.addCleanup(self.conn.close)
        self.project = projects_repo.create_project(
            self.conn, title="T", story_text="S", language="en", aspect_ratio="16:9")["id"]

    def save(self, segment_id="scene-001-s01", hash_="h1", chunks=None):
        audio_repo.save_audio(
            self.conn, self.project, segment_id, "scene-001", 1, audio_hash=hash_,
            audio_path=f"segments/{segment_id}.wav", duration_seconds=2.5,
            chunks=chunks if chunks is not None else [{"text": "আমি", "start": 0.0, "end": 2.5}])

    def test_existing_databases_get_the_table_on_init(self):
        # init_db runs CREATE TABLE IF NOT EXISTS, so a Phase 2 database is upgraded in place.
        tables = {r[0] for r in self.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertIn("audio_segments", tables)

    def test_save_and_read_back(self):
        self.save()
        row = audio_repo.get_row(self.conn, self.project, "scene-001-s01")
        self.assertEqual((row["status"], row["audio_hash"], row["duration_seconds"]), ("ready", "h1", 2.5))
        self.assertEqual(row["chunks"], [{"text": "আমি", "start": 0.0, "end": 2.5}])  # Bengali survives
        self.assertEqual(row["overrides"], {})
        self.assertIsNone(row["start_seconds"])
        self.assertIsNone(audio_repo.get_row(self.conn, self.project, "scene-009-s01"))

    def test_overrides_are_kept_when_audio_is_saved_and_vice_versa(self):
        audio_repo.set_overrides(self.conn, self.project, "scene-001-s01", "scene-001", 1, {"speed": 1.2})
        self.assertEqual(audio_repo.get_row(self.conn, self.project, "scene-001-s01")["status"], "pending")
        self.save()
        row = audio_repo.get_row(self.conn, self.project, "scene-001-s01")
        self.assertEqual((row["status"], row["overrides"]), ("ready", {"speed": 1.2}))
        audio_repo.set_overrides(self.conn, self.project, "scene-001-s01", "scene-001", 1, {})
        row = audio_repo.get_row(self.conn, self.project, "scene-001-s01")
        self.assertEqual((row["status"], row["audio_hash"], row["overrides"]), ("ready", "h1", {}))

    def test_saving_new_audio_clears_old_timing(self):
        self.save()
        audio_repo.save_spans(self.conn, self.project, {"scene-001-s01": (0.1, 2.6)})
        row = audio_repo.get_row(self.conn, self.project, "scene-001-s01")
        self.assertEqual((row["start_seconds"], row["end_seconds"]), (0.1, 2.6))
        self.save(hash_="h2")
        row = audio_repo.get_row(self.conn, self.project, "scene-001-s01")
        self.assertEqual((row["audio_hash"], row["start_seconds"], row["end_seconds"]), ("h2", None, None))

    def test_failure_keeps_previous_audio_and_override_change_clears_it(self):
        self.save()
        audio_repo.save_failure(self.conn, self.project, "scene-001-s01", "scene-001", 1, "engine crashed")
        row = audio_repo.get_row(self.conn, self.project, "scene-001-s01")
        self.assertEqual((row["status"], row["error"], row["audio_hash"]), ("failed", "engine crashed", "h1"))
        audio_repo.set_overrides(self.conn, self.project, "scene-001-s01", "scene-001", 1, {"pitch": 1})
        row = audio_repo.get_row(self.conn, self.project, "scene-001-s01")
        self.assertEqual((row["status"], row["error"]), ("pending", None))
        self.save()
        audio_repo.save_failure(self.conn, self.project, "scene-001-s02", "scene-001", 2, "first failure")
        self.assertEqual(audio_repo.get_row(self.conn, self.project, "scene-001-s02")["status"], "failed")

    def test_get_rows_delete_rows_and_cascade(self):
        self.save("scene-001-s01")
        self.save("scene-001-s02")
        self.assertEqual(set(audio_repo.get_rows(self.conn, self.project)), {"scene-001-s01", "scene-001-s02"})
        audio_repo.delete_rows(self.conn, self.project, ["scene-001-s02"])
        self.assertEqual(set(audio_repo.get_rows(self.conn, self.project)), {"scene-001-s01"})
        projects_repo.delete_project(self.conn, self.project)
        self.assertEqual(audio_repo.get_rows(self.conn, self.project), {})


if __name__ == "__main__":
    unittest.main()
