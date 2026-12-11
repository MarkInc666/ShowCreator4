"""Docking surface using a common widget parent, avoiding Tk reparenting/stacking issues."""
import tkinter as tk
from panel_layout import TITLES

class DockSurface:
    GAP=6
    TAB=27
    BAR_BG="#355778"
    BAR_FG="#ffffff"
    ACTIVE_TAB="#527ca5"
    def __init__(self,host,editor):
        self.host=host; self.editor=editor;self.bars=[];self.sashes=[];self.rects=[];self.split_rects=[];self.drag=None;self.pending=None;self.resize_drag=None
        self.indicator=tk.Frame(host,bg='#367ac4',highlightbackground='#a8d5ff',highlightthickness=2)
        host.bind('<Configure>',lambda e:self.queue())
        # Toplevel fallback receives events routed to another child by Tk/Windows.
        top=host.winfo_toplevel()
        top.bind('<B1-Motion>',self.motion,add='+')
        top.bind('<ButtonRelease-1>',self.release,add='+')
        top.bind('<Escape>',self.escape,add='+')
        self.drag_widget=None; self.deferred_render=False
    @property
    def model(self):return self.editor.panel_layout
    def queue(self):
        if self.pending is None:self.pending=self.host.after_idle(self.render)
    def bind_drag(self,w,key):
        w.configure(cursor='fleur')
        w.bind('<ButtonPress-1>',lambda e:self.press(e,key));w.bind('<B1-Motion>',self.motion);w.bind('<ButtonRelease-1>',self.release)
        w.bind('<Escape>',self.escape)
    def press(self,e,key):
        self.cancel()
        self.drag=(key,e.x_root,e.y_root,False);self.drag_widget=e.widget
        self.editor.hover_help.dismiss()
        e.widget.focus_set()
        try: e.widget.grab_set()
        except tk.TclError: pass
        return 'break'
    def target(self,x,y,key):
        x-=self.host.winfo_rootx();y-=self.host.winfo_rooty()
        for n,rx,ry,w,h in self.rects:
            if rx<=x<rx+w and ry<=y<ry+h:
                target=self.model.active(n)
                if target==key:target=next((k for k in n['tabs'] if k!=key and k not in self.model.hidden),key)
                if target==key:return None
                u=(x-rx)/max(w,1);v=(y-ry)/max(h,1)
                edge,dist=min([('left',u),('right',1-u),('top',v),('bottom',1-v)],key=lambda t:t[1])
                zone=edge if dist<.25 else 'center'
                return target,zone,(rx,ry,w,h)
        return None
    def motion(self,e):
        if not self.drag:return
        key,x,y,moved=self.drag
        if not moved and abs(e.x_root-x)+abs(e.y_root-y)<8:return 'break'
        self.drag=(key,x,y,True); hit=self.target(e.x_root,e.y_root,key)
        if not hit:self.indicator.place_forget();return 'break'
        _,z,(x,y,w,h)=hit
        if z=='left':w=max(8,w//4)
        elif z=='right':x+=w*3//4;w-=w*3//4
        elif z=='top':h=max(8,h//4)
        elif z=='bottom':y+=h*3//4;h-=h*3//4
        else:x+=w//4;y+=h//4;w=max(8,w//2);h=max(8,h//2)
        self.indicator.place(x=x,y=y,width=w,height=h);self.indicator.lift()
        return 'break'
    def release(self,e):
        if not self.drag:return
        key,x,y,moved=self.drag
        moved=moved or abs(e.x_root-x)+abs(e.y_root-y)>=8
        hit=self.target(e.x_root,e.y_root,key) if moved else None
        self.cancel()
        if hit and self.model.dock(key,hit[0],hit[1]):
            self.editor.timeline_manual=True;self.editor.rebuild_panels(capture=False)
        elif not moved and self.model.group(key)['active']!=key:
            self.model.select(key);self.render()
        return 'break'
    def escape(self,e=None):
        if self.drag:
            self.cancel();return 'break'
    def cancel(self):
        widget=self.drag_widget;self.drag_widget=None;self.drag=None
        if widget is not None:
            try:
                if widget.grab_current()==widget:widget.grab_release()
            except tk.TclError:pass
        self.indicator.place_forget()
        if self.deferred_render:
            self.deferred_render=False;self.queue()
    def visible(self,n):
        return bool(self.model.active(n)) if 'tabs' in n else self.visible(n['a']) or self.visible(n['b'])
    def render(self):
        if self.pending is not None:
            self.host.after_cancel(self.pending);self.pending=None
        if self.drag is not None:
            self.deferred_render=True;return
        for b in self.bars+self.sashes:b.destroy()
        self.bars=[];self.sashes=[];self.rects=[];self.split_rects=[]
        for p in self.editor.panel_widgets.values():p.place_forget()
        self.editor.panel_columns=[]
        def visit(n,x,y,w,h):
            if w<1 or h<1:return
            if 'tabs' in n:
                key=self.model.active(n)
                if not key:return
                self.rects.append((n,x,y,w,h));tabs=[k for k in n['tabs'] if k not in self.model.hidden]
                if len(tabs)>1:
                    bar=tk.Frame(self.host,bg=self.BAR_BG);bar.place(x=x,y=y,width=w,height=self.TAB);self.bars.append(bar)
                    # Equal-width tabs truncate naturally in narrow groups.
                    for i,k in enumerate(tabs):
                        tab=tk.Label(bar,text=TITLES[k],anchor='center',bg=self.ACTIVE_TAB if k==key else self.BAR_BG,fg=self.BAR_FG,relief='sunken' if k==key else 'raised',padx=2,pady=2)
                        tab.place(relx=i/len(tabs),relwidth=1/len(tabs),relheight=1);self.bind_drag(tab,k)
                    y+=self.TAB;h-=self.TAB
                p=self.editor.panel_widgets[key];p.place(x=x,y=y,width=max(1,w),height=max(1,h));p.lift();self.editor.panel_columns.append((self.host,[key]));return
            a,b=n['a'],n['b'];va,vb=self.visible(a),self.visible(b)
            if not va or not vb:
                if va or vb:visit(a if va else b,x,y,w,h)
                return
            axis=n['axis'];length=w if axis=='x' else h;available=max(2,length-self.GAP);minimum=min(65,available//2)
            pos=max(minimum,min(available-minimum,round(available*n['ratio'])))
            self.split_rects.append((n,x,y,w,h))
            sash=tk.Frame(self.host,bg='#9ca3af',cursor='sb_h_double_arrow' if axis=='x' else 'sb_v_double_arrow')
            self.sashes.append(sash)
            if axis=='x':
                visit(a,x,y,pos,h);visit(b,x+pos+self.GAP,y,available-pos,h);sash.place(x=x+pos,y=y,width=self.GAP,height=h)
            else:
                visit(a,x,y,w,pos);visit(b,x,y+pos+self.GAP,w,available-pos);sash.place(x=x,y=y+pos,width=w,height=self.GAP)
            sash.lift();sash.bind('<ButtonPress-1>',lambda e,n=n,axis=axis,pos=pos,av=available:self.start_resize(e,n,axis,pos,av));sash.bind('<B1-Motion>',self.resize);sash.bind('<ButtonRelease-1>',self.end_resize)
        visit(self.model.tree,0,0,self.host.winfo_width(),self.host.winfo_height())
    def start_resize(self,e,n,axis,pos,av):self.resize_drag=(n,axis,e.x_root if axis=='x' else e.y_root,pos,av)
    def resize(self,e):
        if not self.resize_drag:return
        n,axis,start,pos,av=self.resize_drag;delta=(e.x_root if axis=='x' else e.y_root)-start
        n['ratio']=max(.01,min(.99,(pos+delta)/av));self.editor.timeline_manual=True
        # Show the proposed splitter position without remapping live controls mid-drag.
        rect=next((r for r in self.split_rects if r[0] is n),None)
        if rect:
            _,x,y,w,h=rect; minimum=min(65,av//2); offset=max(minimum,min(av-minimum,round(av*n['ratio'])))
            if axis=='x':self.indicator.place(x=x+offset,y=y,width=self.GAP,height=h)
            else:self.indicator.place(x=x,y=y+offset,width=w,height=self.GAP)
            self.indicator.lift()
    def end_resize(self,e):
        self.resize(e);self.resize_drag=None;self.indicator.place_forget();self.render()
    def fit_timeline(self,wanted):
        leaf=self.model.group('timeline')
        if self.model.active(leaf)!='timeline' or len(leaf['tabs'])>1:return
        for n,x,y,w,h in self.split_rects:
            if n['axis']=='y' and (n['a'] is leaf or n['b'] is leaf):
                fraction=max(.05,min(.9,wanted/max(1,h-self.GAP)))
                n['ratio']=fraction if n['a'] is leaf else 1-fraction;self.render();break
