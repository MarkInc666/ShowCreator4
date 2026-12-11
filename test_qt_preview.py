import unittest
from engine import Project, Segment, schedule
from qt_app import pose_choices, scoped_project

class QtPreviewTests(unittest.TestCase):
    def test_pose_choices(self):
        s=Segment(); s.keyframes=[{'time':.5,'pose':dict(s.start)}]
        self.assertEqual([n for n,p in pose_choices(s)],['Start','Keyframe 1 (50%)','End'])
        self.assertIs(pose_choices(s)[-1][1],s.end)
    def test_current_scope_does_not_mutate(self):
        s=Segment(active=False,delaysteps=12,followprevious=True,startOn=True,EndOn=True)
        p=Project(segments=[s]); q=scoped_project(p,'Current segment',0,[0])
        self.assertEqual(schedule(q.segments)[0][0][2],0)
        self.assertTrue(q.segments[0].active)
        self.assertFalse(q.segments[0].EndOn)
        self.assertFalse(s.active); self.assertEqual(s.delaysteps,12)
    def test_selected_scope_preserves_relative_timing(self):
        p=Project(segments=[Segment(delaysteps=11),Segment(delaysteps=21)])
        q=scoped_project(p,'Selected segments',0,[0,1])
        self.assertEqual([r[2] for r in schedule(q.segments)[0]],[0,10])
        self.assertEqual(p.segments[0].delaysteps,11)
    def test_full_and_empty_scope(self):
        p=Project(segments=[Segment()]); self.assertIs(scoped_project(p,'Full animation',0,[]),p)
        self.assertEqual(scoped_project(p,'Current segment',-1,[]).segments,[])
        self.assertEqual(scoped_project(p,'Selected segments',0,[]).segments,[])

class QtEditingTests(unittest.TestCase):
    def test_edit_intermediate_pose(self):
        from qt_app import set_pose_value
        s=Segment(); s.keyframes=[{'time':.5,'pose':dict(s.start)}]
        set_pose_value(s,1,'x',123.5)
        self.assertEqual(s.keyframes[0]['pose']['x'],123.5)
        self.assertEqual(s.start['x'],200)
        self.assertEqual(s.end['x'],200)
    def test_invalid_and_locked_edits(self):
        from qt_app import set_pose_value
        s=Segment()
        for key,value in [('x','nan'),('sc_x',0),('cl_a',256)]:
            with self.assertRaises(ValueError): set_pose_value(s,0,key,value)
        s.locked=True
        with self.assertRaises(ValueError): set_pose_value(s,0,'x',3)
    def test_native_save_and_save_as(self):
        from qt_app import save_native_animation
        from engine import load_component
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            folder=Path(tmp); root=folder/'root'; (root/'shapes').mkdir(parents=True)
            (root/'shapes'/'gradient_circle.png').write_bytes(b'shape')
            manifest=folder/'project.json'; manifest.write_text('unchanged')
            s=Segment(); target,result=save_native_animation(folder,None,[s],'Example',root)
            self.assertEqual(load_component(target),result)
            self.assertTrue((folder/'shapes'/s.image_name).exists())
            with self.assertRaises(ValueError): save_native_animation(folder,None,[s],'example',root)
            s.name='Edited'; save_native_animation(folder,target.relative_to(folder),[s],root=root)
            self.assertEqual(load_component(target)[0].name,'Edited')
            self.assertEqual(manifest.read_text(),'unchanged')

class QtManagementTests(unittest.TestCase):
    def test_history_roundtrip(self):
        from qt_app import EditHistory
        h=EditHistory(); segments=[Segment(name='Before')]
        h.record(segments,0); segments[0].name='After'
        old,index=h.step(segments,0)
        self.assertEqual((old[0].name,index),('Before',0))
        new,index=h.step(old,0,True)
        self.assertEqual(new[0].name,'After')
        old,index=h.step(new,0); h.record(old,index)
        self.assertFalse(h.future)
        h.reset(); self.assertIsNone(h.step(old,index))
    def test_history_limit_and_copy(self):
        from qt_app import EditHistory
        h=EditHistory(2); s=[Segment()]
        for i in range(4): h.record(s,i); s[0].start['x']=i
        self.assertEqual(len(h.past),2)
        previous,index=h.step(s,4)
        self.assertEqual(index,3); self.assertEqual(previous[0].start['x'],2)
    def test_manifest_active_reference(self):
        from qt_app import persist_active_animation
        from workspace import create_named_animation, change_animation_file
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from engine import load_component
        import json
        with TemporaryDirectory() as tmp:
            folder=Path(tmp); manifest=folder/'project.json'
            Project(comment='Retain me',machine='Example').save(manifest)
            target=create_named_animation(folder,'New')
            persist_active_animation(manifest,target,[])
            p=Project.load(manifest)
            self.assertEqual(p.current_set,'animations/New.scset'); self.assertEqual(p.comment,'Retain me')
            self.assertEqual(load_component(target),[])
            renamed=change_animation_file(folder,target.relative_to(folder),'Renamed')
            self.assertEqual(Project.load(manifest).current_set,'animations/Renamed.scset')
            change_animation_file(folder,renamed.relative_to(folder))
            self.assertEqual(Project.load(manifest).current_set,'')
            self.assertEqual(json.loads(manifest.read_text())['machine'],'Example')

