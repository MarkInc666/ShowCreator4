"""Modal editor for a segment's ordered effect list."""
import copy
import tkinter as tk
from tkinter import ttk, messagebox
from effects import SPECS, normalize_effect, parameter_specs


def edit_effects(root, effects):
    draft=copy.deepcopy(effects); result=None
    win=tk.Toplevel(root); win.title('Segment effects'); win.transient(root)
    panel=ttk.Frame(win,padding=12); panel.pack(fill='both',expand=True)
    ttk.Label(panel,text='Repeat / Ping-pong remap keyframes; other effects use their own timing ranges.').pack(anchor='w')
    tree=ttk.Treeview(panel,columns=('type','enabled','settings'),show='headings',height=7,selectmode='browse')
    for col,label,width in [('type','Effect',155),('enabled','Enabled',70),('settings','Parameters',520)]:
        tree.heading(col,text=label); tree.column(col,width=width)
    tree.pack(fill='both',expand=True,pady=6)
    kind=tk.StringVar(win,value='Pulse'); enabled=tk.BooleanVar(win,value=True); reversed_var=tk.BooleanVar(win,value=False)
    row=ttk.Frame(panel); row.pack(fill='x')
    ttk.Label(row,text='Effect type').pack(side='left'); picker=ttk.Combobox(row,textvariable=kind,values=list(SPECS),state='readonly',width=25); picker.pack(side='left',padx=5)
    ttk.Checkbutton(row,text='Enabled',variable=enabled).pack(side='left'); ttk.Checkbutton(row,text='Reverse effect time',variable=reversed_var).pack(side='left',padx=6)
    fields=ttk.Frame(panel); fields.pack(fill='x',pady=5); variables={}
    def form(e=None):
        for child in fields.winfo_children(): child.destroy()
        variables.clear()
        for i,(key,label,default,lo,hi) in enumerate(parameter_specs(kind.get())):
            ttk.Label(fields,text=label).grid(row=i,column=0,sticky='w',pady=2)
            var=tk.StringVar(win,value=str(e[key] if e else default)); variables[key]=var
            entry=ttk.Entry(fields,textvariable=var,width=12); entry.grid(row=i,column=1,sticky='w',padx=8); entry.hover_hint=f'{label}: {lo:g} to {hi:g}.'
    def selected(): return int(tree.selection()[0]) if tree.selection() else None
    def refill(index=None):
        tree.delete(*tree.get_children())
        for i,e in enumerate(draft):
            details=', '.join(f'{k}: {e[k]:g}' for k,*_ in parameter_specs(e['type']))
            tree.insert('','end',iid=str(i),values=(e['type'],'Yes' if e['enabled'] else 'No',details+(' (reversed)' if e['reversed'] else '')))
        if index is not None and 0<=index<len(draft): tree.selection_set(str(index)); tree.see(str(index))
    def choose(event=None):
        i=selected()
        if i is None: return
        e=draft[i]; kind.set(e['type']); enabled.set(e['enabled']); reversed_var.set(e['reversed']); form(e)
    def change(action):
        i=selected()
        if action!='add' and i is None: return
        if action in ('add','update'):
            try: e=normalize_effect(dict(type=kind.get(),enabled=enabled.get(),reversed=reversed_var.get(),**{k:v.get() for k,v in variables.items()}))
            except (ValueError,TypeError) as exc: messagebox.showerror('Invalid effect',str(exc),parent=win); return
            if action=='add': draft.append(e); i=len(draft)-1
            else: draft[i]=e
        elif action=='delete': draft.pop(i); i=min(i,len(draft)-1)
        elif action=='duplicate': draft.insert(i+1,copy.deepcopy(draft[i])); i+=1
        elif action=='toggle': draft[i]['enabled']=not draft[i]['enabled']
        refill(i); choose()
    picker.bind('<<ComboboxSelected>>',lambda e:form()); tree.bind('<<TreeviewSelect>>',choose)
    buttons=ttk.Frame(panel); buttons.pack(fill='x',pady=4)
    for label,action in [('Add effect','add'),('Update selected','update'),('Duplicate','duplicate'),('Enable / disable','toggle'),('Delete','delete')]:
        b=ttk.Button(buttons,text=label,command=lambda a=action:change(a)); b.pack(side='left',padx=2); b.hover_hint=label+' in the effect list.'
    ttk.Label(panel,text='Use Add effect or Update selected to apply parameter fields to the list. Preview after closing.').pack(anchor='w',pady=4)
    def accept():
        nonlocal result
        result=draft; win.destroy()
    bottom=ttk.Frame(panel); bottom.pack(fill='x'); ttk.Button(bottom,text='OK',command=accept).pack(side='right'); ttk.Button(bottom,text='Cancel',command=win.destroy).pack(side='right',padx=4)
    form(); refill(0 if draft else None); choose(); win.bind('<Escape>',lambda e:win.destroy()); win.wait_visibility(); win.grab_set(); root.wait_window(win)
    return result
