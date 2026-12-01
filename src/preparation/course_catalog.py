"""Prepare an auditable local course catalog from the Lumina Coursera exports.

This module performs no network requests. Imported Coursera metadata remains
local and its redistribution status is explicitly marked unverified.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ARCHIVE = ROOT / "docs/reference/Lumina_AI.zip"
DEFAULT_OUT = ROOT / "data/curated/courses"
CATALOG_MEMBER = "data/coursera-course-catalog-merged.json"
DETAIL_MEMBER = "data/coursera-course-detail-data-clean.json"
MASTER_MEMBER = "data/coursera-master-catalog.json"
CSV_FIELDS = ["course_id", "name", "provider", "organization", "description",
              "learning_outcomes", "skills_raw", "difficulty", "duration_hours",
              "prerequisites", "language", "course_url", "last_verified_at"]
IT_TAGS = {"Computer Science", "Information Technology", "Data Science"}
INCLUDED_TYPES = {"STANDARD_COURSE", "PROJECT", "RHYME_PROJECT"}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalize_url(url: str) -> str:
    p = urlsplit((url or "").strip())
    if not p.scheme or not p.netloc:
        return ""
    host = p.netloc.casefold().removeprefix("www.")
    path = re.sub(r"/+$", "", p.path) or "/"
    # Query parameters and fragments are excluded from identity; keep canonical path.
    return urlunsplit((p.scheme.casefold(), host, path, "", ""))


def parse_duration_hours(workload: str | None) -> float | None:
    """Parse only a defensible total; weekly estimates without weeks stay unknown."""
    text = (workload or "").casefold().replace("×", "x")
    number = r"(\d+(?:[.,]\d+)?)"
    # Explicit workload ranges: use the midpoint of both ranges and retain the
    # unmodified string in course_provenance.csv for review.
    m = re.search(r"(\d+)\s*[-–]\s*(\d+)\s*weeks?[^\d]*" + number + r"\s*[-–]\s*" + number + r"\s*(?:hours?|hrs?|h)\s*(?:/|per)\s*week", text)
    if m:
        weeks = (float(m.group(1)) + float(m.group(2))) / 2
        hours = (float(m.group(3).replace(",", ".")) + float(m.group(4).replace(",", "."))) / 2
        return round(weeks * hours, 2)
    m = re.search(r"(\d+)\s*weeks?[^\d]*" + number + r"\s*[-–]\s*" + number + r"\s*(?:hours?|hrs?|h)\s*(?:/|per)\s*week", text)
    if m:
        hours = (float(m.group(2).replace(",", ".")) + float(m.group(3).replace(",", "."))) / 2
        return round(float(m.group(1)) * hours, 2)
    m = re.search(number + r"\s*[-–]\s*" + number + r"\s*(?:hours?|hrs?|h)\s*(?:/|per)\s*week[^\d]*(\d+)\s*[-–]\s*(\d+)\s*weeks?", text)
    if m:
        hours = (float(m.group(1).replace(",", ".")) + float(m.group(2).replace(",", "."))) / 2
        weeks = (float(m.group(3)) + float(m.group(4))) / 2
        return round(weeks * hours, 2)
    # X hours/week for Y weeks, or Y weeks at X hours/week.
    m = re.search(number + r"\s*(?:hours?|hrs?|h)\s*(?:/|per)\s*week\s*(?:for\s*)?(?:x\s*)?" + number + r"\s*weeks?", text)
    if m:
        return round(float(m.group(1).replace(",", ".")) * float(m.group(2).replace(",", ".")), 2)
    m = re.search(number + r"\s*weeks?\s*(?:of\s*)?(?:study[, ]*)?" + number + r"\s*(?:hours?|hrs?|h)\s*(?:/|per)\s*week", text)
    if m:
        return round(float(m.group(1).replace(",", ".")) * float(m.group(2).replace(",", ".")), 2)
    if re.search(r"(?:/|per)\s*week|\bweekly\b", text):
        return None
    m = re.search(r"\b(?:approximately|about|around|roughly|total(?: of)?|in total)\s*" + number + r"\s*(?:hours?|hrs?|h)\b", text)
    if not m:
        m = re.fullmatch(r"\s*" + number + r"\s*(?:hours?|hrs?)\s*", text)
    return round(float(m.group(1).replace(",", ".")), 2) if m else None


def _read(zf: zipfile.ZipFile, member: str) -> list[dict]:
    data = json.loads(zf.read(member))
    if not isinstance(data, list):
        raise ValueError(f"{member} must contain a JSON array")
    return data


def _as_json(value) -> str:
    return json.dumps(value if value is not None else [], ensure_ascii=False, separators=(",", ":"))


def prepare(archive: Path, out: Path, dictionary_path: Path) -> dict:
    archive_bytes = archive.read_bytes()
    with zipfile.ZipFile(archive) as zf:
        catalog = _read(zf, CATALOG_MEMBER)
        master = _read(zf, MASTER_MEMBER)
        details = _read(zf, DETAIL_MEMBER)
    # URL-keyed masters supply current available metadata; the merged export retains
    # the existing source's combined coverage and ordering.
    master_by_url = {normalize_url(r.get("url", "")): r for r in master if normalize_url(r.get("url", ""))}
    source_hashes = {name: sha256(zipfile.ZipFile(archive).read(name)) for name in (CATALOG_MEMBER, MASTER_MEMBER, DETAIL_MEMBER)}
    selected = [r for r in catalog if r.get("course_type") in INCLUDED_TYPES and IT_TAGS.intersection(r.get("tags") or [])]
    seen: dict[str, dict] = {}
    dup_count = 0
    for raw in selected:
        url = normalize_url(raw.get("url", ""))
        if not url:
            continue
        row = dict(raw)
        row.update({k: v for k, v in master_by_url.get(url, {}).items() if v not in (None, "", [], {})})
        if url in seen:
            dup_count += 1
            continue
        seen[url] = row

    dictionary = json.loads(dictionary_path.read_text(encoding="utf-8"))
    skills = dictionary.get("skills", [])
    alias_index: dict[str, list[dict]] = {}
    for skill in skills:
        if skill.get("review_status") != "approved":
            continue
        aliases = [skill.get("canonical_name", "")]
        aliases += [a.get("text", "") for a in skill.get("aliases", []) if a.get("review_status") == "approved"]
        for alias in aliases:
            if len(alias.strip()) >= 3:
                alias_index.setdefault(alias.casefold(), []).append(skill)

    out.mkdir(parents=True, exist_ok=True)
    course_rows = []
    mapping_rows = []
    provenance_rows = []
    for url, raw in sorted(seen.items()):
        course_id = "coursera_" + hashlib.sha256(url.encode()).hexdigest()[:20]
        outcomes = raw.get("what_you_learn") if isinstance(raw.get("what_you_learn"), list) else []
        description = str(raw.get("description") or "")
        skills_raw = raw.get("skills") if isinstance(raw.get("skills"), list) else []
        workload = raw.get("workload")
        duration = parse_duration_hours(workload)
        level = str(raw.get("level") or "").upper()
        difficulty = {"BEGINNER": "beginner", "INTERMEDIATE": "intermediate", "ADVANCED": "advanced"}.get(level)
        orgs = raw.get("partners") or []
        organization = "; ".join(str(x) for x in orgs if x) or None
        lang = raw.get("primary_language") or raw.get("language")
        course_rows.append({
            "course_id": course_id, "name": raw.get("name") or None, "provider": "Coursera",
            "organization": organization, "description": description or None,
            "learning_outcomes": _as_json(outcomes), "skills_raw": _as_json(skills_raw),
            "difficulty": difficulty, "duration_hours": duration,
            "prerequisites": raw.get("recommended_background") or None,
            "language": lang or None, "course_url": url, "last_verified_at": None,
        })
        provenance_rows.append({"course_id": course_id, "source_id": "lumina_coursera_local",
            "source_archive": archive.name, "source_catalog": CATALOG_MEMBER,
            "source_license_status": "unverified", "source_record_url": url,
            "course_type": raw.get("course_type"), "workload_raw": workload,
            "duration_hours_source_value": raw.get("duration_hours"), "duration_hours_prepared": duration,
            "duration_method": "parsed_from_workload_midpoint_or_exact" if duration is not None else "unknown",
            "organization_raw": _as_json(raw.get("partners") or []),
            "language_raw": raw.get("primary_language") or raw.get("language"),
            "last_verified_at": None, "quality_flags": _as_json([
                *(["license_unverified"]),
                *( ["outcomes_missing"] if not outcomes else []),
                *( ["duration_unknown"] if duration is None else []),
                *( ["organization_missing"] if not organization else []),
                *( ["last_verified_unknown"]),
            ])})
        # Conservative lexical suggestions; reviewers must approve mappings.
        for outcome_no, outcome in enumerate(outcomes):
            text = str(outcome)
            for alias, candidates in alias_index.items():
                for m in re.finditer(r"(?<![\w])" + re.escape(alias) + r"(?![\w])", text, re.I):
                    for skill in candidates:
                        mapping_rows.append({"course_id": course_id, "skill_id": skill["skill_id"],
                            "canonical_name": skill["canonical_name"], "evidence_field": "learning_outcomes",
                            "evidence_index": outcome_no, "evidence_text": text, "matched_alias": m.group(),
                            "mapping_relation": "teaches_candidate", "method": "literal_dictionary_v1",
                            "dictionary_version": dictionary.get("dictionary_version"), "review_status": "candidate"})

    with (out / "courses.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS); writer.writeheader(); writer.writerows(course_rows)
    mapping_fields = ["course_id", "skill_id", "canonical_name", "evidence_field", "evidence_index", "evidence_text", "matched_alias", "mapping_relation", "method", "dictionary_version", "review_status"]
    with (out / "course_skill_mapping.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=mapping_fields); writer.writeheader(); writer.writerows(mapping_rows)
    provenance_fields = list(provenance_rows[0]) if provenance_rows else ["course_id"]
    with (out / "course_provenance.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=provenance_fields); writer.writeheader(); writer.writerows(provenance_rows)

    inventory = {"archive": str(archive.relative_to(ROOT)), "archive_sha256": sha256(archive_bytes),
        "catalogs": {"merged": len(catalog), "master": len(master), "detail": len(details)},
        "catalog_member_sha256": source_hashes, "selected_raw_rows": len(selected), "duplicate_url_rows_removed": dup_count,
        "prepared_courses": len(course_rows), "course_types": dict(Counter(r.get("course_type") for r in seen.values())),
        "fields_nonempty": {
            "name": sum(bool(r["name"]) for r in course_rows),
            "description": sum(bool(r["description"]) for r in course_rows),
            "learning_outcomes": sum(bool(json.loads(r["learning_outcomes"])) for r in course_rows),
            "skills_raw": sum(bool(json.loads(r["skills_raw"])) for r in course_rows),
            "difficulty": sum(bool(r["difficulty"]) for r in course_rows),
            "duration_hours": sum(r["duration_hours"] is not None for r in course_rows),
            "prerequisites": sum(bool(r["prerequisites"]) for r in course_rows),
            "language": sum(bool(r["language"]) for r in course_rows),
            "organization": sum(bool(r["organization"]) for r in course_rows),
        },
        "duration_hours_known": sum(r["duration_hours"] is not None for r in course_rows),
        "course_skill_mapping_candidates": len(mapping_rows), "unique_mapped_skills": len({r["skill_id"] for r in mapping_rows}),
        "license_status": "unverified_local_source_no_dataset_license_found",
        "last_verified_at": "unknown_for_all_imported_courses", "redistribution": "not cleared",
        "generated_at": datetime.now(timezone.utc).isoformat()}
    (out / "inventory.json").write_text(json.dumps(inventory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest = {"pipeline_version": "course-catalog-v1", "dictionary_version": dictionary.get("dictionary_version"),
        "input_archive_sha256": inventory["archive_sha256"], "input_member_sha256": source_hashes,
        "outputs": {name: sha256((out / name).read_bytes()) for name in ("courses.csv", "course_skill_mapping.csv", "course_provenance.csv", "inventory.json")},
        "license_status": inventory["license_status"], "generated_at": inventory["generated_at"]}
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return inventory


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--dictionary", type=Path, default=ROOT / "configs/skills/skill_dictionary.v1.json")
    args = parser.parse_args()
    print(json.dumps(prepare(args.archive, args.out, args.dictionary), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