class QtVisualEditingTests(unittest.TestCase):
    def test_copy_transform_without_colour(self):
        from qt_app import copy_pose_fields
        s=Segment(); s.start['x']=12; s.end['x']=89; s.start['cl_r']=3; s.end['cl_r']=245
        copy_pose_fields(s,0,1)
        self.assertEqual(s.end['x'],12); self.assertEqual(s.end['cl_r'],245)
    def test_swap_colour_with_keyframe(self):
        from qt_app import copy_pose_fields
        s=Segment(); s.keyframes=[{'time':.5,'pose':dict(s.start)}]; s.start['cl_a']=25; s.keyframes[0]['pose']['cl_a']=125
        copy_pose_fields(s,0,1,True,True)
        self.assertEqual(s.start['cl_a'],125); self.assertEqual(s.keyframes[0]['pose']['cl_a'],25)
    def test_locked_pose_copy_rejected(self):
        from qt_app import copy_pose_fields
        s=Segment(locked=True)
        with self.assertRaises(ValueError): copy_pose_fields(s,0,1)
        s.locked=False
        with self.assertRaises(ValueError): copy_pose_fields(s,0,0)

class QtTransformTests(unittest.TestCase):
    def test_rotated_shape_handles_match_engine_axes(self):
        import numpy as np
        from qt_app import pose_geometry
        p=Segment().start; p.update(x=100,y=200,rot=90,sc_x=2,sc_y=-1)
        centre,matrix,half,handles=pose_geometry(p,20,10,rotation_gap=5)
        np.testing.assert_allclose(half,[20,5])
        np.testing.assert_allclose(handles[(1,0)],[100,220])
        np.testing.assert_allclose(handles[(0,-1)],[105,200])
        np.testing.assert_allclose(handles['rotate'],[110,200])
    def test_translate_and_rotate_from_snapshot(self):
        from qt_app import pose_geometry, transformed_pose
        p=Segment().start; p.update(x=100,y=200,rot=0)
        g=pose_geometry(p,20,20)
        moved=transformed_pose(p,g,'move',(100,200),(123,190))
        self.assertEqual((moved['x'],moved['y']),(123,190))
        self.assertEqual(moved['cl_a'],p['cl_a'])
        rotated=transformed_pose(p,g,'rotate',(100,160),(140,200))
        self.assertEqual(rotated['rot'],90)
        self.assertEqual((p['x'],p['y'],p['rot']),(100,200,0))
    def test_scale_rotated_shape_preserve_flip_and_uniform_ratio(self):
        from qt_app import pose_geometry, transformed_pose
        p=Segment().start; p.update(x=0,y=0,rot=90,sc_x=-2,sc_y=1)
        g=pose_geometry(p,20,10)
        a=transformed_pose(p,g,(1,0),(0,20),(0,30))
        self.assertAlmostEqual(a['sc_x'],-3); self.assertAlmostEqual(a['sc_y'],1)
        b=transformed_pose(p,g,(1,0),(0,20),(0,30),uniform=True)
        self.assertAlmostEqual(b['sc_x'],-3); self.assertAlmostEqual(b['sc_y'],1.5)
        c=transformed_pose(p,g,(1,0),(0,20),(0,-100))
        self.assertLess(c['sc_x'],0); self.assertGreaterEqual(abs(c['sc_x']),.005)
    def test_overlay_bounds_include_offboard_shapes(self):
        from qt_app import overlay_bounds
        from engine import Renderer
        from tempfile import TemporaryDirectory
        from PIL import Image
        from pathlib import Path
        with TemporaryDirectory() as tmp:
            s=Segment(image_name='test.png'); s.start.update(x=-40,y=800,sc_x=2,sc_y=1,rot=90)
            Image.new('RGBA',(20,10),'white').save(Path(tmp)/s.image_name)
            r=Renderer(tmp,{'led':(25,50)})
            self.assertEqual(overlay_bounds(r,[(s,s.start)]),(-45,50,375,820))
    def test_overlay_uses_renderer_and_preserves_background(self):
        from qt_app import render_overlay, overlay_bounds
        from engine import Renderer
        from tempfile import TemporaryDirectory
        from PIL import Image
        from pathlib import Path
        import numpy as np
        with TemporaryDirectory() as tmp:
            s=Segment(image_name='test.png'); s.start.update(x=100.5,y=200.5,sc_x=1,sc_y=1,cl_r=255,cl_g=0,cl_b=0,cl_a=128)
            Image.new('RGBA',(20,20),'white').save(Path(tmp)/s.image_name)
            r=Renderer(tmp,{'led':(100.5,200.5)})
            p=Project(segments=[s]); poses=[(s,s.start)]; bounds=overlay_bounds(r,poses)
            base=Image.new('RGB',(350,700),(0,40,80))
            overlay=render_overlay(r,p,poses,bounds,base)
            rgb=r.render(p,poses)[0]
            self.assertEqual(overlay.getpixel((75,150)),(int(rgb[0]),40,80))
            self.assertEqual(overlay.getpixel((0,0)),(0,40,80))
            self.assertEqual(render_overlay(r,p,[],bounds,base).getpixel((75,150)),(0,40,80))
            self.assertEqual(render_overlay(r,p,poses,bounds,base,max_size=(100,200)).size,(100,200))
            np.testing.assert_array_equal(r.render(p,poses)[0],rgb)


