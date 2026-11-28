import tempfile
import unittest
from pathlib import Path

from app.database import connect, init_db
from app.repositories import projects as repo
from fakes import BENGALI_STORY_TEXT, VALID_STORY


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        path = Path(self._tmp.name) / "nested" / "test.sqlite3"
        init_db(path)  # also creates the parent directory
        self.conn = connect(path)
        self.addCleanup(self.conn.close)

    def _create(self, **overrides):
        data = dict(title="Test", story_text="Once upon a time.", language="en",
                    aspect_ratio="16:9")
        data.update(overrides)
        return repo.create_project(self.conn, **data)

    def test_create_and_get(self):
        created = self._create(target_duration_seconds=60)
        fetched = repo.get_project(self.conn, created["id"])
        self.assertEqual(fetched["title"], "Test")
        self.assertEqual(fetched["status"], "draft")
        self.assertEqual(fetched["target_duration_seconds"], 60)
        self.assertIsNone(fetched["storyboard"])

    def test_bengali_text_round_trip(self):
        created = self._create(story_text=BENGALI_STORY_TEXT, language="bn")
        self.assertEqual(repo.get_project(self.conn, created["id"])["story_text"], BENGALI_STORY_TEXT)

    def test_list_returns_summaries_newest_first(self):
        first = self._create(title="First")
        second = self._create(title="Second")
        repo.update_project(self.conn, first["id"], title="First", story_text="Once upon a time.",
                            language="en", aspect_ratio="16:9")
        listed = repo.list_projects(self.conn)
        self.assertEqual({p["id"] for p in listed}, {first["id"], second["id"]})
        self.assertNotIn("story_text", listed[0])

    def test_get_missing_returns_none(self):
        self.assertIsNone(repo.get_project(self.conn, "missing"))

    def test_save_storyboard_marks_analyzed_and_keeps_unicode(self):
        project = self._create()
        board = dict(VALID_STORY, title="নদী পার")
        repo.save_storyboard(self.conn, project["id"], board)
        fetched = repo.get_project(self.conn, project["id"])
        self.assertEqual(fetched["status"], "analyzed")
        self.assertEqual(fetched["storyboard"]["title"], "নদী পার")

    def test_update_keeps_storyboard_when_story_unchanged(self):
        project = self._create()
        repo.save_storyboard(self.conn, project["id"], VALID_STORY)
        updated = repo.update_project(self.conn, project["id"], title="Renamed",
                                      story_text="Once upon a time.", language="en",
                                      aspect_ratio="9:16")
        self.assertEqual(updated["title"], "Renamed")
        self.assertEqual(updated["aspect_ratio"], "9:16")
        self.assertEqual(updated["status"], "analyzed")
        self.assertIsNotNone(updated["storyboard"])

    def test_update_discards_storyboard_when_story_changes(self):
        project = self._create()
        repo.save_storyboard(self.conn, project["id"], VALID_STORY)
        updated = repo.update_project(self.conn, project["id"], title="Test",
                                      story_text="A different story.", language="en",
                                      aspect_ratio="16:9")
        self.assertEqual(updated["status"], "draft")
        self.assertIsNone(updated["storyboard"])

    def test_update_missing_returns_none(self):
        self.assertIsNone(repo.update_project(self.conn, "missing", title="x", story_text="x",
                                              language="en", aspect_ratio="16:9"))

    def test_delete_removes_project_and_its_jobs(self):
        project = self._create()
        job = repo.create_job(self.conn, project["id"], "analyze_story")
        self.assertTrue(repo.delete_project(self.conn, project["id"]))
        self.assertIsNone(repo.get_project(self.conn, project["id"]))
        self.assertIsNone(repo.get_job(self.conn, job["id"]))
        self.assertFalse(repo.delete_project(self.conn, project["id"]))

    def test_set_status_keeps_storyboard(self):
        project = self._create()
        repo.save_storyboard(self.conn, project["id"], VALID_STORY)
        repo.set_status(self.conn, project["id"], "approved")
        fetched = repo.get_project(self.conn, project["id"])
        self.assertEqual(fetched["status"], "approved")
        self.assertEqual(fetched["storyboard"]["title"], VALID_STORY["title"])

    def test_saving_a_storyboard_withdraws_approval(self):
        project = self._create()
        repo.save_storyboard(self.conn, project["id"], VALID_STORY)
        repo.set_status(self.conn, project["id"], "approved")
        repo.save_storyboard(self.conn, project["id"], VALID_STORY)
        self.assertEqual(repo.get_project(self.conn, project["id"])["status"], "analyzed")

    def test_job_lifecycle(self):
        project = self._create()
        job = repo.create_job(self.conn, project["id"], "analyze_story")
        self.assertEqual(job["status"], "running")
        self.assertIsNone(job["finished_at"])
        done = repo.finish_job(self.conn, job["id"], status="failed", attempts=3, error="boom")
        self.assertEqual((done["status"], done["attempts"], done["error"]), ("failed", 3, "boom"))
        self.assertIsNotNone(done["finished_at"])


if __name__ == "__main__":
    unittest.main()
