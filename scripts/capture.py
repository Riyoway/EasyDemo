"""Take real, timestamped UI frames and a separate, editable interaction track."""

import io
import json
import math
import random
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

from controls import key_codes
import backgrounds
from motion import arc, clamp, ease, number, point


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def check_image(im):
    if max(ImageStat.Stat(im.resize((72, 40))).stddev) < .85:
        raise ValueError("Blank frame. Check the target and permissions. No desktop fallback was attempted.")


class Web:
    def __init__(self, spec, folder, stack):
        from playwright.sync_api import sync_playwright
        pw = stack.enter_context(sync_playwright())
        browser = pw.chromium.launch(headless=True)
        stack.callback(browser.close)
        self.size = width, height = spec.get("viewport", [1440, 810])
        page = self.page = browser.new_page(
            viewport=dict(width=width, height=height),
            device_scale_factor=number(spec.get("scale", 1.5), 1, 3, "scale"),
            accept_downloads=False)
        page.set_default_timeout(8000)
        if spec.get("colorScheme"):
            page.emulate_media(color_scheme=spec["colorScheme"])
        url = spec["url"]
        if not url.startswith(("https://", "http://", "file://")):
            url = (folder / url).resolve().as_uri()
        page.goto(url, wait_until="load", timeout=30000)
        if spec.get("ready"):
            self.expect(spec["ready"])
        page.evaluate("() => document.fonts.ready.then(() => true)")

    def expect(self, selector):
        self.page.locator(selector).wait_for(state="visible")

    def locate(self, selector):
        self.expect(selector)
        loc = self.page.locator(selector)
        b = loc.bounding_box()
        if not b:
            raise ValueError(f"No bounding box for {selector}")
        x, y = b["x"] + b["width"]/2, b["y"] + b["height"]/2
        if not (0 <= x < self.size[0] and 0 <= y < self.size[1]):
            raise ValueError(f"{selector} outside viewport. Scroll first.")
        if not loc.evaluate("(el, p) => el.contains(document.elementFromPoint(...p))", [x, y]):
            raise ValueError(f"{selector} covered by another element")
        return x/self.size[0], y/self.size[1]

    def grab(self):
        return self.page.screenshot(type="png", caret="hide")

    def move(self, xy):
        self.page.mouse.move(xy[0]*self.size[0], xy[1]*self.size[1])

    def button(self, down, button="left"):
        if down:
            self.page.mouse.down(button=button)
        else:
            self.page.mouse.up(button=button)

    def type_char(self, ch):
        self.page.keyboard.insert_text(ch)

    def key(self, key, wait, seconds):
        self.page.keyboard.press(key)

    def scroll(self, pixels):
        self.page.mouse.wheel(0, pixels)


