"""Optional, locally prepared render profiles. No paths are accepted from a song or MCP."""
from pathlib import Path
import functools
import hashlib
import json
from library import APP

# This operator-owned index is separate from user-imported audio-only packs.
INDEX = APP / 'instruments' / 'local-index.json'


def local():
    try:
        return _read(INDEX.stat().st_mtime_ns)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {}


@functools.lru_cache(1)
def _read(stamp):
    data = json.loads(INDEX.read_bytes())
    if data['format'] != 'fugavia-pack/1':
        return {}
    root = INDEX.parent / data['root']
    if root.parent != INDEX.parent or not root.is_dir() or root.resolve() != root:
        return {}
    data['base'] = root
    return data


def base():
    return local().get('base', INDEX.parent)


def path(item):
    root = base()
    p = root / item['file']
    if not p.is_relative_to(root) or p.resolve() != p or not p.is_file() or p.stat().st_size != item['bytes']:
        raise ValueError('音源の素材がありません')
    return p


def rows(key):
    return local().get('instruments', {}).get(key, {}).get('samples', ())


def aux(key):
    try:
        return path(local()['aux'][key])
    except (KeyError, OSError, ValueError):
        return None


# The dry bell layers and reverse cymbal share existing instruments.
SYNTH = {'halo', 'sub', 'subpedal', 'pulse', 'kick', 'tick', 'boom', 'ebass'}
SHARED = {'bourdon': ('gong', 'bd', 'bells'), 'rev': ('crash',)}


@functools.lru_cache(1)
def available():
    result = SYNTH.copy()
    data = local()
    for key, spec in data.get('instruments', {}).items():
        try:
            if spec['samples'] and all(path(row) for row in spec['samples']):
                result.add(key)
        except (KeyError, TypeError, OSError, ValueError):
            continue
    for key, needs in SHARED.items():
        if result.issuperset(needs):
            result.add(key)
    if data.get('singer'):
        try:
            root = base()
            names = [data['voiceIndexFile'], *data['voice'], *data['runtime']]
            if data['voice'] and data['runtime'] and all(
                    (root/name).is_relative_to(root) and (root/name).resolve() == root/name
                    and (root/name).is_file() for name in names):
                result.add('lyric')
        except (KeyError, TypeError, OSError, ValueError):
            pass
    return result


def verified_model():
    # Only the PC owner's offline profile can opt in to a model runtime.
    data = local()
    root = base()
    manifest = root / data['voiceIndexFile']
    if (not manifest.is_relative_to(root) or manifest.resolve() != manifest
            or hashlib.sha256(manifest.read_bytes()).hexdigest() != data['voiceIndex']):
        raise ValueError('歌声の索引が一致しません')
    expected = json.loads(manifest.read_bytes())
    for group in ('voice', 'runtime'):
        for name, sha in data[group].items():
            p = root / name
            if not p.is_relative_to(root) or p.resolve() != p or expected.get(name) != sha:
                raise ValueError('歌声の構成を確認してください')
            with p.open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != sha:
                    raise ValueError('歌声の素材が変更されています')
    singer = data['singer']
    for field in ('model','module','vocoder','embedding'):
        value = Path(singer[field])
        if value.name != str(value) or value.name in ('', '..') or value.drive:
            raise ValueError('歌声の構成を確認してください')
    return singer
