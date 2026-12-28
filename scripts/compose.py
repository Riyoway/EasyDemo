"""Composite a screen, camera shutter and independent pointer onto an RGB stage."""

import math
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageOps

from motion import clamp, ease, mix, number, point
import backgrounds

R = Image.Resampling


def backdrop(size, colors):
    if isinstance(colors, str):
        return Image.new("RGB", size, colors)
    a, b, c = [ImageColor.getrgb(s) for s in colors]
    im = Image.new("RGB", (128, 96))
    pixels = []
    for j in range(96):
        for i in range(128):
            u, v = i/127, j/95
            base = ease(.74*u + .55*v)
            light = .90 * math.exp(-((u-.84)**2 + (v-.18)**2) / .21)
            pixels.append(tuple(round(mix(mix(a[k], b[k], base), c[k], light)) for k in range(3)))
    im.putdata(pixels)
    return im.resize(size, R.BICUBIC)


class Stage:
    def __init__(self, src, dest, style, base=Path(".")):
        self.out = dest
        self.sw, self.sh = src
        w, h = dest
        pad = number(style.get("padding", .069), 0, .3, "padding") * min(dest)
        scale = max(self.sw/(w - 2*pad), self.sh/(h - 2*pad))
        self.size = (round(w*scale), round(h*scale))
        self.x, self.y = [(a-b)//2 for a, b in zip(self.size, src)]
        self.base = base
        self.background = style.get("background", ["#858bcb", "#654f92", "#f4c7b3"])
        self.matte = None
        self.terrain = None
        self.shadows = []
        self.blur = number(style.get("blur", .32), 0, 1, "blur")
        self.redactions = []
        for l, t, r, b in style.get("masks", []):
            point((l, t))
            point((r, b))
            if l >= r or t >= b:
                raise ValueError("masks expects [left, top, right, bottom]")
            self.redactions.append((math.floor(l*self.sw), math.floor(t*self.sh),
                                    math.ceil(r*self.sw), math.ceil(b*self.sh)))
        self.mask = None
        d = min(src)
        radius = round(d * number(style.get("radius", .021 if pad else 0), 0, .2, "radius"))
        if radius or pad:
            mask = Image.new("L", (self.sw*2, self.sh*2))
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width-1, mask.height-1), 2*radius, fill=255)
            self.mask = mask.resize(src, R.LANCZOS)
            opacity = number(style.get("shadow", .35), 0, 1, "shadow")
            if opacity:
                for shift, sigma, strength in ((.021, .037, .93), (.004, .007, .44)):
                    shadow = Image.new("L", self.size)
                    shadow.paste(self.mask, (self.x, self.y + round(d*shift)))
                    shadow = shadow.filter(ImageFilter.GaussianBlur(d*sigma)).point(lambda c: c*opacity*strength)
                    self.shadows.append(shadow)
        self.cached = self.source = self.key = self.still = None

    def project(self, x, y):
        return (self.x + x*self.sw)/self.size[0], (self.y + y*self.sh)/self.size[1]

    def place(self, src):
        if self.matte is None and self.terrain is None:
            if isinstance(self.background, dict):
                self.background = backgrounds.resolve(self.background, self.base, src)
                if self.background["mode"] == "topography":
                    from topography import Topography
                    self.terrain = Topography(self.out, self.background)
                    shadow = Image.new("RGBA", self.size)
                    for mask in self.shadows:
                        tint = Image.new("RGBA", self.size, "#100e25")
                        tint.putalpha(mask)
                        shadow.alpha_composite(tint)
                    self.matte = shadow
                else:
                    self.matte = backgrounds.paint(self.size, self.background, self.base)
            else:
                self.matte = backdrop(self.size, self.background)
            if self.terrain is None:
                self.shade(self.matte)
            self.shadows.clear()
        if src is not self.source:
            if src.size != (self.sw, self.sh):
                raise ValueError("Capture resolution changed")
            self.source = src
            self.cached = self.matte.copy()
            if self.terrain is None:
                self.cached.paste(src, (self.x, self.y), self.mask)
            else:
                layer = src.convert("RGBA")
                if self.mask is not None:
                    layer.putalpha(self.mask)
                self.cached.alpha_composite(layer, (self.x, self.y))
            draw = ImageDraw.Draw(self.cached)
            for l, t, r, b in self.redactions:
                draw.rectangle((l+self.x, t+self.y, r+self.x, b+self.y), fill="#252833")
            if self.terrain is not None:
                self.cached = self.cached.convert("RGBa")
            self.key = None

    def shade(self, image):
        for shadow in self.shadows:
            image.paste("#100e25", (0, 0, *self.size), shadow)

    def sample(self, p):
        w, h = self.size
        box = (max(0, w*p.left / p.zoom), max(0, h*p.top / p.zoom),
               min(w, w*(1+p.left) / p.zoom), min(h, h*(1+p.top) / p.zoom))
        # Fractional source boxes avoid one-pixel stepping near the ends of an ease.
        return self.cached.resize(self.out, R.BICUBIC, box=box)

    def expose(self, camera, t, fps):
        p = camera.at(t)
        delta = self.blur/(2*fps)
        before, after = camera.at(t-delta), camera.at(t+delta)
        spread = max(abs(before.left-after.left), abs(before.top-after.top),
                     abs(before.zoom-after.zoom)) * max(self.out)
        if spread < 1.25:
            if self.key != p:
                self.key, self.still = p, self.sample(p)
            foreground = self.still
        else:
            # Evaluate the transform at shutter times, including off-center zooms.
            pair = Image.blend(self.sample(before), self.sample(after), .5)
            foreground = Image.blend(pair, self.sample(p), .52)
        if self.terrain is None:
            return foreground.copy() if foreground is self.still else foreground
        # Keep the contours in output coordinates while the app zooms above them.
        result = self.terrain.frame(t)
        layer = foreground.convert("RGBA")
        result.paste(layer, (0, 0), layer.getchannel("A"))
        return result


