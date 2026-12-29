"""Bounded, lead-approved GitHub evidence routing for tool-free Swarm members."""
import base64
import datetime as dt
import hashlib
import http.client
import ipaddress
import json
import re
import socket
import ssl
from urllib.parse import quote

HOST = 'api.github.com'
CAP = 768 * 1024


def require(value):
    if not value:
        raise ValueError('invalid research boundary')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    require(len(dict(pairs)) == len(pairs))
    return dict(pairs)


def route(spec):
    # Specs are supplied by the lead, NEVER by a worker or a returned page.
    kind, text = spec
    require(isinstance(text, str) and 1 <= len(text) <= 128 and text.isprintable())
    if kind in ('repositories', 'issues'):
        return '/search/' + kind + '?per_page=5&q=' + quote(text, safe='')
    require(kind in ('readme', 'file', 'history', 'tree', 'issue'))
    parts = text.split('/')
    require(2 <= len(parts) <= 8 and all(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', p) for p in parts))
    if kind == 'issue':
        require(len(parts) == 3 and re.fullmatch('[1-9][0-9]{0,8}', parts[2]))
        return '/repos/' + '/'.join(parts[:2]) + '/issues/' + parts[2]
    require((len(parts) > 2) == (kind == 'file'))
    if kind == 'file':
        require(text.lower().endswith(('.md', '.py', '.ps1', '.cs', '.js', '.ts', '.go', '.cpp', '.txt', '.sh')))
    suffix = {'file': 'contents/' + '/'.join(parts[2:]), 'readme': 'readme', 'history': 'commits?per_page=5', 'tree': 'contents'}
    return '/repos/' + '/'.join(parts[:2]) + '/' + suffix[kind]


def choose(reply, menu, used):
    require(len(reply) <= 128 and len(used) < 4)
    data = json.loads(reply, object_pairs_hook=unique)
    require(type(data) is dict and set(data) == {'pick'})
    key = data['pick']
    require(type(key) is str and re.fullmatch('[a-z][a-z0-9-]{0,30}', key) and key in menu and key not in used)
    return key, route(menu[key])


def public(address):
    ip = ipaddress.ip_address(address)
    return ip.is_global and not ip.is_multicast and not ip.is_reserved and not getattr(ip, 'ipv4_mapped', None)


class PublicAPI(http.client.HTTPSConnection):
    def connect(self):
        entries = socket.getaddrinfo(HOST, 443, type=socket.SOCK_STREAM)
        require(entries and all(public(item[4][0]) for item in entries))
        family, kind, proto, _, address = entries[0]
        sock = socket.socket(family, kind, proto)
        try:
            sock.settimeout(8)
            sock.connect(address)
            require(sock.getpeername()[0] == address[0])
            self.sock = ssl.create_default_context().wrap_socket(sock, server_hostname=HOST)
        except BaseException:
            sock.close()
            raise


def project(kind, raw):
    require(0 < len(raw) <= CAP)
    data = json.loads(raw.decode('utf8'), object_pairs_hook=unique)
    if kind == 'issue':
        body = data['body'] or ''
        return {'title': data['title'][:180], 'excerpt': body[:3500], 'truncated': len(body) > 3500}
    if kind in ('readme', 'file'):
        require(data['type'] == 'file' and data['encoding'] == 'base64')
        b = base64.b64decode(''.join(data['content'].split()), validate=True)
        require(0 < len(b) <= 262144 and b'\x00' not in b and hashlib.sha1(b'blob %d\0' % len(b) + b).hexdigest() == data['sha'])
        return {'blob': data['sha'], 'excerpt': b.decode('utf-8-sig')[:6000], 'truncated': len(b.decode('utf-8-sig')) > 6000}
    if kind in ('repositories', 'issues'):
        fields = ('full_name', 'description', 'html_url') if kind == 'repositories' else ('title', 'html_url', 'state')
        return {'count': data['total_count'], 'partial': data['incomplete_results'], 'hits': [{k: str(i.get(k))[:200] for k in fields} for i in data['items'][:5]]}
    require(type(data) is list)
    return {'items': [{k: str(x.get(k))[:140] for k in ('name', 'sha', 'html_url')} for x in data[:30]], 'truncated': len(data) > 30}


def fetch(menu, reply, used):
    record = dict(utc=dt.datetime.now(dt.timezone.utc).isoformat(), transport='public-tls', state='rejected')
    client = None
    try:
        key, path = choose(reply, menu, used)
        used.add(key)
        record.update(key=key, path=path, state='unavailable')
        client = PublicAPI(HOST, timeout=8)
        client.request('GET', path, headers={'User-Agent': 'Swarm-public-research', 'Accept': 'application/vnd.github+json'})
        with client.getresponse() as r:
            record.update(status=r.status, remaining=r.getheader('X-RateLimit-Remaining'))
            require(r.status == 200 and r.getheader('Content-Type', '').split(';')[0] == 'application/json')
            raw = r.read(CAP+1)
            require(len(raw) <= CAP)
            view = project(menu[key][0], raw)
            record.update(state='read', sha256=sha(raw), view=view)
    except Exception as error:
        record['error'] = type(error).__name__
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                record.update(state='unavailable', error='close')
                record.pop('view', None)
    return record


def run_round(menu, receipts, *, timeout=15):
    """One lead-controlled, serial batch; no worker-supplied URLs, proxies or file names."""
    import subprocess
    import sys
    from pathlib import Path
    require(type(menu) is dict and 1 <= len(menu) <= 16 and type(receipts) is list and 1 <= len(receipts) <= 4)
    used = set()
    for receipt in receipts:
        raw = Path(receipt).read_bytes()
        stamp = sha(raw)
        try:
            require(len(raw) <= 16384)
            data = json.loads(raw, object_pairs_hook=unique)
            require(data['ok'] is True and data['model'] == 'gpt-6.3-astra' and data['provider'] == 'openai' and
                    data['tools'] == data['rc'] == 0 and data['stop'] == 'stop')
            key, path = choose(data['reply'], menu, used)
        except Exception:
            yield dict(state='rejected', receipt=stamp)
            continue
        used.add(key)
        payload = json.dumps([{key: menu[key]}, data['reply']]).encode()
        try:
            proc = subprocess.run([sys.executable, '-I', '-B', str(Path(__file__).resolve())], input=payload,
                                  capture_output=True, timeout=timeout, check=True)
            result = json.loads(proc.stdout)
            require(result.get('key') == key and result.get('path') == path)
        except Exception as exc:
            result = dict(state='unavailable', key=key, path=path, error=type(exc).__name__)
        yield dict(result, receipt=stamp)


def evidence_chain(menu, topic, steps, *, expected=None):
    """Offline only. Replay a single lead's ordered, independently reviewed public responses.

    The caller holds a separate checkpoint for the topic nonce and previous head. Not a
    network fallback, a signature, or a global counter. Untrusted views still need review.
    """
    require(type(menu) is dict and 1 <= len(menu) <= 16 and type(steps) is list and len(steps) <= 4)
    require(type(topic) is str and re.fullmatch('[0-9a-f]{32}', topic))
    routes = {}
    for key, spec in menu.items():
        require(type(key) is str and re.fullmatch('[a-z][a-z0-9-]{0,30}', key))
        require(type(spec) in (list, tuple) and len(spec) == 2)
        routes[key] = route(spec)
    require(len(set(routes.values())) == len(routes))

    def pin(obj):
        return sha(json.dumps(obj, sort_keys=True, separators=(',', ':')).encode('ascii'))

    head = pin(['swarm-lead-v1', HOST, topic, routes])
    records, keys, stamps = [], set(), set()
    for seq, step in enumerate(steps, 1):
        require(type(step) is tuple and len(step) == 4)
        receipt, path, raw, reviewed_digest = step
        require(type(receipt) is bytes and 0 < len(receipt) <= 16384)
        require(type(raw) is bytes and 0 < len(raw) <= CAP and sha(raw) == reviewed_digest)
        stamp = sha(receipt)
        data = json.loads(receipt.decode('utf8'), object_pairs_hook=unique)
        require(stamp not in stamps and data['ok'] is True and data['provider'] == 'openai' and
                data['model'] == 'gpt-6.3-astra' and data['stop'] == 'stop' and
                all(type(data[k]) is int and data[k] == 0 for k in ('tools', 'rc')))
        require(type(data['reply']) is str and len(data['reply']) <= 192)
        pick = json.loads(data['reply'], object_pairs_hook=unique)
        require(type(pick) is dict and set(pick) == {'pick', 'parent'} and pick['parent'] == head)
        key = pick['pick']
        require(type(key) is str and key in routes and key not in keys and path == routes[key])
        view = project(menu[key][0], raw)
        record = dict(seq=seq, key=key, path=path, receipt=stamp, sha256=reviewed_digest,
                      parent=head, transport='lead-supplied', independent_network=False)
        head = pin(record)
        records.append(dict(record, head=head, view=view))
        keys.add(key)
        stamps.add(stamp)
    require(expected is None or expected == head)
    return dict(head=head, records=records, remaining=4-len(steps), network_requests=0)


if __name__ == '__main__':
    import sys
    batch, answer = json.loads(sys.stdin.buffer.read(8192), object_pairs_hook=unique)
    print(json.dumps(fetch(batch, answer, set())))
