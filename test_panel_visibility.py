"""Check actual GUI hit-testing, not just whether Tk marks panels mapped."""
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch
import app

class PanelVisibilityTests(unittest.TestCase):
    def test_panels_are_not_covered(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f'GUI display unavailable: {exc}')
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as folder, patch.object(app, 'PREF_DIR', Path(folder)):
            editor = app.App(root)
            def check():
                root.update()
                for column, keys in editor.panel_columns:
                    for key in keys:
                        panel = editor.panel_widgets[key]
                        self.assertTrue(panel.winfo_ismapped(), key)
                        target = root.winfo_containing(panel.winfo_rootx()+10, panel.winfo_rooty()+10)
                        self.assertTrue(str(target)==str(panel) or str(target).startswith(str(panel)+'.'), (key, target))
            check()
            editor.hide_panel('project'); check()
            editor.show_all_panels(); check()
            editor.panel_layout.dock('playback','properties','bottom'); editor.rebuild_panels(); check()
            editor.reset_layout(); check()
