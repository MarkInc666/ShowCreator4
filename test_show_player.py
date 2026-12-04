import tempfile, unittest
from pathlib import Path
from show_player import Show

class TestShow(unittest.TestCase):
    def load(self, text):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'show.yaml'; p.write_text(text); return Show(p)
    def test_sparse_and_release(self):
        s=self.load('''# show_version=4
- time: 0
  leds: {a: '000000', b: 000123}
- time: +0.5
  leds: {a: FF0000}
- time: '+250ms'
- time: 1s
  lights: {b: stop}
''')
        self.assertEqual(s.version,4); self.assertEqual(s.times,[0,.5,.75,1]); self.assertEqual(s.end,2)
        self.assertEqual(s.state_at(0),{'a':'#000000','b':'#000123'})
        self.assertEqual(s.state_at(.8),{'a':'#FF0000','b':'#000123'})
        self.assertEqual(s.state_at(1),{'a':'#FF0000','b':None})
        self.assertEqual(s.state_at(0)['b'],'#000123')
    def test_duration(self):
        s=self.load('''#show_version=6
- duration: 250ms
  lights: {a: FF0000}
- duration: 0.5
  lights: {a: 00FF00}
- lights: {a: stop}
''')
        self.assertEqual(s.times,[0,.25,.75]); self.assertEqual(s.end,1.75)
    def test_invalid(self):
        for text in ('- time: 1\n- time: 0','- lights: {a: nope}','a: b','- time: -1'):
            with self.subTest(text=text), self.assertRaises(ValueError): self.load(text)
    def test_ignored(self):
        s=self.load('- time: 0\n  coils: {c: pulse}\n  lights: {a: ABCDEF}')
        self.assertEqual(s.ignored,{'coils'}); self.assertEqual(s.names,{'a'})
