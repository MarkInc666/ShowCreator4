## v0.33.9 — Dock dragging and title bar contrast

- Capture the pointer during panel and tab dragging; handle motion and release at the toplevel as a fallback.
- Defer workspace remapping while dragging and release capture on cancellation.
- Use contrasting blue title bars and tabs, with a lighter active tab and a visible drag handle.
- Add regression coverage for dragging through a queued layout refresh.

## v0.33.8 — Drag-and-drop and tabbed docking

- Replace positioning menus with draggable title bars and tabs, with blue docking indicators.
- Dock any of the eight panels on any edge or group them as tabs; Timeline is no longer restricted to the top or bottom.
- Persist the split tree, splitter ratios, active tabs and visibility; migrate existing column layouts.
- Use a common widget parent and explicit positioning to avoid nested container stacking issues.
- Preserve existing editor widgets and animation state. Floating windows and dockable Shape Library are deferred.
- Add model and GUI docking regression tests.

## v0.33.7 — Workspace panel visibility fix

- Raise panel widgets above their docking columns so controls remain visible and interactive after startup and layout changes.
- Add a GUI stacking regression test.

## v0.33.6 — Configurable workspace
- Independent visibility and menu-driven positioning for eight editor panels.
- Separate Playback and Export Groups panels, resizable horizontal columns and vertical stacks.
- Timeline docks above or below the workspace; persist panel positions, sizes and visibility in application preferences.
- Preserve live widgets and editing state during layout changes; reset or show all panels from View.
- Six new layout model regression tests.

## v0.33.5 — Advanced effect timing
- Add per-effect start/end percentages and phase offsets.
- Add Repeat and Ping-pong keyframe time remapping without changing segment duration.
- Preserve legacy defaults, reversal and shared preview/export.

## v0.33.4 — Shape picker focus
- Preserve the selected segment(s), active pose, pose choices and keyboard focus when choosing or cancelling a shape image.

## v0.33.3 — Colour and movement effects
- Add Colour cycle, Horizontal oscillation, Vertical oscillation, Circular movement and Wiggle effects with validated parameters.
- Preserve non-destructive keyframes, reversal, shared preview/export and MPF-only output.

## v0.33.2 — Named new animations
- Prompt for a unique animation name when creating an animation from the navigator or menu; save an empty component immediately and select it.
- Protect existing native and legacy names and retain save/discard/cancel handling.

## v0.33.1 — Project navigator
- Add collapsible left-side project details and animation list with segment counts, scheduled duration, unsaved markers and management actions.
- Remember navigator visibility and separate panel widths; retain legacy animation support and existing save/discard prompts.

## v0.33.0 — Procedural effects
- Add non-destructive Pulse, Flash, Spin and Scale pulse effects per segment, with independently enabled stacked effects.
- Add modal effect management, FX markers, shared playback/export evaluation and reversal support.
- Preserve existing keyframes, timing and MPF export structure.

## v0.32.18 — Persistent application preferences
- Remember playfield and timeline zoom, ruler units, playback scope and hover tooltips.
- Save preferences on demand and reset workspace zoom and timeline defaults.

## v0.32.17 — Compact playback transport
- Six icon buttons, shared playback scope, play/pause resume, and first/last frame jumps. Remove redundant speed reset button.

## v0.32.16 — Frame stepping
- Add forward and backward single-frame preview controls. Preserve preview scope and clamp at timeline boundaries.

## v0.32.15 — Timing and lock toggle
- Frame and second timing inputs, frame-aware playback and timeline ruler.
- Lock toggle in the Segment Properties header.

## v0.32.14 — Export groups layout

- Move Export groups below the colour pickers and Swap colours, leaving playback and segment controls on the left. Make the colour column vertically scrollable.

## v0.32.13 — Follow previous timing

- Follow the preceding enabled segment in list order, not the latest end of all earlier segments.
- Preserve overall duration and use the same timing for copied subsets. Existing linked animations may change timing.

## v0.32.12 — Animation management

- Rename, duplicate and delete the current project animation.
- Repair saved manifest references on rename/delete; retain exported shows and assets.

## v0.32.11 — Direct timeline pose selection

- Left-click diamonds for Pose 1; right-click for Pose 2.
- Gold and cyan identify the editors, timeline markers and playfield outlines.
- Hover over a diamond for pose name and timing.

## v0.32.10 — Timeline pose diamonds

