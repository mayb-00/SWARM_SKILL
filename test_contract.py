from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import contract


class ContractTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / '合同'
        self.path = self.root / 'contract.json'
        self.file = self.root / '资料' / '审核稿.txt'
        self.file.parent.mkdir(parents=True)
        self.raw = '第一条\r\n保留原文。\n'.encode()
        self.file.write_bytes(self.raw)
        self.spec = {'file': '资料/审核稿.txt', 'sha256': sha256(self.raw).hexdigest()}
        self.item = dict(id='a_1', source='ref-1', quote='条\r\n保留',
                         accept='符合', reject='不符合', action='检查', priority=1)
        self.data = dict(goal='长期保存', sources={'ref-1': self.spec}, items=[self.item])

    def save(self):
        raw = json.dumps(self.data, ensure_ascii=False, indent=2).encode() + b'\r\n'
        self.path.write_bytes(raw)
        return raw

    def invalid(self):
        self.save()
        with self.assertRaises(ValueError):
            contract.load(self.path)

    def test_exact_bytes(self):
        self.data['items'].append(dict(self.item, id='b'*40, action='字'*500, priority=100))
        raw = self.save()
        self.assertEqual(contract.load(self.path), self.data)
        self.assertEqual(contract.fingerprint(self.path), sha256(raw).hexdigest())
        self.path.write_bytes(raw + b' ')
        self.assertEqual(contract.fingerprint(self.path), sha256(raw + b' ').hexdigest())

    def test_drift(self):
        self.save()
        self.file.write_bytes(self.raw + b' ')
        for check in (contract.load, contract.fingerprint):
            with self.assertRaises(ValueError):
                check(self.path)
        self.file.unlink()
        self.invalid()

    def test_every_source_checked(self):
        self.data['sources']['extra'] = dict(self.spec, sha256='0'*64)
        self.invalid()
        self.data['sources']['extra'] = dict(self.spec, file='other.txt', sha256=sha256(b'abc').hexdigest())
        (self.root / 'other.txt').write_bytes(b'abc')
        self.item['source'] = 'extra'
        self.invalid()

    def test_utf8(self):
        self.path.write_bytes(json.dumps(self.data).encode('utf-16'))
        with self.assertRaises(ValueError):
            contract.load(self.path)
        self.file.write_bytes(self.raw + b'\xff')
        self.spec['sha256'] = sha256(self.file.read_bytes()).hexdigest()
        self.invalid()

    def test_fields(self):
        for obj in (self.data, self.spec, self.item):
            for key in list(obj):
                with self.subTest(key=key):
                    value = obj.pop(key)
                    self.invalid()
                    obj[key] = None
                    self.invalid()
                    obj[key] = value
            obj['unknown'] = True
            self.invalid()
            del obj['unknown']
        self.data['items'] = []
        self.invalid()

    def test_duplicates(self):
        raw = self.save()
        for key in (b'goal', b'ref-1', b'file', b'quote'):
            token = b'"' + key + b'":'
            self.path.write_bytes(raw.replace(token, token + b'null,' + token))
            with self.assertRaises(ValueError):
                contract.load(self.path)
        self.data['items'].append(self.item.copy())
        self.invalid()

    def test_values(self):
        line = ['', ' ', '字'*501, 'x\n', 'x\ry', 'a\u2028b', 2]
        cases = {'priority': [True, 1.0, '1', 0, 101], 'source': ['missing', []],
                 'quote': ['', '\r\n', '条保留', '条\n保留', '缺失'],
                 'id': ['A', '1x', '中', 'a.b', 'x'*41, 'a\n'],
                 'accept': line, 'reject': line, 'action': line}
        for key, values in cases.items():
            old = self.item[key]
            for value in values:
                with self.subTest(key=key, value=value):
                    self.item[key] = value
                    self.invalid()
            self.item[key] = old
        self.spec['sha256'] = self.spec['sha256'].upper()
        self.invalid()

    def test_escape(self):
        outside = self.root.parent / 'outside.txt'
        outside.write_bytes(self.raw)
        for name in (str(self.file), str(outside), '../outside.txt', r'..\outside.txt',
                     '资料/../../outside.txt', 'C:outside.txt', r'\\server\share\file'):
            with self.subTest(name=name):
                self.spec['file'] = name
                self.invalid()

    def test_hard_link(self):
        link = self.root / 'alias'
        link.hardlink_to(self.file)
        self.spec['file'] = 'alias'
        self.invalid()

    def test_symlinks(self):
        for target in (self.file, self.file.parent):
            link = self.root / ('alias-' + target.name)
            try:
                link.symlink_to(target, target_is_directory=target.is_dir())
            except (OSError, NotImplementedError):
                self.skipTest('symlink creation unavailable')
            self.spec['file'] = link.name + ('/' + self.file.name if target.is_dir() else '')
            self.invalid()


if __name__ == '__main__':
    unittest.main()
