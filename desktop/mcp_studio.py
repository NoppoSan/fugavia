"""Trusted studio operations. The desktop owns the document, locks and material slots."""
from copy import deepcopy
import re
import numpy as np
import library as lib
import equipment
import studio
from desktop import actions, mcp_edit as edit
from desktop.mcp_history import delta
from desktop.mcp_read import require, Refused

def interval(a):
    start, end = a.get('start'), a.get('end')
    require(lib.number(start, 0, 1e6) and lib.number(end, 0, 1e6) and start < end, '開始拍と終了拍を確認してください。')
    return start, end


def options(t, a, doc, detail=None):
    data = {k:a[k] for k in ('pan','instrument') if k in a}
    if 'name' in a:
        t['name'] = edit.label(a['name'],96)
    if data:
        edit.set_track(doc,t,data,equipment.devices(),detail)
    if 'eq' in a:
        eq = a['eq']
        require(type(eq) is list and len(eq)==3 and all(lib.number(v,-15,15) for v in eq))
        t['eq']=eq
    if 'color' in a:
        require(bool(re.fullmatch('#[a-fA-F0-9]{6}',a['color'])))
        t['color']=a['color']
    if 'mode' in a:
        mode=a['mode']
        require(mode=='midi' or (t['clips'] and (mode=='audio' or (mode=='linked' and t['notes']))))
        if mode!='audio':edit.device(equipment.devices(),t['voice'],'instrument')
        t['mode']=mode
    if 'expressive' in a:
        require(type(a['expressive']) is bool)
        t['expressive']=a['expressive']
    if 'order' in a:
        rows=doc['tracks']
        pos=edit.integer(a['order'],1,len(rows))
        rows.remove(t)
        rows.insert(pos-1,t)


def clips(doc,t,a):
    op=a['action']
    c=next((c for c in t['clips'] if c['id']==a['clip']),None)
    require(c is not None, '指定したクリップがありません。')
    tm=lib.Tempo(doc)
    full=c.get('original',c['start']+c['len'])
    result=dict(clip=c['id'],start=c['at'],end=tm.beat(tm.sec(c['at'])+c['len']))
    if op=='set':
        names={'offset':'start','length':'len','at':'at','gain':'gain','fade_in':'in','fade_out':'out'}
        require(any(k in a for k in names))
        c['original']=full
        for key,field in names.items():
            if key not in a:continue
            lo,hi={'gain':(-96,36),'at':(0,1e6),'length':(.001,86400)}.get(key,(0,86400))
            require(lib.number(a[key],lo,hi))
            c[field]=a[key]
        require(c['start']+c['len']<=full+.002,'録音の長さを超えています。')
        result.update(start=c['at'],end=tm.beat(tm.sec(c['at'])+c['len']))
    elif op in ('split','duplicate'):
        r=deepcopy(c)
        r.update(id=lib.uid(),at=result['end'])
        if op=='split':
            beat=a['beat']
            require(lib.number(beat,0,1e6))
            cut=tm.sec(beat)-tm.sec(c['at'])
            require(.005<=cut<=c['len']-.005,'クリップの途中を指定してください。')
            r.update(at=beat,len=c['len']-cut,original=full)
            r['in']=0
            c.update(len=cut,original=full,out=0)
            if c.get('reverse'):c['start']+=r['len']
            else:r['start']+=cut
        t['clips'].append(r)
        result['clip']=r['id']
    elif op=='reverse':
        c['reverse']=not c.get('reverse',False)
        result['reverse']=c['reverse']
    elif op=='delete':
        t['clips'].remove(c)
        if not t['clips']:t['mode']='midi'
        result['clip']=''
    else:require(False)
    return result


def rack(doc,t,a):
    key=a['device']
    edit.device(equipment.devices(),key,'fx')
    op=a['action']
    if op=='add_region':
        edit.change(doc,'add_effect',dict(track=a['track'],device=key),[])
        idx=len(t['fx'])-1
    else:idx=edit.integer(a.get('slot'),0,len(t.get('fx',[]))-1)
    fx=t['fx']
    require(fx[idx]['device']==key,'スロットとFX名が一致しません。')
    if op in ('earlier','later'):
        dest=edit.integer(idx+(1 if op=='later' else -1),0,len(fx)-1)
        fx.insert(dest,fx.pop(idx))
        idx=dest
    elif op=='whole':fx[idx].pop('range',None)
    elif op in ('region','add_region'):fx[idx]['range']=list(interval(a))
    else:require(False)
    return dict(slot=idx,device=key,range=fx[idx].get('range'))


