"""Stable offline update launcher. Complete code snapshots, no overlay accumulation."""
from pathlib import Path
import hashlib,json,os,re,sys,zipfile,tempfile,shutil,sqlite3,subprocess,fcntl,time,uuid,stat
VERSION='7.0';LIMIT=8*1024*1024

def sha(b):return hashlib.sha256(b).hexdigest()
def atomic(p,v):
    fd,t=tempfile.mkstemp(prefix='.state-',dir=p.parent)
    try:
        with os.fdopen(fd,'w') as f:json.dump(v,f);f.flush();os.fsync(f.fileno())
        os.replace(t,p)
    finally:
        if os.path.exists(t):os.unlink(t)
def safe(n):return bool(re.fullmatch(r'tidy7/[a-zA-Z_][a-zA-Z_0-9]*\.py',n)) or n=='VERSION.txt'
def tree(p):
    if not p.is_dir() or p.is_symlink():raise ValueError('Software directory invalid')
    result={}
    for x in sorted(p.rglob('*')):
        if x.is_symlink():raise ValueError('Unsafe release')
        if x.is_file() and safe(str(x.relative_to(p))):result[str(x.relative_to(p))]=sha(x.read_bytes())
    if 'tidy7/ui.py' not in result or 'VERSION.txt' not in result:raise ValueError('Release incomplete')
    return result
class Updater:
    def __init__(self,data,base):
        self.data=Path(data);self.base=Path(base);self.root=self.data/'software7';self.root.mkdir(exist_ok=True);self.versions=self.root/'versions';self.versions.mkdir(exist_ok=True);self.statefile=self.root/'state.json'
        if self.root.is_symlink() or self.versions.is_symlink():raise ValueError('Unsafe software directory')
        if not self.statefile.exists():atomic(self.statefile,{'active':'base','previous':None,'pending':None,'trial':False,'history':[]})
    def path(self,i):
        if i=='base':return self.base
        if not isinstance(i,str) or not re.fullmatch(r'[a-f0-9]{32}',i):raise ValueError('Invalid release id')
        p=self.versions/i
        m=json.loads((p/'manifest.json').read_text())
        if tree(p)!=m['files']:raise ValueError('Release integrity failed')
        return p
    def state(self):
        if self.statefile.is_symlink():raise ValueError('Unsafe update state')
        s=json.loads(self.statefile.read_text());self.path(s['active']);return s
    def version(self):return (self.path(self.state()['active'])/'VERSION.txt').read_text().strip()
    def save(self,s,event):
        s['history'].append({'time':time.strftime('%Y-%m-%d %H:%M:%S'),'event':event});atomic(self.statefile,s)
    def install(self,package):
        s=self.state()
        if s['pending'] or s['trial']:raise ValueError('Finish existing update first')
        with zipfile.ZipFile(package) as z:
            infos=z.infolist();names=[i.filename for i in infos]
            if len(infos)>100 or len(set(names))!=len(names) or sum(i.file_size for i in infos)>LIMIT:raise ValueError('Invalid package size or duplicate entries')
            if any(i.is_dir() or i.flag_bits&1 or stat.S_IFMT(i.external_attr>>16) not in (0,stat.S_IFREG) for i in infos):raise ValueError('Unsafe package entries')
            m=json.loads(z.read('manifest.json'));files=m['files'];ver=m['version'];current=self.version()
            if m.get('protocol')!=1 or m.get('catalog')!=1 or m.get('base_version')!=current or not re.fullmatch(r'7\.\d+(?:\.\d+)?',ver) or tuple(map(int,ver.split('.')))<=tuple(map(int,current.split('.'))):raise ValueError('Incompatible update')
            if set(names)!=set(files)|{'manifest.json'} or not all(safe(n) for n in files) or not {'VERSION.txt','tidy7/ui.py','tidy7/__init__.py'}<=set(files):raise ValueError('Unexpected package files')
            payload={n:z.read(n) for n in files}
            for n,b in payload.items():
                if sha(b)!=files[n]:raise ValueError('Checksum mismatch')
                if n.endswith('.py'):compile(b,n,'exec')
            if payload['VERSION.txt'].decode().strip()!=ver:raise ValueError('Version mismatch')
        if shutil.disk_usage(self.root).free<100*1024*1024:raise OSError('Insufficient space')
        # Database backup never modifies archive files. Same schema only.
        db=self.data/'archive7.sqlite3'
        if db.exists():
            with sqlite3.connect(db) as a,sqlite3.connect(self.root/'catalog-before-update.sqlite3') as b:a.backup(b)
        ident=uuid.uuid4().hex;d=self.versions/ident;d.mkdir()
        for n,b in payload.items():p=d/n;p.parent.mkdir(exist_ok=True);p.write_bytes(b)
        atomic(d/'manifest.json',m);self.path(ident);s['pending']=ident;self.save(s,'Staged '+ver)
    def rollback(self):
        s=self.state()
        if s['trial'] or s['pending'] or not s['previous']:raise ValueError('No compatible previous release available')
        self.path(s['previous']);s['pending']=s['previous'];self.save(s,'Rollback requested')
    def activate(self):
        s=self.state()
        if s['trial']:
            s['active'],s['previous']=s['previous'],None;s['trial']=False;self.save(s,'Interrupted trial rolled back')
        if s['pending']:
            self.path(s['pending']);s['previous'],s['active']=s['active'],s['pending'];s['pending']=None;s['trial']=True;self.save(s,'Trial started')
    def confirm(self):
        s=self.state()
        if s['trial']:
            s['trial']=False;self.save(s,'Startup confirmed')
            # Only remove managed snapshot IDs that are no longer active or rollback targets.
            for d in self.versions.iterdir():
                if re.fullmatch(r'[a-f0-9]{32}',d.name) and d.name not in (s['active'],s['previous']) and d.is_dir() and not d.is_symlink():shutil.rmtree(d)
    def run(self):
        with (self.root/'launcher.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.activate()
            while True:
                s=self.state();p=self.path(s['active']);marker=self.root/('ready-'+uuid.uuid4().hex)
                env=dict(os.environ,TIDY7_DATA=str(self.data),TIDY7_BASE=str(self.base),TIDY7_READY=str(marker),PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=str(p)+os.pathsep+str(Path(__file__).parent))
                child=subprocess.Popen([sys.executable,'-m','tidy7.ui'],cwd=p,env=env)
                ok=False
                while child.poll() is None:
                    if marker.exists() and not ok:self.confirm();ok=True
                    time.sleep(.2)
                if marker.exists() and not ok:self.confirm();ok=True
                marker.unlink(missing_ok=True)
                if not ok and self.state()['trial']:self.activate();continue
                if child.returncode==0 and self.state()['pending']:self.activate();continue
                return child.returncode
if __name__=='__main__':sys.exit(Updater(os.environ['TIDY_MAC_DATA'],Path(__file__).resolve().parent).run())
