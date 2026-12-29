import base64
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parent))
import research as r


class ResearchTests(unittest.TestCase):
    menu = {'one': ('readme', 'owner/project')}
    reply = '{"pick":"one"}'

    def test_choices(self):
        for text in ['null','{}','{"pick":null}', '{"pick":""}', '{"pick":"one","pick":"one"}',
                     '{"pick":"http://example.com"}', '{"pick":"one","extra":0}', 'x'*129]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                r.choose(text, self.menu, set())
        for used in [{'one'}, set('abcd')]:
            with self.assertRaises(ValueError): r.choose(self.reply, self.menu, used)

    def test_paths(self):
        for spec in [('readme','../project'), ('issue','o/r/0'), ('file','o/r/../test.md'), ('file','o/r/a.exe'), ('tree','o/r?x=3')]:
            with self.assertRaises(ValueError): r.route(spec)
        self.assertTrue(r.route(('issues','a&b#c')).endswith('a%26b%23c'))

    def test_addresses(self):
        for addr in ['127.0.0.1','192.168.0.1','::1','::ffff:127.0.0.1','198.18.0.36','169.254.169.254','224.0.0.1']:
            self.assertFalse(r.public(addr))
        with patch('socket.getaddrinfo',return_value=[(2,1,6,'',('8.8.8.8',443)),(2,1,6,'',('10.0.0.1',443))]),patch('socket.socket') as sock:
            self.assertEqual('unavailable',r.fetch(self.menu,self.reply,set())['state'])
            sock.assert_not_called()

    def test_no_redirect_or_oversize(self):
        for status,n in [(301,4),(403,4),(200,r.CAP+1)]:
            with patch('research.PublicAPI') as client:
                res=client.return_value.getresponse.return_value.__enter__.return_value
                res.status=status;res.getheader.return_value='application/json';res.read.return_value=b'x'*n
                self.assertEqual('unavailable',r.fetch(self.menu,self.reply,set())['state'])
                self.assertEqual(1,client.return_value.request.call_count)

    def test_lead_chain_is_offline_bounded_and_ordered(self):
        menu = {k: ('issues', k) for k in 'abcde'}
        topic = 'a' * 32
        raw = b'{"items":[],"total_count":0,"incomplete_results":false}'
        steps = []
        def make(key, **changes):
            parent = r.evidence_chain(menu, topic, steps)['head']
            msg = dict(provider='openai', model='gpt-6.3-astra', ok=True, rc=0, tools=0, stop='stop',
                       reply=json.dumps(dict(pick=key, parent=parent)))
            msg.update(changes)
            return json.dumps(msg).encode(), r.route(menu[key]), raw, r.sha(raw)
        with patch('socket.socket') as sock:
            first = make('a')
            for bad in [make('a', tools=False), make('a', tools=1), make('a', provider='other'),
                        make('a', reply='{"pick":"a"}'), (first[0], '/wrong', *first[2:]),
                        (*first[:2], raw+b' ', first[3])]:
                with self.assertRaises(ValueError): r.evidence_chain(menu, topic, [bad])
            steps.append(first)
            for bad in [first, make('a')]:
                with self.assertRaises(ValueError): r.evidence_chain(menu, topic, steps+[bad])
            for k in 'bcd': steps.append(make(k))
            result = r.evidence_chain(menu, topic, steps)
            self.assertEqual((0, 0), (result['remaining'], result['network_requests']))
            self.assertFalse(result['records'][-1]['independent_network'])
            with self.assertRaises(ValueError): r.evidence_chain(menu, topic, steps+[make('e')])
            with self.assertRaises(ValueError): r.evidence_chain(menu, 'b'*32, steps)
            with self.assertRaises(ValueError): r.evidence_chain(menu, topic, steps[::-1])
            with self.assertRaises(ValueError): r.evidence_chain(menu, topic, steps[:-1], expected=result['head'])
            with self.assertRaises(ValueError): r.evidence_chain(dict(menu, extra=menu['a']), topic, [])
            sock.assert_not_called()

    def test_source_digest(self):
        body=b'example'
        row={'type':'file','encoding':'base64','content':base64.b64encode(body).decode(),'sha':hashlib.sha1(b'blob 7\0example').hexdigest()}
        self.assertEqual('example',r.project('file', json.dumps(row).encode())['excerpt'])
        row['sha']='0'*40
        with self.assertRaises(ValueError):r.project('file',json.dumps(row).encode())


if __name__ == '__main__': unittest.main()
