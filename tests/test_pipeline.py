"""Small real codec and recorder integration checks. No user windows are opened."""

import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from PIL import Image, ImageDraw
from capture import Recorder, check_image, read, write
from motion import validate_events
from render import render


class SampleWindow:
    def __init__(self):
        self.n = 0

    def observe(self):
        return {"kind":"hide"} if self.n == 0 else {"kind":"move", "x":.27, "y":.7}

    def grab(self):
        self.n += 1
        im = Image.new("RGB", (240, 136), "#fcfcfd")
        ImageDraw.Draw(im).rectangle((50, 52, 180, 93), fill="#094544" if self.n == 1 else "#5260be")
        return im


class Pipeline(unittest.TestCase):
    def test_black_capture_stops(self):
        with self.assertRaisesRegex(ValueError, "Blank frame"):
            check_image(Image.new("RGB", (150, 90)))

    def test_observation_starts_on_video_time(self):
        with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(1) as pool:
            folder = Path(tmp)
            (folder / "frames").mkdir()
            rec = Recorder(SampleWindow(), folder, 30, pool, True)
            rec.sample(True)
            rec.sample()
            rec.sample()
            self.assertEqual(rec.events[0], {"t":0., "kind":"hide"})
            self.assertEqual(rec.events[1]["x"], .27)
            self.assertEqual(len(rec.frames), 2)
            self.assertEqual(len(rec.events), 2)
            validate_events(rec.events, rec.clock())
            for job in rec.pending:
                job.result()

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg")
    def test_encode_trim_audio_and_cursor_defaults(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            p = Path(tmp)
            window = SampleWindow()
            for i in range(2):
                window.grab().save(p/f"{i}.png")
            write(p/"frames.json", dict(size=[240,136], frames=[[0,"0.png"],[.63,"1.png"]], duration=2))
            edit = p/"edit.json"
            source = p/"take.mp4"
            write(edit, dict(source="frames.json",size=[320,180],fps=30,
                events=[dict(kind="move", x=.13, y=.45, t=0),
                        dict(kind="click", x=.76, y=.7, t=.6)]))
            info = render(edit,source)
            self.assertEqual(info["frames"], 60)
            self.assertEqual(info["offscreen"], [])
            self.assertTrue(info["cursor"])
            self.assertTrue((p/"take.review.jpg").is_file())
            # A silent audio track tests stream mapping without any user media.
            av = p/"av.mp4"
            subprocess.run(["ffmpeg", "-loglevel","error","-i",str(source),"-f","lavfi","-i",
                            "anullsrc=r=48000:cl=stereo","-c:v","copy","-c:a","aac",
                            "-t","2",str(av)], check=True)
            write(edit,dict(source="av.mp4",trim=[.5,1.5],fps=60,size=[320,180],
                 shots=[dict(start=.1,end=.9,x=.6,y=.7)]))
            new = render(edit, p/"trimmed.mp4")
            self.assertTrue(new["audio"])
            self.assertEqual(new["frames"],60)
            self.assertEqual(new["shots"],1)
            self.assertFalse(new["cursor"])
            self.assertEqual(read(p/"trimmed.report.json")["fps"],"60/1")
            with self.assertRaises(ValueError):
                render(edit,av)
