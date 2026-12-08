"""Local, atomic crash-recovery snapshots; never writes a project manifest."""
from dataclasses import asdict
from pathlib import Path
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from engine import Project, Segment

INTERVAL_MS = 30_000

class RecoveryStore:
    def __init__(self, directory, checkout):
        key = hashlib.sha256(os.path.normcase(str(Path(checkout).resolve())).encode()).hexdigest()[:20]
        self.path = Path(directory) / ('recovery-' + key + '.json')
        self.lock = None

    def acquire(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        f = self.path.with_suffix('.lock').open('a+b')
        try:
            f.seek(0, 2)
            if not f.tell(): f.write(b'0'); f.flush()
            f.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close(); return False
        self.lock = f
        return True

    def release(self):
        if self.lock is not None:
            self.lock.close(); self.lock = None

    def write(self, project, *, path, workspace, name, index, background, set_baseline):
        if self.lock is None: raise RuntimeError('Recovery store is not locked')
        data = {'version': 1, 'saved_at': datetime.now(timezone.utc).isoformat(),
                'path': str(path) if path else None, 'workspace': str(workspace) if workspace else None,
                'name': name, 'index': index, 'project': asdict(project), 'background': background,
                'set_baseline': None if set_baseline is None else [asdict(s) for s in set_baseline]}
        temp = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.path.parent, suffix='.tmp', delete=False) as f:
                temp = Path(f.name); json.dump(data, f, indent=2, allow_nan=False); f.flush(); os.fsync(f.fileno())
            temp.replace(self.path)
        finally:
            if temp is not None: temp.unlink(missing_ok=True)

    def read(self):
        data = json.loads(self.path.read_text(encoding='utf-8'))
        if data['version'] != 1: raise ValueError('Unsupported recovery version')
        project = data['project']; project['segments'] = [Segment(**s) for s in project['segments']]
        data['project'] = Project(**project)
        if data['set_baseline'] is not None: data['set_baseline'] = [Segment(**s) for s in data['set_baseline']]
        return data

    def clear(self):
        if self.lock is not None: self.path.unlink(missing_ok=True)
