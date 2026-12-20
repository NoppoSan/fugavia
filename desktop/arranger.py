"""Genre-aware planning. The agent writes the two lines, form and orchestration.
A renderer interprets roles on the same harmonic clock across the ensemble.
"""
import math
import re
import unicodedata

from desktop import timbres as synth
from desktop.composition import import_score
from engine import VOICES, BANK
from library import must, track, validate

# Role, default sound. Each backing part has its own player, articulation and rests.
# Suggestions are editable by the agent within a style, not a track quota.
PROFILES = {
 'festival': ('EDM / ハウス', 'saw pulse pluck glass rave ep', 'clubkit',
              'sub:sub pump:reese stab:rave chords:pad run:pluck kick snare hat crash'),
 'euro': ('ユーロビート', 'rave saw pulse ep distgtr clean', 'clubkit',
          'sub:sub octave:pickbass stab:rave guitar:clean run:pluck chords:pad kick snare hat crash fill'),
 'techno': ('テクノ', 'acid pulse glass pluck saw', 'clubkit',
            'sub:sub pump:acid stab:pulse run:glass kick snare hat crash'),
 'kpop': ('K-POP', 'ep pluck saw pulse clean glass rave', 'clubkit',
          'sub:sub bass:finger guitar:clean chords:ep stab:rave run:pluck kick snare hat crash'),
 'jpop': ('J-POP', 'ep pno clean steel sax lead vln', 'rockkit',
          'bass:finger guitar:steel chords:ep run:pno stab:clean bed:pad kick snare hat crash fill'),
 'enka': ('演歌', 'shaku shami sax reed koto vln', 'framekit',
          'bass:finger plucked:koto guitar:steel chords:ep bed:vln drum:taiko hat'),
 'japan': ('和楽器', 'shaku shami koto', 'framekit',
           'bass:koto plucked:shami run:koto drum:taiko fill hat'),
 'folk': ('トラディショナル / フォーク', 'whistle fiddle reed lute steel', 'framekit',
          'bass:lute guitar:steel chords:reed plucked:lute kick snare hat'),
 'hardrock': ('ハードロック', 'distgtr clean lead organ', 'rockkit',
              'bass:pickbass left:distgtr right:distgtr chug:mute chords:organ kick snare hat crash fill'),
 'death': ('デスメタル', 'distgtr mute pickbass', 'rockkit',
           'bass:pickbass left:distgtr right:distgtr chug:mute high:distgtr kick snare hat crash fill'),
 'gothic': ('ゴシックメタル', 'organ distgtr vln hps horn', 'rockkit',
            'bass:pickbass left:distgtr right:distgtr chug:mute chords:organ run:hps bed:vln brass:bone high:viola choir:choir kick snare hat crash fill drum:timp'),
 'symphony': ('大編成オーケストラ', 'vln horn trumpet flute oboe vc organ', 'kit',
              'bass:bass low:vc chords:viola bed:vln run:vshort high:flute reed:oboe brass:bone call:trumpet bloom:horn plucked:harp drum:timp kick snare crash fill'),
 'chamber': ('室内楽', 'pno harp vc vln flute oboe', None,
             'bass:vc chords:viola run:harp'),
 'solo': ('ピアノ独奏', 'pno', None, 'piano:pno'),
 'custom': ('混成・自由編成', '', 'kit', '')
}
NAMES = dict(zip('theme reply bass sub low octave pump chords bed run high reed brass call bloom plucked guitar left right chug stab choir drum kick snare hat crash fill piano'.split(),
                 '主旋律 応答 ベース サブ 低声 オクターブ 裏打ち 和音 持続 刻み 高声 木管 中低金管 合図 金管和声 撥弦 伴奏ギター ギター左 ギター右 リフ アクセント 合唱 太鼓 キック スネア ハット シンバル フィル 左手'.split()))
