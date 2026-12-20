"""Run with python test/rebuild_benchmark.py in a configured Fugavia checkout.
Requires the local rebuild models. Outputs metrics as JSON, never stores a song.
"""
import json
import sys
import tempfile
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import library as lib  # Resolve the configured dependency directory first.
import numpy as np
import soundfile as sf
import engine
import equipment
from desktop import atlas, neural, rebuild, rebuild_fit, rebuild_compare as rc
from desktop.requests_win import Request
from library import F, must


def fixture():
    """16 bars of synthesized instruments. Assign expected stems before inference."""
    p = lib.create('Benchmark', 144)
    parts = {}
    for i, voice, gain, pan in [(0, 'rockkit', -3, 0), (1, 'finger', -3, 0),
                                (2, 'viola', -4, -.25), (4, 'wire_amp', -7, .25)]:
        t = lib.track(voice, i, voice)
        t.update(vol=gain, pan=pan, expressive=True, drum=i == 0)
        parts[i] = t
        p['tracks'].append(t)

    def add(i, at, length, key, velocity):
        parts[i]['notes'].append([bar*4+at, length, key, velocity+accent, 9 if i == 0 else i])

    for bar, root in enumerate([40, 36, 43, 38, 40, 36, 33, 35, 40, 43, 38, 36, 33, 35, 40, 40]):
        accent = [-8, 0, 6, 2][bar//4]
        for beat in (0, 1.5, 2) if bar % 2 else (0, 2, 2.75):
            add(0, beat, .32, 36, 104 if beat == 0 else 91)
        for beat in (1, 3):
            add(0, beat, .28, 38, 95)
        for j in range(8):
            add(0, j/2, .11, 42, 70 if j % 2 == 0 else 55)
        for beat, interval, length in [(0, 0, .9), (1, 7, .4), (1.5, 0, 1.15), (3, 12, .8)]:
            add(1, beat, length, root+interval, 95 if beat == 0 else 81)
        line = [(76, 74, 71), (72, 71, 67), (74, 71, 67), (69, 71, 74),
                (76, 79, 78), (76, 72, 71), (72, 71, 69), (71, 75, 71)]
        for j, note in enumerate(line[bar % 8] if bar != 15 else (71, 67, 64)):
            add(2, (0, 1.5, 2)[j], (1.34, .44, 1.8)[j], note, (86, 75, 91)[j])
        for beat in (.5, 1.5, 2.5, 3.5) if bar % 4 != 3 else (0, 2):
            for interval in (12, 19):
                add(4, beat, .32 if bar % 4 != 3 else 1.5, root+interval, 83)
    for t in p['tracks']:
        t['notes'].sort()
    return p, parts


def reference(p, parts, frames):
    """Tap each playing strip independently of the comparator's replay code."""
    index = {t['id']: key for key, t in parts.items()}
    out = {}
    with engine.Mixer(lib.validate(p)) as mixer:
        for strip in mixer.strips:
            out[index[strip.track['id']]] = np.concatenate(
                [strip.render(at, min(4096, frames-at)) for at in range(0, frames, 4096)])
    must(out.keys() == parts.keys() and all(abs(y).max() > .001 for y in out.values()))
    return out


def evaluate(p, parts, clean, result):
    """One track per known class. Preserve each score's native tempo map.
    Hold track gain, pan and all processing fixed across the four cells.
    """
    report = {}
    for index, t in parts.items():
        estimated = rc.instruments(result, index)
        voices = {u['voice'] for u in estimated}
        must(len(voices) <= 1, '同じ分離パートに複数の音色があります')
        voice = next(iter(voices), None)
        known = rc.score(p, [t])
        # Merge splits in chronological order so that round-robin sample choices
        # don't restart at every pitch range. Only notes and tempo come from transcription.
        estimated_line = dict(t, notes=sorted(n for row in estimated for n in row['notes']))
        auto = dict(p, tempo=result['tempo'], tracks=[estimated_line])
        ref = clean[index]
        n = max(len(ref), round(lib.duration(auto)*F))
        if n > len(ref):
            ref = np.pad(ref, ((0, n-len(ref)), (0, 0)))

        def measure(doc, line, instrument):
            if instrument is None:
                return None  # No automatic choice. Never substitute a correct answer.
            tracks = [dict(line, voice=instrument)]
            audio = rc.render(doc, tracks, n)
            return rc.compare(ref, audio, truth=known, notes=rc.score(doc, tracks))

        report[index] = dict(voice=t['voice'], selected=voice,
                             A=measure(p, t, t['voice']), B=measure(p, t, voice),
                             C=measure(auto, estimated_line, t['voice']),
                             D=measure(auto, estimated_line, voice))
    return report


def unmatched(p, parts, i, events):
    """Describe unmatched starts. Pitch relationships are clues, not proven causes."""
    tm = lib.Tempo(p)
    notes = parts[i]['notes'] if i in parts else []
    expected = sorted((tm.sec(a), tm.sec(a+d), k) for a, d, k, _, _ in notes)
    used = set()
    counts = dict(sameKey=0, nearStart=0, octave=0, partial=0, other=0)
    for start, key in sorted(events):
        match = next((j for j, (a, _, k) in enumerate(expected)
                      if j not in used and k == key and abs(a-start) <= .050000000001), None)
        if match is not None:
            used.add(match)
            continue
        playing = [k for a, b, k in expected if a-.05 <= start < b+.05]
        if key in playing:
            counts['sameKey'] += 1
        elif any(k == key and abs(start-a) < .12 for a, _, k in expected):
            counts['nearStart'] += 1
        elif i != 0 and any(abs(key-k) in (12, 24, 36) for k in playing):
            counts['octave'] += 1
        elif i != 0 and any(key-k in (19, 28, 31, 34) for k in playing):
            counts['partial'] += 1
        else:
            counts['other'] += 1
    return counts


def clean_transcription(clean, truth):
    """Repeat the note stage on pristine parts to isolate the effect of separation."""
    net = neural.session(neural.PITCH)
    job = Request()
    out = {}
    for i, audio in clean.items():
        if i == 0:
            notes = neural.drums(neural.onsets(audio), len(audio)/F)
        else:
            notes = neural.detect(audio, net, job, neural.LABELS[i])
        notes, added = atlas.fill(notes, audio, i == 0)
        events = [(a, key) for a, _, key, _ in notes]
        out[i] = dict(rc._match(truth[i], events), supplement=added)
    return out


def fit_comparison(result, originals, truth, stems):
    """Replay the same separated targets without touching the saved project or rerunning estimation."""
    before = deepcopy(result)
    before['tracks'] = [deepcopy(originals.get(t['id'],t)) for t in result['tracks']]
    before['rebuild']['reports'] = []
    prior = {s['stemIndex']:s for s in rc.compare_project(before,truth)}
    # Isolate the level/EQ/expression changes from the choice of instrument.
    fixed = deepcopy(before)
    for original, selected in zip(fixed['tracks'], result['tracks']):
        original['voice'] = selected['voice']
    unadjusted = {s['stemIndex']:s for s in rc.compare_project(fixed,truth)}
    metrics = ('levelDb','envelopeCorrelation','timbreMeanDb','replaySilent','referenceSilent')
    def summary(row):
        return {k:row.get(k) for k in metrics}
    rows = []
    for stem in stems:
        i = stem['stemIndex']
        def voices(doc):
            return sorted({t['voice'] for t in rc.instruments(doc,i)})
        rows.append(dict(stemIndex=i, fitted=stem['fitted'], beforeVoices=voices(before),
                         afterVoices=voices(result), before=summary(prior[i]),
                         sameVoiceBefore=summary(unadjusted[i]), after=summary(stem)))
    return rows


def run():
    # Standalone test process only. Keep user projects and registered devices out.
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        with patch.object(lib, 'PROJECTS', root/'projects'), patch.object(equipment, 'ROOT', root/'devices'):
            p, parts = fixture()
            frames = round((lib.Tempo(p).sec(16*4) + 1.2) * F)
            clean = reference(p, parts, frames)
            mix = sum(clean.values())
            must(abs(mix).max() < 1, 'テスト音声がクリップしています')
            path = root/'mix.wav'
            sf.write(path, mix, F, subtype='FLOAT')
            # Capture the actual initial fader, voice, EQ, FX and CC before fitting.
            originals = {}
            original_fit = rebuild_fit.fit
            def capture(p,lines,*args,**kwargs):
                originals.update((t['id'],deepcopy(t)) for t in lines)
                return original_fit(p,lines,*args,**kwargs)
            with patch.object(rebuild_fit,'fit',capture):
                result = rebuild.build(dict(path=str(path), title='Rebuild test'))
            truth = {i: rc.score(p, [parts[i]]) if i in parts else [] for i in range(len(neural.LABELS))}
            stems = rc.compare_project(result, truth)
            lib.save(result)
            must(lib.read(result['id'])['rebuild']['comparison']['parts'] == stems)
            extra = {}
            for stem in stems:
                i = stem['stemIndex']
                events = rc.score(result, rc.instruments(result, i))
                extra[i] = unmatched(p, parts, i, events)
                must(sum(extra[i].values()) == len(events) - stem['pitch']['matched'])
            added = {r['stem']: r['supplement'] for r in result['rebuild']['reports']}
            tuning={r['stem']:{k:r[k] for k in ('voice','volume','expressionPoints','eq','trials') if k in r}
                    for r in result['rebuild']['reports']}
            fitted = fit_comparison(result,originals,truth,stems)
            return dict(fitComparison=fitted,tuning=tuning,bpm=p['tempo'][0][1], estimatedBpm=result['tempo'][0][1],
                        supplement=added, unmatched=extra,
                        factory=sorted(k for k in equipment.devices() if k.startswith('bank_')),
                        parts=evaluate(p, parts, clean, result), stems=stems,
                        cleanPitch=clean_transcription(clean, truth))


if __name__ == '__main__':
    print(json.dumps(run(), allow_nan=False))
