<img src="assets/easydemo.svg" alt="" width="80" height="80">

# EasyDemo

EasyDemo records an app workflow, adds camera motion and cursor feedback, and exports a reusable take and an H.264 video. The camera starts moving before a click, holds during typing, and returns to a wide shot after the result.

| Source | How to use it |
| --- | --- |
| Windows desktop | Select a single client by title or HWND. Record a scripted sequence or observe manual actions. |
| GPU-rendered Windows app | Capture a Direct3D, Direct2D or other composited window through Windows Graphics Capture. Check a preview before input. |
| Custom Windows controls | Use guarded foreground mouse events, drag gestures, Unicode typing and scan-code shortcuts when the app needs native input. |
| Web app | Run a plan in an isolated Chromium session with selectors and visible-state checks. |
| Existing screen recording | Trim, reframe, mask sensitive areas, keep or mute audio and render without reopening the app. |

## Quick start

From the repository root, use Python 3.10 or later with FFmpeg and ffprobe on PATH. The browser example is local and needs no server.

```sh
python -m pip install -r requirements.txt
python -m playwright install chromium
python -B scripts/demo.py --version
python -B scripts/demo.py doctor
python -B scripts/demo.py make assets/web.json --take takes/board -o renders/board.mp4
```

Review `renders/board.review.jpg` and `renders/board.report.json`. Change `takes/board/edit.json` and render again without repeating any clicks.

```sh
python -B scripts/demo.py render takes/board/edit.json --size 1920 1080 --fps 60 -o renders/board-hd.mp4
```

## Project backgrounds

Use `{"background":{"mode":"topography"}}` for a monochrome contour map that drifts slowly at a steady pace. The [Aster chat demo](references/windows.md#hardware-test) pairs this effect with a short writing task. Its Direct2D window accepts real input and plays scripted replies locally. EasyDemo matches the background to the opening toolbars and panels. Set `"theme":"dark"` or `"theme":"light"` to choose the appearance explicitly.

To use a local image collection, run `python -B scripts/demo.py wallpapers "path/to/wallpapers"` once. Run `python -B scripts/demo.py wallpapers` to list eligible filenames. Automatic selection uses the registered files, adjusts blur and brightness, and saves the choice per project. With an empty gallery, automatic selection uses animated topography. See [background controls](references/edit.md#project-backgrounds).

## Windows capture

Use `python -B scripts/demo.py inspect --title "Example Studio" --png before.png` to identify the target. The [Windows guide](references/windows.md) covers GPU capture, client coordinates, guarded foreground mode, test plans and failure handling. Foreground mode moves the real pointer and sends keyboard input. Use it when you intend to give the selected app control of the desktop during capture.

## Use as an agent skill

Point the agent at [SKILL.md](SKILL.md), or install the directory as `easy-demo` in its skills directory. Ask it to record a specific workflow. For example, “Use $easy-demo to open the editor, switch the palette, adjust the preview, and deliver a silent 12-second MP4.”

- [Setup and working examples](references/setup.md)
- [Capture plan format](references/plan.md)
- [Camera, cursor and editing controls](references/edit.md)
- [Windows capture and input](references/windows.md)
- [Evaluation prompts](evals/evals.json)

Run `python -B -m unittest discover -s tests -v` to exercise the camera, capture pipeline and input guards. The hardware test has its own [Windows instructions](references/windows.md#hardware-test).
