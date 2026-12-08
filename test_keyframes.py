import copy, tempfile, unittest
from pathlib import Path
import numpy as np
import yaml
from engine import Segment, Project, Renderer, save_component, load_component

class KeyframeTests(unittest.TestCase):
    def segment(self):
        s=Segment(duration=132)
        s.start.update(x=100,cl_a=0); s.end.update(x=300,cl_a=200)
        p=copy.deepcopy(s.start); p.update(x=500,cl_a=100,rot=90)
        s.keyframes=[dict(time=.5,pose=p,easing='Ease in')]
        s.easing='Ease out'
        return s
    def test_interpolation(self):
        s=self.segment()
        self.assertEqual(s.pose(0),s.start); self.assertEqual(s.pose(1),s.end)
        self.assertEqual(s.pose(.5),s.keyframes[0]['pose'])
        self.assertEqual(s.pose(.25)['x'],200); self.assertEqual(s.pose(.25)['cl_a'],25)
        self.assertEqual(s.pose(.75)['x'],350)
    def test_reverse(self):
        s=self.segment(); s.keyframes[0]['time']=.3
        before=[s.pose(i/100) for i in range(101)]; s.reverse_poses()
        for i in range(101):
            for k,v in s.pose(i/100).items(): self.assertAlmostEqual(v,before[100-i][k],places=8)
    def test_swap_endpoint_colours(self):
        s=self.segment(); s.start.update(cl_r=10,cl_g=20,cl_b=30); s.end.update(cl_r=40,cl_g=50,cl_b=60)
        original=copy.deepcopy(s); expected=copy.deepcopy(s)
        for k in ('cl_r','cl_g','cl_b','cl_a'):
            expected.start[k],expected.end[k]=expected.end[k],expected.start[k]
        s.swap_endpoint_colours(); self.assertEqual(s,expected)
        s.swap_endpoint_colours(); self.assertEqual(s,original)
    def test_roundtrip(self):
        s=self.segment(); q=Project([s])
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'project.json'; q.save(p); self.assertEqual(Project.load(p),q)
            p=Path(tmp)/'one.scseg'; save_component(p,[s],'segment'); self.assertEqual(load_component(p),[s])
    def test_validation(self):
        s=self.segment(); k=s.keyframes[0]
        for t in (0,1,float('nan')):
            with self.assertRaises(ValueError): Segment(keyframes=[dict(k,time=t)])
        with self.assertRaises(ValueError): Segment(keyframes=[copy.deepcopy(k),copy.deepcopy(k)])
    def test_preview_export(self):
        s=self.segment(); s.image_name='white_square_solid.png'; s.start.update(x=100,y=100,sc_x=10,sc_y=10); s.end.update(x=100,y=100,sc_x=10,sc_y=10)
        s.keyframes[0]['pose'].update(x=100,y=100,sc_x=10,sc_y=10)
        q=Project([s]); r=Renderer(Path(__file__).parent/'shapes',{'a':(100,100)})
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'show.yaml'; r.export(q,p); rows=yaml.safe_load(p.read_text()); current=None; by_frame={}; f=0
            for row in rows:
                f+=int(row['time']); current=row.get('lights',{}).get('a',current); by_frame[f]=current
            current=None
            for f in range(4):
                current=by_frame.get(f,current); expected=''.join(f'{v:02x}' for v in r.frame(q,f)[0]); self.assertEqual(current.lower(),expected)
