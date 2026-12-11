"""Experimental Qt editor; native animation editing and saving."""
from pathlib import Path
import copy
import math
import time
import sys
import json
import os
from engine import LightGeometry, allowed_lights, memberships, frame_count, Segment, Project, Renderer, load_component, load_lights, schedule, subset_segments, save_component, STEP_MS
from workspace import component_shape_dirs, animation_files, new_animation_path, write_animation, managed_animation, collect_shapes, create_workspace, copy_asset, change_animation_file, create_named_animation

ROOT = Path(__file__).resolve().parent

def open_preview(path):
    path = Path(path).resolve()
    project = Project.load(path)
    folder = path.parent
    monitor = Path(project.monitor)
    if not monitor.is_absolute():
        monitor = folder / monitor if (folder / monitor).exists() else ROOT / monitor
    renderer = Renderer(folder / 'shapes', load_lights(monitor))
    renderer.fallback_shape_dir = ROOT / 'shapes'
    return project, renderer

SHAPE_EXTENSIONS = ('.png', '.jpg', '.jpeg', '.bmp', '.webp')


def shape_library_paths(root, project_folder=None, project_only=False):
    """Project shapes override global names, matching the renderer."""
    folders = [] if project_only else [Path(root)/'shapes']
    if project_folder is not None:
        folders.append(Path(project_folder)/'shapes')
    paths = {}
    for folder in folders:
        for path in folder.iterdir() if folder.is_dir() else ():
            if path.is_file() and path.suffix.lower() in SHAPE_EXTENSIONS:
                paths[path.name] = path
    return sorted(paths.items(), key=lambda item: (item[0].casefold(), item[0]))


def assign_shape(segment, source, project_folder):
    """Validate and copy a shape without changing any other segment data."""
    from PIL import Image
    if segment.locked:
        raise ValueError('Unlock the segment before changing its shape')
    source = Path(source)
    if source.suffix.lower() not in SHAPE_EXTENSIONS:
        raise ValueError('Unsupported shape image format')
    with Image.open(source) as image:
        image.verify()
    name = copy_asset(source, Path(project_folder)/'shapes').name
    segment.image_name = name
    return name


def timing_value(key,value,seconds=False):
    """Match legacy frame rounding and duration storage (milliseconds)."""
    if key not in ('duration','delaysteps') or not math.isfinite(float(value)):
        raise ValueError('Invalid timing')
    count=max(1 if key=='duration' else 0,math.floor((float(value)*1000/STEP_MS if seconds else float(value))+.5))
    return count*STEP_MS if key=='duration' else count


def animation_rows(folder, active, segments, dirty, cache):
    """Return navigator rows with live active statistics and cached disk statistics."""
    files=animation_files(folder); rows=[]
    for path in files:
        current=path==active
        label=path.stem if path.parent.name=='animations' and path.suffix.lower()=='.scset' else f'{path.stem} ({path.parent.name}/{path.suffix[1:]})'
        try:
            if current: info=(len(segments),schedule(segments)[1])
            else:
                st=path.stat(); stamp=(st.st_mtime_ns,st.st_size)
                if path not in cache or cache[path][0]!=stamp:
                    saved=load_component(path); cache[path]=(stamp,(len(saved),schedule(saved)[1]))
                info=cache[path][1]
            count,duration=str(info[0]),f'{info[1]*STEP_MS/1000:.2f}s'
        except Exception: count,duration='—','Unreadable'
        rows.append((path,label+(' *' if current and dirty else ''),count,duration))
    for path in list(cache):
        if path not in files: del cache[path]
    if active not in files: rows.insert(0,(None,'Untitled animation'+(' *' if dirty else ''),str(len(segments)),f'{schedule(segments)[1]*STEP_MS/1000:.2f}s'))
    return rows


def import_component_segments(existing, incoming, mode, selected=(), playhead=0):
    if mode=='replace': return copy.deepcopy(incoming),0
    rows,total=schedule(existing); at=len(existing); offset=0
    ids=sorted(set(i for i in selected if 0<=i<len(existing)))
    if mode=='append': offset=total
    elif mode=='playhead': offset=max(0,int(playhead))
    elif mode=='after':
        at=ids[-1]+1 if ids else len(existing)
        offset=max((end for seg,base,start,end in rows if any(seg is existing[i] for i in ids)),default=0) if ids else total
    elif mode!='overlay': raise ValueError('Unknown import mode')
    result=subset_segments(existing,range(len(existing)),False) if mode=='after' else copy.deepcopy(existing)
    added=subset_segments(incoming,range(len(incoming)),False)
    for seg in added: seg.delaysteps+=offset
    result[at:at]=added
    return result,at


def move_selection(segments, indices, delta):
    ids=sorted(set(indices)); n=len(segments)
    if delta not in (-1,1) or not ids or min(ids)<0 or max(ids)>=n or min(ids)+delta<0 or max(ids)+delta>=n: return None
    if any(segments[i].locked for i in set(ids)|{i+delta for i in ids}): return None
    result=list(segments)
    for i in (ids if delta<0 else reversed(ids)): result[i],result[i+delta]=result[i+delta],result[i]
    return result,[i+delta for i in ids]


def segment_label(segment):
    return segment.name + (' [locked]' if segment.locked else '') + (' [off]' if not segment.active else '')


def read_local_settings():
    try:
        data=json.loads((Path(os.environ.get('APPDATA') or Path.home()/'.config')/'ShowCreator4'/'settings.json').read_text(encoding='utf-8'))
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError): return {}


COLOUR_KEYS = ('cl_r','cl_g','cl_b','cl_a')
BUILTIN_COLOURS = {'White':[255,255,255,255], 'Red':[255,0,0,255], 'Green':[0,255,0,255], 'Blue':[0,0,255,255], 'Yellow':[255,255,0,255], 'Cyan':[0,255,255,255], 'Magenta':[255,0,255,255], 'Black':[0,0,0,255], 'Transparent':[0,0,0,0]}

def valid_colour_presets(data):
    if not isinstance(data,dict): return {}
    return {name.strip():list(rgba) for name,rgba in data.items() if isinstance(name,str) and name.strip() and isinstance(rgba,list) and len(rgba)==4 and all(type(v) is int and 0<=v<=255 for v in rgba)}

def apply_pose_rgba(segment,index,rgba):
    if segment.locked or not 0<=index<len(pose_choices(segment)): raise ValueError('Select an unlocked pose')
    if not isinstance(rgba,(tuple,list)) or len(rgba)!=4 or any(type(v) is not int or not 0<=v<=255 for v in rgba): raise ValueError('Invalid RGBA values')
    for key,value in zip(COLOUR_KEYS,rgba): set_pose_value(segment,index,key,value)

def atomic_project_save(project,path):
    import tempfile
    path=Path(path); fd,tmp=tempfile.mkstemp(dir=path.parent,suffix='.tmp'); os.close(fd)
    try: project.save(tmp); Path(tmp).replace(path)
    finally: Path(tmp).unlink(missing_ok=True)


def prepare_machine(project,folder,name,monitor,profile=None,defaults=None):
    from engine import DEFAULT_GROUPS, EXPORT_SPEEDS, METADATA_KEYS
    profile=profile or {}; defaults=defaults or {}; folder=Path(folder); monitor=Path(monitor)
    if not monitor.is_absolute(): monitor=ROOT/monitor
    lights=load_lights(monitor); q=copy.deepcopy(project)
    target=copy_asset(monitor,folder/'monitors'); q.machine=name; q.monitor=target.relative_to(folder).as_posix(); q.group_monitor=q.monitor
    try: groups=json.loads(monitor.with_suffix('.groups.json').read_text(encoding='utf-8')).get('groups',DEFAULT_GROUPS)
    except (OSError,ValueError,AttributeError): groups=DEFAULT_GROUPS
    q.groups=copy.deepcopy(profile.get('groups',groups)); q.group_states={}; q.light_states={}
    allowed={'mode':('Colour','B/W','Transparent'),'blend':('Additive','Mask'),'show_version':(4,5,6),'export_speed':EXPORT_SPEEDS,'last_frame':('None','Blank','Transparent')}
    output={**defaults.get('output_defaults',{}),**profile.get('output',{})}
    for k,values in allowed.items(): setattr(q,k,output[k] if output.get(k) in values else getattr(Project(),k))
    threshold=output.get('threshold'); q.threshold=threshold if type(threshold) is int and 0<=threshold<=255 else Project().threshold
    q.metadata=copy.deepcopy(profile.get('metadata',defaults.get('metadata_defaults',{k:True for k in METADATA_KEYS})))
    q.background=copy.deepcopy(profile.get('background',{}))
    if q.background.get('path'):
        source=Path(q.background['path']); source=source if source.is_absolute() else ROOT/source
        q.background['path']=copy_asset(source,folder/'playfield').relative_to(folder).as_posix()
    renderer=Renderer(folder/'shapes',lights); renderer.fallback_shape_dir=ROOT/'shapes'
    return q,renderer


def pose_choices(segment):
    return [('Start', segment.start)] + [(f'Keyframe {i+1} ({k["time"]:.0%})', k['pose']) for i,k in enumerate(segment.keyframes)] + [('End', segment.end)]


def scoped_project(project, scope, current, selected):
    if scope == 'Full animation':
        return project
    result = copy.copy(project)
    if scope == 'Current segment' and 0 <= current < len(project.segments):
        solo = copy.deepcopy(project.segments[current])
        solo.active = True; solo.followprevious = False; solo.delaysteps = 0
        solo.startOn = solo.EndOn = False
        result.segments = [solo]
        result.last_frame = "None"
    elif scope == 'Selected segments':
        result.segments = subset_segments(project.segments, selected)
    else:
        result.segments = []
    return result


def playback_tick(head, current, count, explicit_end, loop):
    """Return (frame, playhead, running, held_ending) for elapsed frame time."""
    if count <= 0:
        return 0, 0.0, False, False
    if explicit_end and current < count-1 <= head:
        return count-1, float(count-1), True, True
    if head >= count:
        if not loop:
            return count, float(count), False, False
        head %= count
    return int(head), head, True, False


def set_pose_value(segment, index, key, value):
    if segment.locked: raise ValueError('Segment is locked')
    if key not in ('x','y','sc_x','sc_y','rot','cl_r','cl_g','cl_b','cl_a'): raise ValueError('Unknown pose field')
    value=float(value)
    if not math.isfinite(value): raise ValueError('Enter a finite number')
    if key.startswith('cl_') and not 0 <= value <= 255: raise ValueError('Colour values must be between 0 and 255')
    if key in ('sc_x','sc_y') and abs(value)<.005: raise ValueError('Scale magnitude must be at least 0.005')
    choices=pose_choices(segment)
    if not 0<=index<len(choices): raise ValueError('Select a pose')
    choices[index][1][key]=value


def save_native_animation(folder, relative, segments, name=None, root=ROOT):
    folder=Path(folder).resolve()
    if name is None:
        target=managed_animation(folder,relative)
        if target.suffix.lower()!='.scset': raise ValueError('Save legacy animations under a new name')
    else:
        target=new_animation_path(folder,name)
    result=collect_shapes(segments,[folder/'shapes',Path(root)/'shapes'],folder/'shapes')
    if name is None:
        write_animation(target,result)
    else:
        # Exclusive allocation avoids replacing an existing show on Save As.
        from engine import save_component
        import tempfile, os
        target.parent.mkdir(parents=True,exist_ok=True)
        fd,tmp=tempfile.mkstemp(dir=target.parent,suffix='.tmp'); os.close(fd)
        try:
            save_component(tmp,result,'set')
            with target.open('xb') as out:
                try: out.write(Path(tmp).read_bytes())
                except Exception:
                    out.close(); target.unlink(missing_ok=True); raise
        finally: Path(tmp).unlink(missing_ok=True)
    return target,result


def persist_active_animation(manifest, target, segments):
    """Update the saved active animation without changing other project settings."""
    import json, tempfile, os
    from dataclasses import asdict
    manifest=Path(manifest).resolve()
    relative=Path(target).resolve().relative_to(manifest.parent) if target else None
    if relative is not None: managed_animation(manifest.parent, relative)
    data=json.loads(manifest.read_text(encoding='utf-8'))
    data['current_set']=relative.as_posix() if relative else ''
    data['segments']=[asdict(s) for s in segments]
    fd,tmp=tempfile.mkstemp(dir=manifest.parent,suffix='.tmp'); os.close(fd)
    try:
        Path(tmp).write_text(json.dumps(data,indent=2),encoding='utf-8'); Path(tmp).replace(manifest)
    finally: Path(tmp).unlink(missing_ok=True)


def copy_pose_fields(segment, first, second, swap=False, colour=False, full=False):
    if segment.locked: raise ValueError('Segment is locked')
    poses=pose_choices(segment)
    if first==second or not (0<=first<len(poses) and 0<=second<len(poses)): raise ValueError('Select two different poses')
    a,b=poses[first][1],poses[second][1]
    keys=tuple(a) if full else ('cl_r','cl_g','cl_b','cl_a') if colour else ('x','y','sc_x','sc_y','rot')
    for key in keys:
        old=b[key]; b[key]=a[key]
        if swap: a[key]=old


def mirror_pose_fields(segment, axis, index=None):
    if segment.locked: raise ValueError('Segment is locked')
    if axis not in ('x','y'): raise ValueError('Invalid mirror axis')
    poses=pose_choices(segment)
    if index is not None and not 0<=index<len(poses): raise ValueError('Select a pose')
    for _,pose in (poses if index is None else [poses[index]]):
        pose[axis]=(400 if axis=='x' else 800)-pose[axis]
        pose['rot']=-pose['rot']; pose['sc_'+axis]=-pose['sc_'+axis]


def reverse_segment_poses(segment):
    if segment.locked: raise ValueError('Segment is locked')
    segment.reverse_poses()


def edit_linked_scale(segment,index,key,value,linked=False):
    if not linked or key not in ('sc_x','sc_y'):
        set_pose_value(segment,index,key,value); return
    poses=pose_choices(segment)
    if not 0<=index<len(poses): raise ValueError('Select a pose')
    pose=poses[index][1]; other='sc_y' if key=='sc_x' else 'sc_x'
    value=float(value); new_other=pose[other]*abs(value/pose[key]) if abs(pose[key])>=.005 else value
    if not math.isfinite(new_other) or abs(new_other)<.005: raise ValueError('Linked scale magnitude must be at least 0.005')
    set_pose_value(segment,index,key,value); set_pose_value(segment,index,other,new_other)


PLAYFIELD_RECT = (25, 50, 350, 700)
HANDLE_AXES = ((-1,-1),(0,-1),(1,-1),(1,0),(1,1),(0,1),(-1,1),(-1,0))


def pose_geometry(pose, width, height, rotation_gap=28):
    """Shape geometry in engine coordinates, independent of the Qt view."""
    import numpy as np
    angle=math.radians(pose['rot']); c,s=math.cos(angle),math.sin(angle)
    centre=np.array([pose['x'],pose['y']],dtype=float)
    matrix=np.array([[c,-s],[s,c]])
    half=np.maximum(.001,np.array([width*abs(pose['sc_x']),height*abs(pose['sc_y'])])/2)
    handles={axes:centre+matrix@(half*np.array(axes)) for axes in HANDLE_AXES}
    handles['rotate']=centre+matrix@np.array([0,-half[1]-rotation_gap])
    return centre,matrix,half,handles


def transformed_pose(old, geometry, mode, origin, mouse, uniform=False):
    """Compute a drag from its original snapshot; never accumulate rounding."""
    import numpy as np
    centre,matrix,half,_=geometry; origin=np.asarray(origin); mouse=np.asarray(mouse)
    delta=mouse-origin; result=dict(old)
    if mode=='move':
        result.update(x=round(old['x']+delta[0],3),y=round(old['y']+delta[1],3))
    elif mode=='rotate':
        a=mouse-centre; b=origin-centre
        if np.linalg.norm(a)>1e-9 and np.linalg.norm(b)>1e-9:
            angle=math.degrees(math.atan2(a[1],a[0])-math.atan2(b[1],b[0]))
            result['rot']=round(old['rot']+(angle+180)%360-180,3)
    else:
        axes=np.array(mode); ratio=np.maximum(.02,1+axes*(matrix.T@delta)/half)
        if uniform: ratio[:]=ratio[int(np.argmax(np.abs(ratio-1)))]
        for i,key in enumerate(('sc_x','sc_y')):
            if axes[i] or uniform: result[key]=round(math.copysign(max(.005,abs(old[key])*ratio[i]),old[key]),5)
    return result


def overlay_bounds(renderer, poses):
    """Include the playfield and shape extents, even outside the monitor."""
    x,y,w,h=PLAYFIELD_RECT; left,top,right,bottom=x,y,x+w,y+h
    for segment,pose in poses:
        ih,iw=renderer.shape(segment.image_name).shape[:2]
        _,_,_,handles=pose_geometry(pose,iw,ih)
        for key in ((-1,-1),(1,-1),(1,1),(-1,1)):
            a,b=handles[key]; left=min(left,a); top=min(top,b); right=max(right,a); bottom=max(bottom,b)
    return math.floor(left),math.floor(top),math.ceil(right),math.ceil(bottom)


