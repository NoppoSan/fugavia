"""Original instruments with deterministic attack variation and seekable envelopes.
Every oscillator is evaluated on the note's own sample clock. No external assets.
"""
import functools
import math
import numpy as np

RATE = 44100
# Internal identifiers are stable across saves. GM is only the exchange program.
PATCHES = {
    'sub': ('サブベース', 38), 'acid': ('アシッドベース', 39),
    'reese': ('リースベース', 39), 'saw': ('スーパーソウ', 81),
    'pulse': ('パルスリード', 80), 'rave': ('シンセブラス', 62),
    'pluck': ('シンセプラック', 98), 'glass': ('FM ベル', 14),
    'ep': ('エレピ', 4), 'clav': ('クラビネット', 7),
    'finger': ('指弾きベース', 33), 'pickbass': ('ピックベース', 34),
    'clean': ('クリーンギター', 27), 'steel': ('アコースティックギター', 25),
    'distgtr': ('歪みギター', 30), 'mute': ('ブリッジミュート', 28),
    'shami': ('三味線', 106), 'koto': ('箏', 107), 'shaku': ('尺八', 77),
    'taiko': ('和太鼓', 116), 'fiddle': ('フィドル', 110),
    'reed': ('アコーディオン', 21), 'whistle': ('ティンホイッスル', 78),
    'lute': ('リュート', 24), 'sax': ('テナーサックス', 66),
    'trumpet': ('トランペット', 56), 'bone': ('トロンボーン', 57),
    'viola': ('ビオラ', 41), 'oboe': ('オーボエ', 68),
    'clubkit': ('電子ドラム', 0), 'rockkit': ('ロックドラム', 0),
    'framekit': ('フレームドラム・手拍子', 0)
}
PROGRAMS = {k: v[1] for k, v in PATCHES.items()}
LABELS = {k: v[0]+'（合成）' for k, v in PATCHES.items()}
KITS = {'clubkit', 'rockkit', 'framekit'}
# Partial balance, attack, damping per second, release, overtone drift in cents.
COLOUR = {
    'finger': ([1,.31,.23,.10,.06],.004,1.8,.11,0),
    'pickbass': ([.96,.59,.32,.23,.18,.1,.08],.002,2.1,.09,0),
    'clean': ([.95,.61,.28,.12,.04,.18,.06],.003,1.7,.16,1),
    'steel': ([.84,.51,.4,.07,.25,.12,.06,.11],.002,2.1,.21,4),
    'distgtr': ([1,.42,.29,.19,.08],.003,1.2,.12,2),
    'mute': ([1,.33,.11,.13,.08],.0015,14,.07,0),
    'shami': ([.54,.88,.28,.53,.39,.23,.13,.2,.14],.001,5.5,.095,9),
    'koto': ([1,.28,.52,.07,.22,.06,.15],.003,2.9,.23,6),
    'lute': ([1,.67,.14,.28,.11,.08,.09],.002,3.4,.14,2),
    'reed': ([.70,.44,.31,.26,.09,.18,.12,.09],.025,.04,.08,7),
    'shaku': ([1,.17,.11,.05],.07,.12,.14,0),
    'whistle': ([1,.065,.135,.019],.025,.08,.09,0),
    'oboe': ([.34,.72,.52,.44,.31,.21,.19,.08],.032,.035,.12,1),
    'sax': ([.54,.64,.23,.13,.21,.09,.05],.045,.08,.14,2),
    'trumpet': ([.52,.84,.62,.44,.36,.2,.15,.1],.024,.12,.1,2),
    'bone': ([1,.74,.54,.36,.20,.05,.062],.045,.12,.12,1),
    'viola': ([.81,.41,.21,.3,.28,.11,.09,.07],.064,.035,.18,3),
    'fiddle': ([.85,.37,.36,.30,.12,.22,.19,.06,.05],.03,.045,.09,2),
    'clav': ([1,.18,.58,.1,.25,.06,.19],.002,5.1,.09,0)
}
TAU = math.tau
# Cache short, deterministic noise tables. Indexing is independent of block boundaries.
@functools.lru_cache(maxsize=16)
def noise_table(seed):
    return np.random.default_rng(seed).uniform(-1,1,65536).astype('f')

