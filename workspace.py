"""Portable project asset management."""
from pathlib import Path
import copy, shutil, hashlib, json
from engine import load_component

FOLDERS=('shapes','segments','animations','sets','monitors','playfield','shows')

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
    for kind in ('animations','sets','segments'):
        for path in (Path(folder)/kind).glob('*'):
            if path.suffix.lower() in ('.scset','.scseg','.txt'):
                names.update(Path(s.image_name).name for s in load_component(path))
    manifest=Path(folder)/'project.json'
    if manifest.exists():
        names.update(Path(s['image_name']).name for s in json.loads(manifest.read_text(encoding='utf-8'))['segments'])
    return names


def animation_files(folder):
    """List native and legacy animation files without moving user assets."""
    folder=Path(folder)
    return sorted((p for name in ('animations','sets') for p in (folder/name).glob('*')
                   if p.is_file() and p.suffix.lower() in ('.scset','.txt')),
                  key=lambda p:(p.stem.casefold(),p.parent.name,p.name))


def animation_path(folder, name):
    """Allocate a unique native filename without overwriting an existing animation."""
    folder=Path(folder)/'animations'; folder.mkdir(parents=True,exist_ok=True)
    name=str(name).strip()
    if not name or name in ('.','..') or any(c in name for c in '/\\:*?"<>|') or name.endswith('.'):
        raise ValueError('Enter a valid animation name.')
    candidate=folder/(name+'.scset'); n=2
    while candidate.exists():
        candidate=folder/(f'{name} {n}.scset'); n+=1
    return candidate


def new_animation_path(folder, name):
    """Require a unique, portable name across native and legacy animations."""
    name=str(name).strip()
    if (not name or name in ('.','..') or name.endswith('.')
            or any(c in name for c in '/\\:*?"<>|') or any(ord(c)<32 for c in name)
            or name.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*[f'COM{i}' for i in range(1,10)],*[f'LPT{i}' for i in range(1,10)]}):
        raise ValueError('Enter a valid animation name.')
    if any(p.stem.casefold()==name.casefold() for p in animation_files(folder)):
        raise ValueError('An animation with that name already exists.')
    return Path(folder)/'animations'/(name+'.scset')


def create_named_animation(folder, name):
    """Create an empty animation without replacing an existing file."""
    from engine import save_component
    import tempfile, os
    target=new_animation_path(folder,name)
    target.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=target.parent,suffix='.tmp'); os.close(fd); tmp=Path(tmp)
    try:
        save_component(tmp,[],'set')
        # Exclusive creation also guards against a file appearing after validation.
        with target.open('xb') as f:
            try: f.write(tmp.read_bytes())
            except Exception:
                f.close(); target.unlink(missing_ok=True); raise
    finally: tmp.unlink(missing_ok=True)
    return target


def write_animation(path, segments):
    """Atomically save a native animation (including an empty animation)."""
    import os, tempfile
    from engine import save_component
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    fd,temp=tempfile.mkstemp(dir=path.parent,suffix='.tmp'); os.close(fd)
    try:
        save_component(temp,segments,'set'); Path(temp).replace(path)
    finally:
        Path(temp).unlink(missing_ok=True)


def managed_animation(folder, relative):
    """Only manage files belonging to this project's animation library."""
    folder=Path(folder).resolve(); relative=Path(relative)
    if relative.parent not in (Path('animations'),Path('sets')) or relative.suffix.lower() not in ('.scset','.txt'):
        raise ValueError('Select a saved project animation first.')
    source=folder/relative
    if source.is_symlink() or source.resolve().parent != source.parent or not source.is_file():
        raise ValueError('Animation is missing or outside the project library.')
    return source


def change_animation_file(folder, relative, new_name=None):
    """Rename or delete a saved animation and repair its manifest reference.

    No project settings or unsaved editor data are written here.
    """
    import os, tempfile
    folder=Path(folder).resolve(); source=managed_animation(folder,relative)
    manifest=folder/'project.json'; data=json.loads(manifest.read_text(encoding='utf-8'))
    target=None
    if new_name is not None:
        name=str(new_name).strip()
        if not name or name in ('.','..') or name.endswith('.') or any(c in name for c in '/\\:*?"<>|'):
            raise ValueError('Enter a valid animation name.')
        target=source.with_name(name+source.suffix)
        if target==source and target.name==source.name: return source
        if any(p.name.casefold()==target.name.casefold() for p in source.parent.iterdir() if p.name!=source.name):
            raise ValueError('An animation with that name already exists.')
    fd,backup=tempfile.mkstemp(dir=source.parent,suffix='.tmp'); os.close(fd); backup=Path(backup)
    try:
        source.replace(backup)
    except Exception:
        backup.unlink(missing_ok=True)
        raise
    try:
        try:
            if target is not None: backup.rename(target)
            if data.get('current_set')==source.relative_to(folder).as_posix():
                data['current_set']=target.relative_to(folder).as_posix() if target else ''
                if target is None: data['segments']=[]
                fd,tmp=tempfile.mkstemp(dir=folder,suffix='.tmp'); os.close(fd); tmp=Path(tmp)
                try:
                    tmp.write_text(json.dumps(data,indent=2),encoding='utf-8'); tmp.replace(manifest)
                finally: tmp.unlink(missing_ok=True)
        except Exception:
            (target if target is not None and target.exists() and not backup.exists() else backup).replace(source)
            raise
    except Exception:
        # If rollback itself fails, retain any backup for manual recovery.
        raise
    else:
        backup.unlink(missing_ok=True)
    return target
