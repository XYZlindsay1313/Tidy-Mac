from pathlib import Path
import csv,time
from tidy7.evidence import extract
from tidy7.decision import decide
from tidy7.rules import Rules
from tidy7.catalog import stamp
source=Path('/mnt/data');prior=source/'tidy-mac-6-real-file-comparison.csv';out=source/'tidy-mac-7-sample-comparison.csv'
with prior.open(encoding='utf-8-sig') as f, out.open('w',encoding='utf-8-sig',newline='') as g:
 w=csv.writer(g);w.writerow(['Source','6.0 proposal','6.0 folder','7.0 proposal','7.0 folder','Status','Notes','Seconds','Expected text (historical benchmark)','Expected folder (historical benchmark)'])
 for row in csv.DictReader(f):
  p=source/row['Source file'];t=time.monotonic();e=extract(p);q=decide(p,e,'/Mothership',Rules());w.writerow([p.name,row['6.0 proposed'],row['6.0 destination'],q.name,str(Path(q.folder).relative_to('/Mothership')),q.status,'; '.join(q.notes),round(time.monotonic()-t,3),row['Expected identifying text'],row['Expected destination (provisional for images)']]);g.flush();print(p.name,q.status,q.name,flush=True)
