"""Direct edits on a private copy. No client-controlled command, path or document."""
from copy import deepcopy
import time

import equipment
import library as lib
from desktop import actions
from desktop.mcp_read import require, Refused, bounded

# Mandatory and optional arguments. Unknown fields are always an error.
FIELDS = {
    'subtract_stem': ('track beat version','gain reference part'),
    'shape_resonance': ('track seconds hz version',''),
    'apply_performance': ('track start end','step pitch velocity gate leap layer velocity_jitter timing_jitter seed'),
    'edit_notes': ('track operations',''),
    'add_track': ('name instrument','volume pan mute'),
    'remove_track': ('track',''),
    'set_track': ('track','name instrument volume pan mute solo curve'),
    'add_effect': ('track device',''),
    'remove_effect': ('track device slot',''),
    'set_device_param': ('track device slot param value',''),
    'set_tempo': ('','bpm meter beat'),
    'set_markers': ('markers',''),
    'new_project': ('title','bpm meter'),
    'play': ('from to',''),
    'stop': ('',''),
    'point_at': ('track start end text','pitch cue'),
}
CONTROLS = {'play','stop','point_at'}
SAFE = {'native','sample','sfz','ir','player','mixer'}
OUTSIDE = '鍵を掛けた範囲の外は編集できません。'


def fields(obj, required, optional=''):
    require(type(obj) is dict and set(required.split()) <= obj.keys()
            and obj.keys() <= set((required+' '+optional).split()))


def label(text, size=80):
    require(type(text) is str and 0 < len(text.strip()) <= size and text.replace('　',' ')==bounded(text.replace('　',' '),size))
    return text.strip()


def integer(n, lo, hi):
    require(type(n) is int and lo <= n <= hi)
    return n


def check_meter(value):
    require(type(value) is list and len(value)==2)
    integer(value[0],1,32)
    require(type(value[1]) is int and value[1] in (1,2,4,8,16,32))
    return value


def track_by_id(doc, tid):
    require(type(tid) is str)
    row = next((t for t in doc['tracks'] if t['id']==tid),None)
    require(row is not None, '指定したパートが見つかりません。')
    return row


def device(db, key, kind):
    require(type(key) is str)
    meta = db.get(key)
    if meta is None and kind=='instrument' and key in actions.VOICES:
        return
    require(meta and meta['kind']==kind and meta['format'] in SAFE,
            '内蔵または登録済みの機材を指定してください。外部プラグインの操作は画面から行います。')


def playback_devices(doc):
    """Only this checked inventory can reach a client-initiated Mixer."""
    db = equipment.devices()
    for row in [doc,*doc['tracks']]:
        for fx in row.get('fx',[]):
            if not fx.get('bypass'):
                device(db,fx['device'],'fx')
        if row is not doc and row['mode']!='audio' and row['voice'] in db:
            device(db,row['voice'],'instrument')
    return {k:v for k,v in db.items() if v['format'] in SAFE}


def note_ok(g, track, index, before, after):
    if track not in g['tracks'] or g['kind'] not in ('whole','range','bars','pitch','notes','marker'):
        return False
    if g['kind']=='notes' and (before is None or index not in g['indices']):
        return False
    low,high = g.get('pitch',(0,127))
    # Both the old and new note must fit the SAME group, including releases.
    return all(g['start']<=n[0]<g['end'] and n[0]+n[1]<=g['end'] and low<=n[2]<=high
               for n in (before,after) if n is not None)


def permits(g, tool, args):
    tid = args.get('track')
    if not tid:
        return False
    if g['kind']=='master':
        return tid=='master'
    if g['kind']=='whole':
        return tid in g['tracks']
    if g['kind']=='gear' and tool=='set_device_param':
        gear = g['gear']
        return ((tid=='master' if gear['master'] else tid in g['tracks'])
                and args['slot']==gear['slot'] and args['device']==gear['device']
                and ('param' not in gear or args['param']==gear['param']))
    return False


