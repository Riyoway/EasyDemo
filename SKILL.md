---
name: easy-demo
description: Record real Windows desktop apps, GPU-rendered editors, custom controls and web apps, then produce an edited MP4 with smooth auto zoom, camera pans, cursor motion and click feedback. Use for product demos, screen recordings, feature walkthroughs, software tutorials, UI screencasts and requests to make an existing recording feel professionally edited. Use it even when the request only describes the steps to demonstrate or asks for a video of a workflow.
compatibility: Python 3.10+, Pillow, NumPy, FFmpeg with libx264 and ffprobe. Windows 10/11 for desktop capture. GPU capture requires a Windows FFmpeg build with gfxcapture and hwnd. Browser recording requires Playwright and Chromium.
metadata:
  version: "0.0.1"
---

# EasyDemo

Show how a real action changes the product. Deliver a short H.264 MP4 and keep the editable take in the working directory. Respond in the user's language unless they request another.

## Plan the story

1. Identify the feature, the change viewers should see, the real app or file, and the starting state. Check the project for launch steps and demo data. If the user leaves the workflow open, pick one short path to a useful result. Reserve the bundled fixtures for tests and explicitly requested examples.
2. Begin with about a second of context. Settle over the first control, show the action, then leave 0.6–1.2 seconds to read each important result. Keep related actions in one shot. End with a wider view long enough to understand the change.
3. Use a test state. Keep private information, live credentials and notifications out of the take. Check the scope of any actions that submit, publish, spend or delete. Reuse an existing take whenever replaying actions could duplicate them.
4. Default to 1920×1080 at 60 fps and about 8–25 seconds. For portrait output, choose a suitably narrow client or browser viewport before capture. New takes are silent. Preserve existing audio unless asked to mute it.

For a sample app, open on a plausible work session with a document, conversation or task list already in view. Use familiar desktop controls, compact toolbars and consistent text alignment. Reserve icons for recognizable actions. Lead with the user's content and keep the next control in its customary location throughout the shot.

## Prepare

Resolve `scripts/demo.py` relative to this file. Work outside the skill directory. In the PowerShell examples, `$demo` is the absolute path to that script. Run `python -B $demo doctor`. See [setup and samples](references/setup.md) for installation, runtime checks and examples.

### Windows desktop

Read [Windows recording](references/windows.md). Identify one window by exact title, or by handle and process ID. Inspect the client image before interacting with it.

```powershell
python -B $demo inspect --title "Example Studio" --png before.png
```

Use the returned `hwnd`, `pid`, `client` and `captureBackend` in the plan. Measure points in the client image, dividing x by its width and y by its height. Use `wgc` for GPU surfaces. The default `auto` checks Windows Graphics Capture first on a monitor and can fall back to PrintWindow before input begins.

Use window messages for background-safe controls. For a canvas, custom input handling or shortcuts that require the system input stream, use `--foreground` on a visible, unobstructed target during an intended desktop session. It uses the real mouse and keyboard. Check that this fits the user's request and current desktop activity. For either mode, use `expectChange` on a stable part of the result. Never replay uncertain side effects to try another backend.

### Web apps

Follow [capture plans](references/plan.md). Use a fresh headless browser, actual selectors, `ready` for initial loading and `expect` for state changes. Include a short pause between typing and submitting. Use test data appropriate for the requested language and region.

## Choose the project background

Pair a dark background with a dark tool. Before recording, check the actual toolbar and side panels. For a dark backdrop, choose the app's native dark theme in the demo session, or set `"colorScheme":"dark"` for a web app that follows the browser preference. If the app only has a light interface, choose a light backdrop when the user allows it. Match the interface surrounding the content, even when the artwork itself is bright. Keep the app's controls and artwork faithful to the original.

Honor an explicit wallpaper, color or gradient first. Otherwise, check for `.easydemo/background.json` beside the plan. Reuse that selection for future takes. Keep plans for the same product together in one project directory.

For a new project run `python -B $demo wallpapers`. Choose only from the registered local filenames. Compare the opening screen with candidate colors and choose an image that keeps the UI legible. Set `background.choice` to the selected filename in auto mode. Leave it unset to let the CLI match the opening frame. Keep blur and brightness automatic unless a specific look is requested.

For slowly drifting contours or an empty gallery use `"background":{"mode":"topography"}`. Favor this treatment for a focused text workflow such as a chat, a rewrite or a short review. Show the prompt, let the reply settle and leave enough time to read it. For detailed canvases, diagrams and precise edits, prefer a quiet, fixed background. Honor the user's chosen app and visual direction. The theme follows the opening interface. Keep enough padding for the contours to show. Use `"reducedMotion":true` for a still map. See [background settings](references/edit.md#project-backgrounds) for examples.

## Record and edit

Start from a [capture plan](references/plan.md). Keep nearby targets at a consistent zoom. Use `frame` when the result appears beside the click, and `edit.camera.curve` set to `spring` for a quick approach and gentle landing.

```powershell
python -B $demo make plan.json --take takes/01 -o demo.mp4
```

Use a fresh take directory each time. For a low-cost composition check, add `--size 960 540 --fps 30`. For capture alone, use `capture plan.json --take takes/01`. Edit `takes/01/edit.json` and render again without repeating the app actions.

```powershell
python -B $demo render takes/01/edit.json -o final.mp4
```

### Existing recordings

Read [editing and verification](references/edit.md). Inspect the footage and identify the times and locations of actual changes. Create `edit.json` with the original file as `source`. Use `focus` events or manual `shots` when telemetry is absent. Leave cursor drawing off when a pointer is already visible. Render with `python -B $demo render edit.json -o demo.mp4`.

## Finish

- Inspect the review sheet and the decoded frames around the most important action. Confirm the start, click position, visible result and final composition. Check the report for offscreen positions, missed pointer frames, duration, audio and dimensions. Verify what changed visually even after a successful pixel check.
- Fix clipped labels, early zoom-outs, unreadable results, duplicate pointers, blank or stale frames and unwanted private content. Adjust the camera or point it toward the result. Render again from the saved take where possible. Keep all demonstrated behavior faithful to the recording.
- Lead with a link to the finished video. Include the preview, settings, actual dimensions and duration when useful. State any simulation, fixture use or limitations that affect interpretation. Keep unedited frames and window lists private.
