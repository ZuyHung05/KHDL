"""Import IT postings from two public Vietnamese job datasets into the pipeline's Parquet schema.

Sources (downloaded by hand into data/inputs/public/, which is git-ignored):

* Tinix Vietnamese Job Descriptions — huggingface.co/datasets/tinixai/vietnamese-job-descriptions
  (CC BY-NC 4.0: coursework/research use with attribution, no commercial use). Has salary text and posting year.
* VietJobs (VinUniversity, LREC 2026) — huggingface.co/datasets/dinhieufam/VietJobs, MIT per the GitHub repo
  github.com/VinNLP/VietJobs. Postings July–October 2025 with salary_min/max (million VND).
  Its ``technical_skills`` column is pre-extracted by the authors and is NOT imported (our extractor runs on the text).

Steps
-----
``build``    filter IT postings by the source's own industry label, map them to the canonical import schema
             (record_id, source_id, title, duties, requirements, ...), drop exact duplicates by the project's
             content hash (within the batch and against the shared CSV), and write
             * a Parquet for ``python -m src.pipeline prepare`` (domain/geography/role are re-decided there), and
             * a side table of market fields (posting year, salary) keyed by ``jd_id`` — kept outside the shared
               CSV so the schema stays unchanged until the team agrees to extend it.
``finalize`` keep only side-table rows whose ``jd_id`` reached the shared CSV after the merge.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

import pandas as pd

from .schema_v2 import content_hash

TINIX_IT = re.compile(r"IT phần mềm|IT phần cứng|công nghệ thông tin|việc làm IT", re.I)
VIETJOBS_IT = "công_nghệ_thông_tin_kỹ_thuật_số"
MARKET_FIELDS = ["jd_id", "source_id", "posted_year", "posted_period", "salary_text",
                 "salary_min", "salary_max", "salary_unit", "salary_status"]
_NUM = r"(\d+(?:[.,]\d+)*)"


def _s(v) -> str:
    return "" if v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip().lower() in {"nan", "none"} else str(v).strip()


def _num(tok: str, unit: str) -> float:
    t = tok.strip()
    if unit == "vnd" and re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", t):
        return float(re.sub(r"[.,]", "", t))           # 10.000.000 VND
    return float(t.replace(",", "."))                   # 15.5 triệu, 4000 usd


def parse_salary(text: str) -> dict:
    """Parse a free-text salary into (min, max, unit). Unit is 'million_vnd' or 'usd'; no FX conversion.

    'Thoả thuận' / 'Đang cập nhật' / unparsable text -> status 'not_disclosed' or 'unparsed' (never a guessed number).
    """
    raw = _s(text)
    low = raw.lower()
    out = {"salary_text": raw, "salary_min": None, "salary_max": None, "salary_unit": "", "salary_status": "not_disclosed"}
    if not raw or re.search(r"thỏa thuận|thoả thuận|cạnh tranh|đang cập nhật|negotiable|competitive|thương lượng", low):
        return out
    if "usd" in low or "$" in low:
        unit, scale = "usd", 1.0
    elif re.search(r"triệu|tr\b|million|\d\s*m\b", low):
        unit, scale = "million_vnd", 1.0
    elif "vnd" in low or "đ" in low or re.search(r"\d{1,3}(?:[.,]\d{3}){2,}", low):
        unit, scale = "vnd", 1e-6
    else:
        out["salary_status"] = "unparsed"
        return out
    nums = [_num(m, unit) * scale for m in re.findall(_NUM, low)]
    if unit == "vnd" and nums and max(nums) < 1:          # "12 - 25 VND" style: already in millions
        nums = [x / scale for x in nums]
    nums = [x for x in nums if x > 0]
    if not nums:
        out["salary_status"] = "unparsed"
        return out
    lo = hi = None
    if re.search(r"^(tới|đến|up to|lên tới|lên đến)", low):
        hi = nums[0]
    elif re.search(r"^(trên|từ|from|over)", low) and len(nums) == 1:
        lo = nums[0]
    elif len(nums) >= 2:
        lo, hi = min(nums[:2]), max(nums[:2])
    else:
        lo = hi = nums[0]
    out.update(salary_min=round(lo, 2) if lo is not None else None, salary_max=round(hi, 2) if hi is not None else None,
               salary_unit="usd" if unit == "usd" else "million_vnd", salary_status="parsed")
    return _flag_outlier(out)


MAX_MONTHLY_MILLION_VND = 200   # above this a "monthly" figure is almost surely yearly or a typo


def _flag_outlier(out: dict) -> dict:
    if out["salary_unit"] == "million_vnd" and max(x or 0 for x in (out["salary_min"], out["salary_max"])) > MAX_MONTHLY_MILLION_VND:
        out["salary_status"] = "outlier"   # kept for audit, excluded from salary statistics
    return out


def _record(source: str, rid: str, title: str, company: str, location: str, duties: str, reqs: str,
            benefits: str, geography: str) -> dict:
    content = "full_jd" if duties and reqs else "partial_jd" if (duties or reqs) else "unverified"
    return {
        "record_id": f"{source}:{rid}", "source_id": source, "source_url": "", "title": title, "company": company,
        "location": location, "duties": duties, "requirements": reqs, "benefits": benefits,
        "parse_status": "structured", "old_domain": "it", "old_geography": geography, "old_content": content,
        "source_record_id": rid, "lineage_status": "unresolved", "member_count": 1,
    }


def load_tinix(path: Path) -> tuple[list[dict], list[dict]]:
    df = pd.read_parquet(path)
    df = df[df["job_industry"].astype(str).str.contains(TINIX_IT)]
    recs, market = [], []
    for r in df.itertuples(index=False):
        rec = _record("tinix", str(r.id), _s(r.job_title), _s(r.company_name), _s(r.location),
                      _s(r.job_description), _s(r.requirements), _s(r.benefits), "unknown")
        recs.append(rec)
        market.append({"jd_id": rec["record_id"], "source_id": "tinix", "posted_year": int(r.year) if _s(r.year) else None,
                       "posted_period": str(int(r.year)) if _s(r.year) else "", **parse_salary(r.salary)})
    return recs, market


def load_vietjobs(path: Path) -> tuple[list[dict], list[dict]]:
    df = pd.read_csv(path)
    df = df[df["category"] == VIETJOBS_IT]
    recs, market = [], []
    for r in df.itertuples(index=False):
        title, desc, reqs = _s(r.job_title), _s(r.description), _s(r.requirements_text)
        rid = hashlib.sha256(f"{title}\n{desc}\n{reqs}".encode()).hexdigest()[:16]   # dataset has no id column
        geo = "vietnam" if _s(r.country) == "Việt Nam" else "unknown"
        rec = _record("vietjobs", rid, title, "", _s(r.location), desc, reqs, _s(r.benefits), geo)
        recs.append(rec)
        lo, hi = pd.to_numeric(r.salary_min, errors="coerce"), pd.to_numeric(r.salary_max, errors="coerce")
        lo = lo if pd.notna(lo) and lo > 0 else float("nan")      # the dataset writes 0 for "not disclosed"
        hi = hi if pd.notna(hi) and hi > 0 else float("nan")
        has = pd.notna(lo) or pd.notna(hi)
        market.append({"jd_id": rec["record_id"], "source_id": "vietjobs", "posted_year": 2025,
                       "posted_period": "2025-07..2025-10", "salary_text": _s(r.salary),
                       "salary_min": float(lo) if pd.notna(lo) else None, "salary_max": float(hi) if pd.notna(hi) else None,
                       "salary_unit": "million_vnd" if has else "", "salary_status": "parsed" if has else "not_disclosed"})
        if has:
            market[-1] = _flag_outlier(market[-1])
    return recs, market


def dedupe(records: list[dict], base_hashes: set[str]) -> tuple[list[dict], dict[str, int]]:
    """Drop exact duplicates by the project's content hash; first occurrence wins (Tinix before VietJobs)."""
    seen, kept, stats = set(base_hashes), [], {"in_base": 0, "within_batch": 0, "no_text": 0}
    batch = set()
    for rec in records:
        h = content_hash(rec["duties"], rec["requirements"])
        if h is None:
            stats["no_text"] += 1
        elif h in seen:
            stats["in_base" if h in base_hashes else "within_batch"] += 1
        else:
            seen.add(h); batch.add(h); kept.append(rec)
    return kept, stats


