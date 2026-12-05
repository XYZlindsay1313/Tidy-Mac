"""Read-only FCC form recognizer, independent development component."""
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import re
import unicodedata

@dataclass(frozen=True)
class Suggestion:
    filename: str
    folder: str
    kind: str
    grant_date: str
    status: str = 'provisional'

def norm(s):
    return ' '.join(unicodedata.normalize('NFKC',s).casefold().split())

def lines(page):
    for b in page.get_text('dict',flags=0)['blocks']:
        for l in b.get('lines',[]):
            if abs(l.get('dir',(1,0))[1]) > .1: continue
            s=''.join(v['text'] for v in l['spans']).strip()
            if s: yield (s,*l['bbox'])

def field(rows,label,pattern):
    vals=[]
    for s,x0,y0,x1,y1 in rows:
        if norm(s)!=norm(label): continue
        center=(x0+x1)/2
        hits=[]
        for t,a,b,c,d in rows:
            if 0<=b-y1<=35 and abs((a+c)/2-center)<=35 and re.fullmatch(pattern,t):
                hits.append((abs((a+c)/2-center)+(b-y1),t))
        if hits: vals.append(min(hits)[1])
    return vals[0] if vals and len(set(vals))==1 else None

def recognize(path, *, vessel='Sentindo Bem', boating_permit_holders=()):
    import fitz
    with fitz.open(path) as doc:
        if not len(doc) or doc.needs_pass: return None
        rows=list(lines(doc[0]))
    text=' '.join(r[0] for r in rows)
    if not re.search(r'Federal Communications Commission',text,re.I): return None
    date=field(rows,'Grant Date',r'\d{2}-\d{2}-\d{4}')
    try: date=datetime.strptime(date or '', '%m-%d-%Y').date().isoformat()
    except ValueError: return None
    folder=f'{vessel}/Registration & Licensing'
    if re.search(r'\bRestricted Radiotelephone Operator Permit\b',text,re.I):
        # Name must appear in a discrete address block before the FRN, not in free prose.
        names=set()
        for i,(s,x0,y0,x1,y1) in enumerate(rows):
            m=re.fullmatch(r"([^\W\d_][\w’' -]+),\s*([^\W\d_][\w’' -]+)",s,re.UNICODE)
            if not m: continue
            if not any(0<r[2]-y1<25 and abs(r[1]-x0)<12 and re.match(r'\d+\s+\S',r[0]) for r in rows): continue
            first=m[2].split(); last=m[1].strip()
            if len(first)>1 and len(first[-1].rstrip('.'))==1: first.pop()
            names.add(' '.join(first+[last]).title())
        if len(names)!=1: return None
        name=names.pop()
        dest=folder if norm(name) in {norm(n) for n in boating_permit_holders} else 'Personal Documents/Licenses & Permits'
        return Suggestion(f'FCC - Restricted Radiotelephone Operator Permit - {name} - {date}.pdf',dest,'operator permit',date)
    if re.search(r'\bRADIO STATION AUTHORIZATION\b',text,re.I) and re.search(r'\bShip Recreational or Voluntarily\b',text,re.I):
        name=field(rows,'Ship Name',r"[\w][\w .’'&-]{1,70}")
        if not name or not re.search(r'[^\W\d_]',name): return None
        # Other vessels do not get assigned to the user's vessel collection.
        dest=folder if norm(name)==norm(vessel) else 'Review/Boating Licenses'
        name=re.sub(r'[/\\:\x00-\x1f]','-',name)
        return Suggestion(f'{name} - FCC Ship Radio Station Authorization - {date}.pdf',dest,'ship station authorization',date)
    return None
