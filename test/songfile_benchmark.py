"""Measure ordinary note-only saves on the selected volume, including fsync and backup."""
from pathlib import Path
import shutil
import sys
import tempfile
import time
import wave
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import library as lib
from desktop import songfile as songs


def run(folder, size):
    assert shutil.disk_usage(folder).free > 4*size+500_000_000
    path = folder/('size-'+str(size)+songs.EXTENSION)
    with songs.Song(folder) as s:
        s.doc = lib.create('Synthetic')
        part = lib.track('Line')
        part['notes'] = [[k/4, .2, 60+k%12, 88, 0] for k in range(1800)]
        source = 'audio/take.wav'
        s.doc['tracks'] = [part, lib.track('Audio', src=source, dur=size/384000)]
        block = bytes(1_000_000)
        with wave.open(str(s.root/source), 'wb') as out:
            out.setparams((2, 2, 96000, 0, 'NONE', ''))
            for _ in range(size//len(block)):
                out.writeframesraw(block)
        first = time.perf_counter()
        s.save(path)
        initial = time.perf_counter()-first
        part['notes'][0][2] += 1
        start = time.perf_counter()
        s.save()
        changed = time.perf_counter()-start
        print(size, 'initial', round(initial, 3), 'changed', round(changed, 3),
              'bytes', path.stat().st_size, flush=True)
    assert Path(str(path)+'1').is_file()
    with songs.open_song(path, work=folder) as restored:
        assert restored.doc['tracks'][0]['notes'][0][2] == 61
        assert (restored.root/source).stat().st_size == size+44
    print('verified', size, flush=True)


if __name__ == '__main__':
    for amount in (300_000_000, 3_000_000_000):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp:
            run(Path(temp).resolve(), amount)