KIT = {'kick','snare','hat','crash','fill'}
MELODIC = set(VOICES)-synth.KITS-{'kit','taiko','timp'}
BAND = {'drum','kick','hat','snare','fill','crash'}
ALIASES = (
 ('gothic',r'ゴシックメタル|ゴシックメタル調|gothicmetal'),
 ('death',r'deathmetal|デスメタル|メロデス|ブラックメタル'),
 ('hardrock',r'hardrock|ハードロック|ヘヴィメタル|ヘビーメタル|heavymetal'),
 ('euro',r'eurobeat|ユーロビート'),('techno',r'テクノ|techno'),
 ('kpop',r'kpop|ケーポップ'),('jpop',r'jpop|ジェイポップ'),
 ('enka',r'演歌|enka'),('japan',r'和楽器|和太鼓|三味線|尺八|箏曲'),
 ('folk',r'トラディショナル|フォーク|トラッド|ケルト|traditional|celtic|folk'),
 ('festival',r'edm|エレクトロハウス|ハウスミュージック|ビッグルーム'),
 ('solo',r'ピアノ(だけ|独奏)|ソロピアノ|solopiano'),
 ('chamber',r'室内楽|chamber'),
 ('symphony',r'オーケストラ|管弦楽|交響|壮大な戦|orchestra|symphon'))
SCALES={'major':[0,2,4,5,7,9,11],'minor':[0,2,3,5,7,8,10],'dorian':[0,2,3,5,7,9,10],
        'phrygian':[0,1,3,5,7,8,10],'harmonic_minor':[0,2,3,5,7,8,11],
        'minor_pentatonic':[0,3,5,7,10]}
KEYS='C C# D Eb E F F# G Ab A Bb B'.split()
METERS=['4/4','3/4','6/8','12/8']
MODES=('intro','verse','chorus','break','build','solo','final')
TEXT={'type':'string'}

def menu():
    return [dict(id='auto',name='言葉から決める')]+[dict(id=k,name=row[0]) for k,row in PROFILES.items()]

def identify(prompt):
    text=re.sub(r'[\s・ー_‑−―—–-]+', '',unicodedata.normalize('NFKC',prompt).lower().replace('ー','~')).replace('~','ー')
    hits=[]
    for key,rx in ALIASES:
        m=re.search(rx,text)
        if m and not re.match('は(要ら|いら|なし|避け|使わ)|を使わ|なし|じゃな[くい]|ではな[くい]',text[m.end():]):
            hits.append(key)
    if 'gothic' in hits:return 'gothic'
    if 'symphony' in hits and any(k in hits for k in ('hardrock','death')):return 'gothic'
    return hits[0] if len(hits)==1 else 'auto'

def base(key):
    _,_,kit,spec=PROFILES[key]
    return {s.split(':')[0]:s.partition(':')[2] or kit for s in spec.split()}

def choices(key):
    return PROFILES[key][1].split() or sorted(MELODIC)

def enum(values):
    return dict(type='string',enum=list(values))

def schema(style):
    section=dict(melody=TEXT,answer=TEXT,roots=TEXT,energy=enum('12345'),scene=enum(MODES),groove=TEXT)
    data=dict(title=TEXT,story=TEXT,
              style=enum(PROFILES if style=='auto' else [style]),
              bpm={'type':'integer'},meter=enum(METERS),tonic=enum(KEYS),mode=enum(SCALES),
              lead=enum(choices(style) if style!='auto' else sorted(MELODIC)),
              reply=enum(choices(style) if style!='auto' else sorted(MELODIC)),
              ending=enum(('quiet','strong','open')), players=TEXT,
              sections=dict(type='array',items=section),order=TEXT)
    return data

