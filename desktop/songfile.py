"""Portable songs. A Song owns an isolated working directory, never a path from JSON."""
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath
import json
import math
import os
import re
import shutil
import stat
import struct
import tempfile
import zipfile
import zlib

import library as lib
from library import must
from desktop import song_archive as arc

EXTENSION = '.fuga'
DEFAULT_PACK = True
DEFAULT_BACKUPS = 1
FORMAT = 1
APP_VERSION = '1.0.0'
ABSOLUTE_WARNING = 'この曲には絶対パスが入っています'
FUTURE = '新しい Fugavia で作られた曲です'
BAD = '曲のデータまたは素材の指定が不正です。'
PRIVATE = '曲に個人のパスや接続情報が含まれています。取り除いて保存してください。'
SECRET = {'token', 'accesstoken', 'refreshtoken', 'connectiontoken', 'mcptoken',
          'apikey', 'authorization', 'password', 'canary', 'anchorword', 'authkey', 'bearer'}
PRIVATE_TEXT = re.compile(r'(?i)(?:[a-z]:[\\/]|\\\\[^\\]|(?:^|\s)/(?:home|users|private|tmp|var)/'
                          r'|\b(?:bearer\s+|canary\s*[:=]|(?:api[_-]?key|token)\s*[:=]))')


def portable(value, depth=0, *, user=False, song=False):
    """Refuse sensitive data rather than silently dropping unknown extension fields."""
    must(depth <= 64, BAD)
    if isinstance(value, str):
        must((user or not PRIVATE_TEXT.search(value)) and '\x00' not in value, PRIVATE)
    elif isinstance(value, dict):
        for k, v in value.items():
            must(isinstance(k, str) and re.sub('[^a-z]', '', k.lower()) not in SECRET, PRIVATE)
            portable(k, depth+1)
            text = user or (song and ((depth == 0 and k in ('title', 'markers', 'log', 'collection')) or k == 'name'))
            portable(v, depth+1, user=text, song=song)
    elif isinstance(value, list):
        for v in value:
            portable(v, depth+1, user=user, song=song)
    elif isinstance(value, float):
        must(math.isfinite(value), BAD)
    else:
        must(value is None or type(value) in (bool, int), BAD)


def network(name):
    raw = str(name).replace('\\', '/')
    if raw.startswith('//') or re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]+:', raw) and not re.match(r'^[a-zA-Z]:/', raw):
        return True
    if os.name == 'nt' and PureWindowsPath(raw).drive:
        import ctypes
        return ctypes.windll.kernel32.GetDriveTypeW(PureWindowsPath(raw).drive+'\\') == 4
    return False


def local(path):
    """No remote paths or intermediate junctions, including mapped network drives."""
    must(not network(path), 'ネットワーク上の素材には確認が必要です。')
    path = Path(os.path.abspath(path))
    must(not network(path), BAD)
    for item in [*reversed(path.parents), path]:
        try:
            info = item.lstat()
        except FileNotFoundError:
            break
        must(not stat.S_ISLNK(info.st_mode) and
             not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT, BAD)
    return path


def source_path(path):
    result = local(path)
    arc.component(result.name)
    return result


def safe_link(value, name):
    must(isinstance(value, str) and 0 < len(value) < 4096 and '\0' not in value, BAD)
    must(not name.startswith('notes/') and not any(c in value for c in ('?', '\r', '\n')), BAD)
    raw = value.replace('\\', '/')
    must(Path(raw).suffix.lower() in arc.ALLOWED[name.split('/')[0]], BAD)
    if network(value):
        must(not re.match(r'(?i)^[a-z]+://[^/]*@', raw) and '#' not in raw, BAD)
    else:
        if re.match(r'^[a-zA-Z]:/', raw):
            raw = raw[3:]
        elif raw.startswith('/'):
            must(os.name != 'nt', BAD)
            raw = raw[1:]
        for part in raw.split('/'):
            if part != '..':
                arc.component(part)
    return value


def relative(link, destination):
    try:
        return Path(os.path.relpath(link, destination.parent)).as_posix()
    except ValueError:  # separate drives
        return link.as_posix()


def assets(doc):
    """Map only live project media. A clip takes precedence over a listening copy."""
    result = {}
    for r in doc.get('references', []):
        result[r['src']] = ('reference', 'derived' if 'stemIndex' in r else 'packed')
    for t in doc['tracks']:
        if t.get('mallet'):
            result[t['mallet']] = ('audio','packed')
        for clip in t['clips']:
            result[clip['src']] = ('audio', 'packed' if DEFAULT_PACK else 'external')
        if t.get('source'):
            result[t['source']] = ('midi', 'packed')
    if doc.get('conductor'):
        result[doc['conductor']] = ('midi', 'packed')
    return result


