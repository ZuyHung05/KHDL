"""Learning hours per skill from the durations that real online courses state.

Source: `azrai99/coursera-course-dataset` (Hugging Face, Apache-2.0, 6,645 Coursera pages,
snapshot 2024-11-15). The rule was fixed before looking at the resulting hours, except the
">= 2 modules" condition, added after seeing one-lesson pages and before running H3:

1. keep single courses (`/learn/` pages) that state a total ("10 hours to complete");
   and have at least two modules; guided projects, one-lesson pages and multi-course
   programmes are dropped, they measure something else;
2. run the project's own skill extractor on the title; keep the course only if the title
   names exactly one skill, so its hours belong to that skill;
3. hours of a skill = median over its courses, using the first tier with >= 3 courses:
   beginner level, then any level;
4. a skill with fewer than 3 courses takes the median of all kept courses in its category
   (category needs >= 3 courses), else the median of all kept courses. Category `other`
   mixes unrelated products, so its skills without courses stay `unknown_cost`.

The hours say how long a typical introductory course is, not how long mastery takes.

    python scripts/build_learning_hours.py --raw dump.json   # raw rows -> courses CSV -> hours JSON
    python scripts/build_learning_hours.py                   # courses CSV -> hours JSON (offline)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.preparation.skill_dictionary import extract  # noqa: E402

COURSES = ROOT / "configs/skills/learning_hours_courses.v2.csv"
OUT = ROOT / "configs/skills/learning_hours.v2.json"
DICTIONARY = ROOT / "configs/skills/skill_dictionary.v1.json"
MIN_COURSES = 3
SOURCE = {
    "dataset": "azrai99/coursera-course-dataset",
    "url": "https://huggingface.co/datasets/azrai99/coursera-course-dataset",
    "revision": "ccd36c1660fee9610d5262e7517d8397c343168b",
    "license": "Apache-2.0", "snapshot": "2024-11-15", "retrieved": "2026-12-21",
}


def _names(title: str) -> set[str]:
    return {m["canonical_name"] for m in extract(title, field="requirements")}


def select_courses(rows: list[dict]) -> pd.DataFrame:
    out = []
    for r in rows:
        m = re.match(r"(\d+) hours? to complete", str(r.get("Schedule") or ""))
        if not m or "/learn/" not in (r.get("URL") or "") or int(m[1]) < 1:
            continue
        modules = re.match(r"(\d+) module", str(r.get("Modules/Courses") or ""))
        if not modules or int(modules[1]) < 2:
            continue
        found = _names(r["title"])
        if len(found) == 1:
            out.append({"skill": found.pop(), "hours": int(m[1]), "level": (r.get("Level") or "").replace(" level", ""),
                        "title": r["title"], "organization": r.get("Organization") or "", "url": r["URL"]})
    return pd.DataFrame(out).drop_duplicates("url").sort_values(["skill", "url"]).reset_index(drop=True)


def _median(x) -> int:
    return max(1, int(float(pd.Series(list(x)).median()) + 0.5))


def build(courses: pd.DataFrame, category: dict[str, str]) -> dict:
    courses = courses.assign(category=courses["skill"].map(category))
    by_cat = {c: g["hours"] for c, g in courses.groupby("category") if c != "other"}
    pooled = _median(courses["hours"])
    by_category, category_source = {}, {}
    for c in sorted(set(category.values()) - {"other"}):
        x = by_cat.get(c, [])
        enough = len(x) >= MIN_COURSES
        by_category[c] = _median(x) if enough else pooled
        category_source[c] = {"basis": "category_median" if enough else "all_courses_median", "n_courses": int(len(x))}
    by_skill, skill_source = {}, {}
    for s, g in courses.groupby("skill"):
        beginner = g[g["level"] == "Beginner"]
        for basis, x in (("beginner_courses", beginner), ("all_level_courses", g)):
            if len(x) >= MIN_COURSES:
                q = x["hours"].quantile([.25, .75])
                by_skill[s] = _median(x["hours"])
                skill_source[s] = {"basis": basis, "n_courses": int(len(x)), "q1": float(q[.25]), "q3": float(q[.75])}
                break
    return {
        "schema_version": "2.0", "cost_version": "learning_hours.v2", "status": "sourced_course_durations_pending_team_review",
        "unit": "hours",
        "note": "Số giờ = trung vị thời lượng công bố của các khóa học Coursera có tên nêu đúng một kỹ năng. Kỹ năng có dưới 3 khóa "
                "dùng trung vị của nhóm kỹ năng. Đây là độ dài điển hình của một khóa nhập môn, KHÔNG phải thời gian để thành thạo.",
        "source": SOURCE, "min_courses": MIN_COURSES, "n_courses": int(len(courses)), "all_courses_median": pooled,
        "by_category": by_category, "by_skill": by_skill,
        "category_source": category_source, "skill_source": skill_source,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--raw", type=Path, help="JSON list of dataset rows; rebuilds the course table first")
    a = p.parse_args(argv)
    if a.raw:
        select_courses(json.loads(a.raw.read_text(encoding="utf-8"))).to_csv(COURSES, index=False)
    skills = json.loads(DICTIONARY.read_text(encoding="utf-8"))["skills"]
    data = build(pd.read_csv(COURSES, keep_default_na=False), {s["canonical_name"]: s["category"] for s in skills})
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{data['n_courses']} courses, {len(data['by_skill'])} skills with their own hours",
          Counter(v["basis"] for v in data["skill_source"].values()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
