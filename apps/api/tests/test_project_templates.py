"""Phase 8: project templates."""
import unittest

from render_fixtures import Env
from app.project_templates import (
    BUILTIN_TEMPLATES, TemplateConflictError, TemplateInputError, TemplateNotFoundError, TemplateService,
)
from app.repositories import projects as projects_repo
from app.repositories import templates as repo
from app.repositories import voice_settings as emotion_repo
from app.timeline_engine.settings import clean_settings
from app.tts.base import VoiceSpec
from app.tts.registry import BUILTIN_VOICES, VoiceRegistry
from app.visual_engine.raster import FrameRasterizer
from app.voice_engine.audio import AudioProcessor

READY = AudioProcessor().available() and FrameRasterizer().available()


class TemplateEnv(Env):
    def __init__(self, test):
        super().__init__(test, generate_voice=False)
        specs = list(BUILTIN_VOICES) + [VoiceSpec(id="alt-bn", label="Alt Bengali", engine="placeholder", language="bn")]
        self.registry = VoiceRegistry(specs)
        self.templates = TemplateService(self.conn, self.registry, self.service)

    def setup_project(self, **changes):
        """Give the first project a distinctive setup and return its id."""
        projects_repo.update_project(self.conn, self.project_id, **{
            "title": "River", "story_text": "A story.", "language": "en", "aspect_ratio": "9:16",
            "target_duration_seconds": 90, "voice_id": "placeholder-en", **changes})
        self.service.save_settings(self.project_id, {"subtitles": "both", "music": "off", "ambience": False,
                                                     "music_volume": 0.2, "character_motion": "basic"})
        emotion_repo.save_emotion_model(self.conn, self.project_id, "contextual")
        return self.project_id


class BuiltinTests(unittest.TestCase):
    def test_the_built_ins_are_valid_and_distinct(self):
        self.assertEqual(len(BUILTIN_TEMPLATES), 5)
        self.assertEqual(len({t["id"] for t in BUILTIN_TEMPLATES}), 5)
        self.assertEqual(len({t["name"].casefold() for t in BUILTIN_TEMPLATES}), 5)
        for template in BUILTIN_TEMPLATES:
            self.assertTrue(template["builtin"])
            self.assertIn(template["aspect_ratio"], ("16:9", "9:16", "1:1"))
            self.assertEqual(clean_settings(template["render_settings"]), template["render_settings"])
            self.assertIsNone(template["language"])  # chosen when used
            self.assertIsNone(template["voice_id"])

    def test_the_shapes(self):
        shapes = {t["id"]: (t["aspect_ratio"], t["target_duration_seconds"]) for t in BUILTIN_TEMPLATES}
        self.assertEqual(shapes["builtin-vertical-short"], ("9:16", 60))
        self.assertEqual(shapes["builtin-square-post"], ("1:1", 45))
        self.assertEqual(shapes["builtin-widescreen-story"], ("16:9", None))


