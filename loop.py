"""Local lead's checkpoint journal. No model, shell, dispatch or release privileges."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import run


def need(ok):
    if not ok:
        raise ValueError('invalid evidence or transition')


def text(s):
    return type(s) is str and 0 < len(s) <= 2000 and s.strip() == s and s.isprintable()


def workers(folder):
    rows = []
    for path in sorted(Path(folder).glob('*.json')):
        raw = path.read_bytes()
        d = json.loads(raw)
        need(d['role'] == path.stem and d['ok'] is True and type(d['rc']) is int and type(d['tools']) is int and d['rc'] == 0 and run.evidence(d) and
             d['provider'] == 'openai' and d['model'] == 'gpt-6.3-astra' and d['thinking'] in ('low', 'medium') and
             d['stop'] == 'stop' and d['reply'].strip())
        if d.get('profile') == 'engineer':
            need(d.get('head') != d.get('base'))
        rows.append([path.stem, hashlib.sha256(raw).hexdigest()])
    need(1 <= len(rows) <= 16 and len({name.casefold() for name, _ in rows}) == len(rows))
    return rows


def advance(old, event):
    action, note = event['action'], event['note']
    need(text(note))
    if old is None:
        gates = event['gates']
        need(action == 'init' and gates and len(set(gates)) == len(gates) and all(text(g) for g in gates))
        return dict(goal=note, pending=gates, passed={}, phase='plan', round=0, used=[], next=note)
    state = dict(old, next=note)
    phase = old['phase']
    if action == 'plan' and phase == 'plan':
        need(old['pending'])
        state.update(phase='work', round=old['round']+1)
    elif action in ('work','review') and phase == action:
        rows = event['members']
        need(rows and all(d not in old['used'] for _,d in rows))
        state['used'] = old['used'] + [d for _,d in rows]
        if action == 'work':
            state.update(phase='integrate', authors=[r for r,_ in rows])
        else:
            need(not set(old['authors']).intersection(r for r,_ in rows))
            passed, todo = event['passed'], event['todo']
            need(len(set(passed)) == len(passed) and set(passed) <= set(old['pending']))
            need(all(text(g) for g in todo) and not set(todo).intersection(passed))
            evidence = {**old['passed'], **dict.fromkeys(passed, note)}
            for g in todo:
                evidence.pop(g, None)
            pending = list(dict.fromkeys([g for g in old['pending'] if g not in passed]+todo))
            state.update(phase='plan' if pending else 'release', pending=pending, passed=evidence)
    elif action == 'integrate' and phase == 'integrate':
        state.update(phase='review', test_record=note)
    elif action == 'replan' and phase in ('work','integrate','review','release'):
        need(event['todo'] and all(text(g) for g in event['todo']))
        state.update(phase='plan',pending=list(dict.fromkeys(old['pending']+event['todo'])),
                     passed={g:v for g,v in old['passed'].items() if g not in event['todo']})
    elif action in ('delivered', 'published') and phase == 'release' and not old['pending']:
        digest = event.get('digest')
        need(type(digest) is str and re.fullmatch('[0-9a-f]{64}', digest))
        revision = event.get('revision')
        if action == 'published':
            need(type(revision) is str and re.fullmatch('[0-9a-f]{40,64}', revision))
            state['revision'] = revision
        else:
            need(revision is None)
        state.update(phase='done', digest=digest)
    else:
        raise ValueError('wrong phase: '+phase)
    return state


def journal(root, event=None):
    if event and event['action']=='init':
        root.mkdir(mode=0o700)
    need(root.is_dir())
    state = None
    files = sorted(root.glob('*.json'))
    for index, path in enumerate(files):
        need(path.name==f'{index:08}.json')
        state = advance(state,json.loads(path.read_bytes()))
    if event is not None:
        state = advance(state,event)
        with tempfile.NamedTemporaryFile(dir=root,delete=False) as stream:
            stream.write(json.dumps(event,ensure_ascii=False).encode('utf8'))
            stream.flush(); os.fsync(stream.fileno())
        try:
            os.link(stream.name,root/f'{len(files):08}.json')
        finally:
            os.unlink(stream.name)
    need(state is not None)
    return state


if __name__=='__main__':
    p=argparse.ArgumentParser(allow_abbrev=False)
    p.add_argument('root',type=Path);p.add_argument('action',choices=['init','status','plan','work','integrate','review','replan','delivered','published'])
    p.add_argument('note',nargs='?');p.add_argument('--results');p.add_argument('--revision');p.add_argument('--digest')
    for name in ('gates','passed','todo'):
        p.add_argument('--'+name,nargs='+',default=[])
    a=p.parse_args();data=vars(a).copy();del data['root'];folder=data.pop('results')
    if a.action in ('work','review'):
        data['members']=workers(folder)
    state=journal(a.root,None if a.action=='status' else data)
    print(json.dumps({k:v for k,v in state.items() if k!='used'},ensure_ascii=False))
