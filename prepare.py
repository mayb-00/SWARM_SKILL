"""Prepare isolated power.py jobs at the reviewed repository HEAD; never launch workers."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess


def check(ok, message):
    if not ok:
        raise ValueError(message)


def git(root, *args):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_')}
    env.update(GIT_TERMINAL_PROMPT='0', GIT_NO_LAZY_FETCH='1')
    cmd = ['git', '--no-optional-locks', '-c', 'core.hooksPath=' + os.devnull,
           '-c', 'core.fsmonitor=false', '-C', str(root), *args]
    return subprocess.check_output(cmd, env=env).decode('utf8').rstrip('\r\n')


def clean(root):
    check(not git(root, 'status', '--porcelain', '--untracked-files=all',
                  '--ignore-submodules=none'), 'dirty repository or worktree')
    return git(root, 'rev-parse', '--verify', 'HEAD^{commit}')


def prepare(repo, dest, source, mode='standard'):
    tasks = json.loads(source.read_bytes())
    limit = {'standard': 4, 'max': 16, 'research': 200}[mode]
    check(isinstance(tasks, list) and 1 <= len(tasks) <= limit, f'expected 1-{limit} tasks')
    repo = repo.resolve(strict=True)
    check(not os.path.lexists(dest), 'NEW_DIR must not exist')
    dest = dest.resolve()
    check(repo not in dest.parents and dest.parent.is_dir(),
          'choose a new directory outside REPO under an existing parent')
    jobs, roles = [], set()
    for item in tasks:
        check(isinstance(item, dict) and set(item) - {'thinking'} == {'role', 'task', 'profile'}
              and all(isinstance(v, str) for v in item.values()), 'invalid task fields')
        role, task = item['role'], item['task']
        check(re.fullmatch('[a-z][a-z0-9-]{0,39}', role) and role not in roles
              and not re.fullmatch('con|prn|aux|nul|com[1-9]|lpt[1-9]', role), 'invalid or duplicate role')
        roles.add(role)
        check(task.strip() and len(task) <= 120000 and task.encode('utf8'), 'invalid task')
        check(item['profile'] in ('text', 'inspect', 'research', 'test', 'engineer'), 'invalid worktree profile')
        default = 'low' if mode == 'standard' else 'medium'
        check(item.setdefault('thinking', default) in ('low', 'medium'), 'invalid thinking')
        jobs.append(dict(item, cwd=str(dest / role), branch='swarm/' + role))

    check(Path(git(repo, 'rev-parse', '--show-toplevel')).resolve() == repo, 'expected repository root')
    base = clean(repo)
    check(re.fullmatch('[0-9a-f]{40}|[0-9a-f]{64}', base), 'invalid HEAD')
    refs = git(repo, 'for-each-ref', '--format=%(refname:strip=2)', 'refs/heads').lower().splitlines()
    for job in jobs:
        branch = job['branch']
        check(not any(r in ('swarm', branch) or r.startswith(branch + '/') for r in refs),
              'branch conflict: ' + branch)
        job['base'] = base

    dest.mkdir(mode=0o700)
    for job in jobs:
        cwd = Path(job['cwd'])
        git(repo, 'worktree', 'add', '-b', job['branch'], str(cwd), base)
        check((cwd / '.git').is_file() and clean(cwd) == base and
              git(cwd, 'symbolic-ref', 'HEAD') == 'refs/heads/' + job['branch'], 'unexpected worktree')
        if job['profile'] == 'text':
            del job['branch'], job['base']
    with (dest / 'jobs.json').open('x', encoding='utf8') as out:
        json.dump(jobs, out, indent=2)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('REPO', 'NEW_DIR', 'TASKS.json'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--mode', choices=('standard','max','research'), default='standard')
    args = vars(parser.parse_args())
    try:
        prepare(args['REPO'], args['NEW_DIR'], args['TASKS.json'], args['mode'])
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