def validate(doc, root):
    portable(doc, song=True)
    # A portable file can never ask the legacy migration to open old media.
    must(isinstance(doc.get('tracks'), list) and
         all(isinstance(t, dict) and not ('sampleMap' in t or 'samplePlay' in t or
             t.get('sourceRole') == 'stem') for t in doc['tracks']), BAD)
    must(doc.get('rebuild', {}).get('mix') not in ('samples', 'stems'), BAD)
    for name in assets(doc):
        arc.asset_key(name)
    with lib.workspace(doc['id'], root):
        lib.validate(doc)


def manifest(meta, doc, members):
    must(type(meta.get('format')) is int, BAD)
    if meta['format'] > FORMAT:
        raise ValueError(FUTURE)
    must(meta['format'] == FORMAT and isinstance(meta.get('appVersion'), str), BAD)
    portable({k:v for k,v in meta.items() if k != 'assets'})
    actual = meta['assets']
    required = assets(doc)
    must(isinstance(actual, dict) and len(actual) <= arc.MAX_ITEMS-2 and required.keys() <= actual.keys(), BAD)
    included = set(arc.DOCUMENTS)
    unique = set()
    for name, row in actual.items():
        key = arc.asset_key(name)
        must(key not in unique and isinstance(row, dict), BAD)
        unique.add(key)
        kind, default = required.get(name, ('notes', 'packed'))
        must(name in required or name.startswith('notes/'), BAD)
        must(row.get('kind') == kind, BAD)
        portable({k:v for k,v in row.items() if k != 'path'})
        if row['storage'] == 'external':
            safe_link(row['path'], name)
        else:
            must('path' not in row, BAD)
            if row['storage'] == 'packed':
                included.add(name)
            else:
                must(row['storage'] == default == 'derived', BAD)
    must(included == set(members), BAD)


def check_file(file, name):
    must(file.is_file() and file.stat().st_size <= arc.limit(name), BAD)
    if name.startswith('notes/'):
        text = file.read_text('utf-8-sig')
        if file.suffix.lower() == '.json':
            portable(json.loads(text, object_pairs_hook=arc.unique), user=True)
        else:
            portable(text, user=True)
    elif name.startswith('midi/'):
        with file.open('rb') as f:
            must(f.read(4) == b'MThd', BAD)
    else:
        with file.open('rb') as f:
            head = f.read(12)
        ext = file.suffix.lower()
        good = {'.flac': head.startswith(b'fLaC'), '.ogg': head.startswith(b'OggS'),
                '.wav': head[:4] in (b'RIFF', b'RF64', b'RIFX') and head[8:] == b'WAVE',
                '.mp3': head.startswith(b'ID3') or (len(head) > 1 and head[0] == 255 and head[1] >= 224)}
        must(good.get(ext, head[:4] == b'FORM' and head[8:] in (b'AIFF', b'AIFC')), BAD)


def copy_media(file, target, name):
    check_file(file, name)
    with file.open('rb') as src, target.open('xb') as dest:
        shutil.copyfileobj(src, dest, arc.CHUNK)
    check_file(target, name)


def read_archive(path, root, extract):
    with path.open('rb') as f:
        count, offset = arc.preflight(f)
        with zipfile.ZipFile(f) as archive:
            members = arc.directory(f, archive, count, offset)
            meta = arc.read_json(f, members['meta.json'])
            doc = arc.read_json(f, members['song.json'])
            manifest(meta, doc, members)
            validate(doc, root)
            if extract:
                for name in members.keys() - arc.DOCUMENTS:
                    target = root/name
                    with target.open('xb') as dest:
                        arc.copy_entry(f, members[name], dest)
                    check_file(target, name)
            return doc, meta


@contextmanager
def checked():
    try:
        yield
    except (OSError, EOFError, KeyError, AttributeError, IndexError, TypeError, OverflowError,
            RecursionError, struct.error, zlib.error, zipfile.BadZipFile, NotImplementedError,
            RuntimeError, UnicodeError) as exc:
        raise ValueError(BAD) from exc


def write_compressed(archive, name, data):
    # Very repetitive scores must still satisfy the reader's expansion bound.
    level = 0 if len(data) > arc.MAX_RATIO * len(zlib.compress(data)) else 6
    archive.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=level)


def replace_file(temp, target, backups):
    """Keep the original name live until the last atomic replacement."""
    if target.exists() and backups:
        slots = [local(str(target)+str(i)) for i in range(1, backups+1)]
        must(all(not p.exists() or p.is_file() for p in slots), BAD)
        for src, dest in reversed(list(zip([target]+slots, slots))):
            if not src.is_file():
                continue
            copy = target.with_name('.'+lib.uid()+'.previous')
            try:
                try:
                    os.link(src, copy)
                except OSError:
                    with src.open('rb') as old, copy.open('xb') as previous:
                        shutil.copyfileobj(old, previous, arc.CHUNK)
                        previous.flush()
                        os.fsync(previous.fileno())
                os.replace(copy, dest)
            finally:
                copy.unlink(missing_ok=True)
    os.replace(temp, target)