def workspace_bounds(renderer, segments):
    """A generous, fixed scene extent established on project load or explicit Fit."""
    x,y,w,h=PLAYFIELD_RECT
    left,top,right,bottom=x-4*w,y-4*h,x+5*w,y+5*h
    if segments:
        a,b,c,d=overlay_bounds(renderer,[(segment,pose) for segment in segments for _,pose in pose_choices(segment)])
        left=min(left,a-w); top=min(top,b-h); right=max(right,c+w); bottom=max(bottom,d+h)
    return left,top,right-left,bottom-top


def pose_hit(geometry, mouse, tolerance):
    """Return whether a point is inside a rotated pose, and near its outline."""
    import numpy as np
    centre,matrix,half,_=geometry
    delta=np.abs(matrix.T@(np.asarray(mouse)-centre))
    inside=bool(np.all(delta<=half+tolerance))
    edge=inside and bool(np.any(np.abs(delta-half)<=tolerance))
    return inside,edge


def render_overlay(renderer, project, poses, bounds, background=None, max_size=(512,1024)):
    """Use exactly the existing engine blend; screen over the photograph only."""
    import numpy as np
    from PIL import Image, ImageChops
    left,top,right,bottom=bounds; w,h=right-left,bottom-top
    if w<=0 or h<=0: raise ValueError('Empty overlay bounds')
    scale=min(1.,max_size[0]/w,max_size[1]/h)
    rw,rh=max(1,math.ceil(w*scale)),max(1,math.ceil(h*scale))
    base=Image.new('RGB',(rw,rh),'#171b22')
    bx,by,bw,bh=PLAYFIELD_RECT
    x0,y0=round((bx-left)*rw/w),round((by-top)*rh/h)
    x1,y1=round((bx+bw-left)*rw/w),round((by+bh-top)*rh/h)
    if x1>x0 and y1>y0:
        board=background.resize((x1-x0,y1-y0),Image.Resampling.BILINEAR) if background is not None else Image.new('RGB',(x1-x0,y1-y0),'#080b10')
        base.paste(board,(x0,y0))
    if poses:
        yy,xx=np.mgrid[:rh,:rw]
        xy=np.column_stack((left+(xx.ravel()+.5)*w/rw,top+(yy.ravel()+.5)*h/rh))
        layer=Image.fromarray(renderer.render(project,poses,xy).reshape(rh,rw,3))
        base=ImageChops.screen(base,layer)
    return base


def playfield_lights(renderer, project, colours, released=False):
    """Use the same monitor geometry and visibility rules as the legacy editor."""
    visible=allowed_lights(project,renderer.lights,'visible')
    enabled=allowed_lights(project,renderer.lights)
    groups=memberships(renderer.lights,project.groups)
    for (name,(x,y)),rgb in zip(renderer.lights.items(),colours):
        if name not in visible: continue
        points=[(x+dx,y+dy) for dx,dy in renderer.light_geometry.get(name,LightGeometry()).vertices()]
        tooltip=f'{name} • {", ".join(sorted(groups[name],key=str.casefold))} • '+('Export disabled' if name not in enabled else 'Released' if released else 'Enabled')
        yield name,points,tuple(map(int,rgb)) if name in enabled and not released else None,tooltip


def save_background(manifest, source, show, brightness, opacity):
    """Update only background settings, preserving unsaved animation isolation."""
    from PIL import Image
    import tempfile
    manifest=Path(manifest); brightness=int(brightness); opacity=int(opacity)
    if not (0<=brightness<=100 and 0<=opacity<=100): raise ValueError('Invalid background settings')
    path=''
    if source:
        with Image.open(source) as im: im.verify()
        path=copy_asset(source,manifest.parent/'playfield').relative_to(manifest.parent).as_posix()
    data={'path':path,'show':bool(show),'brightness':brightness,'opacity':opacity}
    raw=json.loads(manifest.read_text(encoding='utf-8')); raw['background']=data
    fd,tmp=tempfile.mkstemp(dir=manifest.parent,suffix='.tmp'); os.close(fd)
    try:
        Path(tmp).write_text(json.dumps(raw,indent=2),encoding='utf-8'); Path(tmp).replace(manifest)
    finally: Path(tmp).unlink(missing_ok=True)
    return data


def shortcut_pose(segment,index,dx=0,dy=0,scale=1.,rotation=0.):
    if segment.locked: raise ValueError('Select an unlocked pose')
    p=pose_choices(segment)[index][1]
    for key,value in [('x',p['x']+dx),('y',p['y']+dy),('rot',p['rot']+rotation),('sc_x',math.copysign(max(.005,abs(p['sc_x'])*scale),p['sc_x'])),('sc_y',math.copysign(max(.005,abs(p['sc_y'])*scale),p['sc_y']))]:
        set_pose_value(segment,index,key,value)


class EditHistory:
    def __init__(self, limit=100):
        self.limit=limit; self.reset()
    def reset(self): self.past=[]; self.future=[]
    def record(self, segments, index):
        self.past.append((copy.deepcopy(segments),index)); self.past=self.past[-self.limit:]; self.future.clear()
    def step(self, segments, index, redo=False):
        source,dest=(self.future,self.past) if redo else (self.past,self.future)
        if not source: return None
        dest.append((copy.deepcopy(segments),index)); return source.pop()


def make_timeline_view(scene, W, C):
    """Keep the dock's preferred size independent of the animation scene."""
    class TimelineView(W.QGraphicsView):
        def sizeHint(self):
            return C.QSize(320, 160)

        def minimumSizeHint(self):
            return C.QSize(48, 48)

    view = TimelineView(scene)
    view.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Ignored)
    view.setMinimumSize(48, 48)
    view.setAlignment(C.Qt.AlignmentFlag.AlignLeft | C.Qt.AlignmentFlag.AlignTop)
    view.setHorizontalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    view.setVerticalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    return view


def timeline_geometry(orientation, width, height, total):
    """Use the actual view dimensions, not the size of the loaded scene."""
    vertical = orientation == 'Vertical' or (orientation == 'Automatic' and height > width)
    extent = height if vertical else width
    # Reserve label and scrollbar space; large scenes remain scrollable.
    margin = 50 if vertical else 135
    scale = max(1.0, max(1, extent - margin) / max(1, total))
    return vertical, scale


TIMELINE_LEFT=150
TIMELINE_TOP=32
TIMELINE_ROW=24


def timeline_rows(segments):
    active={id(s):(base,start,end) for s,base,start,end in schedule(segments)[0]}
    return [(s,active.get(id(s))) for s in segments]


def timeline_times(segment):
    return [0.0]+[float(k['time']) for k in segment.keyframes]+[1.0]


def timeline_hit(rows,x,y,scale):
    i=math.floor((y-TIMELINE_TOP)/TIMELINE_ROW)
    if not 0<=i<len(rows): return None
    segment,timing=rows[i]
    if x<TIMELINE_LEFT-5: return i,'reorder',None
    if timing is None: return None
    base,start,end=timing
    left=TIMELINE_LEFT+start*scale; right=TIMELINE_LEFT+end*scale
    if abs(y-(TIMELINE_TOP+i*TIMELINE_ROW+12))<=5:
        hits=[(abs(x-(left+(right-left)*t)),j) for j,t in enumerate(timeline_times(segment))]
        if hits and min(hits)[0]<=5: return i,'pose',min(hits)[1]
    edge=min(6,max(1,(right-left)/3))
    if abs(x-left)<=edge: return i,'left',timing
    if abs(x-right)<=edge: return i,'right',timing
    if left<x<right: return i,'move',timing
    return None


def timeline_edit_timing(kind,timing,delay,duration,delta):
    base,start,end=timing; original_start,original_end=start,end
    if kind=='move': start=max(base,start+delta); end=start+original_end-original_start
    elif kind=='left': start=max(base,min(end-1,start+delta))
    elif kind=='right': end=max(start+1,end+delta)
    return (delay if start==original_start else (start-base+1 if start>base else 0),
            duration if end-start==original_end-original_start else (end-start)*STEP_MS)


def timeline_reorder(segments,source,target):
    if not (0<=source<len(segments) and 0<=target<len(segments)): return None
    if any(s.locked for s in segments[min(source,target):max(source,target)+1]): return None
    result=list(segments); result.insert(target,result.pop(source)); return result


def frame_edge_at(x, y, width, height, band=24):
    """Find the closest outer workspace edge, independent of panel geometry."""
    if not (0 <= x < width and 0 <= y < height):
        return None
    edges = {'left': x, 'right': width - 1 - x,
             'top': y, 'bottom': height - 1 - y}
    edge = min(edges, key=edges.get)
    return edge if edges[edge] < band else None


def install_frame_edge_docking(window, docks, W, C, G):
    """Supplement native Qt docking with a drop target at each frame edge.

    Do not consume native mouse events: ordinary panel splits, tabs and floating
    remain Qt's responsibility. Apply an explicit outer-area drop after Qt has
    handled the release. The overlay never intercepts pointer events.
    """
    class EdgeController(C.QObject):
        def __init__(self):
            super().__init__(window)
            self.source = None
            self.origin = None
            self.dragging = False
            self.marker = W.QFrame(window)
            self.marker.setAttribute(C.Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.marker.setStyleSheet('background: #81b5e5; border: 1px solid #4279aa;')
            self.marker.hide()
            W.QApplication.instance().installEventFilter(self)

        def workspace_rect(self):
            rect = window.contentsRect()
            menu = window.menuWidget()
            if menu is not None and menu.isVisible():
                rect.setTop(max(rect.top(), menu.geometry().bottom() + 1))
            status = window.statusBar()
            if status.isVisible():
                rect.setBottom(min(rect.bottom(), status.geometry().top() - 1))
            return rect

        def source_at(self, obj, event):
            if isinstance(obj, W.QDockWidget) and obj in docks.values():
                if obj.isFloating():
                    return None  # Native OS title bar does not use Qt client events.
                child = obj.widget()
                point = event.position().toPoint()
                if child and 0 <= point.y() < child.geometry().top():
                    # Exclude native close/float buttons without reserving a
                    # fixed width (narrow docks must still be draggable).
                    for button in obj.findChildren(W.QAbstractButton, "", C.Qt.FindChildOption.FindDirectChildrenOnly):
                        if button.isVisible() and button.geometry().contains(point):
                            return None
                    return obj
            if isinstance(obj, W.QTabBar) and window.isAncestorOf(obj):
                i = obj.tabAt(event.position().toPoint())
                if i >= 0:
                    title = obj.tabText(i).replace('&', '')
                    return next((d for d in docks.values() if d.windowTitle().replace('&', '') == title), None)
            return None

        def edge_at(self, global_pos):
            r = self.workspace_rect()
            point = window.mapFromGlobal(global_pos) - r.topLeft()
            return frame_edge_at(point.x(), point.y(), r.width(), r.height())

        def show_edge(self, edge):
            if edge is None:
                self.marker.hide(); return
            r = self.workspace_rect()
            thickness = 7
            if edge == 'left': r.setWidth(thickness)
            elif edge == 'right': r.setLeft(r.right()-thickness+1)
            elif edge == 'top': r.setHeight(thickness)
            else: r.setTop(r.bottom()-thickness+1)
            self.marker.setGeometry(r); self.marker.show(); self.marker.raise_()

        def clear(self):
            self.marker.hide(); self.source = None; self.origin = None; self.dragging = False

        def attach(self, dock, edge):
            A = C.Qt.DockWidgetArea
            area = {'left': A.LeftDockWidgetArea, 'right': A.RightDockWidgetArea,
                    'top': A.TopDockWidgetArea, 'bottom': A.BottomDockWidgetArea}[edge]
            if not dock.allowedAreas() & area:
                return
            dock.setFloating(False)
            window.removeDockWidget(dock)
            window.addDockWidget(area, dock)
            dock.show(); dock.raise_()

        def eventFilter(self, obj, event):
            kind = event.type()
            E = C.QEvent.Type
            if kind == E.MouseButtonPress and event.button() == C.Qt.MouseButton.LeftButton:
                self.clear()  # Never carry a prior dock drag into a splitter resize.
                source = self.source_at(obj, event)
                if source is not None:
                    self.source = source; self.origin = event.globalPosition().toPoint(); self.dragging = False
            elif self.source is not None:
                if kind == E.MouseMove and event.buttons() & C.Qt.MouseButton.LeftButton:
                    pos = event.globalPosition().toPoint()
                    if (pos-self.origin).manhattanLength() >= W.QApplication.startDragDistance():
                        self.dragging = True
                    if self.dragging: self.show_edge(self.edge_at(pos))
                elif kind == E.MouseButtonRelease and event.button() == C.Qt.MouseButton.LeftButton:
                    dock = self.source
                    pos = event.globalPosition().toPoint()
                    moved = self.dragging or (pos-self.origin).manhattanLength() >= W.QApplication.startDragDistance()
                    edge = self.edge_at(pos) if moved else None
                    self.clear()
                    if edge is not None:
                        C.QTimer.singleShot(0, lambda d=dock, e=edge: self.attach(d,e))
                elif kind == E.KeyPress and event.key() == C.Qt.Key.Key_Escape:
                    self.clear()
                elif kind == E.ApplicationDeactivate:
                    self.clear()
            return False

    return EdgeController()


def configure_docking(window, W):
    """Allow nested native splits and tab groups, without forcing any dock area."""
    D = W.QMainWindow.DockOption
    window.setDockOptions(D.AllowNestedDocks | D.AllowTabbedDocks | D.AnimatedDocks)
    window.setDockNestingEnabled(True)
    # A real central widget gives Qt a workspace reference even if all four
    # dock areas are empty. It must be able to absorb space when edge docks
    # shrink; a maximum size on this widget can lock the outer splitters.
    if window.centralWidget() is None:
        centre = W.QWidget(window)
        centre.setObjectName('workspaceAnchor')
        centre.setMinimumSize(0, 0)
        centre.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Expanding)
        window.setCentralWidget(centre)


def configure_panel(dock, W, C):
    F = W.QDockWidget.DockWidgetFeature
    dock.setFeatures(F.DockWidgetMovable | F.DockWidgetFloatable | F.DockWidgetClosable)
    dock.setAllowedAreas(C.Qt.DockWidgetArea.AllDockWidgetAreas)