def edit_notes(t, ops, locks):
    require(type(ops) is list and 1<=len(ops)<=256, '1回の編集は1～256操作です。')
    old = t['notes']
    changed, added, touched = {}, [], []
    tags={(b,n):row for row in t.get('phrasing',[]) for b,n in [row[:2]]}
    replacements={};released=set()
    attrs = ('beat','duration','pitch','velocity','channel')
    optional = dict(move='beat pitch', resize='duration', velocity='velocity',
                    update='beat duration pitch velocity channel articulation delay intensity',delete='')
    for op in ops:
        require(type(op) is dict and type(op.get('op')) is str)
        kind = op['op']
        if kind=='add':
            fields(op,'op beat duration pitch','velocity channel articulation delay intensity')
            index, before = None,None
            after = [op['beat'],op['duration'],op['pitch'],op.get('velocity',96),op.get('channel',t.get('channel',0))]
            added.append(after)
        else:
            require(kind in optional)
            fields(op,'op index',optional[kind])
            index = integer(op['index'],0,len(old)-1)
            require(index not in changed, '同じ音符への変更は update で一つにまとめてください。')
            before = old[index]
            after = None if kind=='delete' else [op.get(k,v) for k,v in zip(attrs,before)]
            require(after!=before or {'articulation','delay','intensity'} & op.keys())
            changed[index] = after
        if after is not None:
            a,d,k,v,c = after
            require(lib.number(a,0,1e6) and lib.number(d,.000001,1e5) and a+d<=1e6)
            integer(k,0,127);integer(v,1,127);integer(c,0,15)
        oldkey=(before[0],before[2]) if before else None
        if oldkey in tags:released.add(oldkey)
        if after and (oldkey in tags or {'articulation','delay','intensity'} & op.keys()):
            from desktop.live_voice import ART,VOWELS
            import re
            oldrow=tags.get(oldkey,[0,0,'',0,1,0])
            style=op.get('articulation',oldrow[2])
            delay=op.get('delay',oldrow[3]);gain=op.get('intensity',oldrow[4])
            require(type(style) is str and lib.number(delay,-500,500) and lib.number(gain,0,5))
            if 'articulation' in op:
                require(t['voice'].startswith('live_'))
                if t['voice']=='live_lyric':
                    require(style=='' or re.fullmatch('[a-z]{1,12}',style))
                    if style:
                        from desktop.orchestra.cantus import syllable
                        require(syllable(style)==style,'対応するイタリア語音節を指定してください。')
                elif t['voice'].startswith('live_pack_'):
                    require(not style or re.fullmatch('[a-z][a-z_]{0,23}',style))
                else:require(style in ART+VOWELS+('','swell','link','sing','arc','pick'))
            replacements[a,k]=[a,k,style,delay,gain,oldrow[5]]
        require(not locks or any(note_ok(g,t['id'],index,before,after) for g in locks), OUTSIDE)
        touched.extend(n for n in (before,after) if n is not None)
    a,b = min(n[0] for n in touched),max(n[0]+n[1] for n in touched)
    require(b-a<=1024 and all(n[0]<b-.00001 for n in touched),'変更範囲は1024拍以内です。')
    indexed = [(i,changed.get(i,n)) for i,n in enumerate(old) if changed.get(i,n) is not None]
    indexed.extend((None,n) for n in added)
    # Preserve unrelated order when a user has deliberately left a part unsorted.
    if all(a[0]<=b[0] for a,b in zip(old,old[1:])):
        indexed.sort(key=lambda pair:pair[1][0])
    t['notes'] = [n for _,n in indexed]
    if tags or replacements:
        for key in released:tags.pop(key,None)
        tags.update(replacements)
        t['phrasing']=sorted(tags.values(),key=lambda x:(x[0],x[1]))
    # A locked range must not expand the editor's audio/MIDI crossfade into other beats.
    if t['clips'] and t['mode']!='midi':
        require(not locks or any(g['kind']=='whole' and t['id'] in g['tracks'] for g in locks), OUTSIDE)
        for n in touched:
            actions.zone(t,n[0],n[0]+n[1])
    return dict(start=a,end=b,count=len(ops)), {i:j for j,(i,n) in enumerate(indexed) if i is not None}


