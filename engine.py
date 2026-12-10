"""ShowCreator rendering and legacy file support. Coordinates match BlitzMax."""
from dataclasses import dataclass, asdict, field
from pathlib import Path
import json, math, fnmatch, copy
from datetime import datetime
import numpy as np
from PIL import Image
import yaml
from effects import normalize_effect, apply_effects, remap_pose_time

class HexColour(str):
    """Mark RGB values for explicit single-quoted YAML output."""


class ShowDumper(yaml.SafeDumper):
    pass


ShowDumper.add_representer(HexColour, lambda dumper, value:
    dumper.represent_scalar('tag:yaml.org,2002:str', str(value), style="'"))


FPS = 30
STEP_MS = 33
EXPORT_SPEEDS = (0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0)
FIELDS = ('x','y','rot','sc_x','sc_y','cl_r','cl_g','cl_b','cl_a')
DEFAULT = (200,350,0,.5,.5,200,128,200,255)

@dataclass
class Segment:
    name: str = 'New segment'
    image_name: str = 'gradient_circle.png'
    active: bool = True
    delaysteps: int = 0
    duration: int = 1023
    startOn: bool = False
    EndOn: bool = False
    followprevious: bool = False
    start: dict = field(default_factory=lambda: dict(zip(FIELDS,DEFAULT)))
    end: dict = field(default_factory=lambda: dict(zip(FIELDS,DEFAULT)))
    easing: str = 'Linear'
    locked: bool = False

    keyframes: list = field(default_factory=list)
    effects: list = field(default_factory=list)

    def __post_init__(self):
        self.effects=[normalize_effect(e) for e in self.effects]
        for p in (self.start,self.end): p.setdefault('cl_a',255)
        for k in self.keyframes:
            k['pose'].setdefault('cl_a',255)
            k.setdefault('easing','Linear')
            if not 0 < k['time'] < 1 or not all(math.isfinite(float(k['pose'][f])) for f in FIELDS):
                raise ValueError('Invalid intermediate keyframe')
            if k['easing'] not in ('Linear','Ease in','Ease out','Ease in/out'):
                raise ValueError('Invalid keyframe easing')
        self.keyframes.sort(key=lambda k:k['time'])
        if len({k['time'] for k in self.keyframes}) != len(self.keyframes):
            raise ValueError('Duplicate keyframe times')

    def pose(self, t):
        t = max(0.,min(1.,t))
        points=[(0.,self.start,None)]+[(k['time'],k['pose'],k['easing']) for k in self.keyframes]+[(1.,self.end,self.easing)]
        for (lo,a,_),(hi,b,easing) in zip(points,points[1:]):
            if t <= hi:
                u=(t-lo)/(hi-lo)
                if easing == 'Ease in': u = u*u
                elif easing == 'Ease out': u = 1-(1-u)**2
                elif easing == 'Ease in/out': u = u*u*(3-2*u)
                return {k:a[k]+(b[k]-a[k])*u for k in FIELDS}

    def rendered_pose(self,t):
        return apply_effects(self.pose(remap_pose_time(self.effects,t)),self.effects,t)

    def swap_endpoint_colours(self):
        for field in ('cl_r','cl_g','cl_b','cl_a'):
            self.start[field], self.end[field] = self.end[field], self.start[field]

    def reverse_poses(self):
        flip=lambda e: {'Ease in':'Ease out','Ease out':'Ease in'}.get(e,e)
        incoming=[k['easing'] for k in self.keyframes]+[self.easing]
        self.start,self.end=self.end,self.start
        self.keyframes=[dict(time=round(1-k['time'],12),pose=k['pose'],easing=flip(e)) for k,e in zip(reversed(self.keyframes),reversed(incoming[1:]))]
        self.easing=flip(incoming[0])
        for effect in self.effects: effect['reversed']=not effect['reversed']

@dataclass
class Project:
    segments: list = field(default_factory=list)
    monitor: str = 'monitor.yaml'
    mode: str = 'Colour'
    threshold: int = 32
    blend: str = 'Additive'
    show_version: int = 5
    export_speed: float = 1.0
    last_frame: str = "None"

    groups: dict = field(default_factory=dict)
    group_monitor: str = ""
    group_states: dict = field(default_factory=dict)
    light_states: dict = field(default_factory=dict)
    machine: str = ""
    comment: str = ""
    metadata: dict = field(default_factory=dict)
    workspace: bool = False
    background: dict = field(default_factory=dict)
    current_set: str = ""

    def save(self,path):
        Path(path).write_text(json.dumps(asdict(self),indent=2),encoding='utf-8')

    @classmethod
    def load(cls,path):
        path=Path(path)
        if path.suffix.lower()=='.json':
            data=json.loads(path.read_text(encoding='utf-8'))
            data['segments']=[Segment(**s) for s in data['segments']]
            if data.get('last_frame', 'Match mode') == 'Match mode':
                data['last_frame'] = 'Transparent' if data.get('mode') == 'Transparent' else 'Blank'
            return cls(**data)
        return cls(segments=load_legacy(path), last_frame="Blank")


