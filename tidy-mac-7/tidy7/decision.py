"""One final decision path, regardless of analyzer or archive."""
from dataclasses import dataclass,asdict,field
from pathlib import Path
import re,urllib.parse
from .rules import *
from .evidence import IMAGE,VIDEO

@dataclass
class Proposal:
    source:str;name:str;folder:str;kind:str;status:str;notes:list=field(default_factory=list);options:list=field(default_factory=list);identity:list=field(default_factory=list);revision:int=0
    @property
    def destination(self):return str(Path(self.folder)/self.name)

def has(s,term):return bool(re.search(r'(?<!\w)'+re.escape(term)+r'(?!\w)',s,re.I))
def title_case(t):
    # Preserve mixed-case spellings, and only normalize obviously all-capital extracted titles.
    if t.isupper() or (t.istitle() and len(t.split())>2):
        words=t.lower().split();small={'a','an','the','of','in','and','or','for','to','on','with','by','as','at','from'}
        return ' '.join(w.capitalize() if i in (0,len(words)-1) or w not in small else w for i,w in enumerate(words))
    return t

def academic_name(kind,f,old,r):
    authors=format_authors(f.get('authors',[]),r);title=title_case(short(f.get('title',''),r));year=str(f.get('year',''));book=title_case(short(f.get('book',''),r));chapter=str(f.get('chapter',''))
    if not authors or not title:return None
    if kind in ('book chapter','excerpt') and (not book or not chapter):return None
    if kind=='collected essay' and not book:return None
    if chapter and chapter.lower()!='introduction' and not re.fullmatch(r'(?:\d+|[IVXLCDM]+)(?:[-–]\d+)?',chapter):return None
    original_year=YEAR.search(old);year=year if re.fullmatch(r'(?:18|19|20)\d{2}',year) else original_year[1] if original_year else ''
    q=list(qualifiers(old));
    for value in f.get('qualifiers',[]):
        if isinstance(value,str) and norm(value) not in [norm(x) for x in q]:q.append(value)
    if kind=='excerpt':q=[x for x in q if x.lower()!='excerpt']
    if kind=='edited collection':authors+=' (ed.)'
    fmt=r.templates.get(kind,DEFAULT_TEMPLATES.get(kind,'{authors} - {title}{qualifiers}{year}'))
    stem=fmt.format(authors=authors,title=title,book=book,chapter=('Introduction' if chapter.lower()=='introduction' else 'Ch. '+chapter),qualifiers=', '+', '.join(q) if q else '',year=' ('+year+')' if year else '')
    return stem

