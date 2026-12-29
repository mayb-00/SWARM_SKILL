"""Finite, lead-operated Pi dispatcher. Trusted local job files only. No replay of claimed work."""
import argparse, ctypes, hashlib, json, os, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from contextlib import contextmanager
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import run

LIMITS = {'serial':1, 'standard':4, 'pro':8, 'max':16, 'research':16}

def check(ok):
    if not ok:
        raise ValueError('invalid or conflicting MAX evidence')

def digest(data):
    return hashlib.sha256(data).hexdigest()

def put(path, obj):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        name = f.name
        f.write(json.dumps(obj,ensure_ascii=False,sort_keys=True).encode())
        f.flush(); os.fsync(f.fileno())
    try:
        os.link(name,path)
    finally:
        os.unlink(name)

@contextmanager
def exclusive(path):
    # Local OS lock, released on process death. The permanent claim survives it.
    with path.open('a+b') as file:
        file.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(file.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(file,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield

def free_mb():
    if os.name=='nt':
        data=(ctypes.c_ulonglong*8)(); data[0]=ctypes.sizeof(data)
        check(ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(data)))
        return data[2]//1048576
    return os.sysconf('SC_AVPHYS_PAGES')*os.sysconf('SC_PAGE_SIZE')//1048576

def receipt(data, role):
    r=json.loads(data)
    check(r['role']==role and r['ok'] is True and r['provider']=='openai' and r['model']==run.MODEL
          and r['thinking'] in ('low','medium') and r['stop']=='stop' and type(r['rc']) is int
          and run.evidence(r) and r['rc']==0 and type(r['reply']) is str and r['reply'].strip())
    return r

def status(root):
    manifest=json.loads((root/'wave').read_bytes()); rows={}
    for role in manifest['roles']:
        ticket=root/'claims'/role; end=root/'finished'/role; out=root/'raw'/(role+'.json')
        state='pending'
        if ticket.exists():
            claim=json.loads(ticket.read_bytes())
            check(claim['wave']==manifest['sha'] and claim['role']==role)
            state='unknown'
            if end.exists():
                r=json.loads(end.read_bytes()); check(r['claim']==digest(ticket.read_bytes()))
                state='failed'
                check(type(r['ok']) is bool)
                if r['ok']:
                    data=out.read_bytes(); check(digest(data)==r['sha']); receipt(data,role);state='ready'
        else:
            check(not end.exists() and not out.exists())
        rows[role]=state
    return rows

def deliver(root, roles, folder):
    rows=status(root);check(1<=len(roles)<=16 and len(set(roles))==len(roles))
    check(all(rows.get(k)=='ready' for k in roles))
    folder.mkdir()
    for role in roles:
        data=(root/'raw'/(role+'.json')).read_bytes()
        check(digest(data)==json.loads((root/'finished'/role).read_bytes())['sha'])
        with (folder/(role+'.json')).open('xb') as f:
            f.write(data)

def execute(job,root,cli,worker):
    role=job['role']; start=time.monotonic(); failure=''; pressure=False; valid=False; sha=None
    try:
        ok=worker(job,root/'raw',cli);data=(root/'raw'/(role+'.json')).read_bytes(); sha=digest(data)
        r=receipt(data,role); check(ok and r['thinking']==job['thinking'])
        check(r.get('profile','text')==job.get('profile','text'))
        if job.get('profile','text')!='text':
            check(r['base']==job['base'] and r['branch']==job['branch'] and r['head']==run.tree(job,True))
        valid=True
        pressure=bool(r.get('pressure'))
    except Exception as e:
        failure=type(e).__name__
    seconds=round(time.monotonic()-start,3)
    put(root/'finished'/role,dict(ok=valid,claim=digest((root/'claims'/role).read_bytes()),sha=sha,
        ended=time.time(),seconds=seconds,failure=failure,pressure=pressure))
    return valid,pressure,seconds

def dispatch(source,root,mode,resume=False,worker=run.run,memory=free_mb):
    raw=source.read_bytes();jobs=json.loads(raw);run.validate(jobs,200 if mode=='research' else 16)
    check(all('thinking' in j for j in jobs));cli=run.resolve_cli()
    if any(j.get('profile','text')!='text' for j in jobs):
        check(run.ordinary())
    plan=dict(sha=digest(raw),mode=mode,roles=[j['role'] for j in jobs]);maxcap=LIMITS[mode]
    if not resume:
        root.mkdir(mode=0o700)
        for sub in ('raw','claims','finished'):(root/sub).mkdir()
        put(root/'wave',plan)
    check(json.loads((root/'wave').read_bytes())==plan)
    start=time.monotonic(); peak=0; streak=bad=0;active={};cap=min(8,maxcap);reason=''
    with exclusive(root.parent/'MAX.lock'), exclusive(root/'lock'), ThreadPoolExecutor(max_workers=maxcap) as pool:
        existing=status(root);check('unknown' not in existing.values())
        guard=root.parent/'MAX.inflight'
        check(not guard.exists())
        put(guard,dict(wave=plan['sha'],pid=os.getpid(),root=root.name))
        queue=[j for j in jobs if existing[j['role']]=='pending']
        while queue or active:
            while queue and not reason and len(active)<cap:
                avail=memory()
                if (root/'STOP').exists() or (root.parent/'MAX.PAUSE').exists():reason='stop';break
                # allow for children whose RSS has not caught up with admission
                if avail < 2560+sum(384 if j.get('profile','text')=='text' else 768 for j in jobs if j['role'] in active.values() or j is queue[0]):
                    if not active:reason='memory'
                    break
                j=queue.pop(0);role=j['role']
                put(root/'claims'/role,dict(wave=plan['sha'],role=role,started=time.time(),free=avail,cap=cap))
                active[pool.submit(execute,j,root,cli,worker)]=role;peak=max(peak,len(active))
            if not active:break
            done,_=wait(active,timeout=None if reason else 0.5,return_when=FIRST_COMPLETED)
            if (root/'STOP').exists() or (root.parent/'MAX.PAUSE').exists():reason='stop'
            results=[(active.pop(f),f.result()) for f in sorted(done,key=active.get)]
            stressed=any(not ok or pressure or elapsed>90 for _,(ok,pressure,elapsed) in results)
            for role,(ok,pressure,elapsed) in results:
                if not ok or pressure or elapsed>90:
                    cap=max(1,cap//2);streak=0;bad+=int(not ok or pressure)
                    if bad>=3 and reason!='stop':reason='breaker'
                elif not stressed:
                    streak+=1
                    if streak>=2:
                        cap=min(maxcap,cap+1);streak=0
        rows=status(root);stats=dict(seconds=round(time.monotonic()-start,3),peak=peak,reason=reason,
            ready=sum(v=='ready' for v in rows.values()),total=len(jobs))
        put(root/('run-'+str(time.time_ns())),stats)
        guard.unlink()
        return stats

if __name__=='__main__':
    p=argparse.ArgumentParser(allow_abbrev=False);p.add_argument('root',type=Path)
    sub=p.add_subparsers(dest='cmd',required=True);sub.add_parser('status')
    a=sub.add_parser('deliver');a.add_argument('folder',type=Path);a.add_argument('roles',nargs='+')
    for name in ('start','resume'):
        a=sub.add_parser(name);a.add_argument('mode',choices=LIMITS);a.add_argument('source',type=Path)
    args=p.parse_args()
    if args.cmd=='status':print(json.dumps(status(args.root)))
    elif args.cmd=='deliver':deliver(args.root,args.roles,args.folder)
    else:
        s=dispatch(args.source,args.root,args.mode,args.cmd=='resume');print(json.dumps(s));sys.exit(int(s['ready']!=s['total']))
