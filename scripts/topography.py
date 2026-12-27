"""Time-sampled gradient noise, pointer relief and expanding contour waves."""

import math
from bisect import bisect_right

import numpy as np
from PIL import Image, ImageColor

from motion import clamp, number


PALETTES = {
    "dark": ["#000000", "#171717", "#a3a3a3"],
    "light": ["#f0f0f0", "#fafafa", "#737373"],
}
WAVE_SECONDS = 2.6


def settings(options):
    theme = options.get("theme", "dark")
    if theme not in PALETTES:
        raise ValueError("Topography theme must be dark or light")
    colors = options.get("colors", PALETTES[theme])
    if not isinstance(colors, list) or len(colors) != 3:
        raise ValueError("Topography needs three RGB colors for edge, center and lines")
    colors = [colors[0], colors[1], options.get("lineColor") or colors[2]]
    for color in colors:
        if not isinstance(color, str) or len(ImageColor.getrgb(color)) != 3:
            raise ValueError("Use RGB colors for topography")
    for flag in ("interactive", "reducedMotion"):
        if flag in options and not isinstance(options[flag], bool):
            raise ValueError(f"{flag} must be a boolean")
    density = number(options.get("density", 1), .3, 2, "density")
    return dict(mode="topography", theme=theme, colors=colors,
                period=number(options.get("period", 24), 1, 300, "period"),
                levels=number(options.get("levels", density * 16), 1, 64, "levels"),
                opacity=number(options.get("opacity", .92), 0, 1, "opacity"),
                speed=number(options.get("speed", 1), 0, 5, "speed"),
                scale=number(options.get("scale", 1), .25, 4, "scale"),
                peak=number(options.get("peak", 1), 0, 3, "peak"),
                intro=number(options.get("intro", 1.8), 0, 10, "intro"),
                interactive=options.get("interactive", True),
                reducedMotion=options.get("reducedMotion", False))


def noise(x, y, rng):
    """Interpolate random unit gradients on a deterministic lattice."""
    x, y = x - x.min() + .37, y - y.min() + .61
    ix, iy = x.astype(np.int32), y.astype(np.int32)
    fx, fy = x - ix, y - iy
    angle = rng.uniform(0, math.tau, (iy.max()+2, ix.max()+2))
    gx, gy = np.cos(angle), np.sin(angle)

    def dot(i, j):
        return gx[iy+j, ix+i]*(fx-i) + gy[iy+j, ix+i]*(fy-j)

    def fade(t):
        return t**3 * (10 + t*(6*t-15))

    u, v = fade(fx), fade(fy)
    top = (1-u)*dot(0, 0) + u*dot(1, 0)
    bottom = (1-u)*dot(0, 1) + u*dot(1, 1)
    return ((1-v)*top + v*bottom).astype(np.float32)


# Sample a damped spring's impulse response at fixed times so scrubbing,
# preview and export all give the same result at the same timestamp.
_TAPS = [(i+.5)/48 for i in range(34)]
_WEIGHTS = [math.exp(-10*t)*math.sin(math.sqrt(20)*t) for t in _TAPS]
SPRING = tuple(zip(_TAPS, (w/sum(_WEIGHTS) for w in _WEIGHTS)))


