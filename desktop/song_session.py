"""Per-window working media and explicit desktop document operations."""
import os
import re
import shutil
import threading
import time
import tempfile
from pathlib import Path

import library as lib
from desktop import songfile as sf
from library import must

KEEP = 7*86400
RECENT = 10


def write(path, data):
    sf.local(path)
    tmp = path.parent/(lib.uid()+'.partial')
    try:
        with tmp.open('xb') as f:
            f.write(lib.dump(data))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


def stamp(path):
    if not path or not path.is_file():
        return None
    meta=path.stat()
    return [meta.st_size,meta.st_mtime_ns,meta.st_ino]


class WindowsFiles:
    """One Python bridge in each window. Legacy project access is explicit."""
    def __init__(self, home=None):
        self.home=sf.local(home or Path(os.environ['LOCALAPPDATA'])/'Fugavia')
        self.cache=self.home/'recover'
        sf.local(self.cache).mkdir(parents=True,exist_ok=True)
        self.settings=self.home/'documents.json'
        self.legacy=lib.PROJECTS
        self.song=None
        self.original=None
        self.version=None
        self.lock=threading.RLock()
        self.token=None
        self.pending=None
        self.history={}
        self.lease=None

    def prefs(self):
        try:
            obj=lib.load(sf.local(self.settings))
            must(isinstance(obj.get('recent'),list) and type(obj['backups']) is int and 0<=obj['backups']<=32)
            return obj
        except (ValueError,KeyError,AttributeError,OSError):
            return dict(backups=sf.DEFAULT_BACKUPS,recent=[])

    def remember(self,path):
        prefs=self.prefs()
        prefs['recent']=([str(path)]+[f for f in prefs['recent'] if f!=str(path)])[:RECENT]
        write(self.settings,prefs)

    def info(self,with_doc=False):
        s=self.song
        data=dict(path=str(s.path or ''),missing=sorted(s.missing),pending=sorted(s.pending),
                  derived=sorted(s.derived),warnings=s.warnings,devices=s.missing_devices,
                  assets=[dict(name=n,mode=s.meta['assets'].get(n,{}).get('storage',mode))
                          for n,(_,mode) in s._assets().items() if not n.startswith('notes/')])
        if with_doc:data['doc']=s.doc
        return data

    def release(self):
        if self.lease:
            self.lease.close()
            self.lease=None

    def claim(self,token):
        # The OS releases this byte lock on abrupt termination, too.
        import msvcrt
        guard=sf.local(token/'owner.lock').open('a+b')
        try:
            guard.seek(0)
            msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
            return guard
        except Exception:
            guard.close()
            raise

    def entries(self):
        items=[]
        for parent in self.cache.glob('session-*'):
            try:
                if not re.fullmatch('session-[a-f0-9]{14}',parent.name):continue
                sf.local(parent)
                marker=parent/'recovery.json'
                present=sf.local(marker).is_file()
                date=(marker if present else parent).stat().st_mtime
                if time.time()-date>KEEP and parent!=self.token:
                    # Do not delete other active windows, links or arbitrary folders.
                    if sf.local(parent/'session.tag').read_text()=='Fugavia':
                        with self.claim(parent):pass
                        shutil.rmtree(parent)
                    continue
                if not present:continue
                if parent!=self.token:
                    with self.claim(parent):pass
                row=lib.load(marker)
                path=sf.local(row['path']) if row['path'] else None
                items.append(dict(id=parent.name,title=row['doc']['title'],time=date,
                                  newer=bool(row['dirty'] and not row['last'] and (not path or not path.exists()
                                      or date>path.stat().st_mtime)),last=bool(row['last'])))
            except (OSError,ValueError,KeyError,TypeError):
                continue
        items.sort(key=lambda x:-x['time'])
        return items

    def adopt(self,song,existing=None,original=None,retain=False):
        if not retain:self.history.clear()
        self.pending=None
        # Publish the working path only after extraction/validation succeeded.
        token=self.cache/('session-'+lib.uid())
        token.mkdir()
        (token/'session.tag').write_text('Fugavia')
        root=token/lib.clean_id(song.doc['id'])
        if existing:
            existing.rename(root)
        else:
            song.root.rename(root)
        song.close()
        song.root=root
        if self.token is not None:
            marker=sf.local(self.token/'recovery.json')
            if marker.is_file():
                rec=lib.load(marker)
                rec['dirty']=False
                write(marker,rec)
        self.song=song
        self.release()
        self.lease=self.claim(token)
        self.token=token
        self.version=stamp(song.path)
        self.original=original if original is not None else (song.doc if song.path else None)
        lib.PROJECTS=token
        return self.info(True)

    def activate(self,doc):
        """Switch only among documents already created in this desktop process."""
        with self.lock:
            key=doc['id']
            if self.pending is not None:
                self.history[self.pending['id']]=None
                self.pending=None
            else:
                self.history[self.song.doc['id']]=(self.song,self.original,self.version,self.token)
            if key not in self.history:
                must(not doc['tracks'] and not doc.get('references') and not doc.get('conductor'))
                self.history[key]=None
            state=self.history[key]
            if state is None:
                self.pending=doc
                return dict(path='',doc=doc)
            self.release()
            self.song,self.original,self.version,self.token=state
            self.lease=self.claim(self.token)
            lib.PROJECTS=self.token
            return dict(self.info(),doc=doc)

    def materialize(self):
        with self.lock:
            if self.pending is None:return
            s=sf.Song(self.cache)
            s.doc=self.pending
            self.pending=None
            self.adopt(s,retain=True)

    def baseline(self,doc,keep=False):
        with self.lock:
            if self.pending is not None:
                if not keep:return None
                self.materialize()
            must(self.song and self.song.doc['id']==doc['id'])
            if self.original is None and keep:
                # A new draft has no disk version yet. Keep its first pre-edit snapshot.
                self.original=doc
                try:self.recover(doc,dirty=True)
                except Exception:
                    self.original=None
                    raise
            return self.original

    def recover(self,doc,last=False,dirty=True):
        s=self.song
        must(s and doc['id']==s.doc['id'])
        sf.validate(doc,s.root)
        write(self.token/'recovery.json',dict(doc=doc,meta=s.meta,path=str(s.path or ''),
              dirty=dirty,last=last,version=self.version,links={k:str(v) for k,v in s.links.items()},
              original=self.original if s.path is None else None))

        return {}

    def restore(self,key):
        must(any(r['id']==key for r in self.entries()))
        parent=sf.local(self.cache/key)
        row=lib.load(sf.local(parent/'recovery.json'))
        s=sf.Song(self.cache)
        s.doc=row['doc']
        s.meta=row['meta']
        src=sf.local(parent/lib.clean_id(s.doc['id']))
        sf.validate(s.doc,s.root)
        # A recovery works on a fresh workspace. Never bind user-selected JSON.
        for file in sf.local(src/'notes').iterdir():
            if file.suffix.lower() in sf.arc.NOTES:sf.copy_media(sf.source_path(file),s._media('notes/'+file.name),'notes/'+file.name)
        for name,(_,mode) in sf.assets(s.doc).items():
            source=sf.local(src/name)
            if source.is_file():
                sf.copy_media(source,s._media(name),name)
            elif mode=='derived':s.derived.add(name)
            else:s.missing.add(name)
        s.links={k:Path(v) for k,v in row['links'].items()}
        path=sf.local(row['path']) if row['path'] else None
        original=row.get('original')
        if path and stamp(path)==row.get('version') and path.exists():
            with sf.open_song(path,work=self.cache) as saved:
                s.path=path
                original=saved.doc
        return self.adopt(s,original=original)

    def regenerate(self,doc):
        from desktop import rebuild, neural
        from desktop.requests_win import Request
        s=self.song
        origin=next((r for r in doc['references'] if 'stemIndex' not in r),None)
        must(origin and s._media(origin['src']).is_file(),'同梱した原曲が必要です。')
        audio=rebuild.read(s._media(origin['src']))*origin.get('scale',1)
        parts=neural.split(audio,Request())
        for r in doc['references']:
            if r['src'] not in s.derived:continue
            k=r['stemIndex']
            must(type(k) is int and k in (0,1,2,4,5))
            dest=s._media(r['src'])
            must(dest.suffix in ('.flac','.wav') and not dest.exists())
            energy=r.get('scale',1.)
            temp=dest.with_name(lib.uid()+dest.suffix)
            try:
                import soundfile
                soundfile.write(temp,parts[k]/energy,lib.F,subtype='PCM_24' if dest.suffix=='.flac' else 'FLOAT')
                os.replace(temp,dest)
            finally:
                temp.unlink(missing_ok=True)
            s.derived.remove(r['src'])
        return self.info()

    def apply(self,key,x):
        with self.lock:
            return self.handle(key,x)

    def handle(self,key,x):
        if key=='file-activate':return self.activate(x['doc'])
        if key=='file-list':
            return dict(**self.prefs(),recovery=self.entries())
        if key=='file-settings':
            prefs=self.prefs()
            count=x['backups']
            must(type(count) is int and 0<=count<=32)
            write(self.settings,dict(prefs,backups=count))
            return {}
        if key=='file-legacy':
            return dict(items=lib.summary(self.legacy))
        if key=='file-convert':
            i=lib.clean_id(x['id'])
            with lib.workspace(i,sf.local(self.legacy/i)):
                sf.convert_project(i,x['path'],work=self.cache,backups=self.prefs()['backups'])
            key='file-open'
        if key=='file-new':
            s=sf.Song(self.cache)
            s.doc=lib.create(x.get('title','無題'),x.get('bpm',120),x.get('meter',[4,4]))
            sf.validate(s.doc,s.root)
            return self.adopt(s)
        if key=='file-open':
            s=sf.open_song(x['path'],work=self.cache)
            if s.path.suffix.lower()!=sf.EXTENSION:s.path=None
            else:self.remember(s.path)
            return self.adopt(s)
        if key=='file-restore':
            return self.restore(x['id'])
        if key=='file-adopt':
            s=sf.Song(self.cache)
            s.doc=lib.validate(x['doc'])
            folder=lib.folder(s.doc['id'])
            must(folder.parent==self.token and s.doc['id']!=self.song.doc['id'])
            return self.adopt(s,folder)
        self.materialize()
        s=self.song
        must(s)
        if key=='file-recover':
            return self.recover(x['doc'],x.get('last',False),x['dirty'])
        must(x['doc']['id']==s.doc['id'])
        s.doc=x['doc']
        sf.validate(s.doc,s.root)
        if key=='file-info':return self.info()
        if key=='file-regenerate':return self.regenerate(s.doc)
        if key=='file-relink':
            old=s.meta['assets'].get(x['name'],{})
            s.relink(x['name'],x['path'],allow_network=x.get('confirmed') is True)
            if old.get('storage')!='external':
                s.meta['assets'][x['name']]=dict(old,storage='external')
            return self.info()
        must(key=='file-save')
        mode=x.get('action','save')
        path=sf.source_path(x.get('path') or s.path)
        backups=self.prefs()['backups']
        must(not path.is_relative_to(self.cache),'復旧領域の外に保存してください。')
        if path==s.path:
            must(mode!='copy','写しは別の名前にしてください。')
            must(stamp(path)==self.version,'別の画面で変更されています。別名で保存してください。')
        if mode=='unpack':s.unpack_all(path,backups=backups)
        elif mode=='pack':s.pack_all(path,backups=backups)
        else:
            must(mode in ('save','copy'))
            s.save(path,backups=backups,copy=mode=='copy',modes=x.get('modes',{}),exclusive=x.get('exclusive') is True)
        if mode!='copy':
            self.original=s.doc
            self.version=stamp(path)
            try:self.remember(path)
            except OSError:pass
        return self.info()

def self_check():
    """Exercise real handlers without touching preferences, legacy data or user history."""
    old=lib.PROJECTS
    try:
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve()
            files=WindowsFiles(root)
            try:
                p=files.apply('file-new',{})['doc']
                path=str(root/'fixture.fuga')
                files.apply('file-save',dict(doc=p,path=path))
                data=Path(path).read_bytes()
                new=dict(p,title='After')
                files.apply('file-recover',dict(doc=new,dirty=True))
                key=files.entries()[0]['id']
                restored=files.apply('file-restore',dict(id=key))['doc']
                must(restored==new and data==Path(path).read_bytes())
                old_doc=files.apply('file-open',dict(path=path))['doc']
                must(old_doc==p)
                return dict(ok=True)
            finally:
                files.release()
    finally:
        lib.PROJECTS=old
