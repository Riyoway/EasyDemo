"""Regression tests for project selection, capture snapshots and legacy edits."""

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from backgrounds import catalog, paint, preferred_scheme, register, resolve
from capture import capture, read, write
from compose import Stage
from motion import Pose
from topography import Topography, settings


class BackgroundTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        config = patch("backgrounds.CATALOG", self.base/"wallpapers.json")
        config.start()
        self.addCleanup(config.stop)
        self.light = Image.new("RGB", (200, 120), "#fffaf2")
        self.dark = Image.new("RGB", (200, 120), "#152538")
        self.gallery = self.base/"gallery"
        self.gallery.mkdir()
        Image.new("RGB", (200,120), "#565656").save(self.gallery/"slate.png")
        Image.new("RGB", (200,120), "#909090").save(self.gallery/"mist.png")
        register(self.gallery)

    def test_project_lock_overrides_later_choices_and_survives_fixed_override(self):
        first = resolve({"choice": "slate.png", "blur": 9}, self.base, self.light)
        self.assertEqual(first["image"], "slate.png")
        self.assertEqual(first["blur"], 9)
        self.assertEqual(resolve({"choice":"mist.png"}, self.base, self.dark), first)
        fixed = resolve({"mode":"fixed","image":"mist.png"}, self.base, self.dark)
        self.assertEqual(fixed["image"], "mist.png")
        self.assertEqual(resolve({}, self.base, self.dark), first)
        self.assertEqual(read(self.base/".easydemo/background.json"), first)

    def test_catalog_requires_refresh_for_additions_and_skips_removed_files(self):
        self.light.save(self.gallery/"new.jpg")
        (self.gallery/"slate.png").unlink()
        self.assertEqual(list(catalog()), ["mist.png"])
        register(self.gallery)
        self.assertEqual(set(catalog()), {"mist.png","new.jpg"})

    def test_topography_animates_on_static_source_and_loops(self):
        with patch("backgrounds.CATALOG", self.base/"absent.json"):
            recipe = resolve({}, self.base, self.light)
        self.assertEqual(recipe["mode"], "topography")
        stage = Stage(self.light.size, (320,180), {"background":recipe, "padding":.12})
        stage.place(self.light)
        camera = SimpleNamespace(at=lambda t: Pose())
        first = stage.expose(camera, 0, 60)
        later = stage.expose(camera, 3.5, 60)
        self.assertNotEqual(first.tobytes(), later.tobytes())
        self.assertEqual(later.getpixel((100,70)), self.light.getpixel((0,0)))
        loop = stage.expose(camera, recipe["period"] / recipe["speed"], 60)
        self.assertEqual(first.tobytes(), loop.tobytes())

    def test_camera_does_not_zoom_the_contours(self):
        stage = Stage(self.light.size, (320,180), {
            "background": settings({}), "padding": .12, "shadow": 0,
        })
        stage.place(self.light)
        still = SimpleNamespace(at=lambda t: Pose())
        zoom = SimpleNamespace(at=lambda t: Pose(1.1))
        a, b = [stage.expose(camera, 2, 60) for camera in (still, zoom)]
        margin = (0, 0, 320, 12)
        self.assertEqual(a.crop(margin).tobytes(), b.crop(margin).tobytes())
        self.assertNotEqual(a.tobytes(), b.tobytes())

    def test_unlocked_local_matching_and_independent_projects(self):
        opts = {"mode":"auto","lockPerProject":False}
        light = resolve(opts, self.base, self.light)
        dark = resolve(opts, self.base, self.dark)
        self.assertFalse((self.base/".easydemo").exists())
        self.assertEqual(light["image"], "mist.png")
        self.assertEqual(dark["image"], "slate.png")
        self.assertNotEqual(light["brightness"], dark["brightness"])
        self.assertEqual(resolve({}, self.base, self.light), light)
        self.assertEqual(resolve({}, self.base/"other", self.dark), dark)
        self.assertEqual(resolve(opts, self.base, self.dark), dark)

    def test_theme_follows_toolbars_even_with_bright_artwork(self):
        app = self.dark.copy()
        app.paste("white", (16,14,184,106))
        self.assertEqual(resolve({}, self.base, app)["image"], "slate.png")
        topo = {"mode":"topography"}
        self.assertEqual(resolve(topo, self.base, app)["theme"], "dark")
        self.assertEqual(resolve(topo, self.base, self.light)["theme"], "light")
        self.assertEqual(resolve(dict(topo, theme="dark"), self.base, self.light)["theme"], "dark")

    def test_web_preference_uses_the_final_background(self):
        self.assertIsNone(preferred_scheme({"mode":"auto"},self.base))
        self.assertEqual(preferred_scheme({"mode":"topography","theme":"dark"},self.base),"dark")
        self.assertEqual(preferred_scheme(["#ddd","#fff","#ccc"],self.base),"light")
        resolve({"choice":"mist.png","brightness":.4},self.base,self.light)
        self.assertEqual(preferred_scheme({"mode":"auto"},self.base),"dark")
        self.assertEqual(preferred_scheme({"mode":"fixed","image":"mist.png"},self.base),"light")

    def test_legacy_topography_options_resolve_to_drift(self):
        old = dict(mode="topography", interactive=True, peak=2, intro=1.8)
        recipe = resolve(old, self.base, self.dark)
        self.assertEqual(recipe, settings({}))
        self.assertEqual(recipe["speed"], .4)
        terrain = Topography((180,100), recipe)
        self.assertNotEqual(terrain.frame(0).tobytes(), terrain.base.tobytes())

    def test_reduced_motion_and_color_settings(self):
        recipe = settings(dict(theme="light", lineColor="#87a3dd", reducedMotion=True))
        self.assertEqual(recipe["colors"][2], "#87a3dd")
        terrain = Topography((180,100), recipe)
        self.assertEqual(terrain.frame(0).tobytes(), terrain.frame(1).tobytes())
        self.assertEqual(settings(recipe),recipe)

    def test_capture_snapshots_local_wallpaper(self):
        photo = self.base/"studio.png"
        self.light.save(photo)
        plan = self.base/"plan.json"
        write(plan, dict(kind="web",steps=[],background=dict(
            mode="fixed",image=photo.name,blur=0,brightness=1)))
        take = self.base/"take"
        def record(recorder, spec):
            self.dark.save(take/"frames/0.png")
            recorder.frames = [[0, "frames/0.png"]]
            return dict(size=self.dark.size,duration=1,frames=recorder.frames,samples=1)
        with patch("capture.Web"), patch("capture.Recorder.run",record):
            edit = capture(plan,take)
        photo.unlink()
        recipe = read(edit)["style"]["background"]
        self.assertEqual(recipe["image"],"wallpaper.png")
        self.assertEqual(paint((80,120),recipe,take).getpixel((0,0)),(255,250,242))

    def test_fixed_recipe_does_not_reanalyze_and_colors_still_work(self):
        saved = resolve({}, self.base, self.light)
        with patch("backgrounds.analyze", side_effect=AssertionError("analyzed again")):
            stage = Stage(self.dark.size,(320,180),dict(background=saved),self.base/"take")
            stage.place(self.dark)
            self.assertEqual(stage.background,saved)
        for bg in ("#abcabc",["#123","#456","#789"]):
            stage = Stage(self.light.size,(320,180),dict(background=bg))
            stage.place(self.light)
            self.assertEqual(stage.background,bg)

    def test_invalid_background_fails_before_recording(self):
        for options in ({"mode":"fixed","image":"absent.jpg"},{"choice":"missing"},
                        {"blur":-1},{"brightness":9},{"lockPerProject":"false"}):
            plan = self.base/"bad.json"
            write(plan,dict(kind="web",steps=[],background=options))
            with patch("capture.Web") as browser, self.assertRaises(ValueError):
                capture(plan,self.base/"invalid")
            browser.assert_not_called()