- Add selectable Start and End diamonds to every enabled segment.
- Preserve edge resizing above and below the diamonds; highlight both selected poses.

## v0.32.9 — Independent pose selectors

- Select any two distinct poses, with synchronized colour controls and playfield outlines.
- Copy and swap selected poses or colours independently of full animation reversal.
- Timeline keyframe clicks target the active editor.

## v0.32.8 — Vertical colour panel

- Move Start and End/keyframe RGBA controls to a dedicated vertical panel between Segment Properties and Playfield.
- Move Swap colours into the colour panel; retain pose tools and existing colour behavior.
- Remember four-panel layout widths; ignore older three-panel widths.

## v0.32.7 — Timeline endpoint

- Scrub through the full duration, holding the last rendered frame at the endpoint without adding an export frame.
- Drag the timeline ruler to scrub continuously. Non-looping preview stops at the duration endpoint.

## v0.32.6 — Workspace cleanup

- Arrange Segments, Segment Properties and Playfield left to right.
- Move shape selection to an on-demand picker with a current shape thumbnail.
- Retain export group controls in the segment column. Remove the redundant rename button.
- Ignore obsolete four-panel sash preferences.

## v0.32.5 — Segment naming
- Add explicit Rename segment button, menu, F2 and double-click; new segments receive numbered names.
- Keep names in existing project/component format and support undo.

## v0.32.4 — Swap endpoint colours
- Add an undoable Start/End RGBA-only swap to the pose toolbar and Segment menu. Intermediate keyframes and geometry remain unchanged.

## v0.32.3 — Project / animation / segment hierarchy

- Project and Animation menus, active animation selector and hierarchy labels.
- Separate Save Animation and Save Animation As; Save Project persists the current animation and machine settings.
- New `animations/` directories; legacy `sets/` remain readable.
- Save/discard/cancel on animation switching, immediate recovery snapshot refresh, and independent animation copies.
- Updated tutorial, tooltips and regression tests.

# ShowCreator 4 — Development history

Historical release notes retained from the original README. Earlier descriptions may have been superseded by later releases.

## v0.32.2 — Extended playfield view

- Zoom below fit size to 12.5%, render shapes outside the playfield, and pan freely. Fit resets the view. No changes to animation or export geometry.

## v0.32.1 — Contextual help

- Added delayed hover tooltips, an offline tutorial viewer (F1), and a session tooltip toggle.

## v0.32 — intermediate keyframes

- Optional intermediate poses with relative timing and per-interval easing.
- Keyframe management, timeline diamonds and editing through existing pose controls.
- Shared preview/export interpolation; reverse and mirror support all poses.
- Project, component and recovery serialization retain keyframes.

## v0.31 — autosave and recovery

- Capture unsaved working projects every 30 seconds and on demand, with atomic local snapshots.
- Restore project, animation, selected segment, background and set baseline after an interrupted session.
- Prompt on startup to recover, discard or defer; never replace the saved manifest automatically.
- Keep recovery outside the repository and prevent concurrent writers for the same checkout.

## Repository baseline (v0.30)

- Added repository documentation, Git exclusions and automated regression-test workflow.
- Isolated the legacy monitor test fixture from the application default monitor.
- Removed redundant root-level NBX monitor/image copies and temporary exports.
- No application or rendering changes.

## v0.3 — graphical shape controls

Select a segment and click Edit, then choose Start or End. Drag inside the
rotated bounding box to move the shape. Drag a square corner or side handle
to resize about its centre; hold Shift to preserve proportions. Drag the round
handle to rotate. Mouse wheel scales; Shift+wheel rotates by five degrees.
With canvas focus, arrow keys move one legacy pixel, Shift+arrow ten pixels.
Start handles are green, End handles orange. Toggle Path to show the connection
between centres. Each drag is one undo operation. The property fields update live.
Handles remain visible in Edit mode even if the Shape overlay is disabled.
Very large shapes may have handles outside the canvas; use the wheel to shrink.

## v0.4 — preview speed

Choose 0.25×, 0.5×, 0.75×, 1×, 1.5×, 2×, 3× or 4× using Preview speed below the transport controls. Change speed during playback without restarting or jumping. Reset to 1× restores normal speed. The timeline and duration display remain in original show time; speed is preview-only and does not change project data or YAML exports. The setting persists while the editor is open and defaults to 1× on launch. Play set still restarts from the beginning.

