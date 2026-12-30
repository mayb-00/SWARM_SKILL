"""Bounded offline-test lane for an approved, worker-safe contract; no publication."""
import argparse
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import outer


def guard(root, repo, parent, token):
    state = outer.journal(root)
    outer.check(state['token'] == token and not state['paused'], 'stale or paused')
    outer.check(not any(p.exists() for p in (root/'STOP', repo/'STOP', parent/'STOP',
                                             parent/'MAX.PAUSE', parent/'MAX.inflight')), 'stop or inflight')
    head = subprocess.check_output(['git', '-C', repo, 'rev-parse', 'HEAD'], text=True).strip()
    if state['phase'] != 'work':
        outer.check(state['base'] == head, 'review requires the pinned revision')
    return state


def dispatch(root, repo, parent, trees, token, windows=False):
    state = guard(root, repo, parent, token)
    prompt = outer.assignment(state)
    role = 'o' + token[:24]
    wave = parent / role
    folder = trees / role
    # Claim before creating a tree. A failed attempt requires inspection, never implicit retry.
    claim = root / ('claim-' + token)
    with claim.open('xb') as f:
        f.write(outer.encode(dict(wave=str(wave), trees=str(folder), role=role)))
    jobs = root / ('jobs-' + token + '.local')
    with jobs.open('xb') as f:
        f.write(outer.encode([dict(role=role, profile='test', thinking='medium', task=prompt)]))
    python = [sys.executable, '-I', '-B', '-X', 'utf8']
    subprocess.run([*python, HERE/'prepare.py', repo, folder, jobs, '--mode', 'max'], check=True)
    guard(root, repo, parent, token)
    command = ([sys.executable, '-P', '-B', HERE/'windows_user.py', wave] if windows else
               [*python, HERE/'power.py', wave, 'start'])
    subprocess.run([*command, 'max', folder/'jobs.json'], check=True)
    guard(root, repo, parent, token)
    path = wave/'raw'/(role + '.json')
    row = outer.bound(state, path)
    outer.check(row['ok'] is True and row['role'] == role)
    if state['phase'] == 'work':
        # The lead must inspect the raw worker reply and supply an actual evidence file.
        print('await lead:', path)
        return state
    return outer.journal(root, dict(op='verdict', token=token, receipt=outer.pin(path)))


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ('root', 'repo', 'parent', 'trees'):
        p.add_argument(arg, type=Path)
    p.add_argument('--token', required=True)
    p.add_argument('--windows-user', action='store_true')
    p.add_argument('--follow', action='store_true', help='also start the next verification or exit audit')
    a = p.parse_args()
    args = [v.resolve(strict=True) for v in (a.root, a.repo, a.parent, a.trees)]
    initial = outer.journal(args[0])
    state = dispatch(*args, a.token, a.windows_user)
    if (a.follow and initial['phase'] in ('contract', 'review') and
            state['phase'] in ('work', 'supervisor') and state['last']['bit'] == 1):
        state = dispatch(*args, state['token'], a.windows_user)
    print(outer.encode(outer.view(state)).decode())


if __name__ == '__main__':
    main()
