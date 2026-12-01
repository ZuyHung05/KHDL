import csv
import json
from pathlib import Path

import pytest
import pyarrow as pa
import pyarrow.parquet as pq
from src.preparation.schema_v2 import content_hash, enrich_schema, location, seniority, timestamp, posted_date
from src.preparation.freeze import split_rows, freeze
from src.preparation.pipeline import sha, load_inputs
from src.preparation.migrate_csv import migrate
from src.preparation.export_csv import FIELDS, V2_FIELDS


def test_seniority_evidence_does_not_infer_from_years_or_other_people():
    assert seniority('Developer', '5 years experience; work with senior engineers')[1] is None
    assert seniority('Senior Developer', '')[1] == 'senior'
    assert seniority('Developer', 'Level: Junior')[1] == 'junior'
    assert seniority('Senior/Junior Developer', '')[1] is None
    assert seniority('Senior Developer', 'Level: Junior')[1] is None


def test_location_dates_hash_and_flags():
    assert location('HN - HCM')[0] == ['ha_noi', 'ho_chi_minh']
    assert location('Remote')[1] == 'remote'
    assert not location('Vietnam')[0]
    assert posted_date('2026-02-30') is None and posted_date('yesterday') is None
    assert posted_date('2026-11-28') == '2026-11-28'
    assert timestamp('2026-11-28T12:00:00') is None
    assert timestamp('2026-11-28T12:00:00+07:00').startswith('2026-11-28T05:00:00')
    assert content_hash('', '') is None
    assert content_hash('é\r\nx', '') == content_hash('e\u0301\nx', '')
    assert content_hash('x', '') != content_hash('y', '')
    r = enrich_schema({'record_id':'a', 'group_members':['a'], 'member_count':2, 'title':'Dev', 'location':'', 'requirements':'', 'duties':'', 'lineage_status':'verified'})
    assert 'lineage_incomplete' in r['quality_flags'] and r['posted_at'] is None


def test_stable_split_edges_exposure_and_order():
    rows=[{'record_id':'a','source_url':'','duties':'same','requirements':'','member_count':1,'group_members':['a']},
          {'record_id':'b','source_url':'','duties':'same','requirements':'','member_count':1,'group_members':['b']},
          {'record_id':'c','source_url':'','duties':'different','requirements':'','member_count':1,'group_members':['c']}]
    mapping=[{'record_id':r['record_id'],'representative_record_id':r['record_id']} for r in rows]
    a=split_rows(rows,mapping,'seed','f', [('b','c')], ['a'], True, True)
    b=split_rows(list(reversed(rows)),mapping,'seed','f', [('b','c')], ['a'], True, True)
    assert a == b and len({r['leakage_group_id'] for r in a}) == 1
    assert {r['split'] for r in a} == {'quarantine'}
    assert all(r['split']=='quarantine' for r in split_rows(rows,mapping,'seed','f'))
    with pytest.raises(ValueError): split_rows(rows,mapping,'seed','f',[('a','missing')])


def test_freeze_checksum_and_no_overwrite(tmp_path):
    source=tmp_path/'corpus';source.mkdir()
    pq.write_table(pa.Table.from_pylist([{'record_id':'a','duties':'x','requirements':'','source_url':'','member_count':1,'group_members':['a']}]),source/'master_jds.parquet')
    pq.write_table(pa.Table.from_pylist([{'record_id':'a','representative_record_id':'a'}]),source/'duplicate_mapping.parquet')
    manifest={'run_id':'v1','files':{x:sha(source/x) for x in ('master_jds.parquet','duplicate_mapping.parquet')}}
    (source/'manifest.json').write_text(json.dumps(manifest))
    output=tmp_path/'frozen'; report=freeze(source,output,'f','seed')
    assert report['split_counts']=={'quarantine':1}
    with pytest.raises(FileExistsError): freeze(source,output,'f','seed')
    (source/'manifest.json').write_text(json.dumps({'run_id':'v1','files':{}}))
    with pytest.raises(ValueError,match='checksum'): freeze(source,tmp_path/'other','f','seed')


def test_migrate_v1_preserves_unknown_and_rejects_overwrite(tmp_path):
    source=tmp_path/'old.csv'; dest=tmp_path/'new.csv'
    row={field:'' for field in FIELDS};row.update(jd_id='a', title='Dev', duties='Build')
    with source.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerow(row)
    assert migrate(source,dest)['rows']==1
    with dest.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f);r=next(reader);assert reader.fieldnames == V2_FIELDS
    assert r['posted_at']=='' and r['duplicate_cluster_id']=='' and 'lineage_incomplete' in r['quality_flags']
    with pytest.raises(FileExistsError): migrate(source,dest)


def test_crawler_id_does_not_depend_on_absolute_path(tmp_path):
    data={'site':'topcv','job_url':'https://topcv.vn/viec-lam/a/123.html','title':'Dev'}
    one=tmp_path/'one.jsonl'; two=tmp_path/'two.jsonl'
    one.write_text(json.dumps(data)+'\n');two.write_bytes(one.read_bytes())
    assert load_inputs((one,))[0]['record_id'] == load_inputs((two,))[0]['record_id']


def test_public_export_redacts_v2_evidence(tmp_path):
    from src.preparation.public_export import export_public
    source=tmp_path/'private.csv'; dest=tmp_path/'public.csv'
    row={k:'' for k in V2_FIELDS}
    row.update(jd_id='one', eligibility_status='eligible', duties='Contact hr@example.com',
               jd_text='text', seniority_evidence='{"span":"hr@example.com"}')
    with source.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=V2_FIELDS);writer.writeheader();writer.writerow(row)
    export_public(source,dest)
    with dest.open(encoding='utf-8-sig',newline='') as f: data=next(csv.DictReader(f))
    assert 'hr@example.com' not in data['duties'] + data['seniority_evidence']
    assert json.loads(data['seniority_evidence'])['span'] == '[email]'
