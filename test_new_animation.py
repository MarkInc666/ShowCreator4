import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from app import App
from engine import Segment, load_component
from workspace import create_workspace, create_named_animation, write_animation

class NamedAnimationTests(unittest.TestCase):
    def test_create_and_duplicate_protection(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=create_workspace(Path(tmp)/'project')
            path=create_named_animation(folder,' New sweep ')
            self.assertEqual(path.name,'New sweep.scset')
            self.assertEqual(load_component(path),[])
            write_animation(path,[Segment()]); original=path.read_bytes()
            write_animation(folder/'sets'/'Legacy.scset',[])
            for name in ('new SWEEP','legacy','','../bad','CON','bad.'):
                with self.subTest(name=name), self.assertRaises(ValueError): create_named_animation(folder,name)
            self.assertEqual(path.read_bytes(),original)
    def test_create_cancel_and_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=create_workspace(Path(tmp)/'project')
            old=create_named_animation(folder,'Original')
            app=Mock(); app.workspace=folder; app.project=SimpleNamespace(segments=[Segment()],current_set='animations/Original.scset'); app.undo_stack=[1]; app.redo_stack=[2]; app.confirm_set.return_value=False
            with patch('app.simpledialog.askstring',return_value=None): App.new_set(app)
            app.confirm_set.assert_not_called()
            with patch('app.simpledialog.askstring',return_value='New'): App.new_set(app)
            self.assertEqual(app.project.current_set,'animations/Original.scset'); self.assertEqual(len(app.project.segments),1); self.assertFalse((folder/'animations/New.scset').exists())
            app.confirm_set.return_value=True
            with patch('app.simpledialog.askstring',side_effect=['original','New']), patch('app.messagebox.showerror') as error: App.new_set(app)
            error.assert_called_once(); self.assertEqual(app.project.current_set,'animations/New.scset'); self.assertEqual(app.project.segments,[]); self.assertEqual(app.set_baseline,[]); self.assertEqual(app.undo_stack,[]); self.assertTrue(old.exists()); self.assertEqual(load_component(folder/app.project.current_set),[])
            app.select_indices.assert_called_once_with([])
