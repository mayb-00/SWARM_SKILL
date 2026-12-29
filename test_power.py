import json,sys,unittest,tempfile,time,os,subprocess
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import power as p, packet, loop, run

class TestPower(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup);self.d=Path(d.name);self.s=self.d/'input';self.r=self.d/'wave';self.seen=[]
        j=[]
        for i in range(18):
            path=self.d/f'd{i}';path.mkdir();j.append(dict(role=f'job{i}',cwd=str(path),task='x',thinking='low'))
        self.jobs=j;self.write(10);c=patch.object(run,'resolve_cli',return_value='stub');c.start();self.addCleanup(c.stop)
    def write(self,n):self.s.write_text(json.dumps(self.jobs[:n]))
    def worker(self,j,folder,cli):
        self.seen.append(j['role']);time.sleep(.01)
        p.put(folder/(j['role']+'.json'),dict(role=j['role'],ok=True,provider='openai',rc=0,tools=0,model=run.MODEL,thinking='low',stop='stop',reply='yes'));return True
    def go(self,resume=False,worker=None,free=9000,mode='max'):
        return p.dispatch(self.s,self.r,mode,resume,worker or self.worker,lambda:free)
    def test_main(self):
        r=self.go();self.assertEqual(10,r['ready']);self.assertGreaterEqual(r['peak'],8);self.go(True);self.assertEqual(10,len(self.seen))
        p.deliver(self.r,self.seen,self.d/'ready');self.assertEqual(len(loop.workers(self.d/'ready')),10)
        with self.assertRaises(FileExistsError):self.go()
    def test_limit(self):
        self.write(18)
        with self.assertRaises(ValueError):self.go()
        self.assertEqual(self.go(mode='research')['ready'],18)
    def test_memory(self):
        self.assertEqual(self.go(free=2943)['reason'],'memory');self.assertFalse(self.seen)
        self.assertEqual(self.go(True,free=2944)['peak'],1)
    def test_pause(self):
        stop=self.d/'MAX.PAUSE';stop.touch();self.assertEqual(self.go()['reason'],'stop');self.assertFalse(self.seen)
        stop.unlink();self.assertEqual(self.go(True)['ready'],10)
    def test_stop_mid(self):
        def work(*a):
            (self.r/'STOP').touch();return self.worker(*a)
        self.assertEqual(self.go(worker=work,mode='serial')['ready'],1)
        (self.r/'STOP').unlink();self.go(True,mode='serial');self.assertEqual(len(set(self.seen)),len(self.seen))
    def test_break(self):
        def fail(*a):self.seen.append('fail');raise TimeoutError
        self.assertEqual(self.go(worker=fail,mode='serial')['reason'],'breaker');self.assertEqual(len(self.seen),3)
        self.assertEqual(self.go(True,mode='serial')['ready'],7);self.assertEqual(len(self.seen),10)
    def test_change(self):
        self.go(free=0);self.write(8)
        with self.assertRaises(ValueError):self.go(True)
    def test_unknown(self):
        self.go(free=0);(self.r/'claims'/'job0').write_text(json.dumps(dict(role='job0',wave=p.digest(self.s.read_bytes()))))
        self.assertEqual('unknown',p.status(self.r)['job0'])
        with self.assertRaises(ValueError):self.go(True)
    def test_lock(self):
        with p.exclusive(self.d/'MAX.lock'):
            with self.assertRaises(OSError):self.go()
        self.assertEqual(self.go(True)['ready'],10)
    def test_tamper(self):
        self.go();(self.r/'raw'/'job0.json').write_text('{}')
        with self.assertRaises(ValueError):p.status(self.r)
    def test_receipt(self):
        self.go();data=json.loads((self.r/'raw'/'job0.json').read_bytes())
        for key,value in [('rc',False),('role','other'),('tools',1),('ok',1),('reply',' '),('stop','error'),('provider','other')]:
            with self.assertRaises(ValueError):p.receipt(json.dumps({**data,key:value}),'job0')
    def test_search(self):
        self.assertEqual(packet.research({'code':'text'},'{"pick":"code"}')['excerpt'],'text')
        for x in ('{"pick":"url"}','{"pick":"code","pick":"code"}','{"pick":"code","url":"x"}'):
            with self.assertRaises(ValueError):packet.research({'code':'text'},x)
    def test_preview(self):
        src='a\nb\n';env=dict(**packet.bind('file',src),before='b',after='文');msg=json.dumps(env)
        self.assertEqual(packet.preview('file',src,msg)[1],'a\n文\n')
        for key,v in [('before','x'),('after','b'),('after','b\u202e'),('slot','../foo'),('path','file'),('sha','no')]:
            with self.assertRaises(ValueError):packet.preview('file',src,json.dumps({**env,key:v}))
        with self.assertRaises(ValueError):packet.preview('file',src,msg[:-1]+',"slot":"file"}')
    def test_stream(self):
        msg=dict(role='assistant',model=run.MODEL,provider='openai',stopReason='stop',content=[dict(type='text',text='ok')])
        for extra in [dict(role='toolResult'),dict(role='tool'),dict(model='other'),dict(provider='other'),dict(content=[dict(type='toolCall')]),dict(stopReason='toolUse')]:
            with self.assertRaises(ValueError):
                result=dict(tools=0)
                for m in ({**msg,**extra},msg):run.consume(dict(type='message_end',message=m),result)
    def test_overlap(self):
        env=dict(**packet.bind('file','aaa'),before='aa',after='a')
        with self.assertRaises(ValueError):packet.preview('file','aaa',json.dumps(env))
        def diff(s):return packet.preview('file','a',json.dumps(dict(**packet.bind('file','a'),before='a',after=s)))[0]
        self.assertEqual(len(set(map(diff,['b','b\n','b\r\n']))),3)
    def test_hard_interrupt(self):
        source='''import sys,os
from pathlib import Path
sys.path.insert(0,sys.argv[1]);import power
power.run.resolve_cli=lambda:None
def worker(*args):os._exit(81)
power.dispatch(Path(sys.argv[2]),Path(sys.argv[3]),'serial',worker=worker,memory=lambda:9000)'''
        rc=subprocess.run([sys.executable,'-I','-B','-c',source,Path(__file__).parent,self.s,self.r],timeout=10).returncode
        self.assertEqual(rc,81);self.assertEqual(p.status(self.r)['job0'],'unknown')
        self.assertTrue((self.d/'MAX.inflight').exists())
        with self.assertRaises(ValueError):p.dispatch(self.s,self.d/'other','serial',worker=self.worker,memory=lambda:9000)
        (self.d/'MAX.inflight').rename(self.d/'archived')
        with self.assertRaises(ValueError):self.go(True,mode='serial')
        self.assertFalse(self.seen)
if __name__=='__main__':unittest.main()
