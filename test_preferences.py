import unittest
from app import editor_preferences

class PreferenceTests(unittest.TestCase):
    def test_defaults_and_invalid_values(self):
        self.assertEqual(editor_preferences({'playfield_zoom':float('nan'),'timeline_zoom':'0×','ruler_units':[], 'playback_scope':'bad'}),editor_preferences(None))
    def test_valid_values(self):
        data={'playfield_zoom':.5,'timeline_zoom':'4×','ruler_units':'Frames','playback_scope':'Current segment','hover_tooltips':False}
        self.assertEqual(editor_preferences(data),data)
