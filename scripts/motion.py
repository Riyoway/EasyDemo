"""Time-based choreography in normalized source and output coordinates."""

from bisect import bisect_right
from dataclasses import dataclass
from math import exp, hypot, isfinite, pi, sin


def number(value, low, high, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or not low <= value <= high:
        raise ValueError(f"{label} must be between {low} and {high}, got {value!r}")
    return float(value)


def clamp(x, lo=0.0, hi=1.0):
    return min(hi, max(lo, x))


def ease(x):
    # Minimum jerk. Position, speed and acceleration meet a still frame at both ends.
    x = clamp(x)
    return x ** 3 * (10 + x * (6 * x - 15))


def spring(x):
    """Critically damped step. Warp time so acceleration also vanishes at rest."""
    if x <= 0 or x >= 1:
        return clamp(x)
    u = 6 * x**1.5 / (1 - x**4)
    return 1 - (1 + u) * exp(-u)


def mix(a, b, f):
    return a + (b - a) * f


def point(pair):
    x, y = pair
    return number(x, 0, 1, "x"), number(y, 0, 1, "y")


def arc(a, b, f):
    """A small sideways deviation with a soft landing, shared by input and drawing."""
    u = ease(f)
    dx, dy = b[0] - a[0], b[1] - a[1]
    bend = .22 * u * (1 - u)
    return clamp(a[0] + dx * u - dy * bend), clamp(a[1] + dy * u + dx * bend)


def validate_events(events, duration):
    last = 0.
    for e in events:
        last = number(e["t"], last, duration + .001, "ordered event time")
        if e["kind"] not in ("move", "click", "up", "hide", "focus", "drag"):
            raise ValueError(f"Unknown event kind {e['kind']}")
        if e["kind"] != "hide":
            point((e["x"], e["y"]))
        if "zoom" in e:
            number(e["zoom"], 1, 4, "event zoom")
        if "frame" in e:
            point(e["frame"])
        if "departure" in e:
            number(e["departure"], 0, last, "departure")
        if "until" in e:
            number(e["until"], last, duration+.001, "until")


class Pointer:
    def __init__(self, events, smooth=.042, idle=1.65):
        self.dots = [e for e in events if e["kind"] != "focus"]
        self.times = [e["t"] for e in self.dots]
        self.clicks = [e["t"] for e in self.dots if e["kind"] == "click"]
        self.smooth = number(smooth, 0, .2, "cursor.smooth")
        self.idle = number(idle, 0, 120, "cursor.idle")

    def raw(self, t):
        i = bisect_right(self.times, t) - 1
        if i < 0 or self.dots[i]["kind"] == "hide":
            return None
        a = self.dots[i]
        x, y = a["x"], a["y"]
        opacity = 1.
        if i + 1 < len(self.dots):
            b = self.dots[i + 1]
            if b["kind"] != "hide":
                span = b["t"] - a["t"]
                # Sparse event logs represent destinations, not continuous movement.
                travel = (min(span, b["t"]-b["departure"]) if "departure" in b
                          else min(span, .19 + .58 * hypot(b["x"] - x, b["y"] - y)))
                f = clamp(1 - (b["t"] - t) / max(travel, 1e-6))
                if span > .15 or "departure" in b:
                    x, y = arc((x, y), (b["x"], b["y"]), f)
                else:
                    x, y = mix(x, b["x"], f), mix(y, b["y"], f)
                if self.idle:
                    opacity = ease((b["t"] - travel - t) / .18)
        if self.idle:
            opacity = 1 - opacity * ease((t - a["t"] - self.idle) / .32)
        return x, y, opacity

    def at(self, t):
        raw = self.raw(t)
        if not raw or raw[2] == 0:
            return None
        x, y, alpha = raw
        i = bisect_right(self.clicks, t)
        age = t - self.clicks[i-1] if i else 1000
        until = self.clicks[i] - t if i < len(self.clicks) else 1000
        # Symmetric shutter has no tracking lag. Pin the hotspot at button-down.
        span = self.smooth * ease(min(age, until) / .08)
        if span:
            sx, sy, weight = 0., 0., 0.
            for k, w in enumerate((1, 4, 7, 10, 7, 4, 1)):
                s = self.raw(t + (k - 3) * span * .5)
                if s and hypot(s[0]-x, s[1]-y) < .16:
                    sx, sy, weight = sx + w*s[0], sy + w*s[1], weight + w
            x, y = sx / weight, sy / weight
        # Compress into the click, then return with a short damped rebound.
        scale = 1 - .16 * ease(1 - until / .075) if until < .075 else 1
        if age < .4:
            scale = 1 - .16 * exp(-age * 13) * sin(pi / 2 + age * 28)
        return x, y, alpha, scale, age


@dataclass(frozen=True)
class Pose:
    zoom: float = 1.
    left: float = 0.
    top: float = 0.

    def project(self, x, y):
        return x * self.zoom - self.left, y * self.zoom - self.top

    def toward(self, other, u):
        # Convex blends of valid transforms stay in bounds, even during a pan.
        return Pose(mix(self.zoom, other.zoom, u), mix(self.left, other.left, u),
                    mix(self.top, other.top, u))


class Camera:
    def __init__(self, events, shots, settings, duration, to_stage):
        self.stage = to_stage
        self.curve = {"smooth": ease, "spring": spring}[settings.get("curve", "smooth")]
        self.travel = {}
        zoom = number(settings.get("zoom", 1.78), 1, 4, "camera.zoom")
        lead = number(settings.get("in", .78), .15, 4, "camera.in")
        release = number(settings.get("out", .88), .15, 4, "camera.out")
        hold = number(settings.get("hold", .78), 0, 10, "camera.hold")
        dwell = number(settings.get("join", 2.95), 0, 12, "camera.join")
        self.segments = []
        if shots is not None:
            end = 0.
            for s in shots:
                start = number(s["start"], end, duration, "non-overlapping shot start")
                end = number(s["end"], start + .1, duration + .001, "shot end")
                x, y = point((s["x"], s["y"]))
                z = number(s.get("zoom", zoom), 1, 4, "shot zoom")
                a = number(s.get("in", lead), .05, 10, "shot in")
                b = number(s.get("out", release), .05, 10, "shot out")
                fit = min(1., (end - start) * .82 / (a+b))
                self.add(start, end, a*fit, b*fit, [(start, x, y, z)])
            return

        groups, active_until = [], -1.
        for i, e in enumerate(events):
            if e["kind"] not in ("click", "focus", "drag") or e.get("zoom") == 1:
                continue
            t = e["t"]
            if i and e["kind"] in ("click", "drag"):
                dest = events[i-1]
                if (dest["kind"] == "move" and "departure" in dest and t-dest["t"] < .55
                        and hypot(e["x"]-dest["x"], e["y"]-dest["y"]) < .015):
                    self.travel[t] = dest["departure"], dest["t"]
            if not groups or t - active_until > max(dwell, hold + lead + release + .08):
                groups.append([])
            until = e.get("until", t)
            active_until = max(active_until, until)
            z = e.get("zoom", zoom)
            x, y = e.get("frame", (e["x"], e["y"]))
            if "frame" in e:
                # Compose for a result beside the button without losing the hotspot.
                ax, ay = self.stage(e["x"], e["y"])
                bx, by = self.stage(x, y)
                z = min(z, max(1., .44 / max(abs(ax-bx), abs(ay-by), .01)))
            groups[-1].append((t, x, y, z, until))
        for group in groups:
            first, last = group[0][0], max(m[4] for m in group)
            # Keep the first / last beat legible when a recording was cut close.
            a = min(lead, max(.46, first))
            b = min(release, max(.54, duration-last-.25))
            end = max(last+.25+b, min(duration, last+hold+b))
            marks = []
            for t, x, y, z, until in group:
                marks.append((t, x, y, z))
                if until > t:
                    marks.append((until, x, y, z))
            if settings.get("follow", True):
                # A held hover inside a zoom can be a tooltip. Brief transits
                # should never pull attention from an upcoming click.
                for i, e in enumerate(events):
                    t = e["t"]
                    if e["kind"] != "move" or not first+.52 < t < last-.52:
                        continue
                    if i+1 == len(events) or events[i+1].get("departure", events[i+1]["t"])-t < .34:
                        continue
                    if any(start-.52 < t < until+.52 for start, _, _, _, until in group):
                        continue
                    z = next(m[3] for m in reversed(group) if m[0] < t)
                    marks.append((t, e["x"], e["y"], z))
            self.add(first-a, end, a, b, sorted(marks))

    def add(self, start, end, enter, leave, marks):
        path, last_time = [], start
        # Rapid, spatially separated actions need one wider shot, never a whip pan.
        clusters = []
        for t, x, y, z in marks:
            sx, sy = self.stage(x, y)
            if not clusters or t-clusters[-1][-1][0] >= .44:
                clusters.append([])
            clusters[-1].append((t, sx, sy, z))
        for cluster in clusters:
            t, sx, sy, z = cluster[0]
            if len(cluster) > 1:
                _, xs, ys, levels = zip(*cluster)
                sx, sy = (min(xs)+max(xs))/2, (min(ys)+max(ys))/2
                span = max(max(xs)-min(xs), max(ys)-min(ys), .01)
                z = min(min(levels), max(1., .78/span))
            target = Pose(z, clamp(z*sx - .5, 0, z-1), clamp(z*sy - .5, 0, z-1))
            if path:
                previous = path[-1][2]
                px, py = previous.project(sx, sy)
                # Nearby clicks don't disturb the composition. Reframe a long reach.
                if previous.zoom == z and all(.2 <= v <= .8 for _, x, y, _ in cluster
                                              for v in previous.project(x, y)):
                    last_time = cluster[-1][0]
                    continue
                distance = hypot(px - .5, py - .5)
                finish = t
                begin = max(last_time, t - min(1.06, .46 + .48 * distance))
                if t in self.travel:
                    # Arrive with the pointer, before its pre-click pause. This
                    # keeps a wide reach on screen even at high magnification.
                    departure, arrival = self.travel[t]
                    finish = min(t, max(last_time+.44, arrival))
                    begin = max(last_time, min(finish-.52, departure))
                path.append((begin, finish, target))
            else:
                path.append((start, t, target))
            last_time = cluster[-1][0]
        self.segments.append((start, end, enter, leave, path))

    def at(self, t):
        for start, end, enter, leave, path in self.segments:
            if not start < t < end:
                continue
            strength = self.curve((t-start)/enter) * (1-self.curve((t-end+leave)/leave))
            pose = path[0][2]
            for a, b, target in path[1:]:
                if t <= a:
                    break
                pose = pose.toward(target, self.curve((t-a)/(b-a)))
                if t < b:
                    break
            return Pose().toward(pose, strength)
        return Pose()
