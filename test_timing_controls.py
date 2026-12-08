import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from app import App
from engine import Segment

class Var:
    def __init__(self,v=''): self.v=v
    def get(self): return self.v
    def set(self,v): self.v=v

class TimingControls(unittest.TestCase):
    def test_timing_conversion_and_legacy_preservation(self):
        s=Segment(duration=1000,delaysteps=5)
        a=SimpleNamespace(selected=lambda:s,updating=False,timing_display={(k,u):Var() for k in ('duration','delaysteps') for u in ('frames','seconds')},vars={'duration':Var(1000),'delaysteps':Var(5)})
        a.refresh_timing=lambda s:App.refresh_timing(a,s)
        a.commit=lambda:setattr(s,'duration',int(a.vars['duration'].get()))
        a.refresh_timing(s)
        self.assertEqual(a.timing_display['duration','frames'].get(),'30')
        App.commit_timing(a,'duration','frames'); self.assertEqual(s.duration,1000)
        a.timing_display['duration','seconds'].set('1.5')
        App.commit_timing(a,'duration','seconds'); self.assertEqual(s.duration,1485)
        self.assertEqual(a.timing_display['duration','frames'].get(),'45')
        a.timing_display['duration','frames'].set('nan'); App.commit_timing(a,'duration','frames'); self.assertEqual(s.duration,1485)
        s.locked=True; a.timing_display['duration','frames'].set('10'); App.commit_timing(a,'duration','frames'); self.assertEqual(s.duration,1485)
