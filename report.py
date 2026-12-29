"""Report wave status and ready-role usage as JSON. Unknown totals are null."""
import argparse
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import power

TOKENS = ('input', 'output', 'cacheRead', 'cacheWrite', 'totalTokens')


def count(value):
    return value if type(value) is int and value >= 0 else None


def seconds(value):
    return value if type(value) in (int, float) and 0 <= value < float('inf') else None


def latest_run(root):
    runs = (p for p in root.glob('run-*') if re.fullmatch(r'run-[0-9]+', p.name))
    path = max(runs, key=lambda p: int(p.name[4:]), default=None)
    if path is None:
        return None
    stats = json.loads(path.read_bytes())
    reason = stats.get('reason')
    return dict(seconds=seconds(stats.get('seconds')), peak=count(stats.get('peak')),
                ready=count(stats.get('ready')), total=count(stats.get('total')),
                reason=reason if reason in ('', 'stop', 'memory', 'breaker') else None)


def details(root, role):
    data = (root / 'raw' / (role + '.json')).read_bytes()
    end = json.loads((root / 'finished' / role).read_bytes())
    power.check(power.digest(data) == end['sha'])
    result = power.receipt(data, role)
    calls = result.get('calls') or {}
    usage = result.get('usage') or {}
    return dict(profile=result.get('profile', 'text'), tools=result['tools'],
                failed_calls=sum(call['error'] for call in calls.values()),
                seconds=seconds(result.get('seconds', end.get('seconds'))),
                usage={key: count(usage.get(key)) for key in TOKENS})


def report(root):
    roles = json.loads((root / 'wave').read_bytes())['roles']
    power.check(isinstance(roles, list) and len(set(roles)) == len(roles) and
                all(re.fullmatch('[a-z][a-z0-9-]{0,39}', role) for role in roles))
    states = power.status(root)
    ready = {role: details(root, role) for role in roles if states[role] == 'ready'}
    aggregate = {}
    for key in TOKENS:
        values = [row['usage'][key] for row in ready.values()]
        aggregate[key] = sum(values) if values and None not in values else None
    return dict(states=states, ready=ready, aggregate=aggregate, latest_run=latest_run(root))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('wave', metavar='WAVE', type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(report(args.wave), sort_keys=True, allow_nan=False))
    except (OSError, ValueError, LookupError, TypeError, AttributeError, RecursionError):
        parser.error('unreadable or invalid wave evidence')
