"""Versioned skill dictionary, source import, candidate mining and conservative extraction."""
from __future__ import annotations
import argparse,csv,hashlib,json,re,unicodedata
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
import pyarrow.parquet as pq
ROOT=Path(__file__).resolve().parents[2]
DEFAULT=ROOT/'configs/skills/skill_dictionary.v1.json'
ALLOWED={'programming_language','framework_library','database','cloud','containerization','infrastructure_as_code','configuration_management','operating_system','version_control','ci_cd','observability','web_server','project_tool','api_testing','data_platform','methodology','architecture','api_architecture','design_tool','network_tool','testing','security','embedded','api','other'}

def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def normalize(s):return unicodedata.normalize('NFC',' '.join((s or '').split())).casefold()
@lru_cache(maxsize=512)
def _pattern(alias):
 suffix = r'(?![\w+#])' if alias.casefold() == 'c' else r'(?![\w])'
 return re.compile(r'(?<![\w+#])'+re.escape(alias)+suffix,re.I)
# 0.3.0: ordinary English words that are also tool names. ``_NOT_AFTER`` rejects by the words that follow,
# ``_NEEDS`` asks for a related term within 80 characters on the same line.
_NOT_AFTER={
 'skill_excel':r'\s+(?:in|at|as|within|under|beyond|through|when|both|academically|professionally)\b',
 'fw_001':r'\s+(?:to|quickly|fast|promptly|appropriately|immediately|swiftly|calmly)\b',
 'fw_034':r'\s+(?:joy|ar|global|creativity|innovation|your|the|a|new)\b',
 'skill_git':r'(?:\.com|\.io|\s+(?:copilot|actions|profile|link|portfolio|account|stars?|pages))\b',
 'skill_oracle_database':r'\s*[-,]?\s*(?:cloud|erp|ebs|e-business|fusion|apex|netsuite|hcm|crm|financials?|certified|corporation|vietnam)\b',
 'fw_013':r"\s*(?:boot|cloud|data|security|party|festival|trip|season|holidays?|tour|event|bonus|gifts?|of\s|/\s*summer|-\s*summer|\d{4})",
}
# Accepted only when written with a capital: the lower-case word is a verb, a hand sketch or part of a URL.
_CAPITAL={'skill_sap','skill_sketch','fw_034'}
_NEEDS={
 'fw_089':r'\b(?:cmake|gcc|g\+\+|gdb|bazel|ninja|autotools|autoconf|makefiles?)\b',
 'fw_013':r'\b(?:java|hibernate|jpa|jsp|servlets?|struts|microservices?|mvc|j2ee|maven|kotlin|jakarta|quarkus)\b',
 'skill_oracle_database':r'\b(?:\w*sql\w*|postgres\w*|mongodb|mariadb|db2|databases?|db|cơ sở dữ liệu|csdl|rdbms|dbms|dba|hệ quản trị)\b',
 'skill_sketch':r'\b(?:figma|adobe|xd|photoshop|illustrator|zeplin|invision|axure|principle|prototyp\w*)\b',
}
def _context_ok(text,start,end,skill_id):
 if skill_id=='skill_html':return text[max(0,start-1):start]!='.'  # page URLs ending in .html
 if skill_id in _NOT_AFTER or skill_id in _NEEDS or skill_id in _CAPITAL:
  quote=text[start:end]
  if skill_id=='fw_001' and quote=='ReAct':return False  # the ReAct agent pattern, not the library
  if skill_id in _CAPITAL and quote.islower():return False
  if skill_id=='fw_034' and text[max(0,start-6):start].casefold()=='adobe ':return False
  if skill_id=='skill_git' and text[max(0,start-5):start].casefold().endswith(('your ','http:','//','www.','@')):return False
  if skill_id in _NOT_AFTER and re.match(_NOT_AFTER[skill_id],text[end:end+30],re.I):return False
  if skill_id in _NEEDS:
   near=text[max(0,start-80):start].rsplit('\n',1)[-1]+' | '+text[end:end+80].split('\n',1)[0]
   return bool(re.search(_NEEDS[skill_id],near,re.I))
  return True
 if skill_id=='lang_go' and re.match(r'\s+(?:to|beyond|live|through|ahead|back|home)\b',text[end:end+20],re.I):return False
 if skill_id=='lang_r_lang' and re.match(r'\s*&\s*d\b',text[end:end+10],re.I):return False
 sentence=re.split(r'[\n.!?;]',text[max(0,start-100):min(len(text),end+100)].casefold())
 current=next((part for part in sentence if text[start:end].casefold() in part), '')
 if skill_id=='lang_c':
  return bool(re.search(r'\b(?:language|languages|programming|developer|embedded|firmware|ngôn ngữ|lập trình)\b',current) or re.search(r'\b(?:python|java|c\+\+|rust|golang|sql)\s*[,/]|[,/]\s*(?:python|java|c\+\+|rust|golang|sql)\b',current))
 if skill_id=='lang_go':
  return bool(re.search(r'\b(?:golang|go language|go developer|go engineer|programming|languages|ngôn ngữ|lập trình)\b',current) or re.search(r'\b(?:python|java|c\+\+|rust)\s*[,/]|[,/]\s*(?:python|java|c\+\+|rust)\b',current))
 if skill_id=='lang_r_lang':
  return bool(re.search(r'\b(?:programming|language|languages|statistics|statistical|data science|ngôn ngữ|lập trình|thống kê)\b',current) or re.search(r'\b(?:python|matlab|sql)\s*[,/]|[,/]\s*(?:python|matlab|sql)\b',current))
 return True
