"""Freeze an immutable corpus and assign conservative leakage groups to splits."""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import os
import shutil
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
import pyarrow.parquet as pq
from .identity import norm_url, topcv_posting_id
from .schema_v2 import content_hash
from .pipeline import sha


def _hash(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def split_rows(rows, mappings, seed, freeze_id, candidate_edges=(), exposed_ids=(), review_complete=False, history_complete=False):
    by_id = {r['record_id']: r for r in rows}
    if len(by_id) != len(rows) or not all(by_id): raise ValueError('master IDs missing or duplicated')
    parent = {key: key for key in by_id}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    def union(a, b):
        a, b = find(a), find(b)
        if a != b: parent[max(a, b)] = min(a, b)
    member_rep = {}
    for m in mappings:
        rid, rep = m['record_id'], m['representative_record_id']
        if not rid or rep not in by_id or rid in member_rep: raise ValueError('invalid duplicate mapping')
        member_rep[rid] = rep
    if set(member_rep.values()) != set(by_id): raise ValueError('mapping does not cover all representatives')
    buckets = defaultdict(list)
    for rid, row in by_id.items():
        url = norm_url(row.get('source_url') or '')
        if url:
            parsed = urlsplit(url)
            buckets[('url', (parsed.hostname or '').removeprefix('www.'), parsed.path, parsed.query)].append(rid)
        pid = topcv_posting_id(url)
        if pid: buckets[('topcv', pid)].append(rid)
        h = content_hash(row.get('duties'), row.get('requirements'))
        if h: buckets[('text', h)].append(rid)
    for ids in buckets.values():
        for rid in ids[1:]: union(ids[0], rid)
    for a, b in candidate_edges:
        a, b = member_rep.get(a, a), member_rep.get(b, b)
        if a not in by_id or b not in by_id: raise ValueError('candidate edge has unknown record ID')
        union(a, b)
    groups = defaultdict(list)
    for rid in by_id: groups[find(rid)].append(rid)
    exposed = set()
    for rid in exposed_ids:
        rep = member_rep.get(rid, rid)
        if rep not in by_id: raise ValueError('exposure list contains unknown ID')
        exposed.add(find(rep))
    result = []
    for root, ids in groups.items():
        ids = sorted(ids); group_id = 'leakage-v1:' + _hash(ids)
        score = int(_hash([seed, freeze_id, group_id]), 16) / 2**256
        assigned = 'train' if score < .7 else 'dev' if score < .85 else 'test'
        reasons = []
        if any((by_id[x].get('member_count') or 1) > len(by_id[x].get('group_members') or [x]) for x in ids): reasons.append('historical_members_unresolved')
        if root in exposed: reasons.append('previously_exposed')
        if not review_complete: reasons.append('near_duplicate_review_incomplete')
        if not history_complete: reasons.append('tuning_history_incomplete')
        # No record with unverified independence is labelled held-out evaluation ready.
        use = 'quarantine' if reasons else assigned
        for rid in ids:
            result.append({'record_id': rid, 'leakage_group_id': group_id, 'proposed_split': assigned,
                           'split': use, 'quarantine_reasons': ';'.join(reasons)})
    return sorted(result, key=lambda r: r['record_id'])


def read_edges(path):
    if not path: return []
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if not {'record_id_a', 'record_id_b'}.issubset(reader.fieldnames or []): raise ValueError('candidate edge CSV missing columns')
        return [(r['record_id_a'], r['record_id_b']) for r in reader]


def read_exposed(path):
    if not path: return []
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if 'record_id' not in (reader.fieldnames or []): raise ValueError('exposure CSV missing record_id')
        return [r['record_id'] for r in reader]


def freeze(corpus, output, freeze_id, seed, edges=None, exposures=None):
    if output.exists(): raise FileExistsError(output)
    manifest_file = corpus / 'manifest.json'
    old = json.loads(manifest_file.read_text(encoding='utf-8'))
    paths = [corpus/'master_jds.parquet', corpus/'duplicate_mapping.parquet']
    for p in paths:
        if old.get('files', {}).get(p.name) != sha(p): raise ValueError(f'checksum mismatch: {p.name}')
    rows = pq.read_table(paths[0]).to_pylist(); mapping = pq.read_table(paths[1]).to_pylist()
    # Audit samples may have been viewed during rule tuning; always quarantine their groups.
    audit = corpus/'audit_150.csv'
    known_exposures = read_exposed(audit) if audit.exists() else []
    known_exposures += read_exposed(exposures)
    assignments = split_rows(rows, mapping, seed, freeze_id, read_edges(edges), known_exposures,
                             review_complete=bool(edges), history_complete=bool(exposures))
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix='.freeze-', dir=output.parent))
    try:
        fpath = temp/'split_assignments.csv'
        with fpath.open('w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=['record_id','leakage_group_id','proposed_split','split','quarantine_reasons']); w.writeheader(); w.writerows(assignments)
        summary = {'freeze_id': freeze_id, 'corpus_version': old['run_id'], 'created_at': datetime.now(timezone.utc).isoformat(),
                   'seed': seed, 'algorithm': 'leakage-group-sha256-v1', 'freeze_code_sha256': sha(Path(__file__)), 'ratios': [0.7,0.15,0.15],
                   'release_metadata': {key: old.get(key) for key in ('schema_version', 'pipeline_version', 'normalization_version', 'content_hash_version', 'cluster_version', 'inputs')},
                   'source_manifest_sha256': sha(manifest_file), 'source_files': {p.name: sha(p) for p in paths},
                   'candidate_edges_sha256': sha(edges) if edges else None, 'exposure_list_sha256': sha(exposures) if exposures else None,
                   'audit_150_sha256': sha(audit) if audit.exists() else None,
                   'candidate_review_complete_attested': bool(edges), 'history_complete_attested': bool(exposures),
                   'independence_note': 'Candidate edges and exposure files are caller attestations; independent audit required.',
                   'groups': len({x['leakage_group_id'] for x in assignments}), 'rows': len(assignments),
                   'proposed_counts': dict(Counter(r['proposed_split'] for r in assignments)),
                   'groups_by_split': dict(Counter({split: len({r['leakage_group_id'] for r in assignments if r['split'] == split}) for split in {r['split'] for r in assignments}})),
                   'split_counts': dict(Counter(r['split'] for r in assignments)),
                   'assignments_sha256': sha(fpath)}
        (temp/'manifest.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        if output.exists(): raise FileExistsError(output)
        os.rename(temp, output)
        return summary
    finally:
        if temp.exists(): shutil.rmtree(temp)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--corpus', required=True, type=Path); p.add_argument('--out', required=True, type=Path)
    p.add_argument('--freeze-id', required=True); p.add_argument('--seed', required=True)
    p.add_argument('--reviewed-candidate-edges', type=Path, help='CSV record_id_a,record_id_b; presence attests candidate review complete')
    p.add_argument('--complete-exposure-list', type=Path, help='CSV record_id; presence attests tuning history complete')
    a=p.parse_args()
    print(json.dumps(freeze(a.corpus,a.out,a.freeze_id,a.seed,a.reviewed_candidate_edges,a.complete_exposure_list),ensure_ascii=False,indent=2))

if __name__ == '__main__': main()
