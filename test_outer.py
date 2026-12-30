import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import outer as o


class OuterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.root = self.path / 'run'
        source = self.path / 'source'
        source.write_text('one two', encoding='utf8')
        spec = dict(goal='continue', sources={'doc': dict(file='source', sha256=o.sha(source.read_bytes()))},
                    items=[dict(id=k, priority=i, source='doc', quote=k, accept='test', reject='fail', action='verify')
                           for i, k in enumerate(('two', 'one'), 1)])
        self.spec = self.path / 'spec'
        self.spec.write_bytes(o.encode(spec))
        self.s = o.journal(self.root, dict(op='init', nonce='d'*64, base='a'*40, source=o.pin(self.spec)))
        self.n = 0

    def act(self, op, **fields):
        self.s = o.journal(self.root, dict(op=op, token=self.s['token'], **fields))

    def worker(self, bit=1, **changes):
        self.n += 1
        role = changes.get('role', 'w'+str(self.n))
        row = dict(role=role, pid=self.n, branch='swarm/'+role, ok=True, rc=0, stop='stop',
                   thinking='medium', provider='openai', model='gpt-6.3-astra', profile='test',
                   ordinary=True, base=self.s['base'], head=self.s['base'], tools=1,
                   calls={'id':dict(name='bash', error=False, args_sha256='a'*64)},
                   task_sha256=o.sha(o.assignment(self.s).encode()),
                   reply=json.dumps(dict(kind=self.s['phase'], challenge=self.s['token'], bit=bit, reason='actual')))
        row.update(changes)
        folder = self.path / str(self.n)
        folder.mkdir()
        path = folder / (role + '.json')
        path.write_bytes(o.encode(row))
        return o.pin(path)

    def audit(self, bit=1, **changes):
        self.act('verdict', receipt=self.worker(bit, **changes))

    def submit(self):
        receipt = self.worker()
        self.act('submit', task=self.s['active'], base=self.s['base'], proof=receipt, workers=[receipt])

    def test_front21(self):
        self.audit()
        self.assertEqual(self.s['active'], 'one')
        self.submit()
        self.assertEqual(self.s['items']['one']['audit'], 0)
        self.audit()
        self.assertEqual(self.s['items']['one']['inner']['phase'], 'done')
        self.assertEqual(self.s['items']['two']['inner']['phase'], 'work')
        self.assertEqual(o.view(self.s)['decision'], 'CONTINUE')
        self.submit()
        self.audit()
        self.assertEqual(self.s['phase'], 'supervisor')
        self.audit()
        self.assertEqual(o.view(o.journal(self.root))['decision'], 'COMPLETE')
        self.act('reopen', task='one', reason='new evidence')
        self.assertEqual(self.s['items']['one']['audit'], 0)

    def test_pause_replay_and_rejection(self):
        receipt = self.worker()
        self.act('pause')
        self.assertEqual(o.view(self.s)['decision'], 'PAUSED')
        with self.assertRaises(ValueError):
            self.act('verdict', receipt=receipt)
        self.act('resume')
        with self.assertRaises(ValueError):
            self.act('verdict', receipt=receipt)
        self.audit(0)
        self.assertEqual(o.view(self.s)['decision'], 'HOLD')

    def test_no_self_review_or_overrides(self):
        self.audit()
        self.submit()
        for bad in [dict(role='w2'), dict(pid=2), dict(task_sha256='f'*64), dict(profile='inspect'),
                    dict(branch='swarm/wrong'), dict(base='b'*40, head='b'*40)]:
            with self.assertRaises(ValueError):
                self.audit(**bad)
        self.audit(0)
        self.assertEqual(self.s['phase'], 'work')
        self.assertEqual(self.s['items']['one']['lead'], 0)
        self.assertEqual(self.s['items']['one']['inner']['round'], 2)

    def test_block_is_local_and_exit_needs_supervisor(self):
        self.audit()
        for name in ['one', 'two']:
            self.act('block', task=name, proof=o.pin(self.spec), reason='missing input; need sample')
        self.assertEqual(self.s['phase'], 'supervisor')
        self.audit(0)
        self.assertEqual(self.s['phase'], 'reopen')
        self.act('reopen', task='two', reason='alternative')
        self.assertNotIn('obstruction', self.s['items']['two'])
        self.assertNotIn('proof', self.s['items']['two'])
        self.act('block', task='two', proof=o.pin(self.spec), reason='new obstacle')
        self.audit()
        self.assertEqual(o.view(self.s)['decision'], 'BLOCKED')
        self.assertEqual(self.s['stages'], 0)

    def test_contradictory_worker_cannot_set_lead(self):
        self.audit()
        worker = self.worker(failure='simulated')
        with self.assertRaises(ValueError):
            self.act('submit', task='one', base=self.s['base'], proof=o.pin(self.spec), workers=[worker])
        self.assertEqual(o.journal(self.root)['items']['one']['lead'], 0)

    def test_fixed_revision_proof_and_stable_claim(self):
        ticket = self.s['ticket']
        self.act('pause')
        self.act('resume')
        self.assertEqual(ticket, self.s['ticket'])
        self.assertNotEqual(ticket, self.s['token'])
        self.audit()
        empty = self.path/'blank'
        empty.write_bytes(b'  ')
        with self.assertRaises(ValueError):
            self.act('block', task='one', reason='no proof', proof=o.pin(empty))
        with self.assertRaises(ValueError):
            self.act('submit', task='one', base='b'*40, proof=o.pin(self.spec),
                     workers=[self.worker(base='b'*40, head='b'*40)])

    def test_mutated_evidence_or_missing_event(self):
        self.audit()
        self.submit()
        self.audit()
        file = Path(self.s['items']['one']['proof']['file'])
        data = file.read_bytes()
        file.write_bytes(data+b' ')
        with self.assertRaises(ValueError):
            o.journal(self.root)
        file.write_bytes(data)
        (self.root/'00000001.json').unlink()
        with self.assertRaises(ValueError):
            o.journal(self.root)


if __name__ == '__main__':
    unittest.main()
