"""Single UI with read-only analysis and explicit reviewed operations."""
import tkinter as tk
from tkinter import ttk,filedialog,messagebox,simpledialog
import os,sys,threading,queue,time,csv,json,shutil,subprocess
from pathlib import Path
from dataclasses import asdict
from .catalog import Catalog,Profile,canonical,stamp,digest
from .rules import Rules,ACADEMIC,DEFAULT_TEMPLATES
from .analysis import analyze,learn
from .transfer import copy_verified,trash_original,verify_copy,retrieve

class App:
    def __init__(self,root,data):
        self.root=root;self.data=Path(data);self.c=Catalog(self.data);self.q=queue.Queue();self.stop=threading.Event();self.busy=False;self.results=[];self.started=0;self.current='';self.current_start=0
        root.title('Tidy Mac '+(Path(__file__).resolve().parents[1]/'VERSION.txt').read_text().strip()+' — Archive Intelligence');root.geometry('1120x740');root.minsize(850,570)
        root.protocol('WM_DELETE_WINDOW',self.close)
        top=ttk.Frame(root,padding=8);top.pack(fill='x');self.enabled=tk.BooleanVar(value=False)
        ttk.Checkbutton(top,text='Enable approved file changes',variable=self.enabled).pack(side='left');ttk.Button(top,text='Software Updates',command=self.updates).pack(side='right');ttk.Button(top,text='Cancel operation',command=self.stop.set).pack(side='right');ttk.Button(top,text='Analyzers',command=self.diagnostics).pack(side='right')
        bar=ttk.LabelFrame(root,text='Operation progress',padding=8);bar.pack(fill='x',padx=8,pady=(0,6));self.stage=tk.StringVar(value='Ready');self.file=tk.StringVar(value='No operation running');self.elapsed=tk.StringVar(value='');ttk.Label(bar,textvariable=self.stage).pack(anchor='w');self.pb=ttk.Progressbar(bar,mode='determinate',maximum=100);self.pb.pack(fill='x',pady=3);ttk.Label(bar,textvariable=self.file,wraplength=900).pack(anchor='w');ttk.Label(bar,textvariable=self.elapsed).pack(anchor='e')
        self.nb=ttk.Notebook(root);self.nb.pack(fill='both',expand=True,padx=8,pady=6)
        self.work={};self.trees={};self.paths={}
        for name in ('Organize Files','Refine Collections'):
            tab=ttk.Frame(self.nb,padding=8);self.nb.add(tab,text=name);self.work[name]=tab;self.build_review(tab,name)
        self.mig=ttk.Frame(self.nb,padding=8);self.nb.add(self.mig,text='Migrate & Archive');self.build_migrate()
        self.col=ttk.Frame(self.nb,padding=8);self.nb.add(self.col,text='Collections & Rules');self.build_collections()
        self.searchtab=ttk.Frame(self.nb,padding=8);self.nb.add(self.searchtab,text='Search & Knowledge');self.build_search()
        self.hist=ttk.Frame(self.nb,padding=8);self.nb.add(self.hist,text='History & Recovery');self.build_history()
        self.root.after(100,self.poll)
    def close(self):
        if self.busy:
            self.stop.set();self.stage.set('Cancellation requested; current bounded task may need to finish');return
        self.c.close();self.root.destroy()
    def error(self,e):messagebox.showerror('Tidy Mac',str(e),parent=self.root)
    def writable(self):
        if self.busy or not self.enabled.get():raise PermissionError('Enable approved file changes and finish analysis first')
    def run(self,fn,on_done=None):
        if self.busy:return self.error('An operation is already running')
        self.busy=True;self.stop.clear();self.started=time.monotonic();self.current_start=self.started;self.stage.set('Starting');self.current='';self.pb['value']=0;self.on_done=on_done
        def work():
            c=None
            try:
                c=Catalog(self.data);result=fn(c,lambda *x:self.q.put(('progress',x)),self.stop.is_set);self.q.put(('done',result))
            except BaseException as e:self.q.put(('error',str(e)))
            finally:
                if c:c.close()
        threading.Thread(target=work,daemon=True).start()
    def poll(self):
        try:
            while True:
                tag,value=self.q.get_nowait()
                if tag=='progress':
                    stage,i,n,p=value
                    if p!=self.current:self.current=p;self.current_start=time.monotonic()
                    self.file.set(p);self.stage.set(f'{stage} — {i} of {n} · {100*i/n:.0f}%' if n else f'{stage} — {i} discovered');
                    if n:
                        self.pb.stop();self.pb.configure(mode='determinate');self.pb['value']=100*i/n
                    elif str(self.pb['mode'])!='indeterminate':self.pb.configure(mode='indeterminate');self.pb.start(15)
                elif tag=='proposal':
                    name,q=value;self.add_row(name,q)
                elif tag in ('done','error'):
                    self.pb.stop();self.pb.configure(mode='determinate');self.busy=False;self.stage.set('Cancelled — completed results retained' if self.stop.is_set() else 'Complete' if tag=='done' else 'Operation failed');self.file.set(str(value) if isinstance(value,(str,dict)) else '');
                    if tag=='error':self.error(value)
                    elif self.on_done:self.on_done(value)
        except queue.Empty:pass
        if self.busy:self.elapsed.set(f'Elapsed {int(time.monotonic()-self.started)} s · Current file {int(time.monotonic()-self.current_start)} s')
        self.root.after(100,self.poll)
    def choose(self,v):
        p=filedialog.askdirectory(parent=self.root,initialdir=v.get() or str(Path.home()/'Desktop'))
        if p:v.set(p)
    def tree(self,parent,cols,heights=15):
        f=ttk.Frame(parent);f.pack(fill='both',expand=True);t=ttk.Treeview(f,columns=cols,show='headings',height=heights,selectmode='extended');s=ttk.Scrollbar(f,command=t.yview);t.configure(yscrollcommand=s.set);s.pack(side='right',fill='y');t.pack(fill='both',expand=True)
        for col in cols:t.heading(col,text=col);t.column(col,width=150,stretch=True)
        return t
    def pathrow(self,parent,label,v):
        r=ttk.Frame(parent);r.pack(fill='x',pady=2);ttk.Label(r,text=label,width=16).pack(side='left');ttk.Entry(r,textvariable=v).pack(side='left',fill='x',expand=True);ttk.Button(r,text='Choose…',command=lambda:self.choose(v)).pack(side='right')
    def build_review(self,tab,name):
        m=str(Path.home()/'Desktop/Tidy Mac - Mothership');scope=tk.StringVar(value=m if name.startswith('Refine') else str(Path.home()/'Downloads'));target=tk.StringVar(value=m);depth=tk.StringVar(value='standard');rec=tk.BooleanVar(value=True)
        self.pathrow(tab,'Folder to analyze',scope)
        if name.startswith('Organize'):self.pathrow(tab,'Destination',target)
        r=ttk.Frame(tab);r.pack(fill='x',pady=5);ttk.Checkbutton(r,text='Analyze individual files in subfolders',variable=rec).pack(side='left');ttk.Combobox(r,textvariable=depth,values=['quick','standard','thorough'],width=12,state='readonly').pack(side='left',padx=8)
        self.paths[name]=(scope,target,depth,rec);ttk.Button(r,text='Analyze / Resume',command=lambda:self.start_analysis(name)).pack(side='left');ttk.Button(r,text='Export report',command=lambda:self.export(name)).pack(side='right')
        b=ttk.Frame(tab);b.pack(fill='x',pady=3)
        for label,fn in [('Review / Edit',lambda:self.edit(name)),('Approve selected',lambda:self.apply(name)),('Open original',lambda:self.open_original(name)),('Lock decisions',lambda:self.lock(name)),('Exact duplicates',lambda:self.duplicates(name))]:ttk.Button(b,text=label,command=fn).pack(side='left',padx=2)
        t=self.tree(tab,('Original','Proposed','Destination','Status','Type'));self.trees[name]=t;t.column('Original',width=240);t.column('Proposed',width=260);t.bind('<Double-1>',lambda e:self.edit(name));self.results_by=getattr(self,'results_by',{});self.results_by[name]={}
    def start_analysis(self,name):
        if self.busy:return
        sc,ta,de,re=self.paths[name];scope=Path(sc.get());ref=name.startswith('Refine');owner=self.c.owner(scope);target=Path(owner.root) if ref and owner else Path(ta.get());dep=de.get();recursive=re.get();self.results_by[name].clear();self.trees[name].delete(*self.trees[name].get_children())
        def fn(c,progress,cancel):
            n=0
            for q in analyze(c,scope,target,dep,recursive,ref,progress,cancel):self.q.put(('proposal',(name,q)));n+=1
            return f'{n} proposals; no originals changed'
        self.run(fn)
    def add_row(self,name,q):
        t=self.trees[name];i=t.insert('','end',values=(Path(q.source).name,q.name,q.folder,q.status,q.kind));self.results_by[name][i]=q
    def selected(self,name):return [(i,self.results_by[name][i]) for i in self.trees[name].selection() if i in self.results_by[name]]
    def edit(self,name):
        s=self.selected(name)
        if len(s)!=1:return self.error('Select one file')
        i,q=s[0];w=tk.Toplevel(self.root);w.title('Review evidence and alternatives');w.geometry('780x500');n=tk.StringVar(value=q.name);f=tk.StringVar(value=q.folder)
        ttk.Label(w,text=q.source,wraplength=740).pack(anchor='w',padx=8,pady=4);self.pathrow(w,'Destination',f);ttk.Entry(w,textvariable=n).pack(fill='x',padx=8,pady=6);txt=tk.Text(w,height=12,wrap='word');txt.pack(fill='both',expand=True,padx=8);txt.insert('1.0','\n'.join(q.notes));txt.configure(state='disabled')
        for alt in q.options[:5]:ttk.Button(w,text=alt['reason']+': '+alt['name'],command=lambda a=alt:(n.set(a['name']),f.set(a['folder']))).pack(anchor='w',padx=8)
        def save():q.name=n.get();q.folder=f.get();q.status='User reviewed';self.trees[name].item(i,values=(Path(q.source).name,q.name,q.folder,q.status,q.kind));w.destroy()
        ttk.Button(w,text='Save reviewed suggestion',command=save).pack(pady=8)
    def apply(self,name):
        try:
            self.writable();s=self.selected(name)
            if not s:return
            if any(q.status in ('Conflict','Analysis Failed','Identification Incomplete') for _,q in s):raise ValueError('Resolve conflicts and incomplete identifications through Review / Edit first')
            changes=[(i,q) for i,q in s if Path(q.source)!=Path(q.destination)]
            if not changes:return
            if not messagebox.askyesno('Approve selected',f'Apply {len(changes)} reviewed rename/move proposals? Originals will be moved; no overwrites.'):return
            errors=[]
            for i,q in changes:
                try:self.c.move(q.source,q.destination,q.identity,q.revision,intake=name.startswith('Organize'));self.trees[name].item(i,values=(Path(q.source).name,q.name,q.folder,'Applied',q.kind))
                except Exception as e:errors.append(Path(q.source).name+': '+str(e))
            if errors:self.error('\n'.join(errors[:12]))
            self.refresh_history()
        except Exception as e:self.error(e)
    def open_original(self,name):
        s=self.selected(name)
        if s and sys.platform=='darwin':subprocess.Popen(['/usr/bin/open',s[0][1].source])
    def lock(self,name):
        if self.busy:return
        s=self.selected(name)
        if not s:return
        naming=messagebox.askyesno('Lock filename','Lock selected filenames against refinement?');dest=messagebox.askyesno('Lock destination','Lock selected destinations?')
        with self.c.db:
            for _,q in s:self.c.db.execute('INSERT OR REPLACE INTO locks VALUES(?,?,?)',(q.source,int(naming),int(dest)))
            self.c.bump()
    def duplicates(self,name):
        paths=[Path(q.source) for q in self.results_by[name].values() if Path(q.source).is_file()]
        def fn(c,progress,cancel):
            sizes={};matches=[]
            for p in paths:sizes.setdefault(p.stat().st_size,[]).append(p)
            for group in sizes.values():
                if len(group)<2:continue
                hashes={}
                for p in group:
                    if cancel():return matches
                    h=digest(p);hashes.setdefault(h,[]).append(str(p))
                matches.extend(g for g in hashes.values() if len(g)>1)
            return matches
        self.run(fn,lambda groups:messagebox.showinfo('Exact duplicate groups','\n\n'.join('\n'.join(g) for g in groups)[:10000] or 'No exact duplicates in analyzed set. Nothing deleted.'))
    def export(self,name):
        file=filedialog.asksaveasfilename(defaultextension='.csv',filetypes=[('CSV','*.csv')]);
        if not file:return
        with open(file,'w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(['Original','Proposed','Folder','Status','Kind','Notes']);
            for q in self.results_by[name].values():w.writerow([q.source,q.name,q.folder,q.status,q.kind,'; '.join(q.notes)])
    def build_collections(self):
        b=ttk.Frame(self.col);b.pack(fill='x');
        for label,fn in [('Register folder',self.register),('Edit permissions',self.edit_profile),('Edit naming rules',self.rule_editor),('Rename subfolder',self.rename_folder),('Learn read-only',self.learn_archive),('Audit / storage',self.audit)]:ttk.Button(b,text=label,command=fn).pack(side='left',padx=2)
        self.ct=self.tree(self.col,('Folder','Access','Pinned','Lifecycle','Intervention'));self.ct.column('Folder',width=430);self.refresh_collections()
    def refresh_collections(self):
        self.ct.delete(*self.ct.get_children());self.profile_rows={}
        for p in self.c.profiles():
            i=self.ct.insert('','end',values=(p.root,p.mode,p.pinned,p.lifecycle,p.intervention));self.profile_rows[i]=p
    def profile_selected(self):
        s=self.ct.selection()
        if not s:raise ValueError('Select a collection')
        return self.profile_rows[s[0]]
    def register(self):
        if self.busy:return
        p=filedialog.askdirectory();
        if p:self.profile_dialog(Profile(p))
    def edit_profile(self):
        try:self.profile_dialog(self.profile_selected())
        except Exception as e:self.error(e)
    def profile_dialog(self,p):
        w=tk.Toplevel(self.root);w.title('Collection permissions');ttk.Label(w,text=p.root,wraplength=650).pack(padx=8,pady=6);mode=tk.StringVar(value=p.mode);ttk.Combobox(w,textvariable=mode,values=['editable','learn','protected','excluded'],state='readonly').pack();bits={}
        for k,label in [('pinned','Pin to location'),('rename','Allow filename refinement'),('restructure','Allow internal restructuring'),('intake','Accept incoming files'),('outbound','Allow files to leave'),('backup','Allow verified copies'),('learn','Learn read-only')]:bits[k]=tk.BooleanVar(value=getattr(p,k));ttk.Checkbutton(w,text=label,variable=bits[k]).pack(anchor='w',padx=12)
        lifecycle=tk.StringVar(value=p.lifecycle);inter=tk.StringVar(value=p.intervention);ttk.Combobox(w,textvariable=lifecycle,values=['Active','Ongoing','Completed','Dormant','Historical','Temporary','Reference'],state='readonly').pack();ttk.Combobox(w,textvariable=inter,values=['Conservative','Standard','Comprehensive'],state='readonly').pack()
        def save():
            try:
                d=asdict(p);d.update({k:v.get() for k,v in bits.items()},mode=mode.get(),lifecycle=lifecycle.get(),intervention=inter.get());self.c.save_profile(Profile(**d));self.refresh_collections();w.destroy()
            except Exception as e:self.error(e)
        ttk.Button(w,text='Save permissions',command=save).pack(pady=10)
    def rename_folder(self):
        try:
            self.writable();p=filedialog.askdirectory(initialdir=self.profile_selected().root)
            if not p:return
            name=simpledialog.askstring('Rename folder','New folder name:',initialvalue=Path(p).name)
            if name and messagebox.askyesno('Confirm','Rename folder and retain routing identity?'):self.c.rename_folder(Path(p),name)
        except Exception as e:self.error(e)
    def rule_editor(self):
        if self.busy:return
        w=tk.Toplevel(self.root);w.title('Mandatory Naming Rules');w.geometry('810x680');rootvar=tk.StringVar(value='All collections');cat=tk.StringVar(value='All file types');fields={};bits={};templates={}
        ttk.Label(w,text='Scope').pack(anchor='w',padx=8);ttk.Combobox(w,textvariable=rootvar,values=['All collections']+[p.root for p in self.c.profiles() if p.mode=='editable'],state='readonly').pack(fill='x',padx=8);ttk.Combobox(w,textvariable=cat,values=['All file types']+list(ACADEMIC),state='readonly').pack(fill='x',padx=8)
        for k,label in [('accents','Retain accents'),('lowercase_extension','Lowercase extensions'),('keep_subtitle','Retain subtitles')]:bits[k]=tk.BooleanVar();ttk.Checkbutton(w,text=label,variable=bits[k]).pack(anchor='w',padx=8)
        for k,label in [('one','One author'),('two','Two authors'),('many','Three or more authors'),('month_format','Date format'),('template','Filename template (academic category)'),('prefixes','Collection prefixes (JSON)'),('known_terms','Identifying terms (comma separated)')]:
            ttk.Label(w,text=label).pack(anchor='w',padx=8);fields[k]=tk.StringVar();ttk.Entry(w,textvariable=fields[k]).pack(fill='x',padx=8)
        preview=tk.StringVar();ttk.Label(w,textvariable=preview,wraplength=770).pack(anchor='w',padx=8,pady=8)
        def scope():return (None if rootvar.get()=='All collections' else rootvar.get(),None if cat.get()=='All file types' else cat.get())
        def load(*args):
            r=self.c.rules(*scope());
            for k,v in bits.items():v.set(getattr(r,k))
            for k in ('one','two','many','month_format'):fields[k].set(getattr(r,k))
            fields['template'].set(r.templates.get(cat.get(),DEFAULT_TEMPLATES.get(cat.get(),'{authors} - {title}{qualifiers}{year}')) if cat.get() in ACADEMIC else '')
            fields['prefixes'].set(json.dumps(r.prefixes,ensure_ascii=False));fields['known_terms'].set(', '.join(r.known_terms));preview.set('Edit rules, then Preview or Save. No originals change.')
        def get():
            r=self.c.rules(*scope());
            for k,v in bits.items():setattr(r,k,v.get())
            for k in ('one','two','many','month_format'):setattr(r,k,fields[k].get())
            if cat.get() in ACADEMIC:r.templates[cat.get()]=fields['template'].get()
            r.prefixes=json.loads(fields['prefixes'].get());r.known_terms=[x.strip() for x in fields['known_terms'].get().split(',') if x.strip()];return r.validate()
        def show():
            try:
                from .decision import academic_name
                r=get();k=cat.get() if cat.get() in ACADEMIC else 'journal article';preview.set(academic_name(k,{'authors':['Gilles Deleuze','Félix Guattari'],'title':'Example Title: Subtitle','book':'Example Book','chapter':'3','year':'1987'},'',r)+'.pdf')
            except Exception as e:preview.set(str(e))
        def save():
            try:self.c.save_rules(get(),*scope());w.destroy()
            except Exception as e:self.error(e)
        rootvar.trace_add('write',load);cat.trace_add('write',load);load();ttk.Button(w,text='Preview',command=show).pack(side='left',padx=8);ttk.Button(w,text='Save rules',command=save).pack(side='right',padx=8)
    def learn_archive(self):
        try:p=self.profile_selected()
        except Exception as e:return self.error(e)
        self.run(lambda c,pr,ca:learn(c,p.root,'standard',pr,ca))
    def audit(self):
        try:p=self.profile_selected()
        except Exception as e:return self.error(e)
        def fn(c,pr,ca):
            count=size=0
            for path in c.inventory(p.root,True,ca):
                count+=1;size+=path.stat().st_size
                if count%100==0:pr('Inventory',count,0,str(path))
            return {'files':count,'GiB':round(size/1024**3,3),'cached evidence':c.db.execute('SELECT COUNT(*) FROM files').fetchone()[0]}
        self.run(fn,lambda x:messagebox.showinfo('Storage audit',str(x)))
    def build_migrate(self):
        self.ms=tk.StringVar(value=str(Path.home()/'Desktop/Tidy Mac - Mothership'));self.mt=tk.StringVar();self.pathrow(self.mig,'Source folder',self.ms);self.pathrow(self.mig,'External collection',self.mt);r=ttk.Frame(self.mig);r.pack(fill='x');ttk.Button(r,text='Copy & verify selected folder',command=self.migrate).pack(side='left');ttk.Button(r,text='Verify recorded copy',command=self.verify).pack(side='left');ttk.Button(r,text='Trash verified original',command=self.remove).pack(side='left');ttk.Button(r,text='Retrieve copy',command=self.retrieve).pack(side='left');self.mtview=self.tree(self.mig,('Source','External copy','State'));self.refresh_copies()
    def refresh_copies(self):
        self.mtview.delete(*self.mtview.get_children());
        for r in self.c.db.execute('SELECT * FROM copies ORDER BY id'):self.mtview.insert('','end',iid=str(r['id']),values=(r['src'],r['dst'],r['state']))
    def migrate(self):
        try:self.writable();sc=Path(self.ms.get());ta=Path(self.mt.get());
        except Exception as e:return self.error(e)
        if not messagebox.askyesno('Copy & verify','Copy ordinary files in this folder to the selected external registered collection? Originals stay on Mac.'):return
        def fn(c,pr,ca):
            items=list(c.inventory(sc,True,ca));errors=[];n=0
            for i,p in enumerate(items):
                if ca():break
                pr('Copy & verify',i,len(items),str(p))
                try:copy_verified(c,p,ta,p.relative_to(sc),ca);n+=1
                except Exception as e:errors.append(str(p)+': '+str(e))
            return {'verified':n,'errors':errors[:10]}
        self.run(fn,lambda x:(self.refresh_copies(),messagebox.showinfo('Migration',str(x))))
    def verify(self):
        s=self.mtview.selection()
        if s:self.run(lambda c,pr,ca:str(verify_copy(c,int(s[0]))[1]))
    def remove(self):
        try:self.writable();s=self.mtview.selection()
        except Exception as e:return self.error(e)
        if not s or not messagebox.askyesno('Separate removal approval','Reverify the selected external copy, then move only its local original to Finder Trash? A single external copy is not a backup.'):return
        self.run(lambda c,pr,ca:trash_original(c,int(s[0])),lambda x:self.refresh_copies())
    def retrieve(self):
        try:self.writable();s=self.mtview.selection()
        except Exception as e:return self.error(e)
        if not s:return
        row=self.c.db.execute('SELECT src FROM copies WHERE id=?',(int(s[0]),)).fetchone();name=filedialog.asksaveasfilename(initialfile=Path(row[0]).name)
        if name and messagebox.askyesno('Retrieve','Copy verified archive file to the chosen new path? The external copy remains.'):
            self.run(lambda c,pr,ca:str(retrieve(c,int(s[0]),name)))
    def build_search(self):
        r=ttk.Frame(self.searchtab);r.pack(fill='x');self.query=tk.StringVar();ttk.Entry(r,textvariable=self.query).pack(side='left',fill='x',expand=True);ttk.Button(r,text='Search catalog',command=self.search).pack(side='left');ttk.Button(r,text='Save virtual search',command=self.save_search).pack(side='left');ttk.Button(r,text='Open saved search',command=self.open_search).pack(side='left');self.st=self.tree(self.searchtab,('Path','Indexed evidence'))
    def search(self):
        self.st.delete(*self.st.get_children());q=self.query.get().casefold();
        for row in self.c.db.execute('SELECT path,evidence FROM files'):
            if q in (row[0]+' '+row[1]).casefold():self.st.insert('','end',values=(row[0],json.loads(row[1])['evidence']['kind']))
    def save_search(self):
        n=simpledialog.askstring('Virtual collection','Name:');
        if n:
            with self.c.db:self.c.db.execute('INSERT OR REPLACE INTO virtual VALUES(?,?)',(n,self.query.get()))
    def open_search(self):
        rows=dict(self.c.db.execute('SELECT name,query FROM virtual'));n=simpledialog.askstring('Saved searches','Choose name:\n'+'\n'.join(rows));
        if n in rows:self.query.set(rows[n]);self.search()
    def build_history(self):
        r=ttk.Frame(self.hist);r.pack(fill='x');ttk.Button(r,text='Refresh',command=self.refresh_history).pack(side='left');ttk.Button(r,text='Undo selected move',command=self.undo).pack(side='left');ttk.Button(r,text='Backup catalog',command=self.backup).pack(side='left');self.ht=self.tree(self.hist,('Original','Destination','State','Action'));self.refresh_history()
    def refresh_history(self):
        self.ht.delete(*self.ht.get_children());
        for r in self.c.db.execute('SELECT * FROM history ORDER BY id DESC'):self.ht.insert('','end',iid=str(r['id']),values=(r['src'],r['dst'],r['state'],r['action']))
    def undo(self):
        try:
            self.writable();s=self.ht.selection()
            if s and messagebox.askyesno('Undo','Reverse the selected move if still safe?'):self.c.undo(int(s[0]));self.refresh_history()
        except Exception as e:self.error(e)
    def backup(self):
        import sqlite3
        p=filedialog.asksaveasfilename(defaultextension='.sqlite3');
        if p:
            with sqlite3.connect(p) as dest:self.c.db.backup(dest)
    def diagnostics(self):
        def fn(c,pr,ca):
            from .evidence import LocalModels
            results=[]
            try:results.append('Local models: '+', '.join(sorted(LocalModels().available())))
            except Exception as e:results.append('Ollama: '+str(e))
            for n in ('exiftool','tesseract','ffmpeg','ffprobe'):results.append(n+': '+str(shutil.which(n) or 'not found'))
            results.append('Available storage: %.1f GiB'%(shutil.disk_usage(self.data).free/1024**3));results.append('Archive registry: readable');return '\n'.join(results)
        self.run(fn,lambda x:messagebox.showinfo('Analyzer availability (not live inference)',x))
    def updates(self):
        if self.busy:return
        try:
            from updater import Updater
            u=Updater(self.data,os.environ.get('TIDY7_BASE',str(Path(__file__).parents[1])));w=tk.Toplevel(self.root);w.title('Software Updates');ttk.Label(w,text='Installed version: '+u.version()).pack(padx=20,pady=12)
            def install():
                p=filedialog.askopenfilename(filetypes=[('Tidy Mac update','*.tidyupdate'),('All files','*')]);
                if p and messagebox.askyesno('Trusted local package','Install this unsigned code update? Only install packages from a source you trust.'):
                    try:u.install(p);w.destroy();self.close()
                    except Exception as e:self.error(e)
            def rollback():
                try:u.rollback();w.destroy();self.close()
                except Exception as e:self.error(e)
            ttk.Button(w,text='Install Update…',command=install).pack(padx=12,pady=4);ttk.Button(w,text='Restore Previous Version',command=rollback).pack(padx=12,pady=4);ttk.Button(w,text='Update History',command=lambda:messagebox.showinfo('History',json.dumps(u.state()['history'],indent=2))).pack(padx=12,pady=4)
        except Exception as e:self.error(e)

def main():
    root=tk.Tk();data=os.environ.get('TIDY7_DATA',str(Path.home()/'Library/Application Support/Tidy Mac Fresh'))
    try:app=App(root,data)
    except Exception as e:messagebox.showerror('Tidy Mac could not open safely',str(e));root.destroy();return 1
    marker=os.environ.get('TIDY7_READY')
    if marker:root.after(500,lambda:Path(marker).touch())
    root.mainloop();return 0
if __name__=='__main__':sys.exit(main())
