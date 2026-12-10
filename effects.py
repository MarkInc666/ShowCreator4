"""Non-destructive segment effects, evaluated in normalized segment time."""
import math
import colorsys

# Parameter name, label, default, minimum, maximum.
SPECS = {
    'Repeat': [('passes','Number of passes',2,1,1000)],
    'Ping-pong': [('passes','Number of passes (one direction each)',2,1,1000)],
    'Pulse': [('cycles','Cycles',3,0.01,1000),('minimum','Minimum opacity (%)',20,0,100),('maximum','Maximum opacity (%)',100,0,100)],
    'Flash': [('cycles','Cycles',3,0.01,1000),('duty','On time (%)',50,0,100)],
    'Spin': [('turns','Revolutions (+ clockwise, − counterclockwise)',1,-1000,1000)],
    'Colour cycle': [('turns','Hue cycles (+ forward, − backward)',1,-1000,1000),('hue','Starting hue (degrees)',0,0,360),('saturation','Saturation (%)',100,0,100)],
    'Horizontal oscillation': [('cycles','Cycles',2,0.01,1000),('distance','Maximum X offset (playfield units)',50,0,10000)],
    'Vertical oscillation': [('cycles','Cycles',2,0.01,1000),('distance','Maximum Y offset (playfield units)',50,0,10000)],
    'Circular movement': [('turns','Revolutions (+ clockwise, − counterclockwise)',1,-1000,1000),('radius','Radius (playfield units)',50,0,10000)],
    'Wiggle': [('cycles','Cycles',3,0.01,1000),('angle','Maximum rotation offset (degrees)',30,0,3600)],
    'Scale pulse': [('cycles','Cycles',2,0.01,1000),('minimum','Minimum scale (%)',80,0,1000),('maximum','Maximum scale (%)',120,0,1000)],
}


TIME_EFFECTS = ('Repeat', 'Ping-pong')
RANGE_SPECS = [('range_start','Start (% of segment)',0,0,100),
               ('range_end','End (% of segment)',100,0,100)]
PHASE_SPEC = ('phase','Phase offset (degrees)',0,-3600,3600)


def parameter_specs(kind):
    return SPECS[kind] + RANGE_SPECS + ([] if kind in TIME_EFFECTS else [PHASE_SPEC])


def normalize_effect(effect):
    if not isinstance(effect,dict) or effect.get('type') not in SPECS:
        raise ValueError('Unknown procedural effect')
    kind=effect['type']
    result=dict(type=kind,enabled=bool(effect.get('enabled',True)),reversed=bool(effect.get('reversed',False)))
    for key,label,default,low,high in parameter_specs(kind):
        value=float(effect.get(key,default))
        if not math.isfinite(value) or not low<=value<=high:
            raise ValueError(f'{label} must be between {low:g} and {high:g}')
        result[key]=value
    if result.get('minimum',0)>result.get('maximum',float('inf')):
        raise ValueError('Minimum cannot exceed maximum')
    if result['range_start'] >= result['range_end']:
        raise ValueError('Effect start must be before effect end')
    if kind in TIME_EFFECTS and not result['passes'].is_integer():
        raise ValueError('Number of passes must be a whole number')
    return result


def effect_window(e,t):
    """Return local normalized time or None outside the active range."""
    q=1-t if e['reversed'] else t
    lo=e['range_start']/100; hi=e['range_end']/100
    # Tolerate round-off at mirrored boundaries.
    if q<lo-1e-12 or q>hi+1e-12: return None
    return max(0.,min(1.,(q-lo)/(hi-lo)))


def remap_pose_time(effects,t):
    """Repeat a keyframe interval without changing segment length or effect clocks."""
    t=max(0.,min(1.,t))
    for e in effects:
        if not e['enabled'] or e['type'] not in TIME_EFFECTS: continue
        u=effect_window(e,t)
        if u is None: continue
        n=int(e['passes']); pos=u*n
        # Each pass ends at its endpoint; the following sample begins the next pass.
        if pos>0 and abs(pos-round(pos))<1e-12:
            index=min(n-1,round(pos)-1); fraction=1.
        else:
            index=min(n-1,int(pos)); fraction=pos-index
        if e['type']=='Ping-pong' and index%2: fraction=1-fraction
        q=(e['range_start']+(e['range_end']-e['range_start'])*fraction)/100
        t=1-q if e['reversed'] else q
    return t


def apply_effects(pose,effects,t):
    """Apply ordered effects to a copy; never change the underlying keyframes."""
    p=dict(pose)
    t=max(0.,min(1.,t))
    for e in effects:
        if not e['enabled'] or e['type'] in TIME_EFFECTS: continue
        u=effect_window(e,t)
        if u is None: continue
        phase_offset=e['phase']/360
        kind=e['type']
        if kind=='Spin':
            p['rot']+=360*(e['turns']*u+phase_offset)
        elif kind=='Flash':
            phase=(u*e['cycles']+phase_offset)%1
            p['cl_a']*=float(phase<e['duty']/100)
        elif kind=='Colour cycle':
            value=max(0.,min(1.,max(p[k] for k in ('cl_r','cl_g','cl_b'))/255))
            rgb=colorsys.hsv_to_rgb((e['hue']/360+e['turns']*u+phase_offset)%1,e['saturation']/100,value)
            for k,v in zip(('cl_r','cl_g','cl_b'),rgb): p[k]=255*v
        elif kind in ('Horizontal oscillation','Vertical oscillation'):
            axis='x' if kind=='Horizontal oscillation' else 'y'
            p[axis]+=e['distance']*math.sin(math.tau*(u*e['cycles']+phase_offset))
        elif kind=='Circular movement':
            angle=math.tau*(u*e['turns']+phase_offset)
            p['x']+=e['radius']*math.cos(angle)
            p['y']+=e['radius']*math.sin(angle)
        elif kind=='Wiggle':
            p['rot']+=e['angle']*math.sin(math.tau*(u*e['cycles']+phase_offset))
        else:
            wave=(1+math.cos(math.tau*(u*e['cycles']+phase_offset)))/2
            factor=(e['minimum']+(e['maximum']-e['minimum'])*wave)/100
            if kind=='Pulse': p['cl_a']*=factor
            elif kind=='Scale pulse':
                p['sc_x']*=factor; p['sc_y']*=factor
    return p