class Recorder:
    def __init__(self, device, folder, fps, worker, observe):
        self.device, self.folder, self.worker = device, folder, worker
        self.observe = observe
        self.interval = 1 / number(fps, 1, 60, "captureFps")
        self.frames, self.events, self.pending = [], [], []
        self.previous = self.previous_event = None
        self.last_frame = None
        self.checks = []
        self.next = self.start = self.samples = 0
        self.xy = None
        self.rng = random.Random(37)

    def clock(self):
        return time.perf_counter() - self.start

    def event(self, kind, xy=None, **extra):
        entry = {"kind": kind}
        if xy is not None:
            entry.update(x=round(xy[0], 6), y=round(xy[1], 6))
        entry.update(extra)
        if entry != self.previous_event or kind not in ("move", "hide"):
            self.events.append(dict(t=round(self.clock(), 6) if self.start else 0., **entry))
            self.previous_event = entry

    def sample(self, first=False):
        if self.observe:
            e = self.device.observe()
            self.event(**e)
        t = 0. if first else self.clock()
        frame = self.device.grab()
        self.samples += 1
        if first:
            im = frame if isinstance(frame, Image.Image) else Image.open(io.BytesIO(frame))
            check_image(im)
            self.size = im.size
            self.start = time.perf_counter()
        self.next = t + self.interval
        if self.last_frame is frame:
            return
        self.last_frame = frame
        data = frame.tobytes() if isinstance(frame, Image.Image) else frame
        if data != self.previous:
            self.previous = data
            name = f"frames/{len(self.frames):06d}.png"
            if len(self.pending) >= 4:
                self.pending.pop(0).result()
            if isinstance(frame, Image.Image):
                job = self.worker.submit(frame.save, self.folder/name, compress_level=1)
            else:
                job = self.worker.submit((self.folder/name).write_bytes, data)
            self.pending.append(job)
            self.frames.append([round(t, 6), name])

    def patch(self, region):
        x1, y1, x2, y2 = region
        w, h = self.size
        box = (int(x1*w), int(y1*h), math.ceil(x2*w), math.ceil(y2*h))
        return self.last_frame.crop(box).resize((64, 48))

    def verify_change(self, region, before, timeout):
        deadline = self.clock() + timeout
        while True:
            self.sample()
            delta = ImageChops.difference(self.patch(region), before)
            rms = max(ImageStat.Stat(delta).rms)
            if rms >= 6:
                self.checks.append(dict(t=round(self.clock(), 4), region=region, rms=round(rms, 2)))
                return
            if self.clock() >= deadline:
                raise ValueError("Expected region did not change. Check the input backend and target. "
                                 "No action was replayed.")
            self.play(min(.045, max(0, deadline-self.clock())))

    def play(self, seconds, tick=None):
        duration = number(seconds, 0, 3600, "seconds")
        begin = self.clock()
        while True:
            now = self.clock()
            u = clamp((now-begin) / duration) if duration else 1.
            if tick:
                tick(u)
            if u >= 1:
                return
            if self.clock() >= self.next:
                self.sample()
            until = min(begin+duration, self.next, now + (.009 if tick else .05))
            if until > self.clock():
                time.sleep(max(0, until-self.clock()))

    def travel(self, dest, seconds=None, dragging=False):
        a = self.xy
        if seconds is None:
            d = math.hypot(dest[0]-a[0], .64*(dest[1]-a[1]))
            seconds = clamp(.23 + .67 * math.sqrt(d), .27, .94) if d > .002 else 0

        def tick(u):
            self.xy = arc(a, dest, u)
            self.device.move(self.xy)

        departure = round(self.clock(), 6)
        self.play(seconds, tick)
        # Replay the complete path independently of capture speed.
        self.event("move", dest, departure=departure)
        if dragging:
            self.event("drag", dest)

    def action(self, step):
        op = step["op"]
        region = step.get("expectChange")
        before = self.patch(region) if region else None
        if op in ("move", "click", "drag"):
            dest = self.device.locate(step["selector"]) if "selector" in step else point(step["at"])
            self.travel(dest, step.get("travel"))
            if op in ("click", "drag"):
                self.play(step.get("settle", .13))
                if "selector" in step and math.dist(self.device.locate(step["selector"]), self.xy) > .01:
                    raise ValueError("Target moved before button-down. Wait for the UI to settle.")
                if region:
                    self.sample()
                    before = self.patch(region)
                button = step.get("button", "left")
                self.device.button(True, button)
                try:
                    self.event("click", self.xy, button=button,
                               **{k: step[k] for k in ("zoom", "frame") if k in step})
                    self.play(step.get("hold", .082))
                    if op == "drag":
                        self.travel(point(step["to"]), step.get("seconds", .78), True)
                finally:
                    self.device.button(False, button)
                self.event("up", self.xy)
        elif op == "type":
            anchor = next((e for e in reversed(self.events) if e["kind"] in ("click", "focus")), None)
            if not anchor or self.clock()-anchor.get("until", anchor["t"]) > 2:
                self.event("focus", self.xy)
                anchor = self.events[-1]
            physical = step.get("textMode") == "scancode"
            text = self.device.driver.layout_text(step["text"]) if physical else step["text"]
            for ch in text:
                interval = step.get("interval", .081) * self.rng.uniform(.72, 1.3)
                if physical:
                    down = min(.035, interval*.45)
                    self.device.driver.press_codes(ch, self.play, down)
                    interval -= down
                else:
                    self.device.type_char(ch)
                self.play(interval)
            anchor["until"] = round(self.clock(), 6)
        elif op == "key":
            self.device.key(step["key"], self.play, step.get("hold", .075))
        elif op == "scroll":
            delta = int(step["dy"])
            sent = 0

            def wheel(u):
                nonlocal sent
                total = round(delta * ease(u))
                if getattr(self.device, "input_backend", None) and delta % 120 == 0:
                    total = round(total / 120) * 120
                if total != sent:
                    self.device.scroll(total-sent)
                    sent = total

            self.play(step.get("seconds", .64), wheel)
        elif op == "wait":
            self.play(step["seconds"])
        elif op == "focus":
            self.event("focus", point(step["at"]), zoom=step.get("zoom", 1.78))
        elif op == "expect":
            self.device.expect(step["selector"])
        else:
            raise ValueError(f"Unknown step {op}")
        self.play(step.get("after", .52 if op in ("click", "drag", "type", "key", "scroll") else 0))
        if region:
            self.verify_change(region, before, step.get("timeout", 1.5))

    def run(self, spec):
        self.sample(first=True)
        if self.observe:
            self.play(spec["observe"])
        else:
            self.xy = point(spec.get("start", [.43, .65]))
            self.device.move(self.xy)
            self.event("move", self.xy)
            self.events[0]["t"] = 0
            self.play(spec.get("intro", 1.0))
            for i, step in enumerate(spec["steps"], 1):
                try:
                    self.action(step)
                except Exception as exc:
                    raise ValueError(f"Step {i} ({step['op']}) failed: {exc}") from exc
            self.play(spec.get("outro", 2.25))
        duration = round(self.clock(), 6)
        for job in self.pending:
            job.result()
        if len(self.frames) == 1:
            print("Warning: one unique frame. Verify the app accepted input before delivery.", file=sys.stderr)
        result = dict(size=self.size, duration=duration, frames=self.frames, samples=self.samples)
        if hasattr(self.device, "backend"):
            result.update(captureBackend=self.device.backend, inputBackend=self.device.input_backend,
                          checks=self.checks)
        return result