def build(tinix: Path | None, vietjobs: Path | None, base: Path, out_parquet: Path, market_out: Path) -> dict:
    recs, market = [], []
    loaded = {}
    for name, path, fn in (("tinix", tinix, load_tinix), ("vietjobs", vietjobs, load_vietjobs)):
        if path:
            r, m = fn(path)
            loaded[name] = len(r)
            recs += r; market += m
    base_hashes = set()
    if base.is_file():
        base_hashes = set(pd.read_csv(base, usecols=["content_hash"])["content_hash"].dropna().astype(str))
    kept, stats = dedupe(recs, base_hashes)
    ids = {r["record_id"] for r in kept}
    out_parquet.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(kept).to_parquet(out_parquet, index=False)
    m = pd.DataFrame([x for x in market if x["jd_id"] in ids], columns=MARKET_FIELDS).drop_duplicates("jd_id")
    market_out.parent.mkdir(parents=True, exist_ok=True)
    m.to_csv(market_out, index=False, encoding="utf-8")
    return {"it_postings": loaded, "dropped_duplicates": stats, "written": len(kept),
            "salary_parsed": int((m["salary_status"] == "parsed").sum()), "out": str(out_parquet), "market": str(market_out)}


def finalize(market: Path, shared_csv: Path) -> dict:
    ids = set(pd.read_csv(shared_csv, usecols=["jd_id"])["jd_id"].astype(str))
    m = pd.read_csv(market)
    keep = m[m["jd_id"].astype(str).isin(ids)].drop_duplicates("jd_id")
    keep.to_csv(market, index=False, encoding="utf-8", quoting=csv.QUOTE_MINIMAL)
    return {"kept": len(keep), "dropped_not_eligible": len(m) - len(keep),
            "by_source": keep["source_id"].value_counts().to_dict(),
            "salary_parsed": int((keep["salary_status"] == "parsed").sum())}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--tinix", type=Path)
    b.add_argument("--vietjobs", type=Path)
    b.add_argument("--base", type=Path, default=Path("datasets/eligible_jds.csv"))
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--market-out", type=Path, default=Path("datasets/enrichment/market_fields.csv"))
    f = sub.add_parser("finalize")
    f.add_argument("--market", type=Path, default=Path("datasets/enrichment/market_fields.csv"))
    f.add_argument("--shared", type=Path, default=Path("datasets/eligible_jds.csv"))
    a = ap.parse_args()
    res = build(a.tinix, a.vietjobs, a.base, a.out, a.market_out) if a.cmd == "build" else finalize(a.market, a.shared)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