class Topography:
    def __init__(self, size, recipe, inset, pointer=None, project=None, start=0):
        self.config = recipe
        self.start = start
        self.project = project or (lambda x, y: (x, y))
        self.pointer = pointer if recipe["interactive"] and not recipe["reducedMotion"] else None
        self.clicks = []
        if self.pointer:
            self.clicks = [(e["t"]-start, *self.project(e["x"], e["y"]))
                           for e in pointer.dots if e["kind"] == "click" and e["t"] >= start]
        self.times = [c[0] for c in self.clicks]
        w, h = size
        unit = min(size)
        self.width = max(.85, unit / 480)
        self.aspect = w/unit, h/unit
        # Compute motion at subpixel precision on a small height field.
        # Rasterize the actual contour crossings at the final stage resolution.
        rows, cols = [max(48, round(n*128/unit)) for n in (h, w)]
        y, x = np.mgrid[0:rows, 0:cols].astype(np.float32)
        x, y = (x+.5)/cols, (y+.5)/rows
        edge, center, self.ink = recipe["colors"]
        glow = np.clip(1 - .8*np.hypot(2*x-1, 2*y-1), 0, 1)
        self.base = Image.new("RGB", size, edge)
        gradient = Image.fromarray(np.rint(glow*255).astype("uint8")).resize(size, Image.Resampling.BICUBIC)
        self.base.paste(center, (0, 0, w, h), gradient)
        self.x, self.y = x*w/unit, y*h/unit
        rng = np.random.default_rng(381)
        freq = 2.35 / recipe["scale"]

        def layer():
            return sum(gain * noise(self.x*freq*k, self.y*freq*k, rng)
                       for k, gain in ((1, 1), (2, .25), (4, .045)))

        self.land, self.drift, self.swell = layer(), layer(), layer()
        left, top, right, bottom = inset
        strips = [(0,0,w,top), (0,bottom,w,h), (0,top,left,bottom), (right,top,w,bottom)]
        self.tiles = []
        for x0, y0, x1, y1 in strips:
            if x1 <= x0 or y1 <= y0:
                continue
            a, b, c, d = max(0,x0-2), max(0,y0-2), min(w,x1+2), min(h,y1+2)
            box = (cols*a/w, rows*b/h, cols*c/w, rows*d/h)
            crop = (slice(y0-b,y1-b), slice(x0-a,x1-a))
            self.tiles.append(((x0,y0,x1,y1), crop, (c-a,d-b), box))

    def cursor_peak(self, seconds):
        x = y = strength = 0.
        for lag, weight in SPRING:
            if lag > seconds:
                break
            sample = self.pointer.at(self.start + seconds - lag)
            if sample:
                mass = sample[2] * weight
                x += sample[0]*mass
                y += sample[1]*mass
                strength += mass
        if strength <= .001:
            return None
        return (*self.project(x/strength, y/strength), strength)

    def radius_squared(self, x, y):
        return (self.x - x*self.aspect[0])**2 + (self.y - y*self.aspect[1])**2

    def elevation(self, seconds):
        opt = self.config
        still = opt["reducedMotion"]
        phase = 0 if still else math.tau * ((seconds*opt["speed"]) % opt["period"]) / opt["period"]
        field = .76*self.land + .65*(math.cos(phase)*self.drift + math.sin(phase)*self.swell)
        if self.pointer:
            peak = self.cursor_peak(seconds)
            if peak:
                x, y, strength = peak
                field += .83*opt["peak"]*strength*np.exp(-self.radius_squared(x,y)/.041)
            first = bisect_right(self.times, seconds-WAVE_SECONDS)
            last = bisect_right(self.times, seconds)
            for t, x, y in self.clicks[first:last]:
                age = (seconds-t) / WAVE_SECONDS
                radius = np.sqrt(self.radius_squared(x,y))
                front = (radius - 1.48*age) / (.052 + .055*age)
                strength = .52 * (1-age)**2 * min(age*22, 1)
                field += strength * front * np.exp(-.5*front**2)
        rise = 1 if still or not opt["intro"] else 1-(1-clamp(seconds/opt["intro"]))**3
        return field * (opt["levels"] * .53 * rise)

    def frame(self, seconds):
        field = Image.fromarray(self.elevation(seconds))
        result = self.base.copy()
        for box, crop, size, region in self.tiles:
            elevation = np.asarray(field.resize(size, Image.Resampling.BICUBIC, region))
            dy, dx = np.gradient(elevation)
            nearest = np.rint(elevation)
            slope = np.hypot(dx, dy)
            distance = np.abs(elevation-nearest) / np.maximum(slope, .00001)
            major = nearest == 5*np.rint(nearest/5)
            half = self.width * (.46 + .32*major)
            mask = np.clip(half + .5 - distance, 0, 1) * (.46 + .54*major)
            mask *= np.minimum(1, slope*12000)
            alpha = (mask[crop] * (255*self.config["opacity"])).astype("uint8")
            result.paste(self.ink, box, Image.fromarray(alpha))
        return result
