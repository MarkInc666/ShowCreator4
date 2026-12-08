"""Non-invasive hover help and offline tutorial viewer."""
import tkinter as tk
from tkinter import ttk
from pathlib import Path

HINTS = {
    'Undo':'Undo the last recorded edit (Ctrl+Z).', 'Redo':'Redo an undone edit (Ctrl+Y).',
    'Export MPF':'Export the animation as an MPF YAML light show.',
    'Animation library…':'Browse reusable animations, segments, shapes and shows.',
    'Add':'Add a new segment.', 'Load':'Load a reusable segment or animation.',
    'Change image…':'Open the shape image picker for the selected segment.',
    'Rename segment…':'Rename the selected unlocked segment (F2 or double-click its list row).',
    'Duplicate':'Copy the selected segment(s).', 'Remove':'Remove the selected segment(s).',
    'Move up':'Move the selection earlier in the segment list.', 'Move down':'Move the selection later in the segment list.',
    'Selection ▾':'Commands for the selected segments, including saving, locking and playback.',
    'Background…':'Choose a playfield image and adjust its appearance.',
    '−':'Zoom out to 12.5% of fit size to see shapes outside the playfield.', '+':'Zoom into the playfield.',
    'Play animation':'Preview all enabled segments together.', 'Play solo':'Preview the selected segment alone.',
    'Step −1':'Pause and display the previous frame. From Edit, display frame zero.',
    'Step +1':'Pause and display the next frame. From Edit, display frame zero.',
    'Pause':'Pause playback at the current frame.', 'Edit':'Stop preview and return to pose editing.',
    'Loop':'Repeat playback automatically.', 'Shape overlay':'Show or hide the shape image overlay.',
    'Path':'Show or hide the path connecting poses.', 'Speed':'Preview speed only; export speed is separate.',
    '◀':'Select the previous segment.', '▶':'Select the next segment.',
    'Name':'Edit the selected segment name and press Enter.', 'Duration (ms)':'Animation duration in milliseconds; rendering uses 33 ms frames.',
    'Delay (frames)':'Delay before animation begins, in frame units (0 and 1 start immediately).',
    'Enabled':'Include this segment in preview and export.', 'Show during delay':'Display the start pose before the animation begins.',
    'Hold end pose':'Keep displaying the end pose after this segment finishes.',
    'Follow previous':'Schedule after the preceding enabled segment in list order, plus delay.',
    'Lock segment':'Prevent changes to this segment until unlocked.', 'Unlock segment':'Allow editing this segment again.',
    'Easing into End pose':'Interpolation from the last intermediate pose (or Start) to End.',
    'Right pose:':'Choose End or an intermediate keyframe to edit in the right panel.',
    'Keyframes…':'Add, move, duplicate or delete intermediate poses and set their incoming easing.',
    'Edit on playfield':'Select this pose for graphical editing on the playfield.',
    'X (legacy px)':'Horizontal position in legacy playfield coordinates.', 'Y (legacy px)':'Vertical position in legacy playfield coordinates.',
    'Rotation °':'Rotation angle in degrees.', 'Scale X':'Horizontal size multiplier.', 'Scale Y':'Vertical size multiplier.',
    'Choose':'Open the RGB colour picker for this pose.', 'Colour presets…':'Apply or save reusable RGBA colours.',
    '1 → 2':'Copy Pose 1 to Pose 2.', '2 → 1':'Copy Pose 2 to Pose 1.', 'Swap poses':'Exchange the displayed poses without changing timing or easing.',
    'Reverse':'Reverse the animation, including intermediate keyframes and easing.', 'Swap colours':'Exchange RGB and opacity of the displayed pair only; preserve geometry and timing.', 'Mirror ▾':'Mirror a pose or the entire segment.',
    'Fit tracks':'Adjust timeline height to fit the segment tracks.', 'Copy':'Copy selected segments to the internal clipboard.',
    'Paste':'Paste copied segments.', 'Zoom':'Change timeline magnification.',
    'Move / easing':'Apply the entered position and incoming easing to the selected keyframe.',
    'Edit pose':'Close this dialog and edit the selected keyframe.', 'Position %':'Unique position strictly between 0 and 100 percent of the segment duration.',
    'Group name':'Name for the light group.', 'Patterns (comma-separated)':'Comma-separated light-name patterns used for group membership.',
    'Filter lights':'Filter the individual light list by name.', 'Manage…':'Open the full light-group editor.',
    'Show all':'Make all lights visible in preview.', 'Hide all':'Hide all lights in preview.',
    'Enable all':'Include all lights in export.', 'Disable all':'Exclude all lights from export.',
    'New group':'Clear group fields to define a new group.', 'Add / update group':'Create or update the group using the entered definition.',
    'Delete group':'Remove the selected group definition.', 'Mode':'Choose Colour, B/W or Transparent output.',
    'Blend':'Choose how overlapping shapes combine: Additive or Mask.', 'Show version':'Select the MPF show version header.',
    'Threshold (0–255)':'Minimum intensity used for threshold-based output; higher values omit more dim output.',
    'Export speed':'Scale exported timing independently of preview speed.', 'Last frame':'Choose no extra frame, black output, or stop commands.',
    'Save as defaults':'Apply settings and remember them for new animations.',
    'Show background':'Display the playfield photograph behind the lights.', 'Brightness':'Adjust background image brightness.', 'Opacity':'Adjust background image opacity.',
    'Browse…':'Choose a file.', 'OK':'Accept the settings.', 'Cancel':'Close without accepting pending settings.',
    'Done':'Close this editor; changes already made are retained.', 'Close':'Close this window.',
    'Open / import':'Open or import the selected library item.', 'Apply':'Apply the selected preset.',
    'Save current RGBA…':'Save the current colour and opacity as a preset.', 'Delete custom':'Delete the selected custom colour preset.',
    'Show':'Make selected lights visible in preview.', 'Hide':'Hide selected lights in preview.',
    'Enable':'Include selected lights in export.', 'Disable':'Exclude selected lights from export.',
    'Append after animation ends':'Place the imported animation after the current animation ends.',
    'Insert after selected segment':'Place the imported animation after the selected segment.',
    'Insert at playhead':'Place the imported animation at the current preview position.',
    'Overlay at time zero':'Import the animation starting at the beginning of the animation.',
    'Replace current animation':'Replace the working animation with the imported animation.',
    'Rename…':'Rename the selected machine profile.', 'Duplicate…':'Copy the selected machine profile.',
    'Save current as new and associate…':'Save current machine configuration as a new profile and associate it with the project.',
    'Delete':'Delete the selected item.',
    'Tool version':'Include the generator version in export comments.', 'Export date/time':'Include the export timestamp.',
    'Project name':'Include the project name in export comments.', 'Animation statistics':'Include animation statistics in export comments.',
    'Light groups':'Include light group metadata in export comments.',
    'User comment (saved with project)':'Optional comment included in the exported show.',
}
CHANNELS = {'R':'Red intensity', 'G':'Green intensity', 'B':'Blue intensity', 'A':'Opacity (0 transparent, 255 fully opaque)'}

