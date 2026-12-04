"""Read-only playback of concrete MPF light commands."""
from bisect import bisect_right
from pathlib import Path
import math, re, time
import tkinter as tk
from tkinter import ttk
import yaml
from PIL import ImageTk
from engine import LightGeometry


def seconds(value):
    match = re.fullmatch(r'\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*(ms|s|sec|secs|seconds?)?\s*', str(value), re.I)
    if not match: raise ValueError(f'Unsupported time: {value!r}')
    n = float(match[1]) / (1000 if (match[2] or '').lower() == 'ms' else 1)
    if not math.isfinite(n) or n < 0: raise ValueError(f'Invalid time: {value!r}')
    return n


class Show:
    def __init__(self, path):
        self.path = Path(path)
        text = self.path.read_text(encoding='utf-8-sig')
        match = re.search(r'^\s*#\s*show_version\s*=\s*(\d+)', text, re.M)
        self.version = int(match[1]) if match else None
        if self.version not in (None, 4, 5, 6): raise ValueError('Unsupported show version')
        rows = yaml.load(text, Loader=yaml.BaseLoader) # retain +1 and leading zero RGB
        if not isinstance(rows, list) or not rows: raise ValueError('Expected a nonempty YAML show list')
        self.times=[]; self.states=[]; self.names=set(); self.ignored=set()
        state={}; previous=0.; duration=None
        for i,row in enumerate(rows):
            if not isinstance(row,dict): raise ValueError(f'Invalid show step {i+1}')
            if 'time' in row:
                raw=row['time']; at=seconds(raw)+(previous if raw.strip().startswith('+') else 0)
            elif not i: at=0.
            else: at=previous+(duration if duration is not None else 1.)
            if at<previous or (i and duration is not None and at<previous+duration-1e-9): raise ValueError(f'Conflicting timing at step {i+1}')
            duration=seconds(row['duration']) if 'duration' in row else None
            for key in ('leds','lights'):
                if key not in row: continue
                if not isinstance(row[key],dict): raise ValueError(f'Invalid {key} mapping at step {i+1}')
                for name,value in row[key].items():
                    if not isinstance(value,str) or not re.fullmatch(r'(?:[0-9a-fA-F]{6}|stop)',value,re.I):
                        raise ValueError(f'Unsupported light value for {name}: {value!r}; only RGB hex and stop are supported')
                    self.names.add(name); state[name]=None if value.lower()=='stop' else '#'+value.upper()
            self.ignored.update(set(row)-{'time','duration','leds','lights'})
            self.times.append(at); self.states.append(state.copy()); previous=at
        self.end=previous+(duration if duration is not None else 1.)
        # A zero-duration final command still remains inspectable when paused.
        self.end=max(self.end,1e-9)

    def state_at(self, at):
        i=bisect_right(self.times,at)-1
        return self.states[i] if i>=0 else {}