def validate_plan(spec, foreground=False):
    win = spec["kind"] == "windows"
    if "colorScheme" in spec and (win or spec["colorScheme"] not in ("dark", "light")):
        raise ValueError("colorScheme requires a web plan with dark or light")
    if not win and spec["kind"] != "web":
        raise ValueError("kind must be windows or web")
    if not win and (foreground or "captureBackend" in spec):
        raise ValueError("--foreground and captureBackend apply only to Windows capture")
    if "captureBackend" in spec and spec["captureBackend"] not in ("auto", "wgc", "printwindow"):
        raise ValueError("Unknown captureBackend")
    if "inputBackend" in spec:
        raise ValueError("Use --foreground on the command line for system input")
    number(spec.get("captureFps", 40), 1, 60, "captureFps")
    observe = "observe" in spec
    if observe and (not win or "steps" in spec or foreground):
        raise ValueError("observe needs a Windows target without steps or --foreground")
    if observe:
        number(spec["observe"], .25, 3600, "observe duration")
    else:
        point(spec.get("start", [.43, .65]))
        for k in ("intro", "outro"):
            if k in spec:
                number(spec[k], 0, 3600, k)
        for s in spec["steps"]:
            required = {"move":(), "click":(), "drag":("to",), "type":("text",),
                        "key":("key",), "wait":("seconds",), "scroll":("dy",),
                        "focus":("at",), "expect":("selector",)}
            if s["op"] not in required:
                raise ValueError(f"Unknown step {s['op']}")
            for field in required[s["op"]]:
                if field not in s:
                    raise ValueError(f"{s['op']} requires {field}")
            if s["op"] in ("click", "move", "drag") and ("selector" in s) == ("at" in s):
                raise ValueError(f"{s['op']} needs exactly one selector or at")
            if win and ("selector" in s or s["op"] == "expect"):
                raise ValueError("Use normalized at coordinates on Windows")
            if win and s["op"] == "key":
                if len(key_codes(s["key"])) > 1 and not foreground:
                    raise ValueError("Windows modifier shortcuts need --foreground")
            if "textMode" in s and (not win or s["op"] != "type" or
                                     s["textMode"] not in ("unicode", "scancode")):
                raise ValueError("textMode applies to Windows type steps and must be unicode or scancode")
            if s.get("textMode") == "scancode" and not foreground:
                raise ValueError("Scan-code text needs --foreground")
            if s["op"] == "type" and not isinstance(s["text"], str):
                raise ValueError("type needs a string in text")
            if "button" in s and (s["op"] not in ("click", "drag") or
                                  s["button"] not in ("left", "right", "middle")):
                raise ValueError("button needs a click or drag with left, middle or right")
            if "hold" in s:
                if s["op"] not in ("click", "drag", "key") or (not win and s["op"] == "key"):
                    raise ValueError("hold applies to mouse buttons and Windows keys")
                number(s["hold"], 0, 30, "hold")
            if "expectChange" in s:
                if not win:
                    raise ValueError("Use expect with a selector for web captures")
                left, top, right, bottom = s["expectChange"]
                point((left, top))
                point((right, bottom))
                if not left < right or not top < bottom:
                    raise ValueError("expectChange needs [left, top, right, bottom]")
                number(s.get("timeout", 1.5), 0, 30, "timeout")
            for k in ("seconds", "settle", "travel", "interval", "after"):
                if k in s:
                    number(s[k], 0, 3600, k)
            for k in ("at", "to", "frame"):
                if k in s:
                    point(s[k])
            if "zoom" in s:
                number(s["zoom"], 1, 4, "zoom")