@lru_cache(maxsize=32)
def arrow(height):
    im = Image.new("RGBA", (height*2, height*2))
    x0 = y0 = height * .5
    points = [(0, 0), (.026, .91), (.266, .685), (.43, 1.01),
              (.612, .925), (.446, .602), (.768, .576)]
    points = [(x0+x*height, y0+y*height) for x, y in points]
    pad = round(height*.112)
    edge = Image.new("L", im.size)
    outline = ImageDraw.Draw(edge)
    outline.polygon(points, fill=255)
    outline.line(points + [points[0]], fill=255, width=pad, joint="curve")
    outline.ellipse((x0-pad/2, y0-pad/2, x0+pad/2, y0+pad/2), fill=255)
    shadow = edge.filter(ImageFilter.GaussianBlur(height*.087)).point(lambda c: c*.54)
    im.paste((5, 7, 18, 255), (0, round(height*.068)), shadow)
    im.paste((255, 255, 255, 255), mask=edge)
    ImageDraw.Draw(im).polygon(points, fill="#15171c")
    return im


def draw_pointer(im, stage, cam, pointer, t, opt, start=0, fps=60):
    info = pointer.at(t + start)
    if info is None:
        return
    x, y, alpha, scale, age = info
    pose = cam.at(t)
    w, h = im.size
    px, py = pose.project(*stage.project(x, y))
    px, py = px*w, py*h
    base = min(im.size)*opt.get("size", .036)*pose.zoom**.48
    if not -base <= px <= w+base or not -base <= py <= h+base:
        return False
    resolution = 4
    length = max(12, round(base*resolution))
    layer = Image.new("RGBA", (length*4, length*4))
    ox = oy = 2*length
    if 0 <= age <= .4 and opt.get("ring", True):
        r = length*(.34 + .59*(1-(1-age/.4)**3))
        stroke = max(2, int(length*.053))
        dr = ImageDraw.Draw(layer)
        dr.ellipse((ox-r, oy-r, ox+r, oy+r), outline=(45, 60, 130, int(95*(1-age/.4))), width=stroke*2)
        dr.ellipse((ox-r+stroke/2, oy-r+stroke/2, ox+r-stroke/2, oy+r-stroke/2),
                   outline=(255, 255, 255, int(220*(1-age/.4))), width=stroke)

    past, future = pointer.raw(t+start-.025), pointer.raw(t+start+.025)
    speed = (future[0]-past[0])/.05 if past and future else 0
    tilt = -opt.get("tilt", 5.) * math.tanh(speed*1.4)
    sprite = arrow(length)
    if scale != 1:
        sprite = sprite.resize((round(length*2*scale),)*2, R.BICUBIC)
    if abs(tilt) > .02:
        sprite = sprite.rotate(tilt, R.BICUBIC, center=(sprite.width*.25, sprite.height*.25))
    left = round(px)-math.floor(ox/resolution)
    top = round(py)-math.floor(oy/resolution)
    # Keep the pointer tip registered even when the output pixel is fractional.
    dx = round((px-left)*resolution - sprite.width/4)
    dy = round((py-top)*resolution - sprite.height/4)
    # Integrate fast cursor movement over a short exposure. Premultiply before
    # blending so the white outline stays clean over both dark and light UI.
    shutter = opt.get("blur", .26)/fps
    trail = 0
    if shutter and past and future and abs(age) > .05:
        a = cam.at(t-.025).project(*stage.project(*past[:2]))
        b = cam.at(t+.025).project(*stage.project(*future[:2]))
        vx, vy = [(q-p)*dim*shutter/.05 for p,q,dim in zip(a,b,(w,h))]
        trail = math.hypot(vx, vy)
    if trail > 1.3:
        factor = resolution*min(1., base*.65/trail)
        exposure = None
        for i in range(5):
            stamp = Image.new("RGBA", layer.size)
            offset = factor*(i-2)/4
            stamp.paste(sprite, (dx+round(vx*offset), dy+round(vy*offset)))
            premul = stamp.convert("RGBa")
            exposure = Image.blend(exposure, premul, 1/(i+1)) if i else premul
        layer.alpha_composite(exposure.convert("RGBA"))
    else:
        layer.alpha_composite(sprite, (dx, dy))
    layer = layer.resize((length, length), R.LANCZOS)
    mask = layer.getchannel("A")
    if alpha < 1:
        mask = mask.point(lambda c: c*alpha)
    im.paste(layer, (left, top), mask)
    return 0 <= px <= w and 0 <= py <= h


def sheet(frames, size, path):
    tw = min(420, size[0], round(360*size[0]/size[1]))
    th = round(tw*size[1]/size[0])
    cols = min(len(frames), 3)
    out = Image.new("RGB", ((tw+12)*cols+12, (th+32)*math.ceil(len(frames)/cols)+8), "#161720")
    for i, (t, frame) in enumerate(frames):
        left, top = 12+(i % cols)*(tw+12), 10+(i//cols)*(th+32)
        out.paste(ImageOps.fit(frame, (tw, th), method=R.LANCZOS), (left, top))
        ImageDraw.Draw(out).text((left, top+th+4), f"{t:.2f}s", fill="#dddded")
    out.save(path, quality=92, subsampling=0)