class QtTimelineResizeTests(unittest.TestCase):
    def test_auto_orientation_tracks_actual_panel_shape(self):
        from qt_app import timeline_geometry
        for total in (0, 60, 100000):
            self.assertFalse(timeline_geometry('Automatic', 600, 200, total)[0])
            self.assertTrue(timeline_geometry('Automatic', 200, 600, total)[0])
    def test_explicit_orientation_and_scrollable_scale(self):
        from qt_app import timeline_geometry
        self.assertTrue(timeline_geometry('Vertical', 600, 200, 100000)[0])
        self.assertFalse(timeline_geometry('Horizontal', 200, 600, 100000)[0])
        self.assertEqual(timeline_geometry('Automatic', 60, 50, 100000)[1], 1)
        self.assertGreater(timeline_geometry('Horizontal', 1000, 100, 10)[1], 1)
    def test_native_timeline_size_hints_do_not_follow_scene(self):
        import os
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        try:
            from PySide6 import QtWidgets as W, QtCore as C
        except ImportError:
            self.skipTest('PySide6 unavailable')
        from qt_app import make_timeline_view
        app = W.QApplication.instance() or W.QApplication([])
        scene = W.QGraphicsScene()
        view = make_timeline_view(scene, W, C)
        before = (view.sizeHint(), view.minimumSizeHint())
        scene.addRect(0,0,100000,100000)
        scene.setSceneRect(scene.itemsBoundingRect())
        app.processEvents()
        self.assertEqual((view.sizeHint(), view.minimumSizeHint()), before)
        view.resize(100,300)
        self.assertEqual(view.size(), C.QSize(100,300))
        view.close()

class QtFlexibleDockTests(unittest.TestCase):
    def test_nested_docks_and_content_size(self):
        import os
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        try:
            from PySide6 import QtWidgets as W, QtCore as C
        except ImportError:
            self.skipTest('PySide6 unavailable')
        from qt_app import configure_docking, configure_panel, make_dock_content, arrange_default_docks, make_timeline_view
        app = W.QApplication.instance() or W.QApplication([])
        window = W.QMainWindow()
        configure_docking(window, W)
        self.assertTrue(window.isDockNestingEnabled())
        scene = W.QGraphicsScene(window)
        timeline = make_timeline_view(scene, W, C)
        keys = ('project','segments','properties','poses','colour','groups','shapes','playfield','timeline','playback')
        docks = {}
        for key in keys:
            dock = W.QDockWidget(key, window)
            dock.setObjectName(key)
            configure_panel(dock, W, C)
            widget = timeline if key == 'timeline' else W.QLabel('A very long form label ' * 20)
            dock.setWidget(make_dock_content(widget, W, C))
            docks[key] = dock
        try:
            arrange_default_docks(window, docks, C)
            window.resize(1000,700)
            window.show(); app.processEvents()
            A = C.Qt.DockWidgetArea
            self.assertEqual(window.dockWidgetArea(docks['timeline']), A.BottomDockWidgetArea)
            self.assertIsNotNone(window.centralWidget())
            self.assertEqual(window.dockWidgetArea(docks['project']), A.LeftDockWidgetArea)
            self.assertEqual(window.dockWidgetArea(docks['properties']), A.RightDockWidgetArea)
            self.assertEqual(window.dockWidgetArea(docks['playfield']), A.TopDockWidgetArea)
            self.assertIn(docks['colour'], window.tabifiedDockWidgets(docks['poses']))
            self.assertIn(docks['shapes'], window.tabifiedDockWidgets(docks['poses']))
            for dock in docks.values():
                self.assertEqual(dock.allowedAreas(), A.AllDockWidgetAreas)
                self.assertTrue(dock.features() & W.QDockWidget.DockWidgetFeature.DockWidgetMovable)
                self.assertTrue(dock.features() & W.QDockWidget.DockWidgetFeature.DockWidgetFloatable)
                self.assertLessEqual(dock.widget().minimumSizeHint().width(), 48)
            target = docks['timeline']
            for area in (A.RightDockWidgetArea, A.TopDockWidgetArea, A.BottomDockWidgetArea, A.LeftDockWidgetArea):
                window.addDockWidget(area, target); app.processEvents()
                self.assertEqual(window.dockWidgetArea(target), area)
            window.tabifyDockWidget(docks['playfield'], target)
            self.assertIn(target, window.tabifiedDockWidgets(docks['playfield']))
            target.setFloating(True); app.processEvents()
            self.assertTrue(target.isFloating())
            target.setFloating(False)
            window.addDockWidget(A.RightDockWidgetArea, target)
            app.processEvents()
            before = (window.dockWidgetArea(target), target.widget().minimumSizeHint())
            scene.addRect(0,0,100000,100000)
            scene.setSceneRect(scene.itemsBoundingRect()); app.processEvents()
            self.assertEqual((window.dockWidgetArea(target), target.widget().minimumSizeHint()), before)
        finally:
            window.close()


