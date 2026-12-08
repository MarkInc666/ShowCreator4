import tempfile
import unittest
from pathlib import Path
from engine import Project, Segment
from recovery import RecoveryStore

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); self.store=RecoveryStore(self.root/'prefs',self.root/'checkout')
        self.assertTrue(self.store.acquire()); self.addCleanup(self.store.release)

    def write(self, project):
        self.store.write(project,path=self.root/'project.json',workspace=self.root,name='Test',index=0,background={'show':False},set_baseline=[Segment()])

    def test_roundtrip_and_manifest_untouched(self):
        manifest=self.root/'project.json'; manifest.write_text('original')
        project=Project([Segment()],comment='unsaved',workspace=True); project.segments[0].start['x']=45
        self.write(project); data=self.store.read()
        self.assertEqual(data['project'],project); self.assertEqual(data['set_baseline'],[Segment()]); self.assertEqual(data['background'],{'show':False}); self.assertEqual(data['path'],str(manifest)); self.assertEqual(manifest.read_text(),'original')
        self.store.clear(); self.assertFalse(self.store.path.exists())

    def test_failed_write_preserves_last_snapshot(self):
        self.write(Project([Segment()],comment='previous'))
        invalid=Project([Segment()]); invalid.segments[0].start['x']=float('nan')
        with self.assertRaises(ValueError): self.write(invalid)
        self.assertEqual(self.store.read()['project'].comment,'previous')
        self.assertFalse(list(self.store.path.parent.glob('*.tmp')))

    def test_lock_and_checkout_isolation(self):
        other=RecoveryStore(self.root/'prefs',self.root/'checkout'); self.assertFalse(other.acquire())
        separate=RecoveryStore(self.root/'prefs',self.root/'different'); self.assertTrue(separate.acquire()); separate.release()
        self.store.release(); self.assertTrue(other.acquire()); other.release()

if __name__=='__main__': unittest.main()
