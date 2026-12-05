"""Archive registry, bounded inventory and durable operation records. No AI in permissions."""
import os,stat,sqlite3,json,uuid,time,unicodedata,hashlib,shutil,sys,ctypes,subprocess
from pathlib import Path
from dataclasses import dataclass,asdict
from .rules import Rules

PACKAGES={'.app','.photoslibrary','.photolibrary','.fcpbundle','.imovielibrary','.band','.logicx','.pages','.numbers','.key','.bundle','.framework','.rtfd','.pkg','.xcodeproj','.xcworkspace','.sparsebundle','.lrdata'}
def fold(p):return tuple(unicodedata.normalize('NFC',v).casefold() for v in Path(p).parts)
def inside(p,r):return fold(p)[:len(fold(r))]==fold(r)
def overlap(a,b):return inside(a,b) or inside(b,a)
def canonical(p):
    p=Path(p).absolute()
    if '..' in p.parts or any(q.is_symlink() for q in (p,*p.parents)):raise ValueError('Symbolic links and ambiguous paths are not supported')
    return p.resolve()
def valid_name(s):
    if not s or s.startswith('.') or any(x in s for x in ('/',':','\\','\0')) or any(ord(c)<32 for c in s) or len(s.encode())>240:raise ValueError('Unsafe name')
    return s
def opaque(p):return p.suffix.lower() in PACKAGES or p.name.lower().endswith('_files') or any((p/x).exists() for x in ('.git','package.json','pyproject.toml','Contents/Info.plist'))
def stamp(p):
    s=p.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1:raise ValueError('Only ordinary single-linked files supported')
    return [s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns]
def rootstamp(p):
    s=p.stat();return [s.st_dev,s.st_ino,getattr(s,'st_birthtime',0)]
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def exclusive(src,dst):
    """Exclusive atomic rename on supported platforms; no unsafe fallback."""
    lib=ctypes.CDLL(None,use_errno=True)
    if sys.platform=='darwin':ret=lib.renamex_np(os.fsencode(src),os.fsencode(dst),4)
    elif sys.platform.startswith('linux'):ret=lib.renameat2(-100,os.fsencode(src),-100,os.fsencode(dst),1)
    else:raise OSError('Exclusive rename not supported')
    if ret:raise OSError(ctypes.get_errno(),os.strerror(ctypes.get_errno()))
def collision(p,except_path=None):
    return any(fold(q)==fold(p) and q!=except_path for q in p.parent.iterdir()) if p.parent.exists() else False

def syncdir(p):
    try:
        fd=os.open(p,os.O_RDONLY);os.fsync(fd);os.close(fd)
    except OSError:pass

@dataclass
class Profile:
    root:str;mode:str='editable';pinned:bool=True;rename:bool=True;restructure:bool=True;intake:bool=False;outbound:bool=False;backup:bool=True;lifecycle:str='Ongoing';intervention:str='Standard';learn:bool=True;identity:list|None=None

