"""Private operations shared by the native desktop and offline tests."""
from engine import *
import shutil

def brief(i):
    result={}
    for sub in DIRS:
        entries=[p for p in inside(i,sub).iterdir()if p.is_file()and not p.name.startswith('.')]
        result[sub]=[len(entries),sum(x.stat().st_size for x in entries)]
    return result
def versions(i):return [x.name for x in sorted(inside(i,'versions').glob('*.json'),reverse=True)][:100]
def export(payload):
    p=validate(payload['doc']);i=p['id']
    kind=payload.get('kind','wav');must(kind in ('wav','mid','flac','midi'))
    base=slug(p['title'])+'_'+stamp()
    file=inside(i,'exports',base+'.'+kind)
    if kind in ('mid','midi'):
        data=export_midi(p);atomic(file,data)
    else:
        mx=Mixer(p)
        start,end=(0,mx.end)
        if payload.get('region'):start,end=[mx.tm.sec(t)for t in payload['region']]
        must(0<=start<end and end-start<=14400,'書き出す音声か範囲を指定してください')
        a=round(start*F);b=round(end*F)
        must(shutil.disk_usage(file.parent).free>(b-a)*6+120000000,'ディスクの空き容量を確認してください')
        todo=inside(i,'exports','.'+uid()+'.partial')
        created=False
        try:
            with mx,sf.SoundFile(todo,'x',samplerate=F,channels=2,format=kind.upper(),subtype='PCM_24') as f:
                created=True
                for pos in range(a,b,F*5):
                    if payload.get('_job'):payload['_job'].check()
                    f.write(mx.render(pos,min(F*5,b-pos))[0])
            todo.rename(file)
        finally:
            if created and todo.is_file() and todo.resolve()==todo:todo.unlink()
    return {'name':file.name,'size':file.stat().st_size,'path':str(file)}
def fork_doc(doc,name):
    p=dict(validate(doc));old=p['id'];i=uid();init(i)
    used={c['src'].casefold() for t in p['tracks'] for c in t['clips']}
    used.update(r['src'].casefold() for r in p.get('references',[]))
    for sub in ['audio','midi','recordings']:
        for f in inside(old,sub).iterdir():
            if not f.is_file() or f.name.startswith('.'):continue
            if sub=='audio' and re.fullmatch(r'notes-[0-9]+\.wav',f.name,re.I) and ('audio/'+f.name.casefold()) not in used:continue
            src=inside(old,sub,f.name);shutil.copyfile(src,inside(i,sub,f.name))
    p['id']=i;p['title']=slug(name);p['rev']=0;p.pop('collection',None)
    save(p,True,True);return p
def inventory():
    items=equipment.public()
    voices={**VOICES,**{k:d['name']for k,d in items.items() if d['kind']=='instrument'}}
    from desktop import timbres
    return dict(voices=voices,devices=items,monitorVoices=list(voices),
                drumVoices=sorted(set(timbres.KITS)|{k for k,d in items.items() if d.get('drum')}))
def routes(route,payload):
    x=payload;i=x.get('id')
    if route=='init':return {'projects':[],**inventory(),'native':native.fv_abi(),'rate':F}
    if route=='scan':return equipment.scan()
    if route=='inspect':return equipment.info(x['path'],x.get('role'))
    if route=='register':
        key=equipment.register(x)
        return {**inventory(),'key':key}
    if route=='unregister':
        key=clean_id(x['device']);must(key.startswith('dev_') and x.get('confirm') is True)
        equipment.update(key,None)
        return inventory()
    if route=='devices-dir':
        if os.name=='nt':os.startfile(str(equipment.ROOT))
        return {'path':str(equipment.ROOT)}
    if route=='list':return summary()
    if route=='load':return prepare(read(i))
    if route=='save':return save(x['doc'],x.get('checkpoint',False))
    if route=='new':
        p=create(x['title'],x.get('bpm',120),x.get('meter',[4,4]));save(p,True,True);return p
    if route=='fork':return fork_doc(x['doc'],x.get('title','Untitled'))
    if route=='backup':
        path=inside(i,'versions',x['version']);must(path.suffix=='.json')
        p=load(path);must(p['id']==i);p['rev']=read(i)['rev'];return prepare(p)
    if route=='files':
        return {'count':brief(i),'versions':versions(i),'exports':[t.name for t in sorted(inside(i,'exports').iterdir(),key=lambda t:-t.stat().st_mtime)if not t.name.startswith('.')][:30],'path':str(folder(i))}
    if route=='reveal':
        path=inside(i,x['sub']) if x.get('sub') else folder(i)
        if os.name=='nt':os.startfile(str(path))
        return {'path':str(path)}
    if route=='peaks':return peak_data(i,x['src'])
    if route=='voice':
        must(number(x['n'],0,127)and x['v'] in inventory()['voices'])
        return piano_note(x['v'],x['n'],params=x.get('params',{})).astype('<f4').tobytes()
    if route=='freeze':
        p=validate(x['doc']);i=p['id']
        t=next(t for t in p['tracks'] if t['id']==x['track'])
        must(t['notes'],'音符がありません')
        dry={**t,'vol':0,'pan':0,'eq':[0,0,0],'mode':'midi','fx':[],'clips':[],'automation':[],'mute':False,'solo':False}
        mix=Mixer({**p,'tracks':[dry],'master':0,'fx':[]})
        must(mix.end<=1800,'音声化は30分までです')
        stream=io.BytesIO()
        with mix,sf.SoundFile(stream,mode='w',samplerate=F,channels=2,format='FLAC',subtype='PCM_24') as f:
            count=round(mix.end*F)
            for pos in range(0,count,F*4):f.write(mix.render(pos,min(F*4,count-pos))[0])
        return ingest(i,t['name']+'.flac',stream.getvalue())['tracks'][0]['clips'][0]
    if route=='detect':return pitch_estimate(validate(x['doc']),x['track'],x['a'],x['b'])
    if route=='export':return export(x)
    raise ValueError('未対応の操作です')
