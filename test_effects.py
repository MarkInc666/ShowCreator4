import copy, tempfile, unittest
from pathlib import Path
import numpy as np
import yaml
from effects import normalize_effect
from engine import Segment, Project, Renderer, save_component, load_component

class EffectTests(unittest.TestCase):
    def test_pulse_and_scale(self):
        s=Segment(effects=[dict(type='Pulse',cycles=1),dict(type='Scale pulse',cycles=1)])
        original=copy.deepcopy(s.start)
        self.assertAlmostEqual(s.rendered_pose(0)['cl_a'],255)
        self.assertAlmostEqual(s.rendered_pose(.5)['cl_a'],51)
        self.assertAlmostEqual(s.rendered_pose(.5)['sc_x'],.4)
        self.assertAlmostEqual(s.rendered_pose(0)['sc_x'],.6)
        self.assertEqual(s.start,original); self.assertEqual(s.pose(.5),original)
    def test_flash_and_spin(self):
        s=Segment(effects=[dict(type='Flash',cycles=1,duty=25),dict(type='Spin',turns=-2)])
        self.assertEqual(s.rendered_pose(.1)['cl_a'],255)
        self.assertEqual(s.rendered_pose(.5)['cl_a'],0)
        self.assertEqual(s.rendered_pose(.5)['rot'],-360)
        s.effects[0]['enabled']=False
        self.assertEqual(s.rendered_pose(.5)['cl_a'],255)
    def test_validation(self):
        for e in [dict(type='invalid'),dict(type='Pulse',cycles=0),dict(type='Spin',turns=float('nan')),dict(type='Pulse',minimum=90,maximum=20)]:
            with self.subTest(e=e), self.assertRaises(ValueError): normalize_effect(e)
    def test_reverse(self):
        s=Segment(effects=[dict(type='Spin',turns=2),dict(type='Pulse',cycles=1.5),dict(type='Flash',cycles=2,duty=30)])
        s.end.update(x=123,rot=42,cl_a=120)
        original=copy.deepcopy(s)
        s.reverse_poses()
        for t in (.0,.125,.25,.375,.5,.625,.75,.875,1.):
            for k,v in s.rendered_pose(t).items(): self.assertAlmostEqual(v,original.rendered_pose(1-t)[k])
        s.reverse_poses(); self.assertEqual(s,original)
    def test_roundtrip(self):
        s=Segment(effects=[dict(type='Scale pulse',cycles=4),dict(type='Spin',enabled=False)])
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'project.json'; Project([s]).save(p); self.assertEqual(Project.load(p).segments,[s])
            p=Path(tmp)/'example.scseg'; save_component(p,[s],'segment'); self.assertEqual(load_component(p),[s])
    def test_preview_export(self):
        s=Segment(duration=264,effects=[dict(type='Pulse',cycles=1),dict(type='Spin',turns=1),dict(type='Scale pulse',cycles=1)])
        r=Renderer(Path(__file__).parent/'shapes',{'light':(200,350),'second':(210,350)})
        q=Project([s]); expected=[r.frame(q,f) for f in range(8)]
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'show.yaml'; r.export(q,p); steps=yaml.safe_load(p.read_text()); states={}; current=0; by_frame={}
            for step in steps:
                current+=int(step['time']); by_frame[current]=step.get('lights',{})
            for f in range(8):
                states.update(by_frame.get(f,{}))
                actual=np.array([[int(states.get(n,'000000')[i:i+2],16) for i in (0,2,4)] for n in r.lights])
                np.testing.assert_array_equal(actual,expected[f])
