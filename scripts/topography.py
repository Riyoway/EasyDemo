"""Seamless contour animation sampled in seconds, independent of output FPS."""

import math

import numpy as np
from PIL import Image, ImageColor

from motion import number


def settings(options):
    colors = options.get("colors", ["#08152b", "#175060", "#83d7cb"])
    if not isinstance(colors, list) or len(colors) != 3:
        raise ValueError("Topography needs three RGB colors for base, relief and lines")
    for color in colors:
        if not isinstance(color, str) or len(ImageColor.getrgb(color)) != 3:
            raise ValueError("Use RGB colors for topography")
    return dict(mode="topography", colors=colors,
                period=number(options.get("period", 20), 1, 300, "period"),
                density=number(options.get("density", 1), .3, 2, "density"),
                opacity=number(options.get("opacity", .38), 0, 1, "opacity"))


class Topography:
    def __init__(self, size, recipe, inset):
        self.period = recipe["period"]
        self.opacity = recipe["opacity"]
        base, relief, self.ink = recipe["colors"]
        self.base = Image.new("RGB", size, base)
        w, h = size
        unit = min(size)
        self.width = max(.55, unit / 1080)
        # Evaluate a smooth terrain on a coarse grid. The two deformation
        # fields move the ridges themselves, and meet exactly after one cycle.
        y, x = np.mgrid[0:129, 0:129].astype("float32") / 128
        x = (x - .5) * w / unit
        y = (y - .5) * h / unit
        u = x + .084*np.sin(5*y + 2*x) + .021*np.cos(12*y - 6*x)
        v = y + .058*np.cos(6*x - y) + .018*np.sin(13*x + 4*y)
        height = (3.8*np.sin(5*u + 2*v) + 3*np.cos(7*v - u)
                  + 1.5*np.sin(9*u - 6*v) + .65*np.cos(14*v + 11*u))
        glow = np.clip(115 + height*12 + 33*np.sin(4*x), 0, 255).astype("uint8")
        self.base.paste(relief, (0,0,w,h), Image.fromarray(glow).resize(size, Image.Resampling.BICUBIC))
        fields = [height, 1.55*np.cos(5*u - 4*v), 1.35*np.sin(4*v + 5*u)]
        # Skip the opaque center of the application. All strips use the same
        # source coordinates, including two pixels of overlap for derivatives.
        left, top, right, bottom = inset
        strips = [(0,0,w,top), (0,bottom,w,h), (0,top,left,bottom), (right,top,w,bottom)]
        self.tiles = []
        maps = [Image.fromarray(f * recipe["density"]) for f in fields]
        for x0,y0,x1,y1 in strips:
            if x1 <= x0 or y1 <= y0:
                continue
            a,b,c,d = max(0,x0-2),max(0,y0-2),min(w,x1+2),min(h,y1+2)
            box = (129*a/w,129*b/h,129*c/w,129*d/h)
            layers = [np.asarray(im.resize((c-a,d-b), Image.Resampling.BICUBIC, box)) for im in maps]
            self.tiles.append(((x0,y0,x1,y1), (slice(y0-b,y1-b),slice(x0-a,x1-a)), layers))

    def frame(self, seconds):
        phase = math.tau * (seconds % self.period) / self.period
        result = self.base.copy()
        for box, crop, (terrain, wave, swell) in self.tiles:
            elevation = terrain + math.cos(phase)*wave + math.sin(phase)*swell
            dy, dx = np.gradient(elevation)
            # Convert elevation distance to screen pixels for antialiased lines
            # with consistent thickness on both steep and shallow slopes.
            nearest = np.rint(elevation)
            distance = np.abs(elevation-nearest) / np.maximum(np.hypot(dx,dy), .0001)
            major = nearest == 5*np.rint(nearest/5)
            half = self.width * (.68 + .46*major)
            mask = np.clip(half + .65 - distance, 0, 1) * (.68 + .32*major)
            alpha = (mask[crop] * (255*self.opacity)).astype("uint8")
            result.paste(self.ink, box, Image.fromarray(alpha))
        return result
