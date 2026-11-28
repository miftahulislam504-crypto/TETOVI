"""Phase 7 multi-voice: the cast, per-voice engines, stale detection and validation."""
import tempfile
import unittest
from pathlib import Path

from fakes import valid_story
from app.database import connect, init_db
from app.repositories import cast as cast_repo
from app.repositories import projects as projects_repo
from app.tts.placeholder import PlaceholderEngine
from app.tts.base import VoiceSpec
from app.tts.registry import BUILTIN_VOICES, VoiceRegistry
from app.voice_engine.audio import AudioProcessor
from app.voice_engine.service import SegmentNotFoundError, VoiceNotReadyError, VoiceSelectionError, VoiceService

PROCESSOR = AudioProcessor()
EXTRA_VOICES = (
    VoiceSpec(id="alt-en-1", label="Second English voice", engine="placeholder", language="en"),
    VoiceSpec(id="alt-en-2", label="Third English voice", engine="placeholder", language="en"),
    VoiceSpec(id="alt-bn-1", label="Bengali voice", engine="placeholder", language="bn"),
)


class RecordingEngine(PlaceholderEngine):
    """Placeholder audio that remembers which voice was asked to say what."""

    log = []

    def synthesize(self, text):
        type(self).log.append((self.voice.id, text))
        return super().synthesize(text)


@unittest.skipUnless(PROCESSOR.available(), "ffmpeg is required")
class CastTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = Path(tmp.name) / "db.sqlite3"
        init_db(db_path)
        self.conn = connect(db_path)
        self.addCleanup(self.conn.close)
        RecordingEngine.log = []
        self.specs = list(BUILTIN_VOICES) + list(EXTRA_VOICES)
        self.make_service()
        self.project_id = projects_repo.create_project(
            self.conn, title="River", story_text="A boy crosses a river.", language="en",
            aspect_ratio="16:9", voice_id="placeholder-en")["id"]
        projects_repo.save_storyboard(self.conn, self.project_id, valid_story())
        projects_repo.set_status(self.conn, self.project_id, "approved")

    def make_service(self, specs=None):
        registry = VoiceRegistry(specs or self.specs, factories={"placeholder": RecordingEngine})
        self.service = VoiceService(self.conn, registry, PROCESSOR, Path(self.conn.execute("PRAGMA database_list").fetchone()[2]).parent / "audio")

    @property
    def project(self):
        return projects_repo.get_project(self.conn, self.project_id)

    def segments(self):
        return {s["id"]: s for scene in self.service.state(self.project)["scenes"] for s in scene["segments"]}

    # ---- the cast in the state ---------------------------------------------------------

    def test_state_lists_every_character_with_line_counts(self):
        cast = {m["character_id"]: m for m in self.service.state(self.project)["cast"]}
        self.assertEqual(set(cast), {"rahim", "nila"})
        self.assertEqual((cast["nila"]["lines"], cast["rahim"]["lines"]), (1, 0))
        self.assertEqual(cast["nila"]["name"], "Nila")

    def test_without_a_cast_everyone_uses_the_project_voice(self):
        for member in self.service.state(self.project)["cast"]:
            self.assertIsNone(member["voice_id"])
            self.assertEqual(member["effective_voice_id"], "placeholder-en")

    def test_set_cast_shows_in_state(self):
        self.service.set_cast(self.project, {"nila": "alt-en-1"})
        nila = next(m for m in self.service.state(self.project)["cast"] if m["character_id"] == "nila")
        self.assertEqual((nila["voice_id"], nila["effective_voice_id"]), ("alt-en-1", "alt-en-1"))
        self.assertEqual(self.segments()["scene-001-s02"]["voice_id"], "alt-en-1")
        self.assertEqual(self.segments()["scene-001-s01"]["voice_id"], "placeholder-en")

    # ---- generation uses each voice ----------------------------------------------------

    def test_each_line_is_spoken_by_its_own_voice(self):
        self.service.set_cast(self.project, {"nila": "alt-en-1"})
        result = self.service.generate(self.project)
        self.assertEqual((result["generated"], result["failures"]), (3, []))
        by_text = {text: voice for voice, text in RecordingEngine.log}
        self.assertEqual(by_text["Can we still cross?"], "alt-en-1")
        self.assertEqual(by_text["The river had swallowed the road overnight."], "placeholder-en")
        self.assertEqual({v for v, _ in RecordingEngine.log}, {"alt-en-1", "placeholder-en"})

    def test_a_scene_mixes_voices_into_one_track(self):
        self.service.set_cast(self.project, {"nila": "alt-en-1"})
        self.service.generate(self.project)
        self.assertTrue(self.service.state(self.project)["ready"])
        self.assertIsNotNone(self.service.ensure_scene_audio(self.project, "scene-001"))

    def test_changing_one_characters_voice_makes_only_that_segment_stale(self):
        self.service.set_cast(self.project, {"nila": "alt-en-1"})
        self.service.generate(self.project)
        RecordingEngine.log = []
        self.service.set_cast(self.project, {"nila": "alt-en-2"})
        states = {sid: s["status"] for sid, s in self.segments().items()}
        self.assertEqual(states, {"scene-001-s01": "ready", "scene-001-s02": "stale", "scene-002-s01": "ready"})
        result = self.service.generate(self.project)
        self.assertEqual(result["attempted"], 1)
        self.assertEqual(RecordingEngine.log[0][0], "alt-en-2")
        self.assertTrue(self.service.state(self.project)["ready"])

    def test_clearing_a_characters_voice_returns_to_the_project_voice(self):
        self.service.set_cast(self.project, {"nila": "alt-en-1"})
        self.service.generate(self.project)
        self.service.set_cast(self.project, {"nila": None})
        self.assertEqual(cast_repo.get_cast(self.conn, self.project_id), {})
        self.assertEqual(self.segments()["scene-001-s02"]["voice_id"], "placeholder-en")
        self.assertEqual(self.segments()["scene-001-s02"]["status"], "stale")

    def test_changing_the_project_voice_moves_only_characters_without_their_own(self):
        projects_repo.update_project(self.conn, self.project_id, title="River", story_text="A boy crosses a river.",
                                     language="en", aspect_ratio="16:9", voice_id="alt-en-2")
        self.service.set_cast(self.project, {"nila": "alt-en-1"})
        voices = {sid: s["voice_id"] for sid, s in self.segments().items()}
        self.assertEqual(voices, {"scene-001-s01": "alt-en-2", "scene-001-s02": "alt-en-1", "scene-002-s01": "alt-en-2"})

    def test_regenerating_one_segment_uses_its_voice(self):
        self.service.set_cast(self.project, {"nila": "alt-en-1"})
        self.service.generate(self.project)
        RecordingEngine.log = []
        self.service.regenerate_segment(self.project, "scene-001-s02")
        self.assertEqual(RecordingEngine.log, [("alt-en-1", "Can we still cross?")])

    # ---- validation --------------------------------------------------------------------

    def test_set_cast_replaces_the_whole_cast(self):
        self.service.set_cast(self.project, {"nila": "alt-en-1", "rahim": "alt-en-2"})
        self.service.set_cast(self.project, {"rahim": "alt-en-2"})
        self.assertEqual(cast_repo.get_cast(self.conn, self.project_id), {"rahim": "alt-en-2"})

    def test_an_unknown_character_is_refused(self):
        with self.assertRaisesRegex(VoiceSelectionError, "not a character"):
            self.service.set_cast(self.project, {"ghost": "alt-en-1"})
        self.assertEqual(cast_repo.get_cast(self.conn, self.project_id), {})

    def test_an_unknown_voice_is_refused_and_nothing_is_saved(self):
        self.service.set_cast(self.project, {"nila": "alt-en-1"})
        with self.assertRaisesRegex(VoiceSelectionError, "not available"):
            self.service.set_cast(self.project, {"nila": "alt-en-1", "rahim": "nope"})
        self.assertEqual(cast_repo.get_cast(self.conn, self.project_id), {"nila": "alt-en-1"})

    def test_a_voice_of_the_wrong_language_is_refused(self):
        with self.assertRaisesRegex(VoiceSelectionError, "speaks 'bn'"):
            self.service.set_cast(self.project, {"nila": "alt-bn-1"})

    def test_set_cast_needs_a_storyboard(self):
        empty = projects_repo.create_project(self.conn, title="Empty", story_text="x", language="en",
                                             aspect_ratio="16:9", voice_id="placeholder-en")
        with self.assertRaises(VoiceNotReadyError):
            self.service.set_cast(empty, {})

    def test_a_voice_that_has_gone_blocks_only_the_scenes_that_use_it(self):
        self.service.set_cast(self.project, {"nila": "alt-en-1"})
        self.make_service([s for s in self.specs if s.id != "alt-en-1"])
        with self.assertRaisesRegex(VoiceSelectionError, "Nila"):
            self.service.generate(self.project)
        self.assertEqual(self.service.generate(self.project, scene_id="scene-002")["generated"], 1)

    def test_the_project_voice_is_still_required(self):
        projects_repo.update_project(self.conn, self.project_id, title="River", story_text="A boy crosses a river.",
                                     language="en", aspect_ratio="16:9", voice_id=None)
        self.service.set_cast(self.project, {"nila": "alt-en-1"})
        with self.assertRaises(VoiceNotReadyError):
            self.service.generate(self.project)

    def test_regenerating_an_unknown_segment_is_a_not_found(self):
        with self.assertRaises(SegmentNotFoundError):
            self.service.regenerate_segment(self.project, "scene-009-s01")


class CastRepositoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        init_db(Path(tmp.name) / "db.sqlite3")
        self.conn = connect(Path(tmp.name) / "db.sqlite3")
        self.addCleanup(self.conn.close)
        self.pid = projects_repo.create_project(self.conn, title="T", story_text="x", language="en", aspect_ratio="16:9")["id"]

    def test_round_trip_and_replace(self):
        cast_repo.replace_cast(self.conn, self.pid, {"a": "v1", "b": "v2"})
        self.assertEqual(cast_repo.get_cast(self.conn, self.pid), {"a": "v1", "b": "v2"})
        cast_repo.replace_cast(self.conn, self.pid, {"a": "v3"})
        self.assertEqual(cast_repo.get_cast(self.conn, self.pid), {"a": "v3"})

    def test_deleting_the_project_deletes_its_cast(self):
        cast_repo.replace_cast(self.conn, self.pid, {"a": "v1"})
        projects_repo.delete_project(self.conn, self.pid)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM character_voices").fetchone()[0], 0)

    def test_projects_do_not_share_a_cast(self):
        other = projects_repo.create_project(self.conn, title="U", story_text="x", language="en", aspect_ratio="16:9")["id"]
        cast_repo.replace_cast(self.conn, self.pid, {"a": "v1"})
        self.assertEqual(cast_repo.get_cast(self.conn, other), {})

    def test_an_old_database_gets_the_table(self):
        self.conn.execute("DROP TABLE character_voices")
        self.conn.commit()
        path = Path(self.conn.execute("PRAGMA database_list").fetchone()[2])
        init_db(path)
        cast_repo.replace_cast(self.conn, self.pid, {"a": "v1"})
        self.assertEqual(cast_repo.get_cast(self.conn, self.pid), {"a": "v1"})


if __name__ == "__main__":
    unittest.main()