class ShowPlayer:
    def __init__(self, app, show):
        self.app=app; self.show=show; self.at=0.; self.job=None; self.running=False; self.updating=False
        self.zoom=1.; self.pan=(0.,0.); self.anchor=None
        self.win=tk.Toplevel(app.root); self.win.title('Show player — '+show.path.name); self.win.geometry('850x800'); self.win.minsize(500,400); self.win.transient(app.root)
        self.win.protocol('WM_DELETE_WINDOW',self.close)
        self.speed=tk.StringVar(value='30'); self.loop=tk.BooleanVar(value=app.loop.get()); self.clock=time.monotonic()
        header=ttk.Frame(self.win,padding=6); header.pack(fill='x')
        ttk.Label(header,text=show.path.name+'  •  Read-only show playback').pack(anchor='w')
        missing=show.names-set(app.renderer.lights)
        summary=f'Version {show.version or "unspecified"} • {len(show.times)} steps • {len(show.names)} named lights'
        if missing: summary+=f' • {len(missing)} not in monitor'
        if show.ignored: summary+=' • Ignored: '+', '.join(sorted(show.ignored))
        ttk.Label(header,text=summary,wraplength=800).pack(anchor='w')
        if missing:
            ttk.Button(header,text='Missing lights…',command=self.missing).pack(anchor='w')
        self.missing_names=sorted(missing)
        controls=ttk.Frame(self.win,padding=4); controls.pack(side='bottom',fill='x')
        for label,fn in [('Play / resume',self.play),('Pause',lambda:(self.pause(),self.draw())),('Stop',self.stop),('Previous step',lambda:self.step(-1)),('Next step',lambda:self.step(1)),('Close',self.close)]:
            ttk.Button(controls,text=label,command=fn).pack(side='left',padx=1)
        lower=ttk.Frame(self.win,padding=4); lower.pack(side='bottom',fill='x')
        ttk.Label(lower,text='MPF speed multiplier').pack(side='left'); box=ttk.Combobox(lower,textvariable=self.speed,values=('0.5','1','2','10','15','30','60','120'),width=6); box.pack(side='left'); box.bind('<<ComboboxSelected>>',self.speed_changed); box.bind('<Return>',self.speed_changed); box.bind('<FocusOut>',self.speed_changed)
        self.rate=30.; ttk.Checkbutton(lower,text='Loop',variable=self.loop).pack(side='left'); self.label=ttk.Label(lower); self.label.pack(side='right')
        self.scrub=ttk.Scale(self.win,from_=0,to=show.end,command=self.seek); self.scrub.pack(side='bottom',fill='x',padx=6)
        view=ttk.Frame(self.win); view.pack(fill='x');
        for label,fn in [('Fit',self.fit),('+',lambda:self.zoom_by(1.25)),('−',lambda:self.zoom_by(.8))]: ttk.Button(view,text=label,command=fn).pack(side='left')
        ttk.Label(view,text='Dashed = released / untouched • black = explicitly off').pack(side='left',padx=6)
        self.canvas=tk.Canvas(self.win,bg='#171b22',highlightthickness=0); self.canvas.pack(fill='both',expand=True)
        self.canvas.bind('<Configure>',lambda e:self.draw()); self.canvas.bind('<Control-MouseWheel>',lambda e:self.zoom_by(1.25 if e.delta>0 else .8))
        self.canvas.bind('<Control-Button-4>',lambda e:self.zoom_by(1.25)); self.canvas.bind('<Control-Button-5>',lambda e:self.zoom_by(.8))
        for b in (2,3):
            self.canvas.bind(f'<ButtonPress-{b}>',self.pan_start); self.canvas.bind(f'<B{b}-Motion>',self.pan_move)
        self.win.grab_set(); self.win.after_idle(self.draw)
    def missing(self):
        from tkinter import messagebox
        messagebox.showinfo('Lights not in monitor','\n'.join(self.missing_names),parent=self.win)
    def speed_changed(self,e=None):
        try:
            rate=float(self.speed.get()); assert math.isfinite(rate) and 0<rate<=10000
        except (ValueError,AssertionError): self.speed.set(f'{self.rate:g}'); return
        self.advance(); self.rate=rate; self.draw()
    def advance(self):
        now=time.monotonic()
        if self.running: self.at+=max(0,now-self.clock)*self.rate
        self.clock=now
    def play(self):
        if self.running:return
        if self.at>=self.show.end:self.at=0.
        self.clock=time.monotonic(); self.running=True; self.tick()
    def tick(self):
        self.job=None; self.advance()
        if self.at>=self.show.end:
            if self.loop.get(): self.at%=self.show.end
            else:self.at=self.show.end; self.running=False
        self.draw()
        if self.running:self.job=self.win.after(15,self.tick)
    def pause(self):
        self.advance(); self.at=min(self.at,self.show.end); self.running=False
        if self.job is not None:self.win.after_cancel(self.job); self.job=None
    def stop(self):self.pause(); self.at=0.; self.draw()
    def seek(self,value):
        if not self.updating:self.pause(); self.at=float(value); self.draw()
    def step(self,direction):
        self.pause(); times=sorted(set([0.]+self.show.times)); i=bisect_right(times,self.at+1e-9)-1
        if direction<0 and self.at>times[max(0,i)]+1e-9: i+=1
        self.at=times[max(0,min(len(times)-1,i+direction))]; self.draw()
    def fit(self):self.zoom=1.; self.pan=(0.,0.); self.draw()
    def zoom_by(self,factor):self.zoom=max(1.,min(4.,self.zoom*factor)); self.draw()
    def pan_start(self,e):self.anchor=(e.x,e.y,*self.pan)
    def pan_move(self,e):
        if self.anchor:
            x,y,px,py=self.anchor; self.pan=(px+e.x-x,py+e.y-y); self.draw()
    def draw(self):
        c=self.canvas; w,h=c.winfo_width(),c.winfo_height()
        if w<20 or h<20:return
        c.delete('all'); scale=min((w-20)/350,(h-20)/700)*self.zoom
        px,py=self.pan; ox=(w-350*scale)/2+px; oy=(h-700*scale)/2+py
        c.create_rectangle(ox,oy,ox+350*scale,oy+700*scale,fill='#080b10',outline='#737e8b')
        left,top=max(0,math.ceil(ox)),max(0,math.ceil(oy)); right,bottom=min(w,math.floor(ox+350*scale)),min(h,math.floor(oy+700*scale))
        if right>left and bottom>top:
            bg=self.app.background_region(ox,oy,scale,left,top,right-left,bottom-top)
            if bg is not None:self.photo=ImageTk.PhotoImage(bg); c.create_image(left,top,anchor='nw',image=self.photo)
        state=self.show.state_at(self.at)
        for name,(x,y) in self.app.renderer.lights.items():
            rgb=state.get(name); x=ox+(x-25)*scale; y=oy+(y-50)*scale
            geom=self.app.renderer.light_geometry.get(name,LightGeometry()); points=[v for dx,dy in geom.vertices() for v in (x+dx*scale,y+dy*scale)]
            c.create_polygon(*points,fill=rgb or '',outline='#b2b9c4',dash=() if rgb else (2,3))
        self.updating=True; self.scrub.set(self.at); self.updating=False
        self.label.configure(text=f'{self.at/self.rate:.3f} / {self.show.end/self.rate:.3f} s')
    def close(self):self.pause(); self.win.grab_release(); self.win.destroy()
