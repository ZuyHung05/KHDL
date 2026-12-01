"""Role support and evidence coverage; support is not a sample sufficiency decision."""
from __future__ import annotations
import json
from collections import Counter, defaultdict
from pathlib import Path
import pyarrow.parquet as pq
from .taxonomy import load_catalog


def build(master: Path, catalog_path=None):
    catalog, *_ = load_catalog(catalog_path) if catalog_path else load_catalog()
    rows=pq.read_table(master).to_pylist(); eligible=[r for r in rows if r.get('eligibility_status')=='eligible']
    roles=defaultdict(list)
    for role in catalog['roles']: roles[role['id']]
    for r in eligible:
        rid=r.get('primary_role_id')
        if rid in roles: roles[rid].append(r)
    report={'taxonomy_version':catalog['taxonomy_version'],'assessment_status':'not_assessed','eligible_total':len(eligible),'roles':[]}
    families={f['id']:f['name'] for f in catalog['families']}
    for role in catalog['roles']:
        items=roles[role['id']];known=[r for r in items if r.get('primary_role') not in (None,'','unknown')]
        report['roles'].append({'family_id':role['family_id'],'family':families[role['family_id']],
          'role_id':role['id'],'role':role['name'],'taxonomy_supported':True,'eligible':len(items),
          'known_role':len(known),'with_skill_evidence':sum(bool(r.get('skill_count')) for r in known),
          'reviewed':sum(bool(r.get('role_review_status')=='confirmed') for r in known),
          'by_seniority':dict(Counter(r.get('seniority_norm') or 'unknown' for r in known)),
          'by_location':dict(Counter(x for r in known for x in (r.get('location_norm') or ['unknown']))),
          'analysis_readiness':'not_assessed'})
    report['eligible_unknown_role']=sum(r.get('primary_role') in (None,'','unknown') for r in eligible)
    return report


def write(master: Path, output: Path, catalog_path=None):
    report=build(master,catalog_path);output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');return report
