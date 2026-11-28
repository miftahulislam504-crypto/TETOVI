import copy
import tempfile
import unittest
from pathlib import Path

from app.database import connect, init_db
from app.repositories import projects as projects_repo
from app.repositories import visuals as visuals_repo
from app.visual_engine.assets import MAX_ASSET_BYTES, sniff_image
from app.visual_engine.composer import VisualInputError
from app.visual_engine.raster import FrameRasterizer, RasterError
from app.visual_engine.service import (
    AssetError, AssetNotFoundError, SceneNotFoundError, VisualNotReadyError, VisualService, remove_project_frames,
)
from fakes import VALID_STORY
from test_visual_svg import PNG_1PX

HAS_PNG = FrameRasterizer().available()


class BrokenRasterizer:
    def available(self):
        return True

    def svg_to_png(self, svg):
        raise RasterError("ffmpeg failed to draw the frame: boom")


class NoPngRasterizer:
    def available(self):
        return False


class ServiceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.frames = Path(tmp.name) / "frames"
        db = Path(tmp.name) / "t.sqlite3"
        init_db(db)
        self.conn = connect(db)
        self.addCleanup(self.conn.close)
        project = projects_repo.create_project(self.conn, title="River", story_text="A story.", language="en",
                                               aspect_ratio="16:9")
        self.project_id = project["id"]
        projects_repo.save_storyboard(self.conn, self.project_id, copy.deepcopy(VALID_STORY))
        self.service = self.make()

    def make(self, rasterizer=None):
        return VisualService(self.conn, self.frames, rasterizer or FrameRasterizer())

    def project(self):
        return projects_repo.get_project(self.conn, self.project_id)

    def statuses(self, service=None):
        return [s["status"] for s in (service or self.service).state(self.project())["scenes"]]

    # ---- state and generating ------------------------------------------------------------

    def test_needs_a_storyboard(self):
        empty = projects_repo.create_project(self.conn, title="E", story_text="x", language="en", aspect_ratio="16:9")
        with self.assertRaises(VisualNotReadyError):
            self.service.state(empty)
        with self.assertRaises(VisualNotReadyError):
            self.service.generate(empty)

    def test_new_project_is_pending_and_describes_each_scene(self):
        state = self.service.state(self.project())
        self.assertFalse(state["ready"])
        self.assertEqual(self.statuses(), ["pending", "pending"])
        first = state["scenes"][0]
        self.assertEqual((first["background"]["id"], first["template"], first["camera"]), ("river", "duo", "zoom_in"))
        self.assertEqual([c["id"] for c in state["characters"]], ["rahim", "nila"])
        self.assertEqual(len(state["catalog"]["backgrounds"]), 10)

    def test_generate_writes_the_frames_and_marks_them_ready(self):
        result = self.service.generate(self.project())
        self.assertEqual((result["attempted"], result["generated"], result["failures"]), (2, 2, []))
        state = self.service.state(self.project())
        self.assertTrue(state["ready"])
        svg = self.frames / self.project_id / "scenes" / "scene-001.svg"
        self.assertTrue(svg.is_file())
        self.assertTrue(svg.read_text(encoding="utf-8").startswith("<svg"))
        if HAS_PNG:
            self.assertTrue(state["scenes"][0]["has_png"])
            self.assertTrue(self.service.stored_frame(self.project(), "scene-001", "png").is_file())

    def test_generating_again_does_nothing_unless_forced(self):
        self.service.generate(self.project())
        self.assertEqual(self.service.generate(self.project())["attempted"], 0)
        self.assertEqual(self.service.generate(self.project(), force=True)["attempted"], 2)

    def test_one_scene_only(self):
        result = self.service.generate(self.project(), scene_id="scene-002")
        self.assertEqual(result["generated"], 1)
        self.assertEqual(self.statuses(), ["pending", "ready"])
        with self.assertRaises(SceneNotFoundError):
            self.service.generate(self.project(), scene_id="scene-009")

    def test_editing_the_storyboard_makes_the_frame_outdated(self):
        self.service.generate(self.project())
        story = copy.deepcopy(VALID_STORY)
        story["scenes"][0]["time_of_day"] = "night"
        projects_repo.save_storyboard(self.conn, self.project_id, story)
        self.assertEqual(self.statuses(), ["stale", "ready"])
        self.assertIsNone(self.service.stored_frame(self.project(), "scene-001", "svg"))
        self.service.generate(self.project())
        self.assertEqual(self.statuses(), ["ready", "ready"])

    def test_editing_a_character_outdates_every_scene_they_are_in(self):
        self.service.generate(self.project())
        story = copy.deepcopy(VALID_STORY)
        story["characters"][0]["clothing"] = "a green shirt and brown shorts"
        projects_repo.save_storyboard(self.conn, self.project_id, story)
        self.assertEqual(self.statuses(), ["stale", "stale"])

    def test_changing_the_next_scenes_transition_outdates_this_one(self):
        self.service.generate(self.project())
        story = copy.deepcopy(VALID_STORY)
        story["scenes"][0]["transition"] = "slide"  # scene-002 transitions in from it
        projects_repo.save_storyboard(self.conn, self.project_id, story)
        self.assertEqual(self.statuses(), ["stale", "stale"])

    def test_a_deleted_frame_file_is_pending_again(self):
        self.service.generate(self.project())
        (self.frames / self.project_id / "scenes" / "scene-001.svg").unlink()
        self.assertEqual(self.statuses(), ["pending", "ready"])

    # ---- choices -------------------------------------------------------------------------

    def test_choices_change_the_scene_and_outdate_its_frame(self):
        self.service.generate(self.project())
        self.service.set_overrides(self.project(), "scene-001", {"background": "sea", "props": ["rock"]})
        state = self.service.state(self.project())
        first = state["scenes"][0]
        self.assertEqual((first["status"], first["background"]["id"], first["background"]["source"]), ("stale", "sea", "override"))
        self.assertEqual([p["id"] for p in first["props"]], ["rock"])
        self.assertEqual(state["scenes"][1]["status"], "ready")

    def test_empty_choices_return_to_automatic(self):
        self.service.set_overrides(self.project(), "scene-001", {"background": "sea"})
        self.service.set_overrides(self.project(), "scene-001", {})
        self.assertEqual(self.service.state(self.project())["scenes"][0]["background"]["source"], "auto")

    def test_invalid_choices_are_rejected_and_not_saved(self):
        with self.assertRaises(VisualInputError):
            self.service.set_overrides(self.project(), "scene-001", {"background": "moon"})
        with self.assertRaises(SceneNotFoundError):
            self.service.set_overrides(self.project(), "scene-009", {})
        self.assertEqual(visuals_repo.get_rows(self.conn, self.project_id), {})

    def test_composition_is_the_data_phase_5_reads(self):
        data = self.service.composition(self.project(), "scene-001")
        self.assertEqual(data["composition"]["scene_id"], "scene-001")
        self.assertEqual(data["motion"]["camera"]["move"], "zoom_in")
        self.assertEqual(data["version"], self.service.state(self.project())["scenes"][0]["version"])

    # ---- failures --------------------------------------------------------------------------

    def test_a_failed_png_marks_the_scene_failed_and_keeps_going(self):
        service = self.make(BrokenRasterizer())
        result = service.generate(self.project())
        self.assertEqual((result["generated"], len(result["failures"])), (0, 2))
        self.assertEqual(self.statuses(service), ["failed", "failed"])
        self.assertIn("boom", service.state(self.project())["scenes"][0]["error"])

    def test_a_failed_scene_is_retried_on_the_next_generate(self):
        self.make(BrokenRasterizer()).generate(self.project())
        self.assertEqual(self.service.generate(self.project())["generated"], 2)
        self.assertEqual(self.statuses(), ["ready", "ready"])

    def test_without_png_support_the_svg_is_still_made(self):
        service = self.make(NoPngRasterizer())
        self.assertEqual(service.generate(self.project())["generated"], 2)
        state = service.state(self.project())
        self.assertFalse(state["png_available"])
        self.assertFalse(state["scenes"][0]["has_png"])
        self.assertIsNone(service.stored_frame(self.project(), "scene-001", "png"))
        self.assertTrue(state["ready"])

    def test_live_frame_is_never_stale(self):
        story = copy.deepcopy(VALID_STORY)
        story["scenes"][0]["time_of_day"] = "night"
        projects_repo.save_storyboard(self.conn, self.project_id, story)
        svg = self.service.frame_svg(self.project(), "scene-001")
        self.assertTrue(svg.startswith("<svg"))
        self.assertIn("#0b1230", svg)  # the night sky, without generating first
        animated = self.service.frame_svg(self.project(), "scene-001", animated=True)
        self.assertIn("@keyframes cam", animated)

    # ---- uploaded images ---------------------------------------------------------------------

    def test_upload_use_and_remove_an_image(self):
        asset = self.service.add_asset(self.project_id, "background", "river.png", PNG_1PX)
        self.assertEqual((asset["kind"], asset["mime"], asset["bytes"]), ("background", "image/png", len(PNG_1PX)))
        path, mime = self.service.asset_file(self.project_id, asset["id"])
        self.assertEqual((path.read_bytes(), mime), (PNG_1PX, "image/png"))

        self.service.set_overrides(self.project(), "scene-001", {"background": f"custom:{asset['id']}"})
        scene = self.service.state(self.project())["scenes"][0]
        self.assertEqual((scene["background"]["id"], scene["background"]["label"]), ("custom", "Uploaded image"))
        self.assertIn("data:image/png;base64,", self.service.frame_svg(self.project(), "scene-001"))
        self.service.generate(self.project())
        self.assertEqual(self.statuses(), ["ready", "ready"])

        self.service.delete_asset(self.project_id, asset["id"])
        self.assertFalse(path.exists())
        scene = self.service.state(self.project())["scenes"][0]
        self.assertEqual(scene["background"]["source"], "auto")  # falls back
        self.assertEqual(len(scene["warnings"]), 1)
        self.assertEqual(scene["status"], "stale")

    def test_replacing_the_uploaded_image_outdates_the_frame(self):
        first = self.service.add_asset(self.project_id, "background", "a.png", PNG_1PX)
        self.service.set_overrides(self.project(), "scene-001", {"background": f"custom:{first['id']}"})
        self.service.generate(self.project())
        # Same id cannot be reused, but changing the file behind an id must be noticed.
        self.conn.execute("UPDATE visual_assets SET sha256 = 'changed' WHERE id = ?", (first["id"],))
        self.conn.commit()
        self.assertEqual(self.statuses()[0], "stale")

    def test_bad_uploads_are_refused(self):
        add = lambda kind, data: self.service.add_asset(self.project_id, kind, "x", data)
        with self.assertRaises(AssetError):
            add("background", b"")
        with self.assertRaises(AssetError):
            add("background", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>")
        with self.assertRaises(AssetError):
            add("banner", PNG_1PX)
        with self.assertRaises(AssetError):
            add("background", PNG_1PX + b"\0" * MAX_ASSET_BYTES)
        self.assertEqual(visuals_repo.list_assets(self.conn, self.project_id), [])

    def test_unknown_asset(self):
        with self.assertRaises(AssetNotFoundError):
            self.service.asset_file(self.project_id, "nope")
        with self.assertRaises(AssetNotFoundError):
            self.service.delete_asset(self.project_id, "nope")

    def test_image_type_is_judged_by_content_not_by_name(self):
        self.assertEqual(sniff_image(PNG_1PX), "image/png")
        self.assertEqual(sniff_image(b"\xff\xd8\xff\xe0abc"), "image/jpeg")
        self.assertEqual(sniff_image(b"RIFF\x00\x00\x00\x00WEBPVP8 "), "image/webp")
        self.assertIsNone(sniff_image(b"GIF89a"))

    # ---- cleanup -----------------------------------------------------------------------------

    def test_deleting_a_project_removes_its_frames_and_rows(self):
        self.service.add_asset(self.project_id, "background", "a.png", PNG_1PX)
        self.service.generate(self.project())
        self.assertTrue((self.frames / self.project_id).exists())
        projects_repo.delete_project(self.conn, self.project_id)
        remove_project_frames(self.frames, self.project_id)
        self.assertFalse((self.frames / self.project_id).exists())
        self.assertEqual(visuals_repo.list_assets(self.conn, self.project_id), [])
        self.assertEqual(visuals_repo.get_rows(self.conn, self.project_id), {})


if __name__ == "__main__":
    unittest.main()
