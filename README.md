<p align="center">
  <img src="assets/easydemo-large.png" width="144" height="144" alt="EasyDemo icon">
</p>

<h1 align="center">EasyDemo</h1>

<p align="center"><strong>Turn app workflows into polished software demos.</strong></p>

<p align="center">
  <a href="#install-the-agent-skill">Install Skill</a> · <a href="#quick-start">Quick start</a> · <a href="#sample-demos">Sample demos</a> · <a href="#further-reading">Documentation</a>
</p>

<p align="center">
  <img src="assets/demos/aster.gif" width="960" height="540" alt="EasyDemo records Aster drafting and shortening a launch update with auto zoom and an animated topography background">
</p>

<p align="center"><sub>Aster · Dark chat interface, cursor feedback and a slowly drifting topography background.</sub></p>

EasyDemo is a local CLI and [Agent Skill](SKILL.md) for recording and editing real app workflows. Capture a Windows window or a web app, or start with an existing recording. EasyDemo can zoom into an action, hold the view so the result stays readable and pull back for context. It exports an H.264 MP4 and keeps the take editable for another cut.

**Windows desktop capture** · **Browser capture** · **Python 3.10+** · **FFmpeg**

## Install the agent skill

From your project directory, run the [Skills CLI](https://github.com/vercel-labs/skills) with Node.js and npm available.

```sh
npx skills add Riyoway/EasyDemo
```

Use the following command to select Codex automatically.

```sh
npx skills add Riyoway/EasyDemo --skill easy-demo --agent codex -y
```

Add `-g` to install for your user account across projects. Recording requires [Python and FFmpeg](references/setup.md#dependencies). Once the skill is available, try this prompt.

> Use $easy-demo to show how to change the poster palette and preview the result in a silent 12-second MP4.

## Quick start

Install Python 3.10 or later and add FFmpeg with libx264 and ffprobe to PATH. From the repository root, install the dependencies and record the Fieldwork sample. It runs locally in Chromium.

```sh
python -m pip install -r requirements.txt
python -m playwright install chromium
python -B scripts/demo.py doctor
python -B scripts/demo.py make assets/web.json --take takes/board -o renders/board.mp4
```

Open `renders/board.mp4` and `renders/board.review.jpg`. The matching `board.report.json` records the frame count, cursor visibility and background settings. Adjust the framing or trim in `takes/board/edit.json`, then render again from the same take.

```sh
python -B scripts/demo.py render takes/board/edit.json --size 1920 1080 --fps 60 -o renders/board-hd.mp4
```

## Sample demos

**Aster** is the chat shown above. The demo sends a prompt, waits for a draft and shortens it. Its Direct2D window renders scripted replies locally. See the [Windows GPU setup](references/windows.md#hardware-test).

### Contour

Change the poster palette, select a composition and open the full canvas preview. See the [Windows desktop example](references/setup.md#windows-desktop-example).

<img src="assets/demos/contour.gif" width="768" height="432" alt="Contour changes the Pacifica poster to the Blue hour palette, selects a new composition and opens Preview">

### Fieldwork

Add a task, mark it complete and watch the project count update. See the [browser example](references/setup.md#browser-example).

<img src="assets/demos/fieldwork.gif" width="832" height="468" alt="Fieldwork adds Review the final cut, checks it off and shows five of eight tasks complete">

## Capture and editing

| Source | Workflow |
| --- | --- |
| Windows desktop | Identify the target by window title or HWND. Follow the [Windows capture guide](references/windows.md) for GPU capture and foreground input. |
| Web app | Record an isolated Chromium session. Use [selectors and visible-state checks](references/plan.md) to drive the workflow. |
| Existing recording | [Trim and reframe the source](references/edit.md) and choose whether to keep its audio. |

Choose a solid color, gradient or local wallpaper for the stage. Use `{"background":{"mode":"topography"}}` for slowly drifting contours that stay anchored to the output frame during zooms. The [background guide](references/edit.md#project-backgrounds) covers theme matching, wallpaper selection and custom settings.

## Further reading

- [Setup and working examples](references/setup.md)
- [Capture plan format](references/plan.md)
- [Camera, cursor and editing controls](references/edit.md)
- [Windows capture and input](references/windows.md)
- [Evaluation prompts](evals/evals.json)

Run `python -B -m unittest discover -s tests -v` to check the camera, capture pipeline and input guards.
