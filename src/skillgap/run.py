"""CLI runner for Person 4 Tasks 1-3 (Multi-role Fit, Skill Gap, What-if).

Mirrors src/mining/run.py: one entrypoint, immutable JSON artifacts under an out-dir
(default reports/skillgap/), offline-tested helpers. Task 4 (dashboard) reads these
artifacts rather than recomputing the full corpus.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from ..mining.loader import DEFAULT_DATASET, DEFAULT_DICTIONARY, DEFAULT_TAXONOMY
from .context import load_context
from .dashboard import render_dashboard, render_html_dashboard, render_report
from .family_fit import fit_families, fit_user_families
from .gap import compute_skill_gap
from .whatif import simulate_whatif

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / "reports/skillgap"


def _write_json(out_dir: Path, name: str, payload: Any) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / name
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def run_pipeline(
    *,
    input_csv: Path = DEFAULT_DATASET,
    dictionary_path: Path = DEFAULT_DICTIONARY,
    taxonomy_path: Path = DEFAULT_TAXONOMY,
    demo_user_skills: list[str] | None = None,
    demo_add_skills: list[str] | None = None,
    demo_role: str = "Backend",
    min_jds: int = 30,
    out_dir: Path = DEFAULT_OUT,
) -> dict[str, Any]:
    """Execute Person 4 Tasks 1-3 and write JSON artifacts for the dashboard."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    ctx = load_context(
        input_csv=input_csv,
        dictionary_path=dictionary_path,
        taxonomy_path=taxonomy_path,
        min_jds=min_jds,
    )
    df = ctx.df
    profiles = ctx.profiles
    alias_lookup = ctx.alias_lookup
    taxonomy = ctx.taxonomy

    user = demo_user_skills if demo_user_skills is not None else ["Python", "SQL", "Git"]
    to_add = demo_add_skills if demo_add_skills is not None else ["Docker", "PostgreSQL"]

    # Task 1: multi-role fit across the four families.
    family_overview = fit_families(df, profiles, taxonomy, min_jds=min_jds)
    user_families = fit_user_families(user, df, profiles, alias_lookup, taxonomy, min_jds=min_jds)
    _write_json(out_dir, "t1_family_fit.json", {
        "overview": family_overview,
        "user_families": user_families,
        "demo_user_skills": user,
    })

    # Task 2: skill gap for the demo role + one family.
    gap_role = compute_skill_gap(user, demo_role, df, profiles, alias_lookup, taxonomy, target_kind="role", min_jds=min_jds)
    gap_family = compute_skill_gap(user, "Data & AI", df, profiles, alias_lookup, taxonomy, target_kind="family", min_jds=min_jds)
    _write_json(out_dir, "t2_skill_gap.json", {"role": gap_role, "family": gap_family, "demo_target_role": demo_role})

    # Task 3: what-if on the same role/cohort.
    whatif = simulate_whatif(user, to_add, demo_role, df, alias_lookup, taxonomy, target_kind="role", min_jds=min_jds)
    _write_json(out_dir, "t3_whatif.json", {"result": whatif, "demo_add_skills": to_add, "demo_target_role": demo_role})

    # Task 4: dashboard reads the artifacts above (+ evidence report + self-contained HTML).
    charts = render_dashboard(out_dir, user, demo_role)
    report = render_report(out_dir, user, demo_role, charts)
    html_dash = render_html_dashboard(out_dir, user, demo_role, charts)

    return {
        "out_dir": str(out_dir),
        "total_jds": len(df),
        "jds_with_skills": int((df["extracted_skill_count"] > 0).sum()),
        "min_jds": min_jds,
        "families_sufficient": sorted(family_overview.get("sufficient_families", [])),
        "demo_role": demo_role,
        "demo_user_skills": user,
        "whatif_gain": whatif.get("marginal_gain"),
        "task_1_file": "t1_family_fit.json",
        "task_2_file": "t2_skill_gap.json",
        "task_3_file": "t3_whatif.json",
        "dashboard_charts": [c.name for c in charts],
        "dashboard_html": html_dash.name,
        "report_file": report.name,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--dictionary", type=Path, default=DEFAULT_DICTIONARY)
    parser.add_argument("--taxonomy", type=Path, default=DEFAULT_TAXONOMY)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--min-jds", type=int, default=30)
    parser.add_argument("--demo-role", type=str, default="Backend")
    parser.add_argument("--demo-skills", default="Python;SQL;Git", help="User skills for demo, ';'-separated")
    parser.add_argument("--demo-add", default="Docker;PostgreSQL", help="Skills to add in what-if, ';'-separated")
    args = parser.parse_args(argv)

    summary = run_pipeline(
        input_csv=args.input,
        dictionary_path=args.dictionary,
        taxonomy_path=args.taxonomy,
        demo_user_skills=[s.strip() for s in args.demo_skills.split(";") if s.strip()],
        demo_add_skills=[s.strip() for s in args.demo_add.split(";") if s.strip()],
        demo_role=args.demo_role,
        min_jds=args.min_jds,
        out_dir=args.out_dir,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
