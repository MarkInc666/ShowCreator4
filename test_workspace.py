import unittest, tempfile, shutil
from pathlib import Path
from PIL import Image
import numpy as np
from engine import Segment, Project, Renderer, save_component, load_component, load_lights
from workspace import create_workspace, collect_shapes, copy_asset, used_shapes

class WorkspaceTests(unittest.TestCase):
    def test_assets_and_collision(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); a=root/'global'; a.mkdir(); folder=create_workspace(root/'project')
            Image.new('RGBA',(2,2),'white').save(a/'shape.png')
            seg=Segment(image_name='shape.png'); result=collect_shapes([seg],[a],folder/'shapes'); self.assertEqual(result[0].image_name,'shape.png')
            Image.new('RGBA',(2,2),'red').save(a/'shape.png'); other=collect_shapes([seg],[a],folder/'shapes'); self.assertNotEqual(other[0].image_name,'shape.png')
            self.assertEqual(collect_shapes([seg],[a],folder/'shapes'),other)
            save_component(folder/'sets'/'set.scset',other,'set'); self.assertEqual(used_shapes(folder,result),{result[0].image_name,other[0].image_name})
            shutil.move(folder,root/'moved'); self.assertTrue((root/'moved'/'shapes'/other[0].image_name).is_file())
    def test_opacity(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); Image.new('RGBA',(4,4),'white').save(root/'shape.png'); s=Segment(image_name='shape.png'); s.start.update(x=0,y=0,cl_r=255,cl_g=0,cl_b=0,cl_a=0); s.end.update(s.start); s.end['cl_a']=255
            renderer=Renderer(root,{'test':(0,0)}); q=Project([s]); self.assertEqual(s.pose(.5)['cl_a'],127.5)
            for blend in ('Additive','Mask'):
                q.blend=blend; self.assertEqual(renderer.render(q,[(s,s.start)])[0].tolist(),[0,0,0]); self.assertEqual(renderer.render(q,[(s,s.end)])[0].tolist(),[255,0,0]); self.assertEqual(renderer.render(q,[(s,s.pose(.5))])[0].tolist(),[128,0,0])
            path=root/'sample.scseg'; save_component(path,[s],'segment'); self.assertEqual(load_component(path),[s]); old=dict(s.start); old.pop('cl_a'); self.assertEqual(Segment(start=old).start['cl_a'],255)

    def test_animation_library_and_legacy(self):
        from workspace import animation_files, animation_path, write_animation
        with tempfile.TemporaryDirectory() as t:
            folder=create_workspace(Path(t)/'machine')
            legacy=folder/'sets'/'Attract.scset'
            seg=Segment(image_name='legacy.png')
            save_component(legacy,[seg],'set')
            native=animation_path(folder,'Attract')
            write_animation(native,[Segment(image_name='native.png')])
            self.assertEqual(set(animation_files(folder)),{legacy,native})
            self.assertEqual(load_component(legacy),[seg])
            self.assertEqual(animation_path(folder,'Attract').name,'Attract 2.scset')
            self.assertEqual(used_shapes(folder,[]),{'legacy.png','native.png'})
            with self.assertRaises(ValueError): animation_path(folder,'../escape')

    def test_empty_animation_and_independent_copies(self):
        from workspace import animation_path, write_animation
        with tempfile.TemporaryDirectory() as t:
            folder=create_workspace(Path(t)/'machine')
            a=animation_path(folder,'First'); b=animation_path(folder,'Second')
            seg=Segment(name='Original')
            write_animation(a,[seg]); write_animation(b,load_component(a))
            changed=load_component(b); changed[0].name='Changed'; write_animation(b,changed)
            self.assertEqual(load_component(a)[0].name,'Original')
            self.assertEqual(load_component(b)[0].name,'Changed')
            write_animation(b,[]); self.assertEqual(load_component(b),[])
            self.assertFalse(list(b.parent.glob('*.tmp')))
            with self.assertRaises(ValueError): save_component(folder/'segments'/'empty.scseg',[],'segment')

    def test_manage_animation_manifest(self):
        from workspace import change_animation_file, write_animation
        with tempfile.TemporaryDirectory() as t:
            folder=create_workspace(Path(t)/'machine'); source=folder/'animations'/'Old.scset'
            seg=Segment(name='Saved'); write_animation(source,[seg]); q=Project([seg],workspace=True,current_set='animations/Old.scset',machine='Machine'); q.save(folder/'project.json')
            other=folder/'animations'/'Other.scset'; write_animation(other,[])
            with self.assertRaises(ValueError): change_animation_file(folder,q.current_set,'Other')
            self.assertTrue(source.exists()); self.assertTrue(other.exists())
            target=change_animation_file(folder,q.current_set,'New'); self.assertFalse(source.exists()); self.assertEqual(load_component(target),[seg])
            saved=Project.load(folder/'project.json'); self.assertEqual(saved.current_set,'animations/New.scset'); self.assertEqual(saved.machine,'Machine')
            change_animation_file(folder,saved.current_set); self.assertFalse(target.exists()); saved=Project.load(folder/'project.json'); self.assertEqual(saved.current_set,''); self.assertEqual(saved.segments,[]); self.assertEqual(saved.machine,'Machine'); self.assertTrue(other.exists())

    def test_manage_legacy_and_unrelated_manifest(self):
        from workspace import change_animation_file, write_animation, managed_animation
        with tempfile.TemporaryDirectory() as t:
            folder=create_workspace(Path(t)/'machine'); source=folder/'sets'/'Legacy.scset'; write_animation(source,[Segment()]); q=Project(workspace=True,current_set='animations/Other.scset'); q.save(folder/'project.json'); original=(folder/'project.json').read_bytes()
            target=change_animation_file(folder,'sets/Legacy.scset','Renamed'); self.assertEqual(target.parent,folder/'sets'); self.assertEqual((folder/'project.json').read_bytes(),original)
            with self.assertRaises(ValueError): managed_animation(folder,'../outside.scset')
            change_animation_file(folder,'sets/Renamed.scset'); self.assertEqual((folder/'project.json').read_bytes(),original)
