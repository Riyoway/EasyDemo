# Windows capture and input

## Identify one window

Start the requested app in its demo state. Inspect an exact title from PowerShell.

```powershell
$demo = (Resolve-Path ./scripts/demo.py).Path
python -B $demo inspect --title "Example Studio" --png before.png
```

Use `python -B $demo windows` if the title is unknown. Keep other applications' titles private. If more than one match exists, supply `--hwnd 123456 --pid 7654` instead. After inspection, use the returned handle, process ID and client dimensions for this session. Handles can change on restart.

For borderless or untitled surfaces use `windows --include-untitled` and select by handle and PID. For a slow startup set `inspect --wait 8` or `"windowTimeout":8` in a plan. Title matching waits up to three seconds by default. An invalid handle or ambiguous match fails immediately.

Open `before.png`. Verify the image is current, the correct size and safe to show. Coordinates use the **client image**, excluding title bars and window borders. Divide pixel x by width and pixel y by height. A point at (960,180) in a 1280×720 image is [0.75,0.25]. Do not apply display scaling a second time.

## Choose a capture backend

| Setting | Use |
| --- | --- |
| `auto` | Default. Tries Windows Graphics Capture on a monitor, checks a real frame, then uses PrintWindow if GPU capture cannot start. Offscreen windows go directly to PrintWindow. |
| `wgc` | Use for hardware-rendered canvases, 3D viewports and composited apps. Fails explicitly if a valid GPU frame cannot be obtained. |
| `printwindow` | Use for traditional windows that paint into a device context, including the offscreen poster example. |

Set `captureBackend` in a plan or use `--capture-backend wgc` with `inspect`, `capture` or `make`. To confirm support, run `doctor` and look for `Windows Graphics Capture available`. The FFmpeg build needs the `gfxcapture` filter with the `hwnd` option. The selected HWND is the only source. Capture excludes the system cursor so the editor can draw it separately. The frame reader continuously drains GPU frames, retains the newest one and checks client dimensions. A stationary app can reuse its last presentation. Use a result check for interactions where fresh frames matter.

Keep the target restored at a stable size. A closed, hung, minimized or resized target, an unexpected frame size or a failed stream stops the take. The recorder never switches to monitor capture. Separate top-level popups are outside the client. Protected surfaces, secure desktops, exclusive fullscreen and apps that reject automation may remain unavailable. Use a supported windowed view or authorized recording if necessary.

## Run a plan

Replace IDs, size, points and result regions with values from the real app. The first action clicks the palette and checks the changed artwork to its left. The last action holds an arrow key briefly.

```json
{
  "kind":"windows", "hwnd":123456, "pid":7654, "client":[1280,720],
  "captureBackend":"wgc", "captureFps":50, "start":[0.43,0.68],
  "steps":[
    {"op":"click","at":[0.75,0.25],"frame":[0.64,0.39],"after":0.75,
     "expectChange":[0.14,0.27,0.54,0.59],"timeout":2},
    {"op":"drag","at":[0.71,0.48],"to":[0.88,0.48],"seconds":0.82},
    {"op":"key","key":"ArrowRight","hold":0.12},
    {"op":"focus","at":[0.43,0.47],"zoom":1.38,"after":1.25}
  ],
  "edit":{"camera":{"zoom":1.65},"cursor":{"idle":1.3}}
}
```

The default input path posts messages to the selected window and its same-process controls. It needs no system pointer movement. Use it for conventional controls and canvases that accept messages.

```powershell
python -B $demo make plan.json --take takes/01 -o renders/demo.mp4
```

### Foreground input for custom controls

Use `--foreground` when a visible app requires the system input stream, real button state or keyboard modifiers. This switch **activates the target and uses the shared mouse and keyboard**. It is an explicit command-line option. A plan alone cannot enable it. Choose the correct input path before the first state-changing action.

```powershell
python -B $demo make plan.json --foreground --take takes/02 -o renders/custom.mp4
```

