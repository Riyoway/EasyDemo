# Setup and samples

Run examples from the EasyDemo directory. Set `$demo = (Resolve-Path ./scripts/demo.py).Path` in PowerShell if using the shorter commands in the skill.

## Dependencies

Use Python 3.10 or newer, Pillow, NumPy, FFmpeg with the libx264 encoder and ffprobe. Put FFmpeg and ffprobe on PATH. Only browser recording requires Playwright and its Chromium installation. GPU recording requires a Windows FFmpeg build whose `gfxcapture` filter accepts an explicit `hwnd`.

```sh
python -B scripts/demo.py doctor
```

The check detects executables, modules and FFmpeg features. Verify the selected app with `inspect` before a take. Use a project virtual environment if dependencies are missing. These PowerShell commands keep packages local.

```powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install "Pillow>=10" "numpy>=1.24"
# Add the following for browser capture.
& $py -m pip install -r requirements.txt
& $py -m playwright install chromium
```

Use `& $py` in place of `python` below if that environment is inactive. On macOS and Linux, use `.venv/bin/python`. Web capture and editing work independently of Windows modules.

## Windows desktop example

The sample is an offscreen Windows Forms app with a unique title. It runs without activating the user's desktop and closes after 90 seconds. Run it where local PowerShell scripts are permitted.

```powershell
$sample = (Resolve-Path ./assets/PosterStudio.ps1).Path
Start-Process -FilePath powershell.exe -WindowStyle Hidden -ArgumentList @('-NoProfile','-STA','-File',('"' + $sample + '"'),'-TimeoutSeconds','90')
Start-Sleep -Seconds 3
python -B scripts/demo.py make assets/windows.json --take takes/poster -o renders/poster.mp4
```

The Contour plan selects Blue hour, switches to the second composition and opens the full poster preview. Try [Aster](windows.md#hardware-test) for a GPU-rendered chat with scripted responses and animated topography.

## Browser example

The local Fieldwork project list adds a production task and marks it complete. Check that the new row has a checked box and the project shows five completed tasks out of eight. The sample runs offline.

```sh
python -B scripts/demo.py make assets/web.json --take takes/board -o renders/board.mp4
```

## Rerender and test

```sh
python -B scripts/demo.py render takes/board/edit.json --size 1920 1080 --fps 60 -o renders/board-hd.mp4
python -B -m unittest discover -s tests
```

Keep each new take in an empty directory. Relative source paths in a plan or edit resolve from the JSON file. Preserve the take folder and its frames together.