## v0.5 — export speed

Choose Export speed in Output Settings independently of Preview speed. The same eight multipliers are available (0.25×–4×). Export divides each relative time offset by this multiplier, preserving every original light change and the initial state. Keep the existing MPF playback speed of 30 for the legacy timing convention; the exported offsets already incorporate the chosen multiplier. JSON projects save export speed; older projects default to 1×. New projects and legacy imports retain the current export setting. Fractional relative offsets are emitted as YAML strings. No segment durations or preview settings are changed.

## v0.6 — monitor insert geometry

The preview now uses monitor.yaml shape, size and rotation, with the original BlitzMax polygon geometry, size ×16 and rotation +270° convention. Supported shapes: CIRCLE, DIAMOND, RECTANGLE, FLIPPER, SQUARE, TRIANGLE and ARROW (legacy square geometry). Unknown shapes fall back to circles. Missing size uses device_size or 0.05; missing rotation uses zero. Sampling centres and YAML exports are unchanged.

## v0.7 — arrow inserts

ARROW now renders as a seven-point polygon with a narrow shaft (40% of head width) and triangular head (40% of total length). At monitor rotation zero it points up. Existing monitor size and rotation conventions apply; sampling and export are unchanged.

## v0.8 — shape library spacing

The shape library uses a dedicated row height of at least 42 pixels for its 32-pixel thumbnails, with extra spacing at higher display scaling. A vertical scrollbar provides access to all shapes. No changes to animation or export.

## v0.9 — modal output settings

Open Output settings… from the toolbar. Mode, blend, show version, threshold and export speed are edited in a modal dialog. OK applies all changes as one undo operation; Cancel, Escape or closing the dialog discards them. Threshold must be a whole number from 0 to 255. Playback pauses when opening the dialog. Project saving and export use the committed settings.

## v0.10 — RGB sliders and colour swatch

The selected Start or End pose has three coloured 0–255 sliders, exact numeric entry fields, a combined colour swatch and hexadecimal readout. Drag or click a gradient to change the corresponding channel live; with slider focus use Left/Right for one unit or Shift+Left/Right for ten. Each drag is one undo operation. The existing colour picker is retained. Project and export formats are unchanged.

## v0.11
- Project/set filename is displayed above the preview and in the window title; an asterisk indicates unsaved edits. Save and Export dialogs suggest that name.
- Output settings → Last frame: Match mode (legacy default), Blank (all lights 000000), Transparent (all lights stop). Explicit options write every light on the final frame independently of output mode. Saved with JSON projects.

## v0.12
- Output settings → Last frame: None (new projects), Blank, Transparent. None adds no reset frame to preview or export; Blank and Transparent add one frame. Transparent preview shows unfilled dashed insert outlines (underlying machine lighting is not simulated).
- Legacy text sets retain a blank ending. Older JSON projects with Match mode or no ending setting migrate to Blank, or Transparent if their output mode was Transparent.
- Preview looping explicitly presents the selected ending frame even if a slow render would otherwise skip it. Timeline and scrub range reflect the frame count. Export speed remains independent.

## v0.13 — compact colour controls and segment navigation
- The colour swatch, HEX readout and Choose colour button share one row.
- Previous/next segment buttons above Shape colour select adjacent segments without reordering them. The position indicator shows the selected segment and total; buttons disable at the ends. Navigation preserves the selected Start/End pose and enters edit mode.

### v0.14
Segment navigation now sits directly below the SEGMENT PROPERTIES heading, with solid left/right triangle buttons. Navigation behavior is unchanged.

### v0.15 — resizable timeline
Drag the horizontal divider above TIMELINE to adjust the panel height. Double-click the divider or click Fit tracks to return to automatic sizing (up to 300 pixels; scroll for remaining tracks). All segments appear in order, including disabled segments marked [off]. Scroll with the wheel or scrollbar; the time ruler remains visible. Click a track name to select it, or click the time area to scrub. Segment navigation reveals the selected track. Manually chosen height is saved on normal exit in the user's ShowCreator4/layout.json preferences (APPDATA on Windows, ~/.config otherwise), not in the animation project. No engine or export changes.

### v0.16 — sparse export
Start from an inactive comparison baseline, emit only changes, and restrict optional ending resets to lights affected by the show. Empty steps preserve timing without a lights/leds mapping. Version 4 uses leds to match the supplied legacy example. None does not add a reset; for seamless looping ensure the animation returns to its intended initial state.

