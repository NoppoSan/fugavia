"""Create editable instrument tracks, a vocal clip and isolated listening references."""
import math, shutil
from pathlib import Path
import numpy as np
import soundfile as sf
from scipy import signal
import library as lib
import engine, equipment
from library import F, must, track
from desktop.rebuild_legacy import VOICE_RMS
from desktop import rebuild_fit, atlas, neural, soundlab
from desktop.requests_win import Request

def group(part,k):
    if part==0:return '低い太鼓' if k<=36 else 'スネア' if k<42 else '金物'
    if part==1:return 'ベース'
    if part==2:return '低声' if k<55 else '内声' if k<72 else '高声'
    if part==4:return 'ギター 低域' if k<59 else 'ギター 高域'
    return 'ピアノ 左手' if k<59 else 'ピアノ 右手'

def suggested(part,report,available):
    result=['bank_drum','pickbass','vln',None,'wire_amp','pno'][part]
    if part==2:
        allowed={'bank_organ','bank_harpsichord','hps','pno','flute','vln','organ','horn','vshort',
                 'bank_zither','wire_clean','bells','vc','bank_sax','bank_glock','wa_breath','saw','reed'}
        result=next((c['key'] for c in report['candidates'] if c['key'] in allowed),result)
    if part==4 and report['profile']['brightness']<1450:result='wire_clean'
    if result not in available:result='kit' if part==0 else 'vln'
    return result

def read(path):
    path=Path(path)
    must(path.is_file() and path.resolve()==path and path.suffix.lower() in
         ('.wav','.aiff','.aif','.flac','.mp3','.ogg') and path.stat().st_size<=550000000,'音声ファイルを確認してください')
    info=sf.info(path)
    must(1<=info.duration<=600 and info.channels in (1,2) and 8000<=info.samplerate<=192000,
         '1秒から10分までのステレオまたはモノラル音声を選んでください。')
    y,s=sf.read(path,always_2d=True,dtype='float32')
    if s!=F:y=signal.resample_poly(y,F,s,axis=0)
    if y.shape[1]==1:y=np.repeat(y,2,axis=1)
    must(np.isfinite(y).all() and np.max(abs(y))>.0001,'無音または不正な音声です')
    return np.ascontiguousarray(y,'f')

def save_audio(p,name,y):
    vocal=name=='vocal'
    src='audio/'+name+('.wav' if vocal else '.flac')
    scale=1. if vocal else max(1.,float(max(y.max(),-y.min()))*1.000001)
    with sf.SoundFile(lib.media(p['id'],src),'x',F,2,format='WAV' if vocal else 'FLAC',
                      subtype='FLOAT' if vocal else 'PCM_24') as file:
        for i in range(0,len(y),F*8):
            file.write(y[i:i+F*8]/scale)
    return src if vocal else (src,scale)

