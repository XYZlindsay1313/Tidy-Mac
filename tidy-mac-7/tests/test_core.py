import unittest,tempfile,json,os,zipfile,shutil
from pathlib import Path
from dataclasses import asdict
from tidy7.catalog import Catalog,Profile,stamp
from tidy7.rules import Rules,format_authors,normalize_existing
from tidy7.decision import decide
from tidy7.evidence import Evidence
from tidy7.analysis import analyze,learn
from tidy7.transfer import copy_verified,verify_copy
from updater import Updater,sha,tree

class Core(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.d=Path(self.temp.name);self.home=self.d/'home';self.m=self.home/'Desktop/Tidy Mac - Mothership';self.m.mkdir(parents=True);self.protected=self.home/'Documents/Project COSOR';self.protected.mkdir(parents=True);self.c=Catalog(self.d/'data',self.home)
 def tearDown(self):self.c.close();self.temp.cleanup()
 def file(self,name,content='x',root=None):
  p=(root or self.m)/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(content);return p
 def test_author(self):
  r=Rules();self.assertEqual(format_authors(['Gilles Deleuze','Félix Guattari'],r),'Deleuze, G. and F. Guattari');self.assertEqual(format_authors(['Bas Verschuuren','Matthew Zylstra','Third Person'],r),'Verschuuren, B. et al.')
 def test_subtitle(self):self.assertEqual(normalize_existing('Deleuze, G. and Guattari, F. - A Thousand Plateaus꞉ Capitalism and Schizophrenia (1987).PDF','book',Rules()),'Deleuze, G. and F. Guattari - A Thousand Plateaus (1987).pdf')
 def test_edition(self):
  e=Evidence('book',facts={'authors':['Diana Taylor'],'title':'Performance','year':'2012'},verified=['title page']);q=decide(self.m/'Taylor, D. - Performance, Spanish ed. (2012).pdf',e,self.m,Rules(),Path('Academic Readings/Books/Taylor, D. - Performance, Spanish ed. (2012).pdf'));self.assertIn('Spanish ed.',q.name)
 def test_prior_classification(self):
  q=decide(self.m/'Barad, K. - Transmaterialities (2015).pdf',Evidence(errors=['timeout']),self.m,Rules(),Path('Academic Readings/Journal Articles/Barad, K. - Transmaterialities (2015).pdf'));self.assertEqual(q.folder,str(self.m/'Academic Readings/Journal Articles'));self.assertEqual(q.status,'Identification Incomplete')
 def test_no_name_loss(self):
  q=decide(self.m/'Yael.jpg',Evidence('image',facts={'model_candidates':{'subject':'Woman'}}),self.m,Rules());self.assertIn('Yael',q.name)
 def test_reynolds_prefix(self):
  q=decide(self.m/'John Reynolds/Letters/Letter.PDF',Evidence(),self.m,Rules(),'John Reynolds/Letters/Letter.PDF');self.assertEqual(q.name,'Reynolds - Letter.pdf')
 def test_rules_validation(self):
  r=Rules();r.two='{last}';self.assertRaises(ValueError,r.validate)
 def test_stale_rules(self):
  p=self.file('file.txt');old=self.c.get('revision');self.c.save_rules(Rules());self.assertRaises(ValueError,self.c.move,p,p.with_name('new.txt'),stamp(p),old)
 def test_scope(self):
  a=self.file('A/a.txt');b=self.file('B/b.txt');self.assertEqual(list(self.c.inventory(a.parent)),[a]);self.assertNotIn(b,list(self.c.inventory(a.parent)))
 def test_protected(self):
  p=self.file('p.txt',root=self.protected);self.assertRaises(PermissionError,self.c.move,p,self.m/'p.txt',stamp(p),0,intake=True)
 def test_protected_nested(self):
  p=self.file('Nested/Locked/a.txt');self.c.save_profile(Profile(str(p.parent),'protected'));self.assertEqual(list(self.c.inventory(self.m)),[]);self.assertRaises(PermissionError,self.c.rename_folder,p.parent.parent,'X')
 def test_pin(self):
  p=self.file('Pinned/a.txt');self.c.save_profile(Profile(str(p.parent),outbound=False));self.assertRaises(PermissionError,self.c.move,p,self.m/'a.txt',stamp(p),self.c.get('revision'))
 def test_case(self):
  p=self.file('A.PDF');self.c.move(p,p.with_name('A.pdf'),stamp(p),0);self.assertTrue(p.with_name('A.pdf').exists())
 def test_collision(self):
  a=self.file('a.txt','a');b=self.file('b.txt','b');self.assertRaises(FileExistsError,self.c.move,a,b,stamp(a),0);self.assertEqual(b.read_text(),'b')
 def test_undo(self):
  a=self.file('a.txt');b=a.with_name('b.txt');self.c.move(a,b,stamp(a),0);self.c.undo(1);self.assertTrue(a.exists());self.assertFalse(b.exists())
 def test_source_changed(self):
  a=self.file('a.txt');s=stamp(a);a.write_text('changed');self.assertRaises(ValueError,self.c.move,a,a.with_name('b.txt'),s,0)
 def test_symlink(self):
  a=self.file('a.txt');b=self.m/'symlink.txt';b.symlink_to(a);self.assertNotIn(b,list(self.c.inventory(self.m)));self.assertRaises(ValueError,self.c.guard,b,'rename')
 def test_packages(self):
  a=self.file('website_files/a.txt');self.assertNotIn(a,list(self.c.inventory(self.m)))
 def test_alias(self):
  a=self.file('Academic Readings/Books/a.txt');new=self.c.rename_folder(a.parent,'Monographs');self.assertEqual(self.c.destination(self.m,'Academic Readings/Books'),new)
 def test_cache(self):
  a=self.file('a.txt');calls=[]
  def extract(p):calls.append(p);return Evidence('document')
  self.assertFalse(self.c.evidence(a,'quick',extract)[1]);self.assertTrue(self.c.evidence(a,'quick',extract)[1]);self.assertEqual(len(calls),1);a.write_text('changed');self.assertFalse(self.c.evidence(a,'quick',extract)[1]);self.assertEqual(len(calls),2)
 def test_readonly_many(self):
  for i in range(366):self.file(f'{i}.txt',root=self.protected)
  r=learn(self.c,self.protected,'quick');self.assertEqual(r['indexed'],366);self.assertEqual(len(list(self.protected.iterdir())),366)
 def test_transfer(self):
  a=self.file('a.txt');target=self.d/'external';target.mkdir();self.c.save_profile(Profile(str(target),intake=True));b=copy_verified(self.c,a,target,'a.txt');self.assertEqual(a.read_bytes(),b.read_bytes());self.assertEqual(verify_copy(self.c,1),(a,b));b.write_text('changed');self.assertRaises(ValueError,verify_copy,self.c,1)
 def test_cancel(self):
  self.file('a.txt');self.assertEqual(list(analyze(self.c,self.m,self.m,'quick',True,True,cancel=lambda:True)),[])
 def test_rule_override(self):
  r=Rules(keep_subtitle=True);self.c.save_rules(r,str(self.m),'journal article');self.assertTrue(self.c.rules(str(self.m),'journal article').keep_subtitle);self.assertFalse(self.c.rules(str(self.m),'book').keep_subtitle)
 def test_import(self):
  a=self.file('paper.pdf',root=self.d/'incoming');q=decide(a,Evidence('journal article',facts={'authors':['Jacques Derrida'],'title':'The Law of Genre','year':'1980'},verified=['journal header']),self.m,Rules());self.c.move(a,q.destination,stamp(a),0,intake=True);self.assertTrue(Path(q.destination).exists());self.assertFalse(a.exists())
class Update(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.d=Path(self.t.name);self.base=self.d/'base';(self.base/'tidy7').mkdir(parents=True);(self.base/'tidy7/ui.py').write_text('print("base")');(self.base/'tidy7/__init__.py').write_text('');(self.base/'tidy7/obsolete.py').write_text('');(self.base/'VERSION.txt').write_text('7.0');self.data=self.d/'data';self.data.mkdir();self.u=Updater(self.data,self.base)
 def tearDown(self):self.t.cleanup()
 def package(self,bad=False):
  p=self.d/'x.tidyupdate';files={'tidy7/ui.py':b'print("new")','tidy7/__init__.py':b'','VERSION.txt':b'7.1'};m={'protocol':1,'catalog':1,'base_version':'7.0','version':'7.1','files':{k:sha(v) for k,v in files.items()}}
  if bad:m['files']['tidy7/ui.py']='bad'
  with zipfile.ZipFile(p,'w') as z:
   z.writestr('manifest.json',json.dumps(m));[z.writestr(k,v) for k,v in files.items()]
  return p
 def test_snapshot_update(self):
  self.u.install(self.package());self.u.activate();self.assertEqual(self.u.version(),'7.1');self.assertFalse((self.u.path(self.u.state()['active'])/'tidy7/obsolete.py').exists());self.u.confirm();self.u.rollback();self.u.activate();self.assertEqual(self.u.version(),'7.0')
 def test_corruption(self):self.assertRaises(ValueError,self.u.install,self.package(True));self.assertEqual(self.u.version(),'7.0')
 def test_trial_failure(self):self.u.install(self.package());self.u.activate();self.u.activate();self.assertEqual(self.u.version(),'7.0')
if __name__=='__main__':unittest.main()