def quantize(t,a,locks):
    step=a['step']
    require(lib.number(step,.0001,1024))
    old=t['notes']
    if 'indices' in a:
        selected={edit.integer(i,0,len(old)-1) for i in a['indices']}
    else:
        low,high=interval(a)
        selected={i for i,n in enumerate(old) if low<=n[0]<high}
    shifts={}
    tags={}
    for i in sorted(selected):
        before=old[i]
        after=before.copy()
        after[0]=round(round(before[0]/step)*step,9)
        if abs(after[0]-before[0])<1e-9:continue
        require(not locks or any(edit.note_ok(g,t['id'],i,before,after) for g in locks), edit.OUTSIDE)
        if t.get('clips') and t['mode']!='midi':
            require(not locks or any(g['kind']=='whole' and t['id'] in g['tracks'] for g in locks),edit.OUTSIDE)
            for n in (before,after):actions.zone(t,n[0],n[0]+n[1])
        tags[before[0],before[2]]=after[0]
        shifts[i]=after
    require(shifts,'動かす音符がありません。')
    for cue in t.get('phrasing',[]):
        cue[0]=tags.get((cue[0],cue[1]),cue[0])
    indexed=sorted(((i,shifts.get(i,n)) for i,n in enumerate(old)),key=lambda r:r[1][0])
    t['notes']=[n for _,n in indexed]
    return dict(count=len(shifts),start=min(n[0] for n in shifts.values()),end=max(n[0]+n[1] for n in shifts.values())),{i:j for j,(i,n) in enumerate(indexed)}


def part_action(doc,t,a):
    op=a['action']
    if op=='duplicate':
        copy=deepcopy(t)
        copy.update(id=lib.uid(),name=t['name'][:87]+' コピー',mute=True,solo=False)
        for c in copy['clips']:c['id']=lib.uid()
        doc['tracks'].insert(doc['tracks'].index(t)+1,copy)
        return dict(track=copy['id'])
    if op=='reset_gain':t['automation']=[]
    elif op=='overlay':
        s=edit.track_by_id(doc,a['source'])
        require(not t['clips'] and t['notes'] and s['clips'] and not s['notes'])
        t.update(clips=deepcopy(s['clips']),mode='linked',zones=[],mute=False)
        for c in t['clips']:c['id']=lib.uid()
        s.update(mute=True,solo=False)
    elif op=='freeze':
        require(t['notes'])
        edit.device(equipment.devices(),t['voice'],'instrument')
        c=studio.routes('freeze',dict(doc=doc,track=t['id']))
        t.update(clips=[c],mode='linked',zones=[])
        return dict(clip=c['id'])
    elif op=='infer':
        start,end=interval(a)
        require(t['clips'] and lib.Tempo(doc).sec(end)-lib.Tempo(doc).sec(start)<=30)
        edit.playback_devices(doc)
        notes=studio.routes('detect',dict(doc=doc,track=t['id'],a=start,b=end))
        require(len(notes)>0,'推定できる音符がありません。')
        fresh=lib.track(t['name'][:52]+' 音高推定',len(doc['tracks']))
        fresh.update(notes=notes,mute=True,vol=-3)
        doc['tracks'].append(fresh)
        return dict(track=fresh['id'],count=len(notes))
    else:require(False)
    return {}


def change(doc,tool,a,locks):
    op=a.get('action')
    tid=a.get('track')
    mapping=None
    detail={}
    if locks:
        require(not any(g.get('stale') for g in locks),edit.OUTSIDE)
        if tool!='quantize_notes':
            require(any(edit.permits(g,tool,a) for g in locks),edit.OUTSIDE)
            require(op not in ('duplicate','overlay','infer') and 'order' not in a,edit.OUTSIDE)
    if tool=='set_brief':
        brief=doc.setdefault('brief',{})
        old=brief.copy()
        for k,size in [('purpose',260),('keep',320),('avoid',320),('progress',700)]:
            if k in a:
                require(isinstance(a[k],str) and len(a[k])<=size)
                brief[k]=a[k].replace('\r\n','\n').replace('\r','\n').strip()
        if any(brief.get(k)!=old.get(k) for k in ('purpose','keep','avoid')):
            brief['revision']=old.get('revision',0)+1
    elif tool=='set_title':
        doc['title']=edit.label(a['title'],80)
    elif tool=='assign_instrument':
        key=a['instrument']
        edit.device(equipment.devices(),key,'instrument')
        t=edit.track_by_id(doc,tid) if tid else None
        if not t or (not t['notes'] and t['clips']):
            require(not locks,edit.OUTSIDE)
            t=lib.track(studio.inventory()['voices'][key],len(doc['tracks']))
            t['vol']=-3
            doc['tracks'].append(t)
            tid=t['id']
        options(t,dict(a,expressive=True,mode='midi'),doc,detail)
    else:
        master=tid=='master'
        require(not master or tool=='edit_rack' or (tool=='track_options' and set(a)<=set(('track','eq','version'))))
        t=doc if master else edit.track_by_id(doc,tid)
        if tool=='track_options':options(t,a,doc,detail)
        elif tool=='track_action':detail=part_action(doc,t,a)
        elif tool=='edit_clip':detail=clips(doc,t,a)
        elif tool=='edit_rack':detail=rack(doc,t,a)
        elif tool=='quantize_notes':detail,mapping=quantize(t,a,locks)
        else:require(False)
    if tid:detail.setdefault('track',tid)
    return lib.validate(doc),detail,mapping


