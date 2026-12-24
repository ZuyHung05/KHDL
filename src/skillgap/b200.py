"""Nhãn người của Nguyễn Duy Hưng trên 200 JD, gán độc lập (không xem gợi ý của từ điển).

Khác lần gán trên /check: người gán đọc cả tin và tự ghi kỹ năng, nên recall tính trên toàn bộ kỹ năng
người gán nhận, không chỉ trong danh sách ứng viên. 200 JD này không trùng 52 JD đã dùng khi sửa từ điển 0.3.0.
Không trùng JD nào với người gán khác, nên không đo được độ đồng thuận giữa hai người.

    python -m src.skillgap.b200   -> reports/mining/b200_metrics.json
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd

from ..mining.loader import DEFAULT_DATASET, DEFAULT_DICTIONARY, ROOT, load_skill_dictionary
from ..mining.role_eval import evaluate_role_predictions
from . import labeling
from .check import wilson
from .llm_annotator import sha256

LABELS_PATH = labeling.LABEL_DIR / "b200_labels.jsonl"
METRICS_PATH = ROOT / "reports/mining/b200_metrics.json"
SEED = 4930


def load(path: Path = LABELS_PATH) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def evaluate(df: pd.DataFrame, labels: list[dict[str, Any]], *, dictionary_path: Path = DEFAULT_DICTIONARY,
             n_boot: int = 2000, seed: int = SEED) -> dict[str, Any]:
    rows = df.assign(jd_id=df["jd_id"].astype(str)).drop_duplicates("jd_id").set_index("jd_id")
    data, *_ = load_skill_dictionary(dictionary_path)
    vocab = {s["canonical_name"] for s in data["skills"]}
    found = [r for r in labels if r["jd_id"] in rows.index]
    off_vocab = Counter(s for r in found for s in r["skills"] if s not in vocab)
    gold = {r["jd_id"]: {"skills": set(r["skills"]) & vocab, "uncertain": set()} for r in found}
    sc = labeling.score_extractors(gold, rows, {j: "test" for j in gold}, dictionary_path=dictionary_path,
                                   n_boot=n_boot, seed=seed)
    ex, _ = labeling.build_extractors(dictionary_path)
    exact = sum(ex["proposed"](labeling.jd_text(rows.loc[j])) == g["skills"] for j, g in gold.items())

    # nghề: luật đọc tiêu đề so với nghề người gán; 'unknown' của luật tính là sai
    pred = {r["jd_id"]: str(rows.loc[r["jd_id"], "primary_role"]) for r in found}
    assigned = [r for r in found if pred[r["jd_id"]] not in labeling.NON_ROLES]
    ok = sum(pred[r["jd_id"]] == r["role"] for r in assigned)
    m03 = evaluate_role_predictions(pd.DataFrame(
        [{"jd_id": r["jd_id"], "manual_role": r["role"], "primary_role": pred[r["jd_id"]]} for r in found]))
    return {
        "annotator": "nguyen_duy_hung", "suggestions_shown": False,
        "jds": len(labels), "jds_found": len(found), "skills_labeled": sum(len(g["skills"]) for g in gold.values()),
        "skills_outside_dictionary": dict(off_vocab), "other_skills": sum(len(r["other_skills"]) for r in found),
        "text_sha256": {r["jd_id"]: sha256(labeling.jd_text(rows.loc[r["jd_id"]])) for r in found},
        "skills": {"methods": sc["per_method"]["test"]["methods"], "bootstrap_ci95_f1": sc["bootstrap_ci95_f1"],
                   "bootstrap_ci95_f1_diff": sc["bootstrap_ci95_f1_diff"], "verdict": sc["verdict"],
                   "jds_equal_to_proposed": exact},
        "roles": {"n": len(found), "rule_unknown": len(found) - len(assigned),
                  "assigned": len(assigned), "assigned_correct": ok,
                  "assigned_accuracy": round(ok / len(assigned), 3) if assigned else None,
                  "assigned_accuracy_ci95": wilson(ok, len(assigned)),
                  "overall_accuracy": m03.get("accuracy"), "macro_f1": m03.get("macro_f1"),
                  "unknown_by_true_role": dict(Counter(r["role"] for r in found if pred[r["jd_id"]] in labeling.NON_ROLES)
                                               .most_common()),
                  "wrong_role": [{"rule": pred[r["jd_id"]], "human": r["role"], "jd_id": r["jd_id"]}
                                 for r in assigned if pred[r["jd_id"]] != r["role"]]},
        "caveat": "Một người gán, không xem gợi ý; không có người gán thứ hai trên cùng JD. Cách chọn 200 JD do người gán quyết định "
                  "nên phân bố nghề không đại diện cho kho; macro-F1 gán nghề phụ thuộc phân bố này.",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", type=Path, default=DEFAULT_DATASET)
    args = ap.parse_args(argv)
    res = evaluate(labeling._load_df(args.input), load())
    METRICS_PATH.parent.mkdir(parents=True, exist_ok=True)
    METRICS_PATH.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    for m, v in res["skills"]["methods"].items():
        print(f"  {m:9s} P={v['precision']:.3f} R={v['recall']:.3f} F1={v['f1']:.3f} CI {res['skills']['bootstrap_ci95_f1'][m]}")
    r = res["roles"]
    print(f"  nghề: luật gán {r['assigned']}/{r['n']}, đúng {r['assigned_correct']} ({r['assigned_accuracy']}), "
          f"macro-F1 cả unknown {r['macro_f1']}")
    print(f"-> {METRICS_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
