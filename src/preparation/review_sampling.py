"""Create a reproducible human-review queue without modifying the corpus."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import pyarrow.parquet as pq

from .identity import norm_url

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CORPUS = ROOT / 'data/curated/preparation/share_20261128'
# Disjoint source strata within needs_review and confidence strata within unknown.
REVIEW_QUOTAS = {'awesome_jobs_vietnam': 40, 'data_job_analysis': 30,
                 'it_job_posting': 25, 'topcv': 20, 'dpl_evaluation': 5,
                 'itviec': 3, 'ady201m': 3, 'vietjobs': 3}
UNKNOWN_QUOTAS = {'generic_title_only': 30, 'ambiguous_role': 25,
                  'ambiguous_family': 15, 'insufficient_evidence': 10}
SCARCE_ROLES = ('Cloud', 'UI/UX', 'ERP/SAP', 'Cybersecurity', 'Embedded',
                'System/Network/IT Support', 'DevOps/SRE')


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for part in iter(lambda: f.read(1024 * 1024), b''):
            h.update(part)
    return h.hexdigest()


def rank(seed: str, stratum: str, record_id: str) -> str:
    return hashlib.sha256(json.dumps([seed, stratum, record_id], ensure_ascii=False,
                                     separators=(',', ':')).encode()).hexdigest()


def sample(rows: list[dict], seed: str, role_quota: int = 10) -> tuple[list[dict], dict]:
    """Sample independently per stratum; union on representative record_id."""
    if role_quota < 0:
        raise ValueError('role quota must be non-negative')
    ids = [r['record_id'] for r in rows]
    if not all(ids) or len(set(ids)) != len(ids):
        raise ValueError('corpus must have unique nonempty record_id')
    strata: dict[str, tuple[list[dict], int]] = {}
    for source, quota in REVIEW_QUOTAS.items():
        strata['needs_review/source/' + source] = ([r for r in rows if r['eligibility_status'] == 'needs_review' and r['source_id'] == source], quota)
    for confidence, quota in UNKNOWN_QUOTAS.items():
        strata['eligible_unknown/' + confidence] = ([r for r in rows if r['eligibility_status'] == 'eligible' and r['primary_role'] == 'unknown' and r['role_confidence'] == confidence], quota)
    for role in SCARCE_ROLES:
        strata['scarce_role/' + role] = ([r for r in rows if r['eligibility_status'] == 'eligible' and r['primary_role'] == role], role_quota)
    selected: dict[str, dict] = {}
    selected_by: dict[str, list[str]] = defaultdict(list)
    eligible_for: dict[str, list[str]] = defaultdict(list)
    stats = {}
    for name, (pool, quota) in strata.items():
        for row in pool:
            eligible_for[row['record_id']].append(name)
        chosen = sorted(pool, key=lambda r: (rank(seed, name, r['record_id']), r['record_id']))[:quota]
        for row in chosen:
            selected[row['record_id']] = row
            selected_by[row['record_id']].append(name)
        stats[name] = {'population': len(pool), 'requested': quota, 'selected': len(chosen),
                       'shortfall': max(0, quota - len(chosen))}
    output = []
    for rid in sorted(selected):
        output.append({**selected[rid], '_selected_by': selected_by[rid], '_eligible_for': eligible_for[rid]})
    return output, stats


def raw_index(corpus_root: Path) -> tuple[dict, list[Path]]:
    """Index raw only when source and normalized URL identify one unique text."""
    indexed = defaultdict(list)
    paths = sorted((corpus_root / 'data/raw/awesome_jobs_vietnam/snapshots').glob('*/*/open.jsonl'))
    paths += sorted((corpus_root / 'data/raw/it_job_posting/snapshots').glob('*/*/job_descriptions.csv'))
    for path in paths:
        if path.suffix == '.jsonl':
            with path.open(encoding='utf-8') as f:
                records = (json.loads(line) for line in f if line.strip())
                for number, rec in enumerate(records, 1):
                    if rec.get('html_url'):
                        indexed[('awesome_jobs_vietnam', norm_url(rec['html_url']))].append((str(path.relative_to(corpus_root)), number, rec.get('body') or ''))
        else:
            with path.open(encoding='utf-8-sig', newline='') as f:
                for number, rec in enumerate(csv.DictReader(f), 1):
                    if rec.get('job_url'):
                        indexed[('it_job_posting', norm_url(rec['job_url']))].append((str(path.relative_to(corpus_root)), number, rec.get('description') or ''))
    return indexed, paths


def original(row: dict, index: dict) -> tuple[str, str, str, str]:
    url = row.get('source_url') or ''
    hits = index.get((row['source_id'], norm_url(url)), []) if url else []
    # Multiple distinct records are ambiguous even if their text is identical.
    if len(hits) == 1 and hits[0][2].strip():
        path, number, text = hits[0]
        return text, 'matched_unique_source_url', path, str(number)
    return '', 'ambiguous_source_url' if len(hits) > 1 else 'not_verified', '', ''


def write(corpus: Path, output: Path, seed: str, root: Path = ROOT, role_quota: int = 10) -> dict:
    master, manifest_path = corpus / 'master_jds.parquet', corpus / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    master_hash = digest(master)
    if manifest.get('files', {}).get('master_jds.parquet') != master_hash:
        raise ValueError('master checksum differs from corpus manifest')
    rows = pq.read_table(master).to_pylist()
    chosen, strata = sample(rows, seed, role_quota)
    audit = corpus / 'audit_150.csv'
    prior = {}
    if audit.exists():
        with audit.open(encoding='utf-8-sig', newline='') as f:
            prior = {r['record_id']: r.get('split', '') for r in csv.DictReader(f)}
    index, raw_paths = raw_index(root)
    fields = ['corpus_version', 'seed', 'record_id', 'source_id', 'source_url', 'group_members',
              'selected_strata', 'population_strata', 'audit_150_split', 'title', 'company', 'location',
              'original_jd_text', 'original_match_status', 'original_file', 'original_record_number',
              'duties', 'requirements', 'benefits', 'parse_status', 'content_status',
              'domain_status', 'geography_status', 'eligibility_status', 'review_reasons',
              'role_family', 'primary_role', 'role_confidence', 'role_evidence', 'role_candidates',
              'skills_evidence', 'classification_evidence', 'suggested_label',
              'manual_label', 'manual_review_status', 'manual_domain', 'manual_geography',
              'manual_content_quality', 'manual_evidence', 'manual_notes', 'reviewer', 'reviewed_at']
    output.mkdir(parents=True, exist_ok=False)
    csv_path = output / 'review_sample.csv'
    originals = Counter()
    with csv_path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in chosen:
            text, status, path, number = original(row, index)
            originals[status] += 1
            # Existing heuristic role is an explicitly non-gold suggestion; unknown remains unknown.
            out = {k: row.get(k, '') for k in fields}
            out.update(corpus_version=manifest['run_id'], seed=seed,
                       group_members=json.dumps(row.get('group_members') or [], ensure_ascii=False),
                       selected_strata=json.dumps(row['_selected_by'], ensure_ascii=False),
                       population_strata=json.dumps(row['_eligible_for'], ensure_ascii=False),
                       audit_150_split=prior.get(row['record_id'], ''), original_jd_text=text,
                       original_match_status=status, original_file=path, original_record_number=number,
                       review_reasons=json.dumps(row.get('review_reasons') or [], ensure_ascii=False),
                       classification_evidence=row.get('evidence') or '',
                       suggested_label=row.get('primary_role') or 'unknown',
                       manual_review_status='pending')
            writer.writerow(out)
    report = {'corpus_version': manifest['run_id'], 'master_sha256': master_hash,
              'corpus_manifest_sha256': digest(manifest_path), 'seed': seed,
              'sampling_method': 'independent deterministic hash-ranked samples per stratum, then union by record_id',
              'population_rows': len(rows), 'sample_rows': len(chosen), 'strata': strata,
              'selection_events': sum(v['selected'] for v in strata.values()),
              'audit_150_overlap': sum(r['record_id'] in prior for r in chosen),
              'audit_150_sha256': digest(audit) if audit.exists() else None,
              'original_match_status': dict(originals),
              'raw_inputs': {str(p.relative_to(root)): digest(p) for p in raw_paths},
              'output_sha256': digest(csv_path)}
    (output / 'manifest.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return report


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--corpus', type=Path, default=DEFAULT_CORPUS)
    p.add_argument('--output', type=Path, required=True, help='New directory; existing directories are not overwritten')
    p.add_argument('--seed', default='it4930-review-20261128')
    p.add_argument('--scarce-role-quota', type=int, default=10)
    args = p.parse_args()
    print(json.dumps(write(args.corpus, args.output, args.seed, role_quota=args.scarce_role_quota), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
