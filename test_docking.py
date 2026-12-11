import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from panel_layout import DockLayout,TITLES
import app

class DockTests(unittest.TestCase):
    def test_tab_split_and_roundtrip(self):
        d=DockLayout();self.assertTrue(d.dock('colour','properties','center'))
        self.assertEqual(d.group('properties')['tabs'],['properties','colour']);self.assertEqual(d.active(d.group('properties')),'colour')
        d.hidden.add('colour');self.assertEqual(d.active(d.group('properties')),'properties');d.hidden.clear()
        self.assertTrue(d.dock('colour','properties','top'));self.assertIsNot(d.group('colour'),d.group('properties'))
        self.assertTrue(d.dock('timeline','playfield','left'));self.assertEqual(sorted(k for n in d.leaves() for k in n['tabs']),sorted(TITLES))
        self.assertEqual(DockLayout(d.dump()).dump(),d.dump())
    def test_invalid_tree_migrates(self):
        d=DockLayout({'dock_tree':{'tabs':['project'],'active':'project'},'timeline_top':True})
        self.assertEqual(d.tree['a']['tabs'],['timeline'])
    def test_drag_tabs_visibility_and_restart(self):
        try:root=tk.Tk()
        except tk.TclError as e:self.skipTest(str(e))
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as folder,patch.object(app,'PREF_DIR',Path(folder)):
            editor=app.App(root);root.update();surface=editor.dock_surface;original=editor.panel_widgets['colour'];project=editor.project;index=editor.index
            def drag(key,target,zone):
                panel=editor.panel_widgets[key]; header=panel.winfo_children()[0]; label=header.winfo_children()[0]
                r=next(r for r in surface.rects if target in r[0]['tabs']);_,x,y,w,h=r
                x+=w//2;y+=h//2
                if zone=='left':x-=w*2//5
                if zone=='top':y-=h*2//5
                a=SimpleNamespace(widget=label,x_root=label.winfo_rootx()+4,y_root=label.winfo_rooty()+4)
                b=SimpleNamespace(x_root=surface.host.winfo_rootx()+x,y_root=surface.host.winfo_rooty()+y)
                label.event_generate('<ButtonPress-1>',x=4,y=4);label.event_generate('<B1-Motion>',x=b.x_root-label.winfo_rootx(),y=b.y_root-label.winfo_rooty(),rootx=b.x_root,rooty=b.y_root);root.update_idletasks();self.assertTrue(surface.indicator.winfo_ismapped());label.event_generate('<ButtonRelease-1>',x=b.x_root-label.winfo_rootx(),y=b.y_root-label.winfo_rooty(),rootx=b.x_root,rooty=b.y_root);root.update()
            drag('colour','properties','center');self.assertIs(editor.panel_widgets['colour'],original);self.assertTrue(original.winfo_ismapped());self.assertFalse(editor.panel_widgets['properties'].winfo_ismapped())
            self.assertEqual(editor.panel_layout.group('properties')['active'],'colour')
            tab=surface.bars[0].winfo_children()[0];tab.event_generate('<ButtonPress-1>',x=3,y=3);tab.event_generate('<ButtonRelease-1>',x=3,y=3);root.update();self.assertTrue(editor.panel_widgets['properties'].winfo_ismapped())
            editor.panel_vars['colour'].set(True);editor.set_panel_visibility('colour');root.update();drag('colour','properties','left')
            self.assertIsNot(editor.panel_layout.group('colour'),editor.panel_layout.group('properties'))
            drag('timeline','playfield','top');self.assertIs(editor.project,project);self.assertEqual(editor.index,index)
            editor.hide_panel('colour');root.update();self.assertFalse(original.winfo_ismapped());editor.show_all_panels();root.update();self.assertTrue(original.winfo_ismapped())
            for _,keys in editor.panel_columns:
                for k in keys:
                    p=editor.panel_widgets[k];hit=root.winfo_containing(p.winfo_rootx()+10,p.winfo_rooty()+10);self.assertTrue(str(hit)==str(p) or str(hit).startswith(str(p)+'.'),(k,hit))
            sash=surface.sashes[0];n=surface.split_rects[0][0];old=n['ratio'];sash.event_generate('<ButtonPress-1>',x=2,y=2);sash.event_generate('<B1-Motion>',x=42,y=42);sash.event_generate('<ButtonRelease-1>',x=42,y=42);root.update();self.assertNotEqual(old,n['ratio'])
            self.assertTrue(editor.persist_settings());restored=DockLayout(app.read_preferences(editor.settings_path)['panel_layout']);self.assertEqual(restored.dump(),editor.panel_layout.dump())
            editor.reset_layout();root.update();self.assertEqual(len(list(editor.panel_layout.leaves())),8)

    def test_capture_survives_layout_refresh(self):
        try:root=tk.Tk()
        except tk.TclError as e:self.skipTest(str(e))
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as folder,patch.object(app,'PREF_DIR',Path(folder)):
            editor=app.App(root);root.update();surface=editor.dock_surface
            label=editor.panel_widgets['colour'].winfo_children()[0].winfo_children()[0]
            self.assertEqual(label.cget('bg'),surface.BAR_BG)
            label.event_generate('<ButtonPress-1>',x=4,y=4);root.update()
            self.assertEqual(root.grab_current(),label)
            surface.queue();root.update_idletasks();self.assertTrue(surface.deferred_render)
            self.assertIsNotNone(surface.drag)
            _,x,y,w,h=next(r for r in surface.rects if 'properties' in r[0]['tabs'])
            rx=surface.host.winfo_rootx()+x+w//2;ry=surface.host.winfo_rooty()+y+h//2
            label.event_generate('<B1-Motion>',x=rx-label.winfo_rootx(),y=ry-label.winfo_rooty(),rootx=rx,rooty=ry);root.update_idletasks()
            self.assertTrue(surface.indicator.winfo_ismapped())
            label.event_generate('<ButtonRelease-1>',x=rx-label.winfo_rootx(),y=ry-label.winfo_rooty(),rootx=rx,rooty=ry);root.update()
            self.assertIsNone(root.grab_current());self.assertIsNone(surface.drag)
            self.assertIs(editor.panel_layout.group('colour'),editor.panel_layout.group('properties'))
            tab=surface.bars[0].winfo_children()[0]
            tab.event_generate('<ButtonPress-1>',x=4,y=4);root.update()
            surface.escape();root.update();self.assertIsNone(root.grab_current())
            self.assertIsNone(surface.drag);self.assertFalse(surface.indicator.winfo_ismapped())
