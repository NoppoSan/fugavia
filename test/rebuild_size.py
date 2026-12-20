"""Optional full-length storage and audio independence check with real inference."""
import hashlib
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import library as lib
import numpy as np
import soundfile as sf
import equipment
import studio
import rebuild_benchmark as bench
from desktop import rebuild


def export_hash(p):
    out = Path(studio.export(dict(doc=p, kind='wav'))['path'])
    with out.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').digest()


def run(root):
    p, parts = bench.fixture()
    for index, voice in [(3, 'choir'), (5, 'pno')]:
        t = parts[index] = lib.track(voice, index, voice)
        p['tracks'].append(t)
        t.update(notes=[[4*b, 3.6 if index == 3 else 1., [60, 64, 67, 62][b%4], 90, index]
                        for b in range(16)], vol=-5, expressive=True)
    section = sum(bench.reference(p, parts, round(lib.Tempo(p).sec(64)*lib.F)).values())
    section = section * (.78 / abs(section).max())
    mix = root/'input.wav'
    sf.write(mix, np.tile(section, (10, 1))[:264*lib.F], lib.F, subtype='FLOAT')
    doc = rebuild.build(dict(path=str(mix), title='Synthetic'))
    folder = lib.folder(doc['id'])
    size = sum(f.stat().st_size for f in folder.rglob('*') if f.is_file())
    assert not list(folder.rglob('notes-*.wav'))
    print('FLAC bytes', sum(f.stat().st_size for f in folder.rglob('*.flac')))
    print('bytes', size, 'tracks', len(doc['tracks']), 'voice',
          sum(t['mode'] == 'audio' for t in doc['tracks']), flush=True)
    before = export_hash(doc)
    for ref in doc.pop('references'):
        lib.media(doc['id'], ref['src']).unlink()
    assert before == export_hash(doc)
    print('identical WAV')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        with patch.object(lib, 'PROJECTS', root/'projects'), patch.object(equipment, 'ROOT', root/'devices'):
            run(root)
