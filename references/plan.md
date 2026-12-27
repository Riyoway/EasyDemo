# Capture plans

`make` and `capture` read UTF-8 JSON. Resolve relative paths from the plan file. See [the working browser plan](../assets/web.json) or [the Windows guide](windows.md).

```json
{
  "kind":"web", "url":"http://localhost:3000/", "viewport":[1440,810], "scale":1.5,
  "ready":"#search", "captureFps":24, "intro":1.1, "outro":2.4, "start":[0.42,0.60],
  "steps":[
    {"op":"click","selector":"#search","after":0.12},
    {"op":"type","text":"Berlin","interval":0.095,"after":0.3},
    {"op":"key","key":"Enter","after":0.6},
    {"op":"expect","selector":"[data-result]"},
    {"op":"focus","at":[0.52,0.52],"zoom":1.42,"after":0.9}
  ],
  "edit":{"size":[1920,1080],"fps":60,"camera":{"zoom":1.72}}
}
```

Web capture uses a fresh Chromium page. Set `url` to an HTTP(S) URL or local HTML path. `viewport` uses CSS pixels. `scale` ranges from 1 to 3. Larger captures may take longer. `ready` waits for an element before recording. The session starts without the user's cookies or saved logins. Keep the workflow on one page.

### Browser theme

Set `"colorScheme":"dark"` or `"colorScheme":"light"` at the top of the web plan to control the browser's color preference. When omitted, EasyDemo infers the preference from a selected wallpaper, project lock, solid color, gradient or explicit topography theme. Apps with their own theme selector may need a separate in-app selection. Verify the opening screen before recording.

## Actions

Times are seconds. Points are [x,y] fractions of the source image from the upper left to the lower right. `start` sets the initial cursor position. `intro` and `outro` set the time before and after the steps. `captureFps` limits source sampling to 1–60 Hz and defaults to 40 on Windows or 24 in the browser. The actual rate depends on the app and available resources. Camera and cursor motion are evaluated separately at the output frame rate.

| op | Behavior |
| --- | --- |
| move | Follow an eased arc to `at`. In the browser, substitute a unique `selector`. Set `travel` to change the move duration. |
| click | Move to the target, settle for `settle` seconds (default 0.13), then press. `button` accepts left, right or middle. `hold` defaults to 0.082 seconds. `zoom` sets magnification. A value of 1 skips starting a zoom on that click. `frame` sets the desired center separately. |
| drag | Start like a click, hold the selected button, move to `to` over `seconds` (default 0.78), then release. |
| type | Click an input first. Enter `text` character by character with a variable delay around `interval` (default 0.081 seconds). The camera holds until typing finishes. On Windows, `textMode` defaults to `unicode`. Choose `scancode` for custom keyboard handlers in foreground mode. |
| key | Use `key` for a key or chord supported by the backend. Windows supports `hold` in seconds and foreground shortcuts. See [Windows keys](windows.md#keyboard-and-pointer-controls). |
| scroll | Positive `dy` scrolls down. Web uses pixels. On Windows, 120 units represent a wheel detent. Set `seconds` to change the default 0.64-second duration. Move over the scrollable area first. |
| wait | Continue capturing for `seconds`. |
| expect | Web only. Wait for a visible `selector`. Add a short `wait` first to capture any loading animation. For Windows, add `expectChange` to the action itself. |
| focus | Reframe around `at` without sending input. `zoom` defaults to 1.78. Use `after` to give the audience reading time. |

`after` adds time following any step. It defaults to 0.52 seconds for click, drag, type, key and scroll, and zero for other actions. Browser targets need to be unique, visible, in the viewport and unobstructed. Scroll first when necessary.

For a wide input, the text may appear far from the click. Use `{"op":"click","selector":"#search","frame":[0.42,0.50],"zoom":1.7}` to keep the start of the field and heading in view. Check both left-to-right and right-to-left layouts in the actual product.

Put [editing options](edit.md) in `edit`. Capture generates `source` and `events`. Use non-sensitive demo text because the plan and frame images contain the typed content.
