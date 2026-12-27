"""Windows key names and plan validation. Safe to import on other platforms."""

MODIFIERS = {"ctrl":0x11, "shift":0x10, "alt":0x12}
KEYS = {
    "backspace":8, "tab":9, "enter":13, "escape":27, "space":32,
    "pageup":33, "pagedown":34, "end":35, "home":36, "arrowleft":37,
    "arrowup":38, "arrowright":39, "arrowdown":40, "insert":45, "delete":46,
    **{chr(v).lower():v for v in (*range(48,58), *range(65,91))},
    **{f"f{i}":111+i for i in range(1,12)},
}


def key_codes(name):
    parts = [part.strip().lower() for part in name.split("+")]
    mods, key = parts[:-1], parts[-1]
    if (any(m not in MODIFIERS for m in mods) or key not in KEYS
            or len(set(mods)) != len(mods)):
        raise ValueError(f"Unsupported key or chord {name!r}. F12 is reserved for stopping.")
    if ("alt" in mods and key in ("tab", "escape", "f4", "space")) or (
            "ctrl" in mods and key == "escape"):
        raise ValueError("Use in-app shortcuts that keep the target in focus")
    return [MODIFIERS[m] for m in mods] + [KEYS[key]]


def absolute_axis(pixel, origin, length):
    """Center an absolute mouse packet in a physical pixel on the virtual desktop."""
    if not origin <= pixel < origin + length:
        raise OSError("Pointer destination is outside the virtual desktop")
    return min(65535, ((pixel-origin)*2 + 1)*32768//length)