@unittest.skipUnless(READY, "ffmpeg with librsvg is required")
class TemplateServiceTests(unittest.TestCase):
    def setUp(self):
        self.env = TemplateEnv(self)
        self.service = self.env.templates

    # ---- listing ---------------------------------------------------------------------

    def test_built_ins_come_first_then_saved_newest_first(self):
        pid = self.env.setup_project()
        first = self.service.create_from_project(pid, "First")
        second = self.service.create_from_project(pid, "Second")
        listed = self.service.list()
        self.assertEqual([t["builtin"] for t in listed], [True] * 5 + [False, False])
        self.assertEqual([t["id"] for t in listed[5:]], [second["id"], first["id"]])

    def test_get_a_built_in_returns_a_copy(self):
        template = self.service.get("builtin-square-post")
        template["name"] = "changed"
        self.assertEqual(self.service.get("builtin-square-post")["name"], "Square post")

    def test_unknown_template(self):
        with self.assertRaises(TemplateNotFoundError):
            self.service.get("nope")

    # ---- saving ----------------------------------------------------------------------

    def test_saving_a_project_keeps_its_choices_and_nothing_of_the_story(self):
        pid = self.env.setup_project()
        saved = self.service.create_from_project(pid, "  My look  ", "Vertical with quiet sound")
        self.assertEqual((saved["name"], saved["description"], saved["builtin"]), ("My look", "Vertical with quiet sound", False))
        self.assertEqual((saved["language"], saved["aspect_ratio"], saved["target_duration_seconds"], saved["voice_id"]),
                         ("en", "9:16", 90, "placeholder-en"))
        self.assertEqual(saved["render_settings"], {**clean_settings({}), "subtitles": "both", "music": "off",
                                                    "ambience": False, "music_volume": 0.2, "character_motion": "basic"})
        self.assertEqual(saved["emotion_model"], "contextual")
        self.assertNotIn("story_text", saved)
        self.assertNotIn("storyboard", saved)

    def test_a_project_with_no_choices_made_saves_the_defaults(self):
        saved = self.service.create_from_project(self.env.project_id, "Plain")
        self.assertEqual((saved["render_settings"], saved["emotion_model"]), (clean_settings({}), "basic"))

    def test_names(self):
        pid = self.env.project_id
        with self.assertRaises(TemplateInputError):
            self.service.create_from_project(pid, "   ")
        with self.assertRaises(TemplateInputError):
            self.service.create_from_project(pid, "x" * 81)
        with self.assertRaises(TemplateInputError):
            self.service.create_from_project(pid, "ok", "d" * 301)
        self.service.create_from_project(pid, "Mine")
        with self.assertRaises(TemplateConflictError):
            self.service.create_from_project(pid, "mine")  # case does not make a different name
        with self.assertRaises(TemplateConflictError):
            self.service.create_from_project(pid, "Square POST")  # nor does it with a built-in

    def test_unknown_project(self):
        with self.assertRaises(TemplateNotFoundError):
            self.service.create_from_project("nope", "X")

    def test_a_saved_template_does_not_follow_its_project(self):
        pid = self.env.setup_project()
        saved = self.service.create_from_project(pid, "Frozen")
        self.env.service.save_settings(pid, {"music": "generated", "subtitles": "off"})
        emotion_repo.save_emotion_model(self.env.conn, pid, "basic")
        again = self.service.get(saved["id"])
        self.assertEqual((again["render_settings"]["subtitles"], again["emotion_model"]), ("both", "contextual"))

    # ---- changing and deleting ----------------------------------------------------

    def test_rename_and_describe(self):
        saved = self.service.create_from_project(self.env.project_id, "Old")
        updated = self.service.update(saved["id"], "New", "Better words")
        self.assertEqual((updated["name"], updated["description"]), ("New", "Better words"))
        self.assertEqual(self.service.update(saved["id"], None, "Only this")["name"], "New")
        self.assertEqual(self.service.update(saved["id"], "New", None)["description"], "Only this")  # its own name is fine

    def test_a_rename_cannot_take_another_templates_name(self):
        a = self.service.create_from_project(self.env.project_id, "A")
        self.service.create_from_project(self.env.project_id, "B")
        with self.assertRaises(TemplateConflictError):
            self.service.update(a["id"], "b", None)

    def test_built_ins_are_fixed(self):
        with self.assertRaises(TemplateConflictError):
            self.service.update("builtin-square-post", "Mine", None)
        with self.assertRaises(TemplateConflictError):
            self.service.delete("builtin-square-post")

    def test_delete(self):
        saved = self.service.create_from_project(self.env.project_id, "Gone")
        self.service.delete(saved["id"])
        with self.assertRaises(TemplateNotFoundError):
            self.service.get(saved["id"])
        with self.assertRaises(TemplateNotFoundError):
            self.service.delete(saved["id"])

    # ---- using -----------------------------------------------------------------------

    def test_using_a_saved_template_makes_a_project_with_the_same_choices(self):
        saved = self.service.create_from_project(self.env.setup_project(), "Look")
        project, notes = self.service.use(saved["id"], "Second story", "Once upon a time.")
        self.assertEqual(notes, [])
        self.assertNotEqual(project["id"], self.env.project_id)
        self.assertEqual((project["title"], project["story_text"], project["status"]), ("Second story", "Once upon a time.", "draft"))
        self.assertEqual((project["language"], project["aspect_ratio"], project["target_duration_seconds"], project["voice_id"]),
                         ("en", "9:16", 90, "placeholder-en"))
        self.assertEqual(self.env.service.settings(project["id"]), saved["render_settings"])
        self.assertEqual(emotion_repo.get_emotion_model(self.env.conn, project["id"]), "contextual")
        self.assertIsNone(project["storyboard"])

    def test_the_new_project_is_independent_of_the_template(self):
        saved = self.service.create_from_project(self.env.setup_project(), "Look")
        project, _ = self.service.use(saved["id"], "T", "S")
        self.env.service.save_settings(project["id"], {"subtitles": "off"})
        self.assertEqual(self.service.get(saved["id"])["render_settings"]["subtitles"], "both")

    def test_every_built_in_can_be_used(self):
        for template in BUILTIN_TEMPLATES:
            project, notes = self.service.use(template["id"], template["name"], "A story.", "bn")
            self.assertEqual((project["aspect_ratio"], project["target_duration_seconds"], project["language"]),
                             (template["aspect_ratio"], template["target_duration_seconds"], "bn"), template["id"])
            self.assertEqual(self.env.service.settings(project["id"]), template["render_settings"])
            self.assertEqual(emotion_repo.get_emotion_model(self.env.conn, project["id"]), template["emotion_model"])
            self.assertEqual(notes, [])

    def test_an_open_language_must_be_given(self):
        with self.assertRaises(TemplateInputError):
            self.service.use("builtin-square-post", "T", "S")
        with self.assertRaises(TemplateInputError):
            self.service.use("builtin-square-post", "T", "S", "fr")

    def test_a_language_given_wins_and_a_voice_for_another_language_is_left_out_with_a_note(self):
        saved = self.service.create_from_project(self.env.setup_project(), "English look")
        project, notes = self.service.use(saved["id"], "T", "S", "bn")
        self.assertEqual((project["language"], project["voice_id"]), ("bn", None))
        self.assertEqual(len(notes), 1)
        self.assertIn("placeholder-en", notes[0])

    def test_a_voice_that_is_gone_is_left_out_with_a_note(self):
        saved = self.service.create_from_project(self.env.setup_project(), "Look")
        self.service.registry = VoiceRegistry([BUILTIN_VOICES[0]])
        project, notes = self.service.use(saved["id"], "T", "S")
        self.assertIsNone(project["voice_id"])
        self.assertIn("not installed", notes[0])

    def test_a_voice_for_the_right_language_is_kept_when_the_language_is_given_again(self):
        saved = self.service.create_from_project(self.env.setup_project(language="bn", voice_id="alt-bn"), "Bengali look")
        project, notes = self.service.use(saved["id"], "T", "S", "bn")
        self.assertEqual((project["voice_id"], notes), ("alt-bn", []))

    def test_music_that_is_no_longer_in_the_folder_falls_back_with_a_note(self):
        self.env.config.music_dir.mkdir(parents=True, exist_ok=True)
        (self.env.config.music_dir / "calm.mp3").write_bytes(b"x")
        self.env.service.save_settings(self.env.project_id, {"music": "file", "music_file": "calm.mp3"})
        saved = self.service.create_from_project(self.env.project_id, "With music")
        (self.env.config.music_dir / "calm.mp3").unlink()
        project, notes = self.service.use(saved["id"], "T", "S")
        settings = self.env.service.settings(project["id"])
        self.assertEqual((settings["music"], settings["music_file"]), ("generated", None))
        self.assertIn("calm.mp3", notes[0])

    def test_title_and_story_are_required(self):
        with self.assertRaises(TemplateInputError):
            self.service.use("builtin-square-post", "  ", "S", "en")
        with self.assertRaises(TemplateInputError):
            self.service.use("builtin-square-post", "T", "", "en")
        self.assertEqual(len(projects_repo.list_projects(self.env.conn)), 1)  # nothing half-made

    def test_using_an_unknown_template(self):
        with self.assertRaises(TemplateNotFoundError):
            self.service.use("nope", "T", "S", "en")


class RepositoryTests(unittest.TestCase):
    def test_round_trip(self):
        import tempfile
        from pathlib import Path
        from app.database import connect, init_db
        with tempfile.TemporaryDirectory() as tmp:
            init_db(Path(tmp) / "db.sqlite3")
            conn = connect(Path(tmp) / "db.sqlite3")
            self.addCleanup(conn.close)
            made = repo.create_template(conn, "Name", "Desc", {"language": "bn", "aspect_ratio": "1:1"})
            self.assertEqual((made["name"], made["language"], made["builtin"]), ("Name", "bn", False))
            self.assertTrue(made["id"].startswith("t-"))
            self.assertEqual(repo.update_template(conn, made["id"], "Other", "")["name"], "Other")
            self.assertTrue(repo.delete_template(conn, made["id"]))
            self.assertFalse(repo.delete_template(conn, made["id"]))
            self.assertIsNone(repo.get_template(conn, made["id"]))


if __name__ == "__main__":
    unittest.main()