### v0.17 — Legacy export formatting

All RGB hex values are explicitly single-quoted; `stop` remains unquoted. Sparse output and render sampling are unchanged. For `ball_locked.txt`, Last frame None exports 42 elapsed frame intervals at 1× (matching the original reference); Blank and Transparent intentionally add one interval. Imported legacy sets default to Blank; select None to match the reference timing.

## v0.19 — Interactive timeline

- Drag a coloured bar to change its delay; drag either edge to resize its duration (minimum one frame). All timing edits snap to legacy 33 ms frame boundaries. Follow previous remains enabled when moving linked segments; their start cannot precede their dependency. Later linked segments update automatically.
- Drag a track name up/down to reorder; this can change dependent timing. Click a track name or bar to select it. Click the ruler or empty timeline space to scrub.
- Zoom 1×–16× and use the horizontal scrollbar to pan; track labels stay fixed. Zoom is session-only. Use higher zoom for very short segments.
- Copy/Paste in the timeline header duplicates the selected segment, including its poses and timing, after the current selection. Clipboard is internal to the current session.
- Timing drags and reorders support undo/redo. The existing export engine is unchanged.

## v0.20 — Pose tools and solo preview

Use Pose tools below the RGB controls to copy Start to End or End to Start, reverse the endpoints (including reversing Ease in/out direction), or mirror the current pose or both endpoints across the playfield center. Mirroring also reflects the image using signed scale. Each change supports undo/redo. Timing and hold flags are unchanged.

Play solo previews just the selected segment's active duration, even if disabled, without its delay, dependencies, holds or project ending frame. Preview speed, loop and pause still work. Play set restores full playback; Edit or selecting another segment exits solo. Solo never changes the saved project or export.

### v0.21 — Light groups and export metadata

* Light groups… opens a modal editor. Default patterns are Inserts (`rgb_*`), GI (`*gi_*`) and Flashers (`*flasher*`); Other contains unmatched lights. Patterns can overlap; see v0.23 for updated toggle semantics. Double-click the Visible or Export enabled columns to toggle. Hidden lights are not drawn; disabled visible lights have dashed outlines and are omitted from all exported steps, including resets.
* Use New group, enter a name and comma-separated wildcard patterns, optionally select individual lights (Ctrl/Shift for multiple), then Add / update group. Filter by name to find lights. OK saves definitions to `<monitor stem>.groups.json` alongside the monitor and saves the project-specific snapshot and states in the project when you save it. Cancel discards changes. New projects use the monitor sidecar; existing saved projects retain their snapshot. Group edits are undoable in the project, but undo does not rewrite the shared sidecar.
* Output settings includes optional version, export timestamp, project name, frame statistics and group comments. User comments can span multiple lines and are saved with the project. Save as defaults remembers metadata switches, not the comment. New and legacy projects default to metadata enabled; older JSON projects retain comment-free export unless enabled. The version header remains first and all comments are YAML-safe. Duration assumes playback at MPF speed 30.
* Existing timing, sparse output, colour sampling, threshold, and show versions are unchanged. Tested with 16 automated engine tests and virtual desktop dialog startup; Windows and physical machine testing pending.

## v0.22 widescreen layout
Four adjustable columns: segments/playback, shape thumbnails and export groups, playfield, and simultaneous Start/End properties. Use the radio button in either pose panel to select graphical handles; RGB sliders also select their endpoint. Direct copy and swap buttons are available. Panel divider positions are saved in settings.json. Shape grid reflows with width. Export group checkboxes change export inclusion, not visibility; use Manage for visibility. A wide display (1500×850 or larger) is recommended; narrow or short windows may clip controls. Export metadata reports v0.22; rendering and export logic unchanged.

## v0.23 overlapping light groups
Group actions now set each member light directly; last action wins. Mixed groups show partial state; clicking a mixed group enables all members. Visibility and export inclusion are independent. Existing project group states migrate to per-light states preserving the previous effective result. Group renames and membership edits do not alter light states. Individual selection buttons in Manage set visibility or export state without changing group definitions unless Add / update group is clicked. Metadata reports mixed and empty groups separately.

## v0.24 playfield view

