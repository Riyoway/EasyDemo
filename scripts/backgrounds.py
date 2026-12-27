"""Select a wallpaper once per project and resolve its look for the renderer."""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image, ImageEnhance, ImageFilter, ImageOps, ImageStat

from motion import clamp, number


WALLPAPERS = Path(__file__).resolve().parents[1] / "assets" / "wallpapers"
BUNDLED = {"forest": "forest.jpg", "peaks": "peaks.jpg"}


def image_path(name, base):
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Specify a bundled wallpaper name or an image path")
    path = WALLPAPERS / BUNDLED[name] if name in BUNDLED else base / name
    if not path.is_file():
        raise ValueError(f"Wallpaper not found: {path}")
    return path.resolve()


def validate(options, base):
    if not isinstance(options, dict):
        return
    mode = options.get("mode", "auto")
    if mode not in ("auto", "fixed"):
        raise ValueError("background.mode must be auto or fixed")
    if not isinstance(options.get("lockPerProject", True), bool):
        raise ValueError("lockPerProject must be a boolean")
    if mode == "fixed":
        path = image_path(options.get("image"), base)
        with Image.open(path) as image:
            image.verify()
    else:
        if "image" in options or ("choice" in options and options["choice"] not in BUNDLED):
            raise ValueError("Use an auto choice of forest or peaks, or fixed mode with image")
        lock = base / ".easydemo" / "background.json"
        if options.get("lockPerProject", True) and lock.exists():
            load_lock(lock)
    for key, low, high in (("blur", 0, 100), ("brightness", .1, 4)):
        if options.get(key, "auto") != "auto":
            number(options[key], low, high, f"background.{key}")


def load_lock(path):
    recipe = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(recipe, dict) or recipe.get("image") not in BUNDLED:
        raise ValueError(f"Invalid wallpaper selection in {path}")
    number(recipe.get("blur"), 0, 100, "saved blur")
    number(recipe.get("brightness"), .1, 4, "saved brightness")
    image_path(recipe["image"], path.parent)
    return dict(mode="fixed", image=recipe["image"], blur=recipe["blur"], brightness=recipe["brightness"])


def analyze(frame):
    small = frame.convert("RGB").resize((64, 40))
    gray = small.convert("L")
    light = ImageStat.Stat(gray).mean[0] / 255
    red, green, blue = ImageStat.Stat(small).mean
    detail = ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES).crop((1, 1, 63, 39))).mean[0]
    # The CLI can run unattended. Favor quieter skies for dense or blue UIs.
    forest = (green > blue + 2 and green > red) or (light > .57 and blue <= red + 3)
    choice = "forest" if forest and detail < 70 else "peaks"
    return choice, light, detail


def remember(path, selection):
    """Publish a complete file once, including when two first takes race."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write((json.dumps(selection, indent=2) + "\n").encode("utf-8"))
    try:
        try:
            if os.name == "nt":
                os.rename(tmp.name, path)
            else:
                os.link(tmp.name, path)
        except FileExistsError:
            return load_lock(path)
        return selection
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def resolve(options, base, frame):
    """Return a fixed recipe. Colors and legacy gradients pass through."""
    if not isinstance(options, dict):
        return options
    validate(options, base)
    auto = options.get("mode", "auto") == "auto"
    lock = base / ".easydemo" / "background.json"
    locked = auto and options.get("lockPerProject", True)
    overrides = {k: options[k] for k in ("blur", "brightness") if options.get(k, "auto") != "auto"}
    if locked and lock.exists():
        recipe = load_lock(lock)
    elif not auto and len(overrides) == 2:
        recipe = dict(mode="fixed", image=options["image"])
    else:
        suggested, light, detail = analyze(frame)
        name = options.get("choice", suggested) if auto else options["image"]
        path = image_path(name, base)
        with Image.open(path) as im:
            sample = im.convert("L").resize((64, 40))
        level = ImageStat.Stat(sample).mean[0] / 255
        target = .44 if light < .45 else .25
        brightness = round(clamp(target / max(level, .03), .45, 2.2), 3)
        blur = round(clamp(6 + detail * .15 + (5 if name == "forest" else 0), 6, 26), 2)
        recipe = dict(mode="fixed", image=name, blur=blur, brightness=brightness)
        if locked:
            recipe = remember(lock, {**recipe, **overrides})
    return {**recipe, **overrides}


def paint(size, recipe, base):
    path = image_path(recipe["image"], base)
    with Image.open(path) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
        matte = ImageOps.fit(image, size, method=Image.Resampling.LANCZOS)
    radius = recipe["blur"] * min(size) / 1080
    if radius:
        matte = matte.filter(ImageFilter.GaussianBlur(radius))
    return ImageEnhance.Brightness(matte).enhance(recipe["brightness"])
