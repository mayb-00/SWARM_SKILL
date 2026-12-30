"""Validate a run.py receipt against a caller-supplied review request."""
import hashlib
import json
from pathlib import Path
import re

import run


def _require(ok):
    if not ok:
        raise ValueError('invalid verdict receipt')


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


def _invalid_constant(_):
    raise ValueError('invalid JSON constant')


def _object(text):
    obj = json.loads(text, object_pairs_hook=_unique, parse_constant=_invalid_constant)
    _require(isinstance(obj, dict))
    return obj


def read(path: Path, *, kind: str, challenge: str, base: str, excluded: set[str]) -> dict:
    """Return the decision and hash of the exact bytes validated, or raise ValueError."""
    raw = path.read_bytes()
    try:
        _require(kind in ('contract', 'review', 'supervisor'))
        _require(re.fullmatch('[0-9a-f]{64}', challenge))
        r = _object(raw.decode('utf-8'))
        role, pid = r['role'], r['pid']
        _require(re.fullmatch('[a-z][a-z0-9-]{0,39}', role) and path.name == role + '.json')
        _require(role not in {name.casefold() for name in excluded})
        _require(type(pid) is int and pid > 0)
        _require(r['ok'] is True and type(r['rc']) is int and r['rc'] == 0 and
                 r['stop'] == 'stop' and 'failure' not in r)
        _require(r['thinking'] == 'medium' and r['provider'] == 'openai' and
                 r['model'] == 'gpt-6.3-astra')
        _require(r['profile'] == 'test' or (kind != 'review' and r['profile'] == 'inspect'))
        _require(re.fullmatch('swarm/[a-z0-9][a-z0-9-]{0,75}', r['branch']))
        _require(r['base'] == r['head'] == base and run.evidence(r))

        _require(isinstance(r['reply'], str))
        reply = _object(r['reply'])
        _require(reply.keys() == {'kind', 'challenge', 'bit', 'reason'})
        _require(reply['kind'] == kind and reply['challenge'] == challenge)
        bit, reason = reply['bit'], reply['reason']
        _require(type(bit) is int and bit in (0, 1))
        _require(isinstance(reason, str) and reason.strip() and len(reason) <= 1000 and
                 reason.splitlines() == [reason])
        reason.encode('utf-8')  # Reject unpaired surrogates accepted by json.loads.
    except (KeyError, TypeError, RecursionError) as exc:
        raise ValueError('malformed verdict receipt') from exc
    return dict(role=role, pid=pid, digest=hashlib.sha256(raw).hexdigest(), bit=bit, reason=reason)
