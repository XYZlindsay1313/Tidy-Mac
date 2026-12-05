"""Single deterministic naming policy. No I/O, no model calls."""
from dataclasses import dataclass, field, asdict
import re, string, unicodedata
from pathlib import Path

ACADEMIC = {'journal article':'Journal Articles','book':'Books','book chapter':'Book Chapters','excerpt':'Book Excerpts','collected essay':'Collected Essays','essay':'Standalone Essays','edited collection':'Edited Collections','review':'Reviews','thesis':'Dissertations & Theses','conference paper':'Conference Papers'}
COLONS = ':：꞉﹕∶'
DEFAULT_TEMPLATES = {'book chapter':'{authors} - {book} - {chapter} - {title}{qualifiers}{year}', 'excerpt':'{authors} - {book} - {chapter} - {title} - Excerpt{qualifiers}{year}', 'collected essay':'{authors} - {title} - In {book}{qualifiers}{year}'}
@dataclass
class Rules:
    accents: bool = False
    lowercase_extension: bool = True
    keep_subtitle: bool = False
    one: str = '{last}, {initial}.'
    two: str = '{last}, {initial}. and {initial2}. {last2}'
    many: str = '{last}, {initial}. et al.'
    month_format: str = 'MM-YYYY'
    prefixes: dict = field(default_factory=lambda:{'John Reynolds':'Reynolds - '})
    templates: dict = field(default_factory=dict)
    known_terms: list = field(default_factory=lambda:['Gus','Yael','Sentindo Bem','John Reynolds','Disinclusion','Disexistence','A Wayward Tetraptych','Project COSOR'])
    def validate(self):
        for name in ('accents','lowercase_extension','keep_subtitle'):
            if type(getattr(self,name)) is not bool: raise ValueError(name)
        if self.month_format not in ('MM-YYYY','YYYY-MM'): raise ValueError('Date format')
        for fmt, required in ((self.one,{'last','initial'}),(self.two,{'last','initial','last2','initial2'}),(self.many,{'last','initial'})):
            check_template(fmt, required)
        if 'et al.' not in self.many: raise ValueError('Multiple authors must retain et al.')
        for kind, fmt in self.templates.items():
            if kind not in ACADEMIC: raise ValueError('Unknown template category')
            required={'authors','title','qualifiers','year'}
            if kind in ('book chapter','excerpt','collected essay'): required.add('book')
            if kind in ('book chapter','excerpt'): required.add('chapter')
            check_template(fmt,required)
            if kind=='excerpt' and 'excerpt' not in fmt.lower(): raise ValueError('Excerpt label required')
        for category,prefix in self.prefixes.items():
            if not category or not isinstance(prefix,str) or re.search(r'[/\\:\x00-\x1f]',prefix): raise ValueError('Invalid prefix')
        if not all(isinstance(t,str) and t.strip() for t in self.known_terms): raise ValueError('Invalid identifying terms')
        return self

def check_template(fmt,required):
    if not isinstance(fmt,str) or len(fmt)>220 or re.search(r'[/\\:\x00-\x1f]',fmt): raise ValueError('Invalid template')
    seen=set()
    for _,f,spec,conv in string.Formatter().parse(fmt):
        if f is not None:
            if f not in required or spec or conv: raise ValueError('Invalid placeholder')
            seen.add(f)
    if seen!=required: raise ValueError('Required fields missing')

def norm(s): return ' '.join(re.findall(r'\w+',unicodedata.normalize('NFKD',s).casefold()))
def plain(s): return ''.join(x for x in unicodedata.normalize('NFKD',s) if not unicodedata.combining(x))
def compact(s): return re.sub(r'\s+',' ',s).strip()
def short(s,r):
    return compact(s if r.keep_subtitle else re.split('['+COLONS+']',s,1)[0])
def author_parts(s):
    s=compact(s).strip(' ,')
    if ',' in s:
        last,given=s.split(',',1); given=given.strip()
    else:
        words=s.split()
        if len(words)<2:return None
        if re.fullmatch(r'\w\.',words[0]): given,last=words[0],' '.join(words[1:])
        else:
            pos=len(words)-1
            while pos>1 and words[pos-1].lower() in {'de','del','da','di','van','von','der','den','la','le','dos','du'}:pos-=1
            given,last=' '.join(words[:pos]),' '.join(words[pos:])
    if not given or not last or not given[0].isalpha():return None
    return last.strip(),given[0].upper()
def format_authors(names,r):
    if not names:return ''
    a=author_parts(names[0]); b=author_parts(names[1]) if len(names)==2 else None
    if not a or (len(names)==2 and not b): return ''
    vals={'last':a[0],'initial':a[1]}
    if b:vals.update(last2=b[0],initial2=b[1])
    return (r.one if len(names)==1 else r.two if len(names)==2 else r.many).format(**vals)
def original_author(prefix,r):
    if re.search(r'\bet\s+al\.?$',prefix,re.I):
        a=author_parts(re.sub(r'\s+et\s+al\.?$','',prefix,flags=re.I));return r.many.format(last=a[0],initial=a[1]) if a else prefix
    # Treat only explicit separated author names as a formatting correction.
    parts=re.split(r'\s+(?:and|&)\s+',prefix)
    return format_authors(parts,r) or prefix

def finish(stem,ext,r):
    stem=plain(stem) if not r.accents else stem
    stem=compact(re.sub(r'[/\\:\x00-\x1f]', '-',stem)).strip(' .')
    if not stem or stem in {'.','..'}: raise ValueError('Empty filename')
    name=stem+(ext.lower() if r.lowercase_extension else ext)
    if len(name.encode('utf-8'))>240:raise ValueError('Filename too long; review required')
    return name

QUAL=re.compile(r'(?i)\b(?:[A-Za-z]+\s+ed\.|annotated|revised|draft\s*\d*|edited|excerpt|translation|[0-9]+(?:st|nd|rd|th)\s+edition|v\d+(?:\.\d+)*)(?=\W|$)')
YEAR=re.compile(r'\s*\(((?:18|19|20)\d{2})\)\s*$')
def qualifiers(stem):return [m.group().strip() for m in QUAL.finditer(stem)]
def date_month(s,r):
    m=re.search(r'\b(\d{4})-(\d{2})-(\d{2})\b',s)
    if not m:return ''
    y,mo,_=m.groups();return f'{mo}-{y}' if r.month_format=='MM-YYYY' else f'{y}-{mo}'

def normalize_existing(name,kind,r):
    p=Path(name); stem=p.stem
    if kind in ACADEMIC and ' - ' in stem:
        a,t=stem.split(' - ',1); a=original_author(a,r)
        year=YEAR.search(t); suffix=year.group(0) if year else ''; body=t[:year.start()] if year else t
        # Do not truncate a composite chapter/essay name across structural separators.
        body=' - '.join(short(x,r) for x in body.split(' - '))
        for q in qualifiers(t):
            if norm(q) not in norm(body):body+=', '+q
        stem=a+' - '+body+suffix
    if r.month_format=='YYYY-MM' and kind not in ACADEMIC:stem=re.sub(r'(?<!\d)(0[1-9]|1[0-2])-((?:19|20)\d{2})(?!\d)',r'\2-\1',stem)
    return finish(stem,p.suffix,r)
