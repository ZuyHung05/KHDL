"""Explain role assignments changed between immutable preparation releases."""
import csv
from pathlib import Path
import pyarrow.parquet as pq

FIELDS=['record_id','source_id','title','old_family','new_family','old_role','new_role','old_status','new_status','old_evidence','new_evidence']
def diff(old:Path,new:Path,out:Path):
 a={r['record_id']:r for r in pq.read_table(old).to_pylist()};b={r['record_id']:r for r in pq.read_table(new).to_pylist()}
 out.parent.mkdir(parents=True,exist_ok=True)
 changes=[]
 for rid in sorted(a.keys()&b.keys()):
  x,y=a[rid],b[rid]
  if (x.get('role_family'),x.get('primary_role'),x.get('role_confidence')) != (y.get('role_family'),y.get('primary_role'),y.get('role_confidence')):
   changes.append(dict(record_id=rid,source_id=y.get('source_id'),title=y.get('title'),old_family=x.get('role_family'),new_family=y.get('role_family'),old_role=x.get('primary_role'),new_role=y.get('primary_role'),old_status=x.get('role_confidence'),new_status=y.get('role_confidence'),old_evidence=x.get('role_evidence'),new_evidence=y.get('role_evidence')))
 with out.open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows(changes)
 return {'old_rows':len(a),'new_rows':len(b),'changed_roles':len(changes),'new_ids':len(b.keys()-a.keys()),'removed_ids':len(a.keys()-b.keys())}