def drum(v,n,t,indices,take):
    raw = noise_table(take%8)
    noise = raw[indices & 65535]
    bright = noise - raw[(indices-1) & 65535]
    env = np.exp
    skin = v in ('framekit','taiko')
    rock = v == 'rockkit'
    if n in (35,36) or v == 'taiko' or n in (41,43,45,47,48,50):
        kick = n in (35,36) or v == 'taiko'
        base = (66 if skin else 56 if rock else 45) if kick else 91*2**((n-41)/12)
        if v == 'taiko':
            base = min(260, max(46, 66*2**((n-36)/12)))
        bend = .033 if skin else .015
        p = TAU*(base*t + (105 if skin else 156)*bend*(1-env(-t/bend)))
        y = np.sin(p)*env(-t*(7 if skin else 12 if rock else 8))
        y += (0.48 if skin else .2)*np.sin(p*1.58)*env(-t*15)
        y += (.58 if rock else .23)*bright*env(-t*240)
        return 1.32*np.tanh(1.8*y)
    if n in (38,37,39,40):
        ring = np.sin(TAU*(218 if skin else 176)*t)*env(-t*21)
        snaps = env(-t*(55 if n==37 else 17))
        if n==39:
            snaps = sum((t>=d)*env(-abs(t-d)*65) for d in (0,.013,.026,.039))
        return (.62*ring+snaps*(.54*bright+.46*noise))*(.9 if skin else 1.15)
    if n==56:
        partials=np.sin(TAU*t*540)+.67*np.sin(TAU*t*805)+.26*np.sin(TAU*t*1604)
        return .82*np.tanh(2*partials)*env(-t*12)+.14*bright*env(-t*114)
    if n==54:
        shakes=sum((t>=d)*env(-abs(t-d)*49) for d in (0,.022,.057,.085))
        return .34*shakes*bright+.26*np.sin(TAU*302*t)*env(-t*33)
    metal = sum(np.sin(TAU*f*t) for f in (4133,6535,7924,9661,11571))*.044
    if n==51:
        bell=.26*np.sin(TAU*821*t)+.12*np.sin(TAU*2183*t)+.1*np.sin(TAU*3702*t)
        return (.20*bright+metal+bell)*env(-t*5.8)
    if n==44:return (.30*bright+metal)*env(-t*36)+.23*np.sin(TAU*670*t)*env(-t*75)
    return (.46*bright+metal)*env(-t*(57 if n==42 else 12 if n==46 else 4.5))

@functools.lru_cache(maxsize=256)
def cycle(kind,n,soft):
    freq = 440*2**((n-69)/12)
    x = np.arange(2048)*TAU/2048
    out = np.zeros_like(x)
    for i in range(1,min(36, int(20200/freq))+1):
        factor = math.sin(i*math.pi*.32) if kind=='pulse' else 1
        out += np.sin(x*i)*factor/i**(1.94 if soft else 1.05)
    return np.append(out,out[0]).astype('f')

def osc(v,n,phase,soft=False):
    data=cycle(v,n,soft)
    x=(phase%1)*2048
    i=x.astype(np.int32)
    return data[i]+(data[i+1]-data[i])*(x-i)

def sound(v,n,dur,offset,count,vel,take):
    indices = np.arange(offset,offset+count)
    t = indices*(1/RATE)
    freq = 440*2**((n-69)/12)
    attack, release = .004, .14
    if v in KITS or v=='taiko':
        y=drum(v,n,t,indices,take)
        attack,release=.0007,.40
    elif v in COLOUR:
        weights, attack, damping, release, drift = COLOUR[v]
        phrased = damping < 1
        vib = .000065*np.sin(TAU*(5.15+.08*(take%4))*t)*np.minimum(t*2,1) if phrased else 0
        p = TAU*freq*(t+vib)
        y = np.sin(p)*weights[0]
        edge = (.43+.57*vel/127)*np.exp(-t*(damping if not phrased else .05))
        for i,w in enumerate(weights[1:],2):
            if freq*i>18700: break
            y += edge*w*np.sin(p*i*(1+.000008*drift*i))
        if drift: y += .26*np.sin(p*(1+drift*.000578))
        if v in ('distgtr','mute'):
            # Attack click, asymmetric clipping and two cabinet resonances.
            gain=5.2 if v=='distgtr' else 3.7
            y=np.tanh(y*gain+.08)-math.tanh(.08)
            y += .22*np.sin(p*2)*np.exp(-8*t)
        if v in ('shami','steel','mute','pickbass','koto','shaku','whistle','clean','distgtr'):
            noise=noise_table(take%8)[indices & 65535]
            y+=noise*(.20 if v=='shami' else .09)*np.exp(-t*60)
            if v in ('shaku','whistle'):y+=noise*(.046 if v=='shaku' else .02)
        y*=np.exp(-damping*t)*.76
    elif v in ('glass','ep'):
        p=TAU*freq*t
        ratio=3.51 if v=='glass' else 2
        amount=vel/127*(2.35 if v=='glass' else 1.37)
        y=np.sin(p+amount*np.sin(p*ratio)*np.exp(-t*5))*np.exp(-t*(2 if v=='glass' else .96))
        y+=.2*np.sin(p*1.002)*np.exp(-t*1.8)
        release=.22
    elif v=='sub':
        y=.97*np.sin(TAU*freq*t)+.16*np.sin(2*TAU*freq*t)
        release=.059
    else:
        p=freq*t
        if v=='saw':
            y=sum(osc(v,n,p*(1+spread*.0018)) for spread in (-4,-1.7,0,1.6,4.1))*.27
            attack=.013
        elif v=='reese':
            y=(osc(v,n,p*.991)+osc(v,n,p*1.009))*.42+.32*np.sin(TAU*p)
        elif v=='rave':
            y=.39*(osc(v,n,p)+osc(v,n,p*.996)+osc(v,n,p*2.006))
            attack=.016
        elif v=='pulse':
            y=osc(v,n,p)*.76
        else:
            light=np.exp(-t*(13 if v=='acid' else 7.2))*(vel/127)
            y=osc(v,n,p)*light+osc(v,n,p,True)*(1-light)
            if v=='pluck':y*=np.exp(-5*t)
            else:y=np.tanh(y*1.7)*.98
            release=.085
    env=np.minimum(1,t/attack)*np.maximum(0,1-np.maximum(0,t-dur)/release)**2
    return (y*env).astype('f')
