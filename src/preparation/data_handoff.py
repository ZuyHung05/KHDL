"""Build a conservative, versioned Data Engineering handoff from local snapshots."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pyarrow.parquet as pq

from .freeze import split_rows

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / 'data/curated/preparation/taxonomy_v1_20261128'
COURSES = ROOT / 'data/curated/courses'
DICT = ROOT / 'configs/skills/skill_dictionary.v1.json'
SEED = 4930


def read_csv(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def write_csv(path, fields, rows):
    with Path(path).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore'); w.writeheader(); w.writerows(rows)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build(out: Path, corpus=CORPUS, courses=COURSES, dictionary=DICT):
    if out.exists():
        raise FileExistsError(f'release exists: {out}')
    out.mkdir(parents=True)
    jd = pq.read_table(corpus/'master_jds.parquet').to_pylist()
    dup = pq.read_table(corpus/'duplicate_mapping.parquet').to_pylist()
    d = json.loads(dictionary.read_text())
    skill_by_id = {s['skill_id']:s for s in d['skills']}
    aliases = defaultdict(set)
    for s in d['skills']:
        if s['review_status'] != 'approved': continue
        for a in s.get('aliases', []):
            if a.get('review_status') == 'approved': aliases[a['text'].casefold()].add(s['skill_id'])
    safe = [(a,next(iter(ids))) for a,ids in aliases.items() if len(ids)==1 and len(a)>=3]
    safe.sort(key=lambda x:-len(x[0]))
    skill_rows=[]; matched_jds=set()
    for row in jd:
        if row.get('eligibility_status')!='eligible':continue
        for field in ('duties','requirements'):
            body=row.get(field) or ''; occupied=[]
            for alias,sid in safe:
                for m in re.finditer(r'(?<![\w])'+re.escape(alias)+r'(?![\w])',body,re.I):
                    if any(m.start()<end and m.end()>start for start,end in occupied):continue
                    occupied.append((m.start(),m.end()))
                    skill_rows.append(dict(jd_id=row['record_id'],duplicate_cluster_id=row.get('duplicate_cluster_id'),
                        skill_id=sid,field=field,start=m.start(),end=m.end(),evidence=m.group(),
                        requirement_type='mentioned',extractor_version='handoff-literal-v1',
                        dictionary_version=d['dictionary_version'],review_status='automated_candidate'))
                    matched_jds.add(row['record_id'])
    write_csv(out/'jd_skills.csv',['jd_id','duplicate_cluster_id','skill_id','field','start','end','evidence','requirement_type','extractor_version','dictionary_version','review_status'],skill_rows)

    # Historical audit examples have been visible to the team; these packets are
    # for development review only and contain no automatic ground-truth labels.
    audit=read_csv(corpus/'audit_150.csv'); by_id={r['record_id']:r for r in jd}
    packet=[]
    for a in audit:
        row=by_id.get(a['record_id'])
        if not row:continue
        packet.append(dict(jd_id=row['record_id'],source_id=row['source_id'],title=row.get('title'),
            duties=row.get('duties'),requirements=row.get('requirements'),split='dev_exposed',
            manual_role='',manual_role_evidence='',manual_skill_spans_json='',reviewer='',review_status='pending'))
    write_csv(out/'jd_annotation_packet.csv',['jd_id','source_id','title','duties','requirements','split','manual_role','manual_role_evidence','manual_skill_spans_json','reviewer','review_status'],packet)

    assignments=split_rows(jd,dup,str(SEED),out.name)
    write_csv(out/'split_assignments.csv',['record_id','leakage_group_id','proposed_split','split','quarantine_reasons'],assignments)

    cr=read_csv(courses/'courses.csv'); maps=read_csv(courses/'course_skill_mapping.csv')
    prov={r['course_id']:r for r in read_csv(courses/'course_provenance.csv')}
    course_by_id={r['course_id']:r for r in cr}
    pairs={}
    for m in maps:
        key=m['course_id'],m['skill_id']
        pairs.setdefault(key,m)
    def risk(m):
        alias=(m.get('matched_alias') or '').casefold(); text=(m.get('evidence_text') or '').casefold()
        return alias in {'make','go','r','c','java','spring','sql'} or bool(re.search(r'\b(require|requires|prior|already|familiar|prerequis)\b',text))
    rng=random.Random(SEED)
    risky=[v for v in pairs.values() if risk(v)]
    regular=[v for v in pairs.values() if not risk(v)]
    rng.shuffle(risky);rng.shuffle(regular)
    selected=risky[:60]+regular[:150]
    # Negative probes are unmatched course/skill pairs for a human to classify;
    # no synthetic negative labels are assigned.
    pool=[s for s in d['skills'] if s.get('review_status')=='approved']
    rng.shuffle(cr)
    negative=[]
    for c in cr:
        for s in pool:
            if (c['course_id'],s['skill_id']) not in pairs:
                negative.append(dict(course_id=c['course_id'],skill_id=s['skill_id'],canonical_name=s['canonical_name'],evidence_text='',matched_alias=''))
                break
        if len(negative)==40:break
    sample=[]
    for i,m in enumerate(selected+negative):
        c=course_by_id[m['course_id']]; p=prov[m['course_id']]
        sample.append(dict(sample_id=f'course_review_{i+1:03}',course_id=m['course_id'],skill_id=m['skill_id'],
            canonical_name=m.get('canonical_name') or skill_by_id[m['skill_id']]['canonical_name'],
            source_id=p.get('source_id'),course_type=p.get('course_type'),difficulty=c.get('difficulty'),
            name=c.get('name'),learning_outcomes=c.get('learning_outcomes'),description=c.get('description'),
            evidence_text=m.get('evidence_text'),matched_alias=m.get('matched_alias'),
            sampling_stratum='negative_probe' if i>=len(selected) else ('high_risk' if i<min(60,len(risky)) else 'candidate'),
            manual_supported='',manual_mapping_type='',manual_evidence='',reviewer='',review_status='pending'))
    write_csv(out/'course_mapping_review_packet.csv',list(sample[0]),sample)
    write_csv(out/'learning_cost_observations.csv',['observation_id','skill_id','starting_level','target_level','hours_low','hours_high','source_id','source_url','evidence','method','review_status'],[])
    write_csv(out/'learning_cost_estimates.csv',['skill_id','starting_level','target_level','hours_low','hours_base','hours_high','assumptions','confidence','source_observation_ids','review_status'],[])
    write_csv(out/'skill_prerequisites.csv',['prerequisite_skill_id','dependent_skill_id','scope','evidence','source_id','review_status'],[])
    write_csv(out/'user_profile_intake.csv',['profile_id','consent','skills_json','interests_json','experience_json','review_status'],[])
    write_csv(out/'profile_role_labels.csv',['profile_id','role_id','relevance_0_3','evidence','reviewer','review_status'],[])

    summary={'release_id':out.name,'created_at':datetime.now(timezone.utc).isoformat(),
        'source_corpus':str(corpus),'source_courses':str(courses),'seed':SEED,
        'jd_count':len(jd),'eligible_jd_count':sum(r.get('eligibility_status')=='eligible' for r in jd),
        'jd_skill_candidate_rows':len(skill_rows),'eligible_jds_with_skill_candidate':len(matched_jds),
        'course_count':len(cr),'course_mapping_candidate_rows':len(maps),'course_mapping_pairs':len(pairs),
        'jd_annotation_packet_rows':len(packet),'course_review_packet_rows':len(sample),
        'split_counts':dict(Counter(x['split'] for x in assignments)),
        'gold_skill_status':'pending_human_annotation','gold_role_status':'pending_human_annotation',
        'profile_role_status':'pending_real_profiles_and_human_annotation',
        'learning_cost_status':'no_verified_observations','prerequisite_status':'no_verified_edges',
        'course_license_status':'unverified','course_mapping_status':'candidate_only',
        'research_ready':False}
    (out/'quality_report.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
    input_paths=[corpus/'manifest.json',corpus/'master_jds.parquet',corpus/'duplicate_mapping.parquet',courses/'manifest.json',courses/'courses.csv',courses/'course_skill_mapping.csv',dictionary]
    manifest={'release_id':out.name,'inputs':{str(p.relative_to(ROOT)):sha(p) for p in input_paths},
              'outputs':{p.name:sha(p) for p in sorted(out.iterdir()) if p.is_file()},
              'status':'technical_handoff_not_research_ready'}
    (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args();print(json.dumps(build(args.out),ensure_ascii=False,indent=2))
