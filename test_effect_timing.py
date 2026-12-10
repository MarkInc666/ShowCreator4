import copy, tempfile, unittest
from pathlib import Path
import numpy as np
import yaml
from engine import Segment, Project, Renderer, save_component, load_component
from effects import normalize_effect

class EffectTimingTests(unittest.TestCase):
    def test_range_and_phase(self):
        s=Segment(effects=[dict(type='Pulse',cycles=1,minimum=0,phase=180,range_start=25,range_end=75)])
        for t,a in [(0,255),(.25,0),(.5,255),(.75,0),(1,255)]:
            self.assertAlmostEqual(s.rendered_pose(t)['cl_a'],a)
        s=Segment(effects=[dict(type='Spin',turns=1,phase=90)])
        self.assertAlmostEqual(s.rendered_pose(.25)['rot'],180)
    def test_repeat(self):
        s=Segment(effects=[dict(type='Repeat',passes=2)])
        s.start['x']=0; s.end['x']=100
        for t,x in [(0,0),(.25,50),(.5,100),(.625,25),(.75,50),(1,100)]:
            self.assertAlmostEqual(s.rendered_pose(t)['x'],x)
        self.assertEqual(s.pose(.75)['x'],75)
    def test_pingpong_and_keyframes(self):
        s=Segment(effects=[dict(type='Ping-pong',passes=2)])
        s.start['x']=0; s.end['x']=100
        s.keyframes=[dict(time=.5,pose=dict(s.start,x=20),easing='Linear')]
        for t,x in [(0,0),(.25,20),(.5,100),(.75,20),(1,0)]:
            self.assertAlmostEqual(s.rendered_pose(t)['x'],x)
        s.effects[0]['enabled']=False
        self.assertEqual(s.rendered_pose(1)['x'],100)
    def test_repeat_range_and_independent_clock(self):
        s=Segment(effects=[dict(type='Repeat',passes=2,range_start=25,range_end=75),dict(type='Spin',turns=1)])
        s.start['x']=0; s.end['x']=100
        for t,x in [(0,0),(.25,25),(.375,50),(.5,75),(.625,50),(.75,75),(1,100)]:
            p=s.rendered_pose(t); self.assertAlmostEqual(p['x'],x); self.assertAlmostEqual(p['rot'],360*t)
    def test_reversal(self):
        s=Segment(effects=[dict(type='Ping-pong',passes=2,range_start=20,range_end=80),dict(type='Pulse',phase=90,range_start=10,range_end=70),dict(type='Spin',phase=45)])
        s.end.update(x=400,rot=100,cl_a=100); original=copy.deepcopy(s)
        s.reverse_poses()
        for i in range(101):
            t=i/100
            for k,v in s.rendered_pose(t).items(): self.assertAlmostEqual(v,original.rendered_pose(1-t)[k])
        s.reverse_poses(); self.assertEqual(s,original)
    def test_validation_and_legacy(self):
        for e in [dict(type='Pulse',range_start=50,range_end=50),dict(type='Spin',range_end=101),dict(type='Flash',phase=float('nan')),dict(type='Repeat',passes=2.5)]:
            with self.subTest(e=e),self.assertRaises(ValueError): normalize_effect(e)
        e=normalize_effect(dict(type='Pulse')); self.assertEqual((e['range_start'],e['range_end'],e['phase']),(0,100,0))
    def test_roundtrip_and_export(self):
        s=Segment(duration=396,effects=[dict(type='Repeat',passes=3),dict(type='Flash',cycles=2,phase=90,range_start=25,range_end=75)])
        s.end['x']=220; q=Project([s]); r=Renderer(Path(__file__).parent/'shapes',{'a':(200,350),'b':(210,350)})
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'project.json'; q.save(p); self.assertEqual(Project.load(p).segments,[s])
            p=Path(tmp)/'test.scset'; save_component(p,[s],'set'); self.assertEqual(load_component(p),[s])
            p=Path(tmp)/'show.yaml'; r.export(q,p); states={}; current=0; by_frame={}
            for step in yaml.safe_load(p.read_text()):
                current+=int(step['time']); by_frame[current]=step.get('lights',{})
            for f in range(12):
                states.update(by_frame.get(f,{})); actual=np.array([[int(states.get(n,'000000')[i:i+2],16) for i in (0,2,4)] for n in r.lights]); np.testing.assert_array_equal(actual,r.frame(q,f))