def build(x):
    job=x.get('_job') or Request()
    job.phase('音声を読み込み中')
    import hashlib
    y=read(x['path'])
    with Path(x['path']).open('rb') as fh:source_hash=hashlib.file_digest(fh,'sha256').hexdigest()
    duration=len(y)/F
    must(shutil.disk_usage(lib.APP).free>y.nbytes*7+500000000,'分離音声と参照音の保存用に空き容量を確保してください。')
    job.phase('分離モデルを検証中')
    stems=neural.split(y,job)
    beat=neural.onsets(stems[0])
    bpm=neural.tempo(beat)
    p=lib.create(x['title'],bpm)
    target=lib.folder(p['id'])
    target.mkdir(parents=True,exist_ok=False)
    try:
        lib.init(p['id'])
        ref,scale=save_audio(p,'reference',y)
        p['references']=[dict(name='原曲・比較用',kind='reference',src=ref,scale=scale,len=duration,sourceHash=source_hash)]
        p['collection']='音声から再構築'
        p['master']=-1.1
        p['rebuild']=dict(duration=duration,method='HTDemucs-6s / Basic Pitch',reports=[],mix='instruments')
        p['markers']=[[0,'開始']]
        kit=equipment.devices()
        available=set(engine.VOICES)|set(kit)
        net=None
        layers=[];vocals=[]
        track_index=0
        tm=lib.Tempo(p)
        for part,(label,stem) in enumerate(zip(neural.LABELS,stems)):
            job.phase(f'{part+1} / 6　{label} を保存')
            ref_power=float(np.sqrt(np.mean(rebuild_fit.envelope(stem)**2)))
            if part==3:
                if ref_power>=VOICE_RMS:
                    vocal=track(label,part,'',save_audio(p,'vocal',stem),duration)
                    vocal.update(sourceRole='vocal',stemIndex=part)
                    vocals.append(vocal)
                continue
            src,scale=save_audio(p,'stem-'+str(part+1),stem)
            p['references'].append(dict(name='分離　'+label,src=src,scale=scale,len=duration,
                                        kind='reference',stemIndex=part))
            if ref_power<.00012:continue
            if part and net is None:net=neural.session(neural.PITCH)
            notes=neural.drums(beat,duration) if not part else neural.detect(stem,net,job,label)
            notes,added=atlas.fill(notes,stem,part==0)
            if not notes:continue
            must(len(notes)<=50000,'推定音数が多いため、短いファイルを選んでください')
            job.phase(f'{label}　音色を検索')
            loud=max(notes,key=lambda r:(r[3]/127)*min(r[1]-r[0],.45))
            at=round(loud[0]*F)
            report=soundlab.match(stem[at:at+F],loud[2],part==0)
            voice=suggested(part,report,available)
            report.update(part=label,stem=part,notes=len(notes),supplement=added,voice=voice)
            p['rebuild']['reports'].append(report)
            byname={}
            for a,b,k,v in notes:
                name=group(part,k)
                if name not in byname:
                    ch=9 if part==0 else track_index%15+int(track_index%15>=9)
                    if part:track_index+=1
                    t=track(name,part,voice)
                    t.update(drum=part==0,channel=ch,expressive=True,overrideVoice=True,
                            sourceRole='notes',stemIndex=part,vol=-18)
                    byname[name]=t
                t=byname[name]
                n=[float(round(tm.beat(a),8)),float(round(tm.beat(b)-tm.beat(a),8)),int(k),int(v),t['channel']]
                t['notes'].append(n)
            job.phase(label+'　登録音源・EQ・強弱・音量を照合')
            rebuild_fit.fit(p,list(byname.values()),stem,part,report,available,job)
            layers.extend(byname.values())
        must(layers or vocals,'演奏を検出できませんでした')
        layers.sort(key=lambda t:(int(t['stemIndex']==0),int(t['stemIndex']==1),-np.mean([r[2]for r in t['notes']])))
        p['tracks']=layers+vocals
        p['view']=dict(track=p['tracks'][0]['id'],scale=5,cur=0,left=0)
        p['brief']=dict(purpose='元の演奏と聞き比べ、音符と音色をパートごとに直す。',
                        keep='原曲は比較専用。声は音声クリップ、楽器は譜面から演奏。',revision=1)
        seconds=np.array_split(y,max(1,int(duration//8)))
        p['markers']+=[[tm.beat(sum(len(z) for z in seconds[:j])/F),'強奏']for j in
              signal.find_peaks([np.mean(z*z) for z in seconds],distance=3)[0]]
        p['log']=[dict(who='端末内の解析',where='全長',q='音声から再構築',
                   a=f'推定 {bpm:g} BPM、{len(layers)} 演奏パート、声のクリップ {len(vocals)} 本。')]
        job.phase('楽器と音声クリップを確認')
        with engine.Mixer(lib.validate(p)) as m:
            samples,_=m.render(0,min(F,len(y)))
            must(np.isfinite(samples).all())
        job.check()
        lib.save(p,True,True)
        return p
    finally:
        # Only clean a private, incomplete directory allocated by this call.
        if not lib.current(p['id']).exists() and target.resolve()==target and target.parent==lib.PROJECTS:
            shutil.rmtree(target,ignore_errors=True)
