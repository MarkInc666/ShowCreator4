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