def performance(t, a, locks):
    """Expand a bounded gesture and submit once to the ordinary note validator."""
    import random, math
    left, right = a['start'], a['end']
    require(lib.number(left,0,1e6) and lib.number(right,left,1e6) and 0<right-left<=1024)
    rand=random.Random(integer(a.get('seed',0),0,2147483647))
    spread=integer(a.get('velocity_jitter',0),0,126)
    shift=a.get('timing_jitter',0)
    require(lib.number(shift,0,.5))
    leap=integer(a.get('leap',0),-96,96)
    layer=integer(a.get('layer',0),-96,96)
    step=a.get('step')
    gate=a.get('gate',.8)
    require(lib.number(gate,.01,1))
    if step is not None:
        require(lib.number(step,1/128,64) and 'pitch' in a)
        count=math.ceil((right-left)/step-1e-10)
        require(1<=count*(1+bool(layer))<=256,'連打は重ね弾き込みで256音までです。')
        events=[(None,[left+i*step,gate*step,integer(a['pitch'],0,127),
                       integer(a.get('velocity',96),1,127),t.get('channel',0)]) for i in range(count)]
    else:
        require(not {'gate','pitch','velocity'} & a.keys())
        events=[(i,n) for i,n in enumerate(t['notes']) if left<=n[0] and n[0]+n[1]<=right]
        require(0<len(events)<=256,'範囲内の音符を選ぶか step と pitch を指定してください。')
    ops=[]
    for j,(index,original) in enumerate(events):
        beat,d,k,v,c=original
        beat=max(left,min(right-min(d,right-left),beat+rand.uniform(-shift,shift))) if shift else beat
        d=min(d,right-beat) if index is None or shift else d
        k+=leap if j%2 else 0
        v=max(1,min(127,v+rand.randint(-spread,spread)))
        for offset in ([0,layer] if layer else [0]):
            if offset and locks:
                require(any(note_ok(g,t['id'],index,original,[beat,d,k+offset,v,c]) for g in locks),OUTSIDE)
            op=dict(op='add',beat=beat,duration=d,pitch=k+offset,velocity=v,channel=c)
            if index is not None and not offset:
                if original==[beat,d,k,v,c]:continue
                op.update(op='update',index=index)
            ops.append(op)
    return edit_notes(t,ops,locks)


def controls(doc, row, changes):
    master = row is doc
    for c in changes:
        c.update(target='master' if master else 'track')
        c.setdefault('device','')
        c.setdefault('slot',-1)
        c.setdefault('value',0)
    require(all(not (master and c['action'] in ('voice','pan','tone')) and not c.get('range')
                for c in changes))
    actions.controls(doc,row,0,0,changes)


def set_track(doc, t, args, db, detail=None):
    changes=[]
    if 'curve' in args:
        points=args['curve']
        require(type(points) is list and len(points)<=512)
        for point in points:
            fields(point,'beat gain')
            require(lib.number(point['beat'],0,1e6) and lib.number(point['gain'],-96,24))
        t['faderCurve']=[[pt['beat'],pt['gain']] for pt in points]
    if t is doc:
        require(set(args)<=set(('track','curve','volume','version')))
        if 'volume' in args:
            require(lib.number(args['volume'],-48,6))
            t['master']=args['volume']
        return
    if 'solo' in args:
        require(type(args['solo']) is bool)
        t['solo']=args['solo']
    if 'instrument' in args:
        device(db,args['instrument'],'instrument')
        if actions.needs_guitar_amp(t,args['instrument']):
            require(len(t.get('fx',()))<24,'アンプを追加するためにFXを1台外してください。')
            if detail is not None:
                detail.update(ampAdded=True, message='ギターアンプを追加しました。FXから外せます。')
        changes.append(dict(action='voice',device=args['instrument']))
    if 'name' in args:
        t['name']=label(args['name'],62)
    if 'volume' in args:
        require(lib.number(args['volume'],-48,6))
        changes.append(dict(action='level',value=args['volume']))
    if 'pan' in args:
        require(lib.number(args['pan'],-1,1))
        changes.append(dict(action='pan',value=args['pan']))
    if 'mute' in args:
        require(type(args['mute']) is bool)
        t['mute']=args['mute']
    if changes:
        controls(doc,t,changes)


