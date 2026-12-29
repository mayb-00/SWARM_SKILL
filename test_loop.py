import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import loop


STEPS = [
    dict(action='init', note='Local handoff', gates=['tests']),
    dict(action='plan', note='Prepare report'),
    dict(action='work', note='Report ready', members=[['author', 'a'*64]]),
    dict(action='integrate', note='Tests passed'),
    dict(action='review', note='Checked report', members=[['reviewer', 'b'*64]],
         passed=['tests'], todo=[]),
]
DELIVERY = dict(action='delivered', note='Verified local copy', digest='ab'*32)
PUBLICATION = dict(action='published', note='Verified release', digest='cd'*32, revision='e'*40)


class LoopTests(unittest.TestCase):
    def setUp(self):
        self.states = []
        state = None
        for event in STEPS:
            state = loop.advance(state, event)
            self.states.append(state)
        self.release = state
        self.assertEqual(state['phase'], 'release')

    def test_completion(self):
        for event in (DELIVERY, PUBLICATION):
            done = loop.advance(self.release, event)
            self.assertEqual(done['phase'], 'done')
            self.assertEqual(done['digest'], event['digest'])
            self.assertEqual(done['next'], event['note'])
            if event == DELIVERY:
                self.assertNotIn('revision', done)
            else:
                self.assertEqual(done['revision'], event['revision'])
            for retry in (DELIVERY, PUBLICATION):
                with self.assertRaises(ValueError):
                    loop.advance(done, retry)

    def test_release_required(self):
        for state in self.states[:-1] + [dict(self.release, pending=['tests'])]:
            for event in (DELIVERY, PUBLICATION):
                with self.subTest(phase=state['phase'], action=event['action']):
                    with self.assertRaises(ValueError):
                        loop.advance(state, event)

    def test_invalid_evidence(self):
        for event in (DELIVERY, PUBLICATION):
            for digest in (None, '', 'a'*63, 'a'*65, 'F'*64, 'g'*64):
                with self.assertRaises(ValueError):
                    loop.advance(self.release, dict(event, digest=digest))
            with self.assertRaises(ValueError):
                loop.advance(self.release, dict(event, note=''))
        for revision in ('', PUBLICATION['revision']):
            with self.assertRaises(ValueError):
                loop.advance(self.release, dict(DELIVERY, revision=revision))
        for revision in (None, 'a'*39, 'a'*65, 'z'*40):
            with self.assertRaises(ValueError):
                loop.advance(self.release, dict(PUBLICATION, revision=revision))

    def test_delivery_cli_and_replay(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            root = Path(tmp) / 'journal'
            for event in STEPS:
                loop.journal(root, event)
            cmd = [sys.executable, '-I', '-B', loop.__file__, str(root), 'delivered', DELIVERY['note']]
            digest = ['--digest', DELIVERY['digest']]
            for args in ([], digest + ['--revision', PUBLICATION['revision']]):
                result = subprocess.run(cmd + args, capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(loop.journal(root), self.release)
            output = json.loads(subprocess.check_output(cmd + digest))
            expected = loop.advance(self.release, DELIVERY)
            self.assertEqual(loop.journal(root), expected)
            self.assertEqual(output, {k: v for k, v in expected.items() if k != 'used'})


if __name__ == '__main__':
    unittest.main()
