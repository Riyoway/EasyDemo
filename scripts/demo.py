#!/usr/bin/env python3
"""EasyDemo command line. Paths in a plan are relative to that plan."""

import argparse
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
from contextlib import closing


def doctor():
    ok = True
    for name in ("ffmpeg", "ffprobe"):
        path = shutil.which(name)
        print(name, path or "missing")
        ok &= path is not None
    for mod in ("PIL", "numpy", "playwright"):
        exists = importlib.util.find_spec(mod) is not None
        print(mod, "available" if exists else "missing", "(Web only)" if mod == "playwright" else "")
        if mod != "playwright":
            ok &= exists
    if shutil.which("ffmpeg"):
        result = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True)
        print("libx264", "available" if b" libx264 " in result.stdout else "missing")
        ok &= b" libx264 " in result.stdout
    print("Window capture", "available" if sys.platform == "win32" else "Windows only")
    if sys.platform == "win32":
        from wgc import available
        print("Windows Graphics Capture", "available" if available() else
              "unavailable (use a Windows FFmpeg build with gfxcapture and hwnd)")
        print("Window input: messages (default), SendInput (--foreground)")
    return int(not ok)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    version = (Path(__file__).resolve().parents[1] / "VERSION").read_text(encoding="ascii").strip()
    parser.add_argument("--version", action="version", version=f"EasyDemo {version}")
    cmd = parser.add_subparsers(dest="command", required=True)
    cmd.add_parser("doctor", help="check dependencies")
    gallery = cmd.add_parser("wallpapers", help="register or list the local still image selection")
    gallery.add_argument("directory", type=Path, nargs="?")
    listing = cmd.add_parser("windows", help="list visible top-level windows locally")
    listing.add_argument("--include-untitled", action="store_true", help="include titleless windows")
    win = cmd.add_parser("inspect", help="check one Windows client area before a take")
    win.add_argument("--title")
    win.add_argument("--hwnd", type=lambda x: int(x, 0))
    win.add_argument("--pid", type=int)
    win.add_argument("--wait", dest="windowTimeout", type=float, default=3,
                     help="seconds to wait for an exact title at startup (default 3)")
    win.add_argument("--png", type=Path, required=True)
    win.add_argument("--capture-backend", dest="captureBackend",
                     choices=("auto", "wgc", "printwindow"), default="auto")
    for op in ("capture", "make", "render"):
        p = cmd.add_parser(op)
        p.add_argument("file", type=Path, metavar="EDIT" if op == "render" else "PLAN")
        if op != "render":
            p.add_argument("--take", type=Path, required=True, help="new or empty directory")
            p.add_argument("--foreground", action="store_true",
                           help="Windows only: activate the target and use the system mouse and keyboard")
            p.add_argument("--capture-backend", choices=("auto", "wgc", "printwindow"),
                           help="override the Windows captureBackend in the plan")
        if op != "capture":
            p.add_argument("-o", "--output", type=Path, required=True)
            p.add_argument("--size", nargs=2, type=int, metavar=("WIDTH", "HEIGHT"))
            p.add_argument("--fps", type=int)
    args = parser.parse_args()
    if args.command == "doctor":
        return doctor()
    if args.command == "wallpapers":
        import backgrounds
        if args.directory:
            backgrounds.register(args.directory)
        print(json.dumps(list(backgrounds.catalog()), ensure_ascii=False, indent=2))
        return 0
    if args.command in ("windows", "inspect"):
        if sys.platform != "win32":
            raise ValueError("Use Windows to capture a desktop app")
        from windows import Window, windows
        if args.command == "windows":
            print(json.dumps(windows(args.include_untitled), ensure_ascii=False, indent=2))
        else:
            from capture import check_image
            with closing(Window(vars(args))) as w:
                im = w.grab()
                check_image(im)
                im.save(args.png, format="PNG")
                print(json.dumps(dict(hwnd=w.hwnd, pid=w.pid, client=w.size, captureBackend=w.backend)))
        return 0
    if args.command in ("make", "render"):
        from render import render
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            raise ValueError("Install ffmpeg and ffprobe before rendering")
        if args.output.suffix.lower() != ".mp4":
            raise ValueError("Use an .mp4 output")
    edit = args.file.resolve()
    if args.command in ("capture", "make"):
        from capture import capture
        edit = capture(edit, args.take.resolve(), foreground=args.foreground, backend=args.capture_backend)
    if args.command in ("make", "render"):
        render(edit, args.output, args.size, args.fps)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, KeyError, OSError, ImportError, subprocess.CalledProcessError) as exc:
        sys.exit(f"EasyDemo: {exc}")