class FrameEdgeTests(unittest.TestCase):
    def test_outer_edge_targets(self):
        from qt_app import frame_edge_at
        for point, expected in (((0,300),'left'),((799,300),'right'),
                                ((400,0),'top'),((400,599),'bottom'),
                                ((400,300),None),((-1,300),None),((800,300),None),
                                ((23,300),'left'),((24,300),None)):
            with self.subTest(point=point):
                self.assertEqual(frame_edge_at(*point,800,600),expected)

    def test_explicit_frame_attach(self):
        import os
        os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
        try:
            from PySide6 import QtWidgets as W, QtCore as C, QtGui as G
        except ImportError:
            self.skipTest('PySide6 unavailable')
        from qt_app import configure_docking, configure_panel, install_frame_edge_docking
        app=W.QApplication.instance() or W.QApplication([])
        window=W.QMainWindow(); configure_docking(window,W)
        dock=W.QDockWidget('Timeline',window); dock.setObjectName('timeline')
        configure_panel(dock,W,C); dock.setWidget(W.QLabel('Timeline'))
        A=C.Qt.DockWidgetArea
        window.addDockWidget(A.LeftDockWidgetArea,dock)
        controller=install_frame_edge_docking(window,{'timeline':dock},W,C,G)
        try:
            for edge,area in (('top',A.TopDockWidgetArea),('right',A.RightDockWidgetArea),
                              ('bottom',A.BottomDockWidgetArea),('left',A.LeftDockWidgetArea)):
                controller.attach(dock,edge)
                self.assertEqual(window.dockWidgetArea(dock),area)
        finally:
            app.removeEventFilter(controller); window.close()

class QtOuterResizeTests(unittest.TestCase):
    def test_outer_dock_can_grow_and_shrink(self):
        import os
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        try:
            from PySide6 import QtWidgets as W, QtCore as C
        except ImportError:
            self.skipTest('PySide6 unavailable')
        from qt_app import configure_docking, configure_panel, make_dock_content, make_timeline_view
        app = W.QApplication.instance() or W.QApplication([])
        window = W.QMainWindow()
        configure_docking(window, W)
        dock = W.QDockWidget('Timeline', window)
        configure_panel(dock, W, C)
        scene = W.QGraphicsScene(window)
        view = make_timeline_view(scene, W, C)
        dock.setWidget(make_dock_content(view, W, C))
        window.resize(1000, 800)
        window.show()
        try:
            self.assertGreater(window.centralWidget().maximumWidth(), 1000)
            self.assertGreater(window.centralWidget().maximumHeight(), 800)
            scene.addRect(0, 0, 100000, 100000)
            scene.setSceneRect(scene.itemsBoundingRect())
            A, O = C.Qt.DockWidgetArea, C.Qt.Orientation
            for area, orientation in ((A.LeftDockWidgetArea, O.Horizontal),
                                      (A.RightDockWidgetArea, O.Horizontal),
                                      (A.TopDockWidgetArea, O.Vertical),
                                      (A.BottomDockWidgetArea, O.Vertical)):
                with self.subTest(area=area):
                    window.removeDockWidget(dock)
                    window.addDockWidget(area, dock)
                    dock.show(); app.processEvents()
                    window.resizeDocks([dock], [320], orientation)
                    app.processEvents()
                    large = dock.width() if orientation == O.Horizontal else dock.height()
                    window.resizeDocks([dock], [120], orientation)
                    app.processEvents()
                    small = dock.width() if orientation == O.Horizontal else dock.height()
                    self.assertGreater(large-small, 50)
                    self.assertEqual(window.dockWidgetArea(dock), area)
        finally:
            window.close()

