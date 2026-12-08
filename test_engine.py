import tempfile, unittest
from pathlib import Path
import numpy as np
import yaml
from engine import LightGeometry, Project, Segment, Renderer, load_lights, schedule, EXPORT_SPEEDS, frame_count
ROOT=Path(__file__).resolve().parent
class TestEngine(unittest.TestCase):
    def setUp(self): self.r=Renderer(ROOT/'shapes',load_lights(ROOT/'tests'/'fixtures'/'monitor_legacy.yaml'))
    def test_segment_lock_roundtrip_and_render(self):
        from engine import save_component, load_component
        seg=Segment(duration=66)
        q=Project([seg]); before=self.r.render(q,self.r.poses(q,0)).copy()
        seg.locked=True
        np.testing.assert_array_equal(before,self.r.render(q,self.r.poses(q,0)))
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'project.json'; q.save(p); self.assertTrue(Project.load(p).segments[0].locked)
            p=Path(tmp)/'one.scseg'; save_component(p,[seg],'segment'); self.assertTrue(load_component(p)[0].locked)
        self.assertFalse(Segment().locked)
    def test_component_subset(self):
        from engine import subset_segments,save_component,load_component
        segs=[Segment(name='a',duration=99),Segment(name='b',duration=66,followprevious=True,delaysteps=2),Segment(name='c',duration=99,followprevious=True,delaysteps=3),Segment(name='d',duration=33,delaysteps=4)]
        original=schedule(segs)[0]
        for rebase in (True,False):
            subset=subset_segments(segs,[1,2],rebase)
            starts=[x[2] for x in original[1:3]]
            self.assertEqual([x[2] for x in schedule(subset)[0]],[x-(min(starts) if rebase else 0) for x in starts])
            self.assertTrue(segs[1].followprevious)
            with tempfile.TemporaryDirectory() as tmp:
                path=Path(tmp)/'subset.scset'; save_component(path,subset,'set'); self.assertEqual(load_component(path),subset)
                path=Path(tmp)/'one.scseg'; save_component(path,subset[:1],'segment'); self.assertEqual(load_component(path),subset[:1])
    def test_all_legacy_sets(self):
        paths=list((ROOT/'sets').glob('*.txt')); self.assertEqual(len(paths),17)
        with tempfile.TemporaryDirectory() as tmp:
            for p in paths:
                with self.subTest(p=p.name):
                    q=Project.load(p); self.assertTrue(q.segments)
                    out=Path(tmp)/'show.yaml'; frames,steps=self.r.export(q,out)
                    text=out.read_text(); self.assertTrue(text.startswith('#show_version=5'))
                    data=yaml.safe_load(text); self.assertEqual(len(data),steps); self.assertEqual(data[0]['time'],0)
                    self.assertEqual(sum(int(x['time']) for x in data),frames-1)
                    self.assertTrue(all(v not in ('000000','stop') for v in data[0].get('lights',{}).values()))
    def test_show_versions(self):
        q=Project([Segment(duration=66)])
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"show.yaml"; saved=Path(tmp)/"project.json"; bodies=[]
            for version in (4,5,6):
                q.show_version=version; q.save(saved); self.assertEqual(Project.load(saved).show_version,version)
                self.r.export(q,out); header,body=out.read_text().split("\n",1); self.assertEqual(header,f"#show_version={version}"); bodies.append(body)
            self.assertEqual(bodies[0].replace('leds:', 'lights:'),bodies[1]); self.assertEqual(bodies[1],bodies[2])
            q.show_version=7
            with self.assertRaises(ValueError): self.r.export(q,out)
    def test_export_speed(self):
        q=Project.load(ROOT/'sets'/'Color Sweeps.txt')
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'show.yaml'; saved=Path(tmp)/'project.json'
            frames,_=self.r.export(q,out); base=yaml.safe_load(out.read_text())
            for speed in EXPORT_SPEEDS:
                q.export_speed=speed; q.save(saved)
                self.assertEqual(Project.load(saved).export_speed,speed)
                self.r.export(q,out); data=yaml.safe_load(out.read_text())
                self.assertEqual([x.get('lights',{}) for x in base],[x.get('lights',{}) for x in data])
                self.assertAlmostEqual(sum(float(x['time']) for x in data),(frames-1)/speed,places=8)
                self.assertEqual(data[0]['time'],0)
                self.assertTrue(all(float(x['time'])>0 for x in data[1:]))
            q.export_speed=0
            with self.assertRaises(ValueError): self.r.export(q,out)
            saved.write_text('{"segments": []}')
            self.assertEqual(Project.load(saved).export_speed,1.0)
    def test_arrow_geometry(self):
        points=np.array(LightGeometry('ARROW',.0625,90).vertices())
        self.assertEqual(points.shape,(7,2))
        self.assertTrue(np.allclose(points[3],[12,0]))
        self.assertAlmostEqual((points[3,0]-points[2,0])/np.ptp(points[:,0]),.4)
        self.assertAlmostEqual((points[5,1]-points[1,1])/np.ptp(points[:,1]),.4)
        rotated=np.array(LightGeometry('ARROW',.125,180).vertices())
        self.assertTrue(np.allclose(rotated,2*points[:,[1,0]]*[-1,1]))
    def test_monitor_geometry(self):
        lights=load_lights(ROOT/'tests'/'fixtures'/'monitor_legacy.yaml')
        self.assertEqual(len(lights),67)
        self.assertEqual(lights.geometry['rgb_barrel_rect'],LightGeometry('RECTANGLE',.08,300))
        self.assertEqual(lights.geometry['rgb_bug_1'],LightGeometry())
        self.assertEqual(lights.geometry['rgb_grave_arrow'],LightGeometry('FLIPPER',.04,20))
        self.assertEqual(len(LightGeometry('FLIPPER').vertices()),3)
        self.assertTrue(np.allclose(LightGeometry('RECTANGLE',.0625,90).vertices(),[(-10,-5),(10,-5),(10,5),(-10,5)]))
        q=Project.load(ROOT/'sets'/'Color Sweeps.txt')
        plain=Renderer(ROOT/'shapes',dict(lights))
        with tempfile.TemporaryDirectory() as tmp:
            a,b=Path(tmp)/'a.yaml',Path(tmp)/'b.yaml'
            self.r.export(q,a); plain.export(q,b)
            self.assertEqual(a.read_bytes(),b.read_bytes())
    def test_segment_import(self):
        for p in (ROOT/'segments').glob('*.txt'): self.assertEqual(len(Project.load(p).segments),1)
    def test_schedule(self):
        a=Segment(duration=330); b=Segment(duration=165,followprevious=True,delaysteps=3); c=Segment(duration=660)
        rows,total=schedule([a,b,c]); self.assertEqual([(x[2],x[3]) for x in rows],[(0,10),(12,17),(0,20)]); self.assertEqual(total,20)
    def test_follow_previous_list_order(self):
        from engine import subset_segments
        a=Segment(duration=330)
        b=Segment(duration=66)
        disabled=Segment(duration=660,active=False,followprevious=True)
        c=Segment(duration=99,followprevious=True,delaysteps=2)
        d=Segment(duration=33,followprevious=True)
        segs=[a,b,disabled,c,d]
        rows,total=schedule(segs)
        self.assertEqual([(r[1],r[2],r[3]) for r in rows],[(0,0,10),(0,0,2),(2,3,6),(6,6,7)])
        self.assertEqual(total,10)
        self.assertEqual(frame_count(Project(segs)),10)
        self.assertEqual([(r[2],r[3]) for r in schedule(subset_segments(segs,[3,4],False))[0]],[(3,6),(6,7)])
        self.assertEqual([(r[2],r[3]) for r in schedule(subset_segments(segs,[3,4],True))[0]],[(0,3),(3,4)])
        self.assertEqual(schedule([b,a,c])[0][-1][2],11)
        self.assertEqual(schedule([c])[0][0][2],1)
    def test_roundtrip(self):
        q=Project.load(ROOT/'sets'/'Color Sweeps.txt'); q.mode='Transparent'
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'test.json'; q.save(p); self.assertEqual(q,Project.load(p))
    def test_end_black(self):
        q=Project.load(ROOT/'sets'/'RedSpin.txt'); _,total=schedule(q.segments); self.assertFalse(self.r.frame(q,total).any())
    def test_last_frame(self):
        q=Project([Segment(duration=66)])
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'show.yaml'; saved=Path(tmp)/'project.json'
            for mode in ('Colour','B/W','Transparent'):
                q.mode=mode
                for ending,expected in [('Blank','000000'),('Transparent','stop')]:
                    q.last_frame=ending; q.save(saved)
                    self.assertEqual(Project.load(saved).last_frame,ending)
                    self.r.export(q,out); data=yaml.safe_load(out.read_text())
                    self.assertTrue(all(v==expected for v in data[-1].get('lights',{}).values()))
                    self.assertTrue(set(data[-1].get('lights',{})) <= set().union(*(step.get('lights',{}) for step in data[:-1])))
                    self.assertEqual(sum(float(step['time']) for step in data),2)
            saved.write_text('{"segments": []}')
            self.assertEqual(Project.load(saved).last_frame,'Blank')
            saved.write_text('{"segments": [], "last_frame": "Match mode", "mode": "Transparent"}')
            self.assertEqual(Project.load(saved).last_frame,'Transparent')
    def test_no_ending(self):
        q=Project([Segment(duration=66)])
        self.assertEqual(q.last_frame,'None')
        self.assertEqual(frame_count(q),2)
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'show.yaml'
            for mode in ('Colour','B/W','Transparent'):
                q.mode=mode
                count,_=self.r.export(q,out)
                data=yaml.safe_load(out.read_text())
                self.assertEqual(count,2)
                self.assertEqual(sum(float(step['time']) for step in data),1)
                for ending in ('Blank','Transparent'):
                    q.last_frame=ending
                    self.assertEqual(frame_count(q),3)
                    self.assertEqual(self.r.export(q,out)[0],3)
                q.last_frame='None'
        self.assertEqual(Project.load(ROOT/'sets'/'RedSpin.txt').last_frame,'Blank')
        self.assertEqual(frame_count(Project()),0)
    def test_sparse_export(self):
        from unittest.mock import patch
        r=Renderer(ROOT/'shapes',{'a':(0,0),'b':(1,1),'unused':(2,2)})
        frames=[np.array(x,dtype=np.uint8) for x in [
            [[0,0,0],[0,0,0],[0,0,0]],
            [[255,0,0],[0,0,0],[0,0,0]],
            [[255,0,0],[0,0,0],[0,0,0]],
            [[0,0,0],[0,255,0],[0,0,0]]]]
        q=Project([Segment(duration=132)])
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'show.yaml'
            for mode in ('Colour','B/W','Transparent'):
                q.mode=mode
                inactive='stop' if mode=='Transparent' else '000000'
                for ending in ('None','Blank','Transparent'):
                    q.last_frame=ending
                    with patch.object(r,'frame',side_effect=lambda p,f:frames[f]):
                        r.export(q,out)
                    data=yaml.safe_load(out.read_text())
                    self.assertEqual(data[:3],[{'time':0},{'time':'+1','lights':{'a':'FF0000'}},{'time':'+2','lights':{'a':inactive,'b':'00FF00'}}])
                    if ending=='None': self.assertEqual(len(data),3)
                    else:
                        target='stop' if ending=='Transparent' else '000000'
                        expected={'b':target}
                        if inactive!=target: expected['a']=target
                        self.assertEqual(data[-1],{'time':'+1','lights':expected})
                    self.assertNotIn('unused',out.read_text())

    def test_quoted_colours_and_legacy_timing(self):
        from unittest.mock import patch
        r=Renderer(ROOT/'shapes',{'a':(0,0),'b':(1,1)})
        q=Project([Segment(duration=66)])
        frames=[np.array([[255,253,0],[1,1,0]],dtype=np.uint8),
                np.array([[0,0,0],[1,1,0]],dtype=np.uint8)]
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'show.yaml'
            for version in (4,5,6):
                q.show_version=version
                for mode in ('Colour','Transparent'):
                    q.mode=mode
                    with patch.object(r,'frame',side_effect=lambda p,f:frames[f]):
                        r.export(q,out)
                    text=out.read_text()
                    self.assertIn("a: 'FFFD00'",text)
                    self.assertIn("b: '010100'",text)
                    self.assertIn("a: stop" if mode=='Transparent' else "a: '000000'",text)
                    self.assertEqual(sum(float(x['time']) for x in yaml.safe_load(text)),1)
            q=Project.load(ROOT/'sets'/'ball_locked.txt')
            for ending,expected in [('None',42),('Blank',43),('Transparent',43)]:
                q.last_frame=ending
                self.r.export(q,out)
                self.assertEqual(sum(float(x['time']) for x in yaml.safe_load(out.read_text())),expected)

    def test_sampling(self):
        s=Segment(image_name='white_square_solid.png'); p=s.start.copy(); p.update(cl_r=255,cl_g=0,cl_b=0)
        col=self.r.render(Project([s]),[(s,p)],np.array([[p['x'],p['y']],[9999,9999]])); self.assertEqual(col.tolist(),[[255,0,0],[0,0,0]])
    def test_group_filters(self):
        from engine import memberships, allowed_lights
        q=Project.load(ROOT/'sets'/'ball_locked.txt'); q.groups={'Inserts':{'patterns':['rgb_*']},'Manual':{'lights':['rgb_keepshooting']}}
        q.group_states={'Manual':{'enabled':False},'Inserts':{'visible':False}}
        self.assertNotIn('rgb_keepshooting',allowed_lights(q,self.r.lights))
        self.assertIn('rgb_zero_circle',allowed_lights(q,self.r.lights))
        self.assertFalse(allowed_lights(q,self.r.lights,'visible'))
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'show.yaml'; saved=Path(tmp)/'project.json'
            for end in ('None','Blank','Transparent'):
                q.last_frame=end; self.r.export(q,out); steps=yaml.safe_load(out.read_text())
                self.assertTrue(any(x.get('lights') for x in steps)); self.assertTrue(all('rgb_keepshooting' not in x.get('lights',{}) for x in steps))
            q.save(saved); self.assertEqual(Project.load(saved),q)
            q.group_states['Inserts']['enabled']=False; self.r.export(q,out)
            self.assertTrue(all('lights' not in x for x in yaml.safe_load(out.read_text())))
    def test_overlapping_group_actions(self):
        from engine import group_members, group_status, set_light_states, migrate_light_states, allowed_lights
        names=['rgb_a','rgb_flasher','grb_gi_1']
        q=Project(groups={'Inserts':{'patterns':['rgb_*']},'Flashers':{'patterns':['*flasher*']}})
        q.group_states={'Inserts':{'enabled':False,'visible':False}}
        migrate_light_states(q,names)
        self.assertEqual(allowed_lights(q,names),{'grb_gi_1'})
        def toggle(group,value): set_light_states(group_members(names,q.groups,group),q.light_states,'enabled',value)
        toggle('Flashers',True)
        self.assertEqual(allowed_lights(q,names),{'rgb_flasher','grb_gi_1'})
        self.assertEqual(group_status(group_members(names,q.groups,'Inserts'),q.light_states,'enabled'),'Mixed')
        self.assertEqual(allowed_lights(q,names,'visible'),{'grb_gi_1'})
        toggle('Inserts',True); toggle('Flashers',False)
        self.assertEqual(allowed_lights(q,names),{'rgb_a','grb_gi_1'})
        toggle('Inserts',False); toggle('Flashers',True)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'project.json'; q.save(path); self.assertEqual(Project.load(path),q)
        self.assertEqual(allowed_lights(q,names),{'rgb_flasher','grb_gi_1'})
    def test_metadata_comments(self):
        from engine import METADATA_KEYS
        q=Project.load(ROOT/'sets'/'ball_locked.txt')
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'show.yaml'; self.r.export(q,out); before=yaml.safe_load(out.read_text())
            q.metadata=dict.fromkeys(METADATA_KEYS,True); q.comment='Example\n- time: 900\n# second line'
            self.r.export(q,out,'Example project'); text=out.read_text()
            self.assertTrue(text.startswith('#show_version=5\n# Generated by ShowCreator 4 v0.32.17'))
            self.assertIn('# - time: 900',text); self.assertIn('# Project: Example project',text); self.assertEqual(yaml.safe_load(text),before)
if __name__=='__main__': unittest.main()
