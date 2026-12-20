"""Verify installed distribution manifests before copying only the required modules locally."""
import sys,hashlib,base64,shutil,csv,json
from pathlib import Path
app=Path(__file__).resolve().parents[1]
settings=app/'runtime.local.json'
cfg=json.loads(settings.read_text('utf-8-sig'))
root=(app/cfg['library']).resolve()
out=app/'support'/'vendor'
files=[]
for group,parts in [('mido',['mido']),('scipy',['scipy','scipy.libs']),('soundfile',['soundfile.py','_soundfile.py','_soundfile_data'])]:
    info=next(root.glob(group+'-*.dist-info'))
    parts.append(info.name)
    checks=0
    for path,checksum,size in csv.reader((info/'RECORD').open(encoding='utf8')):
        if Path(path).parts[0] not in parts or not checksum or path.endswith('.pyc'):continue
        src=root/path
        assert src.is_file() and src.resolve().is_relative_to(root),path
        digest=base64.urlsafe_b64encode(hashlib.sha256(src.read_bytes()).digest()).decode().rstrip('=')
        assert checksum=='sha256='+digest,path
        files.append((src,out/path));checks+=1
    print(group,checks)
    assert checks>=4
for src,dst in files:
    dst.parent.mkdir(parents=True,exist_ok=True)
    if not dst.exists():shutil.copyfile(src,dst)
    assert src.read_bytes()==dst.read_bytes()
cfg['library']='support/vendor'
settings.write_text(json.dumps(cfg,indent=2),'utf8')