def load_legacy(path):
    blocks=[]; b={}
    for line in Path(path).read_text(encoding='utf-8-sig').splitlines():
        k,sep,v=line.partition(':')
        if not sep: continue
        k=k.strip(); v=v.strip()
        if k=='anim_number' and b: blocks.append(b); b={}
        b[k]=v
    if b: blocks.append(b)
    result=[]
    for b in blocks:
        if not int(b.get('active',1)) and len(blocks)>1: continue
        s=Segment(name=f"Segment {int(b.get('anim_number',0))+1}: {Path(b['image_name']).stem}",image_name=b['image_name'],active=bool(int(b.get('active',1))))
        for k in ('delaysteps','duration'): setattr(s,k,int(b[k]))
        for k in ('startOn','EndOn','followprevious'): setattr(s,k,bool(int(b[k])))
        for k in FIELDS:
            s.start[k]=float(b.get('start_'+k,255) if k=='cl_a' else b['start_'+k]); s.end[k]=float(b.get('end_'+k,255) if k=='cl_a' else b['end_'+k])
        result.append(s)
    if not result: return []
    return result


class LightLayout(dict):
    """Light centres plus display metadata; sampling still uses centre points."""
    def __init__(self):
        super().__init__()
        self.geometry = {}


LIGHT_SHAPES = {
    'CIRCLE': [(8*math.cos(math.radians(a)), 8*math.sin(math.radians(a))) for a in range(0,360,20)],
    'SQUARE': [(16,16),(16,-16),(-16,-16),(-16,16)],
    'DIAMOND': [(0,6),(12,0),(0,-6),(-12,0)],
    'TRIANGLE': [(0,8),(6,-4),(-6,-4)],
    'RECTANGLE': [(-10,-5),(10,-5),(10,5),(-10,5)],
    'ARROW': [(-12,-4), (2.4,-4), (2.4,-10), (12,0), (2.4,10), (2.4,4), (-12,4)],
    'FLIPPER': [(0,0),(-36,9),(-36,-9)],
}

@dataclass(frozen=True)
class LightGeometry:
    shape: str = 'CIRCLE'
    size: float = .05
    rotation: float = 0

    def vertices(self):
        # Legacy size multiplier and rotation offset; ARROW uses custom geometry.
        angle = math.radians(self.rotation + 270)
        c, s = math.cos(angle), math.sin(angle)
        return [(16*self.size*(c*x-s*y),16*self.size*(s*x+c*y))
                for x,y in LIGHT_SHAPES.get(self.shape,LIGHT_SHAPES['CIRCLE'])]


def load_lights(path):
    data=yaml.safe_load(Path(path).read_text(encoding='utf-8-sig'))
    lights=data.get('light',data.get('lights',{}))
    if not isinstance(lights,dict): raise ValueError('Monitor must contain a light or lights mapping')
    out=LightLayout()
    for name,d in lights.items():
        if isinstance(d,dict) and 'x' in d and 'y' in d:
            out[str(name)]=(25+int(float(d['x'])*350),50+int(float(d['y'])*700))
            size=float(d.get('size',data.get('device_size',.05)))
            rotation=float(d.get('rotation',0))
            if not math.isfinite(size) or size<=0 or not math.isfinite(rotation):
                raise ValueError(f'Invalid size or rotation for {name}')
            out.geometry[str(name)]=LightGeometry(str(d.get('shape','CIRCLE')).upper(),size,rotation)
    if not out: raise ValueError('No lights with x/y positions found')
    return out


