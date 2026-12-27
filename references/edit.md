# Editing and verification

## Load footage

`render` resolves `source` from the directory containing `edit.json`. Give it a take's `frames.json` or an existing video file. Direct video imports default to hiding the synthetic cursor because a pointer may already be visible. When no click data is available, inspect the recording and add `focus` events where the UI actually changes. The renderer does not infer clicks from pixels.

```json
{
  "source":"capture.mp4",
  "size":[1920,1080], "fps":60, "trim":[0.5,9.5], "mute":false,
  "events":[
    {"t":2.2,"kind":"focus","x":0.76,"y":0.31,"zoom":1.65},
    {"t":4.0,"kind":"focus","x":0.50,"y":0.53,"zoom":1.46,"until":5.35}
  ],
  "camera":{"zoom":1.78,"in":0.78,"hold":0.78,"out":0.88,"join":2.95},
  "cursor":{"show":false},
  "style":{"padding":0.069,"radius":0.021,"shadow":0.35,"blur":0.32,
           "background":["#858bcb","#654f92","#f4c7b3"]}
}
```

- `trim` is the source interval [start,end] in seconds. Event `t` and optional `until` use source time. List events in time order. Coordinates are fractions of the source dimensions. `focus` moves the camera, `move` moves the pointer, `click` presses, `up` releases, `drag` identifies the drag endpoint and `hide` hides the pointer. `departure` marks when a scripted move began. Set `mute` to true to remove audio.
- `camera.in` controls the approach, `hold` allows reading time, and `out` controls the return. `join` groups nearby actions. The planner also merges intervals that would overlap. Zoom ranges from 1 to 4. Rapid actions share a wider frame. More distant targets get a pan that arrives with the pointer.
- `cursor` supports `show`, `size` (0.036 of the shorter edge), `smooth` (0.042 seconds), `idle` (fade after 1.65 seconds, 0 to stay visible), `tilt` (up to 5 degrees), `ring` (click feedback, true) and `blur` (0–1 frame of shutter time, default 0.26). Drawing requires actual pointer positions.
- `style.padding` is a fraction of the shorter output edge. `radius` is a fraction of the shorter source edge. `shadow` sets opacity. `blur` integrates camera motion over 0–1 frame of shutter time. `background` accepts one color or an array of three colors. A different aspect ratio adds space around the image. Set `padding` to 0 for a full-bleed presentation at the same aspect ratio.
- `style.masks` contains fixed opaque rectangles such as `[[0.7,0.01,0.98,0.08]]`. Each uses normalized [left,top,right,bottom] before zoom. These masks cover fixed areas in the export. Moving content, audio and source frames still need separate privacy checks.

## Project backgrounds

Put this object at the top of a capture plan or video edit. The top-level setting overrides `style.background`. New captures and direct video imports default to automatic selection. Existing takes with no background setting keep the original gradient.

```json
{
  "background": {
    "mode": "auto",
    "lockPerProject": true,
    "blur": "auto",
    "brightness": "auto"
  }
}
```

- The project is the directory containing the plan or video edit. The first selection is stored in `.easydemo/background.json` there. Use a writable directory per product. Move the lock file aside to start a new selection. The bundled sample plans disable locking so they can run independently.
- Register a directory with `python -B scripts/demo.py wallpapers "path/to/folder"`. The catalog at `~/.easydemo/wallpapers.json` stores filenames and color statistics. The selection includes only stills present at registration that still exist. Repeat registration to update the selection. Supported formats are JPEG, PNG and WebP.
- In auto mode use `choice` to suggest a registered filename for the first take. A saved selection takes priority. Otherwise the CLI matches colors, brightness and detail. Set `lockPerProject` to false to skip the project lock. If a locked local file disappears, reset the selection before continuing.
- Use `"background":{"mode":"fixed","image":"media/studio.jpg","blur":10,"brightness":0.85}` to supply your own local image. Paths resolve relative to the plan or edit. Fixed mode overrides the selection for that take.
- Blur is a Gaussian radius from 0 to 100 at a 1080-pixel short edge. Brightness is a multiplier from 0.1 to 4. Use 0 and 1 respectively for the original appearance. Both settings accept `"auto"`. Explicit numbers override the saved corrections. Camera motion blur uses the separate `style.blur` setting.
- Capture saves the resolved settings in `edit.json` under `style.background` and copies a custom image into the take. The export report records the wallpaper name and actual corrections. Preserve the take directory for rerenders.

