import unittest
from unittest.mock import Mock
from types import SimpleNamespace
from app import App
from engine import Project, Segment, frame_count, load_component, STEP_MS
from pathlib import Path

class TestTimeline(unittest.TestCase):
    def test_scrub_endpoint(self):
        for ending in ('None', 'Blank', 'Transparent'):
            q=Project([Segment(duration=66)],last_frame=ending)
            a=SimpleNamespace(updating=False,preview=False,prepare_scope=lambda:True,pause=Mock(),draw=Mock(),preview_project=lambda:q)
            App.scrubbed(a, str(frame_count(q)))
            self.assertEqual(a.frame,frame_count(q))
            self.assertTrue(a.preview)
    def test_ruler_endpoint(self):
        a=SimpleNamespace(track_hit=lambda e:None,solo_project=None,playback_scope=Mock(),timeline_metrics=lambda:(132,132,2),timeline_offset=0,scrubbed=Mock())
        App.timeline_click(a,SimpleNamespace(x=155+264))
        a.scrubbed.assert_called_once_with(132)
    def test_stacker_endpoint(self):
        q=Project(load_component(Path(__file__).parent/'projects/NBX/sets/stacker1_set.scset'))
        self.assertEqual(frame_count(q),132)
        self.assertEqual(round(frame_count(q)*STEP_MS/1000,2),4.36)
    def test_pose_diamonds_and_resize(self):
        from engine import schedule
        seg=Segment(duration=330)
        seg.keyframes=[dict(time=.5,pose=seg.start.copy(),easing='Linear')]
        canvas=SimpleNamespace(canvasy=lambda y:y,winfo_width=lambda:500)
        a=SimpleNamespace(timeline=canvas,project=Project([seg]),timeline_metrics=lambda:(10,10,30),timeline_offset=0,pose_times=lambda s:App.pose_times(a,s))
        _,_,start,end=schedule([seg])[0][0]
        for t in (0,.5,1):
            x=155+(start+(end-start)*t)*30
            self.assertEqual(App.track_hit(a,SimpleNamespace(widget=canvas,x=x,y=11)),(0,'keyframe',t))
        for t,kind in ((0,'left'),(1,'right')):
            x=155+(start+(end-start)*t)*30
            for y in (3,19):
                self.assertEqual(App.track_hit(a,SimpleNamespace(widget=canvas,x=x,y=y))[1],kind)
    def test_mouse_buttons_target_pose_editors(self):
        a=SimpleNamespace(track_hit=lambda e:(2,'keyframe',.5),select_timeline_pose=Mock())
        self.assertEqual(App.timeline_click(a,None),'break')
        a.select_timeline_pose.assert_called_once_with(2,.5,'start')
        a.select_timeline_pose.reset_mock()
        self.assertEqual(App.timeline_right_click(a,None),'break')
        a.select_timeline_pose.assert_called_once_with(2,.5,'end')
        a.select_timeline_pose.reset_mock()
        a.track_hit=lambda e:(2,'move',None)
        self.assertIsNone(App.timeline_right_click(a,None))
        a.select_timeline_pose.assert_not_called()
    def test_select_existing_other_pose_exchanges(self):
        a=SimpleNamespace(pose_choices={'start':0.,'end':1.},endpoint=Mock(),edit=Mock())
        App.set_pose_choice(a,'start',1.)
        self.assertEqual(a.pose_choices,{'start':1.,'end':0.})
        a.endpoint.set.assert_called_once_with('Start')

    def test_frame_step(self):
        q=Project([Segment(duration=66)],last_frame='Blank')
        a=SimpleNamespace(preview=False,preview_scope=None,playback_scope=Mock(),frame=0,commit=Mock(),pause=Mock(),draw=Mock(),preview_project=lambda:q)
        a.playback_scope.get.return_value="Full animation"
        def prepare():
            a.commit(); a.preview_scope="Full animation"; return True
        a.prepare_scope=prepare; a.seek_frame=lambda target:App.seek_frame(a,target)
        App.step_frame(a,1)
        self.assertEqual(a.frame,0)
        self.assertTrue(a.preview)
        for i in range(1,frame_count(q)+1):
            App.step_frame(a,1)
            self.assertEqual(a.frame,i)
        App.step_frame(a,1)
        self.assertEqual(a.frame,frame_count(q))
        for i in reversed(range(frame_count(q))):
            App.step_frame(a,-1)
            self.assertEqual(a.frame,i)
        App.step_frame(a,-1)
        self.assertEqual(a.frame,0)
        a.pause.assert_called()
        a.draw.assert_called()
        a.commit.assert_called_once()

    def test_jump_and_resume(self):
        q=Project([Segment(duration=330)])
        a=SimpleNamespace(preview=True,preview_scope='Full animation',playback_scope=Mock(),frame=4,pause=Mock(),draw=Mock(),preview_project=lambda:q,playing=False,update_transport=Mock(),tick=Mock())
        a.playback_scope.get.return_value='Full animation'; a.seek_frame=lambda target:App.seek_frame(a,target)
        a.start_preview=lambda:App.start_preview(a)
        App.toggle_playback(a); self.assertEqual(a.frame,4); self.assertEqual(a.playhead,4.)
        App.jump_frame(a,True); self.assertEqual(a.frame,10)
        App.jump_frame(a,False); self.assertEqual(a.frame,0)