class QtProjectParityTests(unittest.TestCase):
    def test_navigator_live_stats_draft_and_legacy(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from qt_app import animation_rows
        from workspace import create_named_animation
        with TemporaryDirectory() as tmp:
            folder=Path(tmp); path=create_named_animation(folder,'Example')
            (folder/'sets').mkdir(); legacy=folder/'sets'/'Old.txt'; legacy.write_text('')
            cache={}; segments=[Segment(duration=132)]
            rows=animation_rows(folder,path,segments,True,cache)
            self.assertEqual(rows[0],(path,'Example *','1','0.13s'))
            self.assertEqual(rows[1][1],'Old (sets/txt)')
            self.assertEqual(animation_rows(folder,None,segments,True,cache)[0][1],'Untitled animation *')
    def test_navigator_cache_invalidation_and_unreadable(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from qt_app import animation_rows
        from workspace import create_named_animation,write_animation
        with TemporaryDirectory() as tmp:
            folder=Path(tmp); path=create_named_animation(folder,'Example'); cache={}
            self.assertEqual(animation_rows(folder,None,[],False,cache)[1][2],'0')
            write_animation(path,[Segment()]); self.assertEqual(animation_rows(folder,None,[],False,cache)[1][2],'1')
            path.write_text('bad'); self.assertEqual(animation_rows(folder,None,[],False,cache)[1][3],'Unreadable')
            path.unlink(); animation_rows(folder,None,[],False,cache); self.assertFalse(cache)
    def test_library_import_preserves_schedule(self):
        from qt_app import import_component_segments
        old=[Segment(duration=132,delaysteps=1),Segment(duration=66,followprevious=True,delaysteps=1)]
        incoming=[Segment(duration=33,delaysteps=1)]
        for mode,at,start in [('append',2,6),('after',1,4),('overlay',2,0),('playhead',2,13)]:
            result,index=import_component_segments(old,incoming,mode,[0],13)
            self.assertEqual(index,at); self.assertEqual(schedule(result)[0][at][2],start)
            self.assertEqual([r[2] for i,r in enumerate(schedule(result)[0]) if i!=at],[0,4])
        self.assertTrue(old[1].followprevious)
        self.assertEqual(import_component_segments(old,incoming,'replace')[0],incoming)
    def test_machine_change_retains_segments_and_portability(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from qt_app import prepare_machine,atomic_project_save,open_preview,ROOT
        from workspace import create_workspace
        with TemporaryDirectory() as tmp:
            folder=create_workspace(tmp); old=Project(segments=[Segment()],machine='Old',light_states={'old':False},comment='keep')
            q,renderer=prepare_machine(old,folder,'New',ROOT/'monitor.yaml',{'output':{'threshold':64}})
            self.assertEqual(q.segments,old.segments); self.assertEqual(q.comment,'keep'); self.assertEqual(q.light_states,{})
            self.assertEqual(q.threshold,64); self.assertEqual(old.machine,'Old'); self.assertFalse(Path(q.monitor).is_absolute())
            atomic_project_save(q,folder/'project.json'); restored,r=open_preview(folder/'project.json')
            self.assertEqual(restored,q); self.assertEqual(len(r.lights),len(renderer.lights))

class SegmentPanelParityTests(unittest.TestCase):
    def test_move_disjoint_selection(self):
        from qt_app import move_selection
        segments=[Segment(name=str(i)) for i in range(5)]
        result,ids=move_selection(segments,[1,3],-1)
        self.assertEqual([s.name for s in result],['1','0','3','2','4'])
        self.assertEqual(ids,[0,2])
        self.assertEqual([s.name for s in segments],list('01234'))
    def test_move_locked_and_boundary(self):
        from qt_app import move_selection
        segments=[Segment(),Segment(locked=True),Segment()]
        self.assertIsNone(move_selection(segments,[0],-1))
        self.assertIsNone(move_selection(segments,[0],1))
        self.assertIsNone(move_selection(segments,[1],1))
    def test_segment_label(self):
        from qt_app import segment_label
        self.assertEqual(segment_label(Segment(name='A',locked=True,active=False)),'A [locked] [off]')

class SegmentPropertiesParityTests(unittest.TestCase):
    def test_timing_units(self):
        from qt_app import timing_value
        self.assertEqual(timing_value('duration',3),99)
        self.assertEqual(timing_value('duration',.1,True),99)
        self.assertEqual(timing_value('delaysteps',.1,True),3)
        self.assertEqual(timing_value('duration',0,True),33)
        self.assertEqual(timing_value('delaysteps',-1),0)
        with self.assertRaises(ValueError): timing_value('duration',float('nan'))

class QtPoseParityTests(unittest.TestCase):
    def test_full_pose_copy_and_swap(self):
        from qt_app import copy_pose_fields
        s=Segment(); s.start['cl_r']=17; s.end['cl_r']=240; s.start['x']=15
        copy_pose_fields(s,0,1,full=True)
        self.assertEqual(s.start,s.end)
        s.end['cl_r']=99
        copy_pose_fields(s,0,1,swap=True,full=True)
        self.assertEqual(s.start['cl_r'],99); self.assertEqual(s.end['cl_r'],17)
    def test_mirror_all_and_single(self):
        from qt_app import mirror_pose_fields
        import copy
        s=Segment(); s.start.update(x=50,rot=30); s.keyframes=[{'time':.4,'pose':dict(s.start)}]
        old=copy.deepcopy(s)
        mirror_pose_fields(s,'x',1)
        self.assertEqual(s.keyframes[0]['pose']['x'],350); self.assertEqual(s.start,old.start)
        mirror_pose_fields(s,'x',1); self.assertEqual(s,old)
        mirror_pose_fields(s,'y'); mirror_pose_fields(s,'y'); self.assertEqual(s,old)
    def test_linked_scale_and_invalid_edit(self):
        from qt_app import edit_linked_scale
        s=Segment(); s.start.update(sc_x=2,sc_y=-3)
        edit_linked_scale(s,0,'sc_x',4,True)
        self.assertEqual((s.start['sc_x'],s.start['sc_y']),(4,-6))
        with self.assertRaises(ValueError): edit_linked_scale(s,0,'sc_x',0,True)
        self.assertEqual((s.start['sc_x'],s.start['sc_y']),(4,-6))
    def test_reverse_and_lock(self):
        from qt_app import reverse_segment_poses, mirror_pose_fields, edit_linked_scale
        s=Segment(); s.start['x']=10; s.end['x']=50; s.keyframes=[{'time':.25,'pose':dict(s.start),'easing':'Linear'}]
        reverse_segment_poses(s)
        self.assertEqual(s.start['x'],50); self.assertEqual(s.keyframes[0]['time'],.75)
        s.locked=True
        for fn,args in [(reverse_segment_poses,()),(mirror_pose_fields,('x',)),(edit_linked_scale,(0,'sc_x',2,True))]:
            with self.assertRaises(ValueError): fn(s,*args)

class QtColourParityTests(unittest.TestCase):
    def test_preset_validation(self):
        from qt_app import valid_colour_presets, BUILTIN_COLOURS
        self.assertEqual(valid_colour_presets({' Custom ':[1,2,3,4],'bad':[0,0,0,256],'bool':[True,0,0,0],'':[1,2,3,4]}),{'Custom':[1,2,3,4]})
        self.assertEqual(BUILTIN_COLOURS['Transparent'],[0,0,0,0])
    def test_rgba_apply_to_intermediate_pose_only(self):
        from qt_app import apply_pose_rgba, COLOUR_KEYS
        s=Segment(); s.keyframes=[{'time':.5,'pose':dict(s.start)}]; old=dict(s.start)
        apply_pose_rgba(s,1,[10,20,30,40]); self.assertEqual([s.keyframes[0]['pose'][k] for k in COLOUR_KEYS],[10,20,30,40]); self.assertEqual(s.start,old); self.assertEqual(s.keyframes[0]['pose']['x'],old['x'])
    def test_rgba_invalid_is_atomic_and_locked(self):
        from qt_app import apply_pose_rgba
        s=Segment(); old=dict(s.start)
        for rgba in ([1,2,3,256],[1,2,3],['1',2,3,4]):
            with self.assertRaises(ValueError): apply_pose_rgba(s,0,rgba)
        self.assertEqual(s.start,old); s.locked=True
        with self.assertRaises(ValueError): apply_pose_rgba(s,0,[1,2,3,4])
        self.assertEqual(s.start,old)

class QtShapeLibraryTests(unittest.TestCase):
    def test_scope_and_precedence(self):
        from qt_app import shape_library_paths
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as d:
            root=Path(d)/'global'; project=Path(d)/'project'
            for folder in (root,project): (folder/'shapes').mkdir(parents=True)
            for folder,name in ((root,'A.png'),(root,'b.png'),(project,'A.png'),(project,'C.png'),(project,'ignore.txt')):
                (folder/'shapes'/name).touch()
            self.assertEqual([n for n,_ in shape_library_paths(root,project)],['A.png','b.png','C.png'])
            self.assertEqual(dict(shape_library_paths(root,project))['A.png'],project/'shapes'/'A.png')
            self.assertEqual([n for n,_ in shape_library_paths(root,project,True)],['A.png','C.png'])
            self.assertEqual(shape_library_paths(root,None,True),[])
    def test_assignment_copies_and_preserves_pose(self):
        from qt_app import assign_shape
        from PIL import Image
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as d:
            root=Path(d); source=root/'shape.png'; Image.new('RGBA',(2,2),'red').save(source)
            project=root/'project'; (project/'shapes').mkdir(parents=True); Image.new('RGBA',(2,2),'blue').save(project/'shapes'/'shape.png')
            s=Segment(); before=dict(s.start); name=assign_shape(s,source,project)
            self.assertNotEqual(name,source.name); self.assertEqual(s.start,before); self.assertEqual(s.image_name,name)
            self.assertEqual((project/'shapes'/name).read_bytes(),source.read_bytes())
            s.locked=True
            with self.assertRaises(ValueError): assign_shape(s,source,project)
    def test_corrupt_shape_leaves_segment_unchanged(self):
        from qt_app import assign_shape
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as d:
            source=Path(d)/'bad.png'; source.write_bytes(b'invalid'); s=Segment(); old=s.image_name
            with self.assertRaises(OSError): assign_shape(s,source,Path(d)/'project')
            self.assertEqual(s.image_name,old); self.assertFalse((Path(d)/'project').exists())

class QtPlayfieldParityTests(unittest.TestCase):
    def test_monitor_geometry_and_visibility(self):
        from engine import LightGeometry
        from qt_app import playfield_lights
        from types import SimpleNamespace
        r=SimpleNamespace(lights={'a':(20,30),'b':(40,50),'c':(60,70)},light_geometry={'a':LightGeometry('TRIANGLE',.1,30)})
        p=Project(groups={'GI':{'lights':['a','b']}},light_states={'b':{'enabled':False},'c':{'visible':False}})
        rows=list(playfield_lights(r,p,[(1,2,3)]*3))
        self.assertEqual([row[0] for row in rows],['a','b'])
        self.assertEqual(len(rows[0][1]),3); self.assertEqual(rows[0][2],(1,2,3)); self.assertIn('GI',rows[0][3]); self.assertIsNone(rows[1][2])
        self.assertTrue(all(row[2] is None for row in playfield_lights(r,p,[(1,2,3)]*3,True)))
    def test_background_manifest_and_invalid_image(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from PIL import Image
        import json
        from qt_app import save_background
        with TemporaryDirectory() as d:
            root=Path(d); project=root/'project'; project.mkdir(); manifest=project/'project.json'; Project(segments=[Segment()]).save(manifest)
            source=root/'board.png'; Image.new('RGB',(5,5),'red').save(source)
            before=json.loads(manifest.read_text()); result=save_background(manifest,source,True,55,80)
            self.assertTrue((project/result['path']).is_file()); after=json.loads(manifest.read_text()); self.assertEqual(after.pop('background'),result); before.pop('background'); self.assertEqual(after,before)
            source.write_text('invalid'); old=manifest.read_bytes()
            with self.assertRaises(OSError): save_background(manifest,source,True,55,80)
            self.assertEqual(manifest.read_bytes(),old)
    def test_pose_shortcut_preserves_flip_and_lock(self):
        from qt_app import shortcut_pose
        s=Segment(); s.start.update(sc_x=-2,sc_y=3); end=dict(s.end); x=s.start['x']; y=s.start['y']; rot=s.start['rot']
        shortcut_pose(s,0,dx=10,dy=-1,scale=2,rotation=5)
        self.assertEqual((s.start['x'],s.start['y'],s.start['rot'],s.start['sc_x'],s.start['sc_y']),(x+10,y-1,rot+5,-4,6)); self.assertEqual(s.end,end)
        s.locked=True; before=dict(s.start)
        with self.assertRaises(ValueError): shortcut_pose(s,0,dx=1)
        self.assertEqual(s.start,before)

class PoseActivationViewportTests(unittest.TestCase):
    def test_workspace_bounds_include_all_keyframes(self):
        import numpy as np
        from qt_app import workspace_bounds, PLAYFIELD_RECT
        class RendererStub:
            def shape(self, name): return np.zeros((50,100,4))
        s=Segment(); s.start.update(x=-4000,y=-3000); s.end.update(x=8000,y=6000)
        s.keyframes=[{'time':.5,'pose':dict(s.start,x=10000,y=-9000)}]
        bounds=workspace_bounds(RendererStub(),[s]); x,y,w,h=bounds
        self.assertLess(x,-4000); self.assertLess(y,-9000)
        self.assertGreater(x+w,10000); self.assertGreater(y+h,6000)
        self.assertEqual(bounds,workspace_bounds(RendererStub(),[s]))
    def test_rotated_pose_hit(self):
        from qt_app import pose_geometry, pose_hit
        s=Segment(); s.start.update(x=100,y=200,rot=90,sc_x=1,sc_y=1)
        g=pose_geometry(s.start,100,40)
        self.assertEqual(pose_hit(g,(100,200),2),(True,False))
        self.assertEqual(pose_hit(g,(120,200),2),(True,True))
        self.assertEqual(pose_hit(g,(150,200),2),(False,False))
    def test_fixed_scene_extent_survives_redraw(self):
        import os
        os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
        try: from PySide6 import QtCore as C, QtWidgets as W
        except ImportError: self.skipTest('PySide6 unavailable')
        from qt_app import make_timeline_view, workspace_bounds, PLAYFIELD_RECT
        app=W.QApplication.instance() or W.QApplication([])
        scene=W.QGraphicsScene(); view=make_timeline_view(scene,W,C)
        view.setAlignment(C.Qt.AlignmentFlag.AlignCenter)
        view.setHorizontalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        view.setVerticalScrollBarPolicy(C.Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        scene.setSceneRect(*workspace_bounds(None,[])); view.resize(420,600); view.show(); app.processEvents()
        view.fitInView(C.QRectF(*PLAYFIELD_RECT),C.Qt.AspectRatioMode.KeepAspectRatio)
        view.centerOn(180,400); app.processEvents()
        before=(view.transform(),view.mapToScene(100,100),scene.sceneRect())
        for x in (-10000,0,10000):
            scene.clear(); scene.addRect(x,200,400,500); app.processEvents()
            self.assertEqual((view.transform(),view.mapToScene(100,100),scene.sceneRect()),before)
        view.close()

class QtPlaybackParityTests(unittest.TestCase):
    def test_clock_skips_and_loops(self):
        from qt_app import playback_tick
        self.assertEqual(playback_tick(4.6,0,10,False,True),(4,4.6,True,False))
        self.assertEqual(playback_tick(12.0,8,10,False,True),(2,2.0,True,False))
        self.assertEqual(playback_tick(12.0,8,10,False,False),(10,10.0,False,False))
    def test_explicit_end_presented_before_loop(self):
        from qt_app import playback_tick
        self.assertEqual(playback_tick(12,3,10,True,True),(9,9.0,True,True))
        self.assertEqual(playback_tick(10,9,10,True,True),(0,0,True,False))
    def test_solo_omits_final_frame(self):
        from engine import frame_count
        p=Project(segments=[Segment()],last_frame='Transparent')
        q=scoped_project(p,'Current segment',0,[0])
        self.assertEqual(q.last_frame,'None')
        self.assertEqual(frame_count(q),schedule(q.segments)[1])
        self.assertEqual(p.last_frame,'Transparent')

class QtTimelineEditingTests(unittest.TestCase):
    def test_rows_include_disabled_and_follow_previous(self):
        from qt_app import timeline_rows
        from engine import STEP_MS
        a=Segment(duration=10*STEP_MS,delaysteps=4)
        b=Segment(active=False,duration=99*STEP_MS)
        c=Segment(duration=3*STEP_MS,followprevious=True,delaysteps=2)
        self.assertEqual([timing for _,timing in timeline_rows([a,b,c])],[(0,3,13),None,(13,14,17)])
    def test_pose_hit_and_edges(self):
        from qt_app import timeline_rows,timeline_hit,TIMELINE_LEFT,TIMELINE_TOP,TIMELINE_ROW
        from engine import STEP_MS
        s=Segment(duration=20*STEP_MS); s.keyframes=[{'time':.5,'pose':dict(s.start)}]
        rows=timeline_rows([s,Segment(active=False)])
        self.assertEqual(timeline_hit(rows,TIMELINE_LEFT+100,TIMELINE_TOP+12,10),(0,'pose',1))
        self.assertEqual(timeline_hit(rows,TIMELINE_LEFT,TIMELINE_TOP+3,10)[1],'left')
        self.assertEqual(timeline_hit(rows,TIMELINE_LEFT+200,TIMELINE_TOP+3,10)[1],'right')
        self.assertEqual(timeline_hit(rows,TIMELINE_LEFT+50,TIMELINE_TOP+12,10)[1],'move')
        self.assertEqual(timeline_hit(rows,20,TIMELINE_TOP+TIMELINE_ROW+12,10),(1,'reorder',None))
        self.assertIsNone(timeline_hit(rows,TIMELINE_LEFT+50,TIMELINE_TOP+TIMELINE_ROW+12,10))
    def test_timing_drag_preserves_delay_and_duration_conventions(self):
        from qt_app import timeline_edit_timing
        from engine import STEP_MS
        timing=(10,13,23)
        self.assertEqual(timeline_edit_timing('move',timing,4,10*STEP_MS,5),(9,10*STEP_MS))
        self.assertEqual(timeline_edit_timing('move',timing,4,10*STEP_MS,-99),(0,10*STEP_MS))
        self.assertEqual(timeline_edit_timing('left',timing,4,10*STEP_MS,99),(13,STEP_MS))
        self.assertEqual(timeline_edit_timing('right',timing,4,10*STEP_MS,-99),(4,STEP_MS))
        self.assertEqual(timeline_edit_timing('move',(0,0,3),1,3*STEP_MS,0),(1,3*STEP_MS))
    def test_reorder_respects_locks(self):
        from qt_app import timeline_reorder
        a,b,c=Segment(name='a'),Segment(name='b'),Segment(name='c')
        self.assertEqual(timeline_reorder([a,b,c],0,2),[b,c,a]); b.locked=True
        self.assertIsNone(timeline_reorder([a,b,c],0,2)); self.assertIsNone(timeline_reorder([a,b,c],1,0))
