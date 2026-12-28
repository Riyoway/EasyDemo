"""Slowly drifting contours sampled by time."""

import math

import numpy as np
from PIL import Image, ImageColor

from motion import number


PALETTES = {
    "dark": ["#000000", "#171717", "#a3a3a3"],
    "light": ["#f0f0f0", "#fafafa", "#737373"],
}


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
    if "reducedMotion" in options and not isinstance(options["reducedMotion"], bool):
        raise ValueError("reducedMotion must be a boolean")
    density = number(options.get("density", 1), .3, 2, "density")
    return dict(mode="topography", theme=theme, colors=colors,
                period=number(options.get("period", 24), 1, 300, "period"),
                levels=number(options.get("levels", density * 16), 1, 64, "levels"),
                opacity=number(options.get("opacity", .92), 0, 1, "opacity"),
                speed=number(options.get("speed", .4), 0, 5, "speed"),
                scale=number(options.get("scale", 1), .25, 4, "scale"),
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


class Topography:
    def __init__(self, size, recipe):
        self.config = recipe
        w, h = size
        unit = min(size)
        self.width = max(.85, unit / 480)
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
        x, y = x*w/unit, y*h/unit
        rng = np.random.default_rng(381)
        freq = 2.35 / recipe["scale"]

        def layer():
            return sum(gain * noise(x*freq*k, y*freq*k, rng)
                       for k, gain in ((1, 1), (2, .25), (4, .045)))

        self.land, self.drift, self.swell = layer(), layer(), layer()

    def elevation(self, seconds):
        opt = self.config
        elapsed = 0 if opt["reducedMotion"] else seconds * opt["speed"]
        phase = math.tau * (elapsed % opt["period"]) / opt["period"]
        field = .76*self.land + .65*(math.cos(phase)*self.drift + math.sin(phase)*self.swell)
        return field * (opt["levels"] * .53)

    def frame(self, seconds):
        field = Image.fromarray(self.elevation(seconds))
        elevation = np.asarray(field.resize(self.base.size, Image.Resampling.BICUBIC))
        dy, dx = np.gradient(elevation)
        nearest = np.rint(elevation)
        slope = np.hypot(dx, dy)
        distance = np.abs(elevation-nearest) / np.maximum(slope, .00001)
        major = nearest == 5*np.rint(nearest/5)
        half = self.width * (.46 + .32*major)
        mask = np.clip(half + .5 - distance, 0, 1) * (.46 + .54*major)
        mask *= np.minimum(1, slope*12000)
        alpha = (mask * (255*self.config["opacity"])).astype("uint8")
        result = self.base.copy()
        result.paste(self.ink, (0, 0, *self.base.size), Image.fromarray(alpha))
        return result