class Song:
    """The UI owns this object. MCP never receives the workspace, links or file name path."""
    def __init__(self, work=None):
        self._temp = tempfile.TemporaryDirectory(dir=local(work) if work else None)
        self.root = Path(self._temp.name).resolve()
        for sub in lib.DIRS:
            (self.root/sub).mkdir()
        self.path = None
        self.meta = dict(format=FORMAT, appVersion=APP_VERSION, assets={})
        self.links = {}
        self.pending = set()
        self.missing = set()
        self.derived = set()
        self.doc = {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        self._temp.cleanup()

    def workspace(self):
        return lib.workspace(self.doc['id'], self.root)

    @property
    def warnings(self):
        if any(PureWindowsPath(row.get('path', '')).is_absolute() or
               row.get('path', '').startswith('/') for row in self.meta['assets'].values()):
            return [ABSOLUTE_WARNING]
        return []

    @property
    def missing_devices(self):
        import engine
        import equipment
        devices = equipment.devices()
        missing = set()
        for row in [self.doc, *self.doc['tracks']]:
            if row is not self.doc and row['mode'] != 'audio':
                voice = row['voice']
                if voice not in engine.VOICES and voice not in devices:
                    missing.add(voice)
            missing.update(s['device'] for s in row.get('fx', []) if s['device'] not in devices)
        return sorted(missing)

    def _media(self, name):
        arc.asset_key(name)
        path = self.root/name
        must(local(path) == path and path.is_relative_to(self.root), BAD)
        return path

    def _assets(self):
        live = assets(self.doc)
        for entry in local(self.root/'notes').iterdir():
            if entry.suffix.casefold() in arc.NOTES and not entry.name.startswith('.'):
                live['notes/'+entry.name] = ('notes', 'packed')
        return live

    def _resolve(self):
        for name, row in self.meta['assets'].items():
            if row['storage'] == 'derived':
                self.derived.add(name)
            if row['storage'] != 'external':
                continue
            value = row['path']
            self.missing.add(name)
            if network(value):
                self.pending.add(name)
                continue
            path = self.path.parent/value
            self.links[name] = path
            # A downloaded document cannot silently import unrelated files from elsewhere.
            if Path(value).is_absolute() or '..' in Path(value).parts:
                self.pending.add(name)
                continue
            try:
                self.relink(name, path)
            except (ValueError, OSError):
                continue

    def relink(self, name, path, *, allow_network=False):
        """Explicit local selection. A network source needs separate user approval."""
        must(name in self._assets(), BAD)
        safe_link(str(path), name)
        if network(path):
            must(allow_network and str(path).replace('\\', '/').startswith('//') and
                 not str(path).replace('\\', '/').startswith(('//?/', '//./')), BAD)
            file = Path(path)
        else:
            file = source_path(path)
        target = self._media(name)
        temp = target.with_name(lib.uid()+target.suffix)
        try:
            copy_media(file, temp, name)
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)
        self.links[name] = file
        self.pending.discard(name)
        self.missing.discard(name)
        self.derived.discard(name)

    def _plan(self, target, modes):
        validate(self.doc, self.root)
        live = self._assets()
        must(modes.keys() <= live.keys(), BAD)
        rows = {}
        for name, (kind, default) in live.items():
            source = self._media(name)
            old = self.meta['assets'].get(name, {})
            mode = modes.get(name, old.get('storage', default))
            row = dict(old, kind=kind, storage=mode)
            row.pop('path', None)
            if mode == 'external':
                if name in self.links:
                    file = self.links[name]
                    row['path'] = str(file) if network(file) else relative(file, target)
                else:
                    must(old.get('storage') == 'external' and network(old['path']), BAD)
                    row['path'] = old['path']
            elif mode == 'packed':
                must(name not in self.missing and source.is_file(), '同梱する素材が見つかりません。')
                check_file(source, name)
            else:
                must(mode == 'derived' and default == 'derived', BAD)
            rows[name] = row
        meta = dict(self.meta, format=FORMAT, appVersion=APP_VERSION, assets=rows)
        members = [n for n, r in rows.items() if r['storage'] == 'packed']
        manifest(meta, self.doc, members + list(arc.DOCUMENTS))
        return meta, members

    def save(self, path=None, *, modes=None, backups=DEFAULT_BACKUPS, copy=False, exclusive=False):
        """Save a validated snapshot. Save-copy does not move the active document."""
        must(type(backups) is int and 0 <= backups <= 32, BAD)
        must(path or self.path, '保存先を指定してください。')
        target = source_path(path or self.path)
        must(target.suffix.casefold() == EXTENSION and target.parent.is_dir()
             and not target.is_relative_to(self.root), BAD)
        with checked():
            meta, members = self._plan(target, modes or {})
            docs = {'song.json':lib.dump(self.doc), 'meta.json':lib.dump(meta)}
            must(all(len(data) <= arc.limit(name) for name, data in docs.items()), BAD)
            size = sum(map(len, docs.values())) + sum(self._media(n).stat().st_size for n in members)
            must(size <= arc.MAX_BYTES and shutil.disk_usage(target.parent).free > size+arc.CHUNK,
                 '曲の容量または保存先の空き容量を確認してください。')
            with tempfile.NamedTemporaryFile(dir=target.parent, suffix='.partial', delete=False) as file:
                temp = Path(file.name)
            try:
                with temp.open('wb') as f:
                    with zipfile.ZipFile(f, 'w', allowZip64=True) as archive:
                        for name, data in docs.items():
                            write_compressed(archive, name, data)
                        for name in sorted(members):
                            source = self._media(name)
                            info = zipfile.ZipInfo(name)
                            info.file_size = source.stat().st_size
                            if not name.startswith(('audio/', 'recordings/')):
                                write_compressed(archive, info, source.read_bytes())
                                continue
                            with source.open('rb') as src, archive.open(info, 'w') as dest:
                                shutil.copyfileobj(src, dest, arc.CHUNK)
                    f.flush()
                    os.fsync(f.fileno())
                doc2, meta2 = read_archive(temp, self.root, False)
                must(doc2 == self.doc and meta2 == meta, BAD)
                if exclusive:
                    # Publish only to an unused destination, including races
                    # between the picker and the final filesystem operation.
                    if os.name=='nt':os.rename(temp,target)
                    else:os.link(temp,target)
                else:replace_file(temp, target, backups)
            finally:
                temp.unlink(missing_ok=True)
            if not copy:
                self.path, self.meta = target, meta
                self.derived.difference_update(members)
                self.pending.intersection_update(meta['assets'])
                self.missing.intersection_update(meta['assets'])
            return target

    def pack_all(self, path=None, *, backups=DEFAULT_BACKUPS):
        return self.save(path, modes={n:'packed' for n in self._assets()}, backups=backups)

    def unpack_all(self, path=None, *, backups=DEFAULT_BACKUPS):
        """Publish a fresh sibling directory. Never overwrite an existing asset."""
        must(path or self.path, BAD)
        target = source_path(path or self.path)
        must(target.suffix.casefold() == EXTENSION and not target.is_relative_to(self.root), BAD)
        folder = target.with_suffix('.assets')
        if folder.exists():
            folder = folder.with_name(folder.name+'-'+lib.uid())
        sources = [n for n in self._assets() if not n.startswith('notes/')]
        must(not self.missing and all(self._media(n).is_file() for n in sources),
             '外に出す素材が見つかりません。')
        folder.mkdir()
        links = self.links.copy()
        try:
            for name in sources:
                dest = folder/name
                dest.parent.mkdir(exist_ok=True)
                copy_media(self._media(name), dest, name)
                self.links[name] = dest
            self.save(target, modes={n:'external' for n in sources}, backups=backups)
        except Exception:
            self.links = links
            raise
        return folder