def schedule(segments):
    """Schedule in frames, following the preceding enabled segment in list order."""
    rows=[]; latest=0; previous_end=0
    for s in segments:
        if not s.active: continue
        base=previous_end if s.followprevious else 0
        start=base+max(0,s.delaysteps-1)
        n=max(1,s.duration//STEP_MS)
        end=start+n
        rows.append((s,base,start,end)); previous_end=end; latest=max(latest,end)
    return rows, latest


def subset_segments(segments, indices, rebase=True):
    """Copy selected segments with independent absolute frame timing."""
    wanted=set(indices); result=[]; previous_end=0; starts=[]
    for i,s in enumerate(segments):
        start=(previous_end if s.followprevious else 0)+max(0,s.delaysteps-1)
        if s.active: previous_end=start+max(1,s.duration//STEP_MS)
        if i in wanted: result.append(copy.deepcopy(s)); starts.append(start)
    offset=min(starts,default=0) if rebase else 0
    for s,start in zip(result,starts):
        s.followprevious=False; s.delaysteps=start-offset+1
    return result


def save_component(path, segments, kind):
    if kind not in ('segment','set') or (kind=='segment' and len(segments)!=1):
        raise ValueError('Invalid component selection')
    Path(path).write_text(json.dumps({'format':'showcreator-'+kind,'version':1,'segments':[asdict(s) for s in segments]},indent=2),encoding='utf-8')


def load_component(path):
    path=Path(path)
    if path.suffix.lower()=='.txt': return load_legacy(path)
    data=json.loads(path.read_text(encoding='utf-8'))
    if data.get('format') not in ('showcreator-segment','showcreator-set') or data.get('version')!=1:
        raise ValueError('Not a supported native segment or set file')
    segs=[Segment(**s) for s in data['segments']]
    if (data['format']=='showcreator-segment' and len(segs)!=1): raise ValueError('Invalid component contents')
    for s in segs:
        if s.duration<STEP_MS or s.delaysteps<0 or not all(math.isfinite(float(p[k])) for p in (s.start,s.end) for k in FIELDS): raise ValueError('Invalid segment timing or pose')
    return segs


def frame_count(project):
    _, total = schedule(project.segments)
    return total + int(total > 0 and project.last_frame != "None")


DEFAULT_GROUPS = {
    'Inserts': {'patterns': ['rgb_*'], 'lights': []},
    'GI': {'patterns': ['*gi_*'], 'lights': []},
    'Flashers': {'patterns': ['*flasher*'], 'lights': []},
}
METADATA_KEYS = ('version', 'date', 'project', 'stats', 'groups')

def memberships(names, groups):
    result = {name: set() for name in names}
    for group, rule in groups.items():
        if group == 'Other': continue
        for name in result:
            if name in rule.get('lights', []) or any(fnmatch.fnmatchcase(name.lower(), p.lower()) for p in rule.get('patterns', [])):
                result[name].add(group)
    for matched in result.values():
        if not matched: matched.add('Other')
    return result

def migrate_light_states(project, names):
    # Preserve the old AND result once, then use individual light states.
    if project.group_states:
        for name, groups in memberships(names, project.groups).items():
            state = project.light_states.setdefault(name, {})
            for key in ('enabled', 'visible'):
                state.setdefault(key, all(project.group_states.get(g, {}).get(key, True) for g in groups))
        project.group_states = {}


def allowed_lights(project, names, setting='enabled'):
    # Also support old projects exported directly without opening the GUI.
    return {name for name, groups in memberships(names, project.groups).items()
            if project.light_states.get(name, {}).get(setting,
                all(project.group_states.get(g, {}).get(setting, True) for g in groups))}


def group_members(names, groups, group):
    return [name for name, matched in memberships(names, groups).items() if group in matched]


def group_status(names, states, setting):
    names = list(names)
    count = sum(states.get(name, {}).get(setting, True) for name in names)
    return 'Empty' if not names else 'Yes' if count == len(names) else 'No' if not count else 'Mixed'


def set_light_states(names, states, setting, value):
    for name in names:
        states.setdefault(name, {})[setting] = bool(value)


class Renderer:
    def __init__(self,shape_dir,lights):
        self.shape_dir=Path(shape_dir); self.fallback_shape_dir=None; self.lights=lights; self.cache={}
        self.light_geometry=getattr(lights,'geometry',{})
        self.xy=np.array(list(lights.values()),dtype=float)

    def shape(self,name):
        if name not in self.cache:
            path=self.shape_dir/Path(name).name
            if not path.is_file() and self.fallback_shape_dir: path=self.fallback_shape_dir/Path(name).name
            im=Image.open(path).convert('RGBA')
            self.cache[name]=np.asarray(im,dtype=np.float32)/255
        return self.cache[name]

    def sample(self,name,p,xy):
        a=self.shape(name); h,w=a.shape[:2]
        sx,sy=p['sc_x'],p['sc_y']
        if abs(sx)<1e-8 or abs(sy)<1e-8: return np.zeros((len(xy),4),np.float32)
        angle=math.radians(p['rot']); c,s=math.cos(angle),math.sin(angle)
        dx=xy[:,0]-p['x']; dy=xy[:,1]-p['y']
        u=(c*dx+s*dy)/sx+w/2-.5; v=(-s*dx+c*dy)/sy+h/2-.5
        valid=(u>=-.5)&(v>=-.5)&(u<w-.5)&(v<h-.5)
        u=np.clip(u,0,w-1); v=np.clip(v,0,h-1)
        x0=u.astype(int); y0=v.astype(int); x1=np.minimum(x0+1,w-1); y1=np.minimum(y0+1,h-1)
        fx=(u-x0)[:,None]; fy=(v-y0)[:,None]
        col=((a[y0,x0]*(1-fx)+a[y0,x1]*fx)*(1-fy)+(a[y1,x0]*(1-fx)+a[y1,x1]*fx)*fy)
        col[~valid]=0
        col[:,:3]*=np.array([p['cl_r'],p['cl_g'],p['cl_b']])/255
        return col

    def poses(self,project,frame):
        rows,total=schedule(project.segments)
        if frame>=total: return []
        out=[]
        for s,base,start,end in rows:
            if frame<base: continue
            if frame<start:
                if s.startOn: out.append((s,s.rendered_pose(0)))
            elif frame<end: out.append((s,s.rendered_pose((frame-start+1)/(end-start))))
            elif s.EndOn: out.append((s,s.rendered_pose(1)))
        return out

    def render(self,project,poses,xy=None):
        xy=self.xy if xy is None else xy
        dest=np.zeros((len(xy),3),dtype=np.float32)
        for s,p in poses:
            col=self.sample(s.image_name,p,xy); alpha=col[:,3:]
            opacity=max(0.,min(1.,p.get('cl_a',255)/255))
            if project.blend=='Additive': dest=np.minimum(1,dest+col[:,:3]*alpha*opacity)
            else: dest=np.where(alpha>=.5,col[:,:3]*opacity+dest*(1-opacity),dest)
        rgb=np.clip(np.rint(dest*255),0,255).astype(np.uint8)
        if project.mode=='B/W': rgb[:]=np.where(np.any(rgb>=project.threshold,axis=1),255,0)[:,None]
        elif project.mode=='Transparent': rgb[rgb<project.threshold]=0
        return rgb

    def frame(self,project,frame): return self.render(project,self.poses(project,frame))

    def export(self,project,path,project_name="Untitled"):
        if project.show_version not in (4, 5, 6): raise ValueError('Show version must be 4, 5 or 6')
        if project.export_speed not in EXPORT_SPEEDS: raise ValueError("Invalid export speed")
        if project.last_frame not in ("None", "Blank", "Transparent"): raise ValueError("Invalid last frame setting")
        def offset(delta): return f"+{delta/project.export_speed:.12f}".rstrip("0").rstrip(".")
        _,total=schedule(project.segments)
        if total==0: raise ValueError('No enabled segments')
        # Legacy delta encoding: unlit LEDs start as untouched, not explicit commands.
        key='leds' if project.show_version==4 else 'lights'
        inactive='stop' if project.mode=='Transparent' else '000000'
        enabled=allowed_lights(project,self.lights)
        previous=dict.fromkeys(enabled,inactive)
        touched=set(); steps=[]; last=0
        count=frame_count(project)
        for f in range(count):
            if f==total:
                ending='stop' if project.last_frame=='Transparent' else '000000'
                current={name:ending for name in self.lights if name in touched}
            else:
                rgb=self.frame(project,f)
                current={name:inactive if not rgb[i].any() else ''.join(f'{v:02X}' for v in rgb[i])
                         for i,name in enumerate(self.lights) if name in enabled}
            changed={name:value for name,value in current.items() if value!=previous[name]}
            touched.update(changed)
            previous.update(current)
            if changed or f==0 or f==count-1:
                step={'time':0 if not steps else offset(f-last)}
                if changed: step[key]={name: value if value == "stop" else HexColour(value)
                                       for name,value in changed.items()}
                steps.append(step); last=f
        header=[f'#show_version={project.show_version}']
        def add(label, value):
            header.extend('# '+line for line in (label+str(value)).splitlines())
        if project.metadata.get('version'): add('Generated by ', 'ShowCreator 4 v0.33.5')
        if project.metadata.get('date'): add('Exported: ',datetime.now().astimezone().isoformat(timespec='seconds'))
        if project.metadata.get('project'): add('Project: ',project_name)
        if project.metadata.get('stats'):
            add('Duration at MPF speed 30: ',f'{count/30/project.export_speed:.3f} seconds ({count} frames; {len(steps)} steps)')
            add('Export speed: ',project.export_speed)
        if project.metadata.get('groups'):
            enabled = allowed_lights(project, self.lights)
            buckets = {status: [] for status in ('Yes','No','Mixed','Empty')}
            effective = {name: {'enabled': name in enabled} for name in self.lights}
            for group in list(project.groups)+['Other']:
                buckets[group_status(group_members(self.lights, project.groups, group), effective, 'enabled')].append(group)
            for status, label in [('Yes','Enabled'),('No','Disabled'),('Mixed','Partially enabled'),('Empty','Empty')]:
                add(label+' groups: ', ', '.join(buckets[status]) or '(none)')
        if project.comment.strip(): add('Comment: ',project.comment)
        Path(path).write_text('\n'.join(header)+'\n'+yaml.dump(steps,Dumper=ShowDumper,sort_keys=False),encoding='utf-8')
        return count,len(steps)