### Animated topography

```json
{
  "background": {
    "mode": "topography",
    "theme": "dark",
    "levels": 16,
    "speed": 1,
    "scale": 1,
    "peak": 1,
    "interactive": true
  }
}
```

The terrain rises over the first 1.8 seconds. A spring follows the recorded pointer and raises a hill. Each click creates an outward ripple that fades over 2.6 seconds. The output includes only interactions from the selected interval. Pointer data drives these effects even if you hide the cursor graphic. Use `style.padding` around 0.11 to show the moving margins.

- Choose `dark` or `light`, or omit `theme` to match the toolbars and panels along the edges of the first frame. Override the ink with `lineColor` or supply three `colors` for edge, center and ink. Set `opacity` from 0 to 1.
- Increase `levels` (1–64) to pack lines closer together. Every fifth line is heavier. Increase `scale` (0.25–4) for broader hills. Older `density` values map to 16 times their value in levels.
- Adjust `peak` (0–3) for cursor height. Set `interactive` to false for ambient drift alone. Set `reducedMotion` to true to freeze the background.
- `speed` (0–5) multiplies terrain drift. For a seamless loop, set `intro` to 0, `interactive` to false and `speed` to 1. Render one full `period` (1–300 seconds, default 24). Intro and click timing use seconds independently of drift speed.

## Direct the camera

`camera.curve` defaults to `smooth` for a symmetric ease. Set it to `spring` for a faster approach with a damped finish. The camera settles without overshooting. The click has a small rebound.

With `camera.follow` enabled, the camera can follow a deliberate hover between clicks while ignoring brief transits and typing. Set it to false to ignore hovers.

A click's `frame` can shift the composition toward the result. For example, `{"t":1.9,"kind":"click","x":0.84,"y":0.4,"frame":[0.65,0.4],"zoom":1.7}` includes the UI to the left of the button. The camera can ease back to keep the hotspot visible.

Supplying `shots` replaces automatic camera moves. An empty array gives a wide shot throughout. Manual shot times begin at **zero after trimming**. Include the approach and release in each interval. Use nonoverlapping shots. The camera clamps the center near edges.

```json
{"source":"capture.mp4","shots":[
  {"start":0.8,"end":4.2,"x":0.72,"y":0.44,"zoom":1.8,"in":0.72,"out":0.85}
]}
```

## Check the result

1. Run `python -B scripts/demo.py render takes/01/edit.json -o demo.mp4`. A successful render replaces the named MP4 and its review files. Keep the source path distinct.
2. Review `demo.review.jpg` for legibility, framing, action timing and private content. In `demo.report.json`, `marks` records output time, zoom and projected positions. `offscreen` lists missed attention points, `cursorOffscreenFrames` counts missed synthetic pointer frames and `firstCursorExit` gives the first exit time. `shots` counts camera intervals.
3. For Windows takes the report includes `captureBackend`, `inputBackend` and `verifiedChanges`. The last field lists the times when a watched region changed. Confirm the actual result on the review sheet.
4. Run `ffmpeg -v error -xerror -i demo.mp4 -f null -` to decode the finished file. If motion feels hurried, lengthen the approach or release and align the zoom on related actions. Widen the shot if the result is clipped. Add a `focus` event when the result appears elsewhere. If source frames are missing, try a smaller viewport or capture scale.
