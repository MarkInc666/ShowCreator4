import copy, tempfile, unittest
from pathlib import Path
import numpy as np
import yaml
from effects import normalize_effect
from engine import Segment, Project, Renderer, save_component, load_component

class ColourMovementTests(unittest.TestCase):
    def test_colour_cycle(self):
        s=Segment(effects=[dict(type='Colour cycle',turns=1)])
        s.start.update(cl_r=120,cl_g=60,cl_b=30,cl_a=77); s.end.update(s.start)
        for t,rgb in [(0,(120,0,0)),(1/3,(0,120,0)),(2/3,(0,0,120)),(1,(120,0,0))]:
            p=s.rendered_pose(t)
            np.testing.assert_allclose([p[k] for k in ('cl_r','cl_g','cl_b')],rgb,atol=1e-9)
            self.assertEqual(p['cl_a'],77)
        s.effects[0].update(turns=-1,saturation=0)
        self.assertEqual(s.rendered_pose(.2)['cl_g'],120)
    def test_oscillation_and_wiggle(self):
        s=Segment(effects=[dict(type='Horizontal oscillation',cycles=1,distance=40),dict(type='Vertical oscillation',cycles=1,distance=20),dict(type='Wiggle',cycles=1,angle=30)])
        s.end.update(x=400,y=500,rot=90)
        for t,m in [(0,0),(.25,1),(.5,0),(.75,-1),(1,0)]:
            p=s.rendered_pose(t); base=s.pose(t)
            for k,a in [('x',40),('y',20),('rot',30)]: self.assertAlmostEqual(p[k],base[k]+a*m)
    def test_circle_direction(self):
        s=Segment(effects=[dict(type='Circular movement',radius=50,turns=1)])
        for t,x,y in [(0,50,0),(.25,0,50),(.5,-50,0),(.75,0,-50),(1,50,0)]:
            p=s.rendered_pose(t); self.assertAlmostEqual(p['x'],200+x); self.assertAlmostEqual(p['y'],350+y)
        s.effects[0]['turns']=-1
        self.assertAlmostEqual(s.rendered_pose(.25)['y'],300)
    def test_reverse_and_roundtrip(self):
        s=Segment(effects=[dict(type=k) for k in ('Colour cycle','Horizontal oscillation','Vertical oscillation','Circular movement','Wiggle','Pulse')]); s.end.update(x=400,cl_r=10,cl_g=100,rot=120)
        original=copy.deepcopy(s); s.reverse_poses()
        for t in (0,.1,.25,.5,.75,.99,1):
            for k,v in s.rendered_pose(t).items(): self.assertAlmostEqual(v,original.rendered_pose(1-t)[k])
        s.reverse_poses(); self.assertEqual(s,original)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'project.json'; Project([s]).save(p); self.assertEqual(Project.load(p).segments,[s])
            p=Path(tmp)/'animation.scset'; save_component(p,[s],'set'); self.assertEqual(load_component(p),[s])
    def test_validation(self):
        for e in [dict(type='Colour cycle',hue=361),dict(type='Horizontal oscillation',distance=-1),dict(type='Vertical oscillation',cycles=0),dict(type='Circular movement',radius=float('inf')),dict(type='Wiggle',angle=-1)]:
            with self.subTest(e=e),self.assertRaises(ValueError): normalize_effect(e)
    def test_preview_export(self):
        s=Segment(duration=264,effects=[dict(type=k) for k in ('Colour cycle','Horizontal oscillation','Vertical oscillation','Circular movement','Wiggle')]); r=Renderer(Path(__file__).parent/'shapes',{'a':(200,350),'b':(250,350),'c':(150,350)})
        q=Project([s]); expected=[r.frame(q,f) for f in range(8)]
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'show.yaml'; r.export(q,p); states={}; current=0; by_frame={}
            for step in yaml.safe_load(p.read_text()):
                current+=int(step['time']); by_frame[current]=step.get('lights',{})
            for f in range(8):
                states.update(by_frame.get(f,{})); actual=np.array([[int(states.get(n,'000000')[i:i+2],16) for i in (0,2,4)] for n in r.lights]); np.testing.assert_array_equal(actual,expected[f])
