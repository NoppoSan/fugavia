"""Offline skill procedure and payload sizes. No external client or user project."""
from copy import deepcopy
import json
from pathlib import Path
import random
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import library as lib
from desktop import mcp_read, mcp_edit
import rebuild_benchmark as bench


class Bench:
    """Use production read and edit boundaries, with local test snapshots."""
    def __init__(self, doc, original, beats, groups=()):
        self.state = dict(doc=doc, original=original, epoch='test', groups=list(groups),
                          version=1, length=beats)
        self.sizes = []

    def call(self, tool, **args):
        edit = tool in mcp_edit.FIELDS
        if edit:
            args['version'] = self.state['version']
        request = dict(tool=tool, arguments=args, state=self.state, **self.state)
        response = mcp_edit.prepare(request) if edit else mcp_read.query(request)
        if 'refused' in response:
            raise ValueError(response['refused'])
        data = response['data']
        if edit:
            self.state['version'] += 1
            self.state['doc'] = response['doc']
            data['version'] = self.state['version']
        # The desktop includes a text rendition as well as structuredContent.
        # This last column estimates that envelope with compact Python JSON.
        result = dict(content=[dict(type='text', text=lib.dump(data).decode('utf8'))],
                      structuredContent=data)
        wire = dict(jsonrpc='2.0', id=1, result=result)
        self.sizes.append([tool, len(lib.dump(args)), len(lib.dump(data)), len(lib.dump(wire))])
        return data


def study():
    original, parts = bench.fixture()
    project = deepcopy(original)
    ident = parts[1]['id']
    next(t for t in project['tracks'] if t['id'] == ident).update(voice='pickbass', vol=-8)
    session = Bench(project, original, 64)
    call = session.call
    span = dict(track=ident, start=4, end=16)

    def measure():
        level = call('measure', **span)
        difference = call('compare', **span)
        return {k:round(difference[k], 4) for k in
                ('levelDb', 'envelopeCorrelation', 'timbreMeanDb')} | {'rmsDb':round(level['rmsDb'],4)}

    start = time.perf_counter()
    call('get_selection')
    tracks = call('get_project')['tracks']
    target = next(t for t in tracks if t['id'] == ident)
    voices = call('list_instruments')['devices']
    call('list_effects')
    call('get_notes', **span)
    before = measure()
    call('set_track', track=ident, volume=round(target['volume']-before['levelDb']))
    gain = measure()
    assert abs(gain['levelDb']) < abs(before['levelDb'])
    # Controlled example: same score, choose another playing technique from the catalog.
    finger = next(d['id'] for d in voices if '指弾きベース' in d['name'])
    call('set_track', track=ident, instrument=finger)
    after = measure()
    if after['timbreMeanDb'] > gain['timbreMeanDb']:
        call('set_track', track=ident, instrument=target['instrument'])
        assert measure() == gain
        raise AssertionError('instrument change reverted')
    assert abs(after['levelDb']) <= 1.5 and after['envelopeCorrelation'] >= .7
    assert after['timbreMeanDb'] <= 8 and after['timbreMeanDb'] < before['timbreMeanDb']
    return dict(before=before, volumeOnly=gain, after=after, calls=len(session.sizes),
                seconds=round(time.perf_counter()-start, 3))


def payloads():
    p = lib.create('Study', 120)
    for i in range(12):
        t = lib.track('Part '+str(i+1), voice='ep')
        t['notes'] = [[k/2, .45, 48+i+[0,3,7,10,8,7,3,0][k%8], 80+k%10, i] for k in range(960)]
        t.update(vol=-12, channel=i)
        p['tracks'].append(t)
    track = p['tracks'][0]['id']
    span = dict(track=track, start=4, end=16)
    groups = [dict(kind='range', name='Study', tracks=[track], start=4, end=16, color='#335599')]
    original = deepcopy(p)
    original['tracks'][0]['vol'] = -15
    b = Bench(p, original, 480, groups)
    for name in ['get_selection','get_project','list_instruments','list_effects','get_notes']:
        b.call(name)
    for name in ['get_notes','get_analysis','measure','compare']:
        b.call(name, **span)
    b.call('set_track', track=track, volume=-10)
    rng = random.Random(41)
    ops = [dict(op='add',beat=4+k/4,duration=.2,pitch=60,velocity=rng.randint(60,100)) for k in range(48)]
    b.call('edit_notes', track=track, operations=ops)
    notes = b.call('get_notes', **span)['notes']
    added = [n for n in notes if n['pitch'] == 60]
    assert len(added) == 48
    assert all(60 <= n['velocity'] <= 100 and n['beat'] == 4+i/4 for i, n in enumerate(added))
    return b.sizes


if __name__ == '__main__':
    print(json.dumps(dict(study=study(), sizes=payloads())))
