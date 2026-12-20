"""Offline part comparisons. Times are seconds, deltas are replay minus reference.
Only compare_project adds a report to a document. Saving is the caller's decision.
"""
from collections import defaultdict
from contextlib import ExitStack

import numpy as np
from scipy import fft, signal
import soundfile as sf

import library as lib
from library import F, must


def _stereo(x):
    x = np.asarray(x)
    if x.ndim == 1:
        x = x[:, None]
    must(x.ndim == 2 and x.shape[1] in (1, 2) and len(x) > 0
         and x.dtype.kind in 'fiu' and np.isfinite(x).all(), '音声の形式を確認してください')
    return np.broadcast_to(x, (len(x), 2))


def _frames(x, size, hop):
    """Centred Hann spectra in bounded batches, preserving both channel powers."""
    window = np.hanning(size)[:, None]
    half = size // 2
    for start in range(0, len(x), hop * 32):
        stop = min(len(x), start + hop * 32)
        left, right = start - half, stop + half - 1
        block = np.pad(x[max(0, left):right], ((max(0, -left), max(0, right-len(x))), (0, 0)))
        frames = np.lib.stride_tricks.sliding_window_view(block, size, axis=0)[::hop]
        yield abs(fft.rfft(frames.swapaxes(1, 2) * window, axis=1)) ** 2


