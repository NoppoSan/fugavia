"""Inspect the committed files and export only regular files from HEAD. No history or push."""
import io
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
EMAIL = re.compile(r"(?i)[\w.%+-]+@[\w.-]+\.[a-z]{2,}")
HOME = re.compile(r"(?i)(?:\b[a-z]:(?![\\/]+program files(?: \(x86\))?[\\/])[\\/]+|[\\/]+(?:users|home)[\\/]+)[^<>|\s\x00]+")
EXCLUDED = {'.git', '.venv', '__pycache__', 'devices', 'support', 'instruments', 'model-input', 'artifacts', 'projects', 'qa'}
GENERATED = {'.pyd', '.pyc', '.dll', '.exe', '.obj', '.pdb', '.lib', '.exp'}


def git(*args):
    return subprocess.check_output(['git', '-c', 'core.quotepath=false', *args], cwd=ROOT)


def private_terms():
    terms = os.environ.get('FUGAVIA_PRIVATE_TERMS', '').splitlines()
    if (ROOT / '.git').exists() and len(ROOT.parent.name) > 4:
        terms.append(ROOT.parent.name)
    return tuple(t.casefold() for t in terms if t.strip())


def inspect(name, data, terms):
    path = PurePosixPath(name)
    if (path.is_absolute() or not path.parts or '..' in path.parts or '\\' in name or ':' in name or
            path.parts[0].lower() in EXCLUDED or '.git' in path.parts or
            path.suffix.lower() in GENERATED | {'.onnx', '.wav', '.flac', '.fuga', '.m4a', '.mp3', '.mid'} or
            '.local.' in path.name):
        return 'unexpected file'
    texts = [name, data.decode('utf8', 'replace')]
    if b'\0' in data:
        texts += [data.decode(enc, 'ignore') for enc in ('utf-16-le', 'utf-16-be')]
    for value in texts:
        if HOME.search(value):
            return 'personal path'
        if EMAIL.search(value):
            return 'email'
        if any(term in value.casefold() for term in terms):
            return 'private term'
    return None


def files():
    if (ROOT / '.git').exists():
        return [p.decode('utf8') for p in git('ls-files', '-z').split(b'\0') if p]
    # A source archive has no index. Build products appear after the first build.
    entries = []
    for parent, dirs, names in os.walk(ROOT):
        dirs[:] = [n for n in dirs if n not in EXCLUDED and not n.startswith('zig-x86_64-')]
        for filename in names:
            if filename == 'runtime.local.json' or Path(filename).suffix.lower() in GENERATED:
                continue
            entries.append((Path(parent) / filename).relative_to(ROOT).as_posix())
    return sorted(entries)


def check_working_tree():
    terms = private_terms()
    paths = files()
    if not paths:
        raise ValueError('Empty tree')
    errors = []
    for i, name in enumerate(paths):
        file = ROOT / name
        if not file.is_file() or file.resolve() != file:
            errors.append((i, 'missing or linked'))
            continue
        issue = inspect(name, file.read_bytes(), terms)
        if issue:
            errors.append((i, issue))
    if errors:
        raise ValueError(errors)
    return len(paths)


def export(destination):
    out = Path(destination).resolve()
    if out.exists() or out.is_relative_to(ROOT) or not out.parent.is_dir():
        raise ValueError('Choose a new directory outside the repository')
    if not (ROOT / '.git').exists() or git('status', '--porcelain', '--untracked-files=no'):
        raise ValueError('Commit or review the tracked changes first')
    rev = git('rev-parse', 'HEAD').strip().decode('ascii')
    items = git('ls-tree', '-rz', rev).split(b'\0')
    wanted = set()
    for item in filter(None, items):
        meta, name = item.split(b'\t', 1)
        if meta.split()[0] not in (b'100644', b'100755'):
            raise ValueError('Links and submodules are not supported')
        wanted.add(name.decode('utf8'))
    terms = private_terms()
    if not wanted or len(wanted) != len({n.casefold() for n in wanted}):
        raise ValueError('Invalid source inventory')
    data = git('archive', '--format=zip', rev)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = [x for x in archive.namelist() if not x.endswith('/')]
        if sorted(names) != sorted(wanted):
            raise ValueError('Archive inventory differs from HEAD')
        for i, name in enumerate(names):
            issue = inspect(name, archive.read(name), terms)
            if issue:
                raise ValueError((i, issue))
        out.mkdir()
        for name in names:
            path = out / name
            path.parent.mkdir(exist_ok=True, parents=True)
            if path.resolve() != path or not path.resolve().is_relative_to(out):
                raise ValueError('Unexpected destination')
            with path.open('xb') as stream:
                stream.write(archive.read(name))
            if path.read_bytes() != archive.read(name):
                raise ValueError('Verification failed')
    print(f'HEAD {rev[:7]} / {len(wanted)} files / 0 matches / no Git metadata')


if __name__ == '__main__':
    if len(sys.argv) == 1:
        print(f'{check_working_tree()} files / 0 matches')
    elif len(sys.argv) == 2:
        export(sys.argv[1])
    else:
        raise SystemExit('Usage: release_tree.py [new-directory]')
