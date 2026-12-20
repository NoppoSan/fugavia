"""Local migration of MIDI and desk settings. This importer only accepts data."""
from pathlib import Path
import math, time, json, sys
import library as lib
from library import F, np, must
from desktop import songfile, live_voice
import equipment
def instrument(t,r):
    k=r['ins']
    p={}
    if k=='lyric':
        p.update(singer={'third':3,'second':2,'altotext':2}.get(r['key'],0),steps=18,vowel=0)
    elif k!='bourdon':
        p.update(players=r['layers'],timing=1.7 if k in live_voice.PERC else 4,
                 spread=1.6 if r['role']==1 else 2.64)
        if r['role']==1:p.update(bow=100)
        if r['role']==3:p.update(bow={'vc':76,'bass':49,'vln':78,'horn':65,'solo':61,'oboe':41,'flute':43}.get(k,0))
    t.update(voice='live_'+k,voiceParams=p,phrasing=r['cues'],faderCurve=r['ride'])
    live_voice.validate(t)
def converted(doc,spec):
    for t in doc['tracks']:
        r=spec[t['id']]
        must(r['notes']==len(t['notes']) and r['name']==t['name'] and t['mode']=='midi' and not t['clips'])
        instrument(t,r)
        yield t,r
def warm(source,settings):
    import zipfile
    spec=lib.load(settings)
    doc=json.loads(zipfile.ZipFile(source).read('song.json'))
    cat=live_voice.catalog(equipment.param)
    for t,r in converted(doc,spec):
        if t['voice']!='live_lyric':continue
        voice=live_voice.Voice(t,lib.Tempo(doc),cat[t['voice']])
        start=time.monotonic()
        for i,(a,b,seq) in enumerate(voice.queue):
            wave,_=voice.synth(seq)
            must(len(wave)>0 and np.isfinite(wave).all())
            voice.cache.clear()
            if i%10==0:print(r['key'],i,len(voice.queue),round(time.monotonic()-start,1),flush=True)
        print(r['key'],'complete',flush=True)

def fx(name,**params):return dict(device=name,bypass=False,params=params)
def bands(values):
    result=[]
    for start in range(0,len(values),4):
        params={}
        for i,(f,q,level) in enumerate(values[start:start+4],1):
            params.update({'hz'+str(i):f,'q'+str(i):q,'db'+str(i):level})
        result.append(fx('desk_eq',**params))
    return result
def section(k):
    if k in ('hi','lo','ten','alt','choir','lyric'):return 4
    if k in ('gtr','ebass','sub','subpedal','pulse'):return 6
    if k in ('horn','trp','bone','stbr','tb'):return 2
    if k in ('oboe','flute','cl','bsn'):return 3
    if k in ('bourdon','bells','glock','mark'):return 8
    if k in live_voice.PERC or k=='timp':return 5
    if k in ('reg','ped','organ','harp','pno','grand','halo','hps'):return 7
    return 1

def reference_level(t,tm,db,percentile):
    """Measure close-mic excitation on the new MIDI player, before room or summing."""
    import rack
    if t['voice']=='live_lyric':return -20.
    source=live_voice.Voice(t,tm,db[t['voice']])
    rows=sorted(source.queue,key=lambda row:row[2][0].velocity)
    sizes=[]
    for q in (.35,.64,.79,.88,.94,.98):
        seq=rows[round(q*(len(rows)-1))][2]
        y,_=source.synth(seq)
        z=y[:F].copy()
        stages=rack.Rack(t,tm,db)
        try:stages.apply(z,0)
        finally:stages.close()
        n=1323 if percentile!=88 else 7875
        if len(z)<n:n=len(z)
        v=np.sqrt((z[:len(z)//n*n].reshape(-1,2*n)**2).mean(axis=1))
        sizes.extend(v)
    a=np.asarray(sizes)
    level=np.percentile(a[a>max(a)*.1],percentile)
    return 20*math.log10(max(level,.001))

def configure(doc,spec,desk):
    db=equipment.devices();tm=lib.Tempo(doc)
    used=set()
    for t,r in converted(doc,spec):
        k=r['ins'];gid=section(k);used.add(gid)
        inserts=[]
        if k=='gtr':inserts.append(fx('power_amp',cabL=11,cabR=13,drive=desk.get('drive',1.4),mix=100,output=-4))
        if k=='ebass':inserts.append(fx('bass_amp',drive=1,output=0,mix=100))
        if k=='bourdon':
            inserts.extend([fx('tower',decay=8.7,mix=48,cross=28,pre=0),fx('lowcut',freq=31)])
        inserts+=bands(r['eq'])
        inserts+=t.get('fx',[])
        t['fx']=inserts
        trim=desk.get('trim',0)
        if desk.get('normalize'):
            gain=r['amp']-reference_level(t,tm,db,desk['normalize'])+trim
        else:gain=r['amp']+20+trim
        if k=='gtr' and not desk.get('normalize'):gain+=3
        if k=='bourdon':gain+=t['vol']
        t['vol']=round(min(6,max(-47.9,gain)),3)
        pan=r['pan']
        t['pan']=round(max(-1,min(1,pan)),4)
        left,right,air,_,width=r['seat'] or [0,0,-96,0,1]
        inserts.append(fx('section_send',group=gid,left=left,right=right,
                       early=round(100*10**(air/20),2) if left else 0,
                       send=round(r['send']*100,2),width=round(width*100)))
    doc['fx']=[fx('section_bus',group=j,gain=0,pan=0,send=100,early=100,width=100,mute=0) for j in sorted(used)]
    doc['fx'].append(fx('room_bus',profile=desk['profile'],decay=desk['decay'],early=100,late=100,width=100,
                        damp=desk.get('damp',11500),pre=0))
    doc['fx'].append(fx('lowcut',freq=desk.get('hp',28)))
    doc['fx']+=bands(desk['eq'])
    if desk.get('width'):doc['fx'].append(fx('width',width=desk['width']))
    doc['fx'].append(fx('comp',threshold=-13,ratio=1.65,attack=12,release=165,makeup=0))
    if desk.get('center'):doc['fx'].append(fx('bass_focus',**desk['center']))
    if desk.get('mastering'):doc['fx'].append(fx('mastering',**desk['mastering']))
    if desk.get('curve'):doc['faderCurve']=desk['curve']
    for slot in doc['fx']:
        if slot['device']=='section_bus':
            params=slot['params']
            params.update(desk.get('section',{}).get(str(params['group']),{}))
    doc['master']=desk.get('master',0)
    equipment.validate_racks(doc)
    return doc

def migrate(source,settings,recipe,target):
    """Explicit, non-destructive import. No script or plug-in path in any preset."""
    target=Path(target)
    must(not target.exists())
    recipe=lib.load(recipe)
    with songfile.open_song(Path(source)) as song:
        with song.workspace():
            doc=configure(song.doc,lib.load(settings),recipe)
            doc['rev']+=1
            doc['updated']=round(time.time()*1000)
            lib.validate(doc)
            lib.write_notes(doc)
        song.save(target,backups=0,copy=True)
    print(target.name,flush=True)

if __name__=='__main__':
    migrate(*map(Path,sys.argv[1:]))