def _spectrum(x, sr):
    size = 2 * round(.2 * sr)
    powers = sum(block.sum(axis=0) for block in _frames(x, size, size // 2))
    # Exact geometric boundaries, approximately 20 Hz to 20 kHz.
    edges = 1000 * 2 ** ((np.arange(-17, 15) - .5) / 3)
    indices = np.searchsorted(edges, fft.rfftfreq(size, 1 / sr), side='right')
    energy = np.array([np.bincount(indices, c, minlength=len(edges)+1)[1:-1]
                       for c in powers.T]).T
    total = energy.sum()
    if total:
        energy /= total
    return energy


def _bands(a, b):
    rows = []
    for i, (x, y) in enumerate(zip(a, b)):
        # Exclude bands below -60 dB in both takes. A missing band still counts.
        if max(x.sum(), y.sum()) < 1e-6:
            continue
        ref, alt = 10 * np.log10(np.maximum([x.sum(), y.sum()], 1e-8))
        def balance(z):
            if z.sum() < 1e-6:
                return None
            left, right = np.maximum(z / z.sum(), 1e-6)
            return float(10 * np.log10(left / right))
        l, r = balance(x), balance(y)
        pan = r - l if l is not None and r is not None else None
        rows.append(dict(hz=round(1000 * 2 ** ((i-17)/3), 2), referenceDb=float(ref),
                         replayDb=float(alt), deltaDb=float(alt-ref), referencePanDb=l,
                         replayPanDb=r, panDeltaDb=pan))
    return rows


def _onsets(x, sr):
    """Positive spectral flux, 10 ms hops. Detect simultaneous attacks as one."""
    hop = round(sr * .01)
    last = 0
    rises, energy = [], []
    for power in _frames(x, 4 * hop, hop):
        energy.extend(power.sum(axis=(1, 2)))
        mag = np.sqrt(power.sum(axis=2))
        rises.extend(np.maximum(0, np.diff(mag, axis=0, prepend=last)).sum(axis=1))
        last = mag[-1:]
    scale = max(rises)
    if scale == 0:
        return []
    peaks, _ = signal.find_peaks(np.r_[0., rises, 0.] / scale, distance=4,
                                 height=.055, prominence=.04)
    # A hard release can also spread energy into adjacent frequency bins.
    return [(float((k-1)*hop/sr), 0) for k in peaks
            if energy[min(len(energy)-1, k)] >= .8 * energy[max(0, k-2)]]


def _match(reference, replay):
    """Maximum one-to-one matches within 50 ms, separately per MIDI key."""
    def group(events):
        result = defaultdict(list)
        for t, k in events:
            must(np.isfinite(t) and t >= 0 and 0 <= k <= 127 and int(k) == k)
            result[k].append(float(t))
        return result

    a, b = group(reference), group(replay)
    hits = 0
    for key in a.keys() & b.keys():
        seq = sorted(b[key])
        i = 0
        for t in sorted(a[key]):
            while i < len(seq) and seq[i] < t - .050000000001:
                i += 1
            if i < len(seq) and seq[i] <= t + .050000000001:
                hits += 1
                i += 1
    n, m = len(reference), len(replay)
    return dict(reference=n, replay=m, matched=hits, f1=2*hits/(n+m) if n+m else None)


def _envelope(x, sr, n, interval=.1):
    hop = round(interval * sr)
    # Keep the time base even for different lengths and incomplete last frames.
    env = np.zeros((n+hop-1)//hop)
    for start in range(0, len(x), hop * 128):
        y = np.square(x[start:start+hop*128], dtype=np.float64)
        sums = np.add.reduceat(y.sum(axis=1), np.arange(0, len(y), hop))
        env[start//hop:start//hop+len(sums)] = sums
    return np.sqrt(env / (2 * np.minimum(hop, n-np.arange(len(env))*hop))), float(env.sum())


def compare(reference, replay, sr=F, *, truth=None, notes=None):
    """Compare aligned mono/stereo arrays at a common rate. Scores use (seconds, key).
    No ground truth means no pitch score. Nulls indicate unmeasurable properties.
    """
    must(type(sr) is int and 8000 <= sr <= 192000)
    must((truth is None) == (notes is None), '音高の比較には両方の譜面が必要です')
    a, b = _stereo(reference), _stereo(replay)
    n = max(len(a), len(b))
    x, px = _envelope(a, sr, n)
    y, py = _envelope(b, sr, n)
    first, second = _onsets(a, sr), _onsets(b, sr)
    report = dict(lagMs=None, alignedCorrelation=None, alignedOnset=None,
                  referenceSilent=not px, replaySilent=not py, levelDb=None,
                  referenceRmsDb=float(10*np.log10(px/(2*n))) if px else None,
                  replayRmsDb=float(10*np.log10(py/(2*n))) if py else None,
                  envelopeCorrelation=None, timbreMeanDb=None, timbreMaxDb=None,
                  panMeanDb=None, bands=[], onset=_match(first, second),
                  pitch=_match(truth, notes) if truth is not None else None)
    if not (px and py):
        return report
    report['levelDb'] = float(10 * np.log10(py / px))
    x, y = x / x.max(), y / y.max()
    if np.allclose(x, y, rtol=1e-7, atol=1e-10):
        report['envelopeCorrelation'] = 1.
    elif min(x.std(), y.std()) > 1e-10:
        report['envelopeCorrelation'] = float(np.corrcoef(x, y)[0, 1])
    # Diagnostic only. Positive lag means late playback. Never replace the raw score.
    u, v = (_envelope(s, sr, n, .01)[0] for s in (a, b))
    candidates = []
    for lag in range(-min(25,len(u)//4), min(25,len(u)//4)+1):
        left, right = u[max(-lag,0):len(u)-max(lag,0)], v[max(lag,0):len(v)-max(-lag,0)]
        if min(left.std(), right.std()) > 1e-10:
            score = float(np.corrcoef(left,right)[0,1])
            candidates.append((round(score,8), -abs(lag), lag))
    if candidates:
        corr, _, lag = max(candidates)
        delay = lag*round(sr*.01)/sr
        report.update(lagMs=round(delay*1000,2), alignedCorrelation=corr,
                      alignedOnset=_match(first, [(max(0,t-delay),k) for t,k in second]))
    rows = report['bands'] = _bands(_spectrum(a, sr), _spectrum(b, sr))
    if rows:
        diff = [abs(r['deltaDb']) for r in rows]
        report.update(timbreMeanDb=float(np.mean(diff)), timbreMaxDb=max(diff))
    pan = [abs(r['panDeltaDb']) for r in rows if r['panDeltaDb'] is not None]
    if pan:
        report['panMeanDb'] = float(np.mean(pan))
    return report


def instruments(p, index):
    """Group by stem without changing the current faders or the project."""
    return [dict(t, mute=False, solo=False) for t in p['tracks']
            if t.get('sourceRole') == 'notes' and t['stemIndex'] == index]


def render(p, tracks, frames):
    """Sum only the supplied MIDI strips, after track processing and before mastering."""
    import engine
    must(0 < frames <= F * 605)
    must(all(t['mode'] == 'midi' for t in tracks))
    part = dict(p, tracks=tracks)
    lib.validate(part)
    tm = lib.Tempo(part)
    y = np.zeros((frames, 2), 'f')
    with ExitStack() as stack:
        for t in tracks:
            strip = engine.Strip(part, t, tm)
            stack.callback(strip.close)
            for at in range(0, frames, 8192):
                block = y[at:at+8192]
                block += strip.render(at, len(block))
    return y


def score(p, tracks):
    tm = lib.Tempo(p)
    return [(tm.sec(n[0]), n[2]) for t in tracks for n in t['notes']]


def fitted_stems(p):
    """Identify calibration at rebuild time, including projects written before the marker."""
    reports = p.get('rebuild', {}).get('reports', [])
    if not isinstance(reports, list):
        return set()
    return {r['stem'] for r in reports if isinstance(r, dict) and type(r.get('stem')) is int
            and r.get('fitted', 'volume' in r and 'trials' in r) is True}


def compare_project(p, truth=None, job=None):
    """Match each saved, unedited stem to its MIDI group. Optional truth by stem index."""
    lib.validate(p)
    parts = []
    fitted = fitted_stems(p)
    for stem in p.get('references', []):
        if 'stemIndex' not in stem or stem['stemIndex'] == 3:
            continue
        index = stem['stemIndex']
        must(type(index) is int and index in range(6))
        if job:
            job.check()
            job.phase(stem['name'] + ' を比較中')
        path = lib.media(p['id'], stem['src'])
        if not path.is_file():
            parts.append(dict(stemIndex=index, fitted=index in fitted, missing=True))
            continue
        with sf.SoundFile(path) as wave:
            must(wave.samplerate == F and wave.channels in (1, 2) and 0 < len(wave) <= F * 600)
            ref = wave.read(dtype='float32', always_2d=True)*stem.get('scale',1.)
        tracks = instruments(p, index)
        if job:
            job.check()
        frames = max(len(ref), round(F * lib.duration(dict(p, tracks=tracks))))
        alt = render(p, tracks, frames)
        known = (truth or {}).get(index)
        result = compare(ref, alt, truth=known, notes=score(p, tracks) if known is not None else None)
        parts.append(dict(stemIndex=index, fitted=index in fitted, **result))
    parts.sort(key=lambda r: r['stemIndex'])
    must(parts and len(parts) == len({r['stemIndex'] for r in parts}), '分離パートを確認してください')
    p['rebuild']['comparison'] = dict(version=1, parts=parts)
    return parts
