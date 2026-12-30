import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import verdict


class VerdictTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir='.')
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'checker-1.json'
        self.request = dict(kind='review', challenge='ab' * 32, base='c' * 40, excluded={'author'})
        self.reply = dict(kind='review', challenge=self.request['challenge'], bit=1, reason='通过')
        self.call = dict(name='bash', error=False, args_sha256='d' * 64)
        self.receipt = dict(role='checker-1', pid=42, ok=True, rc=0, stop='stop',
                            thinking='medium', provider='openai', model='gpt-6.3-astra',
                            profile='test', ordinary=True, branch='swarm/check',
                            base='c' * 40, head='c' * 40, tools=1, calls={'id': self.call},
                            reply=json.dumps(self.reply, ensure_ascii=False))

    def check(self, **changes):
        raw = json.dumps(dict(self.receipt, **changes), ensure_ascii=False, indent=2).encode() + b'\r\n'
        self.path.write_bytes(raw)
        return verdict.read(self.path, **self.request)

    def test_result(self):
        result = self.check()
        self.assertEqual(result, dict(role='checker-1', pid=42, bit=1, reason='通过',
                                      digest=hashlib.sha256(self.path.read_bytes()).hexdigest()))

    def test_profiles(self):
        for kind in ('contract', 'supervisor', 'review'):
            self.request['kind'] = kind
            reply = json.dumps(dict(self.reply, kind=kind, bit=0, reason='x' * 1000))
            self.assertEqual(self.check(reply=reply)['bit'], 0)
            inspect = dict(profile='inspect', calls={'id': dict(self.call, name='read')}, reply=reply)
            if kind == 'review':
                with self.assertRaises(ValueError):
                    self.check(**inspect)
            else:
                self.assertEqual(self.check(**inspect)['bit'], 0)

    def test_identity(self):
        for filename in ('other.json', 'checker-1.txt', 'checker-1.JSON'):
            self.path = self.path.with_name(filename)
            with self.assertRaises(ValueError):
                self.check()
        self.path = self.path.with_name('checker-1.json')
        self.request['excluded'].add('CHECKER-1')
        with self.assertRaises(ValueError):
            self.check()

    def test_evidence(self):
        for change in [dict(pid=n) for n in (True, 0, -1, 1.0, '1')] + [
                dict(ok=1), dict(rc=False), dict(rc=1), dict(stop='error'), dict(ordinary=1),
                dict(thinking='low'), dict(provider='other'), dict(model='other'),
                dict(branch='main'), dict(head='a' * 40), dict(base='a' * 40, head='a' * 40),
                dict(profile='research'), dict(tools=True), dict(tools=2), dict(calls={}),
                dict(calls={'id': dict(self.call, error=True)}),
                dict(calls={'id': dict(self.call, name='read')}),
                dict(calls={'id': dict(self.call, args_sha256='bad')})]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.check(**change)

    def test_reply(self):
        bad = [dict(bit=b) for b in (True, False, 1.0, -1, 2, '0')]
        bad += [dict(reason=s) for s in (None, '', '  ', 'a\nb', 'x\r', 'a\u2028b', 'x' * 1001)]
        bad += [dict(kind='contract'), dict(challenge='f' * 64), dict(extra=1)]
        for change in bad:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.check(reply=json.dumps(dict(self.reply, **change)))
        for text in (self.reply, '[]', '{}', 'not JSON', '{"bit":0,' + self.receipt['reply'][1:]):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.check(reply=text)

    def test_invalid_even_if_matching(self):
        for change in [dict(kind='other'), dict(challenge='A' * 64), dict(challenge='a' * 63)]:
            request = dict(self.request, **change)
            receipt = dict(self.receipt, reply=json.dumps(dict(self.reply, **change)))
            self.path.write_bytes(json.dumps(receipt).encode())
            with self.subTest(change=change), self.assertRaises(ValueError):
                verdict.read(self.path, **request)

    def test_duplicate_receipt_key(self):
        self.path.write_bytes(b'{"pid":1,' + json.dumps(self.receipt).encode()[1:])
        with self.assertRaises(ValueError):
            verdict.read(self.path, **self.request)


if __name__ == '__main__':
    unittest.main()
