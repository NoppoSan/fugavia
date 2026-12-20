"""Entry points for arranger and compatible playback of earlier guided proposals."""
import math
import re

from desktop.composition import import_score
from engine import VOICES
from library import must, track, validate

TEXT = {'type': 'string'}
KEYS = 'C C# D Eb E F F# G Ab A Bb B'.split()
SCALES = {'major': (0, 2, 4, 5, 7, 9, 11), 'minor': (0, 2, 3, 5, 7, 8, 10),
          'dorian': (0, 2, 3, 5, 7, 9, 10)}
METERS = ('4/4', '3/4', '6/8', '12/8')
DURATIONS = (0, 60, 150, 240)
LEADS = 'pno vln vc horn flute harp hps organ lead'.split()
# Each ensemble defines the foundation, inner harmony, motion, and percussion.
ENSEMBLES = {'orchestra': ('bass', 'vln', 'vshort', 'timp'),
             'chamber': ('vc', 'vln', 'harp', None),
             'acoustic': ('bass', 'vc', 'pno', 'kit'),
             'electronic': ('guitar', 'pad', 'lead', 'kit'),
             'solo': (None, 'pno', 'pno', None)}
def choice(keys):
    return dict(type='string', enum=list(keys))

PHRASE = dict(line=TEXT, roots=TEXT, energy=choice('12345'))
FIELDS = dict(title=TEXT, story=TEXT, bpm={'type': 'integer'}, meter=choice(METERS),
              tonic=choice(KEYS), mode=choice(SCALES), lead=choice(LEADS), reply=choice(LEADS),
              ensemble=choice(ENSEMBLES), motion=choice(('driving', 'flowing', 'sparse')),
              ending=choice(('quiet', 'strong', 'open')), A=PHRASE, B=PHRASE, C=PHRASE)
def cells(line):
    return re.sub(r'\s+', '', line).strip('|').split('|')

def check(p, full=False):
    letters = 'ABCDEF' if full else 'ABC'
    must(isinstance(p, dict) and set(p) == set(FIELDS) | set(letters), '作曲案の項目が不足しています。')
    for k, spec in FIELDS.items():
        if 'enum' in spec:
            must(p[k] in spec['enum'], '編成または調の指定を確認できません。')
    for k, limit in [('title', 60), ('story', 300)]:
        must(isinstance(p[k], str) and 0 < len(p[k].strip()) <= limit, '曲名または説明が不正です。')
    must(type(p['bpm']) is int and 55 <= p['bpm'] <= 185, 'テンポが範囲外です。')
    for k in letters:
        f = p[k]
        must(isinstance(f, dict) and set(f) == {'line', 'roots', 'energy'}
             and all(isinstance(x, str) and len(x) <= 160 for x in f.values()), '旋律の書式が不正です。')
        bars = cells(f['line'])
        must(len(bars) == 4 and all(re.fullmatch(r'[0-9-]{1,24}', b) for b in bars)
             and len(set(re.findall('[1-9]', f['line']))) >= 2, '旋律を4小節に分けられません。もう一度依頼してください。')
        must(re.fullmatch('[1-7]{4}', f['roots']) and f['energy'] in list('12345'), '和音または強弱が不正です。')
    must(cells(p['A']['line']) != cells(p['B']['line']), '主題と応答が同じです。もう一度依頼してください。')
    return p

def layout(p, seconds):
    must(type(seconds) is int and seconds in DURATIONS, '長さを選んでください。')
    n, d = map(int, p['meter'].split('/'))
    beats = n * 4 / d
    count = max(3, round(seconds * p['bpm'] / (240 * beats))) if seconds else 2
    return [n, d], beats, count

def roles(p):
    if p['ensemble'] == 'solo':
        return {'主旋律': 'pno', '左手': 'pno'}
    second = p['reply']
    if second == p['lead']:
        second = 'vc' if second != 'vc' else 'flute'
    voices = [p['lead'], second, *ENSEMBLES[p['ensemble']]]
    names = ['主旋律', '応答', '低音', '和音', '動き', '打楽器']
    return {k: v for k, v in zip(names, voices) if v}

