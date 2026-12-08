import tempfile, unittest
from pathlib import Path
from unittest.mock import Mock, patch
from app import App
from engine import Project, Segment, save_component, load_component

class SegmentNames(unittest.TestCase):
    def test_rename(self):
        a=App.__new__(App); a.project=Project([Segment()]); a.index=0; a.multi=[0]; a.root=None
        a.commit=Mock(); a.checkpoint=Mock(); a.edit=Mock(); a.status=Mock()
        with patch('app.simpledialog.askstring',return_value='  Red sweep  '): a.rename_segment()
        self.assertEqual(a.selected().name,'Red sweep'); a.checkpoint.assert_called_once(); a.edit.assert_called_once()
        a.selected().locked=True
        with patch('app.simpledialog.askstring') as prompt: a.rename_segment(); prompt.assert_not_called()
    def test_saved_names(self):
        s=Segment(name='Red sweep'); q=Project([s])
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'project.json'; q.save(p); self.assertEqual(Project.load(p).segments[0].name,s.name)
            for kind,extension in [('set','scset'),('segment','scseg')]:
                p=Path(d)/('named.'+extension); save_component(p,[s],kind); self.assertEqual(load_component(p)[0].name,s.name)
