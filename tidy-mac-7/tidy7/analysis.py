"""Scoped analysis orchestration; no file mutations."""
from pathlib import Path
from .catalog import stamp,canonical
from .decision import decide
from .evidence import extract,LocalModels,Evidence
from .rules import ACADEMIC
import time

def analyze(c,scope,target,depth='standard',recursive=True,refine=False,progress=lambda *a:None,cancel=lambda:False):
    scope=canonical(scope);target=canonical(target);owner=c.owner(scope);root=c.owner(target)
    if refine and (not owner or owner.mode!='editable'):raise ValueError('Select a registered editable collection or its subfolder')
    if not root or root.mode!='editable':raise ValueError('Select a registered editable destination')
    items=[]
    for p in c.inventory(scope,recursive,cancel):
        items.append(p)
        if len(items)%50==0:progress('Inventory',len(items),0,str(p))
    if cancel():return
    model=LocalModels() if depth!='quick' else None
    for i,p in enumerate(items):
        if cancel():break
        progress('File analysis',i,len(items),str(p));t=time.monotonic()
        try:
            old=None
            if refine:old=p.relative_to(root.root)
            else:
                # Previously sorted archives supply contextual folder hints only; never authoritative.
                rel=p.relative_to(scope)
                if rel.parts and rel.parts[0] in ('Academic Readings','Health','John Reynolds','Sentindo Bem','Academic Research','Course Materials','Screenshots','Photographs','Videos','Fonts'):old=rel
            def get(p):
                # A meaningful existing label does not require routine model inference.
                import re
                meaningful=bool(old and ' - ' in p.stem and not re.match(r'(?i)^(img|dsc|scan|download)[_ -]?\d+',p.stem))
                use_model=depth=='thorough' or (depth=='standard' and not meaningful)
                return extract(p,model if use_model else None,deep=use_model)
            ev,cached=c.evidence(p,depth,get);kind=ev.kind
            if old and kind=='unknown':kind=next((k for k,v in ACADEMIC.items() if old.parent.name==v),kind)
            rules=c.rules(str(root.root),kind)
            q=decide(p,ev,root.root,rules,old)
            folder=Path(q.folder)
            try:
                # Existing physical location is already resolved; only translate logical new suggestions.
                if not refine or folder!=p.parent:q.folder=str(c.destination(root.root,folder.relative_to(root.root)))
            except Exception as e:q.status='Conflict';q.notes.append(str(e));q.folder=str(p.parent)
            q.identity=stamp(p);q.revision=c.get('revision');q.notes.append(('Cached evidence' if cached else 'New extraction')+f'; {time.monotonic()-t:.2f}s')
            lock=c.db.execute('SELECT naming,destination FROM locks WHERE path=?',(str(p),)).fetchone()
            if lock:
                if lock[0]:q.name=p.name;q.notes.append('Filename locked')
                if lock[1]:q.folder=str(p.parent);q.notes.append('Destination locked')
            yield q
        except Exception as e:
            from .decision import Proposal
            yield Proposal(str(p),p.name,str(p.parent),'unknown','Analysis Failed',[str(e)])
        progress('File analysis',i+1,len(items),str(p))

def learn(c,scope,depth,progress=lambda *a:None,cancel=lambda:False):
    root=c.owner(scope)
    if not root or not root.learn or root.mode not in ('learn','editable'):raise PermissionError('Learning not permitted')
    files=list(c.inventory(scope,True,cancel));models=LocalModels() if depth=='thorough' else None;counts={'indexed':0,'errors':0,'cached':0,'total':len(files)}
    for i,p in enumerate(files):
        if cancel():break
        progress('Read-only evidence',i,len(files),str(p))
        try:
            ev,hit=c.evidence(p,depth,lambda p:extract(p,models,deep=bool(models)));counts['indexed']+=1;counts['cached']+=int(hit);counts['errors']+=bool(ev.errors)
        except Exception:counts['errors']+=1
        progress('Read-only evidence',i+1,len(files),str(p))
    return counts
