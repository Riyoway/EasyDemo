"""Render an editable take or a local video. FFmpeg codecs are used via pipes."""

import math
import json
import os
import subprocess as sp
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from capture import read, write
import backgrounds
from compose import Stage, draw_pointer, sheet
from motion import Camera, Pointer, number, validate_events

FF = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-filter_threads", "1"]


def probe(path):
    result = sp.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json",
                     str(path.resolve())], check=True, capture_output=True)
    meta = json.loads(result.stdout)
    video = next(s for s in meta["streams"] if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic"))
    size = video["width"], video["height"]
    for side in video.get("side_data_list", []):
        if (side.get("rotation", 0)//90) % 2:
            size = size[::-1]
    audio = any(s["codec_type"] == "audio" for s in meta["streams"])
    return dict(size=size, duration=float(video.get("duration") or meta["format"]["duration"]),
                fps=video.get("avg_frame_rate"), audio=audio, codec=video["codec_name"],
                pix_fmt=video.get("pix_fmt"), count=int(video.get("nb_frames", 0)))


class Frames:
    def __init__(self, manifest, folder):
        self.folder = folder
        self.list = manifest["frames"]
        self.index = -1
        self.image = None
        if not self.list or self.list[0][0] != 0:
            raise ValueError("Expected a capture beginning at t=0")

    def get(self, t):
        last = self.index
        while self.index+1 < len(self.list) and self.list[self.index+1][0] <= t:
            self.index += 1
        if last != self.index:
            path = self.folder / self.list[self.index][1]
            with Image.open(path) as im:
                self.image = im.convert("RGB")
        return self.image


class Video:
    def __init__(self, path, size, start, length, fps, stack):
        self.size = size
        self.last = None
        cmd = FF + ["-threads", "1", "-ss", str(start), "-i", str(path), "-map", "0:V:0",
                    "-t", str(length), "-vf", f"fps={fps}:round=up", "-pix_fmt", "rgb24",
                    "-f", "rawvideo", "-threads", "1", "pipe:1"]
        self.proc = sp.Popen(cmd, stdout=sp.PIPE)
        stack.callback(self.close)

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
        self.proc.stdout.close()
        self.proc.wait()

    def get(self, t):
        n = self.size[0]*self.size[1]*3
        data = self.proc.stdout.read(n)
        if not data and self.last and self.proc.wait() == 0:
            if t-self.last[0] < .15:
                return self.last[1]
        if len(data) != n:
            raise ValueError(f"Input video ended early at {t:.3f}s. Check its duration and trim.")
        im = Image.frombytes("RGB", self.size, data)
        self.last = t, im
        return im


@contextmanager
def encoder(path, size, fps, audio, start, length):
    cmd = FF + ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}",
                "-framerate", str(fps), "-i", "pipe:0"]
    if audio:
        cmd += ["-ss", str(start), "-i", str(audio), "-map", "0:v", "-map", "1:a:0",
                "-c:a", "aac", "-b:a", "192k", "-t", str(length)]
    cmd += ["-map_metadata", "-1", "-c:v", "libx264", "-crf", "16", "-preset", "veryfast",
            "-threads", "1", "-vf", "scale=out_color_matrix=bt709,format=yuv420p",
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-movflags", "+faststart", str(path)]
    proc = sp.Popen(cmd, stdin=sp.PIPE)
    try:
        yield proc.stdin
        proc.stdin.close()
        if proc.wait():
            raise ValueError(f"Encoding failed with exit code {proc.returncode}")
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait()
        if not proc.stdin.closed:
            proc.stdin.close()


def render(edit, output, size=None, fps=None):
    cfg = read(edit)
    source = (edit.parent / cfg["source"]).resolve(strict=True)
    output = output.resolve()
    if output.suffix.lower() != ".mp4" or output == source:
        raise ValueError("Set a distinct .mp4 output")
    take = source.suffix.lower() == ".json"
    info = read(source) if take else probe(source)
    if not size:
        size = cfg.get("size", [1920, 1080])
    w, h = size
    if any(type(x) != int or x % 2 or x < 96 or x > 8192 for x in size):
        raise ValueError("Output dimensions must be even integers, 96 to 8192")
    fps = fps or cfg.get("fps", 60)
    if type(fps) != int or not 12 <= fps <= 120:
        raise ValueError("fps must be an integer, 12 to 120")
    start, end = cfg.get("trim", [0, info["duration"]])
    number(start, 0, info["duration"], "trim start")
    number(end, start + .1, info["duration"] + .001, "trim end")
    count = round((end - start)*fps)
    length = count/fps
    events = cfg.get("events", [])
    validate_events(events, info["duration"])
    opt = cfg.get("cursor", {})
    number(opt.get("size", .036), .009, .15, "cursor.size")
    number(opt.get("tilt", 5), 0, 25, "cursor.tilt")
    number(opt.get("blur", .26), 0, 1, "cursor.blur")
    pointer = Pointer(events, opt.get("smooth", .042), opt.get("idle", 1.65))
    draw = opt.get("show", take)
    style = cfg.get("style", {}).copy()
    if "background" in cfg:
        style["background"] = cfg["background"]
    elif not take:
        style.setdefault("background", {"mode": "auto"})
    stage = Stage(info["size"], (w, h), style, edit.parent)
    rel = []
    for original in events:
        if original.get("until", original["t"]) < start or original["t"] >= end:
            continue
        e = dict(original, t=max(0., original["t"]-start))
        if original["t"] < start:
            # A trim in the middle of typing keeps the framing without a new click.
            e["kind"] = "focus"
        if "until" in e:
            e["until"] = min(end, e["until"]) - start
        if "departure" in e:
            e["departure"] = max(0., e["departure"]-start)
        rel.append(e)
    camera = Camera(rel, cfg.get("shots"), cfg.get("camera", {}), end-start, stage.project)
    audio = source if not take and info["audio"] and not cfg.get("mute", False) else None
    marks = [e for e in rel if e["kind"] in ("click", "focus")]
    check_frames = {0, count-1, count//2}
    for a, b, enter, leave, path in camera.segments[:3]:
        check_frames.update(round(t*fps) for t in (a+enter*.5, a+enter, b-leave))
    check_frames.update(round((e["t"]+.15)*fps) for e in marks[:6])
    check_frames.update(round(e["until"]*fps) for e in marks[:6] if "until" in e)
    if take:
        check_frames.update(round((c["t"]-start)*fps) for c in info.get("checks", [])[:6]
                            if start <= c["t"] < end)
    review, stats, missed = [], [], []
    outside = []
    for e in marks:
        p = camera.at(e["t"])
        x, y = p.project(*stage.project(e["x"], e["y"]))
        stats.append(dict(t=round(e["t"], 4), zoom=round(p.zoom, 4), screen=[round(x, 4), round(y, 4)]))
        if not (0 <= x <= 1 and 0 <= y <= 1):
            missed.append(e["t"])
    output.parent.mkdir(exist_ok=True, parents=True)
    report = output.with_suffix(".report.json")
    review_file = output.with_suffix(".review.jpg")
    if edit.resolve() == report or source == report:
        raise ValueError("Choose a name distinct from the edit and source files")
    with TemporaryDirectory(dir=output.parent) as tmp:
        target = Path(tmp)/"output.mp4"
        with ExitStack() as stack:
            stream = Frames(info, source.parent) if take else Video(source, info["size"], start, length, fps, stack)
            sink = stack.enter_context(encoder(target, size, fps, audio, start, length))
            for i in range(count):
                t = i/fps
                stage.place(stream.get(t + start), t, pointer, start)
                im = stage.expose(camera, t, fps)
                if draw:
                    # Cursor uses source time, camera uses trimmed time.
                    if draw_pointer(im, stage, camera, pointer, t, opt, start, fps) is False:
                        outside.append(round(t, 4))
                if i in check_frames:
                    thumb = im.copy()
                    thumb.thumbnail((500, 380))
                    review.append((t, thumb))
                sink.write(im.tobytes())
        result = probe(target)
        if (result["codec"] != "h264" or result["pix_fmt"] != "yuv420p" or result["size"] != (w, h)
                or result["count"] != count or result["audio"] != bool(audio)):
            raise ValueError(f"Output verification failed: {result}")
        result.update(marks=stats, offscreen=missed, shots=len(camera.segments),
                      cursor=bool(draw and any(e["kind"] != "hide" for e in pointer.dots)),
                      cursorOffscreenFrames=len(outside), firstCursorExit=outside[0] if outside else None,
                      frames=count)
        if isinstance(stage.background, dict):
            result["background"] = stage.background.copy()
            if "image" in stage.background:
                result["background"]["image"] = Path(stage.background["image"]).name
        if take and "captureBackend" in info:
            result["captureBackend"] = info["captureBackend"]
            result["inputBackend"] = info["inputBackend"]
            result["verifiedChanges"] = [round(c["t"]-start, 4)
                                         for c in info.get("checks", []) if start <= c["t"] < end]
        sheet(review, (w, h), Path(tmp)/"review.jpg")
        write(Path(tmp)/"report.json", result)
        os.replace(target, output)
        os.replace(Path(tmp)/"review.jpg", review_file)
        os.replace(Path(tmp)/"report.json", report)
    print(f"{output} | {w}x{h} {fps}fps | {count} frames | {len(camera.segments)} shots")
    if missed:
        print(f"CHECK: off-screen interactions at {missed}. Adjust the framing.")
    if outside:
        print(f"CHECK: pointer out of view on {len(outside)} frames from {outside[0]}s.")
    return result
