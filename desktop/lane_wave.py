"""Peak tiles for MIDI lanes. Only local, dry instruments. Never play or export."""
import base64

import numpy as np

import engine
import equipment
from library import F, Tempo

PAGE = 8
RATE = 300
BIN = F // RATE
assert BIN * RATE == F
LOCAL = frozenset(('native', 'sample', 'sfz', 'player'))


def peaks(x, cancel=lambda: False):
    """Summarize the actual signal, keeping sustains from earlier tiles."""
    row, page = x['track'], x['page']
    if type(page) is not int or page < 0 or row.get('mode') != 'midi':
        raise ValueError('MIDI波形の範囲が無効です。')
    if cancel():
        return dict(busy=True)
    voice = row['voice']
    device = equipment.devices().get(voice)
    if device and device.get('format') not in LOCAL:
        return dict(unavailable='external')
    if not device and voice not in engine.VOICES:
        return dict(unavailable='missing')
    # Strip.raw uses the same notes, tempo changes, controller data, articulation
    # and source parameters as playback. Never instantiate inserts or clip media.
    track = dict(row, clips=[], fx=[], eq=[0, 0, 0], pan=0, vol=0, automation=[], faderCurve=[])
    project = dict(id=x['id'], tempo=x['tempo'], tracks=[track])
    strip = engine.Strip(project, track, Tempo(project), {voice: device} if device else {})
    try:
        bins = np.empty(PAGE * RATE, dtype=np.uint8)
        for sec in range(PAGE):
            if cancel():
                return dict(busy=True)
            wave = strip.raw((page * PAGE + sec) * F, F)
            level = np.abs(wave).reshape(RATE, BIN * 2).max(axis=1)
            bins[sec*RATE:(sec+1)*RATE] = np.rint(np.sqrt(np.clip(level, 0, 1)) * 255)
        return dict(data=base64.b64encode(bins).decode('ascii'))
    finally:
        strip.close()