def load(path=DEFAULT):
 return _load_bytes(Path(path).read_bytes())
@lru_cache(maxsize=8)
def _load_bytes(raw):
 d=json.loads(raw); seen=set(); aliases={}
 if d.get('schema_version')!='1.0' or not d.get('dictionary_version'):raise ValueError('invalid dictionary version')
 for s in d.get('skills',[]):
  if s['skill_id'] in seen:raise ValueError('duplicate skill_id')
  seen.add(s['skill_id'])
  if s.get('review_status') not in {'candidate','approved','rejected','deprecated'}:raise ValueError('invalid review_status')
  if not s.get('canonical_name') or not s.get('source'):raise ValueError('missing canonical/source')
  for a in s.get('aliases',[]):
   k=normalize(a['text'])
   if k in aliases and aliases[k]['skill_id']!=s['skill_id']:
    raise ValueError('duplicate alias: '+k)
   aliases[k]=s
 names=[normalize(s['canonical_name']) for s in d.get('skills',[]) if s['review_status']=='approved']
 if len(names)!=len(set(names)):raise ValueError('duplicate approved canonical name')
 return d,aliases

def extract(text,field='duties',path=DEFAULT):
 d,aliases=load(path); text=text or ''; norm=unicodedata.normalize('NFC',text); results=[]; occupied=[]
 entries=[]
 for s in d['skills']:
  if s['review_status']!='approved':continue
  for a in s['aliases']:
   if a.get('review_status')!='approved':continue
   alias=a['text']
   for m in _pattern(alias).finditer(norm): entries.append((m.start(),m.end(),s,a,m.group()))
 # Longest span wins only when two aliases overlap; independent mentions are preserved.
 entries.sort(key=lambda x:(x[0],-(x[1]-x[0]),x[2]['skill_id']))
 for start,end,s,a,quote in entries:
  if any(start<e and end>st for st,e in occupied):continue
  if a.get('match_context')=='context_required' and not _context_ok(norm,start,end,s['skill_id']):continue
  occupied.append((start,end));results.append({'skill_id':s['skill_id'],'canonical_name':s['canonical_name'],'category':s['category'],'field':field,'quote':quote,'start':start,'end':end,'alias':a['text'],'dictionary_version':d['dictionary_version'],'extractor_version':'literal-v1','requirement_type':'mentioned','review_status':'approved'})
 return results

def mine_candidates(master_path,out):
 rows=pq.read_table(master_path,columns=['record_id','source_id','title','duties','requirements','eligibility_status']).to_pylist(); counts=defaultdict(set); ex=defaultdict(list)
 for r in rows:
  for field in ('title','duties','requirements'):
   text=r.get(field) or ''
   for m in re.finditer(r'(?<![\w])(?:[A-Za-z][A-Za-z0-9+#./-]{1,30}(?:\s+[A-Za-z][A-Za-z0-9+#./-]{1,20}){0,2})(?![\w])',text):
    t=' '.join(m.group().split());k=normalize(t)
    if len(k)<3 or k in {'job description','candidate requirements','work with','years experience','good communication'}:continue
    counts[k].add(r['record_id'])
    if len(ex[k])<3:ex[k].append({'record_id':r['record_id'],'source_id':r['source_id'],'field':field,'quote':t,'start':m.start(),'end':m.end()})
 items=[{'candidate_id':'candidate_'+hashlib.sha1(k.encode()).hexdigest()[:12],'text':k,'jd_count':len(ids),'examples':ex[k],'review_status':'candidate'} for k,ids in sorted(counts.items(),key=lambda x:(-len(x[1]),x[0])) if len(ids)>=3]
 Path(out).write_text(json.dumps({'corpus_master_sha256':digest(master_path),'candidate_count':len(items),'candidates':items},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 return len(items)

def main():
 p=argparse.ArgumentParser();sub=p.add_subparsers(dest='cmd',required=True)
 q=sub.add_parser('mine');q.add_argument('--master',type=Path,required=True);q.add_argument('--out',type=Path,required=True)
 q=sub.add_parser('check');q.add_argument('--dictionary',type=Path,default=DEFAULT)
 a=p.parse_args()
 if a.cmd=='mine':print(json.dumps({'candidates':mine_candidates(a.master,a.out)}))
 else:
  d,_=load(a.dictionary);print(json.dumps({'version':d['dictionary_version'],'skills':len(d['skills']),'sha256':digest(a.dictionary)}))
if __name__=='__main__':main()
