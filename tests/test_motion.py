"""Deterministic camera, cursor and composition checks. No screen access."""

import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from PIL import Image
from compose import Stage, draw_pointer
from motion import Camera, Pointer, Pose, arc, ease, spring, validate_events


def click(t, x, y, **extra):
    return dict(t=t, kind="click", x=x, y=y, **extra)


def camera(events, cfg=None, shots=None):
    return Camera(events, shots, cfg or {}, 14, lambda x, y: (x, y))


class MotionTests(unittest.TestCase):
    def test_curve_endpoints_and_rest(self):
        self.assertEqual(ease(0), 0)
        self.assertEqual(ease(1), 1)
        self.assertLess(ease(.001), 1e-7)
        self.assertAlmostEqual(ease(.25) + ease(.75), 1)
        self.assertEqual(arc((0, 0), (1, 1), 1), (1, 1))

    def test_lead_hold_and_exit(self):
        cam = camera([click(2, .81, .24)])
        self.assertEqual(cam.at(0), Pose())
        self.assertGreater(cam.at(1.72).zoom, 1.25)
        self.assertEqual(cam.at(2).zoom, 1.78)
        self.assertEqual(cam.at(2), cam.at(2.65))
        self.assertEqual(cam.at(4), Pose())
        track = [cam.at(i/60) for i in range(301)]
        self.assertLess(max(abs(a.zoom-b.zoom) for a, b in zip(track, track[1:])), .04)
        self.assertEqual(track[::2], [cam.at(i/30) for i in range(151)])

    def test_near_actions_and_typing_do_not_pump(self):
        cam = camera([click(1.5, .51, .49, until=6), click(7, .54, .55)])
        self.assertEqual(1, len(cam.segments))
        self.assertEqual(1, len({cam.at(t/30) for t in range(45, 215)}))

    def test_pan_and_separate_beats(self):
        cam = camera([click(1, .15, .4), click(2.5, .9, .4), click(8, .44, .3)])
        self.assertEqual(len(cam.segments), 2)
        self.assertLess(cam.at(1).left, cam.at(2).left)
        self.assertLess(cam.at(2).left, cam.at(2.5).left)
        self.assertEqual(cam.at(2).zoom, cam.at(2.5).zoom)
        self.assertEqual(cam.at(6), Pose())

    def test_spring_no_overshoot_or_history(self):
        samples = [spring(i/600) for i in range(601)]
        self.assertEqual(samples, sorted(samples))
        self.assertEqual((samples[0], samples[-1]), (0,1))
        cam = camera([click(2, .28, .5)], {"curve":"spring"})
        self.assertEqual(cam.at(2).zoom, 1.78)
        self.assertEqual(cam.at(5), Pose())
        self.assertEqual(cam.at(2).zoom, 1.78)

    def test_hover_only_follows_deliberate_stops(self):
        data = [click(1, .12, .3), dict(t=2, kind="move", x=.88, y=.8), click(3.3, .12, .3)]
        self.assertGreater(camera(data).at(2).left, .5)
        self.assertEqual(camera(data, {"follow":False}).at(2).left, 0)

    def test_frame_includes_hotspot_and_result(self):
        cam = camera([click(1, .88, .35, zoom=2, frame=[.54,.47])])
        for pt in ((.88, .35), (.54, .47)):
            for v in cam.at(1).project(*pt):
                self.assertTrue(0 <= v <= 1)

    def test_camera_arrives_before_click_pause(self):
        events = [click(1.1, .55, .52, frame=[.51,.46], zoom=1.79),
                  dict(kind="move", t=3.1, departure=2.4, x=.897, y=.53),
                  click(3.32, .897, .53, frame=[.583,.51], zoom=1.44)]
        ptr = Pointer(events)
        cam = camera(events)
        for i in range(132, 200):
            t = i/60
            x, y = cam.at(t).project(*ptr.at(t)[:2])
            self.assertTrue(.02 < x < .98 and .02 < y < .98)
        self.assertEqual(cam.at(3.1), cam.at(3.32))

    def test_rapid_cross_window_clicks_get_one_wider_view(self):
        cam = camera([click(1, .04, .12), click(1.12, .96, .88)])
        self.assertEqual(cam.at(1), cam.at(1.12))
        self.assertLess(cam.at(1).zoom, 1.1)

    def test_camera_bounds_and_hotspots(self):
        rng = random.Random(17)
        for _ in range(16):
            events = [click(i*.64, rng.random(), rng.random(), zoom=1+3*rng.random())
                      for i in range(1, 20)]
            cam = camera(events)
            for e in events:
                for v in cam.at(e["t"]).project(e["x"], e["y"]):
                    self.assertTrue(-1e-8 <= v <= 1+1e-8)
            for i in range(14*60):
                p = cam.at(i/60)
                for margin in [p.left, p.top]:
                    self.assertTrue(-1e-8 <= margin <= p.zoom-1+1e-8)

    def test_pointer_pinned_on_click(self):
        ptr = Pointer([dict(t=0, kind="move", x=.12, y=.21), click(1.5, .64, .85),
                       dict(t=2, kind="move", x=.34, y=.56), dict(t=4, kind="hide")])
        self.assertEqual(ptr.at(1.5)[:2], (.64, .85))
        self.assertLess(ptr.at(1.5)[3], 1)
        self.assertIsNone(ptr.at(4.1))
        self.assertIsNone(ptr.at(-.01))

    def test_scripted_path_has_no_capture_frame_steps(self):
        ptr = Pointer([dict(t=0, kind="move", x=.1, y=.5),
                       dict(t=2, departure=1, kind="move", x=.9, y=.5)])
        self.assertAlmostEqual(ptr.raw(1.5)[0], .5)
        pos = [ptr.at(1+i/120)[0] for i in range(121)]
        self.assertTrue(all(0 < b-a < .014 for a, b in zip(pos, pos[1:])))

    def test_manual_overrides_and_errors(self):
        self.assertEqual(camera([click(1, .5, .5)], shots=[]).at(1), Pose())
        s = dict(start=.5, end=4., x=.17, y=.63, zoom=2.)
        self.assertEqual(camera([], shots=[s]).at(2).zoom, 2.)
        with self.assertRaises(ValueError):
            camera([], shots=[s, s])
        for events in [[click(1, 2, .3)], [click(2, .2, .3), click(1, .3, .2)],
                       [click(0, .5, math.nan)], [click(2, .5, .2, until=1)]]:
            with self.assertRaises(ValueError):
                validate_events(events, 4.)

    def test_redaction_and_clean_static_cache(self):
        stage = Stage((320, 180), (320, 180), {"padding":0, "masks":[[.4,.4,.6,.6]]})
        stage.place(Image.new("RGB", (320,180), "white"))
        cam = camera([])
        im = stage.expose(cam, 1, 60)
        self.assertEqual(im.getpixel((160,90)), (37,40,51))
        draw_pointer(im, stage, cam, Pointer([click(1,.2,.5)]), 1, {})
        clean = stage.expose(cam, 1.01, 60)
        self.assertNotEqual(im.tobytes(), clean.tobytes())
        self.assertEqual(clean.getpixel((64,90)), (255,255,255))

    def test_aspect_ratio_and_corner_projection(self):
        stage = Stage((360, 640), (640, 360), {"padding":0})
        self.assertAlmostEqual(stage.project(.5,.5)[0], .5, places=3)
        self.assertAlmostEqual(stage.project(.5,.5)[1], .5, places=3)
        self.assertAlmostEqual(stage.project(0, 0)[1], 0)
        self.assertGreater(stage.project(0,0)[0], .25)