def prepare(x):
    try:
        a=x['arguments']
        require(type(a.get('version')) is int and a['version']==x['version'],'版が変わりました。')
        original=x['doc']
        doc,result,mapping=change(deepcopy(original),x['tool'],a,[g for g in x['groups'] if g.get('locked')])
        require(doc!=original,'変更はありません。')
        indices={}
        if mapping is not None:
            for i,g in enumerate(x['groups']):
                if g['kind']=='notes' and a['track'] in g['tracks']:
                    indices[str(i)]=[mapping[j] for j in g['indices'] if j in mapping]
        return dict(doc=doc,data=result,indices=indices,inverse=delta(original,doc))
    except Refused as e:return dict(refused=str(e))
    except Exception:return dict(refused='操作できません。パート・範囲・音源と指定した値を確認してください。')

def audio_check(x):
    doc=x['doc']
    edit.playback_devices(doc)
    if 'proposal' in x:edit.playback_devices(x['proposal'])
    return dict(ok=True)


def preview(x):
    from desktop import soundlab
    a=x['arguments']
    doc=x['doc']
    row=edit.track_by_id(doc,a['track']) if 'track' in a else {}
    if a['kind']=='source':
        edit.playback_devices(doc)
        start,end=interval(a)
        return soundlab.process('preview-source',dict(doc=doc,track=a['track'],at=start,end=end))
    key=a.get('instrument',row.get('voice','kit' if a['kind']=='pad' else 'pno'))
    edit.device(equipment.devices(),key,'instrument')
    pitch=edit.integer(a['pitch'],0,127)
    eq=a.get('eq',[0,0,0])
    require(len(eq)==3 and all(lib.number(v,-15,15) for v in eq))
    if a['kind']=='tone':
        return soundlab.process('preview-tone',dict(key=key,pitch=pitch,eq=eq))
    import output_win,engine,time
    velocity=edit.integer(a.get('velocity',85),1,127)
    duration=a.get('duration',.38)
    require(lib.number(duration,.025,3))
    t=lib.track('Preview',voice=key)
    t.update(expressive=True,eq=eq,notes=[[0,duration*2,pitch,velocity,9 if a['kind']=='pad' else 0]])
    if row.get('voice')==key:t['voiceParams']=row.get('voiceParams',{})
    score=lib.create('Preview',120)
    score.update(id=doc['id'],tracks=[t])
    with engine.Mixer(score,devices=edit.playback_devices(score)) as mix:
        audio=mix.render(0,round((duration+.15)*lib.F))[0]
    peak=float(np.max(np.abs(audio)))
    require(peak>1e-6,'このキーに音がありません。')
    sink=output_win.Output()
    try:time.sleep(output_win.write_preview(sink,np.ascontiguousarray(audio*min(1,.28/peak),dtype='f'))/lib.F+.015)
    finally:sink.close()
    return dict(pitch=pitch,velocity=velocity)


def midi_region(doc,start,end):
    # Keep performance controls already in force at the left boundary. Clip
    # held notes at both edges and use the tempo in force at that beat.
    p=deepcopy(doc)
    p['tempo']=[[0,next(v for b,v in reversed(p['tempo']) if b<=start)]]+[[b-start,v] for b,v in p['tempo'] if start<b<end]
    p['markers']=[[b-start,v] for b,v in p.get('markers',[]) if start<=b<end]
    p.pop('conductor',None)
    for t in p['tracks']:
        t['notes']=[[max(0,b-start),min(end,b+d)-max(start,b),n,v,c] for b,d,n,v,c in t['notes'] if b<end and b+d>start]
        t.pop('source',None)
        t.pop('sourceIndex',None)
        for control,rows in t.get('cc',{}).items():
            before=[v for b,v in rows if b<start]
            t['cc'][control]=([[0,before[-1]]] if before else [])+[[b-start,v] for b,v in rows if start<=b<end]
    return p
