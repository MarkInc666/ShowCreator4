"""Portable project asset management."""
from pathlib import Path
import copy, shutil, hashlib, json
from engine import load_component

FOLDERS=('shapes','segments','sets','monitors','playfield','shows')

def create_workspace(folder):
    folder=Path(folder).resolve(); folder.mkdir(parents=True,exist_ok=True)
    for name in FOLDERS: (folder/name).mkdir(exist_ok=True)
    return folder

def copy_asset(source, destination):
    source=Path(source).resolve(); destination=Path(destination).resolve(); destination.mkdir(parents=True,exist_ok=True)
    target=destination/source.name
    if source==target: return target
    if target.exists() and target.read_bytes()!=source.read_bytes():
        digest=hashlib.sha256(source.read_bytes()).hexdigest()[:12]
        target=destination/f'{source.stem}_{digest}{source.suffix}'
    if not target.exists(): shutil.copy2(source,target)
    elif target.read_bytes()!=source.read_bytes(): raise ValueError(f'Asset collision: {target}')
    return target

def shape_source(name, directories):
    for directory in directories:
        p=Path(directory)/Path(name).name
        if p.is_file(): return p
    raise FileNotFoundError(f'Missing shape: {name}')

def collect_shapes(segments, directories, destination):
    result=copy.deepcopy(segments)
    for seg in result:
        seg.image_name=copy_asset(shape_source(seg.image_name,directories),destination).name
    return result

def component_shape_dirs(path, root, local=None):
    path=Path(path).resolve(); dirs=[path.parent/'shapes',path.parent.parent/'shapes']
    if local: dirs.append(Path(local)/'shapes')
    dirs.append(Path(root)/'shapes'); return dirs

def used_shapes(folder, current):
    names={Path(s.image_name).name for s in current}
    for kind in ('sets','segments'):
        for path in (Path(folder)/kind).iterdir():
            if path.suffix.lower() in ('.scset','.scseg','.txt'):
                names.update(Path(s.image_name).name for s in load_component(path))
    manifest=Path(folder)/'project.json'
    if manifest.exists():
        names.update(Path(s['image_name']).name for s in json.loads(manifest.read_text(encoding='utf-8'))['segments'])
    return names
