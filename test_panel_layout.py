import unittest
from panel_layout import PanelLayout, DEFAULT_COLUMNS, TITLES

class PanelLayoutTests(unittest.TestCase):
    def test_defaults_and_legacy_visibility(self):
        layout=PanelLayout(project_visible=False)
        self.assertEqual(layout.columns,DEFAULT_COLUMNS)
        self.assertEqual(layout.hidden,{'project'})
        self.assertNotIn(['project'],layout.visible_columns())
    def test_hide_preserves_position(self):
        layout=PanelLayout(); layout.hidden.add('segments')
        self.assertIn(['playback'],layout.visible_columns())
        layout.hidden.clear(); self.assertEqual(layout.visible_columns(),DEFAULT_COLUMNS)
    def test_move_and_stack(self):
        layout=PanelLayout(); layout.move('playback','right')
        self.assertIn(['playback'],layout.columns)
        layout.move('playback','stack right'); self.assertIn(['properties','playback'],layout.columns)
        layout.move('playback','up'); self.assertIn(['playback','properties'],layout.columns)
        layout.move('project','right'); self.assertEqual(layout.columns[1],['project'])
    def test_timeline_and_roundtrip(self):
        layout=PanelLayout(); layout.move('timeline','up'); layout.hidden.add('groups'); layout.widths['project']=333
        self.assertEqual(PanelLayout(layout.dump()).dump(),layout.dump())
        layout.move('timeline','down'); self.assertFalse(layout.timeline_top)
    def test_corrupt_preferences(self):
        layout=PanelLayout({'columns':[['project','project']], 'hidden':[{},'bad'], 'widths':{'project':-20},'heights':{'groups':True}})
        self.assertEqual(layout.columns,DEFAULT_COLUMNS); self.assertEqual(layout.hidden,set()); self.assertEqual(layout.widths['project'],205)
    def test_all_hidden(self):
        layout=PanelLayout(); layout.hidden=set(TITLES); self.assertEqual(layout.visible_columns(),[])
