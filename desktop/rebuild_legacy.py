"""Upgrade the old take selector in memory. Never write or delete media here."""
import re
import numpy as np
import soundfile as sf
import library as lib

# Full-track stereo RMS below -60 dBFS is treated as residual separation noise.
VOICE_RMS = .001


def audible_voice(i, clip):
    try:
        with sf.SoundFile(lib.media(i, clip['src'])) as f:
            if f.channels not in (1, 2) or not 0 < len(f) <= lib.F * 600:
                return False
            needed = len(f) * f.channels * VOICE_RMS ** 2
            for block in f.blocks(65536, dtype='float32', always_2d=True):
                needed -= float(np.sum(block * block, dtype='float64'))
                if needed <= 0:
                    return True
    except (OSError, RuntimeError):
        # Retain a missing voice as a relinkable clip.
        return True
    return False


def upgrade(p):
    rows = p['tracks']
    info = p.get('rebuild', {})
    stems = info.get('mix') == 'stems'
    if not (stems or info.get('mix') == 'samples' or
            any('sampleMap' in t or 'samplePlay' in t or t.get('sourceRole') == 'stem' for t in rows)):
        return p
    for r in p.get('references', []):
        r.setdefault('kind','reference')
    result = []
    vocal = next((t for t in rows if t.get('sourceRole') == 'stem' and t.get('stemIndex') == 3), None)
    for t in rows:
        role = t.get('sourceRole')
        capture = t.pop('samplePlay', False)
        t.pop('sampleMap', None)
        alt = t.pop('altGain', 0)
        t.pop('sampleGain', None)
        if role == 'stem':
            index = t['stemIndex']
            lib.must(type(index) is int and 0 <= index < 6)
            if index == 3:
                if t['clips'] and (len(t['clips']) > 1 or audible_voice(p['id'], t['clips'][0])):
                    t.update(mode='audio', sourceRole='vocal', mute=False, solo=False, notes=[], voice='')
                    result.append(t)
            else:
                for c in t['clips']:
                    p.setdefault('references', []).append(dict(name=t['name'], src=c['src'],
                        len=c['len'], stemIndex=index, kind='reference'))
            continue
        if role == 'notes' and t.get('stemIndex') == 3 and vocal is not None:
            p.setdefault('rebuild', {}).setdefault('archivedVoiceScores', []).append(
                dict(name=t['name'], notes=t['notes']))
            continue
        if capture or (stems and role == 'notes'):
            t.update(vol=alt, mode='midi')
        if stems and role == 'notes':
            t.update(mute=False, solo=False)
        result.append(t)
    p['tracks'] = result
    if info:
        info['mix'] = 'instruments'
        if 'reports' in info:
            info['reports'] = [r for r in info['reports'] if r.get('stem') != 3]
        info.pop('comparison', None)
    if 'view' in p and p['view'].get('track') not in {t['id'] for t in result}:
        p['view']['track'] = result[0]['id'] if result else ''
    return p


def unused_bytes(p):
    used = {r['src'].casefold() for r in p.get('references', [])}
    used.update(c['src'].casefold() for t in p['tracks'] for c in t['clips'])
    total = 0
    for item in lib.inside(p['id'], 'audio').glob('notes-*.wav'):
        if (re.fullmatch(r'notes-[0-9]+\.wav', item.name, re.I) and
                ('audio/' + item.name.casefold()) not in used and item.resolve() == item and item.is_file()):
            total += item.stat().st_size
    return total