def decide(path,ev,root,r,old_relative=None):
    p=Path(path);root=Path(root);f=dict(ev.facts);kind=ev.kind;notes=list(ev.verified)+list(ev.pending);notes+=['Analyzer: '+e for e in ev.errors];options=[];conflict=False
    model=f.get('model_candidates',{})
    if kind in ACADEMIC and isinstance(model,dict):
        text=norm(ev.text[:12000]);title=model.get('title');authors=model.get('authors');year=str(model.get('year',''))
        if not f.get('title') and isinstance(title,str) and len(norm(title))>5 and norm(title) in text:f['title']=title
        if not f.get('authors') and isinstance(authors,list) and 0<len(authors)<=30 and all(isinstance(a,str) and len(norm(a))>4 and norm(a) in text for a in authors):
            # Do not accept model-derived authorship without review; byline roles may still be ambiguous.
            f['authors']=authors;notes.append('Candidate author list occurs in opening text; verify author roles.');conflict=True
        if not f.get('year') and re.fullmatch(r'(?:18|19|20)\d{2}',year) and year in text:notes.append('Candidate year in text, not independently verified.')
    old=Path(old_relative) if old_relative else None;oldfolder=old.parent if old else None
    prior_kind=next((k for k,v in ACADEMIC.items() if oldfolder and oldfolder.name==v),None)
    if kind=='unknown' and prior_kind:kind=prior_kind;notes.append('Existing publication classification retained provisionally, not verified.')
    try: name=normalize_existing(p.name,kind,r)
    except ValueError:name=p.name;notes.append('Existing name requires manual review.')
    folder=oldfolder if oldfolder else Path('Needs Manual Review');newfolder=None;candidate=None;identified=False
    # Content-derived facts are separate from the model's suggestions.
    if kind in ACADEMIC:
        if ev.kind in ACADEMIC:newfolder=Path('Academic Readings')/ACADEMIC[kind]
        candidate=academic_name(kind,f,p.stem,r)
        identified=bool(candidate and ev.verified and not conflict)
        if candidate and old and prior_kind and ' - ' in p.stem:
            # Retain a shorter already recognizable title if it is an initial segment of the verified title.
            oldtitle=p.stem.split(' - ',1)[1];oldtitle=YEAR.sub('',oldtitle);newtitle=short(f.get('title',''),r)
            if kind in ('journal article','book','essay') and len(norm(oldtitle))>=10 and norm(newtitle).startswith(norm(oldtitle)+' ') and not qualifiers(oldtitle):
                candidate=candidate.replace(title_case(newtitle),oldtitle,1)
                notes.append('Retained concise existing title.')
        if prior_kind and ev.kind in ACADEMIC and prior_kind!=ev.kind:conflict=True;notes.append('Publication evidence differs from current folder.')
        oy=YEAR.search(p.stem)
        if oy and f.get('year') and oy[1]!=str(f['year']):conflict=True;notes.append('Publication year differs from original filename.')
    elif kind=='license':
        if f.get('license_name'):
            candidate=f['license_name'];identified=True;newfolder=Path(f.get('folder','Personal Documents/Licenses & Permits'))
    elif kind=='course material':
        newfolder=Path('Course Materials')/f.get('course','Other');candidate=f.get('name');identified=bool(candidate)
    elif kind in ('health insurance','medical record'):
        newfolder=Path('Health')/('Health Insurance' if kind=='health insurance' else 'Medical Records');candidate=f.get('name');identified=bool(candidate)
    elif kind=='artwork':newfolder=Path('Arts & Media')/f.get('collection','Other');candidate=f.get('name');identified=bool(candidate)
    elif kind=='font':newfolder=Path('Fonts');identified=True
    elif kind=='screenshot':newfolder=Path('Screenshots');identified=True
    elif kind=='image':newfolder=Path('Photographs')
    elif kind=='video':newfolder=Path('Videos')
    elif kind=='invoice':newfolder=Path('Financial Records/Invoices')
    # Explicit file/folder association, not inferred identity from faces or scene.
    context=p.stem+' '+str(oldfolder or '')
    if has(context,'Reynolds'):
        newfolder=oldfolder if oldfolder and oldfolder.parts and oldfolder.parts[0]=='John Reynolds' else Path('John Reynolds')/('Photographs' if kind=='image' else 'Documents');notes.append('Existing Reynolds association retained.')
    if has(context,'Sentindo Bem') or re.search(r'(?i)(?:^|[_ -])sentindo(?:[_ -]|$)',p.stem):
        if kind=='image':
            equip=re.search(r'(?i)\b(pss|yacht controller)\b',p.stem.replace('_',' '))
            if equip:
                newfolder=Path('Sentindo Bem/Equipment & Manuals');candidate='Sentindo Bem - '+('PSS' if equip[1].lower()=='pss' else 'Yacht Controller');notes.append('Equipment label retained from original filename.')
            else:newfolder=oldfolder if oldfolder and oldfolder.parts[0]=='Sentindo Bem' else Path('Sentindo Bem/Photographs')
        elif kind=='video':newfolder=Path('Sentindo Bem/Videos')
    # Model output is a candidate; validate bibliographic fields against front matter, and do not replace meaningful existing names with generic image labels.
    model=f.get('model_candidates',{})
    if kind in ('image','video') and isinstance(model,dict) and isinstance(model.get('subject'),str):
        s=compact(model['subject'])[:100]
        if s and re.fullmatch(r'(?i)(?:img|dsc|pxl)[_ -]?\d+(?:\(\d+\))?',p.stem):
            candidate=s;notes.append('Local visual interpretation; review subject before approval.')
        elif s:notes.append('Visual interpretation: '+s)
    if oldfolder and newfolder and oldfolder!=newfolder:
        if identified or (ev.kind in ACADEMIC and ev.verified):folder=newfolder;conflict=True;notes.append('Destination change requires review.')
        else:notes.append('Insufficient evidence to replace existing folder.')
    elif newfolder:folder=newfolder
    if candidate and kind in ('health insurance','medical record','invoice') and oldfolder and not re.match(r'(?i)^(IDCard|scan|download|IMG)[_ -]?',p.stem):
        notes.append('Existing descriptive record name retained.');candidate=None
    if candidate:
        # Preserve old qualified academic editions, date and identifying terms.
        if kind not in ACADEMIC:
            olddate=re.search(r'\b(?:0[1-9]|1[0-2])-(?:19|20)\d{2}\b',p.stem)
            if olddate and olddate[0] not in candidate:candidate+=' - '+olddate[0]
        missing=[x for x in r.known_terms if has(p.stem,x) and not has(candidate,x) and not (x=='John Reynolds' and folder.parts and folder.parts[0]=='John Reynolds')]
        if missing:
            notes.append('Original identifying term(s) would be lost: '+', '.join(missing));conflict=True
            try:options.append({'name':finish(candidate,p.suffix,r),'folder':str(root/folder),'reason':'Content candidate; original name retained by default'})
            except ValueError:pass
        else:
            try:name=finish(candidate,p.suffix,r)
            except ValueError:notes.append('Candidate too long or unsafe.');conflict=True
    for category,prefix in r.prefixes.items():
        if folder.parts and folder.parts[0]==category and prefix:
            stem=Path(name).stem
            if category=='John Reynolds':stem=re.sub(r'(?i)^(?:John\s+Reynolds|Reynolds)\s*[-–—:]?\s*','',stem)
            if not stem.startswith(prefix):stem=prefix+stem
            try:name=finish(stem,Path(name).suffix,r)
            except ValueError:conflict=True
    if kind=='screenshot' and not has(name,'Screenshot'):name=finish('Screenshot - '+Path(name).stem,p.suffix,r)
    # Retention is not independent verification. Unresolved items are not called improvements.
    unchanged=oldfolder==folder and p.name==name
    status='Conflict' if conflict else 'Already Compliant' if unchanged and identified else 'Identification Incomplete' if not identified else 'Improvement'
    if not identified and name!=p.name and not conflict:status='Formatting Corrected' if candidate is None else 'Provisional Improvement'
    if old is None and folder==Path('Needs Manual Review'):status='Identification Incomplete'
    options.insert(0,{'name':p.name,'folder':str(p.parent),'reason':'Keep original'})
    if conflict and name!=p.name:options.append({'name':name,'folder':str(root/folder),'reason':'Content-derived proposal'})
    if oldfolder and oldfolder!=folder:options.append({'name':name,'folder':str(root/oldfolder),'reason':'Retain previous folder'})
    return Proposal(str(p),name,str(root/folder),kind,status,notes,options)
