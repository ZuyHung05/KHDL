"""Conservative, evidence-backed family, role and skill suggestions."""
from __future__ import annotations

import json
import re

from pathlib import Path
import hashlib
from .skill_dictionary import extract as extract_dictionary_skills, DEFAULT as DEFAULT_DICTIONARY
from functools import lru_cache

DEFAULT_CATALOG = Path(__file__).resolve().parents[2] / 'configs/taxonomy/role_catalog.v1.json'

@lru_cache(maxsize=16)
def _load(raw: bytes):
    data = json.loads(raw)
    if data.get('schema_version') != '1.0' or not data.get('taxonomy_version') or not data.get('decision_policy'):
        raise ValueError('Invalid taxonomy version')
    families = {f['id']: f for f in data['families']}
    if len(families) != len(data['families']): raise ValueError('Duplicate family ID')
    rules = {r.get('id'): r for r in data.get('rules', [])}
    if None in rules or len(rules) != len(data.get('rules', [])): raise ValueError('Missing or duplicate rule ID')
    allowed = {'title', 'duties', 'requirements'}
    for rule in rules.values():
        if rule.get('kind') != 'regex' or not set(rule.get('fields', [])) <= allowed:
            raise ValueError(f"Invalid rule {rule['id']}")
        re.compile(rule['pattern'], re.I if 'ignore_case' in rule.get('flags', []) else 0)
        if rule.get('status') not in {'active', 'candidate', 'disabled'}: raise ValueError('Invalid rule status')
    ids = set()
    title, body = [], {}
    for role in data['roles']:
        if role['id'] in ids or role['family_id'] not in families: raise ValueError('Invalid role ID or family')
        ids.add(role['id'])
        family = families[role['family_id']]['name']
        for rid in role.get('rule_ids', []):
            if rid not in rules or rules[rid]['target_id'] != role['id']: raise ValueError('Invalid role rule reference')
        def pattern(field):
            rule = next((rules[x] for x in role['rule_ids'] if field in rules[x]['fields'] and rules[x]['status'] == 'active'), None)
            return re.compile(rule['pattern'], re.I) if rule else re.compile(r'(?!)')
        title.append((family, role['name'], pattern('title')))
        body[role['name']] = pattern('duties')
    family_generic = []
    for family in data['families']:
        refs = [r for r in rules.values() if r['target_type']=='family' and r['target_id']==family['id'] and 'title' in r['fields'] and r['status']=='active']
        if refs: family_generic.append(re.compile(refs[0]['pattern'], re.I))
    for spec in data.get('specializations', []):
        if spec['role_id'] not in ids: raise ValueError('Invalid specialization parent')
    generic = family_generic[0] if family_generic else re.compile(r'(?!)')
    return data, title, body, generic

def load_catalog(path=DEFAULT_CATALOG):
    return _load(Path(path).read_bytes())

SKILLS = re.compile(r'(?<![\w])(?:C\+\+|C#|\.NET|Node\.js|JavaScript|TypeScript|Python|Java|SQL|PostgreSQL|MySQL|MongoDB|Kubernetes|Docker|Terraform|AWS|Azure|GCP|React|Angular|Linux|Git|CI/CD|Spark|Hadoop|Kafka|HTML|CSS)(?![\w])', re.I)


def enrich(row: dict, catalog_path=DEFAULT_CATALOG, dictionary_path=DEFAULT_DICTIONARY) -> dict:
    """Title anchors the role; explicit body phrases can resolve generic titles."""
    catalog, title_matchers, body_matchers, generic_matcher = load_catalog(catalog_path)
    fields = {'title': row.get('title') or '', 'duties': row.get('duties') or '',
              'requirements': row.get('requirements') or ''}
    evidence = {}
    for family, role, regex in title_matchers:
        hits = []
        match = regex.search(fields['title'][:1000])
        if match:
            hits.append({'field': 'title', 'quote': match.group(), 'start': match.start(), 'end': match.end(), 'rule_id': role + ':title', 'taxonomy_version': catalog['taxonomy_version']})
        body_regex = body_matchers[role]
        for field in ('duties', 'requirements'):
            match = body_regex.search(fields[field][:12000])
            if match:
                hits.append({'field': field, 'quote': match.group(), 'start': match.start(), 'end': match.end(), 'rule_id': role + ':body', 'taxonomy_version': catalog['taxonomy_version']})
        if hits:
            evidence[(family, role)] = hits

    title_roles = [key for key, hits in evidence.items() if any(h['field'] == 'title' for h in hits)]
    generic_software = bool(generic_matcher.search(fields['title']))
    family = role = 'unknown'
    confidence, numeric, chosen = 'insufficient_evidence', 0.0, None
    if len(title_roles) == 1:
        chosen = title_roles[0]
        corroborated = any(h['field'] != 'title' for h in evidence[chosen])
        confidence, numeric = ('high_heuristic', .85) if corroborated else ('title_heuristic', .70)
    elif len(title_roles) > 1:
        families = {f for f, _ in title_roles}
        if len(families) == 1:
            family, confidence = next(iter(families)), 'ambiguous_role'
        else:
            confidence = 'ambiguous_family'
    else:
        body_roles = [key for key, hits in evidence.items() if any(h['field'] == 'duties' for h in hits)]
        if generic_software:
            family = 'Software Engineering'
            body_roles = [key for key in body_roles if key[0] == family]
        if len(body_roles) == 1:
            chosen = body_roles[0]
            confidence, numeric = 'body_only_heuristic', .50
        elif len(body_roles) > 1:
            families = {f for f, _ in body_roles}
            if len(families) == 1: family = next(iter(families))
            confidence = 'ambiguous_role' if len(families) == 1 else 'ambiguous_family'
        elif generic_software:
            confidence = 'generic_title_only'
    if chosen:
        family, role = chosen

    skills, seen = [], set()
    for field in ('requirements', 'duties'):
        for match in extract_dictionary_skills(fields[field][:12000],field,path=dictionary_path):
            key = match['skill_id']
            if key not in seen:
                seen.add(key)
                skills.append({'skill': match['canonical_name'], 'skill_id': key, 'field': field, 'quote': match['quote'], 'start': match['start'], 'end': match['end'], 'dictionary_version': match['dictionary_version']})
    candidates = [{'family': f, 'role': r, 'evidence': hits} for (f, r), hits in evidence.items()]
    role_def = next((r for r in catalog['roles'] if r['name'] == role), None)
    family_def = next((f for f in catalog['families'] if f['name'] == family), None)
    return {**row, 'role_family_id': family_def['id'] if family_def else None, 'primary_role_id': role_def['id'] if role_def else None, 'role_assignment_status': 'assigned' if chosen else confidence, 'specialization': None, 'role_tags': [], 'role_family': family, 'primary_role': role,
            'role_confidence': confidence, 'role_confidence_score': numeric,
            'role_evidence': json.dumps(evidence.get(chosen, []), ensure_ascii=False),
            'role_candidates': json.dumps(candidates, ensure_ascii=False),
            'skills_evidence': json.dumps(skills, ensure_ascii=False),
            'skill_count': len(skills)}
