"""Conservative versioned schema enrichment; no inferred posting dates."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import date, datetime, timezone

SCHEMA_VERSION = '2.0'
NORMALIZATION_VERSION = 'normalization-v1'
CONTENT_HASH_VERSION = 'curated-text-v1'
CLUSTER_VERSION = 'known-members-v1'


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def content_hash(duties, requirements):
    def norm(s):
        return unicodedata.normalize('NFC', (s or '').replace('\r\n', '\n').replace('\r', '\n')).strip()
    obj = {'duties': norm(duties), 'requirements': norm(requirements)}
    if not any(obj.values()):
        return None
    return hashlib.sha256(_json(obj).encode()).hexdigest()


def cluster_id(members):
    return CLUSTER_VERSION + ':' + hashlib.sha256(_json(sorted(set(members))).encode()).hexdigest()


def location(value):
    text = value or ''
    patterns = {'ha_noi': r'\bHN\b|hà nội|ha noi|hanoi',
                'ho_chi_minh': r'\bHCM(?:C)?\b|hồ chí minh|ho chi minh|sài gòn|saigon',
                'da_nang': r'đà nẵng|da nang'}
    evidence = []
    for name, pattern in patterns.items():
        for match in re.finditer(pattern, text, flags=re.I):
            evidence.append({'value': name, 'field': 'location', 'span': match.group(), 'start': match.start(), 'end': match.end()})
    values = sorted({e['value'] for e in evidence})
    remote = bool(re.search(r'\bremote\b|làm việc từ xa', text, re.I))
    state = 'multiple' if len(values) > 1 else 'known' if values else 'remote' if remote else 'unknown'
    return values, state, _json({'version': NORMALIZATION_VERSION, 'matches': evidence, 'remote_mentioned': remote})


def seniority(title, requirements):
    # Requirements are used only for an explicit statement of the position's level.
    patterns = {'intern': r'\bintern(?:ship)?\b|thực tập sinh', 'fresher': r'\bfresher\b',
                'junior': r'\bjunior\b', 'mid': r'\bmid(?:dle)?\b',
                'senior': r'\bsenior\b', 'lead': r'\blead\b', 'manager': r'\bmanager\b'}
    matches = []
    for field, text in [('title', title or ''), ('requirements', requirements or '')]:
        for value, pattern in patterns.items():
            for match in re.finditer(pattern, text, re.I):
                if field == 'requirements':
                    prefix = text[max(0, match.start()-40):match.start()]
                    if not re.search(r'(?:vị trí|cấp bậc|level|position)\s*[:：-]\s*$', prefix, re.I):
                        continue
                matches.append({'value': value, 'field': field, 'span': match.group(), 'start': match.start(), 'end': match.end()})
    values = {m['value'] for m in matches}
    state = 'unknown' if not values else 'explicit' if len(values) == 1 else 'conflict'
    chosen = next(iter(values)) if len(values) == 1 else None
    raw = matches[0]['span'] if len(values) == 1 else None
    return raw, chosen, _json({'version': NORMALIZATION_VERSION, 'status': state, 'matches': matches})


def posted_date(value):
    if not value or not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return None


def timestamp(value):
    if not value or not isinstance(value, str): return None
    try:
        d = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if d.tzinfo is None or d.utcoffset() is None: return None
        return d.astimezone(timezone.utc).isoformat()
    except ValueError:
        return None


def enrich_schema(row):
    r = dict(row)
    loc, loc_status, loc_evidence = location(r.get('location'))
    senior_raw, senior_norm, senior_evidence = seniority(r.get('title'), r.get('requirements'))
    r.update(location_norm=loc, location_status=loc_status, location_evidence=loc_evidence,
             seniority_raw=senior_raw, seniority_norm=senior_norm, seniority_evidence=senior_evidence,
             specialization=r.get('specialization'), role_tags=r.get('role_tags') or [], posted_at=posted_date(r.get('posted_at')),
             collection_timestamp=timestamp(r.get('collection_timestamp')),
             content_hash=content_hash(r.get('duties'), r.get('requirements')),
             content_hash_version=CONTENT_HASH_VERSION,
             duplicate_cluster_id=cluster_id(r.get('group_members') or [r['record_id']]))
    flags = []
    if not r.get('source_record_id'): flags.append('missing_source_record_id')
    if r.get('lineage_status') != 'verified' or r.get('member_count', 1) > len(r.get('group_members') or []): flags.append('lineage_incomplete')
    if not r['posted_at']: flags.append('missing_posted_at')
    if not senior_norm: flags.append('ambiguous_seniority' if json.loads(senior_evidence)['status'] == 'conflict' else 'missing_seniority')
    if loc_status == 'multiple': flags.append('multiple_locations')
    if r.get('content_status') in ('partial_jd', 'transformed_text'): flags.append(r['content_status'])
    if not r.get('skill_count'): flags.append('missing_skill_evidence')
    r['quality_flags'] = flags
    return r
