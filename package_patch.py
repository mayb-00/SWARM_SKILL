"""Export a verified engineer's current swarm commit range without applying it."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import power


def package(wave, repo, role, output):
    power.check(output.suffix == '.patch' and re.fullmatch('[a-z][a-z0-9-]{0,39}', role))
    power.check(power.status(wave).get(role) == 'ready')
    raw = (wave / 'raw' / (role + '.json')).read_bytes()
    power.check(power.digest(raw) == json.loads((wave / 'finished' / role).read_bytes())['sha'])
    record = power.receipt(raw, role)
    power.check(record.get('profile') == 'engineer')
    branch = record['branch']
    power.check(re.fullmatch('swarm/[a-z0-9][a-z0-9-]{0,75}', branch))
    base, head = record['base'], record['head']
    span = base + '..' + head

    def git(*args):
        return subprocess.check_output(
            ['git', '--no-replace-objects', '--no-lazy-fetch', '-C', repo, *args],
            stderr=subprocess.DEVNULL)

    def check_tip():
        tip = git('show-ref', '--verify', '--hash', 'refs/heads/' + branch)
        power.check(tip.strip() == head.encode('ascii'))

    check_tip()
    for oid in (base, head):
        power.check(git('rev-parse', '--verify', oid + '^{commit}').strip() == oid.encode('ascii'))
    git('merge-base', '--is-ancestor', base, head)
    power.check(not git('rev-list', '--merges', span))
    patch = git('format-patch', '--stdout', '--binary', span)
    power.check(patch)
    check_tip()
    with output.open('xb') as stream:
        stream.write(patch)
    return power.digest(patch)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('wave', type=Path, metavar='WAVE')
    parser.add_argument('repo', type=Path, metavar='REPO')
    parser.add_argument('role', metavar='ROLE')
    parser.add_argument('output', type=Path, metavar='OUTPUT.patch')
    args = parser.parse_args()
    try:
        print(package(args.wave, args.repo, args.role, args.output))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
        parser.error('cannot verify engineer range or create exclusive patch output')


if __name__ == '__main__':
    main()