def hint_for(widget):
    explicit=getattr(widget,'hover_hint',None)
    if explicit: return explicit
    if isinstance(widget,(ttk.Button,ttk.Checkbutton,ttk.Radiobutton,ttk.Menubutton)):
        label=widget.cget('text')
        return HINTS.get(label) or ('Reset the playfield zoom and pan.' if label.startswith('Fit ') else None)
    if isinstance(widget,(ttk.Entry,ttk.Combobox,ttk.Scale,tk.Text)):
        grid=widget.grid_info() if widget.winfo_manager()=='grid' else None
        for sibling in widget.master.winfo_children():
            if sibling is widget: break
            if isinstance(sibling,ttk.Label):
                if grid and (sibling.winfo_manager()!='grid' or sibling.grid_info()['row']!=grid['row']): continue
                label=sibling.cget('text')
                if label in HINTS: return HINTS[label]
    return None

class HoverHelp:
    def __init__(self,root,delay=650):
        self.root=root; self.delay=delay; self.target=None; self.job=None; self.popup=None; self.enabled=True
        for event,fn in (('<Enter>',self.enter),('<Leave>',self.leave),('<ButtonPress>',self.dismiss),('<KeyPress>',self.dismiss),('<Destroy>',self.leave)):
            root.bind_all(event,fn,add='+')
    def enter(self,event):
        self.dismiss(); w=event.widget
        if not self.enabled or not isinstance(w,tk.Misc): return
        hint=hint_for(w)
        if hint:
            self.target=w; self.job=self.root.after(self.delay,lambda:self.show(w,hint))
    def leave(self,event):
        if event.widget is self.target: self.dismiss()
    def dismiss(self,event=None):
        if self.job is not None:
            self.root.after_cancel(self.job); self.job=None
        if self.popup is not None:
            popup=self.popup; self.popup=None; popup.destroy()
        self.target=None
    def show(self,w,hint):
        self.job=None
        if self.target is not w or not w.winfo_exists() or not w.winfo_viewable(): return
        x,y=w.winfo_pointerxy()
        if w.winfo_containing(x,y) is not w: return
        p=self.popup=tk.Toplevel(w); p.withdraw(); p.overrideredirect(True)
        tk.Label(p,text=hint,justify='left',wraplength=320,background='#fff6d5',foreground='#202020',relief='solid',borderwidth=1,padx=7,pady=5).pack()
        p.update_idletasks(); width,height=p.winfo_reqwidth(),p.winfo_reqheight()
        left=w.winfo_vrootx(); top=w.winfo_vrooty(); right=left+w.winfo_vrootwidth(); bottom=top+w.winfo_vrootheight()
        px=max(left,min(x+14,right-width)); py=y+22 if y+22+height<=bottom else max(top,y-height-8)
        p.geometry(f'{px:+d}{py:+d}'); p.deiconify(); p.lift()
    def toggle(self):
        self.enabled=not self.enabled; self.dismiss()

def open_tutorial(root,path):
    win=tk.Toplevel(root); win.title('ShowCreator 4 — Tutorial & reference'); win.geometry('850x650'); win.transient(root)
    frame=ttk.Frame(win,padding=10); frame.pack(fill='both',expand=True)
    ttk.Label(frame,text='ShowCreator 4 — Getting started',font=('TkDefaultFont',16,'bold')).pack(anchor='w',pady=(0,8))
    body=ttk.Frame(frame); body.pack(fill='both',expand=True)
    text=tk.Text(body,wrap='word',padx=12,pady=10,font=('TkDefaultFont',11)); scroll=ttk.Scrollbar(body,command=text.yview); text.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right',fill='y'); text.pack(side='left',fill='both',expand=True)
    try: content=Path(path).read_text(encoding='utf-8')
    except OSError: content='Tutorial file not found. Restore TUTORIAL.txt from the repository.'
    text.tag_configure('heading',font=('TkDefaultFont',13,'bold'),spacing1=10,spacing3=5)
    for line in content.splitlines():
        text.insert('end',line[2:]+'\n','heading') if line.startswith('# ') else text.insert('end',line+'\n')
    text.configure(state='disabled'); ttk.Button(frame,text='Close',command=win.destroy).pack(anchor='e',pady=(8,0)); win.bind('<Escape>',lambda e:win.destroy())
