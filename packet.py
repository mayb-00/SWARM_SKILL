"""Offline broker. Only lead-supplied text, only local preview, no commands or source writes."""
import difflib,json,re,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from power import check,digest,receipt,status

def unique(items):
    check(len(dict(items))==len(items));return dict(items)

def text(value,limit=48000):
    check(type(value) is str and 0<len(value.encode())<=limit and all(c.isprintable() or c in '\n\r\t' for c in value))
    return value

def bind(name,source):
    check(type(name) is str and re.fullmatch(r'[a-z][a-z0-9-]{0,30}',name))
    return dict(slot=name,sha=digest(text(source).encode()))

def research(menu,choice):
    # The selected excerpt is lead-reviewed, never a generated URL, shell or file path.
    data=json.loads(text(choice,120),object_pairs_hook=unique)
    check(type(data) is dict and data.keys()=={'pick'} and type(data['pick']) is str and data['pick'] in menu)
    slot=data['pick'];source=menu[slot];return {**bind(slot,source),'excerpt':source,'origin':'lead-approved-excerpt'}

def proposal(root,role,slot,source):
    check(status(root).get(role)=='ready');raw=(root/'raw'/(role+'.json')).read_bytes()
    check(digest(raw)==json.loads((root/'finished'/role).read_bytes())['sha'])
    return preview(slot,source,receipt(raw,role)['reply'])

def preview(slot,source,reply):
    envelope=json.loads(text(reply,100000),object_pairs_hook=unique)
    check(type(envelope) is dict and envelope.keys()=={'slot','sha','before','after'})
    original=bind(slot,source);check(all(envelope[k]==v for k,v in original.items()))
    old=text(envelope['before']);new=text(envelope['after'])
    check(source.find(old)>=0 and source.find(old)==source.rfind(old) and old!=new)
    updated=text(source.replace(old,new,1),96000)
    def lines(s):return [json.dumps(line,ensure_ascii=False) for line in s.splitlines(True)]
    return '\n'.join(difflib.unified_diff(lines(source),lines(updated),fromfile=slot,tofile=slot,lineterm='')),updated