* **Background…** loads a cropped top-down photograph (PNG, JPEG, BMP, WebP or TIFF). It fills the monitor's 350 × 700 logical playfield rectangle; crop the image to match the monitor layout beforehand. The image is for reference only and never affects LED sampling or exported show data.
* Adjust brightness and opacity independently, hide the image temporarily, or remove it. The dialog previews changes live; Cancel restores the previous settings. Image paths and display settings are remembered per monitor in the application settings. Keep the image file at its original path; it is not embedded in projects.
* Ctrl + mouse wheel zooms around the pointer, or use +/− above the playfield. Zoom ranges from 100% to 400% of fit size. Middle- or right-button drag pans; click the Fit percentage button to reset zoom and pan. Ordinary wheel and Shift + wheel retain shape scaling and rotation. View zoom and pan are session-only and reset on monitor changes.
* Hover a visible LED to see its name, group memberships and export state below the playfield. The shape overlay is composited over the photograph, while LED colours and geometry remain drawn independently. The visible viewport alone is rendered at high zoom to limit memory use.
* Export metadata reports v0.24. No export or animation calculation changes.

## v0.25 — Reusable animation components

- Files menu: New set, Open set, Save set, Save selection as set, Save segment, Load segment/set, Replace selected segment, Save project as. Native `.scseg` and `.scset` files contain JSON animation data only, not machine-specific settings. Existing JSON projects and legacy TXT imports remain supported.
- Segment list: click a row, Shift-click a range, Ctrl-click individual rows, Ctrl+A selects all. Selection menu offers save, copy/paste, play selection and enable/disable. Duplicate, Remove and Move buttons operate on the selection. Pose controls still edit the active segment only.
- Saving a subset prompts whether to rebase to zero or preserve original frame timing. Subsets flatten follow-previous timing to explicit delays, so dependencies outside the selection cannot break the saved effect. Full-set saves preserve original dependencies. Copy/paste uses rebased timing.
- Load components by replacing the current set, appending after the current animation, inserting at the selected segment's end or at the playhead, or overlaying at time zero. Inserting after a selection preserves existing absolute timing (converts existing follow-previous dependencies to explicit delays); it does not push later effects forward. Replacement via the Files menu keeps the current project's machine/output settings and save path. Opening a native set via Open set/project starts an untitled project identity named after the set.
- Native set saves use a file picker each time; they do not mark a complete project saved. Recent-file menu and machine profiles remain future work. Background settings remain monitor-specific application preferences.
- Verification: 18 automated engine tests and Linux virtual-display smoke checks for range selection, duplicate/remove, selection preview, copy, enable/disable, append/insert timing and undo. Windows interaction remains untested.

## v0.26 — Machine profiles and menus

The native menu bar separates File, Edit, Segment, Set, Machine, View, Playback, Export and Help. Common actions remain on the shortcut toolbar and editing panels. Right-click a segment to access selection actions. File > Recent projects remembers up to ten JSON projects.

To create a profile, load the desired monitor, configure light groups, background and output settings, then choose Machine > Save current machine as profile. Switch using the Machine menu or toolbar selector. Switching retains animation segments but initializes light states for the new machine and applies its output defaults. Use Update current profile to capture changed defaults and group definitions. Background preferences are stored per profile. Manage machine profiles supports rename, duplicate, delete and load. Profiles are stored locally in settings.json and reference external monitor/image files; they are not portable bundles. Renaming/deleting does not rewrite existing saved projects. Projects retain their machine name and monitor path. Existing project files without a machine field remain readable.

### v0.27 — Project-oriented workspace

The top toolbar now contains Undo, Redo, Export MPF and read-only project and machine labels. File > New project asks for a machine profile or custom monitor; File > Open project opens JSON projects only. Use Set or Segment menus for reusable and legacy animation files. Ctrl+S saves the project. File > Project settings allows an exceptional machine change after confirmation; it retains animation segments but resets light states and applies machine output defaults. The machine profile manager no longer offers a direct switch command. Save current as profile and associate explicitly attaches a new profile to the project. New set now clears the animation within the current project (undoable), without discarding its filename or machine association. Existing JSON projects retain their recorded monitor and machine; machine profiles and background files remain local references. Colour presets and segment locking are deferred.

## v0.28 — portable project workspaces and opacity

