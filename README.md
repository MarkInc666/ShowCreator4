# ShowCreator 4 — v0.33.9

A Python desktop editor for creating spatial pinball LED animations and exporting MPF YAML lightshows. A successor to ShowCreator2023 (BlitzMax).

## Quick start (Windows)

1. Install Python 3.10 or newer, including Tcl/Tk, from [python.org](https://www.python.org/downloads/). Python 3.13 is the locally tested version for this repository baseline.
2. Clone or extract the repository into a writable directory.
3. Double-click `Start_ShowCreator.bat`. It creates `.venv`, installs the dependencies and launches the editor.

First-time installation requires internet access. The launcher has not been independently tested on Windows for this package. If a newer Python version lacks compatible dependency wheels, use a supported Python version instead.

## Manual installation

Windows (Command Prompt):

```bat
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python app.py
```

Linux/macOS:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Tkinter is part of the Python standard library, but some Linux distributions require a separate system Tk package (for example `python3-tk`). MPF, Godot and BlitzMax are not runtime dependencies.

## Autosave and crash recovery

Unsaved committed editor changes are captured every 30 seconds (outside modal dialogs), in the local ShowCreator4 preferences folder, not in Git or the project manifest. Use **Project > Save recovery snapshot now** to capture immediately. On the next launch of the same checkout, choose to recover, discard, or keep the snapshot for later. Recovery restores the working project as unsaved; explicitly save to keep it. Successful project saves, project switches and confirmed exits remove the current snapshot. Recovery references existing monitor, shape and background assets; it is not an asset backup. A second editor window for the same checkout has autosave disabled to avoid collisions. Undo history is not restored. Finish typing a field with Enter or by leaving the field before relying on timed autosave.

## Dependencies

- NumPy: rendering and colour calculations.
- Pillow: shape and background images.
- PyYAML: monitor and show files.

The dependency requirements are in `requirements.txt`. Python and installed packages are not committed to Git.

## Editing workflow

- **Project > New project / Open project:** create or open a project workspace. The included `projects/NBX` folder can be opened directly.
- **Animation / Segment:** load, save, insert or append reusable animations; Shift-click selects a range for saving subsets.
- Edit Start and End poses with graphical handles and RGBA controls. Use presets, pose tools and segment locking.
- Use the timeline to edit timing and the playback controls to preview an animation.
- **Machine:** manage optional machine profile templates, monitor layout, groups and background settings. Group membership may overlap; individual LED visibility and export states are independent.
- **Export:** choose MPF show version, threshold, blend, ending, export speed and comments. Export and play previews the actual YAML.
- **Playback > Open YAML show:** preview existing lightshows without modifying the current animation.
- **Ctrl+S:** save project configuration and working animation. Save Animation separately to update a named animation without saving machine configuration.

## Repository layout

```
app.py                 Tkinter editor
engine.py              Rendering, animation and MPF export
workspace.py           Project asset management
show_player.py         Read-only YAML show playback
requirements.txt       Third-party dependencies
Start_ShowCreator.bat  Windows launcher
test_*.py              Regression tests
tests/fixtures/        Stable legacy monitor test fixture
shapes/                Shared PNG library
segments/              Shared legacy segments
animations/            Shared reusable animations
sets/                  Shared legacy sets (still readable)
shows/                 Original reference YAML shows
monitor.yaml           Default monitor (as supplied)
projects/NBX/          Portable NBX example/working project
```

Projects contain `project.json` and `shapes`, `segments`, `animations`, `sets`, `monitors`, `playfield`, and `shows` subdirectories. The NBX workspace retains the combined shaped monitor, photograph and group definitions. Project paths are relative; required project shapes are copied from the global library. Move or back up the entire folder. Empty project subdirectories are created by the application or retained with `.gitkeep`.

The root monitor is intentionally retained for default startup. Tests use the original 67-light shaped monitor fixture so changing your default machine layout does not break regression expectations. Original root-level YAML shows are retained as reference assets; temporary root `exports/` files are excluded. Project files and project shows are tracked by default for a private repository.

## Tests

After installing dependencies:

```sh
python -m unittest discover -v
```

GitHub Actions is configured to run tests on Windows and Linux using Python 3.13 and 3.14. These are automated regression tests, not interactive GUI or hardware tests.

## Current limitations

- Rendering approximates the original BlitzMax sampling; byte-for-byte rendering parity and real hardware playback require verification.
- YAML player supports concrete RGB/stop lighting commands, not MPF tokens, tags, fades or arbitrary device actions. Use speed 30 for legacy frame-based exports and 1 for real-time MPF shows. The final step defaults to one show-time second unless a duration is supplied.
- Additional procedural effects, additional export formats and standalone executable distribution remain future work.
- Local preferences, custom colour presets and machine profile templates are stored in the user's application settings directory and are not part of this repository.

See [CHANGELOG.md](CHANGELOG.md) for the historical development notes.

## License

ShowCreator 4 is released under the MIT License.

The source code, included shape images, example animations and project assets are available under the same license.

See the [LICENSE](LICENSE) file for details.

## Intermediate keyframes (v0.32)

Select a segment and click **Keyframes…** to add, move, duplicate or delete intermediate poses and edit their incoming easing. Both pose selectors independently choose Start, End or any intermediate keyframe; their arrows navigate in chronological order. Selecting the other editor’s pose exchanges the displayed selections. The upper and lower colour panels follow Pose 1 and Pose 2. Left-click any timeline pose diamond to select Pose 1; right-click to select Pose 2. Gold and cyan identify the respective selections; hover for pose timing. Drag the top or bottom of a bar edge to resize without selecting its diamond. Copy and Swap poses operate on the displayed pair; Reverse reverses the entire segment and easing. The main easing selector still applies to the final interval.

Keyframe positions are relative to segment duration and are sampled at the existing export frame rate. Adding a keyframe to an eased interval can change the motion between samples. Existing projects without intermediate keyframes retain their animation behaviour. Projects saved with the new fields require v0.32 or later to reopen in ShowCreator.

## Built-in help (v0.32.1)

Hover over editor controls for contextual guidance. Open **Help > Tutorial / How to use ShowCreator** or press **F1** for the offline tutorial, also available in [TUTORIAL.txt](TUTORIAL.txt). Help > Hover tooltips toggles hints and remembers the choice between sessions.

## Extended playfield view (v0.32.2)

Zoom from 12.5% to 400% of fit size with Ctrl+wheel or +/−. Shapes remain visible outside the playfield boundary; middle/right drag pans freely. Click Fit to reset. Exported light commands are unchanged.

### Project hierarchy (v0.32.3)

Project > Animation > Segment. The Project navigator lists native `animations/` and legacy `sets/` entries in the active project. Exported shows remain in `shows/`. Save Animation writes the animation component; Save Project also records machine settings and the active animation. Existing projects open unchanged; saving legacy animations creates a native copy. The `.scset` extension and `current_set` manifest field remain for compatibility. Undo history is cleared when switching animations.

### Swap endpoint colours (v0.32.4)
Use **Swap colours** to exchange the two displayed poses’ RGBA without changing geometry, timing, easing or other poses.

### Segment naming
Rename a single unlocked segment using F2 in the segment list, double-click, right-click or the Segment menu. Names are saved with the animation and can be undone. New segments receive an available numbered name.

### Workspace layout

The five main panels are Project, Segments, Segment Properties, Colour / Opacity and Playfield, from left to right. Start and End (or selected keyframe) RGBA controls are stacked vertically in the colour panel. Click the current shape thumbnail / Change image button in Segment Properties to open the image library. Select a shape to apply it and close the picker, or cancel to keep the current shape. Export groups are below the colour pickers and Swap colours button. Scroll the colour panel if needed.

### Animation management
Use the Animation menu to rename, duplicate or delete the current project animation. Duplicate includes current unsaved segment edits; the original saved file is unchanged. Delete requires confirmation and does not remove exported shows or shared assets. Save the project to persist the active selection and other pending project settings.

Playback transport: choose Full animation, Current segment (solo), or Selected segments. Use the six icon buttons for first frame, previous frame, play/pause, stop/edit, next frame and last frame. Play resumes from the paused frame (or restarts at the end). From Edit, stepping shows frame zero first. Manual steps and jumps pause and clamp at the scope boundaries even when Loop is enabled. Select 1× in the Speed dropdown to restore normal speed.

### Application preferences
Window geometry, panel widths, timeline height and playback options are remembered, along with playfield zoom, timeline zoom, ruler units, playback scope and hover tooltips. Use **View > Save application preferences** to save immediately without saving project edits. Normal exit saves preferences automatically. **Reset workspace layout** restores panel widths, automatic timeline height, both zooms and ruler units. Pan resets when switching machines or projects.

### Procedural effects
Use **Effects (n)…** in Segment Properties to add, edit, duplicate, disable or remove effects. Pulse multiplies keyframed opacity, Flash gates opacity, Spin adds rotation (positive clockwise, negative counterclockwise), and Scale pulse multiplies both scale axes. Cycles and turns are relative to segment duration. Effects stack without modifying keyframes. Use Update selected to commit parameter edits to the list, then OK; Cancel discards the draft. Play or step through the animation to see effects. Editing handles show the original poses. Effects freeze at the evaluated start/end during delay/hold and reverse with Reverse animation. Projects containing advanced timing require v0.33.5 or newer. Colour cycle replaces hue and sets saturation while preserving the interpolated HSV value and opacity. Horizontal and vertical oscillation add sinusoidal offsets in playfield coordinate units (positive Y is down). Circular movement adds a circular offset around the interpolated position, starting to its right; positive turns are clockwise. Wiggle adds a sinusoidal rotation offset. Distances and angles are peak offsets, not peak-to-peak ranges. Effects are evaluated in list order.

Project navigator: shows the project, machine, LED count and saved animation count. Click a saved animation to switch; use F2 or double-click to rename and right-click for management. Keyboard users can select a row and press Enter to open it. The details column shows segment count and scheduled duration (excluding any optional final output frame). An asterisk marks pending changes. Use + to name and create a new empty animation immediately, Copy to duplicate, − to delete, and Save to save the current animation. View > Project panel or the toolbar toggle hides/shows the navigator; the current docking layout is saved. Project settings and the animation library are available in the navigator and menus.

### Advanced effect timing
Each effect has a start and end percentage (default 0–100%). Outside that inclusive window the effect is inactive, so transitions may be abrupt. Cycles and turns are relative to the selected window. Phase offset is in degrees (90 = quarter cycle); Spin adds the offset to rotation and Colour cycle adds it to starting hue. Reverse effect time mirrors the window and its progression. Repeat and Ping-pong remap keyframe time within the selected window without extending duration. Passes count single traversals: 2 Ping-pong passes go forward then back. Other effects retain independent clocks. Multiple time-remapping effects compose in list order before other effects. The original poses and keyframes remain unchanged.


### Configurable workspace
Use **View → Panels** to hide or restore any of the eight editor panels. Drag a blue panel title bar toward an edge of another panel to split horizontally or vertically, or drop in its centre to create a tab group. A blue indicator previews the destination. Click a tab to select it; drag a tab to move it out of its group. Drag a splitter to preview a size change, then release to apply it. The Timeline docks like any other panel. The × button hides the active panel. The split tree, sizes, visibility and active tabs are stored in local application preferences when saved or on normal exit, independently of projects. **Reset workspace layout** restores defaults. Shape selection remains a modal picker; floating windows are not yet supported.