def parse_players(p):
    k=p['style']
    lead,reply=p['lead'],p['reply']
    must(lead in choices(k) and reply in choices(k),'主役と応答をこの編成で演奏できません。楽器を選び直してください。')
    must(k=='solo' or lead!=reply or k=='death','主旋律と返事の音色が重なっています。異なる音を選んでください。')
    out={'theme':lead,'piano' if k=='solo' else 'reply':reply}
    raw=p['players']
    must(isinstance(raw,str) and 0<len(raw)<=650,'伴奏の楽器を指定してください。')
    if raw.strip()=='default':
        must(k!='custom','自由編成の伴奏が空です。')
        out.update(base(k))
    else:
        must(k!='solo','独奏には伴奏を追加できません。')
        for part in raw.split():
            r,_,v=part.partition(':')
            must(r in NAMES and r not in out and r!='piano' and v in VOICES,'未対応の役割、重複または未登録の楽器です。')
            must((r in KIT)==(v in synth.KITS or v=='kit') and (v in ('taiko','timp'))==(r=='drum'),'打楽器と旋律の割り当てが合いません。')
            out[r]=v
        if k!='custom':
            allowed={*base(k).values(),*choices(k)}
            must(set(out.values())<=allowed,'指定ジャンルの編成外の楽器があります。混成は「自由編成」を選択してください。')
    required={'symphony':('bass','low','chords','bed','run','brass','reed','call','drum','crash'),
              'death':('bass','left','right','kick','snare','hat'),
              'hardrock':('bass','left','right','kick','snare'),
              'gothic':('bass','left','right','kick','snare','chords','brass'),
              'euro':('octave','kick','snare','hat','stab'),
              'techno':('sub','kick','hat'),'festival':('sub','kick','snare','hat')}
    must(set(required.get(k,()))<=set(out),'希望した編成のリズム隊や声部が不足しています。「標準編成を使って」と添えて再度お試しください。')
    return out

def notes(bar):
    out=[]
    for j,m in enumerate(re.finditer('[0-9]-*',bar)):
        if m[0][0]!='0':out.append((m.start()/len(bar),len(m[0])/len(bar),int(m[0][0])))
    return out

def groove(sec,players):
    raw=sec.get('groove','default')
    if raw=='default':return {}
    patterns={}
    for token in raw.split():
        role,_,mask=token.partition(':')
        must(role in ('kick','snare','hat','bass','sub','chug') and role in players and role not in patterns,
             'リズムを指定したパートが編成にないか重複しています。')
        must(len(mask) in (8,12,16) and set(mask)<={'x','.'} and 'x' in mask,'リズムの長さや記号が不正です。')
        patterns[role]=[i*16/len(mask) for i,x in enumerate(mask) if x=='x']
    must(patterns,'伴奏リズムが空です。')
    return patterns

def check(p,seconds):
    # The approval screen must describe the scheduled bars, not the entire preset.
    parts,_,_,_=_arrange(p,seconds)
    return {role:t['voice'] for role,t in parts.items()}

def _validate_plan(p,seconds):
    must(type(seconds) is int and seconds in (0,60,150,240),'長さが不正です。')
    spec=schema('auto')
    must(isinstance(p,dict) and set(p)==set(spec),'作曲案に不足があります。')
    for k,s in spec.items():
        if 'enum' in s:must(p[k] in s['enum'],'編成、拍子または調の指定が不正です。')
    for k,limit in [('title',60),('story',300)]:
        must(isinstance(p[k],str) and 0<len(p[k].strip())<=limit,'曲名または説明を確認してください。')
    must(type(p['bpm']) is int and 40<=p['bpm']<=260,'速さの指定を確認してください。')
    ss=p['sections']
    minimum=2 if not seconds else 4 if seconds==60 else 8
    must(isinstance(ss,list) and minimum<=len(ss)<=16,'曲の展開に必要な異なるフレーズが不足しています。')
    players=parse_players(p)
    unique=set()
    for sec in ss:
        must(isinstance(sec,dict) and set(sec)-{'groove'}=={'melody','answer','roots','energy','scene'} and all(isinstance(x,str) and len(x)<=140 for x in sec.values()),'区間の構成が不正です。')
        groove(sec,players)
        must(sec['scene'] in MODES and sec['energy'] in list('12345') and re.fullmatch(r'[1-7]{4}',sec['roots']),'強さ・和声の指定を確認してください。')
        for key in ('melody','answer'):
            bars=sec[key].split('|')
            must(len(bars)==4 and all(re.fullmatch('[0-9][0-9-]{0,23}',bar) for bar in bars),'主旋律または応答を４小節に分けられません。')
        unique.add(sec['melody'])
    must(len(unique)>=minimum and len({s['scene'] for s in ss})>=2,'同じ旋律や同じ場面が続きすぎます。対照的な場面を加えてください。')
    order=p['order']
    must(isinstance(order,str) and 2<=len(order)<=160 and set(order)==set('ABCDEFGHIJKLMNOP'[:len(ss)]),'構成に使われていない句、または存在しない句があります。')
    return players

