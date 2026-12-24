"""Rút mẫu 200 JD cho bộ nhãn chuẩn "gold200" (nhãn do AI gán).

Mẫu phân tầng tỷ lệ thuận theo nguồn × (code có gán nghề hay không) × (code có trích được
kỹ năng hay không), nên mỗi JD đại diện cho số JD gần như bằng nhau và các tỷ lệ tính trên
mẫu ước lượng được cho cả kho. Loại các JD đã dùng trong ``batch.json``, vì từ điển 0.3.0
đã được chỉnh sau khi xem lỗi trên các JD đó.

Tệp ghi ra chỉ có jd_id và số thứ tự, không có nhãn của code.

    python -m src.skillgap.gold200_sample
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from ..mining.loader import DEFAULT_DATASET
from .labeling import BATCH_PATH, LABEL_DIR, load_batch

SAMPLE_PATH = LABEL_DIR / "gold200_sample.json"


def draw(df: pd.DataFrame, exclude: set[str], n: int = 200, seed: int = 4930) -> list[str]:
    pool = df[~df["jd_id"].isin(exclude)]
    key = (pool["source_id"] + "|" + (pool["primary_role"] == "unknown").astype(str)
           + "|" + (pool["skills"] == "").astype(str))
    quota = key.value_counts().sort_index() / len(pool) * n
    take = np.floor(quota).astype(int)
    # phần dư lớn nhất nhận thêm một JD cho tới khi đủ n
    for stratum in (quota - take).sort_values(ascending=False, kind="stable").index[: n - take.sum()]:
        take[stratum] += 1
    rng = np.random.default_rng(seed)
    picked: list[str] = []
    for stratum, k in take.items():
        picked += rng.choice(pool.loc[key == stratum, "jd_id"].to_numpy(), size=k, replace=False).tolist()
    rng.shuffle(picked)
    return picked


def main() -> None:
    df = pd.read_csv(DEFAULT_DATASET, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    used = set(load_batch(BATCH_PATH)["split"])
    ids = draw(df, used)
    SAMPLE_PATH.write_text(json.dumps(
        {"seed": 4930, "n": len(ids), "excluded_batch_jds": len(used),
         "strata": "source_id × role unknown × skills empty, proportional", "jd_ids": ids},
        ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Đã ghi {len(ids)} JD vào {SAMPLE_PATH}")


if __name__ == "__main__":
    main()
