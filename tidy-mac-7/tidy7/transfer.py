"""Conservative verified copying. No permanent deletion of originals."""
import os,sys,json,shutil,tempfile,subprocess,plistlib,time
from pathlib import Path
from .catalog import canonical,inside,stamp,rootstamp,exclusive,collision,digest,syncdir,valid_name

def volume(path):
    p=canonical(path)
    if sys.platform=='darwin':
        if len(p.parts)<3 or p.parts[1]!='Volumes':raise ValueError('Choose an external mounted volume')
        mount=Path(*p.parts[:3]);d=plistlib.loads(subprocess.check_output(['/usr/sbin/diskutil','info','-plist',str(mount)],timeout=15))
        if not mount.is_mount() or d.get('Internal') is not False or not d.get('VolumeUUID'):raise ValueError('Cannot verify external drive identity')
        return [str(mount),d['VolumeUUID']]
    return [str(p),rootstamp(p)]

def metadata_equal(src,dst):
    if hasattr(os,'listxattr'):
        for n in os.listxattr(src):
            if os.getxattr(src,n)!=os.getxattr(dst,n):raise ValueError('Extended attribute mismatch')
    if sys.platform=='darwin':
        for n in subprocess.check_output(['/usr/bin/xattr',str(src)],timeout=20).decode().splitlines():
            if subprocess.check_output(['/usr/bin/xattr','-px',n,str(src)],timeout=20)!=subprocess.check_output(['/usr/bin/xattr','-px',n,str(dst)],timeout=20):raise ValueError('Extended attribute mismatch')

def copy_verified(c,src,target_root,rel,cancel=lambda:False):
    src=c.guard(src,'backup');root=canonical(target_root);v=volume(root);ident=stamp(src);rel=Path(rel)
    if rel.is_absolute() or '..' in rel.parts:raise ValueError('Unsafe relative path')
    dst=root/rel
    for part in rel.parts:valid_name(part)
    c.guard(dst,'intake');sha=digest(src)
    parents=[];p=dst.parent
    while not p.exists():parents.append(p);p=p.parent
    for p in reversed(parents):
        c.guard(p,'intake');
        if collision(p):raise FileExistsError('Folder collision')
        p.mkdir()
    if sys.platform=='darwin' and src.stat().st_dev==root.stat().st_dev:raise ValueError('Destination must be on a different external volume')
    if dst.exists():
        if dst.is_symlink() or digest(dst)!=sha:raise FileExistsError('Destination differs')
        metadata_equal(src,dst)
    else:
        if collision(dst):raise FileExistsError('Destination collision')
        if shutil.disk_usage(dst.parent).free<src.stat().st_size+16*1024*1024:raise OSError('Insufficient space')
        fd,tmp=tempfile.mkstemp(prefix='.tidy7-copy-',dir=dst.parent);os.close(fd);tmp=Path(tmp);initial=rootstamp(tmp)
        try:
            if sys.platform=='darwin':subprocess.run(['/usr/bin/ditto','--rsrc','--extattr',str(src),str(tmp)],check=True,timeout=1800)
            else:
                with src.open('rb') as a,tmp.open('wb') as b:
                    while (chunk:=a.read(1024*1024)):
                        if cancel():raise InterruptedError('Cancelled; original retained')
                        b.write(chunk)
                    b.flush();os.fsync(b.fileno())
                shutil.copystat(src,tmp)
            if cancel() or stamp(src)!=ident or volume(root)!=v or digest(tmp)!=sha:raise ValueError('Copy changed or cancelled; original retained')
            metadata_equal(src,tmp);c.guard(dst,'intake');exclusive(tmp,dst);syncdir(dst.parent)
        finally:
            if tmp.exists() and volume(root)==v and rootstamp(tmp)==initial:tmp.unlink()
    if volume(root)!=v or stamp(src)!=ident or digest(dst)!=sha:raise ValueError('Verification failed')
    c.guard(src,'backup');c.guard(dst,'intake')
    with c.db:
        c.db.execute('INSERT INTO copies(src,dst,sha,source_identity,target_identity,state) VALUES(?,?,?,?,?,?)',(str(src),str(dst),sha,json.dumps(ident),json.dumps({'volume':v,'root':str(root),'stamp':stamp(dst)}),'verified copy'))
    return dst

def verify_copy(c,j):
    r=c.db.execute('SELECT * FROM copies WHERE id=?',(j,)).fetchone()
    if not r:raise ValueError('Copy not recorded')
    src,dst=Path(r['src']),Path(r['dst']);t=json.loads(r['target_identity']);c.guard(src,'outbound');c.guard(dst,'backup')
    if volume(t['root'])!=t['volume'] or stamp(src)!=json.loads(r['source_identity']) or stamp(dst)!=t['stamp'] or digest(src)!=r['sha'] or digest(dst)!=r['sha']:raise ValueError('Source or copy has changed; no removal')
    metadata_equal(src,dst);return src,dst

def trash_original(c,j):
    if sys.platform!='darwin':raise RuntimeError('Finder Trash only supported on macOS')
    src,dst=verify_copy(c,j)
    # Finder Trash may fail; never substitute permanent removal.
    script='on run argv\n tell application "Finder" to delete (POSIX file (item 1 of argv) as alias)\nend run'
    subprocess.run(['/usr/bin/osascript','-e',script,str(src)],check=True,timeout=30)
    if src.exists():raise RuntimeError('Original still exists')
    with c.db:c.db.execute('UPDATE copies SET state=? WHERE id=?',('original trashed',j))

def retrieve(c,j,target):
    r=c.db.execute('SELECT * FROM copies WHERE id=?',(j,)).fetchone()
    if not r:raise ValueError('Archived copy not recorded')
    src=Path(r['dst']);t=json.loads(r['target_identity']);target=canonical(target)
    if volume(t['root'])!=t['volume'] or stamp(src)!=t['stamp'] or digest(src)!=r['sha']:raise ValueError('Archived copy changed or drive unavailable')
    c.guard(src,'backup');c.guard(target,'intake')
    if target.exists() or collision(target) or not target.parent.is_dir():raise ValueError('Choose an unused filename in an existing permitted folder')
    fd,tmp=tempfile.mkstemp(prefix='.tidy7-retrieve-',dir=target.parent);os.close(fd);tmp=Path(tmp);initial=rootstamp(tmp)
    try:
        if sys.platform=='darwin':subprocess.run(['/usr/bin/ditto','--rsrc','--extattr',str(src),str(tmp)],check=True,timeout=1800)
        else:shutil.copy2(src,tmp)
        if digest(tmp)!=r['sha'] or digest(src)!=r['sha'] or volume(t['root'])!=t['volume']:raise ValueError('Retrieval verification failed')
        metadata_equal(src,tmp);c.guard(target,'intake');exclusive(tmp,target);syncdir(target.parent)
    finally:
        if tmp.exists() and rootstamp(tmp)==initial:tmp.unlink()
    return target