# A variation is an answer, a change of accompaniment or a new player.
# Reprise the same recognisable cells instead of sequentially transposing them.
def form(count, full=False):
    if full:
        # Keep every new idea, give a full chorus its return, and save a bridge for the peak.
        inner = 'ABCDACDBEFBACDAF' * (count // 16 + 1)
        if count < 8:
            return 'ACDEFB' if count == 6 else 'ABCDEFB'
        return 'ABCD' + inner[:count-8] + 'EFAB'
    if count == 2:
        return 'AB'
    if count <= 5:
        return {3: 'ACB', 4: 'ABCA', 5: 'ABCAB'}[count]
    mid = 'CABBCACB' * (count // 8 + 1)
    return 'AB' + mid[:count-5] + 'CAB'

def contour(line):
    for bar in cells(line):
        out = []
        for i, symbol in enumerate(bar):
            if symbol != '-':
                out.append([i, int(symbol)])
        yield [(start / len(bar), ((out[j+1][0] if j+1 < len(out) else len(bar))-start) / len(bar), degree)
               for j, (start, degree) in enumerate(out) if degree]

def nearest(note, target):
    return note + 12 * round((target - note) / 12)

def harmony(triad, previous):
    # Evaluate all close inversions in the inner register for minimum movement.
    options = []
    for i in range(3):
        ns = triad[i:] + [k + 12 for k in triad[:i]]
        for shift in (-24, -12, 0, 12):
            chord = [k+shift for k in ns]
            if 47 <= min(chord) and max(chord) <= 72:
                options.append(chord)
    return min(options, key=lambda c: sum(abs(x-y) for x, y in zip(c, previous)))

def generate(q):
    if isinstance(q.get('plan'), dict) and 'sections' in q['plan']:
        from desktop import arranger
        return arranger.render(q)
    # Existing draft plans created by the older composer stay auditionable.
    must(q.get('approved') is True, '作曲案を確認してください。')
    full = q.get('seconds') in (150, 240)
    p = check(q['plan'], full)
    meter, beats, count = layout(p, q['seconds'])
    dest = validate(q['doc'])
    must(not dest['tracks'] and dest['meter'] == meter and dest['tempo'] == [[0, p['bpm']]],
         '作成先の曲が変わりました。')
    density = q.get('density', 0)
    must(type(density) is int and -1 <= density <= 1, '音の厚さを選んでください。')
    job = q.get('_job')
    parts = {}
    solo = p['ensemble'] == 'solo'
    drive = p['motion'] == 'driving'
    sparse = p['motion'] == 'sparse'
    compound = meter[1] == 8
    clock = 1.5 if compound else 1
    grid = int(beats * 2)
    bass_level = 39 if p['ensemble'] != 'chamber' else 46
    center = 60 + KEYS.index(p['tonic'])
    if center > 66:
        center -= 12
    scale = SCALES[p['mode']]
    def degree(i):
        octaves, offset = divmod(i-1, 7)
        return center + scale[offset] + octaves*12
    pans = [-.10, .24, -.04, .18, -.31, .04]
    levels = [2, -1, -3, -8, -6, -1]
    for i, (role, voice) in enumerate(roles(p).items()):
        item = track(role+'　'+VOICES[voice], i, voice)
        item.update(channel=9 if voice == 'kit' else i, drum=voice == 'kit',
                    expressive=True, pan=0 if solo else pans[i], vol=levels[i], cc={})
        if role == '動き' and voice in ('harp', 'pno'):
            item['vol'] -= 4
        parts[role] = item
    shift = {'vc': -12, 'horn': -12, 'flute': 12}
    flow = form(count, full)
    previous = [52, 57, 60]
    markers = []
    occurrences = {k: 0 for k in flow}
    for section, name in enumerate(flow):
        if job:
            job.check()
            job.phase(f'端末で編曲　{section+1}/{count}　{section*4+1}〜{section*4+4}小節')
        phrase = p[name]
        seen = occurrences[name]
        occurrences[name] += 1
        last = section == count-1
        peak = section == count-2 and count > 3
        quiet = last and p['ending'] == 'quiet'
        theme = {'A': '主題', 'B': '応答', 'C': '展開', 'D': '展開の答え', 'E': '間奏', 'F': '山場へ'}[name]
        markers.append([section * 4 * beats, '終結' if last else ('再現' if name == 'A' and seen else theme)])
        power = int(phrase['energy']) + density + (1 if peak else 0)
        if seen and not last:
            power += (-1, 1, 0)[(seen-1) % 3]
        if name == 'E':
            power = min(2, power)
        if last and p['ending'] == 'strong':
            power = max(4, power)
        for j, line in enumerate(contour(phrase['line'])):
            number = section * 4 + j
            at = number * beats
            end = last and j == 3
            settle = end and p['ending'] != 'open'
            intensity = max(1, min(5, power - (j if quiet else 0)))
            velocity = 56 + 9 * intensity + [0, -3, 4, -2][j]
            root = 1 if settle else int(phrase['roots'][j])
            triad = [degree(root+i) for i in (0, 2, 4)]
            chord = harmony(triad, previous)
            previous = chord
            low = nearest(triad[0], bass_level)
            def put(role, offset, length, pitch, vel):
                if role not in parts or length <= .001:
                    return
                t = parts[role]
                t['notes'].append([round(at+offset, 7), round(length, 7), pitch,
                                   max(24, min(119, round(vel))), t['channel']])
            # Sing the written rhythm. Give a contrasting passage to the second player.
            handoff = not solo and name in ('C', 'E') and not last and (seen % 2 == 0 or j < 2)
            singer, answer = ('応答', '主旋律') if handoff else ('主旋律', '応答')
            if settle:
                note = 8 if line and line[0][2] > 5 else 1
                line = [(pos, min(length, .5-pos), k) for pos, length, k in line if pos < .5]
                if line and line[-1][2] == note:
                    line[-1] = (line[-1][0], 1-line[-1][0], note)
                else:
                    line.append((.5, .5, note))
            for i, (pos, length, k) in enumerate(line):
                pitch = degree(k)+shift.get(parts[singer]['voice'], 0)
                if seen % 2 and j == 2 and i == len(line)-1 and length >= .25 and not end:
                    # Vary a held tail with a short step to a nearby chord tone.
                    options = [nearest(t, pitch) for t in triad]
                    alt = min((x for x in options if x != pitch), key=lambda x: abs(x-pitch))
                    put(singer, pos*beats, .72*length*beats, pitch, velocity)
                    put(singer, (pos+.75*length)*beats, .22*length*beats, alt, velocity-7)
                else:
                    gate = .89 if length*beats < .65 and drive else .98
                    stress = 5 if pos == 0 else -3 if i % 2 else 0
                    put(singer, pos*beats, length*beats*gate, pitch, velocity + stress + 4*math.sin(pos*math.pi))
            if not solo and not end:
                # Place the answer in an actual breath or underneath a long note.
                end_frac = max((a+b for a, b, _ in line), default=0)
                room = (1-end_frac)*beats
                if j in (1, 3) or room >= clock or (int(phrase['energy']) >= 4 and section > 0):
                    target = 78 if parts[answer]['voice'] == 'flute' else 57 if parts[answer]['voice'] in ('horn','vc') else 68
                    a0 = max(.5*beats, end_frac*beats) if room >= .42 else beats-clock
                    step = (beats-a0)/2
                    for z, ix in enumerate(((2, 1) if (j+seen) % 2 else (1, 0))):
                        if step < .35 and z == 0:
                            continue
                        k = nearest(triad[ix], target)
                        put(answer, a0+z*step, step*.89, k, velocity-12+z*3)
            if not solo:
                split = drive and intensity >= 3 and not end
                put('低音', 0, (beats/2 if split else beats)*.94, low, velocity-1)
                if split:
                    put('低音', beats/2, beats*.41, low if j % 2 else low+7, velocity-8)
                if intensity >= 2 or j % 2 == 0 or end:
                    for z, n in enumerate(chord[-(3 if intensity > 2 else 2):]):
                        put('和音', z*.012, beats*.96-z*.012, n, velocity-14-z*2)
            role = '左手' if solo else '動き'
            floor = low if solo else nearest(triad[0], 56 if parts[role]['voice'] != 'vshort' else 61)
            figures = [(0,2,1,2,3,2,1,2), (0,1,2,3,2,1), (0,2,3,1,2,1,3,2)]
            pattern = figures[(section+seen+j//2) % len(figures)]
            unit = beats/grid
            if end:
                put(role, 0, beats*.86, floor, velocity-7)
                if solo:
                    put(role, .035, beats*.82, floor+7, velocity-11)
            else:
                stride = 1 if intensity >= 3 and not sparse else 2 if intensity >= 2 else 4
                for i in range(0, grid, stride):
                    if not solo and ((j == 3 and i >= grid-1) or (j == 1 and i == grid-1)):
                        continue
                    ix = pattern[i//stride % len(pattern)]
                    k = floor+(triad[ix%3]-triad[0])+12*(ix//3)
                    put(role, i*unit, unit*stride*(.61 if drive else .91), k,
                        velocity-11 + (6 if i % (3 if compound else 2) == 0 else -3) + (i+j)%4)
            if '打楽器' in parts and name != 'E' and not (quiet and j >= 2):
                if parts['打楽器']['voice'] == 'timp':
                    if (j in (0, 2) or intensity > 2 or end):
                        put('打楽器', 0, min(1.4, .48*beats), nearest(low, 44), velocity+2)
                    if intensity >= 4 and not end:
                        put('打楽器', beats*.5, .53, nearest(triad[2], 46), velocity-10)
                        if j % 2:
                            put('打楽器', beats-.5, .33, nearest(low, 44), velocity-4)
                else:
                    put('打楽器', 0, .29, 36, velocity+5)
                    if not end:
                        for i in range(grid):
                            if intensity > 2 or i % 2 == 0:
                                put('打楽器', i*unit, .16, 42, velocity-31-(i % 2)*8)
                        for i in range(1, round(beats/clock)):
                            put('打楽器', i*clock, .26, 38 if i%2 else 36, velocity-4)
            for t in parts.values():
                if t['voice'] in ('vln','vc','horn','flute','bass','pad','organ'):
                    start = 80 + intensity*6
                    t['cc'].setdefault('11', []).extend([[at, start-5], [at+.58*beats, start+11],
                                                        [at+.97*beats, 55 if end and quiet else start-9]])
                elif t['voice'] == 'pno':
                    t['cc'].setdefault('64', []).extend([[at+.02, 109], [at+.94*beats, 0]])
    for t in parts.values():
        t['notes'].sort()
    tracks = list(parts.values())
    proposal = import_score(dest, dict(tracks=tracks, markers=markers))
    # Shared room, not unrelated reverb tails on each instrument.
    proposal['fx'] = [dict(device='hall', params=dict(mix=16 if drive else 21, decay=1.65 if drive else 2.35,
                                                        damp=46, pre=22), bypass=False, range=None)]
    validate(proposal)
    if job:
        job.check()
    total = sum(len(t['notes']) for t in tracks)
    return dict(doc=proposal, edit=True, steps=[], length=beats*count*4, notes=total,
                text=f'{count*4}小節　{len(parts)}パート　{total}音', label=p['story'])