def open_song(path, *, work=None):
    path = source_path(path)
    must(re.fullmatch(re.escape(EXTENSION) + r'(?:[1-9]|[12][0-9]|3[0-2])?',
                      path.suffix.casefold()), BAD)
    song = Song(work)
    try:
        with checked():
            song.doc, song.meta = read_archive(path, song.root, True)
            song.path = path
            song._resolve()
        return song
    except Exception:
        song.close()
        raise


def convert_project(i, destination, *, work=None, modes=None, backups=DEFAULT_BACKUPS):
    """Copy from a previously saved project, without modifying it or its versions."""
    with checked(), Song(work) as song:
        folder = local(lib.folder(i))
        target = source_path(destination)
        must(not target.is_relative_to(folder), BAD)
        doc = lib.read(i)
        must(doc['id'] == i, BAD)
        song.doc = doc
        validate(doc, song.root)
        files = list(assets(doc))
        notes = local(folder/'notes')
        if notes.is_dir():
            files.extend('notes/'+f.name for f in notes.iterdir()
                         if f.suffix.casefold() in arc.NOTES and not f.name.startswith('.'))
        for name in files:
            dest = song._media(name)
            src = source_path(folder/name)
            song.links[name] = src
            if src.is_file():
                copy_media(src, dest, name)
            else:
                song.missing.add(name)
        return song.save(target, modes=modes, backups=backups)
