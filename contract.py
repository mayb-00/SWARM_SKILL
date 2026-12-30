"""Validate a frozen contract against local UTF-8 source files."""

from hashlib import sha256
import json
from pathlib import Path, PureWindowsPath
import re
import stat


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key')
        result[key] = value
    return result


def _fields(obj, *names):
    if type(obj) is not dict or obj.keys() != set(names):
        raise ValueError(f'expected fields: {names}')


def _text(value):
    if type(value) is not str or not value.strip():
        raise ValueError('expected nonblank text')
    value.encode('utf-8')  # Reject unpaired surrogates from JSON escapes.
    return value


def _id(value):
    if not re.fullmatch(r'[a-z][a-z0-9_-]{0,39}', _text(value)):
        raise ValueError('invalid identifier')


def _unlinked(path):
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode) or
            getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError('links and reparse points are forbidden')
    return info


def _read(path):
    info = _unlinked(path)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError('expected a regular, non-linked file')
    return path.read_bytes()


def _unsafe_part(part):
    # Windows recognizes device names even with an extension, e.g. NUL.txt.
    stem = part.split('.')[0].rstrip(' ')
    return part.endswith((' ', '.')) or re.fullmatch(
        r'con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9¹²³]', stem, re.I)


def _source(root, spec):
    _fields(spec, 'file', 'sha256')
    digest = _text(spec['sha256'])
    if not re.fullmatch('[0-9a-f]{64}', digest):
        raise ValueError('invalid sha256')

    name = _text(spec['file'])
    win = PureWindowsPath(name)
    relative = Path(name)
    if (win.anchor or ':' in name or '..' in win.parts or not relative.parts
            or name.endswith(('/', '\\')) or any(_unsafe_part(p) for p in win.parts)):
        raise ValueError('unsafe source path')

    # Inspect each component before descending; resolving first would hide links.
    parent = root
    for part in relative.parts[:-1]:
        parent = parent / part
        if not stat.S_ISDIR(_unlinked(parent).st_mode):
            raise ValueError('expected source directory')
    raw = _read(parent / relative.name)
    if sha256(raw).hexdigest() != digest:
        raise ValueError('source digest mismatch')
    return raw.decode('utf-8')


def _validate(raw, root):
    data = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
    _fields(data, 'goal', 'sources', 'items')
    _text(data['goal'])
    if type(data['sources']) is not dict or not data['sources']:
        raise ValueError('expected sources')
    if type(data['items']) is not list or not data['items']:
        raise ValueError('expected items')

    texts = {}
    for key, spec in data['sources'].items():
        _id(key)
        texts[key] = _source(root, spec)

    seen = set()
    for item in data['items']:
        _fields(item, 'id', 'source', 'quote', 'accept', 'reject', 'action', 'priority')
        _id(item['id'])
        if item['id'] in seen:
            raise ValueError('duplicate item id')
        seen.add(item['id'])
        source = item['source']
        _id(source)
        if source not in texts or _text(item['quote']) not in texts[source]:
            raise ValueError('quote not found in specified source')
        for field in ('accept', 'reject', 'action'):
            line = _text(item[field])
            if len(line) > 500 or line.splitlines() != [line]:
                raise ValueError(f'invalid {field}')
        priority = item['priority']
        if type(priority) is not int or not 1 <= priority <= 100:
            raise ValueError('invalid priority')
    return data


def _checked(path):
    try:
        raw = _read(path)
        return _validate(raw, path.parent), raw
    except OSError as exc:
        raise ValueError('cannot read contract or source') from exc


def load(path: Path) -> dict:
    return _checked(path)[0]


def fingerprint(path: Path) -> str:
    return sha256(_checked(path)[1]).hexdigest()
