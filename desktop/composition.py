"""Import standard MIDI into an independent song."""
import copy, hashlib
from pathlib import Path
from library import (create, save, validate, must, LOCK, decode_midi,
                     midi_score, folder, init, media, slug, atomic)

def import_score(empty,score):
    must(not empty['tracks'] and score.get('tracks') and any(t['notes'] for t in score['tracks']),'空の曲と音符のあるパートが必要です')
    result=copy.deepcopy(empty)
    for key in ('tracks','tempo','meter','markers','conductor','ppq'):
        if key in score:result[key]=copy.deepcopy(score[key])
    return validate(result)

def from_midi(path):
    f=Path(path)
    must(f.is_file() and f.suffix.lower() in ('.mid','.midi') and f.stat().st_size<16000000,'16 MB未満の標準MIDIを選んでください')
    empty=create(f.stem)
    # Validate the exact bytes before creating a project or writing a MIDI copy.
    raw=f.read_bytes()
    digest=hashlib.sha256(raw).hexdigest()[:16]
    src='midi/'+slug(f.stem)+'--'+digest+f.suffix.lower()
    p=import_score(empty,midi_score(decode_midi(raw),src))
    with LOCK:
        i=p['id']
        folder(i).mkdir(parents=True,exist_ok=False)
        init(i)
        atomic(media(i,src),raw)
        save(p,True,True)
    return p