- Keep the intended window on a display, unobstructed. Do not interact with other apps during the take. If Windows denies activation, bring the target to the foreground in the intended recording session and run the command again once the app state is known.
- Hold **F12** to stop. Input also stops on focus loss, unexpected cursor movement or a covered destination. The driver checks the target process, client area and visible hit under the pointer, and checks keyboard focus before typing. It releases its held buttons and keys on interruption. The pointer is restored when it still belongs to the scripted path and the target has focus.
- Foreground input uses the Windows input stream. Apps that filter synthetic input, require specific hardware events or run with incompatible permissions can ignore it. Never bypass input protections. A target may still open a separate window. Verify the destination before continuing.
- A failed action can have changed app state. Inspect first. Do not automatically replay payments, sends or other side effects. Completed takes store capture settings and visual checks in `frames.json`. Interrupted Windows takes with recorded frames leave an `incomplete.json` index for diagnosis.

### Keyboard and pointer controls

- `click` and `drag` accept `button` values `left`, `right` and `middle`. `hold` sets the button-down interval before release or motion. `scroll` uses 120 units per wheel detent.
- `key` supports letters, digits, Enter, Tab, Escape, Backspace, Space, ArrowLeft, ArrowRight, ArrowUp, ArrowDown, PageUp, PageDown, Home, End, Insert, Delete and F1 through F11. Use `hold` for controls that poll key state. Navigation keys carry the extended scan flag.
- With `--foreground`, combine Ctrl, Alt or Shift with an application key, such as `Ctrl+A` or `Shift+ArrowRight`. Use `type` for Unicode text. It sends characters without the clipboard. Click the receiving control first. IME composition and keyboard-only text engines may behave differently.
- If a custom field ignores Unicode packets, use `{"op":"type","text":"Studio 8","textMode":"scancode"}` with `--foreground`. This resolves the whole string against the target window's keyboard layout before typing. It handles unmodified and Shift characters. Use Unicode for characters that require an IME, AltGr or an unavailable layout.
- `expectChange` checks a normalized rectangle [left,top,right,bottom]. Pick a stable region of the **result** that excludes clocks, hover effects and continuous animation. The recorder compares before and after patches, waiting up to `timeout` additional seconds (default 1.5). It stops on a missing change. Confirm the expected meaning visually after export.

## Record manual input

When the app needs a specialist device, use `observe` instead of `steps` for a bounded session. Capture only after the user intends to start. The recorder samples the pointer and primary mouse button while over the selected client. Outside the client, the rendered pointer hides. No keystrokes or audio are logged. Text visible in the window remains in the original frames.

```json
{"kind":"windows","title":"Example Studio","client":[1280,720],"observe":15,"captureFps":45}
```

Run `python -B $demo capture manual.json --take takes/manual`. Trim the recording and add verified `focus` events for interactions missed between samples. See [editing](edit.md) and [plan options](plan.md).

## Hardware test

Aster is an offline chat sample with a hardware-only Direct2D render target. Its transparent, click-through window stays in the background. EasyDemo records the real compositor while window messages drive text entry and clicks. The attachment and both streamed responses are built-in examples. The sample operates entirely locally. Use a Visual Studio Developer PowerShell with MSVC and the Windows SDK. Compiling the fixture is optional for normal use.

```powershell
New-Item -ItemType Directory -Force .\build | Out-Null
cl.exe /nologo /std:c++17 /EHsc /O2 /DUNICODE /D_UNICODE tests\gpu_fixture.cpp /Fo:build\gpu_fixture.obj /Fe:build\gpu_fixture.exe /link /SUBSYSTEM:WINDOWS
Start-Process -FilePath .\build\gpu_fixture.exe -WindowStyle Hidden
Start-Sleep -Seconds 1
python -B scripts/demo.py make assets/windows-gpu.json --take takes/gpu -o renders/gpu.mp4
```

The fixture closes after 60 seconds. Run one copy at a time. The plan opens on an existing conversation about Friday's launch. It enters a follow-up request in the bottom composer, sends the prompt and selects **Make it shorter**. Check the three visual changes in `takes/gpu/frames.json`, then verify that the final reply keeps the Friday launch time and Thursday deadline visible. Use the default window-message path for this test. The unit tests exercise foreground packet creation with a simulated desktop.