def capture(plan, folder, foreground=False, backend=None):
    spec = read(plan)
    if backend is not None:
        spec["captureBackend"] = backend
    validate_plan(spec, foreground)
    edit_config = spec.get("edit", {}).copy()
    style = edit_config.setdefault("style", {})
    options = edit_config.pop("background", style.get("background", {"mode":"auto"}))
    options = spec.get("background", options)
    backgrounds.validate(options, plan.parent)
    win, observe = spec["kind"] == "windows", "observe" in spec
    if folder.exists() and any(folder.iterdir()):
        raise ValueError(f"Use a new or empty take folder: {folder}")
    with ExitStack() as stack:
        if win:
            if sys.platform != "win32":
                raise ValueError("Windows capture requires Windows")
            from windows import Window
            device = stack.enter_context(closing(Window(spec, foreground=foreground)))
            print(f"Windows capture: {device.backend}, input: {device.input_backend}", flush=True)
        else:
            if "colorScheme" not in spec:
                spec["colorScheme"] = backgrounds.preferred_scheme(options, plan.parent)
            device = Web(spec, plan.parent, stack)
        (folder / "frames").mkdir(parents=True)
        worker = stack.enter_context(ThreadPoolExecutor(max_workers=2 if win else 1))
        rec = Recorder(device, folder, spec.get("captureFps", 40 if win else 24), worker, observe)
        try:
            manifest = rec.run(spec)
        except (ValueError, OSError, KeyboardInterrupt):
            if win and rec.frames:
                # Keep the last observed state for diagnosis, with no instruction
                # to run an uncertain interaction a second time.
                write(folder/"incomplete.json", dict(complete=False, size=rec.size,
                      captureBackend=device.backend, inputBackend=device.input_backend,
                      frames=rec.frames, events=rec.events, checks=rec.checks))
            raise
    write(folder / "frames.json", manifest)
    edit = folder / "edit.json"
    try:
        with Image.open(folder / manifest["frames"][0][1]) as frame:
            background = backgrounds.resolve(options, plan.parent, frame)
        if isinstance(background, dict) and background["mode"] == "fixed":
            source = backgrounds.image_path(background["image"], plan.parent)
            snapshot = folder / ("wallpaper" + source.suffix)
            shutil.copyfile(source, snapshot)
            background["image"] = snapshot.name
        style["background"] = background
    finally:
        # Preserve the interaction track even if a wallpaper becomes unavailable.
        write(edit, {**edit_config, "source": "frames.json", "events": rec.events})
    print(f"{edit} | {manifest['duration']:.2f}s | {len(rec.frames)} distinct frames / {rec.samples} samples")
    if win and not observe and len(rec.frames) == 1 and any(
            s["op"] in ("click","drag","type","key","scroll") for s in spec["steps"]):
        raise ValueError("No visible Windows response. Kept the take for inspection. "
                         "Verify the target before retrying with a different capture or input backend.")
    return edit
