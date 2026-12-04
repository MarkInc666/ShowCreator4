# ShowCreator 4 — v0.30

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

## Dependencies

- NumPy: rendering and colour calculations.
- Pillow: shape and background images.
- PyYAML: monitor and show files.

The dependency requirements are in `requirements.txt`. Python and installed packages are not committed to Git.

## Editing workflow

- **File > New project / Open project:** create or open a project workspace. The included `projects/NBX` folder can be opened directly.
- **Set / Segment:** load, save, insert or append reusable animations; Shift-click selects a range for saving subsets.
- Edit Start and End poses with graphical handles and RGBA controls. Use presets, pose tools and segment locking.
- Use the timeline to edit timing and the playback controls to preview an animation.
- **Machine:** manage optional machine profile templates, monitor layout, groups and background settings. Group membership may overlap; individual LED visibility and export states are independent.
- **Export:** choose MPF show version, threshold, blend, ending, export speed and comments. Export and play previews the actual YAML.
- **Playback > Open YAML show:** preview existing lightshows without modifying the current animation.
- **Ctrl+S:** save project configuration and working animation. Save Set separately to update a named reusable set.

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
sets/                  Shared legacy sets
shows/                 Original reference YAML shows
monitor.yaml           Default monitor (as supplied)
projects/NBX/          Portable NBX example/working project
```

Projects contain `project.json` and `shapes`, `segments`, `sets`, `monitors`, `playfield`, and `shows` subdirectories. The NBX workspace retains the combined shaped monitor, photograph and group definitions. Project paths are relative; required project shapes are copied from the global library. Move or back up the entire folder. Empty project subdirectories are created by the application or retained with `.gitkeep`.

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
- Multiple keyframes, procedural effects, additional export formats and standalone executable distribution remain future work.
- Local preferences, custom colour presets and machine profile templates are stored in the user's application settings directory and are not part of this repository.

See [CHANGELOG.md](CHANGELOG.md) for the historical development notes.

## Repository use and licensing

This package is prepared for a private repository. No open-source license has been selected. Verify rights to distribute the legacy shapes, example shows, machine layouts and artwork before making the repository public.