def form(p,seconds):
    meter=list(map(int,p['meter'].split('/')))
    beats=meter[0]*4/meter[1]
    count=max(2,round(seconds*p['bpm']/(beats*240))) if seconds else 2
    seq=p['order']
    if count==2: seq=seq[:2]
    elif len(seq)>count:
        # Keep the opening and the cadence; prefer unheard material to repeated sections.
        while len(seq)>count:
            idx=next((j for j in range(len(seq)-2,0,-1) if seq.count(seq[j])>1),len(seq)-2)
            seq=seq[:idx]+seq[idx+1:]
    elif len(seq)<count:
        body=seq[1:-1] or seq
        insert=count-len(seq)
        seq=seq[:-1]+(body*(1+insert//len(body)))[:insert]+seq[-1]
    return meter,beats,seq

def preview(p,seconds=0,style='auto'):
    parts=check(p,seconds)
    must(style=='auto' or p['style']==style,'指定ジャンルと違う編成です。')
    meter,beats,flow=form(p,seconds)
    info='・'.join(dict.fromkeys(VOICES[v] for v in parts.values()))
    return dict(plan=p,meter=meter,bars=len(flow)*4,
                duration=round(len(flow)*beats*240/p['bpm']),trackCount=len(parts),
                genre=PROFILES[p['style']][0],instruments=info,
                seats=[dict(role=r,label=NAMES[r],voice=v,drum=r in KIT) for r,v in parts.items()],
                lineUp='　'.join(NAMES[r]+'／'+VOICES[v] for r,v in parts.items()),
                synthetic='・'.join(dict.fromkeys(VOICES[v].split('（')[0] for v in parts.values()
                    if v not in BANK and not (v=='kit' and 'bd' in BANK))))

# Pitch targets, gain and seating are separate from the score. Percussion splits
# share a drum channel on interchange, while the native mixer keeps their stems.
PAN={'theme':-.12,'reply':.22,'low':.29,'chords':-.3,'bed':.34,'run':-.43,
     'left':-.78,'right':.79,'guitar':-.47,'plucked':.53,'high':-.37,'brass':.35,
     'reed':-.16,'call':.17,'bloom':.43,'hat':.25,'crash':-.32,'fill':-.12,'choir':-.23}
GAIN={'theme':0,'reply':-3,'bass':-3,'sub':-3,'kick':0,'snare':-3,'drum':-3,
      'hat':-7,'chords':-11,'bed':-12,'piano':-5,'run':-7,'left':-8,'right':-8,'choir':-12}
SCENES=dict(zip(MODES,('導入','展開','主題','間奏','高まり','独奏','終結')))
SWELL={'vln','vc','viola','bass','trumpet','bone','flute','horn','reed','fiddle','shaku','oboe','choir','sax','pad','whistle'}
DRIVING={'death','hardrock','gothic'}
DANCE={'festival','techno','euro','kpop'}

def near(n,target):
    return n+round((target-n)/12)*12

def beats_for(role,k,j,turn):
    # Positions use a 16-division bar. Compound meters are grouped in threes below.
    if role=='kick':
        if k=='death':return list(range(0,16,1 if j in (1,3) else 2))
        if k in ('euro','festival','techno'):return [0,4,8,12]
        if k=='kpop':return [0,3,7,10,14] if j%2 else [0,6,10]
        if k=='folk':return [0,8]
        if k=='symphony':return [0,10] if j%2 else [0]
        return [0,3,6,8,10] if (j+turn)%2 else [0,6,8,14]
    if role=='snare':
        if k=='death':return [2,6,10,14]
        if k=='symphony':return [6,11,14] if j==3 else [6,12]
        if k=='kpop':return [8] if not j%2 else [4,12]
        return [4,12]
    if role=='hat':
        if k=='enka':return [4,12]
        if k=='techno':return [2,6,10,14]
        if k=='japan':return [3,7,10,14] if j%2 else [0,6,12]
        return list(range(0,16,1 if (k in ('euro','kpop') and j==3) else 2))
    if role=='crash':return [0] if j==0 else [14] if j==3 else []
    if role=='fill':return [10,12,13,14,15] if j==3 else []
    return []

def bind_sources(tracks,changes):
    # The proposal schema cannot contain these assignments. They come only from the local picker.
    must(isinstance(changes,dict) and set(changes)<=set(tracks),'変更した音源の担当を確認してください。')
    if not changes:return
    import equipment
    catalogue=equipment.devices()
    for role,key in changes.items():
        must(isinstance(key,str),'音源の指定が不正です。')
        if key in VOICES:
            must((role in KIT)==(key in synth.KITS or key=='kit'),'ドラムと旋律の音源を確認してください。')
            label=VOICES[key]
        else:
            device=catalogue.get(key)
            must(device and device['kind']=='instrument','登録した楽器を確認してください。')
            label=device['name']
        tracks[role].update(voice=key,overrideVoice=True,voiceParams={},name=(NAMES[role]+'　'+label)[:86])

def _arrange(p,seconds,density=0,job=None):
    players=_validate_plan(p,seconds)
    meter,beats,flow=form(p,seconds)
    must(type(density) is int and -1<=density<=1,'音の厚さを選んでください。')
    k=p['style']
    parts={}
    channel=0
    for role,v in players.items():
        item=track(NAMES[role]+'　'+VOICES[v],len(parts),v)
        drum=v in synth.KITS or v=='kit'
        ch=9 if drum else channel%15+int(channel%15>=9)
        channel+=int(not drum)
        item.update(drum=drum,channel=ch,pan=PAN.get(role,0),vol=GAIN.get(role,-8),
                    expressive=True,cc={})
        parts[role]=item
    root=60+KEYS.index(p['tonic'])
    if root>66:root-=12
    scale=SCALES[p['mode']]
    def degree(index):
        octs,i=divmod(index-1,len(scale))
        return root+12*octs+scale[i]
    marks=[]
    for chunk,ident in enumerate(flow):
        if job:
            job.check()
            job.phase(f'編曲　{chunk+1}/{len(flow)}　{chunk*4+1}〜{chunk*4+4}小節')
        s=p['sections'][ord(ident)-65]
        scene=s['scene']
        pattern=groove(s,players)
        marks.append([chunk*beats*4,SCENES[scene]+' '+ident])
        turn=flow[:chunk].count(ident)
        for j in range(4):
            at=(chunk*4+j)*beats
            last=chunk+1==len(flow) and j==3

            drop=scene=='break' or (p['ending']=='quiet' and chunk+1==len(flow) and j>1)
            peak=scene in ('chorus','final') or last and p['ending']=='strong'
            power=max(1,min(5,int(s['energy'])+density+(j//2 if scene=='build' else 0)))
            velocity=57+power*8+(0,-4,3,-2)[j]+(7 if peak else -9 if drop else 0)
            rt=int(s['roots'][j])
            chord=[degree(rt+i) for i in (0,2,4)]
            if p['mode']=='minor_pentatonic':
                chord=[chord[0],chord[0]+7,chord[0]+12]
            low=near(chord[0],38)
            melodic=notes(s['melody'].split('|')[j])
            answer=notes(s['answer'].split('|')[j])
            for role,t in parts.items():
                v=t['voice']
                def put(x,d,n,vel):
                    length=min(d,beats-x)
                    if x<0 or length<.001:return
                    t['notes'].append([round(at+x,7),round(length,7),int(n),
                                       max(15,min(124,round(vel))),t['channel']])
                def hit(pos,n,d=1.5,weight=0):
                    put(pos*beats/16,d*beats/16,n,velocity+weight-((j+pos*3+turn)%6))
                if v in SWELL:
                    base_level=min(110,73+5*power)
                    t['cc'].setdefault('11',[]).extend([[at,base_level-5],[at+beats*(.49+.05*(j%3)),base_level+12],
                                                       [at+beats*.96,54 if drop else base_level-9]])
                if v in ('pno','ep'):
                    t['cc'].setdefault('64',[]).extend([[at+.01,104],[at+beats*.93,0]])
                if role in ('theme','reply','piano'):
                    line=melodic if role=='theme' else answer
                    shift=-12 if v in ('horn','vc','bone','pickbass','sax') else 12 if v in ('flute','whistle') else 0
                    if role=='piano':shift=-12
                    for i,(frac,d,k1) in enumerate(line):
                        put(frac*beats,d*beats*(.975 if d>.12 else .86),degree(k1)+shift,
                            velocity+(5 if i==0 else -3 if i%2 else 1))
                    continue
                if drop and role not in pattern and role not in ('bass','sub','chords','bed','plucked','low','drum'):continue
                if role in KIT:
                    if last:
                        if role in ('kick','crash'):hit(0,36 if role=='kick' else 49,5,10)
                        continue
                    positions=beats_for(role,k,j,turn)
                    if meter[1]==8 or meter[0]==3:
                        groups=meter[0]//3 if meter[1]==8 else 3
                        if role=='kick':positions=[0]+([8] if groups==4 else [])
                        if role=='snare':positions=[16*i/groups for i in range(1,groups,2)]
                        if role=='hat':positions=[16*i/meter[0] for i in range(meter[0])]
                    for z,x in enumerate(pattern.get(role,positions)):
                        if role=='hat' and role not in pattern and power<=2 and z%2:continue
                        pitch={'kick':36,'snare':39 if k in ('festival','kpop') else 38,
                               'hat':46 if z%4==3 else 42,'crash':49,'fill':[50,48,45,43,41][z%5]}[role]
                        hit(x,pitch,3 if role=='crash' else .9,
                            (-16 if z%2 else -9) if role=='hat' else 7 if x==0 else -4)
                elif role=='drum':
                    if not drop or j==0:
                        hit(0,near(low,43),5,6)
                        if not drop and not last and (j%2 or power>3):hit(9 if k=='japan' else 10,near(chord[2],44),3)
                        if j==3 and not last and power>2:
                            hit(13,near(low,43),1,-8)
                            hit(15,near(low,43),1,2)
                elif role in ('bass','sub','low','pump','octave'):
                    if role in pattern and not last:
                        line=pattern[role]+[16]
                        for i,x in enumerate(line[:-1]):hit(x,near(low,34 if role=='sub' else 39),(line[i+1]-x)*.83,3 if x%4==0 else -4)
                    elif last or drop or role=='low':hit(0,near(low,49 if role=='low' else 37),15)
                    elif role=='octave':
                        for i in range(8):hit(2*i,low+12*(i%2),1.68,4 if not i%2 else -5)
                    elif role=='pump':
                        for x in ([2,5,7,10,13,15] if k=='techno' else [2,6,10,14]):hit(x,low,1.55)
                    elif role=='sub':
                        for x in ([0,6,10] if k=='kpop' else [0,4,8,12]):hit(x,near(low,34),3.72,-2)
                    elif k in DRIVING:
                        for i in range(8):hit(i*2,low,1.74,3 if i%2==0 else -4)
                    elif k in ('jpop','kpop'):
                        for i,x in enumerate([0,3,6,8,11,14]):hit(x,low+(7 if i in (2,4) else 0),1.85)
                    else:
                        hit(0,low,7.7)
                        hit(8,low if j%2 else near(chord[2],40),7.45,-6)
                elif role in ('chords','bed','bloom','choir'):
                    if role=='choir' and not (peak or scene=='build' or j==3):continue
                    if role=='bloom' and not (peak or j%2==0):continue
                    middle={'bed':67,'bloom':58,'choir':63}.get(role,55)
                    for z,pitch in enumerate(sorted(set(near(n,middle) for n in chord))):
                        if z==1 and power<=2 and not last:continue
                        put(z*.008,beats*.96-z*.008,pitch,velocity-12-z*2)
                elif role in ('left','right','chug','guitar','stab'):
                    if role=='stab':pat=[2,6,10,14] if k in DANCE else [3,7,13]
                    elif role=='chug':pat=[1,3,5,7,9,11,13,15] if k=='death' else [2,6,9,11,14]
                    elif role=='guitar':pat=[0,4,7,10,14] if k!='folk' else [0,6,8,14]
                    else:pat=([0,4,6,10,12] if role=='left' else [0,4,8,12,14]) if k=='death' else ([0,6,8,14] if role=='left' else [0,4,10,12])
                    if role in pattern:pat=pattern[role]
                    if last:pat=[0]
                    for z,x in enumerate(pat):
                        dur=14 if last else min(3.7,(pat[z+1] if z+1<len(pat) else 16)-x-.2)
                        positions=[low+12] if role=='chug' else [near(n,62) for n in chord] if role in ('guitar','stab') else [low+12,low+19]
                        if role=='right':positions=[low+7,low+12]
                        if role=='guitar' and z%2:positions.reverse()
                        for i,n in enumerate(dict.fromkeys(positions)):
                            put(x*beats/16+i*.009,dur*beats/16*(.54 if role in ('chug','stab') else .93),n,velocity-4-z%2*6)
                elif role in ('run','plucked'):
                    subdivisions=int(beats*2)
                    speed=2 if (role=='plucked' or power<3) else 1
                    indexes=(0,2,1,2,0,1,2,1) if (j+turn)%2 else (0,1,2,1,2,0,1,2)
                    for i in range(0,1 if last else subdivisions,speed):
                        z=indexes[i//speed%len(indexes)]
                        n=near(chord[0],55 if role=='run' else 63)+chord[z]-chord[0]
                        put(i*beats/subdivisions,beats/subdivisions*speed*(.66 if v=='vshort' else .91),n,velocity-7-(i%3)*4)
                elif role in ('high','reed','brass','call'):
                    if role=='reed' and j%2==0:continue
                    if role=='call' and j not in (0,3):continue
                    if role=='high' and not peak and j not in (2,3):continue
                    middle={'high':77,'reed':70,'brass':50,'call':65}[role]
                    idx=(j+turn+int(role=='reed'))%3
                    if role=='brass':
                        hit(0,near(chord[0],middle),7 if peak else 12,3)
                        if peak and not last:hit(9,near(chord[2],middle),6)
                    else:
                        x=0 if last or role=='high' else 8 if role=='call' else 5
                        hit(x,near(chord[idx],middle),15-x if last else 5,-7)
                        if not last:hit(x+6,near(chord[(idx-1)%3],middle),min(6,9-x),-10)
    must(parts['theme']['notes'],'作曲案に主旋律がありません。')
    # Keep rests intact. A fill, for example, may have no slot before the cadence.
    active={role:t for role,t in parts.items() if t['notes']}
    return active,marks,meter,beats

def render(q):
    p=q['plan']
    dest=validate(q['doc'])
    ready='作曲案の確認または空の作成先が必要です。'
    must(q.get('approved') is True and not dest['tracks'],ready)
    job=q.get('_job')
    parts,marks,meter,beats=_arrange(p,q['seconds'],q.get('density',0),job)
    must(dest['meter']==meter and dest['tempo']==[[0,p['bpm']]],ready)
    k=p['style']
    tracks=list(parts.values())
    for t in tracks:t['notes'].sort()
    bind_sources(parts,q.get('sources',{}))
    result=import_score(dest,dict(tracks=tracks,markers=marks))
    room= k in ('symphony','gothic','chamber','japan')
    result['fx']=[dict(device='hall',params=dict(mix=17 if room else 5,decay=2.15 if room else .89,
                                                damp=46,pre=22),bypass=False,range=None)]
    validate(result)
    if job:job.check()
    total=sum(len(t['notes']) for t in tracks)
    text=f'{len(marks)*4}小節　{len(tracks)}パート　{total}音　{PROFILES[k][0]}'
    return dict(doc=result,edit=True,steps=[],length=beats*len(marks)*4,notes=total,text=text,label=p['story'])
