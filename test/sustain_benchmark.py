"""Repeatable direct transcription check for soft sustained notes, without separation."""
from pathlib import Path
import random
import sys
import json
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import library as lib
from desktop import neural, rebuild_compare as rc
from desktop.requests_win import Request


def run():
    net = neural.session(neural.PITCH)
    rows = []
    for bpm in (92, 168):
        for voice, root in [('bass', 36), ('vln', 60), ('flute', 65), ('organ', 48)]:
            rng = random.Random(765)
            p = lib.create('Synthetic', bpm)
            t = lib.track('Line', voice=voice)
            t.update(expressive=True)
            p['tracks'] = [t]
            for bar in range(10):
                for beat in (0, .5, 1, 2, 3):
                    k = root + rng.choice([0, 2, 3, 5, 7, 8, 10, 12])
                    length = (.5 if beat < 1 else 1) * rng.uniform(.75, 1.05)
                    t['notes'].append([4*bar+beat, length, k, rng.randrange(55, 105), 0])
            audio = rc.render(p, [t], round(lib.F * lib.duration(p)))
            detected = neural.detect(audio, net, Request(), neural.LABELS[2])
            result = rc.compare(audio, audio, truth=rc.score(p, [t]),
                                notes=[(a, k) for a, _, k, _ in detected])['pitch']
            rows.append([bpm, voice, len(detected), result['matched'], round(result['f1'], 3)])
    return rows


if __name__ == '__main__':
    print(json.dumps(run()))