File → New project creates `projects/<name>/project.json` and the `shapes`,
`segments`, `sets`, `monitors`, `playfield`, and `shows` subfolders. Open project
selects the project folder; select a folder containing an older JSON project to
choose its standalone file. File → Save project (or Ctrl+S) saves the workspace
and current animation snapshot. Save project as duplicates an existing folder;
for standalone projects, Convert to folder project copies the required assets
without overwriting the old JSON. Save set explicitly saves a reusable set file.
An asterisk beside a named set indicates differences from the last loaded/saved
set; the project asterisk tracks workspace changes independently. Save project
does not overwrite a saved set. Save the set separately to update the library.

The global `shapes`, `segments`, and `sets` folders remain shared libraries.
Use File → Animation library (also available above the segment list) to browse
Project, Global, or Other project assets. Double-click a set to replace the
current animation, or use Open / import to choose insertion timing. External
components are copied into the project, with referenced images. Save segment
or set to global library explicitly publishes a reusable copy. Existing asset
names with differing contents receive a content-based suffix; a normal save
file dialog may overwrite a component only with the user's confirmation.
Shape thumbnails can show all shapes or only project shapes. Project-local
images take precedence over the global library. Unused image cleanup checks
saved sets, segments, the project manifest, and undo/redo history before offering
to delete files. It stops if a saved component cannot be parsed.

Monitor and background files are copied into the workspace; the manifest stores
relative paths. To move a project, save it and copy the entire folder. Machine
profiles remain optional templates in application settings. The workspace's
monitor, group definitions and background remain available without the profile.
Saved components are independent of monitor/light group configuration. Library
browser shows exported YAML filenames but does not yet preview their contents.

Both pose editors now have an A (opacity) slider, 0–255. Older projects and
legacy sets default to 255 (fully opaque). Alpha interpolates along with RGB
and other pose values, including easing; copy and swap include opacity.
Additive mode scales the PNG alpha contribution. Mask mode retains the original
PNG mask cutoff, then blends the new colour over the existing colour by pose
opacity. At 255 both modes preserve their prior behaviour. MPF YAML contains
ordinary RGB values, not alpha; existing threshold and final-frame settings
still determine whether an unlit LED is black or released.

Run `python -m unittest -v` to run regression tests including asset collisions,
shape references and opacity. Linux virtual-display smoke testing covered
workspace creation, relative paths, moving and reopening a folder, duplication,
opacity changes and library dialog startup. Windows testing remains required.

## v0.29 — MPF show playback

Playback > Open YAML show, or double-click a show in Animation library > Shows. Export > Export and play show opens the actual saved YAML. The read-only player uses the current project's monitor geometry and background, and has play/resume, pause, stop, step navigation, scrubbing, loop, zoom and pan. Close it to return to your unchanged set. The speed multiplier defaults to 30 for ShowCreator/BlitzMax output; use 1 for ordinary real-time MPF shows. Timing is interpreted in seconds before applying the multiplier; relative and absolute times, fractional values, ms/s suffixes and finite duration values are supported. The last step defaults to one show-time second unless duration is specified. This may differ from the internal editor's frame-based duration, especially with fractional export speed. Sparse updates retain earlier colours; stop releases a light, shown as a dashed outline like untouched lights. Black is an explicit off command. The player shows the actual YAML light commands regardless of project export-group filters. Missing monitor lights are listed. This is a lighting-only preview: concrete six-digit RGB commands and stop are supported, not MPF tags, tokens, fades, named colours or other device actions. Other step keys are reported as ignored. No hardware commands are sent.

## v0.30 — Colour presets and segment locking

Each Start/End colour panel has a Colour presets dialog with nine built-in RGBA presets and named custom presets. Apply affects only the corresponding pose; Save current RGBA stores the current colour and alpha in application settings. Custom presets can be replaced or deleted with confirmation. Applying a preset is undoable; editing the global preset library is not.

Lock/unlock the active segment (or selected range) using the properties button, Segment menu, Selection menu or right-click context menu. Locked segments remain in playback and export, and can be copied, saved and previewed. Direct property, colour, shape, pose, timeline, activation, removal, replacement and reorder edits are blocked. Duplicate/paste creates unlocked copies. Locks persist in native projects and components; older files default to unlocked. Undo/redo can restore earlier lock states. Locks are editing guards, not absolute timing pins: changes to other segments can affect dependent timing, and insert-after may convert relative dependencies to absolute delays. Opening or replacing the entire set is still allowed with the existing set confirmation workflow.
