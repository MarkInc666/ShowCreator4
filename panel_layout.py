"""Local workspace layout model. Panels remain alive when hidden or moved."""
import copy

TITLES={'project':'Project / Animations','segments':'Segments','properties':'Segment Properties','colour':'Colour / Opacity','groups':'Export Groups','playback':'Playback Controls','playfield':'Playfield','timeline':'Timeline'}
DEFAULT_COLUMNS=[['project'],['segments','playback'],['properties'],['colour','groups'],['playfield']]
WIDTHS={'project':205,'segments':225,'properties':510,'colour':220,'groups':190,'playback':225,'playfield':400}
MINIMUM={'project':155,'segments':175,'properties':510,'colour':190,'groups':155,'playback':175,'playfield':180}
HEIGHTS={'project':300,'segments':260,'properties':420,'colour':410,'groups':155,'playback':210,'playfield':400}

class PanelLayout:
    def __init__(self, data=None, project_visible=True):
        data=data if isinstance(data,dict) else {}
        columns=data.get('columns'); keys=list(WIDTHS)
        if (isinstance(columns,list) and columns and all(isinstance(c,list) and c and all(isinstance(k,str) and k in keys for k in c) for c in columns)
                and sorted(k for c in columns for k in c)==sorted(keys)):
            self.columns=copy.deepcopy(columns)
        else: self.columns=copy.deepcopy(DEFAULT_COLUMNS)
        hidden=data.get('hidden')
        self.hidden={k for k in hidden if isinstance(k,str) and k in TITLES} if isinstance(hidden,list) else (set() if project_visible else {'project'})
        self.timeline_top=data.get('timeline_top') is True
        self.widths=self._sizes(data.get('widths'),WIDTHS)
        self.heights=self._sizes(data.get('heights'),HEIGHTS)
    @staticmethod
    def _sizes(data,defaults):
        data=data if isinstance(data,dict) else {}
        return {k:data[k] if type(data.get(k)) is int and 40<=data[k]<=10000 else v for k,v in defaults.items()}
    def move(self,key,where):
        if key=='timeline':
            if where in ('up','down'): self.timeline_top=where=='up'
            return
        i=next(i for i,c in enumerate(self.columns) if key in c); c=self.columns[i]; j=c.index(key)
        if where in ('up','down'):
            n=j+(-1 if where=='up' else 1)
            if 0<=n<len(c): c[j],c[n]=c[n],c[j]
            return
        if where not in ('left','right','stack left','stack right'): return
        d=-1 if where.endswith('left') else 1
        n=i+d
        if where.startswith('stack'):
            if not 0<=n<len(self.columns): return
            self.columns[n].append(key); c.remove(key)
            if not c: self.columns.remove(c)
        elif len(c)==1:
            if 0<=n<len(self.columns): self.columns[i],self.columns[n]=self.columns[n],self.columns[i]
        else:
            c.remove(key); self.columns.insert(i if d<0 else i+1,[key])
    def visible_columns(self):
        return [v for c in self.columns if (v:=[k for k in c if k not in self.hidden])]
    def dump(self):
        return dict(columns=copy.deepcopy(self.columns),hidden=sorted(self.hidden),timeline_top=self.timeline_top,widths=self.widths.copy(),heights=self.heights.copy())

# A split tree keeps every panel in exactly one tab group, including hidden panels.
class DockLayout(PanelLayout):
    def __init__(self,data=None,project_visible=True):
        super().__init__(data,project_visible)
        data=data if isinstance(data,dict) else {}
        try:
            tree=copy.deepcopy(data['dock_tree']); seen=[]
            def check(n,depth=0):
                if depth>16 or not isinstance(n,dict): raise ValueError()
                if 'tabs' in n:
                    if not isinstance(n['tabs'],list) or not n['tabs'] or any(k not in TITLES for k in n['tabs']) or n.get('active') not in n['tabs']: raise ValueError()
                    seen.extend(n['tabs'])
                else:
                    if n['axis'] not in ('x','y') or type(n['ratio']) not in (int,float) or not .01<=n['ratio']<=.99: raise ValueError()
                    check(n['a'],depth+1); check(n['b'],depth+1)
            check(tree)
            if sorted(seen)!=sorted(TITLES): raise ValueError()
            self.tree=tree
        except (KeyError,TypeError,ValueError):
            def chain(nodes,weights,axis):
                if len(nodes)==1:return nodes[0]
                return self.split(axis,weights[0]/sum(weights),nodes[0],chain(nodes[1:],weights[1:],axis))
            cols=[chain([self.leaf(k) for k in c],[self.heights[k] for k in c],'y') for c in self.columns]
            main=chain(cols,[max(self.widths[k] for k in c) for c in self.columns],'x')
            self.tree=self.split('y',.2,self.leaf('timeline'),main) if self.timeline_top else self.split('y',.8,main,self.leaf('timeline'))
    @staticmethod
    def leaf(key): return {'tabs':[key],'active':key}
    @staticmethod
    def split(axis,ratio,a,b): return dict(axis=axis,ratio=ratio,a=a,b=b)
    def leaves(self,n=None):
        n=self.tree if n is None else n
        if 'tabs' in n: yield n
        else:
            yield from self.leaves(n['a']); yield from self.leaves(n['b'])
    def group(self,key): return next(n for n in self.leaves() if key in n['tabs'])
    def active(self,n):
        tabs=[k for k in n['tabs'] if k not in self.hidden]
        return n['active'] if n['active'] in tabs else (tabs[0] if tabs else None)
    def select(self,key): self.group(key)['active']=key
    def dock(self,key,target,zone):
        if key==target or key not in TITLES or target not in TITLES or zone not in ('left','right','top','bottom','center'):return False
        src=self.group(key); dst=self.group(target)
        if src is dst and (zone=='center' or len(src['tabs'])==1):return False
        def remove(n):
            if 'tabs' in n:
                if key in n['tabs']:
                    n['tabs'].remove(key)
                    if not n['tabs']:return None
                    if n['active']==key:n['active']=n['tabs'][0]
                return n
            a,b=remove(n['a']),remove(n['b'])
            if a is None:return b
            if b is None:return a
            n['a'],n['b']=a,b;return n
        self.tree=remove(self.tree); dst=self.group(target)
        if zone=='center':dst['tabs'].append(key);dst['active']=key
        else:
            old=copy.deepcopy(dst); new=self.leaf(key); first=zone in ('left','top');axis='x' if zone in ('left','right') else 'y'
            dst.clear();dst.update(self.split(axis,.5,new if first else old,old if first else new))
        return True
    def dump(self):
        d=super().dump();d['dock_tree']=copy.deepcopy(self.tree);return d
