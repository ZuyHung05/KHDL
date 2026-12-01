"""Audit course coverage against the current skill dictionary and eligible JD corpus."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COURSE_DIR = ROOT / "data/curated/courses"
JD_DIR = ROOT / "data/curated/preparation/taxonomy_v1_20261128"
DICT_PATH = ROOT / "configs/skills/skill_dictionary.v1.json"


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def norm(text: str) -> str:
    return unicodedata.normalize("NFC", " ".join((text or "").split())).casefold()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--courses", type=Path, default=COURSE_DIR / "courses.csv")
    ap.add_argument("--mappings", type=Path, default=COURSE_DIR / "course_skill_mapping.csv")
    ap.add_argument("--provenance", type=Path, default=COURSE_DIR / "course_provenance.csv")
    ap.add_argument("--jds", type=Path, default=JD_DIR / "jds_eligible.csv")
    ap.add_argument("--dictionary", type=Path, default=DICT_PATH)
    ap.add_argument("--out", type=Path, default=COURSE_DIR)
    args = ap.parse_args()

    courses = read_csv(args.courses)
    mappings = read_csv(args.mappings)
    provenance = {r["course_id"]: r for r in read_csv(args.provenance)}
    jds = read_csv(args.jds)
    dictionary = json.loads(args.dictionary.read_text(encoding="utf-8"))
    skills = dictionary.get("skills", [])
    skill_by_id = {s["skill_id"]: s for s in skills}

    # Count one row per prepared JD group; stable duplicate cluster is the
    # preferred identity when present, otherwise the curated jd_id.
    jd_groups = {}
    for row in jds:
        key = row.get("duplicate_cluster_id") or row.get("jd_id") or row.get("record_id")
        jd_groups.setdefault(key, row)

    aliases: dict[str, set[str]] = defaultdict(set)
    for skill in skills:
        if skill.get("review_status") != "approved":
            continue
        values = [skill.get("canonical_name", "")]
        values += [a.get("text", "") for a in skill.get("aliases", []) if a.get("review_status") == "approved"]
        for value in values:
            value = norm(value)
            if len(value) >= 3:
                aliases[value].add(skill["skill_id"])
    ambiguous_aliases = {a for a, ids in aliases.items() if len(ids) > 1}
    alias_to_skill = {alias: next(iter(ids)) for alias, ids in aliases.items() if alias not in ambiguous_aliases}
    ordered_aliases = sorted(alias_to_skill, key=lambda x: (-len(x), x))
    combined_pattern = re.compile(r"(?<![\w])(" + "|".join(re.escape(a) for a in ordered_aliases) + r")(?![\w])", re.I) if ordered_aliases else None

    jd_counts: Counter = Counter()
    role_counts: dict[str, Counter] = defaultdict(Counter)
    eligible_role_jds: Counter = Counter()
    jd_match_rate = 0
    for row in jd_groups.values():
        role = row.get("primary_role") or "unknown"
        eligible_role_jds[role] += 1
        text = "\n".join(row.get(k, "") or "" for k in ("duties", "requirements", "jd_text"))
        found = set()
        folded = unicodedata.normalize("NFC", text).casefold()
        if combined_pattern:
            found.update(alias_to_skill[norm(m.group(1))] for m in combined_pattern.finditer(folded))
        if found:
            jd_match_rate += 1
        jd_counts.update(found)
        role_counts[role].update(found)

    course_ids = {r["course_id"] for r in courses}
    mapping_orphans = [r for r in mappings if r.get("course_id") not in course_ids or r.get("skill_id") not in skill_by_id]
    valid_mappings = [r for r in mappings if r not in mapping_orphans]
    candidate_mappings = [r for r in valid_mappings if r.get("review_status") == "candidate"]
    verified_mappings = [r for r in valid_mappings if r.get("review_status") == "verified"]
    maps_by_skill: dict[str, set[str]] = defaultdict(set)
    projects_by_skill: dict[str, set[str]] = defaultdict(set)
    candidate_row_count: Counter = Counter()
    mapped_courses_by_skill: dict[str, set[str]] = defaultdict(set)
    for row in candidate_mappings + verified_mappings:
        maps_by_skill[row["skill_id"]].add(row["course_id"])
        mapped_courses_by_skill[row["skill_id"]].add(row["course_id"])
        candidate_row_count[row["skill_id"]] += 1
        kind = provenance.get(row["course_id"], {}).get("course_type", "unknown")
        if kind in {"PROJECT", "RHYME_PROJECT"}:
            projects_by_skill[row["skill_id"]].add(row["course_id"])

    outcomes = {}
    for row in courses:
        try:
            outcomes[row["course_id"]] = bool(json.loads(row.get("learning_outcomes") or "[]"))
        except json.JSONDecodeError:
            outcomes[row["course_id"]] = False
    course_type = Counter(provenance.get(r["course_id"], {}).get("course_type", "unknown") for r in courses)
    duration_known = sum(bool(r.get("duration_hours")) for r in courses)
    difficulty_counts = Counter(r.get("difficulty") or "unknown" for r in courses)
    outcomes_count = sum(outcomes.values())
    skill_rows = []
    for skill in skills:
        sid = skill["skill_id"]
        skill_rows.append({
            "skill_id": sid, "canonical_name": skill.get("canonical_name", ""),
            "category": skill.get("category", "unknown"), "review_status": skill.get("review_status", "unknown"),
            "jd_count": jd_counts[sid], "jd_share": round(jd_counts[sid] / max(len(jd_groups), 1), 6),
            "course_count_candidate_or_verified": len(maps_by_skill.get(sid, ())),
            "project_count_candidate_or_verified": len(projects_by_skill.get(sid, ())),
            "course_count_with_outcomes_candidate": sum(outcomes.get(cid, False) for cid in mapped_courses_by_skill.get(sid, ())),
            "course_count_with_duration_candidate": sum(bool(next((c.get("duration_hours") for c in courses if c["course_id"] == cid), "")) for cid in mapped_courses_by_skill.get(sid, ())),
            "course_count_without_duration_candidate": sum(not bool(next((c.get("duration_hours") for c in courses if c["course_id"] == cid), "")) for cid in mapped_courses_by_skill.get(sid, ())),
            "mapping_evidence_rows_candidate": candidate_row_count[sid],
            "verified_course_count": len({r['course_id'] for r in verified_mappings if r['skill_id'] == sid}), "coverage_status": "candidate_only" if maps_by_skill.get(sid) else "no_course_candidate",
            "top_roles_by_jd_count": json.dumps(sorted(
                [{"role": role, "jd_count": count} for role, counts in role_counts.items() if (count := counts[sid])],
                key=lambda x: (-x["jd_count"], x["role"]))[:5], ensure_ascii=False, separators=(",", ":")),
        })
    skill_rows.sort(key=lambda r: (-r["jd_count"], r["canonical_name"].casefold(), r["skill_id"]))
    args.out.mkdir(parents=True, exist_ok=True)
    coverage_path = args.out / "course_skill_coverage.csv"
    fields = list(skill_rows[0]) if skill_rows else []
    with coverage_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields); writer.writeheader(); writer.writerows(skill_rows)
    top_path = args.out / "jd_skill_demand_top_50_100_150.csv"
    with top_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["top_k", "rank", *fields]); writer.writeheader()
        for k in (50, 100, 150):
            for rank, row in enumerate(skill_rows[:k], 1):
                writer.writerow({"top_k": k, "rank": rank, **row})

    rank_by_id = {r["skill_id"]: i + 1 for i, r in enumerate(skill_rows)}
    mapped_ids = set(maps_by_skill)
    in_top = {k: [r["skill_id"] for r in skill_rows[:k]] for k in (50, 100, 150)}
    canonical_groups: dict[str, list[str]] = defaultdict(list)
    for skill in skills:
        canonical_groups[norm(skill.get("canonical_name", ""))].append(skill["skill_id"])
    duplicate_canonicals = {name: ids for name, ids in canonical_groups.items() if name and len(ids) > 1}
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "inputs": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (args.courses, args.mappings, args.provenance, args.jds, args.dictionary)},
        "corpus": {"jd_rows": len(jds), "jd_groups": len(jd_groups), "jd_groups_with_dictionary_skill_match": jd_match_rate,
            "skills_detected": len(jd_counts), "role_count": len(eligible_role_jds),
            "role_jd_counts": dict(eligible_role_jds), "jd_skill_extraction": "literal approved dictionary terms over duties/requirements/jd_text; ambiguous aliases excluded"},
        "courses": {"total": len(courses), "courses": course_type.get("STANDARD_COURSE", 0),
            "projects": course_type.get("PROJECT", 0) + course_type.get("RHYME_PROJECT", 0),
            "learning_outcomes_count": outcomes_count, "duration_hours_count": duration_known,
            "difficulty_counts": dict(difficulty_counts)},
        "mappings": {"rows_total": len(mappings), "candidate_rows": sum(r.get("review_status") == "candidate" for r in mappings),
            "verified_rows": len(verified_mappings), "orphan_rows": len(mapping_orphans),
            "unique_skills_with_candidate_or_verified_course": len(mapped_ids), "skills_without_course_candidate": len(skills) - len(mapped_ids),
            "skills_without_duration_candidate": sum(not any(bool(next((c.get("duration_hours") for c in courses if c["course_id"] == cid), "")) for cid in maps_by_skill.get(s["skill_id"], ())) for s in skills),
            "duplicate_canonical_names_in_dictionary": duplicate_canonicals,
            "ambiguous_aliases_excluded_from_jd_match": sorted(ambiguous_aliases),
            "candidate_mapping_does_not_count_as_verified": True},
        "concentration": {"course_share_top_10_skills": round(sum(len(maps_by_skill.get(s, ())) for s in [r["skill_id"] for r in skill_rows[:10]]) / max(sum(len(x) for x in maps_by_skill.values()), 1), 4),
            "skills_with_no_candidate_by_jd_demand_rank": {str(k): sum(s not in mapped_ids for s in in_top[k]) for k in (50,100,150)},
            "jd_demand_no_course_candidate_top_10": [r["canonical_name"] for r in skill_rows[:10] if r["skill_id"] not in mapped_ids]},
        "readiness": {"m11_ready_mappings": 0 if not verified_mappings else len({r['skill_id'] for r in verified_mappings}),
            "license_cleared_course_count": 0, "duration_cost_is_not_skill_learning_cost": True,
            "m09_usable_as_verified_cost_evidence": False,
            "reasons": ["all current mapping rows are candidates", "course license remains unverified", "course duration is total course workload, not per-skill mastery cost"]},
    }
    report_path = args.out / "course_quality_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"report": str(report_path), "coverage": str(coverage_path), "top_demand": str(top_path),
                      "courses": len(courses), "skills": len(skills), "mapped_skills": len(mapped_ids), "orphan_mappings": len(mapping_orphans)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
