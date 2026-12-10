"""ShowCreator 4 desktop editor."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser, simpledialog
from pathlib import Path
import copy, time, math, json, os, shutil
from show_player import Show, ShowPlayer
from recovery import RecoveryStore, INTERVAL_MS
from effects_ui import edit_effects
from help_ui import HoverHelp, open_tutorial, CHANNELS
from workspace import create_workspace, copy_asset, collect_shapes, component_shape_dirs, used_shapes, shape_source, animation_files, animation_path, write_animation, managed_animation, change_animation_file, new_animation_path, create_named_animation
import numpy as np
from PIL import Image, ImageTk, ImageOps, ImageEnhance, ImageChops, ImageDraw
from engine import DEFAULT_GROUPS, METADATA_KEYS, memberships, allowed_lights, migrate_light_states, group_members, group_status, set_light_states, LightGeometry, Project, Segment, Renderer, load_lights, schedule, frame_count, FIELDS, STEP_MS, EXPORT_SPEEDS, subset_segments, save_component, load_component

ROOT=Path(__file__).resolve().parent
PREF_DIR=Path(os.environ.get('APPDATA') or Path.home()/'.config')/'ShowCreator4'
POSE_MARKERS={'start':'#ffbf47','end':'#62d9ef'}
TIMELINE_HINT='Left-click a pose diamond for Pose 1; right-click for Pose 2. Drag bar edges above or below diamonds to resize; drag bars to move and names to reorder.'
OUTPUT_KEYS=('mode','blend','threshold','show_version','export_speed','last_frame')

def read_preferences(path):
    try:
        data=json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError,TypeError): return {}

def validated_defaults(data):
    if not isinstance(data,dict): return {}
    allowed={'mode':('Colour','B/W','Transparent'),'blend':('Additive','Mask'),'show_version':(4,5,6),'export_speed':EXPORT_SPEEDS,'last_frame':('None','Blank','Transparent')}
    result={k:data[k] for k,values in allowed.items() if k in data and data[k] in values}
    if type(data.get('threshold')) is int and 0<=data['threshold']<=255: result['threshold']=data['threshold']
    return result

TIMELINE_ZOOMS=('1×','2×','4×','8×','16×')
RULER_UNITS=('Frames','Seconds','Both')
PLAYBACK_SCOPES=('Full animation','Current segment','Selected segments')

def editor_preferences(data):
    """Validate local UI preferences independently of project data."""
    data=data if isinstance(data,dict) else {}
    result={}
    for key,choices,default in [('timeline_zoom',TIMELINE_ZOOMS,'1×'),('ruler_units',RULER_UNITS,'Both'),('playback_scope',PLAYBACK_SCOPES,'Full animation')]:
        value=data.get(key); result[key]=value if value in choices else default
    result['hover_tooltips']=data.get('hover_tooltips') is not False
    zoom=data.get('playfield_zoom',1.)
    result['playfield_zoom']=float(zoom) if type(zoom) in (int,float) and .125<=zoom<=4 else 1.
    return result

class App:
    def __init__(self,root):
        for folder in ('projects','animations','sets','segments','shapes'): (ROOT/folder).mkdir(exist_ok=True)
        self.root=root; root.title('ShowCreator 4 • Pinball lightshow studio'); root.geometry('1500x850'); root.minsize(1100,650)
        self.settings_path=PREF_DIR/'settings.json'; self.settings=read_preferences(self.settings_path); self.ui_prefs=editor_preferences(self.settings); self.project_panel_visible=tk.BooleanVar(value=self.settings.get('project_panel_visible') is not False); self.navigator_widths=self.settings.get('navigator_widths',{}); self.navigator_widths=self.navigator_widths if isinstance(self.navigator_widths,dict) else {}
        self.presets={k:v for k,v in self.settings.get('colour_presets',{}).items() if isinstance(v,list) and len(v)==4 and all(type(x) is int and 0<=x<=255 for x in v)} if isinstance(self.settings.get('colour_presets'),dict) else {}
        self.defaults=validated_defaults(self.settings.get('output_defaults'))
        self.folders=self.settings.get('folders',{}); self.folders=self.folders if isinstance(self.folders,dict) else {}
        self.last_opened=self.settings.get('last_project')
        self.profiles=self.settings.get('machine_profiles',{})
        if not isinstance(self.profiles,dict): self.profiles={}
        self.recent=[p for p in self.settings.get('recent_projects',[]) if isinstance(p,str)][:10]
        self.project_machine=self.settings.get('last_machine','')
        self.metadata_defaults={k:bool(self.settings.get('metadata_defaults',{}).get(k,True)) for k in METADATA_KEYS}
        self.project=Project([Segment()],metadata=copy.deepcopy(self.metadata_defaults),**self.defaults); self.path=None; self.workspace=None; self.set_baseline=None; self.project_name="Untitled"
        try:
            self.project.monitor=str(self.settings.get('monitor','monitor.yaml')); self.restore_renderer()
            profile=self.profiles.get(self.project_machine)
            if isinstance(profile,dict):
                self.project.monitor=profile['monitor']; self.restore_renderer(); self.project.machine=self.project_machine
                self.project.groups=copy.deepcopy(profile.get('groups',self.project.groups))
                for k,v in validated_defaults(profile.get('output',{})).items(): setattr(self.project,k,v)
                self.project.metadata=copy.deepcopy(profile.get('metadata',self.metadata_defaults))
        except Exception:
            self.project.monitor='monitor.yaml'; self.project.machine=''; self.restore_renderer()
        geometry=self.settings.get('geometry')
        if isinstance(geometry,str):
            try: root.geometry(geometry)
            except tk.TclError: pass
        self.solo_project=None; self.solo_offset=0; self.index=0; self.endpoint=tk.StringVar(value='Start'); self.pose_choices={'start':0.0,'end':1.0}; self.key_time=None; self.key_segment_index=None; self.playing=False; self.frame=0; self.preview=False; self.updating=False; self.dirty=False
        self.speed=self.settings.get("preview_speed",1.0); self.speed=self.speed if self.speed in EXPORT_SPEEDS else 1.0; self.speed_var=tk.StringVar(value=f"{self.speed:g}×"); self.playhead=0.0; self.clock_at=0.0
        self.loop=tk.BooleanVar(value=self.settings.get("loop") is not False); self.show_shape=tk.BooleanVar(value=self.settings.get("show_shape") is not False); self.undo_stack=[]; self.redo_stack=[]
        self.shape_names=sorted(p.name for p in (ROOT/'shapes').glob('*.png')); self.thumbs=[]; self.vars={}; self.pose_vars={}
        self.timeline_pref=Path(os.environ.get('APPDATA') or Path.home()/'.config')/'ShowCreator4'/'layout.json'
        self.timeline_manual=False; self.timeline_count=-1
        self.track_drag=None; self.timeline_offset=0.; self.timeline_zoom=tk.StringVar(value=self.ui_prefs["timeline_zoom"]); self.segment_clipboard=None; self.multi=[]; self.selection_anchor=0
        try:
            self.timeline_height=max(85,int(json.loads(self.timeline_pref.read_text())['timeline_height'])); self.timeline_manual=True
        except (OSError, ValueError, KeyError, TypeError): self.timeline_height=140
        self.backgrounds=self.settings.get('backgrounds',{})
        if not isinstance(self.backgrounds,dict): self.backgrounds={}
        if self.project.machine: self.backgrounds.setdefault('machine:'+self.project.machine,copy.deepcopy(self.profiles.get(self.project.machine,{}).get('background',{})))
        self.view_zoom=self.ui_prefs["playfield_zoom"]; self.view_pan=(0.,0.); self.pan_origin=None; self.view_monitor=None
        self.background_key=None; self.background_image=None; self.background_cache=None
        self.hover_items={}; self.hover_position=None
        self.hover_help=HoverHelp(root); self.hover_help.enabled=self.ui_prefs["hover_tooltips"]; self.build(); self.refresh(); root.after_idle(self.fit_timeline); root.protocol('WM_DELETE_WINDOW',self.close)
        if self.settings.get('maximized'):
            try: root.state('zoomed')
            except tk.TclError: pass
        self.recovery=RecoveryStore(PREF_DIR,ROOT); self.recovery_enabled=False; self.recovery_job=None
        self.root.after_idle(self.start_recovery)
        # Remember the last project without reopening it automatically.
        if isinstance(self.last_opened,str) and Path(self.last_opened).is_file():
            self.status.set('Last opened: '+Path(self.last_opened).name)
    def transport_icon(self, name):
        # Draw native-sized icons instead of relying on platform-specific glyphs.
        im=Image.new('RGBA',(48,48)); d=ImageDraw.Draw(im); ink='#202830'
        if name in ('previous','next'):
            points=[(28,10),(15,24),(28,38)] if name=='previous' else [(20,10),(33,24),(20,38)]
            d.line(points,fill=ink,width=6,joint='curve')
        elif name in ('first','last','play'):
            left=name in ('first','previous'); edge=name in ('first','last')
            if edge: d.rectangle((7 if left else 36,10,11 if left else 40,38),fill=ink)
            a,b=(15,36) if left else (12,33) if edge else (10,38)
            d.polygon([(b,10),(a,24),(b,38)] if left else [(a,10),(b,24),(a,38)],fill=ink)
        elif name=='pause':
            d.rectangle((12,10,20,38),fill=ink); d.rectangle((28,10,36,38),fill=ink)
        else: d.rectangle((11,11,37,37),fill=ink)
        return ImageTk.PhotoImage(im.resize((16,16),Image.Resampling.LANCZOS))
    def build(self):
        style=ttk.Style(); style.theme_use('clam'); style.configure('TButton',padding=5); style.configure('Title.TLabel',font=('TkDefaultFont',12,'bold'))
        for side,foreground in [('start','#936000'),('end','#006b80')]:
            style.configure(f'{side}.TLabelframe.Label',foreground=foreground,font=('TkDefaultFont',9,'bold'))
        bar=ttk.Frame(self.root,padding=6); bar.pack(fill='x')
        self.build_menus()
        for name,fn in [('Undo',self.undo),('Redo',self.redo),('Export MPF',self.export)]: ttk.Button(bar,text=name,command=fn).pack(side='left',padx=2)
        self.machine_label=tk.StringVar()
        self.project_label=tk.StringVar()
        self.project_bar_label=ttk.Label(bar,textvariable=self.project_label,style='Title.TLabel'); self.machine_bar_label=ttk.Label(bar,textvariable=self.machine_label)
        self.project_toggle=ttk.Button(bar,text='Project panel',command=self.toggle_project_panel); self.project_toggle.pack(side='left',padx=4); self.project_toggle.hover_hint='Show or hide the project navigator.'
        self.status=tk.StringVar(); ttk.Label(bar,textvariable=self.status).pack(side='right')
        self.vertical=tk.PanedWindow(self.root,orient='vertical',sashwidth=8,sashrelief='raised',showhandle=True,opaqueresize=True); self.vertical.pack(fill='both',expand=True,padx=6,pady=3)
        pane=self.horizontal=tk.PanedWindow(self.vertical,orient='horizontal',sashwidth=6,showhandle=True,opaqueresize=True); self.vertical.add(pane,minsize=260,stretch='always')
        left=ttk.Frame(pane,padding=5); center=ttk.Frame(pane); right=ttk.Frame(pane,padding=5); colours=ttk.Frame(pane,padding=5)
        for widget,width,minimum in [(left,225,175),(right,550,510),(colours,220,190),(center,480,180)]: pane.add(widget,width=width,minsize=minimum,stretch='always' if widget==center else 'never')
        self.build_project_panel(pane,left)
        self.root.after_idle(self.restore_widths)
        ttk.Label(left,text='SEGMENTS',style='Title.TLabel').pack(anchor='w')
        transport=ttk.LabelFrame(left,text='Playback',padding=3); transport.pack(side='bottom',fill='x')
        controls=ttk.Frame(left); controls.pack(side='bottom',fill='x',pady=4)
        for i,(name,fn) in enumerate([('Add',self.add),('Load',lambda:self.load_set('choose')),('Duplicate',self.duplicate),('Remove',self.remove),('Move up',lambda:self.move(-1)),('Move down',lambda:self.move(1))]): ttk.Button(controls,text=name,command=fn).grid(row=i//2,column=i%2,sticky='ew',padx=1,pady=1)
        more=ttk.Menubutton(controls,text='Selection ▾'); sm=tk.Menu(more,tearoff=False); more.configure(menu=sm); more.grid(row=3,column=0,columnspan=2,sticky='ew')
        for label,fn in [('Select all',self.select_all),('Save selection…',lambda:self.save_part('set')),('Save segment…',lambda:self.save_part('segment')),('Copy',self.copy_segment),('Paste',self.paste_segment),('Play selection',self.play_selection),('Enable selection',lambda:self.toggle_selection(True)),('Disable selection',lambda:self.toggle_selection(False)),('Lock selection',lambda:self.toggle_lock(True)),('Unlock selection',lambda:self.toggle_lock(False))]: sm.add_command(label=label,command=fn)
        controls.columnconfigure((0,1),weight=1)
        self.list=tk.Listbox(left,width=18,height=5,exportselection=False,selectmode='extended'); self.list.pack(fill='both',expand=True,pady=5); self.list.bind('<<ListboxSelect>>',self.select); self.list.bind('<Button-1>',self.select_click); self.list.bind('<Control-a>',self.select_all); self.list.bind('<Control-c>',lambda e:(self.copy_segment(),'break')[1]); self.list.bind('<Control-v>',lambda e:(self.paste_segment(),'break')[1]); self.list.bind('<Button-3>',self.segment_context); self.list.bind('<F2>',self.rename_segment); self.list.bind('<Double-Button-1>',self.rename_clicked); self.list.hover_hint='Select a segment; double-click or press F2 to rename it.'
        self.shape_dialog=None; self.shape_canvas=None; self.shape_selected=None; self.shape_target=None
        self.shape_scope=tk.StringVar(value='All shapes'); self.shape_preview_key=None; self.shape_preview_photo=None
        self.name_label=ttk.Label(center,style="Title.TLabel"); self.name_label.pack(anchor="w",pady=(2,5))
        self.animation_paths={}
        view=ttk.Frame(center); view.pack(fill='x')
        ttk.Button(view,text='Background…',command=self.background_settings).pack(side='left')
        ttk.Button(view,text='−',width=2,command=lambda:self.zoom_view(1/1.25)).pack(side='left')
        ttk.Button(view,text='+',width=2,command=lambda:self.zoom_view(1.25)).pack(side='left')
        self.zoom_label=ttk.Button(view,text='Fit 100%',command=self.reset_view); self.zoom_label.pack(side='left')
        self.hover_text=tk.StringVar(value='Ctrl+wheel: zoom • middle/right drag: pan')
        tk.Label(center,textvariable=self.hover_text,anchor='w',justify='left',wraplength=300,height=2).pack(side='bottom',fill='x')
        self.canvas=tk.Canvas(center,bg='#171b22',highlightthickness=0); self.canvas.pack(fill='both',expand=True); self.canvas.bind('<Configure>',lambda e:self.draw()); self.canvas.bind('<Button-1>',self.drag_start); self.canvas.bind('<B1-Motion>',self.drag_move); self.canvas.bind('<ButtonRelease-1>',self.drag_end); self.canvas.bind('<MouseWheel>',self.wheel); self.canvas.bind('<Button-4>',self.wheel); self.canvas.bind('<Button-5>',self.wheel); self.canvas.bind('<KeyPress>',self.nudge); self.dragging=None
        for button in (2,3):
            self.canvas.bind(f'<ButtonPress-{button}>',self.pan_start)
            self.canvas.bind(f'<B{button}-Motion>',self.pan_move)
            self.canvas.bind(f'<ButtonRelease-{button}>',self.pan_end)
        self.canvas.hover_hint='Drag the active pose; wheel scales, Shift+wheel rotates, Ctrl+wheel zooms. Middle/right drag pans.'
        self.canvas.bind('<Motion>',self.hover_light)
        self.canvas.bind('<Leave>',self.hover_leave)
        self.show_path=tk.BooleanVar(value=self.settings.get('show_path') is not False)
        self.playback_scope=tk.StringVar(value=self.ui_prefs['playback_scope'])
        self.preview_scope=None
        scope_box=ttk.Combobox(transport,textvariable=self.playback_scope,values=('Full animation','Current segment','Selected segments'),state='readonly',width=16)
        scope_box.grid(row=0,column=0,columnspan=2,sticky='ew'); scope_box.hover_hint='Choose the animation or segments to preview.'; scope_box.bind('<<ComboboxSelected>>',self.scope_changed)
        toolbar=ttk.Frame(transport); toolbar.grid(row=1,column=0,columnspan=2,sticky='ew',pady=3)
        self.transport_icons={name:self.transport_icon(name) for name in ('first','previous','play','pause','stop','next','last')}
        style.configure('Transport.TButton',padding=2)
        for i,(name,hint,fn) in enumerate([('first','Jump to first frame',lambda:self.jump_frame(False)),('previous','Step backward one frame',lambda:self.step_frame(-1)),('play','Play / pause',self.toggle_playback),('stop','Stop and return to editing',self.edit),('next','Step forward one frame',lambda:self.step_frame(1)),('last','Jump to last frame',lambda:self.jump_frame(True))]):
            button=ttk.Button(toolbar,image=self.transport_icons[name],style='Transport.TButton',command=fn); button.grid(row=0,column=i,sticky='ew',padx=1); toolbar.columnconfigure(i,weight=1); button.hover_hint=hint
            if name=='play': self.play_button=button
        transport.columnconfigure((0,1),weight=1)
        for i,(label,var,fn) in enumerate([('Loop',self.loop,None),('Shape overlay',self.show_shape,self.draw),('Path',self.show_path,self.draw)]): ttk.Checkbutton(transport,text=label,variable=var,command=fn).grid(row=2+i,column=0,columnspan=2,sticky='w')
        ttk.Label(transport,text='Speed').grid(row=5,column=0,sticky='w'); speed_box=ttk.Combobox(transport,textvariable=self.speed_var,values=['0.25×','0.5×','0.75×','1×','1.5×','2×','3×','4×'],state='readonly',width=6); speed_box.grid(row=5,column=1,sticky='ew'); speed_box.bind('<<ComboboxSelected>>',self.change_speed)
        self.time_label=ttk.Label(transport); self.time_label.grid(row=6,column=0,columnspan=2,sticky='w'); self.scrub=ttk.Scale(transport,from_=0,to=1,command=self.scrubbed); self.scrub.grid(row=7,column=0,columnspan=2,sticky='ew')
        properties_header=ttk.Frame(right); properties_header.pack(fill='x',pady=(0,4))
        ttk.Label(properties_header,text='SEGMENT PROPERTIES',style='Title.TLabel').pack(side='left')
        self.lock_var=tk.BooleanVar()
        self.lock_label=ttk.Checkbutton(properties_header,text='Locked',variable=self.lock_var,command=lambda:self.toggle_lock(self.lock_var.get())); self.lock_label.pack(side='right')
        self.lock_label.hover_hint='Toggle editing protection for the selected segment(s).' 
        nav=ttk.Frame(right); nav.pack(fill='x',pady=(4,2))
        self.prev_segment=ttk.Button(nav,text='◀',width=3,command=lambda:self.browse_segment(-1)); self.prev_segment.pack(side='left')
        self.next_segment=ttk.Button(nav,text='▶',width=3,command=lambda:self.browse_segment(1)); self.next_segment.pack(side='right')
        self.segment_position=ttk.Label(nav,anchor='center'); self.segment_position.pack(side='left',fill='x',expand=True)
        self.form=ttk.Frame(right); self.form.pack(fill='x')
        def entry(parent,label,key,store):
            r=ttk.Frame(parent); r.pack(fill='x',pady=2); ttk.Label(r,text=label,width=13).pack(side='left'); v=tk.StringVar(); store[key]=v; e=ttk.Entry(r,textvariable=v,width=13); e.pack(side='right',fill='x',expand=True); e.bind('<Return>',lambda e:self.commit()); e.bind('<FocusOut>',lambda e:self.commit())
        entry(self.form,'Name','name',self.vars)
        shape_row=ttk.Frame(self.form); shape_row.pack(fill='x',pady=2)
        self.shape_button=ttk.Button(shape_row,text='Change image…',command=self.open_shape_picker,compound='left'); self.shape_button.pack(side='left')
        self.shape_button.hover_hint='Click to choose a shape image for this segment.'
        self.shape_name_label=ttk.Label(shape_row,text='',wraplength=300); self.shape_name_label.pack(side='left',padx=8,fill='x',expand=True)

        timing=ttk.Frame(self.form); timing.pack(fill='x')
        self.timing_display={}
        for row,(key,label) in enumerate((('duration','Duration'),('delaysteps','Delay'))):
            ttk.Label(timing,text=label).grid(row=row,column=0,sticky='w')
            for col,unit in enumerate(('frames','seconds'),1):
                cell=ttk.Frame(timing); cell.grid(row=row,column=col,sticky='ew',padx=2,pady=2)
                var=tk.StringVar(); self.timing_display[key,unit]=var
                widget=ttk.Entry(cell,textvariable=var,width=8); widget.pack(side='left',fill='x',expand=True)
                ttk.Label(cell,text='fr' if unit=='frames' else 's').pack(side='left')
                widget.hover_hint=f'Edit {label.lower()} in {unit}; seconds round to the nearest frame.'
                widget.bind('<Return>',lambda e,k=key,u=unit:self.commit_timing(k,u))
                widget.bind('<FocusOut>',lambda e,k=key,u=unit:self.commit_timing(k,u))
            self.vars[key]=tk.StringVar()
        timing.columnconfigure((1,2),weight=1)
        flags=ttk.Frame(self.form); flags.pack(fill='x')
        for label,key in [('Enabled','active'),('Show during delay','startOn'),('Hold end pose','EndOn'),('Follow previous','followprevious')]:
            self.vars[key]=tk.BooleanVar(); ttk.Checkbutton(flags,text=label,variable=self.vars[key],command=self.commit).pack(side='left')
        ttk.Label(self.form,text='Easing into End pose').pack(anchor='w'); self.vars['easing']=tk.StringVar(); ttk.Combobox(self.form,textvariable=self.vars['easing'],values=['Linear','Ease in','Ease out','Ease in/out'],state='readonly').pack(fill='x',pady=5); self.vars['easing'].trace_add('write',lambda *_: self.commit())
        keybar=ttk.Frame(right); keybar.pack(fill='x',pady=2)
        self.key_button=ttk.Button(keybar,text='Keyframes…',command=self.manage_keyframes); self.key_button.pack(side='right')
        self.effects_button=ttk.Button(keybar,text='Effects (0)…',command=self.manage_effects); self.effects_button.pack(side='left')
        self.effects_button.hover_hint='Add or edit procedural effects applied to the segment during playback and export.'
        endpoints=ttk.Frame(right); endpoints.pack(fill='both',expand=True)
        self.pose_selectors={}; self.pose_panels=[]; self.colour_panels={}; self.pose_vars={}; self.rgb_tracks={}; self.rgb_swatches={}; self.rgb_hexes={}; self.colour_buttons={}; self.rgb_drag=None
        for endpoint in ('Start','End'):
            panel=ttk.LabelFrame(endpoints,text=endpoint+' pose',padding=4,style=f'{endpoint.lower()}.TLabelframe'); self.pose_panels.append(panel); panel.pack(side='left',fill='both',expand=True,padx=2)
            side=endpoint.lower(); picker=ttk.Frame(panel); picker.pack(fill='x')
            prev=ttk.Button(picker,text='◀',width=2,command=lambda ep=side:self.step_pose(ep,-1)); prev.pack(side='left'); prev.hover_hint='Select the preceding pose in this editor.'
            box=ttk.Combobox(picker,state='readonly',width=12); box.pack(side='left',fill='x',expand=True); self.pose_selectors[side]=box
            box.hover_hint='Choose any pose for this editor; selecting the other editor’s pose exchanges the two selections.'
            box.bind('<<ComboboxSelected>>',lambda e,ep=side:self.choose_keyframe(e,ep))
            nxt=ttk.Button(picker,text='▶',width=2,command=lambda ep=side:self.step_pose(ep,1)); nxt.pack(side='right'); nxt.hover_hint='Select the next pose in this editor.'
            ttk.Radiobutton(panel,text='Edit on playfield',value=endpoint,variable=self.endpoint,command=self.edit).pack(anchor='w')
            store={}; self.pose_vars[endpoint.lower()]=store
            for label,key in [('X (legacy px)','x'),('Y (legacy px)','y'),('Rotation °','rot'),('Scale X','sc_x'),('Scale Y','sc_y')]: entry(panel,label,key,store)
        # The colour column can exceed the available height on smaller windows.
        colour_scroll=ttk.Scrollbar(colours,orient='vertical')
        colour_scroll.pack(side='right',fill='y')
        colour_canvas=tk.Canvas(colours,highlightthickness=0,bg=style.lookup('TFrame','background'),yscrollcommand=colour_scroll.set)
        colour_canvas.pack(side='left',fill='both',expand=True); colour_scroll.configure(command=colour_canvas.yview)
        colours=ttk.Frame(colour_canvas)
        colour_window=colour_canvas.create_window((0,0),window=colours,anchor='nw')
        colours.bind('<Configure>',lambda e:colour_canvas.configure(scrollregion=colour_canvas.bbox('all')))
        colour_canvas.bind('<Configure>',lambda e:colour_canvas.itemconfigure(colour_window,width=e.width))
        self.colour_canvas=colour_canvas
        ttk.Label(colours,text='COLOUR / OPACITY',style='Title.TLabel').pack(anchor='w',pady=(0,4))
        for endpoint in ('Start','End'):
            self.build_rgb(colours,endpoint.lower())
        swap_button=ttk.Button(colours,text='Swap colours',command=self.swap_colours); swap_button.pack(fill='x',pady=(4,0))
        swap_button.hover_hint='Swap RGBA between the two displayed poses without changing geometry or timing.'
        self.quick_groups=ttk.LabelFrame(colours,text='Export groups',padding=3); self.quick_groups.pack(fill='x',pady=(8,0)); self.group_signature=None
        tools=ttk.Frame(right); tools.pack(fill='x',pady=3)
        for label,fn in [('1 → 2',lambda:self.copy_pose('start')),('2 → 1',lambda:self.copy_pose('end')),('Swap poses',self.swap_poses),('Reverse',self.reverse)]: ttk.Button(tools,text=label,command=fn).pack(side='left',padx=1)
        self.pose_tools=ttk.Menubutton(tools,text='Mirror ▾'); self.pose_tools.pack(side='right')
        menu=tk.Menu(self.pose_tools,tearoff=False); self.pose_tools.configure(menu=menu)
        for axis,label in [('x','Horizontal'),('y','Vertical')]:
            menu.add_command(label=f'Mirror selected pose — {label}',command=lambda a=axis:self.mirror(a,False))
            menu.add_command(label=f'Mirror entire segment — {label}',command=lambda a=axis:self.mirror(a,True))
        timeline_panel=ttk.Frame(self.vertical); self.vertical.add(timeline_panel,minsize=85,height=self.timeline_height,stretch='never')
        header=ttk.Frame(timeline_panel); header.pack(fill='x'); ttk.Label(header,text='TIMELINE',style='Title.TLabel').pack(side='left',padx=6); ttk.Button(header,text='Fit tracks',command=self.auto_fit_timeline).pack(side='right')
        ttk.Button(header,text='Paste',command=self.paste_segment).pack(side='right'); ttk.Button(header,text='Copy',command=self.copy_segment).pack(side='right')
        ttk.Label(header,text='Zoom').pack(side='right',padx=3); zoom=ttk.Combobox(header,textvariable=self.timeline_zoom,values=('1×','2×','4×','8×','16×'),width=5,state='readonly'); zoom.pack(side='right'); zoom.bind('<<ComboboxSelected>>',self.zoom_timeline)
        self.ruler_units=tk.StringVar(value=self.ui_prefs['ruler_units']); units=ttk.Combobox(header,textvariable=self.ruler_units,values=('Frames','Seconds','Both'),width=8,state='readonly'); units.pack(side='right',padx=3); units.bind('<<ComboboxSelected>>',lambda e:self.draw_timeline())
        self.timeline_ruler=tk.Canvas(timeline_panel,height=32,bg='#20252d',highlightthickness=0); self.timeline_ruler.pack(fill='x',padx=(0,16)); self.timeline_ruler.bind('<Button-1>',self.timeline_click); self.timeline_ruler.bind('<B1-Motion>',self.timeline_click)
        tracks=ttk.Frame(timeline_panel); tracks.pack(fill='both',expand=True)
        self.timeline=tk.Canvas(tracks,height=100,bg='#20252d',highlightthickness=0,yscrollincrement=22); scroll=ttk.Scrollbar(tracks,orient='vertical',command=self.timeline.yview); self.timeline.configure(yscrollcommand=scroll.set); scroll.pack(side='right',fill='y'); self.timeline.pack(side='left',fill='both',expand=True)
        self.timeline_scroll=ttk.Scrollbar(timeline_panel,orient='horizontal',command=self.scroll_timeline); self.timeline_scroll.pack(fill='x',padx=(155,16))
        self.timeline.bind('<Configure>',lambda e:self.draw_timeline()); self.timeline.bind('<Button-1>',self.timeline_click); self.timeline.bind('<Button-3>',self.timeline_right_click)
        self.timeline.bind('<B1-Motion>',self.track_motion); self.timeline.bind('<ButtonRelease-1>',self.track_release); self.timeline.bind('<Motion>',self.track_hover)
        for widget in (self.timeline,self.timeline_ruler):
            for event in ('<MouseWheel>','<Button-4>','<Button-5>'): widget.bind(event,self.timeline_wheel)
        self.list.hover_hint='Select a segment; Shift-click selects a range. Right-click for commands.'
        self.scrub.hover_hint='Scrub through the animation preview frame by frame.'
        self.timeline.hover_hint=TIMELINE_HINT
        self.timeline_ruler.hover_hint='Click or drag the ruler to scrub, including the animation endpoint.'
        self.timeline_drag=False; self.vertical.bind('<Button-1>',self.timeline_press,add='+'); self.vertical.bind('<ButtonRelease-1>',self.timeline_resize,add='+'); self.vertical.bind('<Double-Button-1>',self.timeline_double)
        self.root.bind('<Control-z>',lambda e:self.undo()); self.root.bind('<Control-y>',lambda e:self.redo()); self.root.bind('<Control-s>',lambda e:self.save())
    def build_menus(self):
        bar=tk.Menu(self.root); self.root.configure(menu=bar)
        def menu(name,items):
            m=tk.Menu(bar,tearoff=False); bar.add_cascade(label=name,menu=m)
            for label,fn in items:
                if label is None: m.add_separator()
                else: m.add_command(label=label,command=fn)
            return m
        f=menu('Project',[('New project',self.new),('Open project…',self.open),('Save project',self.save),('Save project as…',lambda:self.save(True)),('Save recovery snapshot now',self.autosave_now),('Project settings…',self.project_settings),('Convert to folder project…',lambda:self.save(True)),('Clean unused shapes…',self.clean_shapes)])
        recent=tk.Menu(f,tearoff=False,postcommand=lambda:self.populate_recent(recent)); f.add_cascade(label='Recent projects',menu=recent); f.add_separator(); f.add_command(label='Exit',command=self.close)
        menu('Edit',[('Undo',self.undo),('Redo',self.redo),(None,None),('Copy segments',self.copy_segment),('Paste segments',self.paste_segment),('Select all segments',self.select_all)])
        menu('Animation',[('New animation',self.new_set),('Open animation…',lambda:self.load_set('replace')),('Save animation',self.save_animation),('Save animation as…',lambda:self.save_animation(True)),(None,None),('Rename animation…',self.rename_animation),('Duplicate animation…',self.duplicate_animation),('Delete animation…',self.delete_animation),(None,None),('Animation library…',self.library_browser),('Save animation to global library…',lambda:self.save_part('set',True,True)),('Save selection to global library…',lambda:self.save_part('set',False,True)),('Save selection as animation…',lambda:self.save_part('set')),('Append animation…',lambda:self.load_set('append')),('Insert / overlay animation…',lambda:self.load_set('choose')),('Export show…',self.export)])
        self.segment_items=[('Add segment',self.add),('Rename segment…',self.rename_segment),('Import segment / animation…',lambda:self.load_set('choose')),('Save segment…',lambda:self.save_part('segment')),('Save segment to global library…',lambda:self.save_part('segment',global_library=True)),('Replace segment…',lambda:self.load_set('segment')),('Duplicate selection',self.duplicate),('Delete selection',self.remove),('Move up',lambda:self.move(-1)),('Move down',lambda:self.move(1)),('Play selection',self.play_selection),('Lock selection',lambda:self.toggle_lock(True)),('Unlock selection',lambda:self.toggle_lock(False))]
        sm=menu('Segment',self.segment_items); pose=tk.Menu(sm,tearoff=False); sm.add_cascade(label='Pose tools',menu=pose)
        for label,fn in [('Pose 1 to 2',lambda:self.copy_pose('start')),('Pose 2 to 1',lambda:self.copy_pose('end')),('Swap poses',self.swap_poses),('Reverse animation',self.reverse),('Swap colours',self.swap_colours),('Mirror horizontal',lambda:self.mirror('x',True)),('Mirror vertical',lambda:self.mirror('y',True))]: pose.add_command(label=label,command=fn)
        m=menu('Machine',[('Manage machine profiles…',self.manage_profiles),('Save current as profile and associate…',self.save_profile),('Update current profile',self.update_profile),(None,None),('Light groups…',self.light_groups),('Background settings…',self.background_settings)])
        view_menu=menu('View',[('Fit playfield',self.reset_view),('Zoom in',lambda:self.zoom_view(1.25)),('Zoom out',lambda:self.zoom_view(1/1.25)),('Toggle background',self.toggle_background),('Toggle shape overlay',lambda:(self.show_shape.set(not self.show_shape.get()),self.draw())),('Save application preferences',self.save_preferences),('Reset workspace layout',self.reset_layout)])
        view_menu.add_checkbutton(label='Project panel',variable=self.project_panel_visible,command=self.apply_project_panel_visibility)
        playback=menu('Playback',[('Play animation',self.play),('Play solo',self.play_solo),('Play selection',self.play_selection),('Play / pause',self.toggle_playback),('Pause',self.pause),('First frame',lambda:self.jump_frame(False)),('Last frame',lambda:self.jump_frame(True)),('Step backward one frame',lambda:self.step_frame(-1)),('Step forward one frame',lambda:self.step_frame(1)),('Stop / Edit',self.edit),(None,None),('Open YAML show…',self.open_show)])
        playback.add_checkbutton(label='Loop playback',variable=self.loop)
        speeds=tk.Menu(playback,tearoff=False); playback.add_cascade(label='Preview speed',menu=speeds)
        for speed in EXPORT_SPEEDS: speeds.add_radiobutton(label=f'{speed:g}×',variable=self.speed_var,value=f'{speed:g}×',command=self.change_speed)
        menu('Export',[('Export MPF show…',self.export),('Export and play show…',lambda:self.export(True)),('Output settings…',self.output_settings)])
        help_menu=menu('Help',[('Tutorial / How to use ShowCreator (F1)',lambda:open_tutorial(self.root,ROOT/'TUTORIAL.txt')),('Keyboard shortcuts',lambda:messagebox.showinfo('Keyboard shortcuts','Ctrl+S: Save project\nCtrl+Z / Ctrl+Y: Undo / Redo\nAnimation list: F2 rename, Enter open\nSegment list: F2 rename, Ctrl+A, Ctrl+C, Ctrl+V\nCtrl+wheel: Zoom playfield\nWheel: Scale shape\nShift+wheel: Rotate shape')),('About',lambda:messagebox.showinfo('ShowCreator 4','ShowCreator 4 v0.33.5'))])
        self.tips_var=tk.BooleanVar(value=self.ui_prefs["hover_tooltips"]); help_menu.add_checkbutton(label='Hover tooltips',variable=self.tips_var,command=self.hover_help.toggle)
        self.root.bind('<F1>',lambda e:open_tutorial(self.root,ROOT/'TUTORIAL.txt'))
    def segment_context(self,event):
        if self.project.segments:
            i=self.list.nearest(event.y)
            if i not in self.selection_indices(): self.select_indices([i])
        m=tk.Menu(self.root,tearoff=False)
        for label,fn in self.segment_items: m.add_command(label=label,command=fn)
        m.add_command(label='Save selection as animation…',command=lambda:self.save_part('set'))
        try: m.tk_popup(event.x_root,event.y_root)
        finally: m.grab_release()
    def toggle_background(self):
        data=self.backgrounds.setdefault(self.view_identity(),{}); data['show']=not data.get('show',True); self.dirty=True; self.update_name(); self.draw()
    def reset_layout(self):
        self.settings.pop('panel_widths',None); self.navigator_widths.clear()
        self.project_panel_visible.set(True); self.apply_project_panel_visibility(remember=False)
        self.root.update_idletasks(); self.restore_widths()
        self.timeline_manual=False; self.timeline_zoom.set("1×"); self.timeline_offset=0.; self.ruler_units.set("Both"); self.fit_timeline(); self.reset_view()
    def add_recent(self,p):
        if Path(p).suffix.lower()!='.json': return
        p=str(Path(p).resolve()); self.recent=[p]+[x for x in self.recent if x!=p][:9]
    def populate_recent(self,menu):
        menu.delete(0,'end')
        for p in self.recent: menu.add_command(label=p,command=lambda p=p:self.open_path(p))
        if not self.recent: menu.add_command(label='No recent projects',state='disabled')
    def active_defaults(self):
        return {**self.defaults,**validated_defaults(self.profiles.get(self.project.machine,{}).get('output',{}))}
    def apply_profile_groups(self):
        profile=self.profiles.get(self.project.machine,{})
        if 'groups' in profile: self.project.groups=copy.deepcopy(profile['groups'])
    def profile_snapshot(self):
        return {'monitor':str(self.monitor_path().resolve()),'groups':copy.deepcopy(self.project.groups),'output':{k:getattr(self.project,k) for k in OUTPUT_KEYS},'metadata':copy.deepcopy(self.project.metadata),'background':copy.deepcopy(self.backgrounds.get(self.view_identity(),{}))}
    def save_profile(self):
        name=simpledialog.askstring('Machine profile','Profile name:',parent=self.root)
        if not name or not name.strip(): return
        name=name.strip()
        if name in self.profiles and not messagebox.askyesno('Replace profile',f'Replace {name}?'): return
        self.commit(); data=self.profile_snapshot(); self.checkpoint(); self.profiles[name]=data; self.project.machine=name; self.backgrounds['machine:'+name]=copy.deepcopy(data['background']); self.edit(); self.persist_settings()
    def update_profile(self):
        name=self.project.machine
        if not name or name not in self.profiles: return self.save_profile()
        self.commit(); self.profiles[name]=self.profile_snapshot(); self.persist_settings(); self.status.set('Updated machine profile: '+name)
    def manage_profiles(self):
        dialog=tk.Toplevel(self.root); dialog.title('Machine profiles'); dialog.transient(self.root)
        box=tk.Listbox(dialog,width=50,height=10,exportselection=False); box.pack(fill='both',expand=True,padx=10,pady=10)
        def refresh():
            box.delete(0,'end')
            for n in sorted(self.profiles,key=str.casefold): box.insert('end',n)
        def selected(): return box.get(box.curselection()[0]) if box.curselection() else None
        def copy_or_rename(rename):
            old=selected()
            if not old:return
            name=simpledialog.askstring('Machine profile','New name:',initialvalue=old,parent=dialog)
            if not name or not name.strip() or name.strip() in self.profiles:return
            name=name.strip(); self.profiles[name]=copy.deepcopy(self.profiles[old]); self.backgrounds['machine:'+name]=copy.deepcopy(self.backgrounds.get('machine:'+old,self.profiles[old].get('background',{})))
            if rename:
                del self.profiles[old]
                if self.project.machine==old: self.checkpoint(); self.project.machine=name; self.edit()
            self.persist_settings(); refresh()
        def delete():
            n=selected()
            if n and messagebox.askyesno('Delete profile',f'Delete {n}? Saved project files will not be changed.',parent=dialog):
                del self.profiles[n]; self.persist_settings(); refresh()
        for label,fn in [('Save current as new and associate…',lambda:(self.save_profile(),refresh())),('Rename…',lambda:copy_or_rename(True)),('Duplicate…',lambda:copy_or_rename(False)),('Delete',delete),('Close',dialog.destroy)]: ttk.Button(dialog,text=label,command=fn).pack(fill='x',padx=10,pady=2)
        refresh()
    def build_rgb(self,parent,endpoint):
        panel=ttk.LabelFrame(parent,text=endpoint.title()+' colour',padding=4,style=f'{endpoint}.TLabelframe'); panel.pack(fill='x',pady=3); self.colour_panels[endpoint]=panel
        for label,key,channel in [('R','cl_r',0),('G','cl_g',1),('B','cl_b',2),('A','cl_a',3)]:
            row=ttk.Frame(panel); row.pack(fill='x',pady=1)
            ttk.Label(row,text=label,width=2).pack(side='left')
            v=tk.StringVar(); self.pose_vars[endpoint][key]=v
            field=ttk.Entry(row,textvariable=v,width=4); field.pack(side='right',padx=(4,0)); field.bind('<Return>',lambda e:self.commit()); field.bind('<FocusOut>',lambda e:self.commit())
            track=tk.Canvas(row,width=105,height=20,highlightthickness=1,highlightbackground='#747474',takefocus=True,cursor='hand2'); track.pack(side='left',fill='x',expand=True)
            track.hover_hint=field.hover_hint=CHANNELS[label]+' (0–255). Drag the slider or type a value.'
            self.rgb_tracks[endpoint,key]=(track,channel,field)
            track.bind('<Configure>',lambda e:self.paint_rgb())
            track.bind('<Button-1>',lambda e,k=key,ep=endpoint:self.rgb_start(e,(ep,k)))
            track.bind('<B1-Motion>',lambda e,k=key,ep=endpoint:self.rgb_motion(e,(ep,k)))
            track.bind('<ButtonRelease-1>',lambda e:setattr(self,'rgb_drag',None))
            track.bind('<Left>',lambda e,k=key,ep=endpoint:self.rgb_key(e,(ep,k),-1))
            track.bind('<Right>',lambda e,k=key,ep=endpoint:self.rgb_key(e,(ep,k),1))
        row=ttk.Frame(panel); row.pack(fill='x',pady=(4,0))
        self.rgb_swatches[endpoint]=tk.Label(row,bg='#000000',relief='sunken',width=3,height=1); self.rgb_swatches[endpoint].pack(side='left',padx=(0,4))
        self.rgb_hexes[endpoint]=ttk.Label(row,text='#000000'); self.rgb_hexes[endpoint].pack(side='left')
        self.colour_buttons[endpoint]=ttk.Button(row,text='Choose',command=lambda:self.colour(endpoint)); self.colour_buttons[endpoint].pack(side='right')
        ttk.Button(panel,text='Colour presets…',command=lambda:self.colour_presets(endpoint)).pack(fill='x',pady=(3,0))
    def toggle_lock(self,value=None):
        self.commit(); ids=self.selection_indices()
        if not ids: return
        if value is None: value=not self.selected().locked
        if all(self.project.segments[i].locked==value for i in ids): return
        self.checkpoint()
        for i in ids: self.project.segments[i].locked=value
        self.edit()
    def locked_selection(self,ids):
        if any(self.project.segments[i].locked for i in ids):
            self.status.set('Unlock selected segments before editing'); return True
        return False
    def update_lock_controls(self):
        s=self.selected(); locked=bool(s and s.locked)
        self.lock_var.set(locked); self.lock_label.configure(text='Locked' if locked else 'Unlocked',state='normal' if s else 'disabled')
        def walk(w):
            for child in w.winfo_children():
                if isinstance(child,(ttk.Entry,ttk.Checkbutton,ttk.Combobox)):
                    child.configure(state='disabled' if locked or not s else 'readonly' if isinstance(child,ttk.Combobox) else 'normal')
                walk(child)
        walk(self.form)
        for panel in self.pose_panels: walk(panel)
        for box in self.pose_selectors.values(): box.configure(state='readonly' if s else 'disabled')
    def pose_ref(self, segment, endpoint):
        t=self.pose_choices[endpoint]
        if t==0: return segment.start
        if t==1: return segment.end
        return next((k['pose'] for k in segment.keyframes if k['time']==t),getattr(segment,endpoint))

    def pose_times(self,s):
        return [0.0]+[k['time'] for k in s.keyframes]+[1.0] if s else [0.0,1.0]

    def pose_name(self,t):
        return 'Start' if t==0 else 'End' if t==1 else f'Keyframe {t*100:.8g}%'

    def refresh_keyframes(self,s):
        if self.key_segment_index!=self.index:
            self.pose_choices={'start':0.0,'end':1.0}; self.key_segment_index=self.index
        times=self.pose_times(s)
        for side,default in [('start',0.0),('end',1.0)]:
            if self.pose_choices[side] not in times: self.pose_choices[side]=default
        if self.pose_choices['start']==self.pose_choices['end']:
            self.pose_choices['end']=1.0 if self.pose_choices['start']!=1.0 else 0.0
        for i,side in enumerate(('start','end')):
            t=self.pose_choices[side]; name=self.pose_name(t); box=self.pose_selectors[side]
            box.configure(values=[self.pose_name(x) for x in times],state='readonly' if s else 'disabled'); box.current(times.index(t))
            self.pose_panels[i].configure(text=f'Pose {i+1}: {name}')
            self.colour_panels[side].configure(text=f'Pose {i+1}: {name} colour')
        active=self.pose_choices[self.endpoint.get().lower()]; self.key_time=active if 0<active<1 else None
        self.key_button.configure(state='normal' if s and not s.locked else 'disabled')

    def set_pose_choice(self,side,t):
        other='end' if side=='start' else 'start'
        if self.pose_choices[other]==t: self.pose_choices[other]=self.pose_choices[side]
        self.pose_choices[side]=t; self.endpoint.set(side.title()); self.edit()

    def choose_keyframe(self,event=None,side='end'):
        s=self.selected()
        if not s: return
        i=self.pose_selectors[side].current()
        if i<0: return
        t=self.pose_times(s)[i]; self.commit(); self.set_pose_choice(side,t)

    def step_pose(self,side,delta):
        s=self.selected()
        if not s: return
        times=self.pose_times(s); i=times.index(self.pose_choices[side]); target=times[max(0,min(len(times)-1,i+delta))]
        self.commit(); self.set_pose_choice(side,target)

    def manage_effects(self):
        self.commit(); s=self.selected()
        if not s or s.locked: return
        self.pause()
        result=edit_effects(self.root,s.effects)
        if result is not None and result!=s.effects:
            self.checkpoint(); s.effects=result; self.edit()

    def manage_keyframes(self):
        self.commit(); s=self.selected()
        if not s or s.locked: return
        self.pause()
        win=tk.Toplevel(self.root); win.title('Intermediate keyframes'); win.transient(self.root); win.grab_set()
        ttk.Label(win,text='Keyframes use a percentage of segment duration. Easing applies from the previous pose.').pack(padx=10,pady=8)
        rows=ttk.Treeview(win,columns=('time','easing'),show='headings',height=8,selectmode='browse'); rows.heading('time',text='Position (%)'); rows.heading('easing',text='Incoming easing'); rows.pack(fill='both',expand=True,padx=10)
        pct=tk.StringVar(value='50'); ease=tk.StringVar(value='Linear')
        bar=ttk.Frame(win); bar.pack(fill='x',padx=10,pady=8)
        ttk.Label(bar,text='Position %').pack(side='left'); ttk.Entry(bar,textvariable=pct,width=10).pack(side='left')
        easing_box=ttk.Combobox(bar,textvariable=ease,values=('Linear','Ease in','Ease out','Ease in/out'),state='readonly',width=15); easing_box.pack(side='left',padx=5); easing_box.hover_hint='Easing from the preceding pose into this keyframe.'
        rows.hover_hint='Select a keyframe to change its position or easing; double-click to edit its pose.'
        def chosen():
            return int(rows.selection()[0]) if rows.selection() else None
        def refill(t=None):
            seg=self.selected(); rows.delete(*rows.get_children())
            for i,k in enumerate(seg.keyframes):
                rows.insert('','end',iid=str(i),values=(f"{k['time']*100:.8g}",k['easing']))
                if k['time']==t: rows.selection_set(str(i))
        def select(event=None):
            i=chosen()
            if i is not None:
                k=self.selected().keyframes[i]; pct.set(f"{k['time']*100:.8g}"); ease.set(k['easing'])
        def change(action):
            seg=self.selected(); i=chosen()
            if not seg or seg.locked: return
            if action in ('move','duplicate','delete','edit') and i is None: return
            old=seg.keyframes[i] if i is not None else None
            if action=='edit':
                win.destroy(); self.set_pose_choice(self.endpoint.get().lower(),old['time']); return
            if action=='delete':
                self.checkpoint(); seg.keyframes.pop(i); self.edit(); refill(); return
            try:
                t=round(float(pct.get())/100,12)
                if not 0<t<1 or any(k['time']==t and not (action=='move' and k is old) for k in seg.keyframes): raise ValueError()
            except ValueError:
                messagebox.showerror('Invalid position','Enter a unique percentage strictly between 0 and 100.',parent=win); return
            pose=copy.deepcopy(old['pose'] if action in ('move','duplicate') else seg.pose(t))
            self.checkpoint()
            if action=='move': seg.keyframes.pop(i)
            seg.keyframes.append(dict(time=t,pose=pose,easing=ease.get())); seg.keyframes.sort(key=lambda k:k['time'])
            self.set_pose_choice(self.endpoint.get().lower(),t); refill(t)
        rows.bind('<<TreeviewSelect>>',select); rows.bind('<Double-1>',lambda e:change('edit'))
        buttons=ttk.Frame(win); buttons.pack(fill='x',padx=10,pady=8)
        for label,action in [('Add','add'),('Move / easing','move'),('Duplicate','duplicate'),('Delete','delete'),('Edit pose','edit')]:
            button=ttk.Button(buttons,text=label,command=lambda a=action:change(a)); button.pack(side='left',padx=2)
            button.hover_hint={'add':'Sample the current animation at the entered percentage.','move':'Apply the entered percentage and incoming easing.','duplicate':'Copy the selected pose to a different percentage.','delete':'Remove the selected intermediate keyframe.','edit':'Edit the selected keyframe in the active pose panel.'}[action]
        ttk.Button(win,text='Done',command=win.destroy).pack(pady=(0,8)); refill(self.key_time)

    def colour_presets(self,endpoint):
        self.commit(); s=self.selected()
        if not s or s.locked: return
        win=tk.Toplevel(self.root); win.title('Colour presets'); win.transient(self.root); win.grab_set()
        rows=ttk.Treeview(win,columns=('rgba',),show='tree headings',height=10); rows.heading('#0',text='Preset'); rows.heading('rgba',text='RGBA'); rows.pack(fill='both',expand=True,padx=8,pady=8)
        builtin={'White':[255,255,255,255],'Red':[255,0,0,255],'Green':[0,255,0,255],'Blue':[0,0,255,255],'Yellow':[255,255,0,255],'Cyan':[0,255,255,255],'Magenta':[255,0,255,255],'Black':[0,0,0,255],'Transparent':[0,0,0,0]}
        values={}
        def refresh():
            rows.delete(*rows.get_children()); values.clear()
            for custom,items in ((False,builtin),(True,self.presets)):
                for name,rgba in items.items():
                    item=rows.insert('','end',text=name+(' (custom)' if custom else ''),values=(' '.join(map(str,rgba)),)); values[item]=(custom,name,rgba)
        def selected():
            return values.get(rows.selection()[0]) if rows.selection() else None
        def apply():
            item=selected(); seg=self.selected()
            if not item or not seg or seg.locked: return
            self.checkpoint(); self.pose_ref(seg,endpoint).update(zip(('cl_r','cl_g','cl_b','cl_a'),item[2])); self.endpoint.set(endpoint.title()); self.edit(); win.destroy()
        def save():
            name=simpledialog.askstring('Save colour preset','Preset name:',parent=win)
            if not name or not name.strip(): return
            name=name.strip()
            if name in self.presets and not messagebox.askyesno('Replace preset',f'Replace {name}?',parent=win): return
            self.presets[name]=[round(self.pose_ref(s,endpoint)[k]) for k in ('cl_r','cl_g','cl_b','cl_a')]; self.persist_settings(); refresh()
        def delete():
            item=selected()
            if item and item[0] and messagebox.askyesno('Delete preset',f'Delete {item[1]}?',parent=win):
                del self.presets[item[1]]; self.persist_settings(); refresh()
        bar=ttk.Frame(win); bar.pack(fill='x',padx=8,pady=8)
        for label,fn in [('Apply',apply),('Save current RGBA…',save),('Delete custom',delete),('Close',win.destroy)]: ttk.Button(bar,text=label,command=fn).pack(side='left',padx=2)
        rows.bind('<Double-1>',lambda e:apply()); refresh(); win.grab_set()
    def paint_rgb(self):
        segment=self.selected()
        for (endpoint,key),(track,channel,field) in self.rgb_tracks.items():
            pose=self.pose_ref(segment,endpoint) if segment else None; value=max(0,min(255,round(pose[key]))) if pose else 0
            track.delete('all'); w=max(2,track.winfo_width()); h=max(2,track.winfo_height()); field.configure(state='normal' if pose and not segment.locked else 'disabled')
            for x in range(w):
                color=[round(255*x/(w-1))]*3 if channel==3 else [0,0,0]; color[min(channel,2)]=round(255*x/(w-1)); track.create_line(x,0,x,h,fill='#%02x%02x%02x'%tuple(color))
            if pose:
                x=round(value*(w-1)/255); track.create_rectangle(max(0,x-3),1,min(w-1,x+3),h-2,outline='white',width=2)
        for endpoint,swatch in self.rgb_swatches.items():
            pose=self.pose_ref(segment,endpoint) if segment else None; rgb=[max(0,min(255,round(pose[k]))) for k in ('cl_r','cl_g','cl_b')] if pose else [0,0,0]; color='#%02X%02X%02X'%tuple(rgb); swatch.configure(bg=color); self.rgb_hexes[endpoint].configure(text=color if pose else '—')
    def rgb_start(self,event,key):
        if not self.selected() or self.selected().locked: return
        self.commit(); self.pause(); self.solo_project=None; self.solo_offset=0; self.preview=False; self.frame=0
        self.endpoint.set(key[0].title()); event.widget.focus_set(); self.rgb_drag=(key,False); self.rgb_motion(event,key)
    def rgb_motion(self,event,key):
        if not self.selected() or not self.rgb_drag or self.rgb_drag[0]!=key: return
        value=max(0,min(255,round(255*event.x/max(1,event.widget.winfo_width()-1))))
        self.set_rgb(key,value,drag=True)
    def rgb_key(self,event,key,direction):
        if self.selected():
            p=self.pose_ref(self.selected(),key[0]); self.endpoint.set(key[0].title()); self.set_rgb(key,round(p[key[1]])+direction*(10 if event.state&1 else 1))
        return 'break'
    def set_rgb(self,key,value,drag=False):
        s=self.selected()
        if not s or s.locked: return
        p=self.pose_ref(s,key[0]); value=max(0,min(255,int(value))); field=key[1]
        if p[field]==value: return
        if not drag or not self.rgb_drag[1]:
            self.checkpoint()
            if drag: self.rgb_drag=(key,True)
        self.pause(); self.solo_project=None; self.solo_offset=0; self.preview=False; self.frame=0; p[field]=value; self.pose_changed()
    def selected(self): return self.project.segments[self.index] if 0<=self.index<len(self.project.segments) else None
    def update_name(self):
        animation=Path(self.project.current_set).stem if self.project.current_set else 'Untitled animation'
        changed=self.set_baseline!=self.project.segments
        name=self.project_name+(' *' if self.dirty else '')
        segment=self.selected()
        trail=animation+(' *' if changed else '')+(' / '+segment.name if segment else '')
        self.root.title(f"{name} / {animation} — ShowCreator 4")
        self.name_label.configure(text=trail)
        if hasattr(self,'machine_label'): self.machine_label.set('Machine: '+(self.project.machine or 'Custom monitor'))
        if hasattr(self,'project_label'): self.project_label.set('Project: '+name)
        if hasattr(self,'animation_tree'): self.refresh_project_panel()
    def build_project_panel(self,pane,left):
        self.project_panel=ttk.Frame(pane,padding=5); self.project_panel_before=left
        self._navigator_visible=False; self._navigator_signature=None; self._animation_cache={}; self.animation_paths={}
        header=ttk.Frame(self.project_panel); header.pack(fill='x')
        ttk.Label(header,text='PROJECT',style='Title.TLabel').pack(side='left')
        hide=ttk.Button(header,text='‹',width=2,command=self.toggle_project_panel); hide.pack(side='right'); hide.hover_hint='Hide the project navigator.'
        self.navigator_name=ttk.Label(self.project_panel,font=('TkDefaultFont',11,'bold'),wraplength=155); self.navigator_name.pack(anchor='w',pady=(6,2))
        self.navigator_machine=ttk.Label(self.project_panel,wraplength=155); self.navigator_machine.pack(anchor='w')
        self.navigator_stats=ttk.Label(self.project_panel,wraplength=155); self.navigator_stats.pack(anchor='w',pady=(2,4))
        ttk.Button(self.project_panel,text='Project settings…',command=self.project_settings).pack(fill='x')
        ttk.Separator(self.project_panel).pack(fill='x',pady=6)
        ttk.Label(self.project_panel,text='ANIMATIONS',style='Title.TLabel').pack(anchor='w')
        ttk.Button(self.project_panel,text='Animation library…',command=self.library_browser).pack(fill='x',pady=(2,0))
        actions=ttk.Frame(self.project_panel); actions.pack(side='bottom',fill='x',pady=(4,0))
        for i,(label,hint,fn) in enumerate([('+','Create and name a new animation.',self.new_set),('Copy','Duplicate current animation',self.duplicate_animation),('−','Delete current animation',self.delete_animation),('Save','Save current animation',self.save_animation)]):
            button=ttk.Button(actions,text=label,command=fn,padding=3); button.grid(row=i//2,column=i%2,sticky='ew',padx=1,pady=1); button.hover_hint=hint
        actions.columnconfigure((0,1),weight=1)
        frame=ttk.Frame(self.project_panel); frame.pack(fill='both',expand=True,pady=3)
        self.animation_tree=ttk.Treeview(frame,columns=('details',),show='tree headings',selectmode='browse',height=6)
        self.animation_tree.heading('#0',text='Animation'); self.animation_tree.heading('details',text='Details')
        self.animation_tree.column('#0',width=110,minwidth=65,stretch=True); self.animation_tree.column('details',width=86,minwidth=65,stretch=False)
        scroll=ttk.Scrollbar(frame,orient='vertical',command=self.animation_tree.yview); scroll.pack(side='right',fill='y'); self.animation_tree.configure(yscrollcommand=scroll.set); self.animation_tree.pack(fill='both',expand=True)
        self.animation_tree.hover_hint='Click an animation to open it. Double-click or F2 to rename; right-click for management.'
        self.animation_tree.bind('<ButtonRelease-1>',self.navigator_click); self.animation_tree.bind('<Double-ButtonRelease-1>',self.navigator_rename); self.animation_tree.bind('<F2>',self.navigator_rename); self.animation_tree.bind('<Return>',self.navigator_click); self.animation_tree.bind('<Button-3>',self.navigator_context)
        self.apply_project_panel_visibility(remember=False)
    def navigator_active_id(self):
        return next((key for key,p in self.animation_paths.items() if p is not None and self.workspace and p.relative_to(self.workspace).as_posix()==self.project.current_set),'draft')
    def refresh_project_panel(self):
        self.navigator_name.configure(text=self.project_name+(' *' if self.dirty else ''))
        self.navigator_machine.configure(text='Machine: '+(self.project.machine or 'Custom monitor'))
        files=animation_files(self.workspace) if self.workspace else []
        self.navigator_stats.configure(text=f'{len(self.renderer.lights)} LEDs · {len(files)} saved animations · MPF')
        paths={}; rows=[]; changed=self.set_baseline!=self.project.segments
        active='draft'
        for p in files:
            key=p.relative_to(self.workspace).as_posix(); paths[key]=p
            current=p.relative_to(self.workspace).as_posix()==self.project.current_set
            if current:
                active=key; segments=self.project.segments; info=(len(segments),schedule(segments)[1])
            else:
                try:
                    st=p.stat(); stamp=(st.st_mtime_ns,st.st_size)
                    cached=self._animation_cache.get(p)
                    if not cached or cached[0]!=stamp:
                        segments=load_component(p); cached=(stamp,(len(segments),schedule(segments)[1])); self._animation_cache[p]=cached
                    info=cached[1]
                except Exception: info=None
            name=p.stem if p.parent.name=='animations' and p.suffix.lower()=='.scset' else f'{p.stem} ({p.parent.name}/{p.suffix[1:]})'
            rows.append((key,name+(' *' if current and changed else ''),self.animation_details(info)))
        self._animation_cache={p:v for p,v in self._animation_cache.items() if p in files}
        if active=='draft':
            paths['draft']=None; rows.insert(0,('draft','Untitled animation'+(' *' if changed else ''),self.animation_details((len(self.project.segments),schedule(self.project.segments)[1]))))
        self.animation_paths=paths; signature=(str(self.workspace),tuple(rows),active)
        tree=self.animation_tree
        if signature!=self._navigator_signature:
            tree.delete(*tree.get_children());
            for key,name,details in rows: tree.insert('','end',iid=key,text=name,values=(details,))
            self._navigator_signature=signature
        if tree.selection()!=(active,): tree.selection_set(active); tree.focus(active); tree.see(active)
    @staticmethod
    def animation_details(info):
        return f'{info[0]} seg · {info[1]*STEP_MS/1000:.2f}s' if info is not None else 'Unreadable'
    def navigator_target(self,event):
        if getattr(event,'keysym','') in ('F2','Return'): return self.animation_tree.focus()
        return self.animation_tree.identify_row(event.y)
    def navigator_switch(self,key):
        if key not in self.animation_paths: return False
        p=self.animation_paths[key]
        if p is not None and key!=self.navigator_active_id(): self.load_set('replace',p)
        self.update_name()
        return p is not None and self.workspace is not None and (self.workspace/self.project.current_set).resolve()==p.resolve()
    def navigator_click(self,event):
        self.navigator_switch(self.navigator_target(event))
        return 'break'
    def navigator_rename(self,event):
        key=self.navigator_target(event)
        if self.navigator_switch(key): self.rename_animation()
        return 'break'
    def navigator_context(self,event):
        key=self.navigator_target(event)
        if key not in self.animation_paths: return 'break'
        menu=tk.Menu(self.root,tearoff=False)
        def run(fn):
            if key==self.navigator_active_id() or self.navigator_switch(key): fn()
        if self.animation_paths[key] is not None:
            for label,fn in [('Open',lambda:None),('Rename…',self.rename_animation),('Duplicate…',self.duplicate_animation),('Delete…',self.delete_animation),('Save animation',self.save_animation)]: menu.add_command(label=label,command=lambda fn=fn:run(fn))
        else: menu.add_command(label='Save animation',command=lambda:run(self.save_animation))
        try: menu.tk_popup(event.x_root,event.y_root)
        finally: menu.grab_release()
        return 'break'
    def toggle_project_panel(self):
        self.project_panel_visible.set(not self.project_panel_visible.get()); self.apply_project_panel_visibility()
    def capture_navigator_widths(self):
        key='shown' if self._navigator_visible else 'hidden'
        self.navigator_widths[key]=[self.horizontal.sash_coord(i)[0] for i in range(len(self.horizontal.panes())-1)]
    def apply_project_panel_visibility(self,remember=True):
        visible=self.project_panel_visible.get()
        if remember and visible==self._navigator_visible: return
        if remember: self.capture_navigator_widths()
        if visible and not self._navigator_visible:
            self.horizontal.add(self.project_panel,before=self.project_panel_before,width=205,minsize=155,stretch='never')
        elif not visible and self._navigator_visible: self.horizontal.forget(self.project_panel)
        self._navigator_visible=visible
        self.project_toggle.configure(text='Hide project' if visible else 'Show project')
        if visible:
            self.project_bar_label.pack_forget(); self.machine_bar_label.pack_forget()
        else:
            self.project_bar_label.pack(side='left',padx=(12,8)); self.machine_bar_label.pack(side='left',padx=8)
        if remember: self.root.after_idle(self.restore_widths)
    def checkpoint(self):
        self.undo_stack.append((copy.deepcopy(self.project),self.index)); self.undo_stack=self.undo_stack[-100:]; self.redo_stack.clear(); self.dirty=True; self.update_name()
    def undo(self):
        if self.undo_stack:
            self.redo_stack.append((copy.deepcopy(self.project),self.index)); self.project,self.index=self.undo_stack.pop(); self.multi=[]; self.restore_renderer(); self.edit(); self.refresh(); self.dirty=True; self.update_name()
    def redo(self):
        if self.redo_stack:
            self.undo_stack.append((copy.deepcopy(self.project),self.index)); self.project,self.index=self.redo_stack.pop(); self.multi=[]; self.restore_renderer(); self.edit(); self.refresh(); self.dirty=True; self.update_name()
    def monitor_path(self):
        p=Path(self.project.monitor); return p if p.is_absolute() else ROOT/p
    def group_path(self): return self.monitor_path().with_suffix('.groups.json')
    def init_groups(self):
        identity=str(self.monitor_path().resolve())
        if self.project.group_monitor==identity:
            migrate_light_states(self.project,self.renderer.lights); return
        data=read_preferences(self.group_path())
        self.project.groups=copy.deepcopy(data.get('groups',DEFAULT_GROUPS))
        self.project.group_states={}
        self.project.light_states={}
        self.project.group_monitor=identity
    def restore_renderer(self):
        self.renderer=self.make_renderer(self.monitor_path()); self.init_groups()
    def light_groups(self):
        self.commit(); self.pause()
        dialog=tk.Toplevel(self.root); dialog.title('Light groups'); dialog.transient(self.root)
        dialog.geometry('850x650'); dialog.minsize(760,540)
        groups=copy.deepcopy(self.project.groups); states=copy.deepcopy(self.project.light_states)
        panel=ttk.Frame(dialog,padding=10); panel.pack(fill='both',expand=True)
        top=ttk.Frame(panel); top.pack(fill='x')
        tree=ttk.Treeview(panel,columns=('count','visible','enabled'),show='tree headings',height=7,selectmode='browse')
        tree.heading('#0',text='Group'); tree.column('#0',width=200)
        for key,label in [('count','Lights'),('visible','Visible'),('enabled','Export enabled')]: tree.heading(key,text=label); tree.column(key,width=110,anchor='center')
        tree.pack(fill='x',pady=6)
        ttk.Label(panel,text='Double-click Visible or Export enabled to toggle. Overlapping groups: last action wins. Mixed means some lights are on.').pack(anchor='w')
        fields=ttk.Frame(panel); fields.pack(fill='x',pady=5)
        name=tk.StringVar(dialog); patterns=tk.StringVar(dialog); search=tk.StringVar(dialog)
        for label,var in [('Group name',name),('Patterns (comma-separated)',patterns)]:
            row=ttk.Frame(fields); row.pack(fill='x'); ttk.Label(row,text=label,width=26).pack(side='left'); ttk.Entry(row,textvariable=var).pack(side='left',fill='x',expand=True)
        row=ttk.Frame(panel); row.pack(fill='x'); ttk.Label(row,text='Filter lights').pack(side='left'); ttk.Entry(row,textvariable=search).pack(side='left',fill='x',expand=True)
        light_panel=ttk.Frame(panel); light_panel.pack(fill='both',expand=True)
        lights=tk.Listbox(light_panel,selectmode='extended',exportselection=False,height=8); lights.pack(side='left',fill='both',expand=True)
        scroll=ttk.Scrollbar(light_panel,command=lights.yview); scroll.pack(side='right',fill='y'); lights.configure(yscrollcommand=scroll.set)
        current=[None]; manual=set(); shown=[]
        def fill_lights(*_):
            nonlocal shown
            shown=[n for n in self.renderer.lights if search.get().lower() in n.lower()]; lights.delete(0,'end')
            for i,n in enumerate(shown):
                lights.insert('end',f"{n}   [V: {'On' if states.get(n,{}).get('visible',True) else 'Off'} / E: {'On' if states.get(n,{}).get('enabled',True) else 'Off'}]")
                if n in manual: lights.selection_set(i)
        def capture(_=None):
            manual.difference_update(shown); manual.update(shown[i] for i in lights.curselection())
        lights.bind('<<ListboxSelect>>',capture); search.trace_add('write',fill_lights)
        def refresh_tree(select=None):
            m=memberships(self.renderer.lights,groups)
            for g in tree.get_children():
                if g not in groups and g!='Other': tree.delete(g)
            for g in list(groups)+['Other']:
                members=[n for n,v in m.items() if g in v]
                values=(len(members),group_status(members,states,'visible'),group_status(members,states,'enabled'))
                if tree.exists(g): tree.item(g,values=values)
                else: tree.insert('','end',iid=g,text=g,values=values)
            if select in tree.get_children() and tree.selection()!=(select,): tree.selection_set(select)
        def select_group(_=None):
            sel=tree.selection()
            if not sel: return
            g=sel[0]; current[0]=g; name.set(g); patterns.set(', '.join(groups.get(g,{}).get('patterns',[]))); manual.clear(); manual.update(groups.get(g,{}).get('lights',[])); fill_lights()
        tree.bind('<<TreeviewSelect>>',select_group)
        def toggle(e):
            g=tree.identify_row(e.y); col=tree.identify_column(e.x)
            if g and col in ('#2','#3'):
                key='visible' if col=='#2' else 'enabled'; members=group_members(self.renderer.lights,groups,g)
                set_light_states(members,states,key,group_status(members,states,key)!='Yes'); refresh_tree(g); fill_lights()
        tree.bind('<Double-1>',toggle)
        def clear():
            current[0]=None; tree.selection_remove(*tree.selection()); name.set(''); patterns.set(''); manual.clear(); fill_lights()
        def apply_group():
            g=name.get().strip(); old=current[0]
            if not g or g=='Other' or old=='Other' or (g in groups and g!=old): messagebox.showerror('Group name','Choose a unique name other than Other.',parent=dialog); return
            capture()
            if old in groups and old!=g: groups.pop(old)
            groups[g]={'patterns':[p.strip() for p in patterns.get().split(',') if p.strip()], 'lights':sorted(manual)}; current[0]=g; refresh_tree(g)
        def delete():
            g=current[0]
            if g in groups: groups.pop(g); clear(); refresh_tree()
        def all_state(key,value):
            set_light_states(self.renderer.lights,states,key,value)
            refresh_tree(current[0]); fill_lights()
        for label,fn in [('New group',clear),('Add / update group',apply_group),('Delete group',delete),('Show all',lambda:all_state('visible',True)),('Hide all',lambda:all_state('visible',False)),('Enable all',lambda:all_state('enabled',True)),('Disable all',lambda:all_state('enabled',False))]: ttk.Button(top,text=label,command=fn).pack(side='left',padx=2)
        def selected_state(key,value):
            selected=[shown[i] for i in lights.curselection()]
            capture(); set_light_states(selected,states,key,value)
            refresh_tree(current[0]); fill_lights()
        individual=ttk.Frame(panel); individual.pack(fill='x')
        ttk.Label(individual,text='Selected lights:').pack(side='left')
        for label,key,value in [('Show','visible',True),('Hide','visible',False),('Enable','enabled',True),('Disable','enabled',False)]:
            ttk.Button(individual,text=label,command=lambda k=key,v=value:selected_state(k,v)).pack(side='left',padx=2)
        ttk.Label(panel,text='Select individual lights to add alongside patterns; click Add / update group before OK. Other is automatic.').pack(anchor='w')
        def accept():
            if groups!=self.project.groups:
                try:
                    path=self.group_path(); tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps({'groups':groups},indent=2),encoding='utf-8'); tmp.replace(path)
                except OSError as exc: messagebox.showerror('Cannot save groups',str(exc),parent=dialog); return
            if groups!=self.project.groups or states!=self.project.light_states:
                self.checkpoint(); self.project.groups=groups; self.project.light_states=states; self.edit()
            dialog.destroy()
        buttons=ttk.Frame(panel); buttons.pack(fill='x'); ttk.Button(buttons,text='OK',command=accept).pack(side='right'); ttk.Button(buttons,text='Cancel',command=dialog.destroy).pack(side='right')
        refresh_tree(); fill_lights(); dialog.bind('<Escape>',lambda e:dialog.destroy()); dialog.wait_visibility(); dialog.grab_set(); self.root.wait_window(dialog)

    def refresh(self):
        self.update_name(); self.updating=True; self.list.delete(0,'end')
        for i,s in enumerate(self.project.segments): self.list.insert('end',f'{i+1:02}  {s.name}'+(' [FX]' if any(e['enabled'] for e in s.effects) else '')+(' [locked]' if s.locked else '')+(' [off]' if not s.active else ''))
        s=self.selected(); self.refresh_keyframes(s)
        self.effects_button.configure(text=f'Effects ({len(s.effects) if s else 0})…',state='normal' if s and not s.locked else 'disabled')
        if s:
            self.multi=[i for i in self.multi if 0<=i<len(self.project.segments)] if self.index in self.multi else [self.index]
            for i in self.multi: self.list.selection_set(i)
            self.list.activate(self.index); self.list.see(self.index)
            for k,v in self.vars.items(): v.set(getattr(s,k))
            for ep,store in self.pose_vars.items():
                for k,v in store.items(): v.set(str(self.pose_ref(s,ep)[k]))
            self.shape_selected=s.image_name
        else:
            for k,v in self.vars.items(): v.set(False if isinstance(v,tk.BooleanVar) else '')
            for store in self.pose_vars.values():
                for v in store.values(): v.set('')
            self.shape_selected=None
        self.refresh_timing(s)
        total=len(self.project.segments)
        self.segment_position.configure(text=f'Segment {self.index+1} / {total}' if s else 'No segments')
        self.prev_segment.configure(state='normal' if s and self.index>0 else 'disabled')
        self.next_segment.configure(state='normal' if s and self.index<total-1 else 'disabled')
        for button in self.colour_buttons.values(): button.configure(state='normal' if s and not s.locked else 'disabled')
        self.pose_tools.configure(state='normal' if s and not s.locked else 'disabled')
        self.refresh_shape_preview()
        self.update_lock_controls(); self.updating=False; self.paint_rgb(); self.refresh_quick_groups()
        self.status.set(f'{len(self.renderer.lights)} lights • {len(self.project.segments)} segments'); self.draw()
        if total!=self.timeline_count:
            self.timeline_count=total
            if not self.timeline_manual: self.root.after_idle(self.fit_timeline)
        self.root.after_idle(self.reveal_track)
    def refresh_timing(self,s):
        for (key,unit),var in self.timing_display.items():
            if s is None: var.set(''); continue
            frames=max(1,s.duration//STEP_MS) if key=='duration' else s.delaysteps
            var.set(str(frames) if unit=='frames' else f'{frames*STEP_MS/1000:.3f}')
    def commit_timing(self,key,unit):
        s=self.selected()
        if self.updating or not s or s.locked: return
        frames=max(1,s.duration//STEP_MS) if key=='duration' else s.delaysteps
        try:
            value=float(self.timing_display[key,unit].get())
            if not math.isfinite(value): raise ValueError()
            value=max(1 if key=='duration' else 0,math.floor((value if unit=='frames' else value*1000/STEP_MS)+.5))
        except (ValueError,OverflowError):
            self.refresh_timing(s); return
        if value!=frames:
            self.vars[key].set(value*STEP_MS if key=='duration' else value)
            self.commit()
        self.refresh_timing(self.selected())
    def commit(self):
        if self.updating or not self.selected() or self.selected().locked: return
        s=self.selected(); candidate=copy.deepcopy(s)
        try:
            for k,v in self.vars.items(): setattr(candidate,k,max(0 if k=='delaysteps' else 33,int(v.get())) if k in ('duration','delaysteps') else v.get())
            for ep,store in self.pose_vars.items():
                p=self.pose_ref(candidate,ep)
                for k,v in store.items():
                    val=float(v.get()); assert np.isfinite(val)
                    p[k]=max(0,min(255,val)) if k.startswith('cl_') else val
        except (ValueError,AssertionError): return
        candidate.name=candidate.name.strip() or s.name
        if candidate!=s:
            self.checkpoint(); self.project.segments[self.index]=candidate; self.pause(); self.solo_project=None; self.solo_offset=0; self.preview=False; self.refresh()
    def output_settings(self):
        self.commit(); self.pause()
        dialog=tk.Toplevel(self.root); dialog.title('Output settings'); dialog.transient(self.root); dialog.resizable(False,False)
        panel=ttk.Frame(dialog,padding=16); panel.pack(fill='both',expand=True)
        mode=tk.StringVar(dialog,value=self.project.mode); blend=tk.StringVar(dialog,value=self.project.blend)
        threshold=tk.StringVar(dialog,value=str(self.project.threshold)); version=tk.StringVar(dialog,value=str(self.project.show_version)); speed=tk.StringVar(dialog,value=f'{self.project.export_speed:g}×')
        last_frame=tk.StringVar(dialog,value=self.project.last_frame)
        for row,(label,var,values) in enumerate([('Mode',mode,['Colour','B/W','Transparent']),('Blend',blend,['Additive','Mask']),('Show version',version,['4','5','6']),('Threshold (0–255)',threshold,None),('Export speed',speed,[f'{v:g}×' for v in EXPORT_SPEEDS]),('Last frame',last_frame,['None','Blank','Transparent'])]):
            ttk.Label(panel,text=label).grid(row=row,column=0,sticky='w',padx=(0,16),pady=5)
            widget=ttk.Combobox(panel,textvariable=var,values=values,state='readonly',width=19) if values else ttk.Entry(panel,textvariable=var,width=21)
            widget.grid(row=row,column=1,sticky='ew',pady=5)
        ttk.Label(panel,text='Export speed does not change preview playback.',wraplength=320).grid(row=6,column=0,columnspan=2,sticky='w',pady=(8,10))
        meta_frame=ttk.LabelFrame(panel,text='Export metadata',padding=6); meta_frame.grid(row=7,column=0,columnspan=2,sticky='ew')
        meta={k:tk.BooleanVar(dialog,value=self.project.metadata.get(k,False)) for k in METADATA_KEYS}
        for k,label in zip(METADATA_KEYS,['Tool version','Export date/time','Project name','Animation statistics','Light groups']): ttk.Checkbutton(meta_frame,text=label,variable=meta[k]).pack(anchor='w')
        ttk.Label(meta_frame,text='User comment (saved with project)').pack(anchor='w'); comment=tk.Text(meta_frame,height=3,width=38,wrap='word'); comment.pack(fill='x'); comment.insert('1.0',self.project.comment)
        def accept(event=None,save_defaults=False):
            try:
                t=int(threshold.get()); v=int(version.get()); sp=float(speed.get().rstrip('×'))
                if not 0<=t<=255 or v not in (4,5,6) or sp not in EXPORT_SPEEDS: raise ValueError
            except ValueError:
                messagebox.showerror('Invalid settings','Enter a whole-number threshold from 0 to 255 and select a valid version and speed.',parent=dialog); return
            values=(mode.get(),blend.get(),t,v,sp,last_frame.get())
            metadata={k:v.get() for k,v in meta.items()}; note=comment.get("1.0","end-1c")
            if metadata!=self.project.metadata or note!=self.project.comment or values!=(self.project.mode,self.project.blend,self.project.threshold,self.project.show_version,self.project.export_speed,self.project.last_frame):
                self.checkpoint(); self.project.mode,self.project.blend,self.project.threshold,self.project.show_version,self.project.export_speed,self.project.last_frame=values; self.project.metadata=metadata; self.project.comment=note; self.edit()
            if save_defaults:
                self.defaults=dict(zip(OUTPUT_KEYS,values)); self.metadata_defaults=metadata; self.persist_settings()
                messagebox.showinfo('Defaults saved','These output settings will be used for new animations.',parent=dialog)
            dialog.destroy()
        buttons=ttk.Frame(panel); buttons.grid(row=8,column=0,columnspan=2,sticky='e')
        ttk.Button(buttons,text='Save as defaults',command=lambda:accept(save_defaults=True)).pack(side='left',padx=4)
        ttk.Button(buttons,text='Cancel',command=dialog.destroy).pack(side='left',padx=4)
        ttk.Button(buttons,text='OK',command=accept).pack(side='left')
        dialog.bind('<Escape>',lambda e:dialog.destroy()); dialog.bind('<Return>',lambda e: accept() if e.widget is not comment else None)
        dialog.protocol('WM_DELETE_WINDOW',dialog.destroy)
        dialog.update_idletasks(); dialog.geometry(f'+{self.root.winfo_rootx()+max(0,(self.root.winfo_width()-dialog.winfo_reqwidth())//2)}+{self.root.winfo_rooty()+max(0,(self.root.winfo_height()-dialog.winfo_reqheight())//2)}')
        dialog.wait_visibility(); dialog.grab_set(); dialog.focus_set(); self.root.wait_window(dialog)
    def browse_segment(self,delta):
        target=self.index+delta
        if self.selected() and 0<=target<len(self.project.segments):
            self.commit(); self.multi=[target]; self.index=target; self.edit()
    def select(self,e):
        if self.updating or self.shape_dialog is not None: return
        if not self.list.curselection():
            self.multi=[]; self.index=-1; self.edit(); return
        self.multi=list(self.list.curselection()); i=self.list.index('active')
        if i not in self.multi: i=self.multi[0]
        if i!=self.index: self.index=i; self.edit()
    def select_click(self,event):
        if not self.project.segments: return 'break'
        i=self.list.nearest(event.y); self.list.focus_set()
        if event.state & 1:
            anchor=max(0,min(self.selection_anchor,len(self.project.segments)-1)); ids=list(range(min(anchor,i),max(anchor,i)+1))
        elif event.state & 4:
            ids=sorted(set(self.selection_indices()) ^ {i}); self.selection_anchor=i
        else: ids=[i]; self.selection_anchor=i
        self.multi=ids; self.index=i if i in ids else (ids[0] if ids else -1); self.edit(); return 'break'
    def select_all(self,event=None):
        self.select_indices(range(len(self.project.segments))); return 'break'
    def selection_indices(self):
        return sorted(i for i in self.multi if 0<=i<len(self.project.segments)) if self.index in self.multi else ([self.index] if self.selected() else [])
    def select_indices(self,indices):
        self.multi=list(indices); self.index=self.multi[0] if self.multi else -1; self.selection_anchor=max(0,self.index); self.edit()

    def restore_widths(self):
        visible=self._navigator_visible; key='shown' if visible else 'hidden'; count=len(self.horizontal.panes())-1
        widths=self.navigator_widths.get(key)
        if not isinstance(widths,list) or len(widths)!=count or not all(type(x) is int and x>0 for x in widths):
            old=self.settings.get('panel_widths')
            if not isinstance(old,list) or len(old)!=3 or not all(type(x) is int and x>0 for x in old): old=[225,781,1007]
            widths=[205]+[x+211 for x in old] if visible else old
        for i,x in enumerate(widths): self.horizontal.sash_place(i,x,0)
    def refresh_shape_preview(self):
        seg=self.selected(); self.shape_button.configure(state='normal' if seg and not seg.locked else 'disabled')
        name=seg.image_name if seg else None
        self.shape_name_label.configure(text=name or 'No segment selected')
        key=(tuple(self.shape_dirs()),name)
        if key==self.shape_preview_key: return
        self.shape_preview_key=key; self.shape_preview_photo=None
        if name:
            try: self.shape_preview_photo=self.make_shape_thumbnail(name,48)
            except (OSError,ValueError): pass
        self.shape_button.configure(image=self.shape_preview_photo or '')

    def make_shape_thumbnail(self,name,size):
        with Image.open(shape_source(name,self.shape_dirs())) as src: im=src.convert('RGBA')
        im.thumbnail((size,size)); bg=Image.new('RGBA',(size,size),'#303030'); bg.alpha_composite(im,((size-im.width)//2,(size-im.height)//2))
        return ImageTk.PhotoImage(bg)

    def close_shape_picker(self):
        dialog=self.shape_dialog; target=self.shape_target
        # Keep the picker guard active during destruction/focus-out callbacks.
        if dialog is not None and dialog.winfo_exists(): dialog.destroy()
        self.shape_dialog=None; self.shape_canvas=None; self.thumbs=[]; self.shape_target=None
        if target is not None:
            project,index,multi,anchor,choices,endpoint=target
            if self.project is project and 0<=index<len(project.segments):
                self.index=index; self.multi=list(multi); self.selection_anchor=anchor
                self.pose_choices=dict(choices); self.endpoint.set(endpoint); self.key_segment_index=index
                self.refresh(); self.list.focus_set()

    def open_shape_picker(self):
        if self.shape_dialog is not None: self.shape_dialog.lift(); return
        seg=self.selected()
        if not seg or seg.locked: return
        self.commit()
        seg=self.selected()
        if not seg or seg.locked: return
        self.shape_target=(self.project,self.index,self.selection_indices(),self.selection_anchor,dict(self.pose_choices),self.endpoint.get())
        self.shape_selected=seg.image_name
        dialog=self.shape_dialog=tk.Toplevel(self.root); dialog.title('Choose shape image'); dialog.geometry('480x460'); dialog.minsize(250,200); dialog.transient(self.root)
        panel=ttk.Frame(dialog,padding=8); panel.pack(fill='both',expand=True)
        scope=ttk.Combobox(panel,textvariable=self.shape_scope,values=('All shapes','Project shapes'),state='readonly'); scope.pack(fill='x'); scope.bind('<<ComboboxSelected>>',lambda e:self.reload_shapes()); scope.hover_hint='Choose all available shapes or only project shapes.'
        ttk.Label(panel,text='Click an image to assign it to the selected segment.').pack(anchor='w',pady=4)
        ttk.Button(panel,text='Cancel',command=self.close_shape_picker).pack(side='bottom',anchor='e')
        body=ttk.Frame(panel); body.pack(fill='both',expand=True)
        self.shape_canvas=tk.Canvas(body,highlightthickness=0); scrollbar=ttk.Scrollbar(body,orient='vertical',command=self.shape_canvas.yview); self.shape_canvas.configure(yscrollcommand=scrollbar.set); scrollbar.pack(side='right',fill='y'); self.shape_canvas.pack(side='left',fill='both',expand=True)
        self.shape_canvas.hover_hint='Click a shape to assign it. Scroll to browse.'
        self.shape_canvas.bind('<Configure>',lambda e:self.draw_shapes()); self.shape_canvas.bind('<Button-1>',self.pick_shape)
        for ev in ('<MouseWheel>','<Button-4>','<Button-5>'): self.shape_canvas.bind(ev,self.scroll_shapes)
        dialog.protocol('WM_DELETE_WINDOW',self.close_shape_picker); dialog.bind('<Escape>',lambda e:self.close_shape_picker())
        self.reload_shapes(); dialog.wait_visibility(); dialog.grab_set(); dialog.focus_set()

    def draw_shapes(self):
        c=self.shape_canvas
        if c is None: return
        c.delete('all'); width=max(1,c.winfo_width()); cols=max(1,width//75); cell=width/cols; self.shape_columns=cols; self.shape_cell=cell
        for i,(name,photo) in enumerate(zip(self.shape_names,self.thumbs)):
            x=(i%cols)*cell; y=(i//cols)*62
            c.create_rectangle(x+2,y+2,x+cell-2,y+60,fill='#b9d6ed' if name==self.shape_selected else '#dddddd',outline='#658cb1' if name==self.shape_selected else '#aaaaaa'); c.create_image(x+cell/2,y+21,image=photo); c.create_text(x+cell/2,y+49,text=Path(name).stem,font=('TkDefaultFont',8),width=max(10,int(cell-4)))
        c.configure(scrollregion=(0,0,width,math.ceil(len(self.shape_names)/cols)*62))
    def pick_shape(self,e):
        if self.shape_canvas is None or self.shape_target is None: return
        project,index,_,_,_,_=self.shape_target
        if self.project is not project or not 0<=index<len(project.segments):
            self.close_shape_picker(); return
        i=int(self.shape_canvas.canvasy(e.y)//62)*self.shape_columns+min(self.shape_columns-1,int(e.x//self.shape_cell)); s=project.segments[index]
        if not s.locked and 0<=i<len(self.shape_names):
            try:
                name=self.shape_names[i]
                if name!=s.image_name:
                    if self.workspace: name=copy_asset(shape_source(name,self.shape_dirs()),self.workspace/'shapes').name
                    self.index=index; self.checkpoint(); s.image_name=name
                    self.close_shape_picker(); self.edit()
                else: self.close_shape_picker()
            except Exception as exc: messagebox.showerror('Shape error',str(exc),parent=self.shape_dialog or self.root)
    def scroll_shapes(self,e):
        self.shape_canvas.yview_scroll(-1 if e.num==4 or (e.num!=5 and e.delta>0) else 1,'units'); return 'break'
    def refresh_quick_groups(self):
        names=list(self.project.groups)+['Other']
        signature=tuple((n,group_status(group_members(self.renderer.lights,self.project.groups,n),self.project.light_states,'enabled')) for n in names)
        if signature==self.group_signature: return
        self.group_signature=signature
        for child in self.quick_groups.winfo_children(): child.destroy()
        self.quick_vars={}
        for n,status in signature:
            var=tk.StringVar(value={'Yes':'1','No':'0','Mixed':'mixed','Empty':'0'}[status]); self.quick_vars[n]=var
            cb=ttk.Checkbutton(self.quick_groups,text=n+(' (mixed)' if status=='Mixed' else ''),variable=var,onvalue='1',offvalue='0',command=lambda name=n,st=status:self.quick_toggle(name,st!='Yes'))
            cb.hover_hint='Toggle export inclusion for lights in this group; overlapping groups share light states.'
            if status=='Mixed': cb.state(['alternate'])
            if status=='Empty': cb.state(['disabled'])
            cb.pack(anchor='w')
        ttk.Button(self.quick_groups,text='Manage…',command=self.light_groups).pack(fill='x')
    def quick_toggle(self,name,value):
        self.commit(); self.checkpoint(); set_light_states(group_members(self.renderer.lights,self.project.groups,name),self.project.light_states,'enabled',value); self.edit()
    def rename_clicked(self,event):
        i=self.list.nearest(event.y)
        box=self.list.bbox(i)
        if box and box[1]<=event.y<box[1]+box[3]:
            self.commit(); self.select_indices([i]); self.rename_segment()
        return 'break'
    def rename_segment(self,event=None):
        self.commit(); s=self.selected()
        if not s or len(self.selection_indices())!=1 or self.locked_selection([self.index]): return 'break'
        name=simpledialog.askstring('Rename segment','Segment name:',initialvalue=s.name,parent=self.root)
        if name is not None:
            name=name.strip()
            if not name: messagebox.showerror('Segment name','Enter a non-empty name.',parent=self.root)
            elif name!=s.name:
                self.checkpoint(); s.name=name; self.edit()
        return 'break'
    def add(self):
        names={s.name for s in self.project.segments}; number=1
        while f'Segment {number}' in names: number+=1
        seg=Segment(name=f'Segment {number}')
        try:
            if self.workspace: seg=collect_shapes([seg],self.shape_dirs(),self.workspace/'shapes')[0]
        except Exception as exc: messagebox.showerror('Add segment failed',str(exc)); return
        self.checkpoint(); self.project.segments.append(seg); self.index=len(self.project.segments)-1; self.multi=[]; self.edit(); self.reload_shapes()
    def duplicate(self):
        ids=self.selection_indices()
        if not ids: return
        self.checkpoint(); copies=[copy.deepcopy(self.project.segments[i]) for i in ids]
        for seg in copies: seg.name+=' copy'; seg.locked=False
        at=ids[-1]+1; self.project.segments[at:at]=copies; self.select_indices(range(at,at+len(copies)))
    def remove(self):
        ids=self.selection_indices()
        if not ids or self.locked_selection(ids): return
        self.checkpoint()
        for i in reversed(ids): self.project.segments.pop(i)
        i=min(ids[0],len(self.project.segments)-1); self.select_indices([i] if i>=0 else [])
    def move(self,n):
        ids=self.selection_indices(); total=len(self.project.segments)
        if not ids or min(ids)+n<0 or max(ids)+n>=total or self.locked_selection(set(ids)|{i+n for i in ids}): return
        self.checkpoint(); segs=self.project.segments
        for i in (ids if n<0 else reversed(ids)): segs[i],segs[i+n]=segs[i+n],segs[i]
        self.select_indices([i+n for i in ids])
    def toggle_selection(self,value):
        ids=self.selection_indices()
        if not ids or self.locked_selection(ids): return
        self.checkpoint()
        for i in ids: self.project.segments[i].active=value
        self.edit()
    def colour(self,endpoint=None):
        self.commit(); s=self.selected()
        if s and not s.locked:
            if endpoint: self.endpoint.set(endpoint.title())
            p=self.pose_ref(s,self.endpoint.get().lower()); rgb,_=colorchooser.askcolor(tuple(int(p[k]) for k in ('cl_r','cl_g','cl_b')))
            if rgb: self.checkpoint(); p.update(dict(zip(('cl_r','cl_g','cl_b'),rgb))); self.edit()
    def copy_pose(self, source=None):
        self.commit(); s=self.selected()
        if s and not s.locked:
            source=source or self.endpoint.get().lower(); target='end' if source=='start' else 'start'
            a,b=self.pose_ref(s,source),self.pose_ref(s,target)
            if a!=b:
                self.checkpoint(); b.update(copy.deepcopy(a)); self.edit()
    def swap_poses(self):
        self.commit(); s=self.selected()
        if s and not s.locked:
            a,b=self.pose_ref(s,'start'),self.pose_ref(s,'end')
            if a!=b:
                self.checkpoint(); old=copy.deepcopy(a); a.update(b); b.update(old); self.edit()
    def swap_colours(self):
        self.commit(); s=self.selected()
        if s and not s.locked:
            a,b=self.pose_ref(s,'start'),self.pose_ref(s,'end'); keys=('cl_r','cl_g','cl_b','cl_a')
            if any(a[k]!=b[k] for k in keys):
                self.checkpoint()
                for k in keys: a[k],b[k]=b[k],a[k]
                self.edit()
    def reverse(self):
        self.commit(); s=self.selected()
        if s and not s.locked:
            self.checkpoint(); s.reverse_poses(); self.pose_choices={'start':0.0,'end':1.0}; self.edit()
    def mirror(self, axis, both=False):
        self.commit(); s=self.selected()
        if not s or s.locked: return
        self.checkpoint()
        for p in ([s.start,s.end]+[k['pose'] for k in s.keyframes]) if both else [self.pose_ref(s,self.endpoint.get().lower())]:
            p[axis]=(400 if axis=='x' else 800)-p[axis]
            p['rot']=-p['rot']; p['sc_'+axis]=-p['sc_'+axis]
        self.edit()
    def preview_project(self):
        return self.solo_project if self.solo_project is not None else self.project
    def play_solo(self):
        self.play_scope('Current segment')
    def prepare_scope(self):
        self.commit(); self.pause(); self.solo_project=None; self.solo_offset=0
        scope=self.playback_scope.get(); self.preview_scope=scope
        if scope=='Current segment':
            s=self.selected()
            if not s: return False
            self.solo_offset=next((start for seg,base,start,end in schedule(self.project.segments)[0] if seg is s),0)
            self.solo_project=copy.copy(self.project); solo=copy.deepcopy(s)
            solo.active=True; solo.delaysteps=0; solo.followprevious=False; solo.startOn=False; solo.EndOn=False
            self.solo_project.segments=[solo]; self.solo_project.last_frame='None'
        elif scope=='Selected segments':
            ids=self.selection_indices()
            if not ids: return False
            self.solo_project=copy.copy(self.project); self.solo_project.segments=subset_segments(self.project.segments,ids)
            self.solo_offset=min((start for seg,base,start,end in schedule(self.project.segments)[0] if any(seg is self.project.segments[i] for i in ids)),default=0)
        return bool(frame_count(self.preview_project()))
    def scope_changed(self,event=None):
        self.commit(); self.edit()
    def play_scope(self,scope):
        self.commit(); self.playback_scope.set(scope); self.edit(); self.toggle_playback()
    def update_transport(self):
        self.play_button.configure(image=self.transport_icons['pause' if self.playing else 'play'])
        self.play_button.hover_hint='Pause playback' if self.playing else 'Play / resume playback'
    def geometry(self,p,s):
        ox,oy,z=self.transform
        h,w=self.renderer.shape(s.image_name).shape[:2]
        center=np.array([ox+(p['x']-25)*z,oy+(p['y']-50)*z])
        angle=math.radians(p['rot']); co,si=math.cos(angle),math.sin(angle)
        matrix=np.array([[co,-si],[si,co]])
        half=np.maximum(4,np.array([w*abs(p['sc_x']),h*abs(p['sc_y'])])*z/2)
        return center,matrix,half
    def handles(self,p,s):
        center,matrix,half=self.geometry(p,s)
        handles={(i,j):center+matrix@(half*np.array([i,j])) for i,j in [(-1,-1),(0,-1),(1,-1),(1,0),(1,1),(0,1),(-1,1),(-1,0)]}
        handles['rotate']=center+matrix@np.array([0,-half[1]-28])
        return handles
    def editable(self):
        return self.selected() and not self.selected().locked and not self.preview and hasattr(self,'transform')
    def pose_changed(self):
        s=self.selected()
        if s is None: return
        p=self.pose_ref(s,self.endpoint.get().lower()); self.updating=True
        for ep,store in self.pose_vars.items():
            for k,v in store.items(): v.set(str(self.pose_ref(s,ep)[k]))
        total=len(self.project.segments)
        self.segment_position.configure(text=f'Segment {self.index+1} / {total}' if s else 'No segments')
        self.prev_segment.configure(state='normal' if s and self.index>0 else 'disabled')
        self.next_segment.configure(state='normal' if s and self.index<total-1 else 'disabled')
        for button in self.colour_buttons.values(): button.configure(state='normal' if s and not s.locked else 'disabled')
        self.updating=False; self.update_name(); self.paint_rgb(); self.draw()
    def drag_start(self,e):
        if not self.editable(): return
        self.canvas.focus_set(); s=self.selected(); p=self.pose_ref(s,self.endpoint.get().lower()); center,matrix,half=self.geometry(p,s); mouse=np.array([e.x,e.y]); local=matrix.T@(mouse-center)
        mode=None
        for key,point in self.handles(p,s).items():
            if np.linalg.norm(mouse-point)<=10: mode=key; break
        if mode is None and np.all(np.abs(local)<=half+4): mode='move'
        if mode is None: return
        self.dragging=(mode,mouse,copy.deepcopy(p),center,matrix,half,self.transform[2]); self.drag_checkpoint=False
    def drag_move(self,e):
        if not self.dragging or not self.editable(): return
        mode,origin,old,center,matrix,half,z=self.dragging; mouse=np.array([e.x,e.y]); delta=mouse-origin; p=self.pose_ref(self.selected(),self.endpoint.get().lower()); new=copy.deepcopy(old)
        if mode=='move': new.update(x=round(old['x']+delta[0]/z,3),y=round(old['y']+delta[1]/z,3))
        elif mode=='rotate':
            a=math.atan2(*(mouse-center)[::-1]); b=math.atan2(*(origin-center)[::-1]); d=math.degrees(a-b); new['rot']=round(old['rot']+(d+180)%360-180,3)
        else:
            local=matrix.T@delta; axes=np.array(mode); ratio=np.maximum(.02,1+axes*local/half)
            if e.state&1:
                k=int(np.argmax(np.abs(ratio-1))); ratio[:]=ratio[k]
            for i,key in enumerate(('sc_x','sc_y')):
                if axes[i] or e.state&1: new[key]=round(math.copysign(max(.005,abs(old[key])*ratio[i]),old[key]),5)
        if new!=p:
            if not self.drag_checkpoint: self.checkpoint(); self.drag_checkpoint=True
            p.update(new); self.pose_changed()
    def drag_end(self,e): self.dragging=None
    def wheel(self,e):
        direction=1 if getattr(e,'num',None)==4 or getattr(e,'delta',0)>0 else -1
        if e.state&4:
            self.zoom_view(1.25**direction,(e.x,e.y)); return 'break'
        if not self.editable(): return
        self.canvas.focus_set(); self.checkpoint(); p=self.pose_ref(self.selected(),self.endpoint.get().lower())
        if e.state&1: p['rot']=round(p['rot']+5*direction,3)
        else:
            for k in ('sc_x','sc_y'): p[k]=round(math.copysign(max(.005,abs(p[k])*1.1**direction),p[k]),5)
        self.pose_changed(); return 'break'
    def nudge(self,e):
        directions={'Left':(-1,0),'Right':(1,0),'Up':(0,-1),'Down':(0,1)}
        if not self.editable() or e.keysym not in directions: return
        self.checkpoint(); p=self.pose_ref(self.selected(),self.endpoint.get().lower()); dx,dy=directions[e.keysym]; step=10 if e.state&1 else 1; p['x']+=dx*step; p['y']+=dy*step; self.pose_changed(); return 'break'
    def draw_handles(self,s):
        c=self.canvas; p=self.pose_ref(s,self.endpoint.get().lower()); center,matrix,half=self.geometry(p,s); handles=self.handles(p,s); color=POSE_MARKERS[self.endpoint.get().lower()]
        if self.show_path.get() and s.keyframes:
            points=[self.geometry(p,s)[0] for p in [s.start]+[k['pose'] for k in s.keyframes]+[s.end]]
            c.create_line(*np.array(points).ravel(),fill='#bbc5d2',dash=(4,4))
        elif self.show_path.get():
            other=self.pose_ref(s,'end' if self.endpoint.get()=='Start' else 'start'); target,_,_=self.geometry(other,s); c.create_line(*center,*target,fill='#bbc5d2',dash=(4,4)); x,y=target; c.create_oval(x-5,y-5,x+5,y+5,outline=POSE_MARKERS['end' if self.endpoint.get()=='Start' else 'start'],width=2)
        other=self.pose_ref(s,'end' if self.endpoint.get()=='Start' else 'start'); ghost=self.handles(other,s)
        c.create_line(*np.array([ghost[k] for k in [(-1,-1),(1,-1),(1,1),(-1,1),(-1,-1)]]).ravel(),fill=POSE_MARKERS['end' if self.endpoint.get()=='Start' else 'start'],dash=(3,4),width=1)
        corners=[handles[k] for k in [(-1,-1),(1,-1),(1,1),(-1,1),(-1,-1)]]; c.create_line(*np.array(corners).ravel(),fill=color,width=2,dash=(5,3)); c.create_line(*handles[(0,-1)],*handles['rotate'],fill=color,width=2)
        for k,(x,y) in handles.items():
            if k=='rotate': c.create_oval(x-6,y-6,x+6,y+6,fill=color,outline='white')
            else: c.create_rectangle(x-5,y-5,x+5,y+5,fill=color,outline='white')
        x,y=center; c.create_line(x-8,y,x+8,y,fill=color,width=2); c.create_line(x,y-8,x,y+8,fill=color,width=2)
    def view_identity(self):
        return 'workspace:'+str(self.workspace) if self.workspace else ('machine:'+self.project.machine if self.project.machine else str(self.monitor_path().resolve()))
    def sync_view(self):
        identity=self.view_identity()
        if identity!=self.view_monitor:
            self.view_monitor=identity; self.view_pan=(0.,0.)
            self.background_key=None; self.background_image=None; self.background_cache=None
            self.zoom_label.configure(text=f'Fit {self.view_zoom*100:.0f}%')
    def reset_view(self):
        self.view_zoom=1.; self.view_pan=(0.,0.); self.draw()
    def zoom_view(self,factor,point=None):
        if not hasattr(self,'transform') or self.dragging: return
        new=max(.125,min(4.,self.view_zoom*factor)); ratio=new/self.view_zoom
        w,h=self.canvas.winfo_width(),self.canvas.winfo_height()
        x,y=point or (w/2,h/2); px,py=self.view_pan
        self.view_pan=(x-w/2+(px+w/2-x)*ratio,y-h/2+(py+h/2-y)*ratio)
        self.view_zoom=new
        self.draw()
    def pan_start(self,e):
        if self.dragging: return 'break'
        self.pan_origin=(e.x,e.y,*self.view_pan); self.canvas.configure(cursor='fleur'); return 'break'
    def pan_move(self,e):
        if self.pan_origin:
            x,y,px,py=self.pan_origin; self.view_pan=(px+e.x-x,py+e.y-y); self.draw()
        return 'break'
    def pan_end(self,e):
        self.pan_origin=None; self.canvas.configure(cursor=''); return 'break'
    def hover_leave(self,e=None):
        self.hover_position=None; self.hover_text.set('Ctrl+wheel: zoom • middle/right drag: pan')
    def hover_light(self,e):
        self.hover_position=(e.x,e.y); self.update_hover()
    def update_hover(self):
        if self.hover_position is None: return
        x,y=self.hover_position
        names=[self.hover_items[i] for i in reversed(self.canvas.find_overlapping(x-2,y-2,x+2,y+2)) if i in self.hover_items]
        if not names:
            self.hover_text.set('Ctrl+wheel: zoom • middle/right drag: pan'); return
        name=names[0]; q=self.preview_project()
        groups=sorted(memberships([name],q.groups)[name],key=str.casefold)
        state='Enabled' if name in allowed_lights(q,[name]) else 'Export disabled'
        self.hover_text.set(f'{name} • {", ".join(groups)} • {state}')
    def background_settings(self):
        self.pause(); self.sync_view(); identity=self.view_identity()
        old=copy.deepcopy(self.backgrounds.get(identity,{})); data=old if isinstance(old,dict) else {}
        dialog=tk.Toplevel(self.root); dialog.title('Playfield background'); dialog.transient(self.root); dialog.grab_set()
        body=ttk.Frame(dialog,padding=12); body.pack(fill='both',expand=True)
        path=tk.StringVar(value=data.get('path','')); show=tk.BooleanVar(value=data.get('show',True))
        brightness=tk.IntVar(value=data.get('brightness',65)); opacity=tk.IntVar(value=data.get('opacity',100))
        def browse():
            value=filedialog.askopenfilename(parent=dialog,initialdir=self.folder('background',ROOT),filetypes=[('Images','*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff'),('All files','*')])
            if value: path.set(value); self.remember_folder('background',value); apply()
        def apply(*_):
            value=path.get()
            if value and value!=self.background_key:
                try:
                    with Image.open(value) as im: image=ImageOps.exif_transpose(im).convert('RGB'); image.thumbnail((2048,4096))
                except (OSError,ValueError,Image.DecompressionBombError) as exc:
                    messagebox.showerror('Background could not be opened',str(exc),parent=dialog); return False
                self.background_key=value; self.background_image=image; self.background_cache=None
            self.backgrounds[identity]={'path':value,'show':show.get(),'brightness':brightness.get(),'opacity':opacity.get()}; self.draw(); return True
        def cancel():
            self.backgrounds[identity]=old; self.background_key=None; self.background_image=None; self.background_cache=None; self.draw(); dialog.destroy()
        def accept():
            if apply():
                try:
                    if self.workspace and path.get(): self.backgrounds[identity]['path']=str(copy_asset(path.get(),self.workspace/'playfield'))
                    self.dirty=True; self.update_name(); dialog.destroy()
                except Exception as exc: messagebox.showerror('Background copy failed',str(exc),parent=dialog)
        ttk.Label(body,text='Use a cropped, top-down playfield image. It fills the monitor rectangle.',wraplength=420).pack(anchor='w')
        row=ttk.Frame(body); row.pack(fill='x',pady=6)
        ttk.Entry(row,textvariable=path,width=45,state='readonly').pack(side='left',fill='x',expand=True)
        ttk.Button(row,text='Browse…',command=browse).pack(side='left'); ttk.Button(row,text='Remove',command=lambda:(path.set(''),apply())).pack(side='left')
        ttk.Checkbutton(body,text='Show background',variable=show,command=apply).pack(anchor='w')
        for label,var in [('Brightness',brightness),('Opacity',opacity)]:
            row=ttk.Frame(body); row.pack(fill='x'); ttk.Label(row,text=label,width=12).pack(side='left')
            ttk.Scale(row,from_=0,to=100,variable=var,command=apply).pack(side='left',fill='x',expand=True); ttk.Label(row,textvariable=var,width=4).pack(side='left')
        row=ttk.Frame(body); row.pack(fill='x',pady=(8,0)); ttk.Button(row,text='Cancel',command=cancel).pack(side='right'); ttk.Button(row,text='OK',command=accept).pack(side='right')
        dialog.protocol('WM_DELETE_WINDOW',cancel)
    def background_region(self,ox,oy,scale,left,top,pw,ph):
        data=self.backgrounds.get(self.view_identity(),{})
        if not isinstance(data,dict) or not data.get('show',True) or not data.get('path'): return None
        path=data['path']
        if path!=self.background_key:
            self.background_key=path; self.background_image=None; self.background_cache=None
            try:
                with Image.open(path) as im: self.background_image=ImageOps.exif_transpose(im).convert('RGB'); self.background_image.thumbnail((2048,4096))
            except (OSError,ValueError,Image.DecompressionBombError): self.status.set('Background unavailable: '+Path(path).name)
        im=self.background_image
        if im is None: return None
        brightness=max(0,min(100,float(data.get('brightness',65))))/100
        opacity=max(0,min(100,float(data.get('opacity',100))))/100
        key=(path,ox,oy,scale,left,top,pw,ph,brightness,opacity)
        if self.background_cache and self.background_cache[0]==key: return self.background_cache[1]
        sx=im.width/(350*scale); sy=im.height/(700*scale)
        image=im.transform((pw,ph),Image.Transform.AFFINE,(sx,0,(left-ox)*sx,0,sy,(top-oy)*sy),resample=Image.Resampling.BILINEAR)
        image=ImageEnhance.Brightness(image).enhance(brightness)
        image=Image.blend(Image.new('RGB',(pw,ph),'#080b10'),image,opacity)
        self.background_cache=(key,image); return image
    def draw(self):
        c=self.canvas; w=c.winfo_width(); h=c.winfo_height()
        if w<20 or h<20: return
        self.sync_view(); c.delete('all'); self.hover_items={}
        scale=min((w-20)/350,(h-20)/700)*self.view_zoom
        px,py=self.view_pan
        ox=(w-350*scale)/2+px; oy=(h-700*scale)/2+py; self.transform=(ox,oy,scale)
        self.zoom_label.configure(text=f'Fit {self.view_zoom*100:.0f}%')
        q=self.preview_project(); s=self.selected(); poses=self.renderer.poses(q,min(self.frame,max(0,frame_count(q)-1))) if self.preview else ([(s,self.pose_ref(s,self.endpoint.get().lower()))] if s else [])
        c.create_rectangle(ox,oy,ox+350*scale,oy+700*scale,fill='#080b10',outline='#737e8b')
        try:
            # Keep the photograph inside the playfield, but render shapes across
            # the entire visible workspace, including off-playfield positions.
            left=max(0,math.ceil(ox)); top=max(0,math.ceil(oy)); right=min(w,math.floor(ox+350*scale)); bottom=min(h,math.floor(oy+700*scale))
            pw,ph=right-left,bottom-top
            bg=self.background_region(ox,oy,scale,left,top,pw,ph) if pw>0 and ph>0 else None
            if self.show_shape.get() and poses:
                base=Image.new('RGB',(w,h),'#171b22')
                if pw>0 and ph>0:
                    base.paste(bg if bg is not None else Image.new('RGB',(pw,ph),'#000000'),(left,top))
                yy,xx=np.mgrid[:h,:w]; xy=np.column_stack(((xx.ravel()-ox)/scale+25,(yy.ravel()-oy)/scale+50))
                overlay=Image.fromarray(self.renderer.render(q,poses,xy).reshape(h,w,3))
                base=ImageChops.screen(base,overlay)
                self.photo=ImageTk.PhotoImage(base); c.create_image(0,0,anchor='nw',image=self.photo)
                c.create_rectangle(ox,oy,ox+350*scale,oy+700*scale,outline='#737e8b')
            elif bg is not None:
                self.photo=ImageTk.PhotoImage(bg); c.create_image(left,top,anchor='nw',image=self.photo)
            colors=self.renderer.render(q,poses)
            _, active_frames=schedule(q.segments)
            released=self.preview and self.frame>=active_frames and q.last_frame=='Transparent'
            if released: c.create_text(w/2,oy+12,text='Transparent ending • lights released',fill='#cbd5e1',anchor='n')
            visible=allowed_lights(q,self.renderer.lights,"visible"); enabled=allowed_lights(q,self.renderer.lights)
            for (name,(x,y)),rgb in zip(self.renderer.lights.items(),colors):
                if name not in visible: continue
                if name not in enabled: rgb=(0,0,0)
                x=ox+(x-25)*scale; y=oy+(y-50)*scale
                col='#'+''.join(f'{v:02x}' for v in rgb)
                geometry=self.renderer.light_geometry.get(name,LightGeometry())
                points=[v for dx,dy in geometry.vertices() for v in (x+dx*scale,y+dy*scale)]
                item=c.create_polygon(*points,fill='' if released or name not in enabled else col,outline='#b2b9c4',dash=(2,3) if released or name not in enabled else (),tags=('light',))
                self.hover_items[item]=name
            if s and not self.preview and not s.locked:
                self.draw_handles(s)
        except (OSError,ValueError) as exc: c.create_text(w/2,h/2,text=str(exc),fill='white',width=w-20)
        self.update_hover()
        total=frame_count(q); self.updating=True; self.scrub.configure(to=total); self.scrub.set(self.frame); self.updating=False; self.time_label.configure(text=f'{self.frame}/{total} fr\n{self.frame*STEP_MS/1000:.2f} / {total*STEP_MS/1000:.2f} s  •  '+((self.preview_scope or 'Playback') if self.preview else (self.pose_name(self.pose_choices[self.endpoint.get().lower()])+' pose'))); self.draw_timeline()
    def fit_timeline(self):
        height=self.vertical.winfo_height()
        if height<100: return
        wanted=self.timeline_height if self.timeline_manual else min(300, max(105,60+22*len(self.project.segments)))
        self.vertical.sash_place(0,0,max(260,height-8-min(wanted,max(85,height-268))))
        self.root.after_idle(self.reveal_track)
    def auto_fit_timeline(self):
        self.timeline_manual=False
        self.fit_timeline()
    def timeline_double(self,e):
        if self.vertical.identify(e.x,e.y): self.timeline_drag=False; self.auto_fit_timeline(); return 'break'
    def timeline_press(self,e):
        self.timeline_drag=bool(self.vertical.identify(e.x,e.y))
    def timeline_resize(self,e):
        if self.timeline_drag:
            self.timeline_manual=True; self.timeline_height=max(85,self.vertical.winfo_height()-self.vertical.sash_coord(0)[1]-8)
        self.timeline_drag=False
    def timeline_wheel(self,e):
        direction=-1 if getattr(e,'num',None)==4 or getattr(e,'delta',0)>0 else 1
        self.timeline.yview_scroll(direction*3,'units'); return 'break'
    def reveal_track(self):
        c=self.timeline; n=len(self.project.segments)
        if not 0<=self.index<n: return
        top=c.canvasy(0); height=c.winfo_height(); y=self.index*22; content=max(height,n*22)
        if y<top: c.yview_moveto(y/content)
        elif y+22>top+height: c.yview_moveto(max(0,y+22-height+21)/content)
    def timeline_metrics(self):
        total=max(1,frame_count(self.project)); visible=max(1.,total/float(self.timeline_zoom.get().rstrip('×')))
        if self.track_drag and self.track_drag.get('kind')!='reorder':
            visible=self.track_drag['visible']
        self.timeline_offset=max(0.,min(self.timeline_offset,max(0.,total-visible)))
        return total,visible,max(1,self.timeline.winfo_width()-170)/visible
    def zoom_timeline(self,event=None):
        self.timeline_offset=0.; self.draw_timeline()
    def scroll_timeline(self,action,*args):
        total,visible,_=self.timeline_metrics()
        if action=='moveto': self.timeline_offset=float(args[0])*total
        elif action=='scroll': self.timeline_offset+=int(args[0])*(visible*.9 if args[1]=='pages' else max(1,visible/10))
        self.draw_timeline()
    def copy_segment(self):
        self.commit(); ids=self.selection_indices()
        if ids: self.segment_clipboard=subset_segments(self.project.segments,ids); self.status.set(f'{len(ids)} segment(s) copied')
    def paste_segment(self):
        if not self.segment_clipboard: return
        self.commit(); self.checkpoint(); ids=self.selection_indices(); at=max(ids,default=-1)+1
        copies=copy.deepcopy(self.segment_clipboard)
        for seg in copies: seg.name+=' copy'; seg.locked=False
        self.project.segments[at:at]=copies; self.select_indices(range(at,at+len(copies)))
    def draw_timeline(self):
        c=self.timeline; ruler=self.timeline_ruler; c.delete('all'); ruler.delete('all'); w=c.winfo_width(); rows,_=schedule(self.project.segments); total,visible,ppf=self.timeline_metrics(); left=155; right=max(left+1,w-15)
        def xpos(f): return left+(f-self.timeline_offset)*ppf
        height=max(c.winfo_height(),22*len(self.project.segments)); c.configure(scrollregion=(0,0,w,height))
        self.timeline_scroll.set(self.timeline_offset/total,min(1,(self.timeline_offset+visible)/total))
        tick=max(1,math.ceil(visible/5)); first=math.ceil(self.timeline_offset/tick)*tick
        for f in range(first,int(self.timeline_offset+visible)+1,tick):
            x=xpos(f); c.create_line(x,0,x,height,fill='#424953'); ruler.create_text(x,16,text=(f'{f} fr' if self.ruler_units.get()=='Frames' else f'{f*STEP_MS/1000:.2f}s' if self.ruler_units.get()=='Seconds' else f'{f} fr\n{f*STEP_MS/1000:.2f}s'),fill='#aab5c4')
        active={id(s):(base,start,end) for s,base,start,end in rows}
        for i,s in enumerate(self.project.segments):
            y=i*22
            if i==self.index: c.create_rectangle(0,y,w,y+22,fill='#35465b',outline='')
            c.create_rectangle(0,y,left,y+22,fill='#35465b' if i==self.index else '#20252d',outline='')
            if id(s) in active:
                base,start,end=active[id(s)]
                for lo,hi,col in ((base,start,'#4b5563'),(start,end,['#527cbd','#9768bb','#338b83'][i%3])):
                    x1=max(left,xpos(lo)); x2=min(right,xpos(hi))
                    if x2>x1: c.create_rectangle(x1,y+3,x2,y+19,fill=col,outline='')
                for t in self.pose_times(s):
                    x=xpos(start+(end-start)*t)
                    if left<=x<=right:
                        side=next((side for side,value in self.pose_choices.items() if value==t),None) if i==self.index else None
                        c.create_polygon(x,y+5,x+5,y+11,x,y+17,x-5,y+11,fill=POSE_MARKERS.get(side,'#e3e8ef'),outline='#20252d')
            c.create_text(8,y+11,anchor='w',text=f'{i+1:02}  {s.name[:14]}'+(' FX' if any(e['enabled'] for e in s.effects) else '')+(' [lock]' if s.locked else '')+(' [off]' if not s.active else ''),fill='white' if s.active else '#a0a7b0')
        x=xpos(self.frame+(self.solo_offset if self.solo_project is not None else 0))
        if left<=x<=right: c.create_line(x,0,x,height,fill='#ffcc75',width=2); ruler.create_line(x,0,x,32,fill='#ffcc75',width=2)
        if self.track_drag and self.track_drag['kind']=='reorder':
            y=self.track_drag.get('target',self.index)*22; c.create_line(0,y,w,y,fill='#ffcc75',width=2)
    def track_hit(self,e):
        if e.widget is not self.timeline: return None
        i=int(self.timeline.canvasy(e.y)//22)
        if not 0<=i<len(self.project.segments): return None
        if e.x<150: return i,'reorder',None
        s=self.project.segments[i]; _,visible,ppf=self.timeline_metrics()
        for seg,base,start,end in schedule(self.project.segments)[0]:
            if seg is not s: continue
            x1=155+(start-self.timeline_offset)*ppf; x2=155+(end-self.timeline_offset)*ppf
            edge=min(6,max(1,(x2-x1)/3))
            # Select the nearest visible pose diamond; leave the top and
            # bottom of each bar edge available for duration resizing.
            if abs(self.timeline.canvasy(e.y)%22-11)<=5:
                right=max(156,self.timeline.winfo_width()-15)
                markers=[(abs(e.x-x),t) for t in self.pose_times(s)
                         for x in [x1+(x2-x1)*t] if 155<=x<=right and abs(e.x-x)<=5]
                if markers:
                    return i,'keyframe',min(markers)[1]
            if e.x<155: return i,'reorder',None
            if abs(e.x-x1)<=edge: kind='left'
            elif abs(e.x-x2)<=edge: kind='right'
            elif x1<e.x<x2: kind='move'
            else: return None
            return i,kind,(base,start,end,visible,ppf)
        return (i,'reorder',None) if e.x<155 else None
    def track_hover(self,e):
        if self.track_drag: return
        hit=self.track_hit(e); self.timeline.configure(cursor={'left':'sb_h_double_arrow','right':'sb_h_double_arrow','move':'fleur','reorder':'hand2','keyframe':'hand2'}.get(hit[1] if hit else '', ''))
        hint=TIMELINE_HINT
        if hit and hit[1]=='keyframe':
            i,_,t=hit; segment=self.project.segments[i]
            for seg,base,start,end in schedule(self.project.segments)[0]:
                if seg is segment:
                    hint=f'{self.pose_name(t)} • {start+(end-start)*t:g} fr • {(start+(end-start)*t)*STEP_MS/1000:.3f} s\nLeft-click: Pose 1. Right-click: Pose 2.'; break
        if self.timeline.hover_hint!=hint:
            self.timeline.hover_hint=hint; self.hover_help.enter(e)
    def timeline_right_click(self,e):
        hit=self.track_hit(e)
        if hit and hit[1]=='keyframe':
            self.select_timeline_pose(hit[0],hit[2],'end'); return 'break'
    def select_timeline_pose(self,i,t,side):
        self.commit(); self.multi=[i]; self.index=i; self.edit()
        self.set_pose_choice(side,t)
    def timeline_click(self,e):
        hit=self.track_hit(e)
        if hit:
            i,kind,data=hit
            if kind=='keyframe':
                self.select_timeline_pose(i,data,'start'); return 'break'
            self.commit(); self.multi=[i]; self.index=i; self.edit()
            if self.selected().locked: return
            d={'kind':kind,'index':i,'x':e.x,'y':self.timeline.canvasy(e.y),'changed':False,'target':i}
            if data:
                base,start,end,visible,ppf=data; d.update(base=base,start=start,end=end,visible=visible,ppf=ppf,delay=self.selected().delaysteps,duration=self.selected().duration)
            self.track_drag=d; return
        if self.solo_project is not None: self.pause(); self.solo_project=None; self.solo_offset=0
        self.playback_scope.set('Full animation'); self.preview_scope='Full animation'; self.preview=True
        total,_,ppf=self.timeline_metrics(); self.scrubbed(max(0,min(total,round(self.timeline_offset+(e.x-155)/ppf))))
    def track_motion(self,e):
        d=self.track_drag
        if not d: return
        if d['kind']=='reorder':
            d['target']=max(0,min(len(self.project.segments)-1,int(self.timeline.canvasy(e.y)//22))); self.draw_timeline(); return
        delta=round((e.x-d['x'])/d['ppf']); start,end,base=d['start'],d['end'],d['base']; kind=d['kind']
        if kind=='move': start=max(base,start+delta); end=start+(d['end']-d['start'])
        elif kind=='left': start=max(base,min(end-1,start+delta))
        else: end=max(start+1,end+delta)
        delay=d['delay'] if start==d['start'] else (start-base+1 if start>base else 0)
        duration=d['duration'] if end-start==d['end']-d['start'] else (end-start)*STEP_MS
        s=self.project.segments[d['index']]
        if (delay,duration)==(s.delaysteps,s.duration): return
        if not d['changed']: self.checkpoint(); d['changed']=True
        s.delaysteps=delay; s.duration=duration; self.vars['delaysteps'].set(delay); self.vars['duration'].set(duration); self.refresh_timing(s); self.draw()
    def track_release(self,e):
        d=self.track_drag
        if not d: return
        self.track_motion(e); self.track_drag=None
        if d['kind']=='reorder' and d['target']!=d['index'] and not self.locked_selection(range(min(d['target'],d['index']),max(d['target'],d['index'])+1)):
            self.checkpoint(); s=self.project.segments.pop(d['index']); self.project.segments.insert(d['target'],s); self.index=d['target']; self.multi=[self.index]
        self.refresh()
    def scrubbed(self,v):
        if not self.updating:
            if not self.preview and not self.prepare_scope(): return
            self.pause(); self.preview=True; self.frame=max(0,min(frame_count(self.preview_project()),round(float(v)))); self.draw()
    def seek_frame(self, target):
        if not self.preview or self.preview_scope!=self.playback_scope.get():
            if not self.prepare_scope(): self.edit(); return
        self.pause()
        count=frame_count(self.preview_project())
        if not count: self.edit(); return
        self.preview=True; self.frame=max(0,min(count,target(count))); self.playhead=float(self.frame); self.draw()
    def step_frame(self,direction):
        initial=not self.preview or self.preview_scope!=self.playback_scope.get()
        self.seek_frame(lambda count:0 if initial else self.frame+direction)
    def jump_frame(self,last):
        self.seek_frame(lambda count:count if last else 0)
    def toggle_playback(self):
        if self.playing: self.pause(); return
        if not self.preview or self.preview_scope!=self.playback_scope.get():
            if not self.prepare_scope(): self.edit(); return
            self.frame=0
        self.start_preview()

    def advance_clock(self, now):
        self.playhead += max(0.0, now-self.clock_at)*1000/STEP_MS*self.speed
        self.clock_at=now
    def change_speed(self, event=None):
        if self.playing: self.advance_clock(time.monotonic())
        self.speed=float(self.speed_var.get().rstrip('×'))
    def play(self):
        self.play_scope('Full animation')
    def start_preview(self):
        count=frame_count(self.preview_project())
        if not count: self.edit(); return
        if self.frame>=count: self.frame=0
        self.preview=True; self.playing=True; self.playhead=float(self.frame); self.clock_at=time.monotonic(); self.update_transport(); self.tick()
    def tick(self):
        self.job=None
        if not self.playing: return
        self.advance_clock(time.monotonic())
        q=self.preview_project(); count=frame_count(q)
        if not count:
            self.frame=0; self.playing=False
        elif q.last_frame!='None' and self.frame<count-1 and self.playhead>=count-1:
            # Present explicit ending once even when a slow render skips its time slot.
            self.frame=count-1; self.playhead=float(count-1)
            self.clock_at=time.monotonic()
        elif self.playhead>=count:
            if self.loop.get(): self.playhead%=count; self.frame=int(self.playhead)
            else: self.frame=count; self.playing=False
        else: self.frame=int(self.playhead)
        self.update_transport(); self.draw()
        if self.playing:
            delay=15
            if q.last_frame!='None' and self.frame==count-1:
                delay=max(15,math.ceil(STEP_MS/self.speed))
            self.job=self.root.after(delay,self.tick)
    def pause(self):
        self.playing=False; self.update_transport()
        if getattr(self,'job',None) is not None:
            self.root.after_cancel(self.job); self.job=None
    def edit(self): self.rgb_drag=None; self.dragging=None; self.pause(); self.solo_project=None; self.solo_offset=0; self.preview=False; self.frame=0; self.refresh()
    def confirm(self): return not self.dirty or messagebox.askyesno('Unsaved changes','Discard unsaved changes?')
    def folder(self,key,fallback):
        if self.workspace and key in ('animations','sets','segments','segment','export','monitor','background','save','open'):
            return str(self.workspace/({'sets':'animations','segment':'segments','export':'shows','monitor':'monitors','background':'playfield','save':'','open':''}.get(key,key)))
        value=self.folders.get(key)
        return value if isinstance(value,str) and Path(value).is_dir() else str(fallback)
    def remember_folder(self,key,path):
        self.folders[key]=str(Path(path).resolve().parent)
    def save_preferences(self):
        if self.persist_settings(): self.status.set('Application preferences saved')
    def persist_settings(self):
        self.capture_navigator_widths()
        old=self.settings.get('panel_widths')
        if 'hidden' not in self.navigator_widths and isinstance(old,list) and len(old)==3 and all(type(x) is int and x>0 for x in old): self.navigator_widths['hidden']=old[:]
        data={'colour_presets':self.presets,'machine_profiles':self.profiles,'last_machine':self.project.machine,'recent_projects':self.recent,'backgrounds':self.backgrounds,'metadata_defaults':self.metadata_defaults,'output_defaults':self.defaults,'folders':self.folders,'last_project':self.last_opened,
              'monitor':str(self.monitor_path()),'preview_speed':self.speed,'loop':self.loop.get(),
              'show_shape':self.show_shape.get(),'show_path':self.show_path.get(),
              'hover_tooltips':self.hover_help.enabled,'timeline_zoom':self.timeline_zoom.get(),'ruler_units':self.ruler_units.get(),
              'playfield_zoom':self.view_zoom,'playback_scope':self.playback_scope.get(),
              'project_panel_visible':self.project_panel_visible.get(),'navigator_widths':self.navigator_widths,'geometry':self.root.geometry(),'maximized':self.root.state()=='zoomed'}
        try:
            self.settings_path.parent.mkdir(parents=True,exist_ok=True)
            tmp=self.settings_path.with_suffix('.tmp'); tmp.write_text(json.dumps(data,indent=2),encoding='utf-8'); tmp.replace(self.settings_path)
            if self.timeline_manual: self.timeline_pref.write_text(json.dumps({'timeline_height':self.timeline_height}))
            else: self.timeline_pref.unlink(missing_ok=True)
            return True
        except OSError as exc:
            messagebox.showerror('Settings could not be saved',str(exc),parent=self.root); return False
    def start_recovery(self):
        try:
            if not self.recovery.acquire():
                messagebox.showwarning('Autosave unavailable','Another editor is using recovery for this checkout. Autosave is disabled in this window.',parent=self.root); return
            if self.recovery.path.exists():
                data=self.recovery.read()
                choice=messagebox.askyesnocancel('Recover unsaved work',f"Recovery found for {data['name']}\nSaved: {data['saved_at']}\n\nYes: recover unsaved edits\nNo: discard recovery\nCancel: keep recovery and disable autosave in this session",parent=self.root)
                if choice is None: self.recovery.release(); return
                if choice: self.restore_recovery(data)
                else: self.recovery.clear()
            self.recovery_enabled=True; self.recovery_job=self.root.after(INTERVAL_MS,self.autosave_tick)
        except Exception as exc:
            self.recovery.release(); messagebox.showerror('Recovery unavailable',f'{exc}\nExisting recovery retained. Autosave is disabled in this session.',parent=self.root)
    def restore_recovery(self,data):
        project=data['project']; folder=Path(data['workspace']) if data['workspace'] else None
        if folder is not None and not folder.is_dir(): raise FileNotFoundError(f'Project folder missing: {folder}')
        monitor=Path(project.monitor); monitor=monitor if monitor.is_absolute() else (folder or ROOT)/monitor
        renderer=Renderer(folder/'shapes' if folder else ROOT/'shapes',load_lights(monitor)); renderer.fallback_shape_dir=ROOT/'shapes'
        for seg in project.segments: shape_source(seg.image_name,([folder/'shapes'] if folder else [])+[ROOT/'shapes'])
        background=data['background']
        if background.get('path') and not Path(background['path']).is_file(): raise FileNotFoundError(background['path'])
        project.monitor=str(monitor); project.group_monitor=str(monitor.resolve())
        self.workspace=folder; self.project=project; self.renderer=renderer; self.path=data['path']; self.project_name=data['name']
        self.index=max(0,min(int(data['index']),len(project.segments)-1)) if project.segments else -1
        self.multi=[]; self.undo_stack.clear(); self.redo_stack.clear(); self.set_baseline=data['set_baseline']; self.dirty=True
        self.backgrounds[self.view_identity()]=background; self.reload_shapes(); self.edit(); self.status.set('Recovered unsaved work — save project to keep it')
    def autosave_now(self,manual=True):
        if not self.recovery_enabled:
            if manual: messagebox.showwarning('Autosave unavailable','Recovery is disabled in this window.',parent=self.root)
            return
        if manual: self.commit()
        if not self.dirty:
            if manual: self.status.set('No unsaved changes to recover')
            return
        try:
            self.recovery.write(self.project,path=self.path,workspace=self.workspace,name=self.project_name,index=self.index,background=copy.deepcopy(self.backgrounds.get(self.view_identity(),{})),set_baseline=self.set_baseline)
            self.status.set('Recovery saved '+time.strftime('%H:%M:%S'))
        except Exception as exc:
            self.status.set('Autosave failed: '+str(exc))
            if manual: messagebox.showerror('Autosave failed',str(exc),parent=self.root)
    def autosave_tick(self):
        try:
            if self.root.grab_current() is None: self.autosave_now(False)
        finally:
            if self.recovery_enabled: self.recovery_job=self.root.after(INTERVAL_MS,self.autosave_tick)
    def clear_recovery(self):
        if not self.recovery_enabled: return
        try: self.recovery.clear()
        except OSError as exc: messagebox.showwarning('Recovery cleanup failed',str(exc),parent=self.root)
    def close(self):
        self.commit()
        if self.confirm():
            self.clear_recovery()
            if self.recovery_job is not None: self.root.after_cancel(self.recovery_job)
            self.recovery.release()
            self.persist_settings()
            self.root.destroy()
    def choose_project_machine(self,title):
        dialog=tk.Toplevel(self.root); dialog.title(title); dialog.transient(self.root); dialog.resizable(False,False)
        panel=ttk.Frame(dialog,padding=12); panel.pack(fill='both',expand=True)
        names=sorted(self.profiles,key=str.casefold)
        custom='Custom monitor (choose YAML…)'
        current='Keep current machine / monitor'
        values=[current]+names+[custom]
        choice=tk.StringVar(value=self.project.machine if self.project.machine in names else current)
        ttk.Label(panel,text='Machine associated with this project:').pack(anchor='w')
        combo=ttk.Combobox(panel,textvariable=choice,values=values,state='readonly',width=48); combo.pack(fill='x',pady=6); combo.hover_hint='Choose a machine profile, keep the current monitor, or select a custom monitor YAML.'
        ttk.Label(panel,text='Segments and animations remain independent of the machine.').pack(anchor='w',pady=(0,8))
        result=[]
        def accept():
            value=choice.get()
            if value==custom:
                path=filedialog.askopenfilename(parent=dialog,initialdir=self.folder('monitor',ROOT),filetypes=[('Monitor YAML','*.yaml *.yml')])
                if not path:return
                result.append(('',path))
            elif value==current: result.append((self.project.machine,self.project.monitor))
            else: result.append((value,self.profiles[value]['monitor']))
            dialog.destroy()
        buttons=ttk.Frame(panel); buttons.pack(fill='x')
        ttk.Button(buttons,text='Cancel',command=dialog.destroy).pack(side='right')
        ttk.Button(buttons,text='OK',command=accept).pack(side='right',padx=5)
        dialog.protocol('WM_DELETE_WINDOW',dialog.destroy); dialog.grab_set(); combo.focus_set(); self.root.wait_window(dialog)
        return result[0] if result else None
    def project_settings(self):
        choice=self.choose_project_machine('Project settings')
        if choice is None:return
        name,monitor=choice
        if (name,monitor)==(self.project.machine,self.project.monitor):return
        if not messagebox.askyesno('Change project machine','Change this project’s machine? Animation segments are retained; light states and output defaults will be reset.',parent=self.root):return
        try:
            path=Path(monitor); renderer=Renderer(ROOT/'shapes',load_lights(path if path.is_absolute() else ROOT/path))
        except Exception as exc: messagebox.showerror('Machine could not be loaded',str(exc)); return
        self.commit(); self.checkpoint(); self.project.machine=name; self.project.monitor=str(copy_asset(path if path.is_absolute() else ROOT/path,self.workspace/'monitors')) if self.workspace else monitor; self.renderer=self.make_renderer(self.monitor_path())
        self.project.group_monitor=''; self.init_groups(); self.apply_profile_groups()
        for k,v in {**{k:getattr(Project(),k) for k in OUTPUT_KEYS},**self.active_defaults()}.items(): setattr(self.project,k,v)
        profile=self.profiles.get(name,{})
        self.project.metadata=copy.deepcopy(profile.get('metadata',self.metadata_defaults))
        if self.workspace: self.backgrounds[self.view_identity()]=copy.deepcopy(profile.get('background',{}))
        elif name:self.backgrounds.setdefault('machine:'+name,copy.deepcopy(profile.get('background',{})))
        self.edit(); self.persist_settings()
    def shape_dirs(self):
        return ([self.workspace/'shapes'] if self.workspace else [])+[ROOT/'shapes']
    def make_renderer(self,monitor):
        renderer=Renderer(self.workspace/'shapes' if self.workspace else ROOT/'shapes',load_lights(monitor)); renderer.fallback_shape_dir=ROOT/'shapes'; return renderer
    def reload_shapes(self):
        self.shape_preview_key=None; self.refresh_shape_preview()
        if self.shape_canvas is None: return
        names=set(); self.thumbs=[]
        dirs=self.shape_dirs() if self.shape_scope.get()=='All shapes' else ([self.workspace/'shapes'] if self.workspace else [])
        for folder in dirs: names.update(p.name for p in folder.glob('*.png'))
        self.shape_names=[]
        for name in sorted(names,key=str.casefold):
            try: photo=self.make_shape_thumbnail(name,36)
            except (OSError,ValueError): continue
            self.shape_names.append(name); self.thumbs.append(photo)
        self.draw_shapes()
    def ask_workspace(self,title):
        name=simpledialog.askstring(title,'Project folder name:',parent=self.root)
        if not name:return None
        name=name.strip()
        if not name or name in ('.','..') or any(c in name for c in '/\\:*?"<>|') or name.endswith('.'):
            messagebox.showerror(title,'Enter a valid single folder name.'); return None
        folder=ROOT/'projects'/name
        if folder.exists(): messagebox.showerror(title,'Project folder already exists. Choose a new name.'); return None
        return folder
    def write_workspace(self,folder,duplicate=False):
        old=self.workspace; monitor=self.monitor_path(); background=copy.deepcopy(self.backgrounds.get(self.view_identity(),{})); source_dirs=self.shape_dirs()
        if duplicate and old:
            shutil.copytree(old,folder)
        folder=create_workspace(folder)
        q=copy.deepcopy(self.project); q.workspace=True
        q.monitor=str(copy_asset(monitor,folder/'monitors')); q.group_monitor=str(Path(q.monitor).resolve())
        q.segments=collect_shapes(q.segments,source_dirs,folder/'shapes')
        if background.get('path'): background['path']=str(copy_asset(background['path'],folder/'playfield'))
        q.background=background
        disk=copy.deepcopy(q); disk.monitor=Path(q.monitor).relative_to(folder).as_posix(); disk.group_monitor=disk.monitor
        if disk.background.get('path'): disk.background['path']=Path(background['path']).relative_to(folder).as_posix()
        # Preserve legacy set files; new saves use the animations directory.
        relative=Path(q.current_set) if q.current_set else None
        target=folder/relative if relative and relative.parent==Path('animations') and relative.suffix=='.scset' else animation_path(folder,relative.stem if relative else 'Animation')
        write_animation(target,q.segments)
        q.current_set=disk.current_set=target.relative_to(folder).as_posix()
        groupfile=Path(q.monitor).with_suffix('.groups.json'); groupfile.write_text(json.dumps({'groups':q.groups},indent=2),encoding='utf-8')
        temp=folder/'project.tmp'; disk.save(temp); temp.replace(folder/'project.json')
        self.workspace=folder; self.path=str(folder/'project.json'); self.project=q; self.project_name=folder.name; self.backgrounds[self.view_identity()]=background
        self.renderer=self.make_renderer(q.monitor); self.set_baseline=copy.deepcopy(q.segments); self.dirty=False; self.reload_shapes(); self.refresh(); self.last_opened=self.path; self.add_recent(self.path); self.status.set('Saved '+folder.name)
        self.clear_recovery()
        if old!=folder or relative is None or relative.parent!=Path('animations'): self.undo_stack.clear(); self.redo_stack.clear()
    def new(self):
        self.commit()
        if not self.confirm():return
        folder=self.ask_workspace('New project')
        if not folder:return
        choice=self.choose_project_machine('New project')
        if choice is None:return
        name,monitor=choice; profile=self.profiles.get(name,{})
        try:
            path=Path(monitor); renderer=Renderer(ROOT/'shapes',load_lights(path if path.is_absolute() else ROOT/path))
            self.workspace=None; self.project=Project([Segment()],monitor=monitor,machine=name,metadata=copy.deepcopy(profile.get('metadata',self.metadata_defaults)),**{**self.defaults,**validated_defaults(profile.get('output',{}))}); self.renderer=renderer
            self.init_groups(); self.apply_profile_groups()
            if name:self.backgrounds.setdefault('machine:'+name,copy.deepcopy(profile.get('background',{})))
            self.path=None; self.project_name=folder.name; self.index=0; self.multi=[]; self.set_baseline=None; self.undo_stack.clear(); self.redo_stack.clear(); self.dirty=True; self.edit(); self.write_workspace(folder)
        except Exception as exc: messagebox.showerror('Project creation failed',str(exc))
    def open(self):
        self.commit()
        if not self.confirm(): return
        (ROOT/'projects').mkdir(exist_ok=True)
        p=filedialog.askdirectory(initialdir=ROOT/'projects',title='Select project folder')
        if p:
            manifest=Path(p)/'project.json'
            if manifest.is_file(): self.open_path(manifest,confirmed=True)
            else:
                legacy=filedialog.askopenfilename(initialdir=p,filetypes=[('Legacy project JSON','*.json')],title='Open standalone project')
                if legacy:self.open_path(legacy,confirmed=True)
    def open_path(self,p,confirmed=False):
        if not confirmed:
            self.commit()
            if not self.confirm(): return
        try:
            p=Path(p).resolve(); project=Project.load(p); folder=p.parent if project.workspace else None
            m=Path(project.monitor); monitor=m if m.is_absolute() else (folder or ROOT)/m
            renderer=Renderer(folder/'shapes' if folder else ROOT/'shapes',load_lights(monitor)); renderer.fallback_shape_dir=ROOT/'shapes'
            if folder:
                create_workspace(folder)
                active=Path(project.current_set)
                if active.parent==Path('animations') and (folder/active).is_file(): project.segments=load_component(folder/active)
                project.monitor=str(monitor); project.group_monitor=str(monitor.resolve()); migrate_light_states(project,renderer.lights)
                bg=copy.deepcopy(project.background)
                if bg.get('path'): bg['path']=str(folder/bg['path'])
                for seg in project.segments: shape_source(seg.image_name,[folder/'shapes'])
            self.workspace=folder; self.project=project; self.renderer=renderer
            if folder:self.backgrounds[self.view_identity()]=bg
            else:
                self.init_groups()
                if project.machine:self.backgrounds.setdefault('machine:'+project.machine,copy.deepcopy(self.profiles.get(project.machine,{}).get('background',{})))
            self.project_name=folder.name if folder else p.stem; self.path=str(p); self.index=0 if project.segments else -1; self.multi=[]; self.undo_stack.clear(); self.redo_stack.clear(); self.dirty=False; self.set_baseline=None
            if folder and project.current_set and (folder/project.current_set).is_file(): self.set_baseline=load_component(folder/project.current_set)
            self.reload_shapes(); self.edit(); self.last_opened=str(p); self.add_recent(p); self.clear_recovery()
        except Exception as exc: messagebox.showerror('Open failed',str(exc))
    def clean_shapes(self):
        if not self.workspace:return
        try:
            used=used_shapes(self.workspace,self.project.segments)
            # Retain shapes that may be restored by undo/redo.
            for q,_ in self.undo_stack+self.redo_stack: used.update(Path(x.image_name).name for x in q.segments)
            unused=[p for p in (self.workspace/'shapes').glob('*.png') if p.name not in used]
            if unused and messagebox.askyesno('Clean shapes','Delete unused project shapes?\n'+'\n'.join(p.name for p in unused)):
                for p in unused:p.unlink()
                self.renderer.cache.clear(); self.reload_shapes()
            elif not unused:messagebox.showinfo('Clean shapes','No unused shapes.')
        except Exception as exc:messagebox.showerror('Cleanup stopped',str(exc))
    def library_browser(self):
        dialog=tk.Toplevel(self.root); dialog.title('Animation library'); dialog.geometry('520x430'); dialog.transient(self.root)
        scope=tk.StringVar(value='Project' if self.workspace else 'Global'); kind=tk.StringVar(value='animations'); files=[]
        top=ttk.Frame(dialog); top.pack(fill='x'); scopes=['Global']+(['Project'] if self.workspace else [])+['Other project']
        for var,values in ((scope,scopes),(kind,['animations','segments','shows','shapes'])):
            combo=ttk.Combobox(top,textvariable=var,values=values,state='readonly'); combo.pack(side='left',fill='x',expand=True); combo.bind('<<ComboboxSelected>>',lambda e:refresh()); combo.hover_hint='Choose the library location.' if var is scope else 'Choose the type of reusable asset to browse.'
        lb=tk.Listbox(dialog); lb.pack(fill='both',expand=True); other=[None]
        def refresh():
            lb.delete(0,'end'); files.clear()
            if scope.get()=='Other project':
                if other[0] is None:
                    p=filedialog.askdirectory(parent=dialog,initialdir=ROOT/'projects'); other[0]=Path(p) if p else None
                base=other[0]
            else:base=self.workspace if scope.get()=='Project' else ROOT
            if base is None:return
            extensions={'animations':('.scset','.txt'),'segments':('.scseg','.txt'),'shows':('.yaml','.yml'),'shapes':('.png',)}[kind.get()]
            for p in (animation_files(base) if kind.get()=='animations' else sorted((base/kind.get()).glob('*'))):
                if p.is_file() and p.suffix.lower() in extensions:files.append(p); lb.insert('end',p.parent.name+'/'+p.name if kind.get()=='animations' else p.name)
        def open_item(mode='choose'):
            ids=lb.curselection()
            if not ids:return
            p=files[ids[0]]
            if kind.get() in ('animations','segments'):dialog.destroy(); self.load_set(mode,p)
            elif kind.get()=='shapes' and self.workspace:
                try:copy_asset(p,self.workspace/'shapes'); self.reload_shapes(); refresh()
                except Exception as exc:messagebox.showerror('Import failed',str(exc),parent=dialog)
            elif kind.get()=='shows':dialog.destroy(); self.open_show(p)
            else:messagebox.showinfo('Library',str(p),parent=dialog)
        lb.bind('<Double-1>',lambda e:open_item('replace' if kind.get()=='animations' else 'choose')); ttk.Button(dialog,text='Open / import',command=open_item).pack(); ttk.Button(dialog,text='Close',command=dialog.destroy).pack(); refresh()
    def confirm_set(self):
        self.commit()
        if self.set_baseline==self.project.segments or (not self.project.segments and not self.project.current_set): return True
        answer=messagebox.askyesnocancel('Unsaved animation','Save changes to the current animation before switching?\nYes: save. No: discard animation changes. Cancel: stay here.',parent=self.root)
        if answer is None: return False
        return self.save_animation() if answer else True
    def new_set(self):
        if not self.workspace:
            if not messagebox.askokcancel('New animation','Save the project first to create its animation library.',parent=self.root): return
            self.save()
            if not self.workspace or self.dirty: return
        name=''
        while True:
            name=simpledialog.askstring('New animation','Animation name:',initialvalue=name,parent=self.root)
            if name is None: return
            try: new_animation_path(self.workspace,name)
            except ValueError as exc:
                messagebox.showerror('New animation',str(exc),parent=self.root); continue
            break
        if not self.confirm_set(): return
        try: target=create_named_animation(self.workspace,name)
        except Exception as exc:
            messagebox.showerror('New animation failed',str(exc),parent=self.root); return
        self.pause(); self.undo_stack.clear(); self.redo_stack.clear()
        self.project.segments=[]; self.project.current_set=target.relative_to(self.workspace).as_posix(); self.set_baseline=[]; self.dirty=True
        self.select_indices([]); self.refresh_switch_recovery(); self.status.set('Created animation '+target.stem)
    def refresh_switch_recovery(self):
        # Replace the old animation snapshot immediately, rather than restoring discarded edits after a crash.
        if getattr(self,'recovery_enabled',False): self.autosave_now(False)
    def save_animation(self,save_as=False):
        self.commit()
        if not self.workspace:
            messagebox.showinfo('Save animation','Save the project first to create its animation library.',parent=self.root)
            self.save()
            return not self.dirty and bool(self.workspace)
        try:
            relative=Path(self.project.current_set) if self.project.current_set else None
            if not save_as and relative and relative.parent==Path('animations') and relative.suffix=='.scset':
                target=self.workspace/relative
            else:
                name=simpledialog.askstring('Save animation as','Animation name:',initialvalue=relative.stem if relative else 'Animation',parent=self.root)
                if name is None: return False
                target=animation_path(self.workspace,name)
            segments=collect_shapes(self.project.segments,self.shape_dirs(),self.workspace/'shapes')
            write_animation(target,segments)
            self.project.segments=segments; self.project.current_set=target.relative_to(self.workspace).as_posix(); self.set_baseline=copy.deepcopy(segments)
            self.dirty=True
            if save_as or relative is None or relative.parent!=Path('animations'): self.undo_stack.clear(); self.redo_stack.clear()
            self.refresh(); self.refresh_switch_recovery(); self.status.set('Saved animation '+target.stem)
            return True
        except Exception as exc:
            messagebox.showerror('Save animation failed',str(exc),parent=self.root); return False
    def managed_current_animation(self):
        if not self.workspace or not self.project.current_set:
            messagebox.showinfo('Animation management','Save or open a project animation first.',parent=self.root)
            return None
        try: return managed_animation(self.workspace,self.project.current_set)
        except Exception as exc: messagebox.showerror('Animation management',str(exc),parent=self.root); return None
    def rename_animation(self):
        self.commit(); source=self.managed_current_animation()
        if source is None: return
        name=simpledialog.askstring('Rename animation','New animation name:',initialvalue=source.stem,parent=self.root)
        if name is None: return
        try:
            target=change_animation_file(self.workspace,self.project.current_set,name)
            if target.name==source.name: return
            self.project.current_set=target.relative_to(self.workspace).as_posix()
            self.undo_stack.clear(); self.redo_stack.clear(); self.dirty=True
            self.update_name(); self.refresh_switch_recovery(); self.status.set('Renamed animation to '+target.stem)
        except Exception as exc: messagebox.showerror('Rename failed',str(exc),parent=self.root)
    def duplicate_animation(self):
        self.commit()
        if not self.workspace:
            messagebox.showinfo('Duplicate animation','Save the project first.',parent=self.root); return
        name=Path(self.project.current_set).stem if self.project.current_set else 'Animation'
        name=simpledialog.askstring('Duplicate animation','Name for the independent copy of the current working animation (including unsaved edits):',initialvalue=name+' copy',parent=self.root)
        if name is None: return
        try:
            target=animation_path(self.workspace,name)
            segments=collect_shapes(self.project.segments,self.shape_dirs(),self.workspace/'shapes')
            write_animation(target,segments)
            self.project.segments=segments; self.project.current_set=target.relative_to(self.workspace).as_posix(); self.set_baseline=copy.deepcopy(segments)
            self.undo_stack.clear(); self.redo_stack.clear(); self.dirty=True
            self.refresh(); self.refresh_switch_recovery(); self.status.set('Created animation '+target.stem)
        except Exception as exc: messagebox.showerror('Duplicate failed',str(exc),parent=self.root)
    def delete_animation(self):
        self.commit(); source=self.managed_current_animation()
        if source is None: return
        warning='\nUnsaved changes to this animation will also be discarded.' if self.set_baseline!=self.project.segments else ''
        if not messagebox.askyesno('Delete animation',f'Permanently delete {source.name}?{warning}\nExported shows and shared shapes will not be deleted.',parent=self.root): return
        try: change_animation_file(self.workspace,self.project.current_set)
        except Exception as exc: messagebox.showerror('Delete failed',str(exc),parent=self.root); return
        self.pause(); self.undo_stack.clear(); self.redo_stack.clear(); self.project.segments=[]; self.project.current_set=''; self.set_baseline=[]; self.dirty=True
        self.select_indices([]); self.refresh_switch_recovery(); self.status.set('Deleted animation '+source.stem)
    def play_selection(self):
        self.play_scope('Selected segments')
    def save_part(self,kind,all_segments=False,global_library=False):
        self.commit(); ids=list(range(len(self.project.segments))) if all_segments else self.selection_indices()
        if kind=='segment' and len(ids)!=1: messagebox.showinfo('Save segment','Select exactly one segment.'); return
        if not ids: return
        rebase=False
        if not all_segments:
            answer=messagebox.askyesnocancel('Selection timing','Rebase the earliest selected segment to time zero?\nYes: rebase. No: preserve original timing.');
            if answer is None: return
            rebase=answer
        segs=copy.deepcopy(self.project.segments) if all_segments else subset_segments(self.project.segments,ids,rebase)
        ext='.scseg' if kind=='segment' else '.scset'; folder='segments' if kind=='segment' else 'animations'
        p=filedialog.asksaveasfilename(initialdir=str(ROOT/folder) if global_library else self.folder(folder,ROOT/folder),defaultextension=ext,filetypes=[('ShowCreator '+('animation' if kind=='set' else kind),'*'+ext)],initialfile=(segs[0].name if kind=='segment' else Path(self.project.current_set).stem if all_segments and self.project.current_set else self.project_name)+ext)
        if p:
            try:
                p=Path(p).resolve(); base=p.parent.parent if p.parent.name==folder else p.parent
                segs=collect_shapes(segs,self.shape_dirs(),base/'shapes'); save_component(p,segs,kind)
                if all_segments and not global_library and self.workspace and p.parent==self.workspace/'animations':
                    self.project.segments=segs; self.project.current_set=p.relative_to(self.workspace).as_posix(); self.set_baseline=copy.deepcopy(segs); self.dirty=True; self.refresh()
                self.remember_folder(folder,p); self.status.set('Saved '+p.name)
            except Exception as exc: messagebox.showerror('Save failed',str(exc))
    def load_set(self,mode,p=None):
        p=p or filedialog.askopenfilename(initialdir=self.folder('animations',ROOT/'animations'),filetypes=[('Animations / segments','*.scseg *.scset *.txt'),('All files','*')])
        if not p: return
        if mode=='replace' and self.workspace and self.project.current_set and Path(p).resolve()==(self.workspace/self.project.current_set).resolve(): return
        try:
            segs=load_component(p)
            if not segs and mode!='replace': raise ValueError('No segments in file')
            if mode=='choose':
                dialog=tk.Toplevel(self.root); dialog.title('Load animation component'); dialog.transient(self.root); dialog.grab_set()
                ttk.Label(dialog,text='Choose where to load the animation:',padding=10).pack()
                choice=[]
                for label,key in [('Append after animation ends','append'),('Insert after selected segment','after'),('Insert at playhead','playhead'),('Overlay at time zero','overlay'),('Replace current animation','replace')]:
                    ttk.Button(dialog,text=label,command=lambda k=key:(choice.append(k),dialog.destroy())).pack(fill='x',padx=10,pady=2)
                ttk.Button(dialog,text='Cancel',command=dialog.destroy).pack(pady=5); self.root.wait_window(dialog)
                if not choice: return
                mode=choice[0]
            if mode=='replace' and not self.confirm_set(): return
            if self.workspace:
                source=Path(p).resolve(); segs=collect_shapes(segs,component_shape_dirs(p,ROOT,self.workspace),self.workspace/'shapes')
                if not source.is_relative_to(self.workspace):
                    import tempfile
                    kind='segment' if source.suffix.lower()=='.scseg' or (source.parent.name=='segments' and len(segs)==1) else 'set'
                    with tempfile.TemporaryDirectory() as tmp:
                        candidate=Path(tmp)/(source.stem+('.scseg' if kind=='segment' else '.scset'))
                        save_component(candidate,segs,kind); p=copy_asset(candidate,self.workspace/('segments' if kind=='segment' else 'animations'))
            self.apply_component(segs,mode)
            if mode=='replace':
                source=Path(p).resolve(); self.project.current_set=source.relative_to(self.workspace).as_posix() if self.workspace and source.parent in (self.workspace/'sets',self.workspace/'animations') and source.suffix.lower() in ('.scset','.txt') else ''; self.set_baseline=copy.deepcopy(segs) if self.project.current_set else None
                self.undo_stack.clear(); self.redo_stack.clear()
            self.reload_shapes(); self.update_name(); self.remember_folder('animations',p)
            if mode=='replace': self.refresh_switch_recovery()
        except Exception as exc: messagebox.showerror('Load failed',str(exc))
    def apply_component(self,segs,mode):
        playhead=self.frame+(self.solo_offset if self.solo_project is not None else 0); self.commit(); ids=self.selection_indices(); old=self.project.segments
        if mode=='segment' and (len(ids)!=1 or len(segs)!=1): raise ValueError('Select one segment and load one segment')
        if mode=='segment' and self.locked_selection(ids): raise ValueError('Unlock segment before replacing it')
        self.checkpoint()
        if mode=='replace': self.project.segments=copy.deepcopy(segs); at=0
        elif mode=='segment':
            at=ids[0]; self.project.segments[at]=copy.deepcopy(segs[0])
        else:
            # Preserve the existing schedule and use explicit timing for imported effects.
            rows,total=schedule(old); offset=0; at=len(old)
            if mode=='append': offset=total
            elif mode=='playhead': offset=max(0,int(playhead))
            elif mode=='after':
                if ids:
                    at=ids[-1]+1; offset=max((end for seg,base,start,end in rows if any(seg is old[i] for i in ids)),default=0)
                else: offset=total
            incoming=subset_segments(segs,range(len(segs)),False)
            for seg in incoming: seg.delaysteps+=offset
            if mode=='after':
                converted=subset_segments(old,range(len(old)),False)
                self.project.segments=converted
            self.project.segments[at:at]=incoming
        self.select_indices(range(at,at+len(segs)))
    def import_segment(self):
        p=filedialog.askopenfilename(initialdir=self.folder('segment',ROOT/'segments'),filetypes=[('Legacy segments','*.txt')]);
        if p:
            try:
                segs=Project.load(p).segments; self.remember_folder('segment',p); self.checkpoint(); self.project.segments.extend(segs); self.index=len(self.project.segments)-1; self.multi=[]; self.edit()
            except Exception as exc: messagebox.showerror('Import failed',str(exc))
    def save(self,save_as=False):
        self.commit()
        folder=self.ask_workspace('Save project as' if self.workspace else 'Create / convert project folder') if save_as or not self.workspace else self.workspace
        if not folder:return
        try:self.write_workspace(folder,duplicate=bool(save_as and self.workspace))
        except Exception as exc:messagebox.showerror('Save failed',str(exc))
    def open_show(self,p=None):
        if p is None: p=filedialog.askopenfilename(initialdir=self.folder('export',ROOT/'exports'),filetypes=[('MPF shows','*.yaml *.yml')])
        if not p:return
        try:
            show=Show(p); self.pause(); self.show_player=ShowPlayer(self,show); self.show_player.win.update_idletasks(); self.show_player.play()
        except Exception as exc:messagebox.showerror('Show playback failed',str(exc),parent=self.root)
    def export(self,play_after=False):
        self.commit(); self.pause(); p=filedialog.asksaveasfilename(initialdir=self.folder('export',ROOT/'exports'),initialfile=(Path(self.project.current_set).stem if self.project.current_set else self.project_name)+'.yaml',defaultextension='.yaml',filetypes=[('MPF show','*.yaml')]);
        if p:
            try:
                frames,steps=self.renderer.export(self.project,p,self.project_name); self.remember_folder('export',p); messagebox.showinfo('Export complete',f'Show version {self.project.show_version} • {self.project.export_speed:g}× export • {frames} frames • {steps} show steps\n{p}\nUse show speed 30 steps/second (legacy 33 ms frames).')
                if play_after: self.open_show(p)
            except Exception as exc: messagebox.showerror('Export failed',str(exc))

if __name__=='__main__':
    root=tk.Tk(); App(root); root.mainloop()
