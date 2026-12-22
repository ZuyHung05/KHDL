"""Độ nhạy: bỏ các kỹ năng chỉ xuất hiện ở phần phúc lợi rồi chạy lại các thí nghiệm chính.
    python reports/final/benefits.py        -> reports/final/gen/benefits.json
"""
from __future__ import annotations
import json, re, sys
from multiprocessing import Pool
from pathlib import Path
import pandas as pd
sys.path[:0] = [".", "reports/final"]
from src.preparation.skill_dictionary import extract
OUT = Path("reports/final/gen")

def names(text): return {m["canonical_name"] for m in extract(text)}

def lines(benefits):
    """Danh sách dòng phúc lợi: cột này là JSON hoặc văn bản thường, tuỳ nguồn."""
    try: v = json.loads(benefits)
    except ValueError: v = None
    v = v if isinstance(v, list) else re.split(r"[\n\r]+", benefits)
    return [b for b in (re.sub(r"\s+", " ", str(b)).strip(" -•*") for b in v) if len(b) >= 4]

def split(row):
    """(kỹ năng của cả tin, kỹ năng còn lại sau khi xoá các dòng phúc lợi, số dòng phúc lợi, số dòng tìm thấy)"""
    text, benefits = row
    items = lines(benefits)
    body, found = text, 0
    for b in sorted(set(items), key=len, reverse=True):
        body, k = re.subn(r"\s+".join(map(re.escape, b.split())), "\n", body); found += k > 0
    full = names(text)
    return sorted(full), sorted(full & names(body)) if found else sorted(full), len(set(items)), found

def table():
    f = OUT / "cache_benefits.json"
    if f.exists(): return json.loads(f.read_text())
    d = pd.read_csv("datasets/eligible_jds.csv", dtype=str, usecols=["jd_id", "jd_text", "benefits"]).fillna("")
    with Pool(6) as p: r = p.map(split, list(zip(d.jd_text, d.benefits)), chunksize=100)
    out = dict(zip(d.jd_id, r)); f.write_text(json.dumps(out, ensure_ascii=False)); return out

def corpus():
    """(ngữ cảnh, dữ liệu gốc, dữ liệu đã bỏ kỹ năng chỉ có ở phúc lợi)"""
    import analysis as A
    ctx = A.load_context(); df = ctx.df.copy(); t = table()
    lost = {i: set(v[0]) - set(v[1]) for i, v in t.items()}
    new = df.copy()
    new["skill_list"] = [[s for s in xs if s not in lost[str(i)]] for i, xs in zip(df.jd_id, df.skill_list)]
    new["extracted_skill_count"] = new.skill_list.map(len)
    return A, ctx, df, new

def main(part):
    A, ctx, df, new = corpus()
    if part == "cover":
        S = {"Java", "SQL", "Git"}
        def cov(d):
            r = [set(x) for x, q in zip(d.skill_list, d.primary_role) if q == "Backend" and len(x)]
            return {"n": len(r), "coverage": sum(len(S & x) / len(x) for x in r) / len(r)}
        a, b = df.skill_list.map(len), new.skill_list.map(len)
        v = {"jds_changed": int((a != b).sum()), "pairs": [int(a.sum()), int(b.sum())], "zero": [int((a == 0).sum()), int((b == 0).sum())],
             "with_benefits": sum(x[2] > 0 for x in table().values()), "backend": [cov(df), cov(new)]}
    else:
        v = {"h2": A.h2, "next": lambda d, c: A.next_skill(d), "h3": A.h3}[part](new, ctx)
    (OUT / f"cache_benefits_{part}.json").write_text(json.dumps(v, default=float)); print(part, "xong", flush=True)
    if part == "cover": print(json.dumps(v))

if __name__ == "__main__": main(sys.argv[1])