class Catalog:
    def __init__(self,data,home=None):
        self.data=canonical(data);self.data.mkdir(parents=True,exist_ok=True);self.home=Path(home or Path.home());self.path=self.data/'archive7.sqlite3';marker=self.data/'archive7.initialized';self.cosor=str(canonical(self.home/'Documents/Project COSOR'))
        fresh=not self.path.exists()
        if self.path.is_symlink():raise ValueError('Unsafe catalog file')
        if fresh and marker.exists():raise RuntimeError('Catalog missing; restore it before editing')
        self.db=sqlite3.connect(self.path,timeout=20);self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL');self.db.execute('PRAGMA synchronous=FULL')
        if fresh:
            try:
                with self.db:
                    self.db.executescript('''CREATE TABLE profiles(root TEXT PRIMARY KEY, record TEXT NOT NULL); CREATE TABLE config(key TEXT PRIMARY KEY, value TEXT NOT NULL); CREATE TABLE files(path TEXT PRIMARY KEY, ident TEXT, evidence TEXT, updated REAL); CREATE TABLE history(id INTEGER PRIMARY KEY,src TEXT,dst TEXT,identity TEXT,state TEXT,action TEXT,created REAL); CREATE TABLE copies(id INTEGER PRIMARY KEY,src TEXT,dst TEXT,sha TEXT,source_identity TEXT,target_identity TEXT,state TEXT); CREATE TABLE locks(path TEXT PRIMARY KEY,naming INTEGER,destination INTEGER); CREATE TABLE aliases(old TEXT PRIMARY KEY,new TEXT); CREATE TABLE virtual(name TEXT PRIMARY KEY,query TEXT); CREATE TABLE decisions(path TEXT PRIMARY KEY,record TEXT);''')
                    self.save_profile(Profile(self.cosor,'learn',rename=False,restructure=False,backup=False),initial=True)
                    self.set('rules',asdict(Rules()));self.set('revision',0)
                    self.import_legacy()
                marker.write_text('Tidy Mac 7 catalog; preserve with backups.\n')
            except BaseException:
                self.db.close();raise
        self.profiles();self.rules().validate()
    def close(self):self.db.close()
    def get(self,k,default=None):
        r=self.db.execute('SELECT value FROM config WHERE key=?',(k,)).fetchone();return json.loads(r[0]) if r else default
    def set(self,k,v):self.db.execute('INSERT OR REPLACE INTO config VALUES(?,?)',(k,json.dumps(v)))
    def bump(self):self.set('revision',self.get('revision',0)+1)
    def rules(self,root=None,kind=None):
        base=self.get('rules');over=self.get('rule_overrides',{});keys=['*|'+str(kind),str(root)+'|*',str(root)+'|'+str(kind)]
        for k in keys:
            for name,value in over.get(k,{}).items():
                if name in ('templates','prefixes'):base[name].update(value)
                else:base[name]=value
        return Rules(**base).validate()
    def save_rules(self,r,root=None,kind=None):
        r.validate()
        with self.db:
            if root or kind:
                v=self.get('rule_overrides',{});v[(str(root) if root else '*')+'|'+(kind or '*')]=asdict(r);self.set('rule_overrides',v)
            else:self.set('rules',asdict(r))
            self.bump()
    def profiles(self):
        out=[Profile(**json.loads(r[0])) for r in self.db.execute('SELECT record FROM profiles')]
        if not any(p.root==self.cosor and p.mode=='learn' and not p.rename and not p.restructure for p in out):raise RuntimeError('Permanent protection missing')
        for p in out:
            if p.mode not in ('editable','learn','protected','excluded') or not Path(p.root).is_absolute() or (p.mode!='editable' and (p.rename or p.restructure or p.intake or p.outbound)):raise RuntimeError('Invalid registry')
        return out
    def save_profile(self,p,initial=False):
        p.root=str(canonical(p.root));r=Path(p.root)
        if overlap(r,self.data):raise ValueError('Archive overlaps software data')
        if p.root==self.cosor and p.mode!='learn':raise PermissionError('COSOR is permanently protected')
        if p.mode not in ('editable','learn','protected','excluded'):raise ValueError('Invalid mode')
        if not initial and p.mode=='editable' and any(q.mode!='editable' and inside(r,q.root) for q in self.profiles()):raise PermissionError('Cannot grant editing inside protected collection')
        if p.mode!='editable':p.rename=p.restructure=p.intake=p.outbound=False
        if r.exists():p.identity=rootstamp(r)
        elif not initial:raise ValueError('Folder unavailable')
        self.db.execute('INSERT OR REPLACE INTO profiles VALUES(?,?)',(p.root,json.dumps(asdict(p))))
        if not initial:self.bump();self.db.commit()
    def import_legacy(self):
        old=self.data/'archive6.sqlite3'
        if old.exists():
            with sqlite3.connect(old.as_uri()+'?mode=ro',uri=True) as db:
                db.row_factory=sqlite3.Row
                for row in db.execute('SELECT * FROM profiles'):
                    p=Profile(row['root'],row['mode'],learn=bool(row['organization'] or row['content']))
                    s=db.execute('SELECT payload,root_token FROM settings6 WHERE profile=?',(row['id'],)).fetchone()
                    if s:
                        d=json.loads(s[0]);
                        for k in ('pinned','rename','restructure','intake','outbound','backup','lifecycle','intervention'):
                            if k in d:setattr(p,k,d[k])
                    if p.root!=self.cosor:self.save_profile(p,initial=True)
                # Import known category aliases, routing and rule preferences, not unverified AI suggestions.
                tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if 'folder_names67' in tables:
                    for row in db.execute('SELECT p.root,f.logical,f.physical FROM folder_names67 f JOIN profiles p ON f.profile=p.id'):
                        if row[1]!=row[2]:self.db.execute('INSERT OR REPLACE INTO aliases VALUES(?,?)',(str(Path(row[0])/row[1]),str(Path(row[0])/row[2])))
                if 'rules6' in tables:
                    base=self.get('rules');over={};ids={r['id']:r['root'] for r in db.execute('SELECT id,root FROM profiles')}
                    for row in db.execute("SELECT key,payload FROM rules6 WHERE key LIKE 'naming67:%'"):
                        _,profile,kind=row[0].split(':',2);v=json.loads(row[1]);out={}
                        for k,target in {'keep_subtitle':'keep_subtitle','keep_accents':'accents','lower_extension':'lowercase_extension','date_format':'month_format','one':'one','two':'two','many':'many'}.items():
                            if k in v:out[target]=v[k]
                        if v.get('reynolds_prefix') is not None:out['prefixes']={'John Reynolds':v['reynolds_prefix']}
                        if v.get('template') and kind in __import__('tidy7.rules',fromlist=['ACADEMIC']).ACADEMIC:out['templates']={kind:v['template']}
                        if profile=='*' and kind=='All file types':
                            for k,val in out.items():base[k]=val
                        else:over[(ids.get(profile,'*'))+'|'+('*' if kind=='All file types' else kind)]=out
                    self.set('rules',base);self.set('rule_overrides',over)
                # Preserve legacy file locks conservatively as path locks.
                for row in db.execute('SELECT p.root,f.rel,l.name,l.destination FROM locks6 l JOIN files6 f ON l.file=f.id JOIN profiles p ON p.id=f.profile'):
                    self.db.execute('INSERT OR REPLACE INTO locks VALUES(?,?,?)',(str(Path(row[0])/row[1]),row[2],row[3]))
        legacy=self.data/'protected-sources.json'
        if legacy.exists():
            vals=json.loads(legacy.read_text())
            if not isinstance(vals,list) or any(not isinstance(v,str) or not Path(v).is_absolute() for v in vals):raise ValueError('Invalid legacy protections')
            for v in vals:
                if v!=self.cosor:
                    prior=self.db.execute('SELECT record FROM profiles WHERE root=?',(v,)).fetchone()
                    if not prior or json.loads(prior[0]).get('mode')=='editable':self.save_profile(Profile(v,'protected',rename=False,restructure=False,backup=False,learn=False),initial=True)
        m=self.home/'Desktop/Tidy Mac - Mothership'
        if m.is_dir() and not self.db.execute('SELECT 1 FROM profiles WHERE root=?',(str(m),)).fetchone():self.save_profile(Profile(str(m),intake=True,outbound=True),initial=True)
    def owner(self,p):
        matches=[r for r in self.profiles() if inside(p,r.root)];return max(matches,key=lambda x:len(Path(x.root).parts)) if matches else None
    def guard(self,p,operation,allow_unregistered=False):
        p=canonical(p);profiles=self.profiles()
        for r in profiles:
            if r.mode!='editable' and overlap(p,r.root):raise PermissionError('Protected or excluded archive: '+r.root)
            if fold(p)==fold(r.root) or inside(r.root,p):raise PermissionError('Registered root cannot be modified')
        if overlap(p,self.data):raise PermissionError('Software data protected')
        r=self.owner(p)
        if r:
            if r.identity is None or rootstamp(Path(r.root))!=r.identity:raise PermissionError('Registered root changed; review settings')
            if not getattr(r,operation,False):raise PermissionError('Collection permission denied: '+operation)
        elif not allow_unregistered:raise PermissionError('Unregistered location')
        for q in (p,*p.parents):
            if r and q==Path(r.root):break
            if opaque(q):raise PermissionError('Linked project/package requires manual handling')
        return p
    def inventory(self,scope,recursive=True,cancel=lambda:False):
        scope=canonical(scope);owner=self.owner(scope)
        if owner and owner.mode in ('protected','excluded'):raise PermissionError('No analysis permission')
        if any(r.mode in ('protected','excluded') and inside(scope,r.root) for r in self.profiles()):raise PermissionError('No analysis permission')
        todo=[scope];registered=self.profiles()
        while todo and not cancel():
            folder=todo.pop()
            with os.scandir(folder) as entries:
                for e in entries:
                    if cancel():return
                    p=Path(e.path)
                    if e.name.startswith('.') or e.is_symlink() or overlap(p,self.data):continue
                    if any(fold(p)==fold(r.root) and p!=scope for r in registered):continue
                    if e.is_dir(follow_symlinks=False):
                        if recursive and not opaque(p):todo.append(p)
                    elif e.is_file(follow_symlinks=False) and e.stat(follow_symlinks=False).st_nlink==1:yield p
    def evidence(self,p,depth,extract):
        from .evidence import Evidence
        ident=stamp(p);row=self.db.execute('SELECT ident,evidence FROM files WHERE path=?',(str(p),)).fetchone()
        if row and json.loads(row[0])==ident:
            saved=json.loads(row[1]);cached=saved.get('depth','standard')
            if (cached==depth or cached=='thorough') and not saved['evidence'].get('errors'):return Evidence(**saved['evidence']),True
        ev=extract(p)
        if stamp(p)!=ident:raise ValueError('File changed during analysis')
        with self.db:self.db.execute('INSERT OR REPLACE INTO files VALUES(?,?,?,?)',(str(p),json.dumps(ident),json.dumps({'depth':depth,'evidence':asdict(ev)}),time.time()))
        return ev,False
    def destination(self,root,relative):
        p=Path(root)/relative
        for r in sorted(self.db.execute('SELECT old,new FROM aliases'),key=lambda r:len(r[0]),reverse=True):
            if inside(p,r[0]):
                target=Path(r[1]);
                if not target.is_dir() or target.is_symlink():raise ValueError('Renamed destination unavailable; review hierarchy')
                p=target/p.relative_to(r[0]);break
        return p
    def move(self,src,dst,expected,revision,*,intake=False):
        src=Path(src);dst=Path(dst);valid_name(dst.name)
        if self.get('revision')!=revision:raise ValueError('Rules changed; reanalyze')
        self.guard(src,'rename' if src.parent==dst.parent else 'restructure',allow_unregistered=intake)
        source=self.owner(src);target=self.owner(dst)
        if source and source!=target:self.guard(src,'outbound')
        self.guard(dst,'intake' if source!=target else 'restructure' if src.parent!=dst.parent else 'rename')
        lock=self.db.execute('SELECT naming,destination FROM locks WHERE path=?',(str(src),)).fetchone()
        if lock and ((lock[0] and src.name!=dst.name) or (lock[1] and src.parent!=dst.parent)):raise PermissionError('File decision locked')
        if stamp(src)!=expected:raise ValueError('Source changed since analysis')
        if src==dst:return
        if src.suffix.lower()!=dst.suffix.lower():raise ValueError('File format cannot be changed by renaming')
        for component in dst.relative_to(target.root).parts:valid_name(component)
        # Parent path must not contain an equivalent differently named directory.
        parents=[];q=dst.parent
        while not q.exists():parents.append(q);q=q.parent
        for q in reversed(parents):
            self.guard(q,'intake' if source!=target else 'restructure')
            if collision(q):raise FileExistsError('Folder name collision')
            q.mkdir()
        if src.stat().st_dev!=dst.parent.stat().st_dev:raise ValueError('Use verified migration for cross-volume moves')
        if collision(dst,src):raise FileExistsError('Destination collision')
        case_only=fold(src)==fold(dst)
        with self.db:jid=self.db.execute('INSERT INTO history(src,dst,identity,state,action,created) VALUES(?,?,?,?,?,?)',(str(src),str(dst),json.dumps(expected),'planned','move',time.time())).lastrowid
        self.guard(src,'rename' if src.parent==dst.parent else 'restructure',allow_unregistered=intake);self.guard(dst,'intake' if source!=target else 'restructure' if src.parent!=dst.parent else 'rename')
        if stamp(src)!=expected:raise ValueError('Source changed')
        if case_only:
            temp=src.with_name('.tidy7-rename-'+uuid.uuid4().hex+src.suffix)
            with self.db:self.db.execute('UPDATE history SET state=? WHERE id=?',('staging:'+str(temp),jid))
            exclusive(src,temp)
            try:exclusive(temp,dst)
            except BaseException:
                if not src.exists():exclusive(temp,src)
                raise
        else:exclusive(src,dst)
        syncdir(src.parent);syncdir(dst.parent)
        with self.db:
            self.db.execute('UPDATE history SET state=?,identity=? WHERE id=?',('done',json.dumps(stamp(dst)),jid));self.db.execute('UPDATE OR REPLACE files SET path=?,ident=? WHERE path=?',(str(dst),json.dumps(stamp(dst)),str(src)))
    def undo(self,j):
        r=self.db.execute('SELECT * FROM history WHERE id=?',(j,)).fetchone()
        if not r or r['state']!='done' or r['action']!='move':raise ValueError('Operation cannot be undone automatically')
        src,dst=Path(r['dst']),Path(r['src']);self.guard(src,'restructure' if src.parent!=dst.parent else 'rename');self.guard(dst,'restructure' if src.parent!=dst.parent else 'rename',allow_unregistered=True)
        if stamp(src)!=json.loads(r['identity']) or collision(dst) or not dst.parent.is_dir():raise ValueError('Undo no longer safe')
        exclusive(src,dst);syncdir(src.parent);syncdir(dst.parent)
        with self.db:self.db.execute('UPDATE history SET state=? WHERE id=?',('undone',j));self.db.execute('UPDATE OR REPLACE files SET path=?,ident=? WHERE path=?',(str(dst),json.dumps(stamp(dst)),str(src)))
    def rename_folder(self,src,name):
        src=Path(src);dst=src.with_name(valid_name(name));self.guard(src,'restructure');self.guard(dst,'restructure')
        if not src.is_dir() or opaque(src) or collision(dst) or fold(src)==fold(dst):raise ValueError('Folder rename not safe')
        if any(overlap(src,r.root) and not inside(src,r.root) for r in self.profiles()):raise PermissionError('Contains registered root')
        exclusive(src,dst);syncdir(src.parent)
        with self.db:
            for row in list(self.db.execute('SELECT old,new FROM aliases')):
                if inside(row[1],src):self.db.execute('UPDATE aliases SET new=? WHERE old=?',(str(dst/Path(row[1]).relative_to(src)),row[0]))
            self.db.execute('INSERT OR REPLACE INTO aliases VALUES(?,?)',(str(src),str(dst)))
            for table in ('files','locks','decisions'):
                for row in list(self.db.execute('SELECT path FROM '+table)):
                    if inside(row[0],src):self.db.execute('UPDATE '+table+' SET path=? WHERE path=?',(str(dst/Path(row[0]).relative_to(src)),row[0]))
            self.bump()
        return dst