def make_dock_content(widget, W, C):
    """Do not propagate a loaded form's minimum dimensions to its dock.

    Views have their own scrollbars. Composite forms get a scrollable viewport,
    so shrinking a panel never requires hiding or clipping its controls.
    """
    class DockContent(W.QFrame):
        def minimumSizeHint(self):
            return C.QSize(48, 48)

    frame = DockContent()
    frame.setObjectName('dockContent')
    frame.setStyleSheet('QFrame#dockContent { border: 1px solid #89939e; }')
    frame.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Expanding)
    frame.setMinimumSize(48, 48)
    layout = W.QVBoxLayout(frame)
    layout.setContentsMargins(1, 1, 1, 1)
    if isinstance(widget, W.QAbstractScrollArea):
        widget.setMinimumSize(40, 40)
        layout.addWidget(widget)
    else:
        scroll = W.QScrollArea()
        scroll.setFrameShape(W.QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setMinimumSize(40, 40)
        scroll.setSizePolicy(W.QSizePolicy.Policy.Ignored, W.QSizePolicy.Policy.Ignored)
        scroll.setWidget(widget)
        layout.addWidget(scroll)
    return frame


def arrange_default_docks(window, docks, C):
    """Start with all four real Qt edge areas and nested splits within them."""
    A, O = C.Qt.DockWidgetArea, C.Qt.Orientation
    for dock in docks.values():
        dock.setFloating(False)
        window.removeDockWidget(dock)
    for area, key in ((A.LeftDockWidgetArea, 'project'),
                      (A.RightDockWidgetArea, 'properties'),
                      (A.TopDockWidgetArea, 'playfield'),
                      (A.BottomDockWidgetArea, 'timeline')):
        window.addDockWidget(area, docks[key])
    for anchor, key, direction in (
        ('project', 'segments', O.Vertical),
        ('timeline', 'playback', O.Horizontal),
        ('properties', 'poses', O.Vertical),
    ):
        window.splitDockWidget(docks[anchor], docks[key], direction)
    for anchor, key in (('properties', 'groups'), ('poses', 'colour'), ('poses', 'shapes')):
        window.tabifyDockWidget(docks[anchor], docks[key])
    for dock in docks.values():
        dock.show()
    docks['properties'].raise_()
    docks['poses'].raise_()


def main():
    from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
    class Window(W.QMainWindow):
        def __init__(self):
            super().__init__()
            self.setWindowTitle('ShowCreator 4 • Qt editor preview 0.34.19')
            self.resize(1500, 850)
            configure_docking(self, W)
            self.settings = C.QSettings('ShowCreator4', 'QtPreview')
            try: self.colour_presets_data=valid_colour_presets(json.loads(self.settings.value('colour_presets',json.dumps(read_local_settings().get('colour_presets',{})),type=str)))
            except (TypeError,ValueError): self.colour_presets_data={}
            self.colour_drag=None; self.last_edit_pose=0
            self.project = None; self.renderer = None; self.path = None; self.frame = 0
            self.docks = {}; self.preview = None; self.refreshing = False; self.baseline=[]; self.active_path=None; self.updating=False; self.history=EditHistory(); self.segment_clipboard=[]
            file = self.menuBar().addMenu('Project'); file.addAction('New project…', self.new_project); file.addAction('Open project…', self.open_dialog)
            file.addAction('Save project', self.save_project); file.addAction('Project settings…',self.project_settings)
            edit=self.menuBar().addMenu('Edit')
            self.undo_action=edit.addAction('Undo',lambda:self.history_step(False)); self.undo_action.setShortcut(G.QKeySequence.StandardKey.Undo)
            self.redo_action=edit.addAction('Redo',lambda:self.history_step(True)); self.redo_action.setShortcut(G.QKeySequence.StandardKey.Redo); self.undo_action.setEnabled(False); self.redo_action.setEnabled(False)
            self.view = self.menuBar().addMenu('View')
            am=self.menuBar().addMenu('Animation')
            for label,fn in [('New animation…',self.new_animation),('Rename animation…',self.rename_animation),('Duplicate animation…',self.duplicate_animation),('Delete animation…',self.delete_animation)]: am.addAction(label,fn)
            am.addAction('Animation library…',self.library_browser)
            save_action=file.addAction('Save animation',lambda:self.save_animation()); save_action.setShortcut(G.QKeySequence('Ctrl+S'))
            save_as_action=file.addAction('Save animation as…',lambda:self.save_animation(True)); save_as_action.setShortcut(G.QKeySequence('Ctrl+Shift+S'))
            self.view.addAction('Reset workspace layout', self.reset_layout)
            self.view.addAction('Playfield background…',self.background_settings)
            self.view.addSeparator()
            self.details = W.QLabel('Open a project to begin'); self.details.setWordWrap(True)
            self.animation_cache={}; self.navigator_signature=None
            self.animations = W.QTreeWidget(); self.animations.setHeaderLabels(['Animation','Segments','Duration']); self.animations.setRootIsDecorated(False)
            self.animations.header().setSectionResizeMode(0,W.QHeaderView.ResizeMode.Stretch)
            for column in (1,2): self.animations.header().setSectionResizeMode(column,W.QHeaderView.ResizeMode.ResizeToContents)
            self.animations.itemClicked.connect(lambda item,_:self.load_animation(item)); self.animations.itemDoubleClicked.connect(lambda item,_:self.navigator_action(item,self.rename_animation))
            self.animations.setContextMenuPolicy(C.Qt.ContextMenuPolicy.CustomContextMenu); self.animations.customContextMenuRequested.connect(self.navigator_context)
            shortcut=G.QShortcut(G.QKeySequence('F2'),self.animations); shortcut.setContext(C.Qt.ShortcutContext.WidgetWithChildrenShortcut); shortcut.activated.connect(lambda:self.navigator_action(self.animations.currentItem(),self.rename_animation))
            enter=G.QShortcut(G.QKeySequence('Return'),self.animations); enter.setContext(C.Qt.ShortcutContext.WidgetWithChildrenShortcut); enter.activated.connect(lambda:self.load_animation(self.animations.currentItem()))
            holder = W.QWidget(); layout = W.QVBoxLayout(holder); layout.addWidget(self.details)
            for label,fn in [('Project settings…',self.project_settings),('Animation library…',self.library_browser)]:
                button=W.QPushButton(label); button.clicked.connect(fn); layout.addWidget(button)
            layout.addWidget(self.animations)
            row=W.QHBoxLayout(); layout.addLayout(row)
            for label,fn in [('+',self.new_animation),('Rename',self.rename_animation),('Copy',self.duplicate_animation),('−',self.delete_animation),('Save',lambda:self.save_animation())]:
                button=W.QPushButton(label); button.clicked.connect(fn); row.addWidget(button)
            self.add_panel('project','Project / Animations',holder)
            self.segments = W.QListWidget(); self.segments.setSelectionMode(W.QAbstractItemView.SelectionMode.ExtendedSelection); self.segments.currentRowChanged.connect(self.segment_info); self.segments.itemSelectionChanged.connect(self.selection_changed)
            segment_panel=W.QWidget(); sl=W.QVBoxLayout(segment_panel); sl.addWidget(self.segments)
            buttons=W.QHBoxLayout(); sl.addLayout(buttons)
            for title,callback in [('+',self.add_segment),('Duplicate',self.duplicate_segment),('−',self.delete_segment)]:
                b=W.QPushButton(title); b.clicked.connect(callback); buttons.addWidget(b)
            self.segment_menu=self.menuBar().addMenu('Segment')
            self.segment_commands=[('Add',self.add_segment,''),('Rename…',self.rename_segment,'F2'),('Duplicate selection',self.duplicate_segment,'Ctrl+D'),('Delete selection',self.delete_segment,'Delete'),('Move up',lambda:self.move_segments(-1),'Alt+Up'),('Move down',lambda:self.move_segments(1),'Alt+Down'),('Copy',self.copy_segments,'Ctrl+C'),('Cut',self.cut_segments,'Ctrl+X'),('Paste',self.paste_segments,'Ctrl+V'),('Select all',self.segments.selectAll,'Ctrl+A'),('Enable selection',lambda:self.set_segments('active',True),''),('Disable selection',lambda:self.set_segments('active',False),''),('Lock selection',lambda:self.set_segments('locked',True),''),('Unlock selection',lambda:self.set_segments('locked',False),''),('Play selection',self.play_segments,''),('Import segment / animation…',self.library_browser,''),('Replace segment…',self.replace_segment,''),('Save segment…',lambda:self.export_segments('segment'),''),('Save segment to global library…',lambda:self.export_segments('segment',True),''),('Save selection as animation…',lambda:self.export_segments('set'),''),('Save selection to global library…',lambda:self.export_segments('set',True),'')]
            for label,fn,key in self.segment_commands:
                self.segment_menu.addAction(label,fn)
                if key:
                    shortcut=G.QShortcut(G.QKeySequence(key),self.segments); shortcut.setContext(C.Qt.ShortcutContext.WidgetWithChildrenShortcut); shortcut.activated.connect(fn)
            self.segments.itemDoubleClicked.connect(lambda _:self.rename_segment())
            self.segments.setContextMenuPolicy(C.Qt.ContextMenuPolicy.CustomContextMenu); self.segments.customContextMenuRequested.connect(self.segment_context)
            self.add_panel('segments','Segments',segment_panel)
            self.props=W.QWidget(); pf=W.QFormLayout(self.props)
            nav=W.QWidget(); nl=W.QHBoxLayout(nav); nl.setContentsMargins(0,0,0,0)
            self.prev_segment=W.QToolButton(); self.prev_segment.setText('◀'); self.prev_segment.setToolTip('Previous segment'); self.prev_segment.clicked.connect(lambda:self.browse_segment(-1)); nl.addWidget(self.prev_segment)
            self.segment_position=W.QLabel(); self.segment_position.setAlignment(C.Qt.AlignmentFlag.AlignCenter); nl.addWidget(self.segment_position,1)
            self.next_segment=W.QToolButton(); self.next_segment.setText('▶'); self.next_segment.setToolTip('Next segment'); self.next_segment.clicked.connect(lambda:self.browse_segment(1)); nl.addWidget(self.next_segment); pf.addRow(nav)
            self.name_field=W.QLineEdit(); self.name_field.editingFinished.connect(self.edit_properties); pf.addRow('Name',self.name_field)
            shape_row=W.QWidget(); sl=W.QHBoxLayout(shape_row); sl.setContentsMargins(0,0,0,0)
            self.shape_thumb=W.QToolButton(); self.shape_thumb.setIconSize(C.QSize(48,48)); self.shape_thumb.setToolTip('Open Shape Library'); self.shape_thumb.clicked.connect(lambda:self.show_shape_library()); sl.addWidget(self.shape_thumb)
            self.shape_field=W.QComboBox(); self.shape_field.currentTextChanged.connect(self.choose_shape_name); sl.addWidget(self.shape_field,1); pf.addRow('Shape',shape_row)
            self.timing_fields={}
            for key,label,minimum in [('duration','Duration',1),('delaysteps','Delay',0)]:
                line=W.QWidget(); tl=W.QHBoxLayout(line); tl.setContentsMargins(0,0,0,0)
                frames=W.QSpinBox(); frames.setRange(minimum,1000000); frames.setSuffix(' fr'); frames.setKeyboardTracking(False)
                seconds=W.QDoubleSpinBox(); seconds.setDecimals(3); seconds.setRange(minimum*STEP_MS/1000,1000000*STEP_MS/1000); seconds.setSingleStep(STEP_MS/1000); seconds.setSuffix(' s'); seconds.setKeyboardTracking(False)
                frames.setToolTip(f'Edit {label.lower()} in frames'); seconds.setToolTip(f'Edit {label.lower()} in seconds; rounds to nearest frame')
                frames.valueChanged.connect(lambda value,k=key:self.edit_timing(k,value,False)); seconds.valueChanged.connect(lambda value,k=key:self.edit_timing(k,value,True))
                tl.addWidget(frames,1); tl.addWidget(seconds,1); pf.addRow(label,line); self.timing_fields[key]=(frames,seconds)
            self.duration_field=self.timing_fields['duration'][0]; self.delay_field=self.timing_fields['delaysteps'][0]
            self.easing_field=W.QComboBox(); self.easing_field.addItems(['Linear','Ease in','Ease out','Ease in/out']); self.easing_field.currentTextChanged.connect(self.edit_properties); pf.addRow('Easing into End pose',self.easing_field)
            self.active_field=W.QCheckBox('Enabled'); self.follow_field=W.QCheckBox('Follow previous'); self.start_field=W.QCheckBox('Show during delay'); self.end_field=W.QCheckBox('Hold end pose'); self.lock_field=W.QCheckBox('Locked')
            for w in (self.active_field,self.start_field,self.end_field,self.follow_field): w.toggled.connect(self.edit_properties); pf.addRow(w)
            self.lock_field.toggled.connect(self.edit_lock); pf.addRow(self.lock_field)
            self.add_panel('properties','Segment Properties',self.props)
            self.pose_selectors=[]; self.pose_values=[]; self.pose_boxes=[]; self.scale_links=[]; self.pose_activation_widgets={}
            poses=W.QWidget(); self.pose_layout=W.QBoxLayout(W.QBoxLayout.Direction.LeftToRight,poses)
            for i,colour in enumerate(('#bd8b24','#159ab5')):
                box=W.QGroupBox(f'Pose {i+1}'); box.setStyleSheet(f'QGroupBox {{ color: {colour}; font-weight: bold; }}'); form=W.QFormLayout(box)
                selector=W.QComboBox(); self.pose_selectors.append(selector)
                picker=W.QHBoxLayout()
                for text,delta in [('◀',-1),('▶',1)]:
                    b=W.QToolButton(); b.setText(text); b.setToolTip('Select preceding or next pose'); b.clicked.connect(lambda _,side=i,d=delta:self.step_pose(side,d))
                    if delta<0: picker.addWidget(b); picker.addWidget(selector,1)
                    else: picker.addWidget(b)
                form.addRow(picker)
                link=W.QCheckBox('Link scale X/Y'); self.scale_links.append(link); form.addRow(link)
                values={}
                for label,key in [('X','x'),('Y','y'),('Scale X','sc_x'),('Scale Y','sc_y'),('Rotation','rot')]:
                    field=W.QLineEdit(); field.editingFinished.connect(lambda side=i,k=key:self.edit_pose(side,k)); form.addRow(label,field); values[key]=field
                self.pose_values.append(values); self.pose_boxes.append(box); self.pose_layout.addWidget(box); self.register_pose_controls(box,i)
                selector.currentIndexChanged.connect(lambda _, side=i:self.pose_changed(side))
            pose_outer=W.QWidget(); po=W.QVBoxLayout(pose_outer); po.addWidget(poses)
            pose_buttons=W.QHBoxLayout(); po.addLayout(pose_buttons)
            for label,first,second,swap in [('1 → 2',0,1,False),('2 → 1',1,0,False),('Swap poses',0,1,True)]:
                b=W.QPushButton(label); b.clicked.connect(lambda _,a=first,b=second,c=swap:self.copy_poses(a,b,c)); pose_buttons.addWidget(b)
            extra=W.QHBoxLayout(); po.addLayout(extra)
            reverse=W.QPushButton('Reverse animation'); reverse.clicked.connect(self.reverse_current_pose); extra.addWidget(reverse)
            tools=W.QToolButton(); tools.setText('Pose tools'); tools.setPopupMode(W.QToolButton.ToolButtonPopupMode.InstantPopup); menu=W.QMenu(tools)
            for label,a,b,swap in [('Copy full pose 1 → 2',0,1,False),('Copy full pose 2 → 1',1,0,False),('Swap full poses',0,1,True)]:
                menu.addAction(label,lambda _,a=a,b=b,swap=swap:self.copy_poses(a,b,swap,full=True))
            for axis,label in [('x','horizontal'),('y','vertical')]:
                for side in (0,1,None):
                    menu.addAction(f'Mirror {"entire segment" if side is None else "pose "+str(side+1)} — {label}',lambda _,a=axis,side=side:self.mirror_current_pose(a,side))
            tools.setMenu(menu); extra.addWidget(tools)
            poses.installEventFilter(self); self.poses_widget=poses; self.pose_panel=pose_outer; self.add_panel('poses','Poses',pose_outer)
            self.colour=W.QWidget(); cf=W.QVBoxLayout(self.colour); self.colour_fields=[]; self.colour_sliders=[]; self.colour_previews=[]; self.colour_labels=[]
            for i in range(2):
                group=W.QGroupBox(f'Pose {i+1}'); self.colour_labels.append(group); form=W.QFormLayout(group); cf.addWidget(group)
                group.setStyleSheet('QGroupBox { font-weight: bold; color: '+('#bd8b24' if i==0 else '#159ab5')+'; }')
                values={}; sliders={}
                for label,k,shade in [('R','cl_r','#ff0000'),('G','cl_g','#00ff00'),('B','cl_b','#0000ff'),('A','cl_a','#ffffff')]:
                    f=W.QSpinBox(); f.setRange(0,255); f.setKeyboardTracking(False); f.setToolTip({'R':'Red','G':'Green','B':'Blue','A':'Opacity'}[label]+' (0–255)')
                    slider=W.QSlider(C.Qt.Orientation.Horizontal); slider.setRange(0,255); slider.setTracking(True); slider.setCursor(C.Qt.CursorShape.PointingHandCursor); slider.setToolTip(f.toolTip())
                    slider.setStyleSheet('QSlider::groove:horizontal { height: 14px; border: 1px solid #777; background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #000,stop:1 '+shade+'); } QSlider::handle:horizontal { background: transparent; border: 2px solid white; width: 8px; margin: -2px 0; }')
                    slider.sliderPressed.connect(lambda side=i,key=k:self.begin_colour_drag(side,key)); slider.sliderReleased.connect(self.end_colour_drag)
                    slider.valueChanged.connect(f.setValue); f.valueChanged.connect(slider.setValue)
                    f.valueChanged.connect(lambda _,side=i,key=k:self.edit_pose(side,key))
                    line=W.QWidget(); line_layout=W.QHBoxLayout(line); line_layout.setContentsMargins(0,0,0,0); line_layout.addWidget(slider,1); line_layout.addWidget(f)
                    form.addRow(label,line); values[k]=f; sliders[k]=slider
                self.colour_fields.append(values); self.colour_sliders.append(sliders)
                swatch=W.QPushButton('Select pose'); swatch.setToolTip('Activate this pose on the playfield'); swatch.clicked.connect(lambda _,side=i:self.activate_pose(side)); form.addRow(swatch); self.colour_previews.append(swatch)
                choose=W.QPushButton('Choose colour…'); choose.clicked.connect(lambda _,side=i:self.pick_colour(side)); form.addRow(choose)
                presets=W.QPushButton('Colour presets…'); presets.clicked.connect(lambda _,side=i:self.show_colour_presets(side)); form.addRow(presets); self.register_pose_controls(group,i)
            swap=W.QPushButton('Swap colours'); swap.clicked.connect(lambda:self.copy_poses(0,1,True,True)); cf.addWidget(swap); cf.addStretch()
            self.add_panel('colour','Colour / Opacity',self.colour)
            shape_panel=W.QWidget(); shape_layout=W.QVBoxLayout(shape_panel); shape_layout.setContentsMargins(3,3,3,3)
            shape_tools=W.QHBoxLayout(); shape_layout.addLayout(shape_tools)
            self.shape_scope=W.QComboBox(); self.shape_scope.addItems(['All shapes','Project shapes']); self.shape_scope.setCurrentIndex(1 if self.settings.value('shape_scope','All shapes')=='Project shapes' else 0); shape_tools.addWidget(self.shape_scope,1)
            reload_button=W.QToolButton(); reload_button.setText('Refresh'); reload_button.clicked.connect(self.load_shape_library); shape_tools.addWidget(reload_button)
            self.shape_library=W.QListWidget(); self.shape_library.setViewMode(W.QListView.ViewMode.IconMode); self.shape_library.setIconSize(C.QSize(56,56)); self.shape_library.setGridSize(C.QSize(100,86)); self.shape_library.setResizeMode(W.QListView.ResizeMode.Adjust); self.shape_library.setMovement(W.QListView.Movement.Static); self.shape_library.setWordWrap(True); self.shape_library.itemClicked.connect(self.choose_shape); self.shape_library.itemActivated.connect(self.choose_shape)
            self.shape_library.setToolTip('Click a thumbnail to assign it to the current unlocked segment.'); shape_layout.addWidget(self.shape_library,1)
            self.shape_hint=W.QLabel('Open a project and select an unlocked segment.'); self.shape_hint.setWordWrap(True); shape_layout.addWidget(self.shape_hint)
            self.shape_scope.currentTextChanged.connect(self.change_shape_scope)
            self.add_panel('shapes','Shape Library',shape_panel)
            self.groups = W.QPlainTextEdit(); self.groups.setReadOnly(True); self.add_panel('groups','Export Groups',self.groups)
            self.scene = W.QGraphicsScene(self); self.canvas = make_timeline_view(self.scene,W,C); self.canvas.setAlignment(C.Qt.AlignmentFlag.AlignCenter); self.canvas.setHorizontalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOn); self.canvas.setVerticalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOn); self.viewport_renderer=None; self.canvas.setRenderHint(G.QPainter.RenderHint.Antialiasing); self.canvas.setTransformationAnchor(W.QGraphicsView.ViewportAnchor.AnchorUnderMouse); self.fit_playfield=True; self.pose_drag=None; self.background_cache=None; self.canvas.setBackgroundBrush(G.QBrush(G.QColor('#171b22'))); self.canvas.viewport().installEventFilter(self); self.canvas.installEventFilter(self); self.canvas.viewport().setMouseTracking(True); self.pan_origin=None; self.zoom_ratio=max(.125,min(4.,self.settings.value("playfield_zoom",1.,type=float)))
            playfield=W.QWidget(); self.playfield_panel=playfield; pfl=W.QVBoxLayout(playfield); pfl.setContentsMargins(2,2,2,2); pfl.setSpacing(2)
            self.playfield_toolbar=W.QBoxLayout(W.QBoxLayout.Direction.TopToBottom); self.playfield_toolbar.setSpacing(2); pfl.addLayout(self.playfield_toolbar)
            self.display_tools=W.QWidget(); tools=W.QHBoxLayout(self.display_tools); tools.setContentsMargins(0,0,0,0); tools.setSpacing(3); self.playfield_toolbar.addWidget(self.display_tools)
            for text,fn in [('−',lambda:self.zoom_playfield(1/1.25)),('+',lambda:self.zoom_playfield(1.25)),('Fit',lambda:self.fit_canvas())]:
                b=W.QToolButton(); b.setText(text); b.clicked.connect(fn); tools.addWidget(b)
            self.canvas_mode=W.QComboBox(playfield); self.canvas_mode.addItems(['Preview / pan','Pose 1','Pose 2']); self.canvas_mode.hide(); self.canvas_mode.currentIndexChanged.connect(self.change_canvas_mode)
            self.show_overlay=W.QCheckBox('Shapes'); self.show_overlay.setChecked(self.settings.value('show_overlay',True,type=bool)); self.show_overlay.toggled.connect(self.draw_playfield); tools.addWidget(self.show_overlay)
            self.show_path=W.QCheckBox('Path'); self.show_path.setChecked(self.settings.value('show_path',True,type=bool)); self.show_path.toggled.connect(self.draw_playfield); tools.addWidget(self.show_path)
            self.pose_tools=W.QWidget(); mode_row=W.QHBoxLayout(self.pose_tools); mode_row.setContentsMargins(0,0,0,0); mode_row.setSpacing(3); self.playfield_toolbar.addWidget(self.pose_tools); self.pose_mode_buttons=[]; self.pose_mode_group=W.QButtonGroup(self); self.pose_mode_group.setExclusive(True)
            for index,label in enumerate(('Preview / pan','Pose 1','Pose 2')):
                button=W.QToolButton(); button.setText(label); button.setCheckable(True); button.setSizePolicy(W.QSizePolicy.Policy.Fixed,W.QSizePolicy.Policy.Fixed); button.setFixedHeight(23); button.setToolTip(label); self.pose_mode_group.addButton(button,index); self.pose_mode_buttons.append(button); mode_row.addWidget(button)
                button.clicked.connect(lambda _,i=index:self.select_canvas_mode(i))
            self.pose_mode_buttons[0].setChecked(True); self.pose_mode_buttons[0].setText('Preview'); self.canvas.setDragMode(W.QGraphicsView.DragMode.ScrollHandDrag)
            extra=tools
            bg=W.QToolButton(); bg.setText('BG…'); bg.setToolTip('Background image settings'); bg.clicked.connect(self.background_settings); extra.addWidget(bg)
            self.show_leds=W.QCheckBox('LEDs'); self.show_leds.setChecked(self.settings.value('show_leds',True,type=bool)); self.show_leds.toggled.connect(self.draw_playfield); extra.addWidget(self.show_leds)
            self.zoom_label=W.QLabel('Fit'); extra.addWidget(self.zoom_label); extra.addStretch(); mode_row.addStretch(); pfl.addWidget(self.canvas,1)
            self.canvas.setToolTip('Ctrl+wheel: zoom • middle/right drag: pan'); self.led_hover_text=''; playfield.installEventFilter(self)
            self.canvas.setDragMode(W.QGraphicsView.DragMode.ScrollHandDrag); self.add_panel('playfield','Playfield',playfield)
            self.time_scene = W.QGraphicsScene(self); self.timeline = make_timeline_view(self.time_scene, W, C)
            timeline_panel=W.QWidget(); tl=W.QVBoxLayout(timeline_panel); tl.setContentsMargins(2,2,2,2); tl.setSpacing(2)
            tbar=W.QHBoxLayout(); tbar.setSpacing(3); tl.addLayout(tbar)
            self.timeline_zoom=W.QComboBox(); self.timeline_zoom.addItems(['1×','2×','4×','8×','16×']); self.timeline_zoom.setCurrentText(self.settings.value('timeline_zoom','1×',type=str)); tbar.addWidget(W.QLabel('Zoom')); tbar.addWidget(self.timeline_zoom)
            self.ruler_units=W.QComboBox(); self.ruler_units.addItems(['Frames','Seconds','Both']); self.ruler_units.setCurrentText(self.settings.value('ruler_units','Both',type=str)); tbar.addWidget(self.ruler_units); tbar.addStretch()
            self.timeline_zoom.currentTextChanged.connect(self.timeline_zoom_changed); self.ruler_units.currentTextChanged.connect(self.draw_timeline)
            self.timeline_drag=None; self.timeline_scrubbing=False; self.timeline_scale=1.; self.timeline.viewport().installEventFilter(self); self.timeline.viewport().setMouseTracking(True); tl.addWidget(self.timeline,1)
            self.add_panel('timeline','Timeline',timeline_panel)
            self.timeline_resize_timer = C.QTimer(self); self.timeline_resize_timer.setSingleShot(True); self.timeline_resize_timer.timeout.connect(self.draw_timeline)
            self.timeline.installEventFilter(self)
            self.slider = W.QSlider(C.Qt.Orientation.Horizontal); self.slider.valueChanged.connect(self.seek); self.slider.sliderPressed.connect(lambda:self.preview_seek(self.slider.value())); self.slider.actionTriggered.connect(lambda _:self.begin_scrub())
            self.counter = W.QLabel('Frame 0')
            self.timer = C.QTimer(self); self.timer.setInterval(15); self.timer.setTimerType(C.Qt.TimerType.PreciseTimer); self.playhead=0.0; self.clock_at=0.0; self.play_speed=1.0; self.timer.timeout.connect(self.tick)
            controls = W.QWidget(); lay = W.QVBoxLayout(controls); bar=W.QHBoxLayout(); lay.addLayout(bar)
            SP=W.QStyle.StandardPixmap
            for icon,tip,callback in [(SP.SP_MediaSkipBackward,'First frame',lambda:self.jump(False)),(SP.SP_MediaSeekBackward,'Previous frame',lambda:self.step(-1)),(SP.SP_MediaPlay,'Play / pause',self.toggle_play),(SP.SP_MediaStop,'Stop',self.stop),(SP.SP_MediaSeekForward,'Next frame',lambda:self.step(1)),(SP.SP_MediaSkipForward,'Last frame',lambda:self.jump(True))]:
                button=W.QToolButton(); button.setIcon(self.style().standardIcon(icon)); button.setToolTip(tip); button.clicked.connect(callback); bar.addWidget(button)
                if icon==SP.SP_MediaPlay: self.play=button
            self.scope=W.QComboBox(); self.scope.addItems(['Full animation','Current segment','Selected segments']); self.scope.setCurrentText(self.settings.value('playback_scope','Full animation',type=str)); self.scope.currentTextChanged.connect(self.prepare_scope)
            self.speed=W.QComboBox(); self.speed.addItems(['0.25×','0.5×','0.75×','1×','1.5×','2×','3×','4×']); self.speed.setCurrentText(self.settings.value('playback_speed','1×',type=str)); self.play_speed=float(self.speed.currentText().rstrip('×')); self.speed.currentTextChanged.connect(self.change_speed)
            self.loop=W.QCheckBox('Loop'); self.loop.setChecked(self.settings.value('playback_loop',True,type=bool))
            form=W.QFormLayout(); form.addRow('Scope',self.scope); form.addRow('Speed',self.speed); form.addRow(self.loop); lay.addLayout(form)
            lay.addWidget(self.slider); lay.addWidget(self.counter); self.add_panel('playback','Playback',controls)
            playback_menu=self.menuBar().addMenu('Playback')
            for label,fn in [('Play animation',lambda:self.play_scope('Full animation')),('Play solo',lambda:self.play_scope('Current segment')),('Play selection',lambda:self.play_scope('Selected segments')),('Pause',self.pause),('First frame',lambda:self.jump(False)),('Previous frame',lambda:self.step(-1)),('Play / pause',self.toggle_play),('Stop',self.stop),('Next frame',lambda:self.step(1)),('Last frame',lambda:self.jump(True))]: playback_menu.addAction(label,fn)
            loop_action=playback_menu.addAction('Loop playback'); loop_action.setCheckable(True); loop_action.setChecked(self.loop.isChecked()); loop_action.toggled.connect(self.loop.setChecked); self.loop.toggled.connect(loop_action.setChecked)
            speeds=playback_menu.addMenu('Preview speed'); speed_group=G.QActionGroup(self); speed_group.setExclusive(True)
            for label in [self.speed.itemText(i) for i in range(self.speed.count())]:
                action=speeds.addAction(label); action.setCheckable(True); speed_group.addAction(action); action.setChecked(label==self.speed.currentText()); action.triggered.connect(lambda _,v=label:self.speed.setCurrentText(v)); self.speed.currentTextChanged.connect(lambda v,a=action,l=label:a.setChecked(v==l))
            self.edge_controller = install_frame_edge_docking(self, self.docks, W, C, G)
            self.reset_layout()
            geometry = self.settings.value('geometry'); state = self.settings.value('state')
            if geometry: self.restoreGeometry(geometry)
            if state and not self.restoreState(state,2): self.reset_layout()
            self.statusBar().showMessage('Experimental editor • Save animation to persist changes')
            self.segment_info(-1)
            if len(sys.argv)>1: self.load_project(Path(sys.argv[1]))
        def add_panel(self,key,title,widget):
            dock = W.QDockWidget(title,self); dock.setObjectName(key)
            configure_panel(dock, W, C)
            self.docks[key]=dock; self.view.addAction(dock.toggleViewAction())
            dock.setMouseTracking(True); dock.installEventFilter(self)
            dock.dockLocationChanged.connect(lambda _:C.QTimer.singleShot(0,self.setup_tab_cursors))
            dock.setWidget(make_dock_content(widget, W, C))
        def reset_layout(self):
            arrange_default_docks(self, self.docks, C)
            C.QTimer.singleShot(0,self.setup_tab_cursors)
        def setup_tab_cursors(self):
            for bar in self.findChildren(W.QTabBar):
                bar.setMouseTracking(True); bar.installEventFilter(self)
        def history_step(self,redo):
            if self.project is None: return
            state=self.history.step(self.project.segments,self.segments.currentRow(),redo)
            if state is None: return
            self.project.segments,index=state; self.refresh(index); self.update_preview()
        def checkpoint(self):
            self.history.record(self.project.segments,self.segments.currentRow())
        def new_project(self):
            if not self.confirm_changes(): return
            folder=W.QFileDialog.getExistingDirectory(self,'Select an empty project folder',str(ROOT/'projects'))
            if not folder: return
            folder=Path(folder)
            if any(folder.iterdir()): W.QMessageBox.warning(self,'New project','Choose an empty folder.'); return
            choice=self.choose_machine('New project')
            if choice is None: return
            try:
                create_workspace(folder); project,_=prepare_machine(Project(workspace=True),folder,*choice)
                atomic_project_save(project,folder/'project.json')
            except Exception as e: W.QMessageBox.critical(self,'New project failed',str(e)); return
            self.load_project(folder/'project.json',confirmed=True)
        def save_project(self):
            if self.project is None: return
            if self.active_path is None and not self.dirty():
                try: persist_active_animation(self.path,None,self.project.segments)
                except Exception as e: W.QMessageBox.critical(self,'Save failed',str(e)); return
            elif not self.save_animation(): return
            self.statusBar().showMessage('Project and animation saved')
        def activate_saved(self,target,segments,persist=True):
            if persist: persist_active_animation(self.path,target,segments)
            self.pause(); self.active_path=target; self.project.current_set=target.relative_to(self.path.parent).as_posix() if target else ''
            self.project.segments=segments; self.baseline=copy.deepcopy(segments); self.history.reset()
            self.list_animations(); self.refresh(); self.update_preview()
        def new_animation(self):
            if self.project is None: return
            name,ok=W.QInputDialog.getText(self,'New animation','Animation name:')
            if not ok: return
            try: new_animation_path(self.path.parent,name)
            except ValueError as e: W.QMessageBox.warning(self,'New animation',str(e)); return
            if not self.confirm_changes(): return
            try: self.activate_saved(create_named_animation(self.path.parent,name),[])
            except Exception as e: W.QMessageBox.critical(self,'New animation failed',str(e))
        def rename_animation(self):
            if self.active_path is None: return
            if self.path.name!='project.json': W.QMessageBox.warning(self,'Rename animation','Rename requires a standard project.json manifest.'); return
            name,ok=W.QInputDialog.getText(self,'Rename animation','Animation name:',text=self.active_path.stem)
            if not ok or not self.confirm_changes(): return
            try:
                if name.strip()==self.active_path.stem: return
                new_animation_path(self.path.parent,name)
                saved=load_component(self.active_path)
                persist_active_animation(self.path,self.active_path,saved)
                target=change_animation_file(self.path.parent,self.active_path.relative_to(self.path.parent),name)
                self.activate_saved(target,saved,persist=False)
            except Exception as e: W.QMessageBox.critical(self,'Rename failed',str(e))
        def duplicate_animation(self):
            if self.project is None: return
            if not self.confirm_changes(): return
            name,ok=W.QInputDialog.getText(self,'Duplicate animation','Animation name:',text=(self.active_path.stem if self.active_path else 'Animation')+' copy')
            if not ok: return
            try:
                segments=load_component(self.active_path) if self.active_path else copy.deepcopy(self.baseline)
                target,segments=save_native_animation(self.path.parent,None,segments,name); self.activate_saved(target,segments)
            except Exception as e: W.QMessageBox.critical(self,'Duplicate failed',str(e))
        def delete_animation(self):
            if self.active_path is None: return
            if self.path.name!='project.json': W.QMessageBox.warning(self,'Delete animation','Delete requires a standard project.json manifest.'); return
            if not self.confirm_changes(): return
            if W.QMessageBox.question(self,'Delete animation',f'Permanently delete {self.active_path.name}?')!=W.QMessageBox.StandardButton.Yes: return
            try:
                persist_active_animation(self.path,self.active_path,load_component(self.active_path))
                change_animation_file(self.path.parent,self.active_path.relative_to(self.path.parent))
                self.activate_saved(None,[],persist=False)
            except Exception as e: W.QMessageBox.critical(self,'Delete failed',str(e))
        def open_dialog(self):
            path,_=W.QFileDialog.getOpenFileName(self,'Open project',str(ROOT/'projects'),'Projects (*.json)')
            if path: self.load_project(Path(path))
        def dirty(self):
            return self.project is not None and self.project.segments!=self.baseline
        def confirm_changes(self):
            if not self.dirty(): return True
            B=W.QMessageBox.StandardButton
            answer=W.QMessageBox.question(self,'Unsaved animation','Save changes to the current animation?',B.Save|B.Discard|B.Cancel,B.Save)
            return self.save_animation() if answer==B.Save else answer==B.Discard
        def list_animations(self):
            if self.project is None: return
            rows=animation_rows(self.path.parent,self.active_path,self.project.segments,self.dirty(),self.animation_cache)
            self.details.setText(f'{self.path.parent.name}'+(' *' if self.dirty() else '')+f'\nMachine: {self.project.machine or "Custom monitor"}\n{len(self.renderer.lights)} LEDs · {sum(p is not None for p,*_ in rows)} saved animations · MPF')
            signature=(self.path,tuple(rows),self.active_path)
            if signature==self.navigator_signature: return
            self.navigator_signature=signature
            keys=[str(r[0]) if r[0] else None for r in rows]
            old_keys=[self.animations.topLevelItem(i).data(0,C.Qt.ItemDataRole.UserRole) for i in range(self.animations.topLevelItemCount())]
            if keys!=old_keys:
                self.animations.clear()
                for key in keys:
                    item=W.QTreeWidgetItem(); item.setData(0,C.Qt.ItemDataRole.UserRole,key); self.animations.addTopLevelItem(item)
            for i,(path,label,count,duration) in enumerate(rows):
                item=self.animations.topLevelItem(i)
                for col,text in enumerate((label,count,duration)): item.setText(col,text)
                if path==self.active_path or (path is None and self.active_path not in [r[0] for r in rows]): self.animations.setCurrentItem(item)
        def navigator_action(self,item,fn):
            if item is None: return
            if self.load_animation(item): fn()
        def navigator_context(self,pos):
            item=self.animations.itemAt(pos)
            if item is None: return
            menu=W.QMenu(self)
            if item.data(0,C.Qt.ItemDataRole.UserRole):
                for label,fn in [('Open',lambda:None),('Rename…',self.rename_animation),('Duplicate…',self.duplicate_animation),('Delete…',self.delete_animation)]:
                    menu.addAction(label,lambda checked=False,fn=fn:self.navigator_action(item,fn))
            menu.addAction('Save animation',lambda:self.navigator_action(item,lambda:self.save_animation()))
            menu.exec(self.animations.viewport().mapToGlobal(pos))
        def choose_machine(self,title):
            defaults=read_local_settings(); profiles=defaults.get('machine_profiles',{}); profiles=profiles if isinstance(profiles,dict) else {}
            profiles={k:v for k,v in profiles.items() if isinstance(v,dict) and v.get('monitor')}
            custom='Custom monitor (choose YAML…)'; keep='Keep current machine / monitor'
            options=([keep] if self.project and title=='Project settings' else [])+sorted(profiles,key=str.casefold)+[custom]
            choice,ok=W.QInputDialog.getItem(self,title,'Machine associated with this project:',options,0,False)
            if not ok or choice==keep: return None
            if choice==custom:
                path,_=W.QFileDialog.getOpenFileName(self,'Select machine monitor',str(ROOT),'Monitor (*.yaml *.yml)')
                return (Path(path).stem,path,{},defaults) if path else None
            return choice,profiles[choice]['monitor'],profiles[choice],defaults
        def project_settings(self):
            if self.project is None: return
            choice=self.choose_machine('Project settings')
            if choice is None: return
            if W.QMessageBox.question(self,'Change project machine','Retain animation segments but reset light states and output defaults?')!=W.QMessageBox.StandardButton.Yes: return
            try:
                q,renderer=prepare_machine(self.project,self.path.parent,*choice)
                disk=Project.load(self.path)
                for key in ('machine','monitor','group_monitor','groups','group_states','light_states','mode','blend','threshold','show_version','export_speed','last_frame','metadata','background'):
                    setattr(disk,key,copy.deepcopy(getattr(q,key)))
                atomic_project_save(disk,self.path)
            except Exception as e: W.QMessageBox.critical(self,'Machine change failed',str(e)); return
            self.pause(); self.project=q; self.renderer=renderer; self.background_cache=None; self.history.reset(); self.fit_playfield=True
            self.refresh(self.segments.currentRow()); self.update_preview()
        def library_browser(self):
            if self.project is None: return
            dialog=W.QDialog(self); dialog.setWindowTitle('Animation library'); dialog.resize(540,420); layout=W.QVBoxLayout(dialog)
            scope=W.QComboBox(); scope.addItems(['Project','Global','Other project']); kind=W.QComboBox(); kind.addItems(['animations','segments','shapes']); row=W.QHBoxLayout(); row.addWidget(scope); row.addWidget(kind); layout.addLayout(row)
            listing=W.QListWidget(); layout.addWidget(listing); other=[None]
            def refresh(*_):
                listing.clear(); base=self.path.parent if scope.currentText()=='Project' else ROOT
                if scope.currentText()=='Other project':
                    if other[0] is None:
                        chosen=W.QFileDialog.getExistingDirectory(dialog,'Select other project',str(ROOT/'projects')); other[0]=Path(chosen) if chosen else None
                    base=other[0]
                if base is None:return
                typ=kind.currentText(); extensions={'segments':('.scseg','.txt'),'shapes':('.png',)}
                files=animation_files(base) if typ=='animations' else sorted(p for p in (base/typ).glob('*') if p.is_file() and p.suffix.lower() in extensions[typ])
                for path in files:
                    item=W.QListWidgetItem(f'{path.parent.name}/{path.name}'); item.setData(C.Qt.ItemDataRole.UserRole,str(path)); listing.addItem(item)
            def open_item(replace=False):
                item=listing.currentItem()
                if item is None:return
                path=Path(item.data(C.Qt.ItemDataRole.UserRole))
                if kind.currentText()=='shapes':
                    try: copy_asset(path,self.path.parent/'shapes'); self.load_shape_library(); self.segment_info(self.segments.currentRow(),preserve=True)
                    except Exception as e: W.QMessageBox.critical(dialog,'Import failed',str(e))
                    return
                modes={'Append after animation ends':'append','Insert after selected segment':'after','Insert at playhead':'playhead','Overlay at time zero':'overlay','Replace current animation':'replace'}
                mode='replace' if replace and kind.currentText()=='animations' else None
                if mode is None:
                    label,ok=W.QInputDialog.getItem(dialog,'Import component','Placement:',list(modes),0,False)
                    if not ok:return
                    mode=modes[label]
                if self.import_library_component(path,mode): dialog.accept()
            scope.currentTextChanged.connect(refresh); kind.currentTextChanged.connect(refresh); listing.itemDoubleClicked.connect(lambda _:open_item(True))
            button=W.QPushButton('Open / import'); button.clicked.connect(lambda:open_item()); layout.addWidget(button)
            close=W.QPushButton('Close'); close.clicked.connect(dialog.reject); layout.addWidget(close); refresh(); dialog.exec()
        def import_library_component(self,path,mode):
            try:
                incoming=load_component(path)
                if not incoming and mode!='replace': raise ValueError('No segments in file')
                if mode=='replace' and not self.confirm_changes(): return False
                if mode=='replace' and path.parent in (self.path.parent/'animations',self.path.parent/'sets'):
                    self.activate_saved(path,incoming,persist=False)
                else:
                    incoming=collect_shapes(incoming,component_shape_dirs(path,ROOT,self.path.parent),self.path.parent/'shapes')
                    if mode=='replace':
                        target=None
                        if path.parent.name!='segments' and path.suffix.lower() in ('.scset','.txt'):
                            from workspace import animation_path
                            target=animation_path(self.path.parent,path.stem); write_animation(target,incoming)
                        self.activate_saved(target,incoming,persist=False)
                        if target is None: self.baseline=[]
                    else:
                        ids=[i.row() for i in self.segments.selectedIndexes()]; playhead=self.frame
                        if self.scope.currentText()=='Current segment': selected=[self.segments.currentRow()]
                        elif self.scope.currentText()=='Selected segments': selected=ids
                        else: selected=[]
                        if selected:
                            absolute=subset_segments(self.project.segments,selected,False)
                            playhead+=min((max(0,s.delaysteps-1) for s in absolute),default=0)
                        result,index=import_component_segments(self.project.segments,incoming,mode,ids,playhead)
                        self.checkpoint(); self.project.segments=result; self.refresh(index,range(index,index+len(incoming)))
                self.load_shape_library(); self.update_preview(); return True
            except Exception as e: W.QMessageBox.critical(self,'Import failed',str(e)); return False
        def load_project(self,path,confirmed=False):
            if not confirmed and not self.confirm_changes(): return
            try:
                project,renderer=open_preview(path)
                active=None
                if project.current_set:
                    active=managed_animation(path.resolve().parent,project.current_set)
                    project.segments=load_component(active)
            except Exception as e: W.QMessageBox.critical(self,'Cannot open project',str(e)); return
            self.pause(); self.pose_drag=None; self.background_cache=None; self.fit_playfield=True; self.path=path.resolve(); self.project=project; self.renderer=renderer; self.active_path=active; self.baseline=copy.deepcopy(project.segments); self.history.reset()
            self.details.setText(f'{self.path.parent.name}\n{project.machine or "Machine not named"}\n{len(renderer.lights)} LEDs')
            self.load_shape_library(); self.list_animations(); self.refresh(); self.update_preview()
        def load_animation(self,item):
            if item is None: return False
            raw=item.data(0,C.Qt.ItemDataRole.UserRole); target=Path(raw) if raw else None
            if target==self.active_path: return True
            if target is None: return False
            if not self.confirm_changes(): self.navigator_signature=None; self.list_animations(); return False
            try: segments=load_component(target)
            except Exception as e: W.QMessageBox.critical(self,'Cannot open animation',str(e)); self.navigator_signature=None; self.list_animations(); return False
            self.activate_saved(target,segments,persist=False); return True
        def save_animation(self,save_as=False):
            if self.project is None: return False
            name=None
            if save_as or self.active_path is None or self.active_path.suffix.lower()!='.scset':
                name,ok=W.QInputDialog.getText(self,'Save animation as','Animation name:')
                if not ok: return False
            try:
                relative=self.active_path.relative_to(self.path.parent) if self.active_path else None
                target,segments=save_native_animation(self.path.parent,relative,self.project.segments,name)
                persist_active_animation(self.path,target,segments)
                self.project.current_set=target.relative_to(self.path.parent).as_posix()
            except Exception as e: W.QMessageBox.critical(self,'Save failed',str(e)); return False
            self.active_path=target; self.project.segments=segments; self.baseline=copy.deepcopy(segments)
            self.list_animations(); self.segment_info(self.segments.currentRow(),preserve=True); self.update_preview(); self.statusBar().showMessage('Saved '+target.name); return True
        def refresh(self,index=0,selected=None):
            self.refreshing=True
            try:
                self.segments.clear()
                for s in self.project.segments: self.segments.addItem(segment_label(s))
                self.groups.setPlainText('\n'.join(self.project.groups))
                if self.segments.count():
                    self.segments.setCurrentRow(max(0,min(index,self.segments.count()-1)))
                    if selected is not None:
                        self.segments.clearSelection()
                        for i in selected:
                            if 0<=i<self.segments.count(): self.segments.item(i).setSelected(True)
                    self.segment_info(self.segments.currentRow())
                else: self.segment_info(-1)
            finally: self.refreshing=False
            self.prepare_scope()
        def current_segment(self):
            index=self.segments.currentRow()
            return self.project.segments[index] if self.project is not None and 0<=index<len(self.project.segments) else None
        def segment_info(self,index,preserve=False):
            s=self.current_segment(); self.updating=True
            try:
                self.props.setEnabled(s is not None); self.pose_panel.setEnabled(s is not None and not s.locked); self.colour.setEnabled(s is not None and not s.locked)
                for w in (self.name_field,self.shape_field,self.shape_thumb,self.easing_field,self.active_field,self.follow_field,self.start_field,self.end_field,*[f for pair in self.timing_fields.values() for f in pair]): w.setEnabled(s is not None and not s.locked)
                self.segment_position.setText(f'{index+1} / {self.segments.count()}' if s else 'No segment')
                self.prev_segment.setEnabled(s is not None and index>0); self.next_segment.setEnabled(s is not None and index+1<self.segments.count())
                self.name_field.setText(s.name if s else '')
                self.shape_field.clear()
                if s:
                    names=sorted({p.name for folder in (ROOT/'shapes',self.path.parent/'shapes') for p in folder.glob('*') if p.suffix.lower() in ('.png','.jpg','.jpeg','.bmp','.webp')}|{s.image_name})
                    self.shape_field.addItems(names); self.shape_field.setCurrentText(s.image_name)
                    self.sync_timing(s); self.easing_field.setCurrentText(s.easing)
                    self.active_field.setChecked(s.active); self.follow_field.setChecked(s.followprevious); self.start_field.setChecked(s.startOn); self.end_field.setChecked(s.EndOn); self.lock_field.setChecked(s.locked)
                self.refresh_shape_thumb(s)
                self.sync_shape_library(s)
                choices=pose_choices(s) if s else []; old_indices=tuple(w.currentIndex() for w in self.pose_selectors)
                for i,selector in enumerate(self.pose_selectors):
                    selector.blockSignals(True); selector.clear(); selector.addItems([name for name,_ in choices]); selector.setCurrentIndex(old_indices[i] if preserve and 0<=old_indices[i]<len(choices) else (0 if i==0 else len(choices)-1)); selector.blockSignals(False)
                self.update_poses()
            finally: self.updating=False
            if not self.refreshing and hasattr(self,'scope'):
                if self.scope.currentText()=='Current segment': self.prepare_scope()
                else: self.draw_playfield(); self.draw_timeline()
        def browse_segment(self,delta):
            target=self.segments.currentRow()+delta
            if self.current_segment() is not None and 0<=target<self.segments.count():
                self.segments.setCurrentRow(target,C.QItemSelectionModel.SelectionFlag.ClearAndSelect); self.segments.scrollToItem(self.segments.currentItem())
        def show_shape_library(self):
            dock=self.docks['shapes']; dock.show(); dock.raise_(); self.sync_shape_library(self.current_segment())
        def refresh_shape_thumb(self,s):
            icon=G.QIcon()
            if s and self.path:
                for folder in (self.path.parent/'shapes',ROOT/'shapes'):
                    path=folder/s.image_name
                    if path.is_file(): icon=self.shape_icon(path,48); break
            self.shape_thumb.setIcon(icon); self.shape_thumb.setText('…' if icon.isNull() else '')
        def sync_timing(self,s):
            for key,(frames,seconds) in self.timing_fields.items():
                count=max(1,s.duration//STEP_MS) if key=='duration' else s.delaysteps
                for widget,value in ((frames,count),(seconds,count*STEP_MS/1000)):
                    prior=widget.blockSignals(True); widget.setValue(value); widget.blockSignals(prior)
        def edit_timing(self,key,value,seconds):
            s=self.current_segment()
            if self.updating or s is None or s.locked: return
            new=timing_value(key,value,seconds)
            if getattr(s,key)!=new:
                self.checkpoint(); setattr(s,key,new); self.sync_timing(s); self.update_preview()
            else: self.sync_timing(s)
        def edit_properties(self,*_):
            s=self.current_segment()
            if self.updating or s is None or s.locked: return
            previous=copy.deepcopy(self.project.segments)
            s.name=self.name_field.text().strip() or s.name
            s.easing=self.easing_field.currentText(); s.active=self.active_field.isChecked(); s.followprevious=self.follow_field.isChecked(); s.startOn=self.start_field.isChecked(); s.EndOn=self.end_field.isChecked()
            self.refresh_shape_thumb(s); self.sync_shape_library(s)
            if previous!=self.project.segments: self.history.record(previous,self.segments.currentRow())
            self.segments.currentItem().setText(segment_label(s)); self.update_preview()
        def edit_lock(self,value):
            s=self.current_segment()
            if self.updating or s is None: return
            ids=self.selected_segments() or [self.segments.currentRow()]
            if all(self.project.segments[i].locked==value for i in ids): return
            self.checkpoint()
            for i in ids:
                self.project.segments[i].locked=value; self.segments.item(i).setText(segment_label(self.project.segments[i]))
            self.segment_info(self.segments.currentRow(),preserve=True); self.update_preview()
        def register_pose_controls(self,group,side):
            for widget in [group,*group.findChildren(W.QWidget)]:
                self.pose_activation_widgets[widget]=side
                widget.installEventFilter(self)
        def select_canvas_mode(self,index):
            if index>0: self.activate_pose(index-1)
            else: self.canvas_mode.setCurrentIndex(0)
        def activate_pose(self,side):
            if self.updating or self.current_segment() is None or self.pose_drag is not None: return
            if self.timer.isActive(): self.pause()
            self.last_edit_pose=side
            if self.canvas_mode.currentIndex()!=side+1: self.canvas_mode.setCurrentIndex(side+1)
            else: self.sync_pose_highlights()
        def sync_pose_highlights(self):
            if not hasattr(self,'pose_mode_buttons'): return
            mode=self.canvas_mode.currentIndex(); segment=self.current_segment(); playing=hasattr(self,'timer') and self.timer.isActive()
            for i,button in enumerate(self.pose_mode_buttons):
                button.setChecked(i==mode); button.setEnabled(i==0 or segment is not None)
                if i:
                    label=f'Pose {i}: {self.pose_selectors[i-1].currentText() or "—"}'
                    button.setText(f'Pose {i}'); button.setToolTip(label)
                    shade=('#e5b34e','#65c9df')[i-1]
                    button.setStyleSheet(f'QToolButton {{ padding: 1px 5px; font-weight: bold; }} QToolButton:checked {{ background: {shade}; color: #202020; }}')
            for i,(pose_box,colour_box) in enumerate(zip(self.pose_boxes,self.colour_labels)):
                active=mode==i+1 and segment is not None and not playing
                shade=('#bd8b24','#159ab5')[i]; edge=shade if active else '#aeb7c0'
                for group in (pose_box,colour_box):
                    style=f'QGroupBox {{ color: {shade}; font-weight: bold; border: 2px solid {edge}; margin-top: 12px; padding-top: 5px; }} QGroupBox::title {{ subcontrol-origin: margin; left: 7px; padding: 0 3px; }}'
                    if group.styleSheet()!=style: group.setStyleSheet(style)
        def edit_pose(self,side,key):
            s=self.current_segment()
            if self.updating or s is None or s.locked: return
            field=self.colour_fields[side][key] if key.startswith('cl_') else self.pose_values[side][key]
            if not key.startswith('cl_') and not field.isModified(): return
            previous=copy.deepcopy(self.project.segments)
            try: edit_linked_scale(s,self.pose_selectors[side].currentIndex(),key,field.value() if key.startswith('cl_') else field.text(),self.scale_links[side].isChecked())
            except ValueError as e: self.statusBar().showMessage(str(e)); self.update_poses(); return
            if field.hasFocus(): self.activate_pose(side)
            if previous!=self.project.segments and self.colour_drag is None: self.history.record(previous,self.segments.currentRow())
            self.update_poses(); self.update_preview()
        def begin_colour_drag(self,side,key):
            s=self.current_segment()
            if s is not None and not s.locked and not self.updating:
                self.colour_drag=(copy.deepcopy(self.project.segments),self.segments.currentRow())
                self.pause()
        def end_colour_drag(self):
            if self.colour_drag is None: return
            before,row=self.colour_drag; self.colour_drag=None
            if before!=self.project.segments: self.history.record(before,row)
            self.update_preview()
        def update_preview(self):
            self.pause(); self.preview=scoped_project(self.project,self.scope.currentText(),self.segments.currentRow(),[i.row() for i in self.segments.selectedIndexes()]); self.slider.setRange(0,frame_count(self.preview)); self.seek(self.slider.value())
            self.undo_action.setEnabled(bool(self.history.past)); self.redo_action.setEnabled(bool(self.history.future))
            self.list_animations(); self.setWindowTitle('ShowCreator 4 • Qt editor preview 0.34.19'+(' *' if self.dirty() else ''))
        def selected_segments(self):
            if self.project is None: return []
            return sorted(i.row() for i in self.segments.selectedIndexes())
        def unlocked(self,ids):
            if not ids: return False
            if any(self.project.segments[i].locked for i in ids):
                self.statusBar().showMessage('Unlock selected segments before editing'); return False
            return True
        def segment_context(self,point):
            item=self.segments.itemAt(point)
            if item is not None and not item.isSelected(): self.segments.setCurrentItem(item)
            menu=W.QMenu(self)
            for label,fn,key in self.segment_commands: menu.addAction(label,fn)
            menu.exec(self.segments.viewport().mapToGlobal(point))
        def finish_segments(self,ids):
            ids=list(ids); self.refresh(ids[0] if ids else 0,ids); self.update_preview()
        def add_segment(self):
            if self.project is None: return
            names={s.name for s in self.project.segments}; number=1
            while f'Segment {number}' in names: number+=1
            try: seg=collect_shapes([Segment(name=f'Segment {number}')],[self.path.parent/'shapes',ROOT/'shapes'],self.path.parent/'shapes')[0]
            except Exception as e: W.QMessageBox.critical(self,'Add failed',str(e)); return
            self.checkpoint(); self.project.segments.append(seg); self.finish_segments([len(self.project.segments)-1]); self.load_shape_library()
        def rename_segment(self):
            ids=self.selected_segments()
            if len(ids)!=1 or not self.unlocked(ids): return
            seg=self.project.segments[ids[0]]
            name,ok=W.QInputDialog.getText(self,'Rename segment','Name:',text=seg.name)
            if ok and name.strip() and name.strip()!=seg.name:
                self.checkpoint(); seg.name=name.strip(); self.finish_segments(ids)
        def duplicate_segment(self):
            ids=self.selected_segments()
            if not ids: return
            copies=[copy.deepcopy(self.project.segments[i]) for i in ids]
            self.insert_copies(copies,ids[-1]+1)
        def insert_copies(self,copies,at):
            for seg in copies: seg.name+=' copy'; seg.locked=False
            self.checkpoint(); self.project.segments[at:at]=copies; self.finish_segments(range(at,at+len(copies)))
        def delete_segment(self):
            ids=self.selected_segments()
            if not self.unlocked(ids): return
            if W.QMessageBox.question(self,'Delete segments',f'Delete {len(ids)} selected segment(s)?')!=W.QMessageBox.StandardButton.Yes: return
            self.remove_segments(ids)
        def remove_segments(self,ids):
            self.checkpoint()
            for i in reversed(ids): del self.project.segments[i]
            self.finish_segments([min(ids[0],len(self.project.segments)-1)] if self.project.segments else [])
        def move_segments(self,delta):
            if self.project is None: return
            result=move_selection(self.project.segments,self.selected_segments(),delta)
            if result is None: return
            self.checkpoint(); self.project.segments,ids=result; self.finish_segments(ids)
        def set_segments(self,key,value):
            ids=self.selected_segments()
            if not ids or (key!='locked' and not self.unlocked(ids)): return
            if all(getattr(self.project.segments[i],key)==value for i in ids): return
            self.checkpoint()
            for i in ids: setattr(self.project.segments[i],key,value)
            self.finish_segments(ids)
        def copy_segments(self):
            ids=self.selected_segments()
            if ids: self.segment_clipboard=subset_segments(self.project.segments,ids); self.clipboard_shapes=self.path.parent/'shapes'; self.statusBar().showMessage(f'{len(ids)} segment(s) copied')
        def cut_segments(self):
            ids=self.selected_segments()
            if self.unlocked(ids): self.copy_segments(); self.remove_segments(ids)
        def paste_segments(self):
            if self.project is None or not self.segment_clipboard: return
            try: copies=collect_shapes(copy.deepcopy(self.segment_clipboard),[self.clipboard_shapes,ROOT/'shapes'],self.path.parent/'shapes')
            except Exception as e: W.QMessageBox.critical(self,'Paste failed',str(e)); return
            self.insert_copies(copies,max(self.selected_segments(),default=-1)+1)
        def play_segments(self):
            if not self.selected_segments(): return
            self.play_scope('Selected segments')
        def start_selected_playback(self):
            self.toggle_play()
        def replace_segment(self):
            ids=self.selected_segments()
            if len(ids)!=1 or not self.unlocked(ids): return
            path,_=W.QFileDialog.getOpenFileName(self,'Replace segment',str(self.path.parent/'segments'),'Components (*.scseg *.scset *.txt)')
            if not path: return
            try:
                incoming=load_component(path)
                if len(incoming)!=1: raise ValueError('Select a file with exactly one segment')
                incoming=collect_shapes(incoming,component_shape_dirs(path,ROOT,self.path.parent),self.path.parent/'shapes')
            except Exception as e: W.QMessageBox.critical(self,'Replace failed',str(e)); return
            self.checkpoint(); self.project.segments[ids[0]]=incoming[0]; self.finish_segments(ids); self.load_shape_library()
        def export_segments(self,kind,global_library=False):
            ids=self.selected_segments()
            if not ids or (kind=='segment' and len(ids)!=1): return
            rebase=True
            if ids:
                answer=W.QMessageBox.question(self,'Selection timing','Rebase earliest selected segment to time zero?',W.QMessageBox.StandardButton.Yes|W.QMessageBox.StandardButton.No|W.QMessageBox.StandardButton.Cancel)
                if answer==W.QMessageBox.StandardButton.Cancel: return
                rebase=answer==W.QMessageBox.StandardButton.Yes
            ext='.scseg' if kind=='segment' else '.scset'; folder='segments' if kind=='segment' else 'animations'
            base=ROOT if global_library else self.path.parent
            path,_=W.QFileDialog.getSaveFileName(self,'Save selection',str(base/folder/('selection'+ext)),f'Component (*{ext})')
            if not path: return
            path=Path(path)
            if path.suffix.lower()!=ext: path=path.with_suffix(ext)
            if self.active_path is not None and path.resolve()==self.active_path.resolve():
                W.QMessageBox.warning(self,'Save selection','Choose a different file from the active animation.'); return
            try:
                base=path.parent.parent if path.parent.name==folder else path.parent
                parts=collect_shapes(subset_segments(self.project.segments,ids,rebase),[self.path.parent/'shapes',ROOT/'shapes'],base/'shapes')
                save_component(path,parts,kind); self.list_animations(); self.statusBar().showMessage('Saved '+path.name)
            except Exception as e: W.QMessageBox.critical(self,'Save selection failed',str(e))
        def step_pose(self,side,delta):
            selector=self.pose_selectors[side]
            if selector.count(): selector.setCurrentIndex(max(0,min(selector.count()-1,selector.currentIndex()+delta)))
        def reverse_current_pose(self):
            s=self.current_segment()
            if s is None or s.locked: return
            before=copy.deepcopy(self.project.segments); reverse_segment_poses(s)
            if before!=self.project.segments: self.history.record(before,self.segments.currentRow())
            self.segment_info(self.segments.currentRow()); self.update_preview()
        def mirror_current_pose(self,axis,side):
            s=self.current_segment()
            if s is None or s.locked: return
            before=copy.deepcopy(self.project.segments)
            mirror_pose_fields(s,axis,None if side is None else self.pose_selectors[side].currentIndex())
            if before!=self.project.segments: self.history.record(before,self.segments.currentRow())
            self.update_poses(); self.update_preview()
        def pose_changed(self,side):
            a,b=self.pose_selectors; first=self.pose_selectors[side]; other=self.pose_selectors[1-side]
            if first.currentIndex()==other.currentIndex() and first.count()>1:
                previous=getattr(self,'pose_indices',(0,first.count()-1))[side]
                other.blockSignals(True); other.setCurrentIndex(previous); other.blockSignals(False)
            self.activate_pose(side); self.update_poses(); self.draw_playfield(); self.draw_timeline()
        def update_poses(self):
            s=self.current_segment(); old=self.updating; self.updating=True
            try:
                choices=pose_choices(s) if s else []; self.pose_indices=tuple(w.currentIndex() for w in self.pose_selectors)
                for i,index in enumerate(self.pose_indices):
                    pose=choices[index][1] if 0<=index<len(choices) else None
                    for key,field in self.pose_values[i].items(): field.setText(format(pose[key],'.12g') if pose else '')
                    for key,field in self.colour_fields[i].items(): field.setValue(round(pose[key]) if pose else 0)
                    rgb=tuple(round(pose[k]) for k in ('cl_r','cl_g','cl_b')) if pose else (0,0,0)
                    self.colour_labels[i].setTitle(f'Pose {i+1}: '+(choices[index][0] if pose else '—')); self.pose_boxes[i].setTitle(self.colour_labels[i].title())
                    self.colour_previews[i].setText(('#%02X%02X%02X'%rgb)+f' · A {round(pose["cl_a"])}' if pose else 'Select pose')
                    fg='#111' if sum(rgb)>420 else '#fff'
                    self.colour_previews[i].setStyleSheet(f'background: rgb{rgb}; color: {fg};')
            finally: self.updating=old
            self.sync_pose_highlights()
        def copy_poses(self,first,second,swap=False,colour=False,full=False):
            s=self.current_segment()
            if s is None or s.locked: return
            previous=copy.deepcopy(self.project.segments)
            try: copy_pose_fields(s,self.pose_selectors[first].currentIndex(),self.pose_selectors[second].currentIndex(),swap,colour,full)
            except ValueError as e: self.statusBar().showMessage(str(e)); return
            if previous!=self.project.segments: self.history.record(previous,self.segments.currentRow())
            self.update_poses(); self.update_preview()
        def pick_colour(self,side):
            s=self.current_segment()
            if s is None or s.locked: return
            index=self.pose_selectors[side].currentIndex(); choices=pose_choices(s)
            if not 0<=index<len(choices): return
            self.activate_pose(side)
            pose=choices[index][1]; keys=('cl_r','cl_g','cl_b','cl_a')
            colour=W.QColorDialog.getColor(G.QColor(*(round(pose[k]) for k in keys)),self,'Choose pose colour',W.QColorDialog.ColorDialogOption.ShowAlphaChannel)
            if not colour.isValid(): return
            previous=copy.deepcopy(self.project.segments)
            apply_pose_rgba(s,index,colour.getRgb())
            if previous!=self.project.segments: self.history.record(previous,self.segments.currentRow())
            self.update_poses(); self.update_preview()
        def show_colour_presets(self,side):
            segment=self.current_segment(); index=self.pose_selectors[side].currentIndex()
            if segment is None or segment.locked or not 0<=index<len(pose_choices(segment)): return
            self.activate_pose(side)
            dialog=W.QDialog(self); dialog.setWindowTitle('Colour presets'); layout=W.QVBoxLayout(dialog)
            tree=W.QTreeWidget(); tree.setColumnCount(2); tree.setHeaderLabels(['Preset','RGBA']); layout.addWidget(tree)
            def refresh():
                tree.clear()
                for custom,items in ((False,BUILTIN_COLOURS),(True,self.colour_presets_data)):
                    for name,rgba in items.items():
                        item=W.QTreeWidgetItem([name+(' (custom)' if custom else ''),' '.join(map(str,rgba))]); item.setData(0,C.Qt.ItemDataRole.UserRole,(custom,name)); item.setBackground(0,G.QBrush(G.QColor(*rgba[:3]))); item.setForeground(0,G.QBrush(G.QColor('#111' if sum(rgba[:3])>420 else '#fff'))); tree.addTopLevelItem(item)
            def selected():
                item=tree.currentItem(); return item.data(0,C.Qt.ItemDataRole.UserRole) if item else None
            def persist():
                self.settings.setValue('colour_presets',json.dumps(self.colour_presets_data)); self.settings.sync(); refresh()
            def apply():
                item=selected()
                if not item or segment is not self.current_segment() or segment.locked: return
                custom,name=item; rgba=(self.colour_presets_data if custom else BUILTIN_COLOURS)[name]
                before=copy.deepcopy(self.project.segments); apply_pose_rgba(segment,index,rgba)
                if before!=self.project.segments: self.history.record(before,self.segments.currentRow())
                self.update_poses(); self.update_preview(); dialog.accept()
            def save():
                name,ok=W.QInputDialog.getText(dialog,'Save colour preset','Preset name:'); name=name.strip()
                if not ok or not name: return
                if name in self.colour_presets_data and W.QMessageBox.question(dialog,'Replace preset',f'Replace {name}?')!=W.QMessageBox.StandardButton.Yes: return
                self.colour_presets_data[name]=[round(pose_choices(segment)[index][1][k]) for k in COLOUR_KEYS]; persist()
            def delete():
                item=selected()
                if item and item[0] and W.QMessageBox.question(dialog,'Delete preset',f'Delete {item[1]}?')==W.QMessageBox.StandardButton.Yes:
                    del self.colour_presets_data[item[1]]; persist()
            bar=W.QHBoxLayout(); layout.addLayout(bar)
            for title,fn in [('Apply',apply),('Save current RGBA…',save),('Delete custom',delete),('Close',dialog.reject)]:
                button=W.QPushButton(title); button.clicked.connect(fn); bar.addWidget(button)
            tree.itemDoubleClicked.connect(lambda *_:apply()); refresh(); dialog.exec()
        def change_shape_scope(self,value):
            self.settings.setValue('shape_scope',value); self.load_shape_library()
        def shape_icon(self,path,size=56):
            pix=G.QPixmap(str(path))
            if pix.isNull(): return G.QIcon()
            pix=pix.scaled(size,size,C.Qt.AspectRatioMode.KeepAspectRatio,C.Qt.TransformationMode.SmoothTransformation)
            bg=G.QPixmap(size,size); bg.fill(G.QColor('#303030')); painter=G.QPainter(bg)
            painter.drawPixmap((size-pix.width())//2,(size-pix.height())//2,pix); painter.end()
            return G.QIcon(bg)
        def load_shape_library(self,*_):
            self.shape_library.clear()
            folder=self.path.parent if self.path else None
            for name,path in shape_library_paths(ROOT,folder,self.shape_scope.currentIndex()==1):
                icon=self.shape_icon(path)
                if icon.isNull(): continue
                item=W.QListWidgetItem(icon,name); item.setData(C.Qt.ItemDataRole.UserRole,str(path)); item.setToolTip(str(path)); self.shape_library.addItem(item)
            self.sync_shape_library(self.current_segment())
        def sync_shape_library(self,s):
            if not hasattr(self,'shape_library'): return
            self.shape_hint.setText('Click a shape to assign it to '+s.name if s and not s.locked else 'Select an unlocked segment to assign a shape.')
            blocked=self.shape_library.blockSignals(True)
            try:
                self.shape_library.clearSelection()
                for i in range(self.shape_library.count()):
                    item=self.shape_library.item(i)
                    if s and item.text()==s.image_name:
                        self.shape_library.setCurrentItem(item); break
            finally: self.shape_library.blockSignals(blocked)
        def choose_shape_name(self,name):
            if self.updating or not name or self.path is None: return
            paths=dict(shape_library_paths(ROOT,self.path.parent))
            if name in paths: self.apply_shape_path(paths[name])
        def choose_shape(self,item):
            if item is not None:
                self.apply_shape_path(Path(item.data(C.Qt.ItemDataRole.UserRole)))
        def apply_shape_path(self,path):
            s=self.current_segment()
            if self.updating or s is None or s.locked or self.path is None:
                self.sync_shape_library(s); return
            if s.image_name==path.name: return
            before=copy.deepcopy(self.project.segments)
            try: name=assign_shape(s,path,self.path.parent)
            except Exception as e:
                W.QMessageBox.warning(self,'Shape error',str(e)); self.segment_info(self.segments.currentRow(),preserve=True); return
            if before!=self.project.segments: self.history.record(before,self.segments.currentRow())
            if self.renderer: self.renderer.cache.pop(name,None)
            self.load_shape_library(); self.segment_info(self.segments.currentRow(),preserve=True); self.update_preview()
        def zoom_playfield(self,factor):
            if self.renderer is None: return
            new=max(.125,min(4.,self.zoom_ratio*factor)); ratio=new/self.zoom_ratio
            self.zoom_ratio=new; self.fit_playfield=False; self.canvas.scale(ratio,ratio); self.zoom_label.setText(f'Fit {new*100:.0f}%'); self.draw_playfield()
        def fit_canvas(self,redraw=True):
            self.fit_playfield=True
            if redraw: self.zoom_ratio=1.
            if self.renderer is not None:
                if redraw: self.scene.setSceneRect(*workspace_bounds(self.renderer,self.project.segments))
                self.canvas.fitInView(C.QRectF(*PLAYFIELD_RECT),C.Qt.AspectRatioMode.KeepAspectRatio)
                self.canvas.scale(self.zoom_ratio,self.zoom_ratio); self.canvas.centerOn(C.QRectF(*PLAYFIELD_RECT).center()); self.zoom_label.setText(f'Fit {self.zoom_ratio*100:.0f}%')
                if redraw: self.draw_playfield()
        def background_settings(self):
            if self.project is None: return
            self.pause(); data=self.project.background; dialog=W.QDialog(self); dialog.setWindowTitle('Playfield background'); form=W.QFormLayout(dialog)
            source=W.QLineEdit(str(self.path.parent/data['path']) if data.get('path') else ''); source.setReadOnly(True)
            row=W.QHBoxLayout(); row.addWidget(source,1)
            def browse():
                path,_=W.QFileDialog.getOpenFileName(dialog,'Playfield image',str(self.path.parent),'Images (*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff)')
                if path: source.setText(path)
            button=W.QPushButton('Browse…'); button.clicked.connect(browse); row.addWidget(button)
            button=W.QPushButton('Remove'); button.clicked.connect(source.clear); row.addWidget(button); form.addRow('Image',row)
            form.addRow(W.QLabel('Use a cropped top-down image; it fills the monitor rectangle.'))
            show=W.QCheckBox('Show background'); show.setChecked(data.get('show',True)); form.addRow(show)
            fields=[]
            for key,default in [('brightness',65),('opacity',100)]:
                box=W.QSpinBox(); box.setRange(0,100); box.setSuffix('%'); box.setValue(int(data.get(key,default))); form.addRow(key.title(),box); fields.append(box)
            buttons=W.QDialogButtonBox(W.QDialogButtonBox.StandardButton.Ok|W.QDialogButtonBox.StandardButton.Cancel); buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject); form.addRow(buttons)
            if not dialog.exec(): return
            try: result=save_background(self.path,source.text(),show.isChecked(),fields[0].value(),fields[1].value())
            except Exception as exc: W.QMessageBox.warning(self,'Background error',str(exc)); return
            self.project.background=result; self.background_cache=None; self.draw_playfield()
        def canvas_shortcut(self,**kwargs):
            active=self.active_canvas_pose()
            if not active or active[1].locked: return False
            _,segment,index,_=active; before=copy.deepcopy(self.project.segments)
            shortcut_pose(segment,index,**kwargs)
            if before!=self.project.segments: self.history.record(before,self.segments.currentRow())
            self.update_poses(); self.update_preview(); return True
        def change_canvas_mode(self,*_):
            self.sync_pose_highlights()
            self.canvas.setDragMode(W.QGraphicsView.DragMode.ScrollHandDrag if self.canvas_mode.currentIndex()==0 else W.QGraphicsView.DragMode.NoDrag)
            self.draw_playfield()
        def selection_changed(self):
            if not self.refreshing and hasattr(self,'scope'):
                if self.scope.currentText()=='Selected segments': self.prepare_scope()
                else: self.draw_timeline()
        def prepare_scope(self,*_):
            if self.project is None: return
            self.pause()
            self.preview=scoped_project(self.project,self.scope.currentText(),self.segments.currentRow(),[i.row() for i in self.segments.selectedIndexes()])
            self.slider.setRange(0,frame_count(self.preview)); self.slider.setValue(0); self.seek(0)
        def seek(self,value):
            self.frame=value; maximum=self.slider.maximum(); self.counter.setText(f'Frame {value} / {maximum} • {value*STEP_MS/1000:.3f} / {maximum*STEP_MS/1000:.3f} s'); self.draw_playfield(); self.draw_timeline()
        def begin_scrub(self):
            self.pause(); self.canvas_mode.setCurrentIndex(0)
        def preview_seek(self,value):
            self.pause(); self.canvas_mode.setCurrentIndex(0); old=self.slider.value(); self.slider.setValue(value)
            if self.slider.value()==old: self.seek(old)
        def pause(self):
            was_playing=self.timer.isActive(); self.timer.stop(); self.play.setIcon(self.style().standardIcon(W.QStyle.StandardPixmap.SP_MediaPlay))
            if was_playing and self.renderer is not None: self.sync_pose_highlights(); self.draw_playfield()
        def stop(self):
            self.pause(); self.slider.setValue(0)
            if self.current_segment() is not None: self.activate_pose(self.last_edit_pose)
            self.seek(0)
        def step(self,direction): self.preview_seek(self.frame+direction)
        def jump(self,last): self.preview_seek(self.slider.maximum() if last else 0)
        def advance_clock(self):
            now=time.monotonic(); self.playhead+=max(0,now-self.clock_at)*1000/STEP_MS*self.play_speed; self.clock_at=now
        def change_speed(self,*_):
            if self.timer.isActive(): self.advance_clock()
            self.play_speed=float(self.speed.currentText().rstrip('×'))
        def play_scope(self,scope):
            self.scope.setCurrentText(scope); self.prepare_scope(); self.toggle_play()
        def toggle_play(self):
            if self.timer.isActive(): self.pause(); return
            if self.preview is None or not frame_count(self.preview): return
            self.canvas_mode.setCurrentIndex(0)
            if self.frame>=self.slider.maximum(): self.slider.setValue(0)
            self.playhead=float(self.frame); self.clock_at=time.monotonic()
            self.timer.start(15); self.sync_pose_highlights(); self.play.setIcon(self.style().standardIcon(W.QStyle.StandardPixmap.SP_MediaPause)); self.draw_playfield()
        def tick(self):
            self.advance_clock()
            count=frame_count(self.preview)
            frame,self.playhead,running,held=playback_tick(self.playhead,self.frame,count,self.preview.last_frame!='None',self.loop.isChecked())
            if frame!=self.frame: self.slider.setValue(frame)
            if held:
                self.clock_at=time.monotonic(); self.timer.setInterval(max(15,math.ceil(STEP_MS/self.play_speed)))
            elif self.timer.interval()!=15: self.timer.setInterval(15)
            if not running: self.pause()
        def playfield_background(self):
            from PIL import Image, ImageOps, ImageEnhance
            data=self.project.background; path=data.get('path')
            if not path or not data.get('show',True): return None
            path=self.path.parent/path; brightness=max(0,min(100,float(data.get('brightness',65))))/100; opacity=max(0,min(100,float(data.get('opacity',100))))/100
            key=(str(path),brightness,opacity)
            if self.background_cache is None or self.background_cache[0]!=key:
                try:
                    with Image.open(path) as im: photo=ImageOps.exif_transpose(im).convert('RGB'); photo.thumbnail((1024,2048))
                    photo=ImageEnhance.Brightness(photo).enhance(brightness)
                    photo=Image.blend(Image.new('RGB',photo.size,'#080b10'),photo,opacity)
                    self.background_cache=(key,photo)
                except (OSError,ValueError): self.background_cache=(key,None); self.statusBar().showMessage('Background unavailable: '+path.name)
            return self.background_cache[1]
        def canvas_geometry(self,segment,pose):
            h,w=self.renderer.shape(segment.image_name).shape[:2]
            return pose_geometry(pose,w,h,28/max(.02,self.canvas.transform().m11()))
        def active_canvas_pose(self):
            side=self.canvas_mode.currentIndex()-1; segment=self.current_segment()
            if side<0 or segment is None or self.timer.isActive(): return None
            index=self.pose_selectors[side].currentIndex(); choices=pose_choices(segment)
            return (side,segment,index,choices[index][1]) if 0<=index<len(choices) else None
        def draw_playfield(self,*_):
            self.scene.clear()
            if self.renderer is None: return
            if self.viewport_renderer is not self.renderer:
                self.viewport_renderer=self.renderer
                self.scene.setSceneRect(*workspace_bounds(self.renderer,self.project.segments))
                self.fit_canvas(False)
            q=self.preview or self.project; active=self.active_canvas_pose()
            poses=[(active[1],active[3])] if active else self.renderer.poses(q,self.frame)
            try:
                rgb=self.renderer.render(q,poses)
                bounds=overlay_bounds(self.renderer,poses)
                # Limit raster cost during interactive editing/playback. LED colours
                # always use the exact renderer, independently of overlay resolution.
                quality=(144,288) if self.timer.isActive() else (256,512) if self.pose_drag is not None else (512,1024)
                image=render_overlay(self.renderer,q,poses if self.show_overlay.isChecked() else [],bounds,self.playfield_background(),quality)
                raw=image.tobytes(); iw,ih=image.size
                pix=G.QPixmap.fromImage(G.QImage(raw,iw,ih,iw*3,G.QImage.Format.Format_RGB888).copy())
                item=self.scene.addPixmap(pix); item.setPos(bounds[0],bounds[1]); item.setTransform(G.QTransform.fromScale((bounds[2]-bounds[0])/iw,(bounds[3]-bounds[1])/ih)); item.setTransformationMode(C.Qt.TransformationMode.SmoothTransformation)
            except Exception as e:
                self.timer.stop(); self.play.setIcon(self.style().standardIcon(W.QStyle.StandardPixmap.SP_MediaPlay)); self.statusBar().showMessage(str(e)); return
            released=not active and self.frame>=schedule(q.segments)[1] and q.last_frame=='Transparent'
            if self.show_leds.isChecked():
                for name,points,colour,tip in playfield_lights(self.renderer,q,rgb,released):
                    pen=G.QPen(G.QColor('#b2b9c4')); pen.setCosmetic(True)
                    if colour is None: pen.setStyle(C.Qt.PenStyle.DashLine)
                    brush=G.QBrush(G.QColor(*colour)) if colour is not None else G.QBrush(C.Qt.BrushStyle.NoBrush)
                    item=self.scene.addPolygon(G.QPolygonF([C.QPointF(x,y) for x,y in points]),pen,brush); item.setToolTip(tip)

            segment=self.current_segment()
            if segment is not None and not self.timer.isActive() and (active or self.show_path.isChecked()):
                choices=pose_choices(segment); path=[p for _,p in choices]
                if self.show_path.isChecked():
                    path_pen=G.QPen(G.QColor('#bbc5d2'),1,C.Qt.PenStyle.DashLine); path_pen.setCosmetic(True)
                    for first,second in zip(path,path[1:]): self.scene.addLine(float(first['x']),float(first['y']),float(second['x']),float(second['y']),path_pen)
                for side,selector in enumerate(self.pose_selectors):
                    index=selector.currentIndex()
                    if (active and side==active[0]) or not 0<=index<len(path): continue
                    centre,_,_,ghost=self.canvas_geometry(segment,path[index]); ghost_pen=G.QPen(G.QColor('#e0a040' if side==0 else '#36b8d4'),1,C.Qt.PenStyle.DashLine); ghost_pen.setCosmetic(True)
                    points=[ghost[k] for k in ((-1,-1),(1,-1),(1,1),(-1,1),(-1,-1))]
                    for first,second in zip(points,points[1:]): self.scene.addLine(*map(float,(*first,*second)),ghost_pen)
                    x,y=map(float,centre); r=5/max(.02,self.canvas.transform().m11())
                    self.scene.addLine(x-r,y,x+r,y,ghost_pen); self.scene.addLine(x,y-r,x,y+r,ghost_pen)
            if active:
                side,segment,index,pose=active; centre,_,_,handles=self.canvas_geometry(segment,pose)
                colour=G.QColor('#e0a040' if side==0 else '#36b8d4'); pen=G.QPen(colour,2); pen.setCosmetic(True)
                corners=[handles[k] for k in ((-1,-1),(1,-1),(1,1),(-1,1),(-1,-1))]
                for first,second in zip(corners,corners[1:]): self.scene.addLine(*map(float,(*first,*second)),pen)
                x,y=map(float,centre); radius=6/max(.02,self.canvas.transform().m11())
                self.scene.addLine(x-radius,y,x+radius,y,pen); self.scene.addLine(x,y-radius,x,y+radius,pen)
                if not segment.locked:
                    self.scene.addLine(*map(float,(*handles[(0,-1)],*handles['rotate'])),pen)
                    for key,point in handles.items():
                        x,y=map(float,point); brush=G.QBrush(colour); edge=G.QPen(G.QColor('white')); edge.setCosmetic(True)
                        if key=='rotate': self.scene.addEllipse(x-radius,y-radius,2*radius,2*radius,edge,brush)
                        else: self.scene.addRect(x-radius,y-radius,2*radius,2*radius,edge,brush)
        def adjust_playfield_toolbar(self):
            # Use one row when the dock has room; do not enlarge the dock to force it.
            if not hasattr(self,'playfield_toolbar'): return
            need=self.display_tools.sizeHint().width()+self.pose_tools.sizeHint().width()+12
            direction=W.QBoxLayout.Direction.LeftToRight if self.playfield_panel.width()>=need else W.QBoxLayout.Direction.TopToBottom
            if self.playfield_toolbar.direction()!=direction: self.playfield_toolbar.setDirection(direction)
        def timeline_zoom_changed(self,*_):
            self.timeline.horizontalScrollBar().setValue(0); self.draw_timeline()
        def timeline_frame_offset(self):
            if self.scope.currentText()=='Full animation' or self.project is None: return 0
            if self.scope.currentText()=='Current segment': ids=[self.segments.currentRow()]
            else: ids=self.selected_segments()
            # Include disabled selections when deriving the subset's rebase offset.
            previous=0; starts=[]
            for i,s in enumerate(self.project.segments):
                start=(previous if s.followprevious else 0)+max(0,s.delaysteps-1)
                if i in ids: starts.append(start)
                if s.active: previous=start+max(1,s.duration//STEP_MS)
            return min(starts,default=0)
        def draw_timeline(self,*_):
            h=self.timeline.horizontalScrollBar(); v=self.timeline.verticalScrollBar(); old=(h.value(),v.value())
            self.time_scene.clear()
            if self.project is None:
                self.time_scene.setSceneRect(0,0,1,1); return
            rows=timeline_rows(self.project.segments); total=max(1,frame_count(self.project)); width=max(1,self.timeline.viewport().width()-TIMELINE_LEFT-18)
            zoom=float(self.timeline_zoom.currentText().rstrip('×') or 1)
            scale=self.timeline_drag['scale'] if self.timeline_drag else max(.00001,width*zoom/total)
            self.timeline_scale=scale; extent=max(width,total*scale)+TIMELINE_LEFT+12; height=max(self.timeline.viewport().height(),TIMELINE_TOP+len(rows)*TIMELINE_ROW+4)
            self.time_scene.setSceneRect(0,0,extent,height)
            def xpos(f): return TIMELINE_LEFT+f*scale
            def line(x,y,x2,y2,col): self.time_scene.addLine(x,y,x2,y2,G.QPen(G.QColor(col)))
            def text(value,x,y,col='#24394d'):
                item=self.time_scene.addSimpleText(value); item.setBrush(G.QBrush(G.QColor(col))); item.setPos(x,y); return item
            tick=max(1,math.ceil(90/scale)); units=self.ruler_units.currentText()
            for f in range(0,total+1,tick):
                x=xpos(f); line(x,TIMELINE_TOP,x,height,'#d6dde4')
                label=f'{f} fr' if units=='Frames' else f'{f*STEP_MS/1000:.2f}s' if units=='Seconds' else f'{f} fr\n{f*STEP_MS/1000:.2f}s'
                text(label,x+2,0)
            selected=set(self.selected_segments()); current=self.segments.currentRow()
            for i,(seg,timing) in enumerate(rows):
                y=TIMELINE_TOP+i*TIMELINE_ROW
                if i in selected: self.time_scene.addRect(0,y,extent,TIMELINE_ROW,G.QPen(C.Qt.PenStyle.NoPen),G.QBrush(G.QColor('#dce9f7')))
                label=segment_label(seg)+(' FX' if any(e.get('enabled') for e in seg.effects) else '')
                item=text(f'{i+1:02}  '+label[:20],4,y+3,'#24394d' if seg.active else '#808890'); item.setToolTip(label)
                if timing is None: continue
                base,start,end=timing
                for lo,hi,col in ((base,start,'#aeb7c0'),(start,end,('#527cbd','#9768bb','#338b83')[i%3])):
                    if hi>lo: self.time_scene.addRect(xpos(lo),y+4,max(1,(hi-lo)*scale),16,G.QPen(C.Qt.PenStyle.NoPen),G.QBrush(G.QColor(col)))
                for j,t in enumerate(timeline_times(seg)):
                    x=xpos(start+(end-start)*t); colour='#edf0f4'
                    if i==current:
                        if j==self.pose_selectors[0].currentIndex(): colour='#e5b34e'
                        elif j==self.pose_selectors[1].currentIndex(): colour='#65c9df'
                    poly=G.QPolygonF([C.QPointF(x,y+6),C.QPointF(x+5,y+12),C.QPointF(x,y+18),C.QPointF(x-5,y+12)])
                    marker=self.time_scene.addPolygon(poly,G.QPen(G.QColor('#45515f')),G.QBrush(G.QColor(colour))); marker.setToolTip(pose_choices(seg)[j][0]+' • Left: Pose 1 / Right: Pose 2')
            x=xpos(self.frame+self.timeline_frame_offset()); self.time_scene.addLine(x,0,x,height,G.QPen(G.QColor('#db852b'),2))
            if self.timeline_drag and self.timeline_drag['kind']=='reorder':
                y=TIMELINE_TOP+self.timeline_drag['target']*TIMELINE_ROW; self.time_scene.addLine(0,y,extent,y,G.QPen(G.QColor('#db852b'),2))
            h.setValue(old[0]); v.setValue(old[1])
        def timeline_select_row(self,i):
            self.segments.setCurrentRow(i,C.QItemSelectionModel.SelectionFlag.ClearAndSelect)
        def timeline_pointer(self,event):
            kind=event.type(); point=self.timeline.mapToScene(event.position().toPoint()); x,y=point.x(),point.y()
            rows=timeline_rows(self.project.segments) if self.project else []
            hit=timeline_hit(rows,x,y,self.timeline_scale)
            if kind==C.QEvent.Type.MouseButtonPress:
                if event.button() not in (C.Qt.MouseButton.LeftButton,C.Qt.MouseButton.RightButton): return False
                if hit:
                    i,action,data=hit; self.pause(); self.timeline_select_row(i); seg=self.project.segments[i]
                    if action=='pose':
                        side=0 if event.button()==C.Qt.MouseButton.LeftButton else 1
                        self.pose_selectors[side].setCurrentIndex(data); self.activate_pose(side); self.draw_timeline(); return True
                    if event.button()!=C.Qt.MouseButton.LeftButton: return True
                    if seg.locked: return True
                    self.timeline_drag=dict(kind=action,index=i,target=i,x=x,scale=self.timeline_scale,timing=data,delay=seg.delaysteps,duration=seg.duration,before=copy.deepcopy(self.project.segments)); return True
                if event.button()==C.Qt.MouseButton.LeftButton and self.project:
                    self.timeline_scrubbing=True; self.scope.setCurrentText('Full animation'); self.preview_seek(round(max(0,(x-TIMELINE_LEFT)/self.timeline_scale))); return True
            if kind==C.QEvent.Type.MouseMove:
                if self.timeline_scrubbing and event.buttons() & C.Qt.MouseButton.LeftButton:
                    self.preview_seek(round(max(0,(x-TIMELINE_LEFT)/self.timeline_scale))); return True
                d=self.timeline_drag
                if d and event.buttons() & C.Qt.MouseButton.LeftButton:
                    if d['kind']=='reorder': d['target']=max(0,min(len(rows)-1,math.floor((y-TIMELINE_TOP)/TIMELINE_ROW)))
                    else:
                        seg=self.project.segments[d['index']]; seg.delaysteps,seg.duration=timeline_edit_timing(d['kind'],d['timing'],d['delay'],d['duration'],round((x-d['x'])/d['scale'])); self.sync_timing(seg); self.preview=scoped_project(self.project,self.scope.currentText(),self.segments.currentRow(),self.selected_segments()); self.draw_playfield()
                    self.draw_timeline(); return True
                cursors={'left':C.Qt.CursorShape.SizeHorCursor,'right':C.Qt.CursorShape.SizeHorCursor,'move':C.Qt.CursorShape.SizeAllCursor,'reorder':C.Qt.CursorShape.OpenHandCursor,'pose':C.Qt.CursorShape.PointingHandCursor}
                self.timeline.viewport().setCursor(cursors.get(hit[1] if hit else '',C.Qt.CursorShape.ArrowCursor)); return False
            if kind==C.QEvent.Type.MouseButtonRelease and self.timeline_scrubbing and event.button()==C.Qt.MouseButton.LeftButton:
                self.timeline_scrubbing=False; return True
            if kind==C.QEvent.Type.MouseButtonRelease and self.timeline_drag and event.button()==C.Qt.MouseButton.LeftButton:
                d=self.timeline_drag; self.timeline_drag=None; i=d['index']
                if d['kind']=='reorder':
                    result=timeline_reorder(self.project.segments,i,d['target'])
                    if result is not None: self.project.segments=result; i=d['target']
                if d['before']!=self.project.segments: self.history.record(d['before'],d['index'])
                if d['kind']=='reorder': self.refresh(i,[i])
                else: self.segment_info(i,preserve=True)
                self.update_preview(); return True
            return False
        def clicked_pose(self,event):
            segment=self.current_segment(); mode=self.canvas_mode.currentIndex()-1
            if segment is None or self.timer.isActive() or (mode<0 and not self.show_path.isChecked()): return None
            pixel=event.position().toPoint(); point=self.canvas.mapToScene(pixel); mouse=(point.x(),point.y()); tolerance=6/max(.02,self.canvas.transform().m11()); choices=pose_choices(segment); hits=[]
            for side,selector in enumerate(self.pose_selectors):
                index=selector.currentIndex()
                if not 0<=index<len(choices): continue
                centre,matrix,half,handles=self.canvas_geometry(segment,choices[index][1]); inside,edge=pose_hit((centre,matrix,half,handles),mouse,tolerance)
                marker=(self.canvas.mapFromScene(float(centre[0]),float(centre[1]))-pixel).manhattanLength()<=7
                handle=side==mode and any((self.canvas.mapFromScene(float(p[0]),float(p[1]))-pixel).manhattanLength()<=12 for p in handles.values())
                if marker or handle or edge or inside: hits.append((0 if handle else 1 if marker else 2 if edge else 3,0 if side==mode else 1,side))
            return min(hits)[2] if hits else None
        def eventFilter(self,obj,event):
            if obj is getattr(self,'playfield_panel',None) and event.type()==C.QEvent.Type.Resize: self.adjust_playfield_toolbar()
            if hasattr(self,'timeline') and obj is self.timeline.viewport() and event.type() in (C.QEvent.Type.MouseButtonPress,C.QEvent.Type.MouseMove,C.QEvent.Type.MouseButtonRelease):
                if self.timeline_pointer(event): return True
            if hasattr(self,'canvas_mode') and obj in self.pose_activation_widgets and not self.updating:
                if event.type()==C.QEvent.Type.MouseButtonPress and event.button()==C.Qt.MouseButton.LeftButton or event.type()==C.QEvent.Type.KeyPress and not event.modifiers() & (C.Qt.KeyboardModifier.ControlModifier | C.Qt.KeyboardModifier.AltModifier) and event.key() not in (C.Qt.Key.Key_Tab,C.Qt.Key.Key_Backtab,C.Qt.Key.Key_Escape):
                    self.activate_pose(self.pose_activation_widgets[obj])
            if hasattr(self,'canvas') and obj in (self.canvas,self.canvas.viewport()):
                kind=event.type()
                if kind==C.QEvent.Type.KeyPress:
                    directions={C.Qt.Key.Key_Left:(-1,0),C.Qt.Key.Key_Right:(1,0),C.Qt.Key.Key_Up:(0,-1),C.Qt.Key.Key_Down:(0,1)}
                    if event.key() in directions:
                        dx,dy=directions[event.key()]; step=10 if event.modifiers() & C.Qt.KeyboardModifier.ShiftModifier else 1
                        if self.canvas_shortcut(dx=dx*step,dy=dy*step): return True
                if obj is self.canvas: return super().eventFilter(obj,event)
                if kind==C.QEvent.Type.MouseButtonPress and event.button() in (C.Qt.MouseButton.MiddleButton,C.Qt.MouseButton.RightButton):
                    self.fit_playfield=False; self.pan_origin=event.position().toPoint(); self.canvas.viewport().setCursor(C.Qt.CursorShape.ClosedHandCursor); return True
                if kind==C.QEvent.Type.MouseMove and self.pan_origin is not None:
                    point=event.position().toPoint(); delta=point-self.pan_origin; self.pan_origin=point
                    self.canvas.horizontalScrollBar().setValue(self.canvas.horizontalScrollBar().value()-delta.x()); self.canvas.verticalScrollBar().setValue(self.canvas.verticalScrollBar().value()-delta.y()); return True
                if kind==C.QEvent.Type.MouseButtonRelease and self.pan_origin is not None:
                    self.pan_origin=None; self.canvas.viewport().unsetCursor(); return True
                if kind==C.QEvent.Type.MouseMove and self.pose_drag is None:
                    tip=next((item.toolTip() for item in self.canvas.items(event.position().toPoint()) if item.toolTip()),'')
                    if tip!=self.led_hover_text:
                        self.led_hover_text=tip
                        if tip: self.statusBar().showMessage(tip)
                        else: self.statusBar().clearMessage()
                if kind==C.QEvent.Type.Leave and self.led_hover_text:
                    self.led_hover_text=''; self.statusBar().clearMessage()
                if kind==C.QEvent.Type.Wheel and event.modifiers() & C.Qt.KeyboardModifier.ControlModifier:
                    self.zoom_playfield(1.25 if event.angleDelta().y()>0 else 1/1.25); return True
                if kind==C.QEvent.Type.Wheel and event.angleDelta().y():
                    direction=1 if event.angleDelta().y()>0 else -1
                    if self.canvas_shortcut(**({'rotation':5*direction} if event.modifiers() & C.Qt.KeyboardModifier.ShiftModifier else {'scale':1.1**direction})): return True
                if kind==C.QEvent.Type.Resize and getattr(self,'fit_playfield',False): C.QTimer.singleShot(0,lambda:self.fit_canvas(False) if self.fit_playfield else None)
                side=self.canvas_mode.currentIndex()-1 if hasattr(self,'canvas_mode') else -1
                if kind==C.QEvent.Type.MouseButtonPress and event.button()==C.Qt.MouseButton.LeftButton and self.pose_drag is None:
                    target=self.clicked_pose(event)
                    if target is not None and target!=side: self.activate_pose(target); side=target
                    elif side<0: self.fit_playfield=False
                if kind==C.QEvent.Type.MouseButtonPress and side>=0 and event.button()==C.Qt.MouseButton.LeftButton:
                    self.canvas.setFocus(C.Qt.FocusReason.MouseFocusReason)
                    import numpy as np
                    active=self.active_canvas_pose()
                    if active:
                        _,segment,index,pose=active
                        if segment.locked: return True
                        geometry=self.canvas_geometry(segment,pose); centre,matrix,half,handles=geometry
                        point=self.canvas.mapToScene(event.position().toPoint()); mouse=np.array([point.x(),point.y()]); pixel=event.position().toPoint()
                        distances={key:(self.canvas.mapFromScene(float(p[0]),float(p[1]))-pixel).manhattanLength() for key,p in handles.items()}
                        mode=min(distances,key=distances.get)
                        if (self.canvas.mapFromScene(float(centre[0]),float(centre[1]))-pixel).manhattanLength()<=5: mode='move'
                        elif distances[mode]>12:
                            mode='move' if np.all(np.abs(matrix.T@(mouse-centre))<=half+4/max(.02,self.canvas.transform().m11())) else None
                        if mode is not None:
                            self.pause(); self.pose_drag=(segment,index,mode,mouse,dict(pose),geometry,copy.deepcopy(self.project.segments)); self.fit_playfield=False
                    return True
                if kind==C.QEvent.Type.MouseMove and self.pose_drag is not None and event.buttons() & C.Qt.MouseButton.LeftButton:
                    segment,index,mode,origin,old,geometry,before=self.pose_drag
                    if segment is not self.current_segment() or segment.locked: return True
                    point=self.canvas.mapToScene(event.position().toPoint()); new=transformed_pose(old,geometry,mode,origin,(point.x(),point.y()),bool(event.modifiers() & C.Qt.KeyboardModifier.ShiftModifier) or self.scale_links[self.canvas_mode.currentIndex()-1].isChecked())
                    for key in ('x','y','rot','sc_x','sc_y'):
                        if new[key]!=pose_choices(segment)[index][1][key]: set_pose_value(segment,index,key,new[key])
                    self.update_poses(); self.preview=scoped_project(self.project,self.scope.currentText(),self.segments.currentRow(),[i.row() for i in self.segments.selectedIndexes()]); self.draw_playfield(); return True
                if kind==C.QEvent.Type.MouseButtonRelease and self.pose_drag is not None and event.button()==C.Qt.MouseButton.LeftButton:
                    *_,before=self.pose_drag; self.pose_drag=None
                    if before!=self.project.segments: self.history.record(before,self.segments.currentRow())
                    self.update_preview(); return True
            if isinstance(obj,W.QTabBar) and event.type()==C.QEvent.Type.MouseMove:
                if obj.tabAt(event.position().toPoint())>=0: obj.setCursor(C.Qt.CursorShape.SizeAllCursor)
                else: obj.unsetCursor()
            if isinstance(obj,W.QTabBar) and event.type()==C.QEvent.Type.Leave: obj.unsetCursor()
            if isinstance(obj,W.QDockWidget) and event.type()==C.QEvent.Type.MouseMove:
                child=obj.widget(); pos=event.position().toPoint()
                if not obj.isFloating() and child and pos.y()<child.geometry().top() and pos.x()<obj.width()-45:
                    obj.setCursor(C.Qt.CursorShape.SizeAllCursor)
                else: obj.unsetCursor()
            if isinstance(obj,W.QDockWidget) and event.type()==C.QEvent.Type.Leave: obj.unsetCursor()
            if obj is getattr(self,'timeline',None) and event.type()==C.QEvent.Type.Resize: self.timeline_resize_timer.start(0)
            if obj is getattr(self,'poses_widget',None) and event.type()==C.QEvent.Type.Resize:
                self.pose_layout.setDirection(W.QBoxLayout.Direction.LeftToRight if obj.width()>=430 else W.QBoxLayout.Direction.TopToBottom)
            return super().eventFilter(obj,event)
        def closeEvent(self,event):
            if not self.confirm_changes(): event.ignore(); return
            self.settings.setValue('timeline_zoom',self.timeline_zoom.currentText()); self.settings.setValue('ruler_units',self.ruler_units.currentText()); self.settings.setValue('playback_scope',self.scope.currentText()); self.settings.setValue('playback_speed',self.speed.currentText()); self.settings.setValue('playback_loop',self.loop.isChecked()); self.settings.setValue('geometry',self.saveGeometry()); self.settings.setValue('state',self.saveState(2)); self.settings.setValue('show_overlay',self.show_overlay.isChecked()); self.settings.setValue('show_path',self.show_path.isChecked()); self.settings.setValue('show_leds',self.show_leds.isChecked()); self.settings.setValue('playfield_zoom',self.zoom_ratio); super().closeEvent(event)
    app=W.QApplication(sys.argv)
    app.setStyleSheet("""
        QDockWidget::title { background: #b5cee5; color: #24394d; padding: 4px 5px; }
        QDockWidget::title:hover { background: #98badb; }
        QMainWindow::separator { background: #aeb7c0; width: 7px; height: 7px; }
        QMainWindow::separator:hover { background: #527ca5; }
        QTabBar::tab { padding: 5px 9px; border: 1px solid #89939e; }
        QTabBar::tab:selected { background: #b5cee5; color: #24394d; }
    """)
    window=Window(); window.show(); return app.exec()

if __name__=='__main__':
    try: sys.exit(main())
    except ModuleNotFoundError as exc:
        if exc.name=='PySide6': sys.exit('Install Qt preview dependencies: python -m pip install -r requirements-qt.txt')
        raise
