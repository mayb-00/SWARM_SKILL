import hashlib
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import run

BASE = 'a' * 40
HEAD = 'b' * 40
START = dict(type='tool_execution_start', toolName='bash', toolCallId='c', args={})
UPDATE = dict(START, type='tool_execution_update')
END = dict(START, type='tool_execution_end', isError=False)


def result(profile='test'):
    return dict(profile=profile, tools=0, ordinary=True, branch='swarm/unit',
                base=BASE, head=HEAD if profile == 'engineer' else BASE)


class ToolTests(unittest.TestCase):
    def test_clean_success(self):
        for profile, name in [('inspect', 'read'), ('research', 'bash'),
                              ('test', 'bash'), ('engineer', 'bash')]:
            with self.subTest(profile=profile):
                r = result(profile)
                for event in (START, UPDATE, END):
                    run.consume(dict(event, toolName=name), r)
                self.assertEqual(r['tools'], 1)
                digest = hashlib.sha256(b'{}').hexdigest()
                self.assertEqual(r['calls'], {'c': dict(name=name, args_sha256=digest, error=False)})
                self.assertTrue(run.evidence(r))

    def test_malformed_events(self):
        for events in [(UPDATE,), (END,), (dict(START, toolCallId=''),), (START, START),
                       (START, dict(END, toolName='read')), (START, dict(END, isError=0)),
                       (START, END, UPDATE), (START, END, END)]:
            with self.subTest(events=events):
                r = result()
                for event in events[:-1]:
                    run.consume(event, r)
                with self.assertRaises(ValueError):
                    run.consume(events[-1], r)

    def test_legacy(self):
        msg = dict(role='assistant', model=run.MODEL, provider='openai', stopReason='stop',
                   content=[dict(type='text', text='ok')])
        final = dict(type='message_end', message=msg)
        r = dict(tools=0)
        run.consume(final, r)
        self.assertEqual(r['reply'], 'ok')
        self.assertTrue(run.evidence(r))
        for event in [START, dict(message=dict(role='toolResult', toolName='bash')),
                      dict(final, message=dict(msg, stopReason='toolUse')),
                      dict(final, message=dict(msg, content=[dict(type='toolCall', name='bash')]))]:
            with self.subTest(event=event), self.assertRaises(ValueError):
                run.consume(event, dict(tools=0))
        for bad in [dict(tools=1), dict(tools=0, calls={'c': {}})]:
            with self.assertRaises(ValueError):
                run.evidence(bad)

    def test_evidence_mismatch(self):
        r = result()
        run.consume(START, r)
        run.consume(END, r)
        for change in [dict(tools=True), dict(tools=2), dict(profile='inspect'),
                       dict(profile='engineer'), dict(head=HEAD), dict(ordinary=False)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                run.evidence(dict(r, **change))
        for change in [dict(error=True), dict(error=0), dict(name='read'), dict(args_sha256='bad')]:
            row = dict(r['calls']['c'], **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                run.evidence(dict(r, calls={'c': row}))

    def test_profile_denial(self):
        with self.assertRaises(ValueError):
            run.consume(START, result('inspect'))
        with self.assertRaises(ValueError):
            run.consume(dict(START, toolName='write'), result('test'))

    def test_validate(self):
        legacy = dict(role='unit', cwd=str(ROOT), task='check')
        job = dict(legacy, profile='test', branch='swarm/unit', base=BASE)
        run.validate([legacy])
        run.validate([job])
        for bad in [dict(legacy, tools='bash'), dict(legacy, profile='test'),
                    dict(job, profile='text'), dict(job, profile='unknown'),
                    dict(job, tools='write'), dict(job, branch='main'), dict(job, base='bad')]:
            with self.subTest(job=bad), self.assertRaises(ValueError):
                run.validate([bad])


if __name__ == '__main__':
    unittest.main()