def change(doc, tool, args, locks, slots=None):
    if locks:
        require(not any(g.get('stale') for g in locks),'鍵の範囲を画面で選び直してください。')
        if tool not in ('edit_notes','apply_performance'):
            require(any(permits(g,tool,args) for g in locks),OUTSIDE)
    detail={}
    mapping=None
    tid = args.get('track')
    if tool in ('subtract_stem','shape_resonance'):
        from desktop import part_work
        fn=part_work.subtract if tool=='subtract_stem' else part_work.instrument
        detail=fn(doc,track_by_id(doc,tid),args,slots or {})
    elif tool=='new_project':
        require(lib.number(args.get('bpm',120),5,900))
        doc=lib.create(label(args['title']),args.get('bpm',120),check_meter(args.get('meter',[4,4])))
    elif tool=='set_tempo':
        require('bpm' in args or ('meter' in args and 'beat' not in args))
        if 'bpm' in args:
            at=args.get('beat',0)
            require(lib.number(at,0,1e6) and lib.number(args['bpm'],5,900))
            doc['tempo']=sorted([e for e in doc['tempo'] if e[0]!=at]+[[at,args['bpm']]])
        if 'meter' in args:
            doc['meter']=check_meter(args['meter'])
    elif tool=='set_markers':
        markers=args['markers']
        require(type(markers) is list and len(markers)<=256)
        out=[]
        for item in markers:
            fields(item,'beat name')
            require(lib.number(item['beat'],0,1e6) and (not out or out[-1][0]<item['beat']))
            out.append([item['beat'],label(item['name'])])
        doc['markers']=out
    elif tool=='add_track':
        t=lib.track(label(args['name'],62),len(doc['tracks']))
        set_track(doc,t,args,equipment.devices(),detail)
        doc['tracks'].append(t)
        tid=t['id']
    elif tool=='remove_track':
        doc['tracks'].remove(track_by_id(doc,tid))
    elif tool=='apply_performance':
        detail,mapping=performance(track_by_id(doc,tid),args,locks)
    elif tool=='edit_notes':
        detail,mapping=edit_notes(track_by_id(doc,tid),args['operations'],locks)
    elif tool=='set_track':
        set_track(doc,doc if tid=='master' else track_by_id(doc,tid),args,equipment.devices(),detail)
    else:
        require(tool in ('add_effect','remove_effect','set_device_param'))
        t=doc if tid=='master' else track_by_id(doc,tid)
        key=args['device']
        slot=integer(args.get('slot',0),-1,23)
        tone=slot==-1
        require(not tone or (tool=='set_device_param' and t is not doc))
        db=equipment.devices()
        device(db,key,'instrument' if tone else 'fx')
        if tool=='add_effect':
            c=dict(action='insert',device=key,range=False)
        else:
            require(t['voice']==key if tone else
                    (slot<len(t.get('fx',[])) and t['fx'][slot]['device']==key))
            if tool=='set_device_param':
                require(key in db and type(args['param']) is str)
                if args['param']=='bypass' and not tone:
                    require(lib.number(args['value'],0,1) and args['value'] in (0,1))
                    c=dict(action='bypass',device=key,slot=slot,value=args['value'])
                else:
                    equipment.check_params(db[key],{args['param']:args['value']})
                    c=dict(action='tone' if tone else 'set',device=key,slot=slot,param=args['param'],value=args['value'])
            else:
                c=dict(action='remove',device=key,slot=slot)
        controls(doc,t,[c])
    if tid:
        detail['track']=tid
    return lib.validate(doc),detail,mapping


def control(doc, tool, a):
    if tool=='play':
        start,end=a['from'],a['to']
        require(lib.number(start,0,1e6) and lib.number(end,0,1e6) and end>start)
        tm=lib.Tempo(doc)
        require(0<tm.sec(end)-tm.sec(start)<=600 and tm.sec(start)<lib.duration(doc))
        playback_devices(doc)
    if tool=='point_at':
        track_by_id(doc,a['track'])
        require(lib.number(a['start'],0,1e6) and lib.number(a['end'],0,1e6) and a['end']>a['start'])
        label(a['text'],100)
        require(type(a.get('cue',False)) is bool)
        if 'pitch' in a:
            integer(a['pitch'],0,127)
    return dict(data=a)


def prepare(x):
    """Validate a snapshot. The only accepted fields from the wire are arguments."""
    try:
        started=time.monotonic()
        tool,doc,args=x['tool'],x['doc'],x['arguments']
        require(tool in FIELDS)
        need,extra=FIELDS[tool]
        fields(args,need,extra+' version')
        if 'version' in args:
            require(type(args['version']) is int and args['version']==x['version'],'版が変わりました。読み直してください。')
        if tool in CONTROLS:
            return control(doc,tool,args)
        locks=[g for g in x['groups'] if g.get('locked')]
        updated,result,mapping=change(deepcopy(doc),tool,args,locks,x.get('slots'))
        require(updated!=doc,'変更はありません。')
        require(time.monotonic()-started<(42 if tool=='subtract_stem' else 7),'処理時間を超えました。')
        indices={}
        if mapping is not None:
            for i,g in enumerate(x['groups']):
                if g['kind']=='notes' and args['track'] in g['tracks']:
                    indices[str(i)] = [mapping[j] for j in g['indices'] if j in mapping]
        from desktop.mcp_history import delta
        return dict(doc=updated,data=result,indices=indices,
                    inverse=delta(doc,updated) if tool!='new_project' else [])
    except Refused as e:
        return dict(refused=str(e))
    except Exception:
        return dict(refused='操作できません。音符、機材、指定した値の範囲を確認してください。')
