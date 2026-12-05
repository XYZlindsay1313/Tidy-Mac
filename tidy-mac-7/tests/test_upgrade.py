import unittest,tempfile,sqlite3,json
from pathlib import Path
from tidy7.catalog import Catalog,Profile

class Upgrade(unittest.TestCase):
 def test_import_legacy(self):
  with tempfile.TemporaryDirectory() as td:
   d=Path(td);home=d/'home';m=home/'Desktop/Tidy Mac - Mothership';m.mkdir(parents=True);protected=home/'Documents/Protected';protected.mkdir(parents=True);data=d/'data';data.mkdir();db=data/'archive6.sqlite3'
   with sqlite3.connect(db) as c:
    c.executescript('CREATE TABLE profiles(id TEXT,root TEXT,mode TEXT,organization INTEGER,content INTEGER); CREATE TABLE settings6(profile TEXT,payload TEXT,root_token TEXT); CREATE TABLE locks6(file TEXT,name INTEGER,destination INTEGER); CREATE TABLE files6(id TEXT,profile TEXT,rel TEXT); CREATE TABLE rules6(key TEXT,payload TEXT); CREATE TABLE folder_names67(profile TEXT,logical TEXT,physical TEXT);')
    c.executemany('INSERT INTO profiles VALUES(?,?,?,?,?)',[('m',str(m),'editable',1,1),('p',str(protected),'protected',0,0)])
    c.execute('INSERT INTO settings6 VALUES(?,?,?)',('m',json.dumps({'intake':True,'outbound':True,'pinned':True}),'[]'));c.execute('INSERT INTO rules6 VALUES(?,?)',('naming67:*:All file types',json.dumps({'keep_subtitle':True,'reynolds_prefix':'Reynolds – '})))
   before=db.read_bytes();c=Catalog(data,home);self.assertEqual(before,db.read_bytes());self.assertEqual(c.owner(protected).mode,'protected');self.assertTrue(c.rules().keep_subtitle);self.assertEqual(c.rules().prefixes['John Reynolds'],'Reynolds – ');self.assertTrue(c.owner(m).intake);c.close()
 def test_corrupt_protections(self):
  with tempfile.TemporaryDirectory() as td:
   d=Path(td);data=d/'data';data.mkdir();(data/'protected-sources.json').write_text('{bad');self.assertRaises(json.JSONDecodeError,Catalog,data,d/'home')
