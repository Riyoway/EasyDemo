"""Select a wallpaper once per project and resolve its look for the renderer."""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image, ImageColor, ImageEnhance, ImageFilter, ImageOps, ImageStat

from motion import clamp, number


CATALOG = Path.home() / ".easydemo" / "wallpapers.json"


def register(directory):
    """Snapshot eligible filenames so later additions require an explicit refresh."""
    directory = directory.resolve(strict=True)
    images = {}
    for path in sorted(directory.iterdir()):
        if path.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp") or not path.is_file():
            continue
        if path.resolve().parent != directory:
            continue
        with Image.open(path) as im:
            im.draft("RGB", (128, 128))
            im.thumbnail((96, 96))
            sample = ImageStat.Stat(im.convert("RGB"))
            images[path.name] = dict(rgb=sample.mean, contrast=sum(sample.stddev)/3)
    if not images:
        raise ValueError("Select a directory with still images")
    CATALOG.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=CATALOG.parent, delete=False) as tmp:
        tmp.write(json.dumps(dict(directory=str(directory), images=images), indent=2).encode())
    os.replace(tmp.name, CATALOG)


def catalog():
    if not CATALOG.exists():
        return {}
    data = json.loads(CATALOG.read_text(encoding="utf-8-sig"))
    directory = Path(data["directory"])
    return {name: dict(stats, path=directory/name) for name, stats in data["images"].items()
            if (directory/name).is_file() and (directory/name).resolve().parent == directory}


def was_bundled(options):
    # Pre-gallery edits used extensionless identifiers for the two old photos.
    return options.get("image", options.get("choice")) in ("forest", "peaks")


def image_path(name, base):
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Specify a registered wallpaper name or an image path")
    gallery = catalog()
    path = gallery[name]["path"] if name in gallery else base / name
    if not path.is_file():
        raise ValueError(f"Wallpaper not found: {path}")
    return path.resolve()


def validate(options, base):
    if not isinstance(options, dict):
        return
    mode = options.get("mode", "auto")
    if mode == "topography" or was_bundled(options):
        from topography import settings
        settings(options)
        return
    if mode not in ("auto", "fixed"):
        raise ValueError("background.mode must be auto, fixed or topography")
    if not isinstance(options.get("lockPerProject", True), bool):
        raise ValueError("lockPerProject must be a boolean")
    if mode == "fixed":
        path = image_path(options.get("image"), base)
        with Image.open(path) as image:
            image.verify()
    else:
        if "image" in options or ("choice" in options and options["choice"] not in catalog()):
            raise ValueError("Choose a registered wallpaper or use fixed mode with an image path")
        lock = base / ".easydemo" / "background.json"
        if options.get("lockPerProject", True) and lock.exists():
            load_lock(lock)
    for key, low, high in (("blur", 0, 100), ("brightness", .1, 4)):
        if options.get(key, "auto") != "auto":
            number(options[key], low, high, f"background.{key}")


def load_lock(path):
    recipe = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(recipe, dict):
        raise ValueError(f"Invalid wallpaper selection in {path}")
    if recipe.get("mode") == "topography" or was_bundled(recipe):
        from topography import settings
        return settings(recipe)
    if recipe.get("image") not in catalog():
        raise ValueError(f"Saved wallpaper unavailable. Check the local gallery or reset {path}")
    number(recipe.get("blur"), 0, 100, "saved blur")
    number(recipe.get("brightness"), .1, 4, "saved brightness")
    return dict(mode="fixed", image=recipe["image"], blur=recipe["blur"], brightness=recipe["brightness"])


def analyze(frame):
    small = frame.convert("RGB").resize((64, 40))
    gray = small.convert("L")
    # Toolbars and side panels describe the app's theme better than a photo
    # or canvas in the middle of its window.
    border = Image.new("L", small.size, 255)
    border.paste(0, (6, 5, 58, 35))
    light = ImageStat.Stat(gray, border).median[0] / 255
    rgb = ImageStat.Stat(small).mean
    detail = ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES).crop((1, 1, 63, 39))).mean[0]
    return rgb, light, detail


def preferred_scheme(options, base):
    """Resolve a known backdrop before loading a browser's CSS."""
    if isinstance(options, dict):
        mode = options.get("mode", "auto")
        lock = base / ".easydemo" / "background.json"
        if mode == "auto" and options.get("lockPerProject", True) and lock.exists():
            options = load_lock(lock)
        if options.get("mode") == "topography":
            if "colors" not in options:
                return options.get("theme")
            options = options["colors"][:2]
        else:
            name = options.get("image") or options.get("choice")
            if not name or was_bundled(options):
                return None
            with Image.open(image_path(name, base)) as image:
                image.thumbnail((96, 64))
                light = ImageStat.Stat(image.convert("L")).mean[0] / 255
            brightness = options.get("brightness", "auto")
            if brightness != "auto":
                light *= brightness
            return "dark" if light < .45 else "light"
    colors = [options] if isinstance(options, str) else options
    light = sum(ImageColor.getcolor(c, "L") for c in colors) / (len(colors) * 255)
    return "dark" if light < .45 else "light"


def choose(images, rgb, light, detail):
    # First match the UI theme, then its color cast and visual density.
    target = 62 if light < .45 else 180
    def score(name):
        sample = images[name]["rgb"]
        level = sum(c*w for c,w in zip(sample, (.299,.587,.114)))
        cast = sum(abs((a-sum(rgb)/3) - (b-level)) for a,b in zip(rgb,sample))/3
        mismatch = (level < 115) != (light < .45)
        return 400*mismatch + abs(level-target) + cast + images[name]["contrast"] * min(detail/130, .6)
    return min(images, key=score)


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
    if options.get("mode") == "topography" or was_bundled(options):
        from topography import settings
        if "theme" not in options and "colors" not in options:
            options = dict(options, theme="dark" if analyze(frame)[1] < .45 else "light")
        return settings(options)
    auto = options.get("mode", "auto") == "auto"
    lock = base / ".easydemo" / "background.json"
    locked = auto and options.get("lockPerProject", True)
    overrides = {k: options[k] for k in ("blur", "brightness") if options.get(k, "auto") != "auto"}
    if locked and lock.exists():
        recipe = load_lock(lock)
        if recipe["mode"] == "topography":
            return recipe
    elif not auto and len(overrides) == 2:
        recipe = dict(mode="fixed", image=options["image"])
    else:
        rgb, light, detail = analyze(frame)
        if auto:
            images = catalog()
            if not images:
                from topography import settings
                fallback = settings({"theme":"dark" if light < .45 else "light"})
                return remember(lock, fallback) if locked else fallback
            name = options.get("choice") or choose(images, rgb, light, detail)
        else:
            name = options["image"]
        path = image_path(name, base)
        with Image.open(path) as im:
            sample = im.convert("L").resize((64, 40))
        level = ImageStat.Stat(sample).mean[0] / 255
        target = .23 if light < .45 else .72
        brightness = round(clamp(target / max(level, .03), .45, 2.2), 3)
        blur = round(clamp(5 + detail * .15, 5, 26), 2)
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
