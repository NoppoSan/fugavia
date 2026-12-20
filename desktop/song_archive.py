"""The restricted ZIP profile used by Fugavia song files. No general extraction."""
import io
import json
from pathlib import Path
import re
import stat
import struct
import unicodedata
import zipfile
import zlib
from library import must

MAX_ITEMS = 4096
MAX_BYTES = 16 * 1024**3
MAX_FILE = 4 * 1024**3
MAX_JSON = 64 * 1024**2
MAX_RATIO = 250
CHUNK = 1024**2
AUDIO = {'.wav', '.flac', '.aiff', '.aif', '.ogg', '.mp3'}
MIDI = {'.mid', '.midi'}
NOTES = {'.txt', '.md', '.json'}
ALLOWED = {'audio': AUDIO, 'recordings': AUDIO, 'midi': MIDI, 'notes': NOTES}
DOCUMENTS = {'song.json', 'meta.json'}
BAD = '曲ファイルの項目、サイズまたは形式が不正です。'


def component(name):
    key = unicodedata.normalize('NFKC', name).casefold()
    must(0 < len(name) < 128 and key and key[-1] not in '. ' and
         not re.search(r'[\\/:*?"<>|\x00-\x1f]', key) and
         not re.fullmatch(r'con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9]',
                          key.split('.')[0].rstrip()), BAD)
    return key


def asset_key(name):
    must(isinstance(name, str) and name.count('/') == 1, BAD)
    folder, file = name.split('/')
    must(folder in ALLOWED and Path(file).suffix.casefold() in ALLOWED[folder], BAD)
    key = component(file)
    must(not (folder == 'audio' and re.fullmatch(r'notes-[0-9]+\.wav', key)), BAD)
    return folder + '/' + key


def limit(name):
    if name == 'song.json':
        return MAX_JSON
    if name == 'meta.json':
        return 4 * CHUNK
    if name.startswith(('midi/', 'notes/')):
        return 16 * CHUNK
    return MAX_FILE


def unique(pairs):
    out = dict(pairs)
    must(len(pairs) == len(out), BAD)
    return out


def parse(data):
    value = json.loads(data.decode('utf-8-sig'), object_pairs_hook=unique,
                       parse_constant=lambda _: must(False, BAD))
    must(isinstance(value, dict), BAD)
    return value


def preflight(f):
    """Bound the directory before ZipFile allocates an object for each member."""
    size = f.seek(0, 2)
    must(22 <= size <= MAX_BYTES + 32*CHUNK, BAD)
    f.seek(-22, 2)
    sig, disk, start, n, count, length, offset, comment = struct.unpack('<4s4H2IH', f.read(22))
    must(sig == b'PK\x05\x06' and not (disk or start or comment) and n == count, BAD)
    end = size - 22
    if end >= 76:
        f.seek(end - 20)
        locator, disk, pos, disks = struct.unpack('<4sIQI', f.read(20))
        if locator == b'PK\x06\x07':
            must(not disk and disks == 1 and pos == end - 76, BAD)
            f.seek(pos)
            sig, length64, _, _, disk, start, n, count, length, offset = struct.unpack(
                '<4sQ2H2I4Q', f.read(56))
            must(sig == b'PK\x06\x06' and length64 == 44 and not (disk or start) and n == count, BAD)
            end = pos
    must(2 <= count <= MAX_ITEMS and 0 < length <= 4*CHUNK and offset + length == end, BAD)
    return count, offset


def header(f, item, end):
    """Check local sizes, names, CRC and boundaries against the central directory."""
    f.seek(item.header_offset)
    sig, _, flags, method, _, _, crc, packed, size, n, m = struct.unpack('<4s5H3I2H', f.read(30))
    must(sig == b'PK\x03\x04' and flags == item.flag_bits and not flags & ~0x800 and
         method == item.compress_type and crc == item.CRC, BAD)
    must(f.read(n) == item.filename.encode('utf-8' if flags else 'ascii'), BAD)
    extra = f.read(m)
    if size == 0xffffffff or packed == 0xffffffff:
        must(size == packed == 0xffffffff and len(extra) == 20 and extra[:4] == b'\x01\x00\x10\x00', BAD)
        size, packed = struct.unpack('<QQ', extra[4:])
    else:
        must(not extra, BAD)
    must((size, packed) == (item.file_size, item.compress_size) and f.tell()+packed == end, BAD)
    return f.tell()


def directory(f, archive, count, offset):
    items = sorted(archive.infolist(), key=lambda x: x.header_offset)
    must(len(items) == count and items[0].header_offset == 0 and archive.start_dir == offset, BAD)
    seen, result, total = set(), {}, 0
    for j, item in enumerate(items):
        name = item.filename
        must(name == item.orig_filename and not item.is_dir() and not item.comment and
             stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG) and
             not item.external_attr & 0x410, BAD)
        key = name if name in DOCUMENTS else asset_key(name)
        must(key not in seen, BAD)
        seen.add(key)
        total += item.file_size
        must(0 <= item.file_size <= limit(name) and total <= MAX_BYTES and
             item.file_size <= MAX_RATIO * item.compress_size, BAD)
        if name.startswith(('audio/', 'recordings/')):
            must(item.compress_type == zipfile.ZIP_STORED, BAD)
        must(item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED), BAD)
        if item.compress_type == zipfile.ZIP_STORED:
            must(item.file_size == item.compress_size, BAD)
        end = items[j+1].header_offset if j+1 < count else offset
        result[name] = (item, header(f, item, end))
    must(DOCUMENTS <= seen, BAD)
    return result


def copy_entry(f, entry, dest):
    """Check the true decompressed length. ZipExtFile can stop at a forged size."""
    item, at = entry
    f.seek(at)
    remaining, length, crc = item.compress_size, 0, 0
    decoder = zlib.decompressobj(-15) if item.compress_type else None
    while remaining:
        data = f.read(min(CHUNK, remaining))
        must(data, BAD)
        remaining -= len(data)
        while data:
            block = decoder.decompress(data, CHUNK) if decoder else data
            length += len(block)
            must(length <= item.file_size, BAD)
            crc = zlib.crc32(block, crc)
            dest.write(block)
            data = decoder.unconsumed_tail if decoder else b''
            must(not decoder or not decoder.unused_data, BAD)
    must((decoder is None or decoder.eof) and length == item.file_size and crc == item.CRC, BAD)


def read_json(f, entry):
    buffer = io.BytesIO()
    copy_entry(f, entry, buffer)
    return parse(buffer.getvalue())
