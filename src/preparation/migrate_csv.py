"""Migrate a v1 public CSV to v2 without inventing provenance or overwriting input."""
import argparse
import csv
import json
from pathlib import Path
from .export_csv import FIELDS, V2_FIELDS
from .schema_v2 import content_hash, CONTENT_HASH_VERSION, location, seniority


def migrate(source: Path, destination: Path):
    if destination.exists() or source.resolve() == destination.resolve(): raise FileExistsError(destination)
    csv.field_size_limit(10_000_000)
    with source.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != FIELDS: raise ValueError('Expected v1 CSV header')
        rows = list(reader)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open('x', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=V2_FIELDS); writer.writeheader()
        for r in rows:
            loc, status, loc_evidence = location(r['location'])
            sr, sn, se = seniority(r['title'], r['requirements'])
            flags = ['lineage_incomplete', 'missing_source_record_id', 'missing_posted_at']
            if not sn: flags.append('missing_seniority')
            if status == 'multiple': flags.append('multiple_locations')
            if r['content_status'] in ('partial_jd', 'transformed_text'): flags.append(r['content_status'])
            if not r['skills']: flags.append('missing_skill_evidence')
            r.update(schema_version='2.0', location_norm=json.dumps(loc, ensure_ascii=False), location_status=status,
                     location_evidence=loc_evidence, seniority_raw=sr, seniority_norm=sn, seniority_evidence=se,
                     specialization='', role_tags='[]', posted_at='', collection_timestamp='',
                     content_hash=content_hash(r['duties'], r['requirements']), content_hash_version=CONTENT_HASH_VERSION,
                     duplicate_cluster_id='', quality_flags=json.dumps(flags))
            writer.writerow(r)
    return {'rows': len(rows), 'source_schema': '1', 'destination_schema': '2.0'}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();print(json.dumps(migrate(a.input,a.out)))

if __name__ == '__main__': main()
