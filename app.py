"""ShowCreator 4 desktop editor."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser, simpledialog
from pathlib import Path
import copy, time, math, json, os, shutil
from show_player import Show, ShowPlayer
from workspace import create_workspace, copy_asset, collect_shapes, component_shape_dirs, used_shapes, shape_source
import numpy as np
from PIL import Image, ImageTk, ImageOps, ImageEnhance, ImageChops
from engine import DEFAULT_GROUPS, METADATA_KEYS, memberships, allowed_lights, migrate_light_states, group_members, group_status, set_light_states, LightGeometry, Project, Segment, Renderer, load_lights, schedule, frame_count, FIELDS, STEP_MS, EXPORT_SPEEDS, subset_segments, save_component, load_component

ROOT=Path(__file__).resolve().parent
PREF_DIR=Path(os.environ.get('APPDATA') or Path.home()/'.config')/'ShowCreator4'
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

class App:
    def __init__(self,root):
        for folder in ('projects','sets','segments','shapes'): (ROOT/folder).mkdir(exist_ok=True)
        self.root=root; root.title('ShowCreator 4 • Pinball lightshow studio'); root.geometry('1500x850'); root.minsize(1100,650)
        self.settings_path=PREF_DIR/'settings.json'; self.settings=read_preferences(self.settings_path)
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
        self.solo_project=None; self.solo_offset=0; self.index=0; self.endpoint=tk.StringVar(value='Start'); self.playing=False; self.frame=0; self.preview=False; self.updating=False; self.dirty=False
        self.speed=self.settings.get("preview_speed",1.0); self.speed=self.speed if self.speed in EXPORT_SPEEDS else 1.0; self.speed_var=tk.StringVar(value=f"{self.speed:g}×"); self.playhead=0.0; self.clock_at=0.0
        self.loop=tk.BooleanVar(value=self.settings.get("loop") is not False); self.show_shape=tk.BooleanVar(value=self.settings.get("show_shape") is not False); self.undo_stack=[]; self.redo_stack=[]
        self.shape_names=sorted(p.name for p in (ROOT/'shapes').glob('*.png')); self.thumbs=[]; self.vars={}; self.pose_vars={}
        self.timeline_pref=Path(os.environ.get('APPDATA') or Path.home()/'.config')/'ShowCreator4'/'layout.json'
        self.timeline_manual=False; self.timeline_count=-1
        self.track_drag=None; self.timeline_offset=0.; self.timeline_zoom=tk.StringVar(value="1×"); self.segment_clipboard=None; self.multi=[]; self.selection_anchor=0
        try:
            self.timeline_height=max(85,int(json.loads(self.timeline_pref.read_text())['timeline_height'])); self.timeline_manual=True
        except (OSError, ValueError, KeyError, TypeError): self.timeline_height=140
        self.backgrounds=self.settings.get('backgrounds',{})
        if not isinstance(self.backgrounds,dict): self.backgrounds={}
        if self.project.machine: self.backgrounds.setdefault('machine:'+self.project.machine,copy.deepcopy(self.profiles.get(self.project.machine,{}).get('background',{})))
        self.view_zoom=1.; self.view_pan=(0.,0.); self.pan_origin=None; self.view_monitor=None
        self.background_key=None; self.background_image=None; self.background_cache=None
        self.hover_items={}; self.hover_position=None
        self.build(); self.refresh(); root.after_idle(self.fit_timeline); root.protocol('WM_DELETE_WINDOW',self.close)
        if self.settings.get('maximized'):
            try: root.state('zoomed')
            except tk.TclError: pass
        # Remember the last project without reopening it automatically.
        if isinstance(self.last_opened,str) and Path(self.last_opened).is_file():
            self.status.set('Last opened: '+Path(self.last_opened).name)
    def build(self):
        style=ttk.Style(); style.theme_use('clam'); style.configure('TButton',padding=5); style.configure('Title.TLabel',font=('TkDefaultFont',12,'bold'))
        bar=ttk.Frame(self.root,padding=6); bar.pack(fill='x')
        self.build_menus()
        for name,fn in [('Undo',self.undo),('Redo',self.redo),('Export MPF',self.export)]: ttk.Button(bar,text=name,command=fn).pack(side='left',padx=2)
        self.machine_label=tk.StringVar()
        self.project_label=tk.StringVar()
        ttk.Label(bar,textvariable=self.project_label,style='Title.TLabel').pack(side='left',padx=(12,8))
        ttk.Label(bar,textvariable=self.machine_label).pack(side='left',padx=8)
        self.status=tk.StringVar(); ttk.Label(bar,textvariable=self.status).pack(side='right')
        self.vertical=tk.PanedWindow(self.root,orient='vertical',sashwidth=8,sashrelief='raised',showhandle=True,opaqueresize=True); self.vertical.pack(fill='both',expand=True,padx=6,pady=3)
        pane=self.horizontal=tk.PanedWindow(self.vertical,orient='horizontal',sashwidth=6,showhandle=True,opaqueresize=True); self.vertical.add(pane,minsize=260,stretch='always')
        left=ttk.Frame(pane,padding=5); shapes=ttk.Frame(pane,padding=5); center=ttk.Frame(pane); right=ttk.Frame(pane,padding=5)
        for widget,width,minimum in [(left,190,155),(shapes,220,130),(center,400,180),(right,650,510)]: pane.add(widget,width=width,minsize=minimum,stretch='always' if widget==center else 'never')
        self.root.after_idle(self.restore_widths)
        ttk.Label(left,text='SEGMENTS',style='Title.TLabel').pack(anchor='w')
        ttk.Button(left,text='Animation library…',command=self.library_browser).pack(fill='x')
        transport=ttk.LabelFrame(left,text='Playback',padding=3); transport.pack(side='bottom',fill='x')
        controls=ttk.Frame(left); controls.pack(side='bottom',fill='x',pady=4)
        for i,(name,fn) in enumerate([('Add',self.add),('Load',lambda:self.load_set('choose')),('Duplicate',self.duplicate),('Remove',self.remove),('Move up',lambda:self.move(-1)),('Move down',lambda:self.move(1))]): ttk.Button(controls,text=name,command=fn).grid(row=i//2,column=i%2,sticky='ew',padx=1,pady=1)
        more=ttk.Menubutton(controls,text='Selection ▾'); sm=tk.Menu(more,tearoff=False); more.configure(menu=sm); more.grid(row=3,column=0,columnspan=2,sticky='ew')
        for label,fn in [('Select all',self.select_all),('Save selection…',lambda:self.save_part('set')),('Save segment…',lambda:self.save_part('segment')),('Copy',self.copy_segment),('Paste',self.paste_segment),('Play selection',self.play_selection),('Enable selection',lambda:self.toggle_selection(True)),('Disable selection',lambda:self.toggle_selection(False)),('Lock selection',lambda:self.toggle_lock(True)),('Unlock selection',lambda:self.toggle_lock(False))]: sm.add_command(label=label,command=fn)
        controls.columnconfigure((0,1),weight=1)
        self.list=tk.Listbox(left,width=18,height=5,exportselection=False,selectmode='extended'); self.list.pack(fill='both',expand=True,pady=5); self.list.bind('<<ListboxSelect>>',self.select); self.list.bind('<Button-1>',self.select_click); self.list.bind('<Control-a>',self.select_all); self.list.bind('<Control-c>',lambda e:(self.copy_segment(),'break')[1]); self.list.bind('<Control-v>',lambda e:(self.paste_segment(),'break')[1]); self.list.bind('<Button-3>',self.segment_context)
        ttk.Label(shapes,text='SHAPES',style='Title.TLabel').pack(anchor='w')
        self.quick_groups=ttk.LabelFrame(shapes,text='Export groups',padding=3); self.quick_groups.pack(side='bottom',fill='x'); self.group_signature=None
        shape_panel=ttk.Frame(shapes); shape_panel.pack(fill='both',expand=True)
        self.shape_canvas=tk.Canvas(shape_panel,highlightthickness=0,width=180); scrollbar=ttk.Scrollbar(shape_panel,orient='vertical',command=self.shape_canvas.yview); self.shape_canvas.configure(yscrollcommand=scrollbar.set); scrollbar.pack(side='right',fill='y'); self.shape_canvas.pack(side='left',fill='both',expand=True)
        self.shape_selected=None
        self.shape_scope=tk.StringVar(value='All shapes')
        scope=ttk.Combobox(shapes,textvariable=self.shape_scope,values=('All shapes','Project shapes'),state='readonly'); scope.pack(fill='x',before=shape_panel); scope.bind('<<ComboboxSelected>>',lambda e:self.reload_shapes())
        self.reload_shapes()
        self.shape_canvas.bind('<Configure>',lambda e:self.draw_shapes()); self.shape_canvas.bind('<Button-1>',self.pick_shape)
        for ev in ('<MouseWheel>','<Button-4>','<Button-5>'): self.shape_canvas.bind(ev,self.scroll_shapes)
        self.name_label=ttk.Label(center,style="Title.TLabel"); self.name_label.pack(anchor="w",pady=(2,5))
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
        self.canvas.bind('<Motion>',self.hover_light)
        self.canvas.bind('<Leave>',self.hover_leave)
        self.show_path=tk.BooleanVar(value=self.settings.get('show_path') is not False)
        for i,(name,fn) in enumerate([('Play set',self.play),('Play solo',self.play_solo),('Pause',self.pause),('Edit',self.edit)]):
            button=ttk.Button(transport,text=name,command=fn); button.grid(row=i//2,column=i%2,sticky='ew',padx=1,pady=1)
            if i==1: self.solo_button=button
        transport.columnconfigure((0,1),weight=1)
        for i,(label,var,fn) in enumerate([('Loop',self.loop,None),('Shape overlay',self.show_shape,self.draw),('Path',self.show_path,self.draw)]): ttk.Checkbutton(transport,text=label,variable=var,command=fn).grid(row=2+i,column=0,columnspan=2,sticky='w')
        ttk.Label(transport,text='Speed').grid(row=5,column=0,sticky='w'); speed_box=ttk.Combobox(transport,textvariable=self.speed_var,values=['0.25×','0.5×','0.75×','1×','1.5×','2×','3×','4×'],state='readonly',width=6); speed_box.grid(row=5,column=1,sticky='ew'); speed_box.bind('<<ComboboxSelected>>',self.change_speed)
        ttk.Button(transport,text='Reset to 1×',command=self.reset_speed).grid(row=6,column=0,columnspan=2,sticky='ew')
        self.time_label=ttk.Label(transport); self.time_label.grid(row=7,column=0,columnspan=2,sticky='w'); self.scrub=ttk.Scale(transport,from_=0,to=1,command=self.scrubbed); self.scrub.grid(row=8,column=0,columnspan=2,sticky='ew')
        ttk.Label(right,text='SEGMENT PROPERTIES',style='Title.TLabel').pack(anchor='w',pady=(0,4))
        nav=ttk.Frame(right); nav.pack(fill='x',pady=(4,2))
        self.prev_segment=ttk.Button(nav,text='◀',width=3,command=lambda:self.browse_segment(-1)); self.prev_segment.pack(side='left')
        self.next_segment=ttk.Button(nav,text='▶',width=3,command=lambda:self.browse_segment(1)); self.next_segment.pack(side='right')
        self.segment_position=ttk.Label(nav,anchor='center'); self.segment_position.pack(side='left',fill='x',expand=True)
        self.form=ttk.Frame(right); self.form.pack(fill='x')
        def entry(parent,label,key,store):
            r=ttk.Frame(parent); r.pack(fill='x',pady=2); ttk.Label(r,text=label,width=13).pack(side='left'); v=tk.StringVar(); store[key]=v; e=ttk.Entry(r,textvariable=v,width=13); e.pack(side='right',fill='x',expand=True); e.bind('<Return>',lambda e:self.commit()); e.bind('<FocusOut>',lambda e:self.commit())
        entry(self.form,'Name','name',self.vars)
        timing=ttk.Frame(self.form); timing.pack(fill='x')
        for label,key in [('Duration (ms)','duration'),('Delay (frames)','delaysteps')]:
            cell=ttk.Frame(timing); cell.pack(side='left',fill='x',expand=True); entry(cell,label,key,self.vars)
        flags=ttk.Frame(self.form); flags.pack(fill='x')
        for label,key in [('Enabled','active'),('Show during delay','startOn'),('Hold end pose','EndOn'),('Follow previous','followprevious')]:
            self.vars[key]=tk.BooleanVar(); ttk.Checkbutton(flags,text=label,variable=self.vars[key],command=self.commit).pack(side='left')
        self.lock_label=ttk.Button(self.form,text='Lock segment',command=self.toggle_lock); self.lock_label.pack(anchor='w')
        self.vars['easing']=tk.StringVar(); ttk.Combobox(self.form,textvariable=self.vars['easing'],values=['Linear','Ease in','Ease out','Ease in/out'],state='readonly').pack(fill='x',pady=5); self.vars['easing'].trace_add('write',lambda *_: self.commit())
        endpoints=ttk.Frame(right); endpoints.pack(fill='both',expand=True)
        self.pose_panels=[]; self.pose_vars={}; self.rgb_tracks={}; self.rgb_swatches={}; self.rgb_hexes={}; self.colour_buttons={}; self.rgb_drag=None
        for endpoint in ('Start','End'):
            panel=ttk.LabelFrame(endpoints,text=endpoint+' pose',padding=4); self.pose_panels.append(panel); panel.pack(side='left',fill='both',expand=True,padx=2)
            ttk.Radiobutton(panel,text='Edit on playfield',value=endpoint,variable=self.endpoint,command=self.edit).pack(anchor='w')
            store={}; self.pose_vars[endpoint.lower()]=store
            for label,key in [('X (legacy px)','x'),('Y (legacy px)','y'),('Rotation °','rot'),('Scale X','sc_x'),('Scale Y','sc_y')]: entry(panel,label,key,store)
            self.build_rgb(panel,endpoint.lower())
        tools=ttk.Frame(right); tools.pack(fill='x',pady=3)
        for label,fn in [('Start → End',lambda:self.copy_pose('start')),('End → Start',lambda:self.copy_pose('end')),('Swap',self.reverse)]: ttk.Button(tools,text=label,command=fn).pack(side='left',padx=1)
        self.pose_tools=ttk.Menubutton(tools,text='Mirror ▾'); self.pose_tools.pack(side='right')
        menu=tk.Menu(self.pose_tools,tearoff=False); self.pose_tools.configure(menu=menu)
        for axis,label in [('x','Horizontal'),('y','Vertical')]:
            menu.add_command(label=f'Mirror selected pose — {label}',command=lambda a=axis:self.mirror(a,False))
            menu.add_command(label=f'Mirror entire segment — {label}',command=lambda a=axis:self.mirror(a,True))
        timeline_panel=ttk.Frame(self.vertical); self.vertical.add(timeline_panel,minsize=85,height=self.timeline_height,stretch='never')
        header=ttk.Frame(timeline_panel); header.pack(fill='x'); ttk.Label(header,text='TIMELINE',style='Title.TLabel').pack(side='left',padx=6); ttk.Button(header,text='Fit tracks',command=self.auto_fit_timeline).pack(side='right')
        ttk.Button(header,text='Paste',command=self.paste_segment).pack(side='right'); ttk.Button(header,text='Copy',command=self.copy_segment).pack(side='right')
        ttk.Label(header,text='Zoom').pack(side='right',padx=3); zoom=ttk.Combobox(header,textvariable=self.timeline_zoom,values=('1×','2×','4×','8×','16×'),width=5,state='readonly'); zoom.pack(side='right'); zoom.bind('<<ComboboxSelected>>',self.zoom_timeline)
        self.timeline_ruler=tk.Canvas(timeline_panel,height=22,bg='#20252d',highlightthickness=0); self.timeline_ruler.pack(fill='x',padx=(0,16)); self.timeline_ruler.bind('<Button-1>',self.timeline_click)
        tracks=ttk.Frame(timeline_panel); tracks.pack(fill='both',expand=True)
        self.timeline=tk.Canvas(tracks,height=100,bg='#20252d',highlightthickness=0,yscrollincrement=22); scroll=ttk.Scrollbar(tracks,orient='vertical',command=self.timeline.yview); self.timeline.configure(yscrollcommand=scroll.set); scroll.pack(side='right',fill='y'); self.timeline.pack(side='left',fill='both',expand=True)
        self.timeline_scroll=ttk.Scrollbar(timeline_panel,orient='horizontal',command=self.scroll_timeline); self.timeline_scroll.pack(fill='x',padx=(155,16))
        self.timeline.bind('<Configure>',lambda e:self.draw_timeline()); self.timeline.bind('<Button-1>',self.timeline_click)
        self.timeline.bind('<B1-Motion>',self.track_motion); self.timeline.bind('<ButtonRelease-1>',self.track_release); self.timeline.bind('<Motion>',self.track_hover)
        for widget in (self.timeline,self.timeline_ruler):
            for event in ('<MouseWheel>','<Button-4>','<Button-5>'): widget.bind(event,self.timeline_wheel)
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
        f=menu('File',[('New project',self.new),('Open project…',self.open),('Save project',self.save),('Save project as…',lambda:self.save(True)),('Project settings…',self.project_settings),('Convert to folder project…',lambda:self.save(True)),('Animation library…',self.library_browser),('Clean unused shapes…',self.clean_shapes)])
        recent=tk.Menu(f,tearoff=False,postcommand=lambda:self.populate_recent(recent)); f.add_cascade(label='Recent projects',menu=recent); f.add_separator(); f.add_command(label='Exit',command=self.close)
        menu('Edit',[('Undo',self.undo),('Redo',self.redo),(None,None),('Copy segments',self.copy_segment),('Paste segments',self.paste_segment),('Select all segments',self.select_all)])
        self.segment_items=[('Add segment',self.add),('Load segment / set…',lambda:self.load_set('choose')),('Save segment…',lambda:self.save_part('segment')),('Save segment to global library…',lambda:self.save_part('segment',global_library=True)),('Replace segment…',lambda:self.load_set('segment')),('Duplicate selection',self.duplicate),('Delete selection',self.remove),('Move up',lambda:self.move(-1)),('Move down',lambda:self.move(1)),('Play selection',self.play_selection),('Lock selection',lambda:self.toggle_lock(True)),('Unlock selection',lambda:self.toggle_lock(False))]
        sm=menu('Segment',self.segment_items); pose=tk.Menu(sm,tearoff=False); sm.add_cascade(label='Pose tools',menu=pose)
        for label,fn in [('Start to End',lambda:self.copy_pose('start')),('End to Start',lambda:self.copy_pose('end')),('Swap',self.reverse),('Mirror horizontal',lambda:self.mirror('x',True)),('Mirror vertical',lambda:self.mirror('y',True))]: pose.add_command(label=label,command=fn)
        menu('Set',[('New set',self.new_set),('Open set…',lambda:self.load_set('replace')),('Save set…',lambda:self.save_part('set',True)),('Save set to global library…',lambda:self.save_part('set',True,True)),('Save selection to global library…',lambda:self.save_part('set',False,True)),('Save selection as set…',lambda:self.save_part('set')),('Append set…',lambda:self.load_set('append')),('Insert / overlay set…',lambda:self.load_set('choose'))])
        m=menu('Machine',[('Manage machine profiles…',self.manage_profiles),('Save current as profile and associate…',self.save_profile),('Update current profile',self.update_profile),(None,None),('Light groups…',self.light_groups),('Background settings…',self.background_settings)])
        menu('View',[('Fit playfield',self.reset_view),('Zoom in',lambda:self.zoom_view(1.25)),('Zoom out',lambda:self.zoom_view(1/1.25)),('Toggle background',self.toggle_background),('Toggle shape overlay',lambda:(self.show_shape.set(not self.show_shape.get()),self.draw())),('Reset workspace layout',self.reset_layout)])
        playback=menu('Playback',[('Play set',self.play),('Play solo',self.play_solo),('Play selection',self.play_selection),('Pause',self.pause),('Stop / Edit',self.edit),(None,None),('Open YAML show…',self.open_show)])
        playback.add_checkbutton(label='Loop playback',variable=self.loop)
        speeds=tk.Menu(playback,tearoff=False); playback.add_cascade(label='Preview speed',menu=speeds)
        for speed in EXPORT_SPEEDS: speeds.add_radiobutton(label=f'{speed:g}×',variable=self.speed_var,value=f'{speed:g}×',command=self.change_speed)
        menu('Export',[('Export MPF show…',self.export),('Export and play show…',lambda:self.export(True)),('Output settings…',self.output_settings)])
        menu('Help',[('Keyboard shortcuts',lambda:messagebox.showinfo('Keyboard shortcuts','Ctrl+S: Save project\nCtrl+Z / Ctrl+Y: Undo / Redo\nSegment list: Ctrl+A, Ctrl+C, Ctrl+V\nCtrl+wheel: Zoom playfield\nWheel: Scale shape\nShift+wheel: Rotate shape')),('About',lambda:messagebox.showinfo('ShowCreator 4','ShowCreator 4 v0.30'))])
    def segment_context(self,event):
        if self.project.segments:
            i=self.list.nearest(event.y)
            if i not in self.selection_indices(): self.select_indices([i])
        m=tk.Menu(self.root,tearoff=False)
        for label,fn in self.segment_items: m.add_command(label=label,command=fn)
        m.add_command(label='Save selection as set…',command=lambda:self.save_part('set'))
        try: m.tk_popup(event.x_root,event.y_root)
        finally: m.grab_release()
    def toggle_background(self):
        data=self.backgrounds.setdefault(self.view_identity(),{}); data['show']=not data.get('show',True); self.dirty=True; self.update_name(); self.draw()
    def reset_layout(self):
        self.settings.pop('panel_widths',None)
        for i,x in enumerate((190,410,max(600,self.horizontal.winfo_width()-650))): self.horizontal.sash_place(i,x,0)
        self.timeline_manual=False; self.fit_timeline()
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
        panel=ttk.LabelFrame(parent,text='Colour / opacity (A)',padding=4); panel.pack(fill='x',pady=3)
        for label,key,channel in [('R','cl_r',0),('G','cl_g',1),('B','cl_b',2),('A','cl_a',3)]:
            row=ttk.Frame(panel); row.pack(fill='x',pady=1)
            ttk.Label(row,text=label,width=2).pack(side='left')
            v=tk.StringVar(); self.pose_vars[endpoint][key]=v
            field=ttk.Entry(row,textvariable=v,width=4); field.pack(side='right',padx=(4,0)); field.bind('<Return>',lambda e:self.commit()); field.bind('<FocusOut>',lambda e:self.commit())
            track=tk.Canvas(row,width=105,height=20,highlightthickness=1,highlightbackground='#747474',takefocus=True,cursor='hand2'); track.pack(side='left',fill='x',expand=True)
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
        self.lock_label.configure(text='Unlock segment' if locked else 'Lock segment',state='normal' if s else 'disabled')
        def walk(w):
            for child in w.winfo_children():
                if isinstance(child,(ttk.Entry,ttk.Checkbutton,ttk.Combobox)):
                    child.configure(state='disabled' if locked or not s else 'readonly' if isinstance(child,ttk.Combobox) else 'normal')
                walk(child)
        walk(self.form)
        for panel in self.pose_panels: walk(panel)
    def colour_presets(self,endpoint):
        self.commit(); s=self.selected()
        if not s or s.locked: return
        win=tk.Toplevel(self.root); win.title('Colour presets'); win.transient(self.root)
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
            self.checkpoint(); getattr(seg,endpoint).update(zip(('cl_r','cl_g','cl_b','cl_a'),item[2])); self.endpoint.set(endpoint.title()); self.edit(); win.destroy()
        def save():
            name=simpledialog.askstring('Save colour preset','Preset name:',parent=win)
            if not name or not name.strip(): return
            name=name.strip()
            if name in self.presets and not messagebox.askyesno('Replace preset',f'Replace {name}?',parent=win): return
            self.presets[name]=[round(getattr(s,endpoint)[k]) for k in ('cl_r','cl_g','cl_b','cl_a')]; self.persist_settings(); refresh()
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
            pose=getattr(segment,endpoint) if segment else None; value=max(0,min(255,round(pose[key]))) if pose else 0
            track.delete('all'); w=max(2,track.winfo_width()); h=max(2,track.winfo_height()); field.configure(state='normal' if pose and not segment.locked else 'disabled')
            for x in range(w):
                color=[round(255*x/(w-1))]*3 if channel==3 else [0,0,0]; color[min(channel,2)]=round(255*x/(w-1)); track.create_line(x,0,x,h,fill='#%02x%02x%02x'%tuple(color))
            if pose:
                x=round(value*(w-1)/255); track.create_rectangle(max(0,x-3),1,min(w-1,x+3),h-2,outline='white',width=2)
        for endpoint,swatch in self.rgb_swatches.items():
            pose=getattr(segment,endpoint) if segment else None; rgb=[max(0,min(255,round(pose[k]))) for k in ('cl_r','cl_g','cl_b')] if pose else [0,0,0]; color='#%02X%02X%02X'%tuple(rgb); swatch.configure(bg=color); self.rgb_hexes[endpoint].configure(text=color if pose else '—')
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
            p=getattr(self.selected(),key[0]); self.endpoint.set(key[0].title()); self.set_rgb(key,round(p[key[1]])+direction*(10 if event.state&1 else 1))
        return 'break'
    def set_rgb(self,key,value,drag=False):
        s=self.selected()
        if not s or s.locked: return
        p=getattr(s,key[0]); value=max(0,min(255,int(value))); field=key[1]
        if p[field]==value: return
        if not drag or not self.rgb_drag[1]:
            self.checkpoint()
            if drag: self.rgb_drag=(key,True)
        self.pause(); self.solo_project=None; self.solo_offset=0; self.preview=False; self.frame=0; p[field]=value; self.pose_changed()
    def selected(self): return self.project.segments[self.index] if 0<=self.index<len(self.project.segments) else None
    def update_name(self):
        name=self.project_name+(" *" if self.dirty else "")
        self.root.title(f"{name} — ShowCreator 4")
        if self.project.current_set: name+=' | '+Path(self.project.current_set).stem+(' *' if self.set_baseline!=self.project.segments else '')
        self.name_label.configure(text=name)
        if hasattr(self,'machine_label'): self.machine_label.set('Machine: '+(self.project.machine or 'Custom monitor'))
        if hasattr(self,'project_label'): self.project_label.set('Project: '+name)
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
        for i,s in enumerate(self.project.segments): self.list.insert('end',f'{i+1:02}  {s.name}'+(' [locked]' if s.locked else '')+(' [off]' if not s.active else ''))
        s=self.selected()
        if s:
            self.multi=[i for i in self.multi if 0<=i<len(self.project.segments)] if self.index in self.multi else [self.index]
            for i in self.multi: self.list.selection_set(i)
            self.list.activate(self.index); self.list.see(self.index)
            for k,v in self.vars.items(): v.set(getattr(s,k))
            for ep,store in self.pose_vars.items():
                for k,v in store.items(): v.set(str(getattr(s,ep)[k]))
            self.shape_selected=s.image_name; self.draw_shapes()
        else:
            for k,v in self.vars.items(): v.set(False if isinstance(v,tk.BooleanVar) else '')
            for store in self.pose_vars.values():
                for v in store.values(): v.set('')
            self.shape_selected=None; self.draw_shapes()
        total=len(self.project.segments)
        self.segment_position.configure(text=f'Segment {self.index+1} / {total}' if s else 'No segments')
        self.prev_segment.configure(state='normal' if s and self.index>0 else 'disabled')
        self.next_segment.configure(state='normal' if s and self.index<total-1 else 'disabled')
        for button in self.colour_buttons.values(): button.configure(state='normal' if s and not s.locked else 'disabled')
        self.pose_tools.configure(state='normal' if s and not s.locked else 'disabled'); self.solo_button.configure(state='normal' if s else 'disabled')
        self.update_lock_controls(); self.updating=False; self.paint_rgb(); self.refresh_quick_groups()
        self.status.set(f'{len(self.renderer.lights)} lights • {len(self.project.segments)} segments'); self.draw()
        if total!=self.timeline_count:
            self.timeline_count=total
            if not self.timeline_manual: self.root.after_idle(self.fit_timeline)
        self.root.after_idle(self.reveal_track)
    def commit(self):
        if self.updating or not self.selected() or self.selected().locked: return
        s=self.selected(); candidate=copy.deepcopy(s)
        try:
            for k,v in self.vars.items(): setattr(candidate,k,max(0 if k=='delaysteps' else 33,int(v.get())) if k in ('duration','delaysteps') else v.get())
            for ep,store in self.pose_vars.items():
                p=getattr(candidate,ep)
                for k,v in store.items():
                    val=float(v.get()); assert np.isfinite(val)
                    p[k]=max(0,min(255,val)) if k.startswith('cl_') else val
        except (ValueError,AssertionError): return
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
                messagebox.showinfo('Defaults saved','These output settings will be used for new animations and legacy sets.',parent=dialog)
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
        if self.updating: return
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
        widths=self.settings.get('panel_widths')
        if isinstance(widths,list) and len(widths)==3 and all(type(x) is int and x>0 for x in widths):
            for i,x in enumerate(widths): self.horizontal.sash_place(i,x,0)
    def draw_shapes(self):
        c=self.shape_canvas; c.delete('all'); width=max(1,c.winfo_width()); cols=max(1,width//75); cell=width/cols; self.shape_columns=cols; self.shape_cell=cell
        for i,(name,photo) in enumerate(zip(self.shape_names,self.thumbs)):
            x=(i%cols)*cell; y=(i//cols)*62
            c.create_rectangle(x+2,y+2,x+cell-2,y+60,fill='#b9d6ed' if name==self.shape_selected else '#dddddd',outline='#658cb1' if name==self.shape_selected else '#aaaaaa'); c.create_image(x+cell/2,y+21,image=photo); c.create_text(x+cell/2,y+49,text=Path(name).stem,font=('TkDefaultFont',8),width=max(10,int(cell-4)))
        c.configure(scrollregion=(0,0,width,math.ceil(len(self.shape_names)/cols)*62))
    def pick_shape(self,e):
        i=int(self.shape_canvas.canvasy(e.y)//62)*self.shape_columns+min(self.shape_columns-1,int(e.x//self.shape_cell)); s=self.selected()
        if s and not s.locked and 0<=i<len(self.shape_names) and s.image_name!=self.shape_names[i]:
            try:
                name=self.shape_names[i]
                if self.workspace: name=copy_asset(shape_source(name,self.shape_dirs()),self.workspace/'shapes').name
                self.commit(); self.checkpoint(); self.selected().image_name=name; self.edit(); self.reload_shapes()
            except Exception as exc: messagebox.showerror('Shape error',str(exc))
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
            if status=='Mixed': cb.state(['alternate'])
            if status=='Empty': cb.state(['disabled'])
            cb.pack(anchor='w')
        ttk.Button(self.quick_groups,text='Manage…',command=self.light_groups).pack(fill='x')
    def quick_toggle(self,name,value):
        self.commit(); self.checkpoint(); set_light_states(group_members(self.renderer.lights,self.project.groups,name),self.project.light_states,'enabled',value); self.edit()
    def add(self):
        seg=Segment()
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
            p=getattr(s,self.endpoint.get().lower()); rgb,_=colorchooser.askcolor(tuple(int(p[k]) for k in ('cl_r','cl_g','cl_b')))
            if rgb: self.checkpoint(); p.update(dict(zip(('cl_r','cl_g','cl_b'),rgb))); self.edit()
    def copy_pose(self, source=None):
        self.commit(); s=self.selected()
        if s and not s.locked:
            source=source or self.endpoint.get().lower(); target='end' if source=='start' else 'start'
            if getattr(s,source)!=getattr(s,target):
                self.checkpoint(); setattr(s,target,copy.deepcopy(getattr(s,source))); self.edit()
    def reverse(self):
        self.commit(); s=self.selected()
        if s and not s.locked:
            self.checkpoint(); s.start,s.end=s.end,s.start
            s.easing={'Ease in':'Ease out','Ease out':'Ease in'}.get(s.easing,s.easing); self.edit()
    def mirror(self, axis, both=False):
        self.commit(); s=self.selected()
        if not s or s.locked: return
        self.checkpoint()
        for name in ('start','end') if both else (self.endpoint.get().lower(),):
            p=getattr(s,name); p[axis]=(400 if axis=='x' else 800)-p[axis]
            p['rot']=-p['rot']; p['sc_'+axis]=-p['sc_'+axis]
        self.edit()
    def preview_project(self):
        return self.solo_project if self.solo_project is not None else self.project
    def play_solo(self):
        self.commit(); s=self.selected()
        if not s: return
        self.pause(); self.solo_offset=next((start for seg,base,start,end in schedule(self.project.segments)[0] if seg is s),0)
        self.solo_project=copy.copy(self.project); solo=copy.deepcopy(s)
        solo.active=True; solo.delaysteps=0; solo.followprevious=False; solo.startOn=False; solo.EndOn=False
        self.solo_project.segments=[solo]; self.solo_project.last_frame='None'
        self.start_preview()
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
        p=getattr(s,self.endpoint.get().lower()); self.updating=True
        for ep,store in self.pose_vars.items():
            for k,v in store.items(): v.set(str(getattr(s,ep)[k]))
        total=len(self.project.segments)
        self.segment_position.configure(text=f'Segment {self.index+1} / {total}' if s else 'No segments')
        self.prev_segment.configure(state='normal' if s and self.index>0 else 'disabled')
        self.next_segment.configure(state='normal' if s and self.index<total-1 else 'disabled')
        for button in self.colour_buttons.values(): button.configure(state='normal' if s and not s.locked else 'disabled')
        self.updating=False; self.paint_rgb(); self.draw()
    def drag_start(self,e):
        if not self.editable(): return
        self.canvas.focus_set(); s=self.selected(); p=getattr(s,self.endpoint.get().lower()); center,matrix,half=self.geometry(p,s); mouse=np.array([e.x,e.y]); local=matrix.T@(mouse-center)
        mode=None
        for key,point in self.handles(p,s).items():
            if np.linalg.norm(mouse-point)<=10: mode=key; break
        if mode is None and np.all(np.abs(local)<=half+4): mode='move'
        if mode is None: return
        self.dragging=(mode,mouse,copy.deepcopy(p),center,matrix,half,self.transform[2]); self.drag_checkpoint=False
    def drag_move(self,e):
        if not self.dragging or not self.editable(): return
        mode,origin,old,center,matrix,half,z=self.dragging; mouse=np.array([e.x,e.y]); delta=mouse-origin; p=getattr(self.selected(),self.endpoint.get().lower()); new=copy.deepcopy(old)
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
        self.canvas.focus_set(); self.checkpoint(); p=getattr(self.selected(),self.endpoint.get().lower())
        if e.state&1: p['rot']=round(p['rot']+5*direction,3)
        else:
            for k in ('sc_x','sc_y'): p[k]=round(math.copysign(max(.005,abs(p[k])*1.1**direction),p[k]),5)
        self.pose_changed(); return 'break'
    def nudge(self,e):
        directions={'Left':(-1,0),'Right':(1,0),'Up':(0,-1),'Down':(0,1)}
        if not self.editable() or e.keysym not in directions: return
        self.checkpoint(); p=getattr(self.selected(),self.endpoint.get().lower()); dx,dy=directions[e.keysym]; step=10 if e.state&1 else 1; p['x']+=dx*step; p['y']+=dy*step; self.pose_changed(); return 'break'
    def draw_handles(self,s):
        c=self.canvas; p=getattr(s,self.endpoint.get().lower()); center,matrix,half=self.geometry(p,s); handles=self.handles(p,s); color='#63e69a' if self.endpoint.get()=='Start' else '#ffad60'
        if self.show_path.get():
            other=s.end if self.endpoint.get()=='Start' else s.start; target,_,_=self.geometry(other,s); c.create_line(*center,*target,fill='#bbc5d2',dash=(4,4)); x,y=target; c.create_oval(x-5,y-5,x+5,y+5,outline='#ffad60' if self.endpoint.get()=='Start' else '#63e69a',width=2)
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
            self.view_monitor=identity; self.view_zoom=1.; self.view_pan=(0.,0.)
            self.background_key=None; self.background_image=None; self.background_cache=None
            self.zoom_label.configure(text='Fit 100%')
    def reset_view(self):
        self.view_zoom=1.; self.view_pan=(0.,0.); self.draw()
    def zoom_view(self,factor,point=None):
        if not hasattr(self,'transform') or self.dragging: return
        new=max(1.,min(4.,self.view_zoom*factor)); ratio=new/self.view_zoom
        w,h=self.canvas.winfo_width(),self.canvas.winfo_height()
        x,y=point or (w/2,h/2); px,py=self.view_pan
        self.view_pan=(x-w/2+(px+w/2-x)*ratio,y-h/2+(py+h/2-y)*ratio)
        self.view_zoom=new
        if new==1.: self.view_pan=(0.,0.)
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
        px,py=self.view_pan; px=max(-350*scale/2,min(350*scale/2,px)); py=max(-700*scale/2,min(700*scale/2,py)); self.view_pan=(px,py)
        ox=(w-350*scale)/2+px; oy=(h-700*scale)/2+py; self.transform=(ox,oy,scale)
        self.zoom_label.configure(text=f'Fit {self.view_zoom*100:.0f}%')
        q=self.preview_project(); s=self.selected(); poses=self.renderer.poses(q,self.frame) if self.preview else ([(s,getattr(s,self.endpoint.get().lower()))] if s else [])
        c.create_rectangle(ox,oy,ox+350*scale,oy+700*scale,fill='#080b10',outline='#737e8b')
        try:
            # Render only the visible portion, not the full zoomed playfield.
            left=max(0,math.ceil(ox)); top=max(0,math.ceil(oy)); right=min(w,math.floor(ox+350*scale)); bottom=min(h,math.floor(oy+700*scale))
            pw,ph=right-left,bottom-top
            if pw>0 and ph>0:
                bg=self.background_region(ox,oy,scale,left,top,pw,ph)
                if self.show_shape.get() and poses:
                    yy,xx=np.mgrid[:ph,:pw]; xy=np.column_stack(((xx.ravel()+left-ox)/scale+25,(yy.ravel()+top-oy)/scale+50))
                    overlay=Image.fromarray(self.renderer.render(q,poses,xy).reshape(ph,pw,3))
                    bg=ImageChops.screen(bg,overlay) if bg is not None else overlay
                if bg is not None:
                    self.photo=ImageTk.PhotoImage(bg); c.create_image(left,top,anchor='nw',image=self.photo)
            colors=self.renderer.render(q,poses)
            _, active_frames=schedule(q.segments)
            released=self.preview and self.frame==active_frames and q.last_frame=='Transparent'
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
        total=frame_count(q); self.updating=True; self.scrub.configure(to=max(0,total-1)); self.scrub.set(self.frame); self.updating=False; self.time_label.configure(text=f'{self.frame*STEP_MS/1000:.2f} / {total*STEP_MS/1000:.2f} s  •  '+(('Solo: '+q.segments[0].name if self.solo_project is not None else 'Playback') if self.preview else self.endpoint.get()+' pose')); self.draw_timeline()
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
            x=xpos(f); c.create_line(x,0,x,height,fill='#424953'); ruler.create_text(x,11,text=f'{f*STEP_MS/1000:.2f}s',fill='#aab5c4')
        active={id(s):(base,start,end) for s,base,start,end in rows}
        for i,s in enumerate(self.project.segments):
            y=i*22
            if i==self.index: c.create_rectangle(0,y,w,y+22,fill='#35465b',outline='')
            if id(s) in active:
                base,start,end=active[id(s)]
                for lo,hi,col in ((base,start,'#4b5563'),(start,end,['#527cbd','#9768bb','#338b83'][i%3])):
                    x1=max(left,xpos(lo)); x2=min(right,xpos(hi))
                    if x2>x1: c.create_rectangle(x1,y+3,x2,y+19,fill=col,outline='')
                if i==self.index and not s.locked:
                    for f in (start,end):
                        x=xpos(f)
                        if left<=x<=right: c.create_line(x,y+4,x,y+18,fill='#ffffff',width=3)
            c.create_rectangle(0,y,left,y+22,fill='#35465b' if i==self.index else '#20252d',outline='')
            c.create_text(8,y+11,anchor='w',text=f'{i+1:02}  {s.name[:14]}'+(' [lock]' if s.locked else '')+(' [off]' if not s.active else ''),fill='white' if s.active else '#a0a7b0')
        x=xpos(self.frame+(self.solo_offset if self.solo_project is not None else 0))
        if left<=x<=right: c.create_line(x,0,x,height,fill='#ffcc75',width=2); ruler.create_line(x,0,x,22,fill='#ffcc75',width=2)
        if self.track_drag and self.track_drag['kind']=='reorder':
            y=self.track_drag.get('target',self.index)*22; c.create_line(0,y,w,y,fill='#ffcc75',width=2)
    def track_hit(self,e):
        if e.widget is not self.timeline: return None
        i=int(self.timeline.canvasy(e.y)//22)
        if not 0<=i<len(self.project.segments): return None
        if e.x<155: return i,'reorder',None
        s=self.project.segments[i]; _,visible,ppf=self.timeline_metrics()
        for seg,base,start,end in schedule(self.project.segments)[0]:
            if seg is not s: continue
            x1=155+(start-self.timeline_offset)*ppf; x2=155+(end-self.timeline_offset)*ppf
            edge=min(6,max(1,(x2-x1)/3))
            if abs(e.x-x1)<=edge: kind='left'
            elif abs(e.x-x2)<=edge: kind='right'
            elif x1<e.x<x2: kind='move'
            else: return None
            return i,kind,(base,start,end,visible,ppf)
        return None
    def track_hover(self,e):
        if self.track_drag: return
        hit=self.track_hit(e); self.timeline.configure(cursor={'left':'sb_h_double_arrow','right':'sb_h_double_arrow','move':'fleur','reorder':'hand2'}.get(hit[1] if hit else '', ''))
    def timeline_click(self,e):
        hit=self.track_hit(e)
        if hit:
            i,kind,data=hit; self.commit(); self.multi=[i]; self.index=i; self.edit()
            if self.selected().locked: return
            d={'kind':kind,'index':i,'x':e.x,'y':self.timeline.canvasy(e.y),'changed':False,'target':i}
            if data:
                base,start,end,visible,ppf=data; d.update(base=base,start=start,end=end,visible=visible,ppf=ppf,delay=self.selected().delaysteps,duration=self.selected().duration)
            self.track_drag=d; return
        if self.solo_project is not None: self.pause(); self.solo_project=None; self.solo_offset=0
        total,_,ppf=self.timeline_metrics(); self.scrubbed(max(0,min(total-1,round(self.timeline_offset+(e.x-155)/ppf))))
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
        s.delaysteps=delay; s.duration=duration; self.vars['delaysteps'].set(delay); self.vars['duration'].set(duration); self.draw()
    def track_release(self,e):
        d=self.track_drag
        if not d: return
        self.track_motion(e); self.track_drag=None
        if d['kind']=='reorder' and d['target']!=d['index'] and not self.locked_selection(range(min(d['target'],d['index']),max(d['target'],d['index'])+1)):
            self.checkpoint(); s=self.project.segments.pop(d['index']); self.project.segments.insert(d['target'],s); self.index=d['target']; self.multi=[self.index]
        self.refresh()
    def scrubbed(self,v):
        if not self.updating: self.pause(); self.preview=True; self.frame=max(0,min(frame_count(self.preview_project())-1,int(float(v)))); self.draw()
    def advance_clock(self, now):
        self.playhead += max(0.0, now-self.clock_at)*1000/STEP_MS*self.speed
        self.clock_at=now
    def change_speed(self, event=None):
        if self.playing: self.advance_clock(time.monotonic())
        self.speed=float(self.speed_var.get().rstrip('×'))
    def reset_speed(self):
        self.speed_var.set('1×'); self.change_speed()
    def play(self):
        self.pause(); self.solo_project=None; self.solo_offset=0; self.start_preview()
    def start_preview(self):
        _,total=schedule(self.preview_project().segments)
        if not total: self.edit(); return
        self.preview=True; self.playing=True; self.frame=0; self.playhead=0.0; self.clock_at=time.monotonic(); self.tick()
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
            else: self.frame=count-1; self.playing=False
        else: self.frame=int(self.playhead)
        self.draw()
        if self.playing:
            delay=15
            if q.last_frame!='None' and self.frame==count-1:
                delay=max(15,math.ceil(STEP_MS/self.speed))
            self.job=self.root.after(delay,self.tick)
    def pause(self):
        self.playing=False
        if getattr(self,'job',None) is not None:
            self.root.after_cancel(self.job); self.job=None
    def edit(self): self.rgb_drag=None; self.dragging=None; self.pause(); self.solo_project=None; self.solo_offset=0; self.preview=False; self.frame=0; self.refresh()
    def confirm(self): return not self.dirty or messagebox.askyesno('Unsaved changes','Discard unsaved changes?')
    def folder(self,key,fallback):
        if self.workspace and key in ('sets','segments','segment','export','monitor','background','save','open'):
            return str(self.workspace/({'segment':'segments','export':'shows','monitor':'monitors','background':'playfield','save':'','open':''}.get(key,key)))
        value=self.folders.get(key)
        return value if isinstance(value,str) and Path(value).is_dir() else str(fallback)
    def remember_folder(self,key,path):
        self.folders[key]=str(Path(path).resolve().parent)
    def persist_settings(self):
        data={'colour_presets':self.presets,'machine_profiles':self.profiles,'last_machine':self.project.machine,'recent_projects':self.recent,'backgrounds':self.backgrounds,'metadata_defaults':self.metadata_defaults,'output_defaults':self.defaults,'folders':self.folders,'last_project':self.last_opened,
              'monitor':str(self.monitor_path()),'preview_speed':self.speed,'loop':self.loop.get(),
              'show_shape':self.show_shape.get(),'show_path':self.show_path.get(),
              'panel_widths':[self.horizontal.sash_coord(i)[0] for i in range(3)],'geometry':self.root.geometry(),'maximized':self.root.state()=='zoomed'}
        try:
            self.settings_path.parent.mkdir(parents=True,exist_ok=True)
            tmp=self.settings_path.with_suffix('.tmp'); tmp.write_text(json.dumps(data,indent=2),encoding='utf-8'); tmp.replace(self.settings_path)
        except OSError as exc:
            messagebox.showerror('Settings could not be saved',str(exc),parent=self.root)
    def close(self):
        if self.confirm():
            self.persist_settings()
            try:
                self.timeline_pref.parent.mkdir(parents=True,exist_ok=True)
                if self.timeline_manual: self.timeline_pref.write_text(json.dumps({'timeline_height':self.timeline_height}))
                else: self.timeline_pref.unlink(missing_ok=True)
            except OSError: pass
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
        combo=ttk.Combobox(panel,textvariable=choice,values=values,state='readonly',width=48); combo.pack(fill='x',pady=6)
        ttk.Label(panel,text='Segments and sets remain independent of the machine.').pack(anchor='w',pady=(0,8))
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
        names=set(); self.thumbs=[]
        dirs=self.shape_dirs() if self.shape_scope.get()=='All shapes' else ([self.workspace/'shapes'] if self.workspace else [])
        for folder in dirs: names.update(p.name for p in folder.glob('*.png'))
        self.shape_names=sorted(names,key=str.casefold)
        for name in self.shape_names:
            with Image.open(shape_source(name,self.shape_dirs())) as src: im=src.convert('RGBA')
            im.thumbnail((36,36)); bg=Image.new('RGBA',(36,36),'#303030'); bg.alpha_composite(im,((36-im.width)//2,(36-im.height)//2)); self.thumbs.append(ImageTk.PhotoImage(bg))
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
        if disk.current_set and not (folder/disk.current_set).is_file(): disk.current_set=''; q.current_set=''
        groupfile=Path(q.monitor).with_suffix('.groups.json'); groupfile.write_text(json.dumps({'groups':q.groups},indent=2),encoding='utf-8')
        temp=folder/'project.tmp'; disk.save(temp); temp.replace(folder/'project.json')
        self.workspace=folder; self.path=str(folder/'project.json'); self.project=q; self.project_name=folder.name; self.backgrounds[self.view_identity()]=background
        self.renderer=self.make_renderer(q.monitor); self.dirty=False; self.reload_shapes(); self.refresh(); self.last_opened=self.path; self.add_recent(self.path); self.status.set('Saved '+folder.name)
        if old!=folder: self.undo_stack.clear(); self.redo_stack.clear()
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
        if not confirmed and not self.confirm(): return
        try:
            p=Path(p).resolve(); project=Project.load(p); folder=p.parent if project.workspace else None
            m=Path(project.monitor); monitor=m if m.is_absolute() else (folder or ROOT)/m
            renderer=Renderer(folder/'shapes' if folder else ROOT/'shapes',load_lights(monitor)); renderer.fallback_shape_dir=ROOT/'shapes'
            if folder:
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
            self.reload_shapes(); self.edit(); self.last_opened=str(p); self.add_recent(p)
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
        scope=tk.StringVar(value='Project' if self.workspace else 'Global'); kind=tk.StringVar(value='sets'); files=[]
        top=ttk.Frame(dialog); top.pack(fill='x'); scopes=['Global']+(['Project'] if self.workspace else [])+['Other project']
        for var,values in ((scope,scopes),(kind,['sets','segments','shows','shapes'])):
            combo=ttk.Combobox(top,textvariable=var,values=values,state='readonly'); combo.pack(side='left',fill='x',expand=True); combo.bind('<<ComboboxSelected>>',lambda e:refresh())
        lb=tk.Listbox(dialog); lb.pack(fill='both',expand=True); other=[None]
        def refresh():
            lb.delete(0,'end'); files.clear()
            if scope.get()=='Other project':
                if other[0] is None:
                    p=filedialog.askdirectory(parent=dialog,initialdir=ROOT/'projects'); other[0]=Path(p) if p else None
                base=other[0]
            else:base=self.workspace if scope.get()=='Project' else ROOT
            if base is None:return
            extensions={'sets':('.scset','.txt'),'segments':('.scseg','.txt'),'shows':('.yaml','.yml'),'shapes':('.png',)}[kind.get()]
            for p in sorted((base/kind.get()).glob('*')):
                if p.is_file() and p.suffix.lower() in extensions:files.append(p); lb.insert('end',p.name)
        def open_item(mode='choose'):
            ids=lb.curselection()
            if not ids:return
            p=files[ids[0]]
            if kind.get() in ('sets','segments'):dialog.destroy(); self.load_set(mode,p)
            elif kind.get()=='shapes' and self.workspace:
                try:copy_asset(p,self.workspace/'shapes'); self.reload_shapes(); refresh()
                except Exception as exc:messagebox.showerror('Import failed',str(exc),parent=dialog)
            elif kind.get()=='shows':dialog.destroy(); self.open_show(p)
            else:messagebox.showinfo('Library',str(p),parent=dialog)
        lb.bind('<Double-1>',lambda e:open_item('replace' if kind.get()=='sets' else 'choose')); ttk.Button(dialog,text='Open / import',command=open_item).pack(); ttk.Button(dialog,text='Close',command=dialog.destroy).pack(); refresh()
    def confirm_set(self):
        if self.project.current_set and self.set_baseline==self.project.segments:return True
        return not self.project.segments or messagebox.askyesno('Change set','Replace the current animation? Save it as a set first if you want to keep it.')
    def new_set(self):
        self.commit()
        if not self.confirm_set(): return
        self.checkpoint(); self.project.segments=[]; self.project.current_set=''; self.set_baseline=None; self.select_indices([])
    def play_selection(self):
        self.commit(); ids=self.selection_indices()
        if not ids: return
        self.pause(); self.solo_project=copy.copy(self.project); self.solo_project.segments=subset_segments(self.project.segments,ids); self.solo_offset=0; self.start_preview()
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
        ext='.scseg' if kind=='segment' else '.scset'; folder='segments' if kind=='segment' else 'sets'
        p=filedialog.asksaveasfilename(initialdir=str(ROOT/folder) if global_library else self.folder(folder,ROOT/folder),defaultextension=ext,filetypes=[('ShowCreator '+kind,'*'+ext)],initialfile=(segs[0].name if kind=='segment' else Path(self.project.current_set).stem if all_segments and self.project.current_set else self.project_name)+ext)
        if p:
            try:
                p=Path(p).resolve(); base=p.parent.parent if p.parent.name==folder else p.parent
                segs=collect_shapes(segs,self.shape_dirs(),base/'shapes'); save_component(p,segs,kind)
                if all_segments and self.workspace and p.is_relative_to(self.workspace/'sets'):
                    self.project.current_set=p.relative_to(self.workspace).as_posix(); self.set_baseline=copy.deepcopy(segs); self.dirty=True; self.update_name()
                self.remember_folder(folder,p); self.status.set('Saved '+p.name)
            except Exception as exc: messagebox.showerror('Save failed',str(exc))
    def load_set(self,mode,p=None):
        p=p or filedialog.askopenfilename(initialdir=self.folder('sets',ROOT/'sets'),filetypes=[('Segments / sets','*.scseg *.scset *.txt'),('All files','*')])
        if not p: return
        try:
            segs=load_component(p)
            if not segs: raise ValueError('No segments in file')
            if mode=='choose':
                dialog=tk.Toplevel(self.root); dialog.title('Load animation component'); dialog.transient(self.root); dialog.grab_set()
                ttk.Label(dialog,text='Choose where to load the animation:',padding=10).pack()
                choice=[]
                for label,key in [('Append after animation ends','append'),('Insert after selected segment','after'),('Insert at playhead','playhead'),('Overlay at time zero','overlay'),('Replace current set','replace')]:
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
                        save_component(candidate,segs,kind); p=copy_asset(candidate,self.workspace/('segments' if kind=='segment' else 'sets'))
            self.apply_component(segs,mode)
            if mode=='replace':
                source=Path(p).resolve(); self.project.current_set=source.relative_to(self.workspace).as_posix() if self.workspace and source.is_relative_to(self.workspace/'sets') else ''; self.set_baseline=copy.deepcopy(segs) if self.project.current_set else None
            self.reload_shapes(); self.update_name(); self.remember_folder('sets',p)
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
