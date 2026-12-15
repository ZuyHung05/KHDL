"""Public dataset import: salary parsing, IT filter, schema mapping and de-duplication."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from src.preparation import import_public_jd as I
from src.preparation.schema_v2 import content_hash


@pytest.mark.parametrize("text,lo,hi,unit,status", [
    ("10.000.000 - 15.000.000 VND", 10.0, 15.0, "million_vnd", "parsed"),
    ("26 - 36 triệu", 26.0, 36.0, "million_vnd", "parsed"),
    ("12 - 25M VND/month", 12.0, 25.0, "million_vnd", "parsed"),
    ("Tới 20 triệu", None, 20.0, "million_vnd", "parsed"),
    ("Trên 15 triệu", 15.0, None, "million_vnd", "parsed"),
    ("4000 usd", 4000.0, 4000.0, "usd", "parsed"),
    ("800.000.000 - 900.000.000 VND", 800.0, 900.0, "million_vnd", "outlier"),
    ("Thỏa thuận", None, None, "", "not_disclosed"),
    ("Đang cập nhật", None, None, "", "not_disclosed"),
    ("hấp dẫn", None, None, "", "unparsed"),
])
def test_parse_salary(text, lo, hi, unit, status) -> None:
    r = I.parse_salary(text)
    assert (r["salary_min"], r["salary_max"], r["salary_unit"], r["salary_status"]) == (lo, hi, unit, status)


def test_tinix_filter_and_mapping(tmp_path: Path) -> None:
    p = tmp_path / "t.parquet"
    pd.DataFrame([
        {"id": 1, "job_title": "Backend Developer", "company_name": "A", "salary": "20 - 30 triệu", "location": "Hà Nội",
         "job_industry": "IT Phần mềm", "job_description": "Build APIs", "requirements": "Python, SQL", "benefits": "", "year": 2025},
        {"id": 2, "job_title": "Kế toán", "company_name": "B", "salary": "10 triệu", "location": "Hà Nội",
         "job_industry": "Kế toán / Kiểm toán", "job_description": "x", "requirements": "y", "benefits": "", "year": 2025},
    ]).to_parquet(p)
    recs, market = I.load_tinix(p)
    assert [r["record_id"] for r in recs] == ["tinix:1"]
    assert recs[0]["old_content"] == "full_jd" and recs[0]["source_url"] == ""
    assert market[0]["posted_year"] == 2025 and market[0]["salary_max"] == 30.0


def test_vietjobs_zero_salary_is_not_disclosed(tmp_path: Path) -> None:
    p = tmp_path / "v.csv"
    pd.DataFrame([{"job_title": "Tester", "location": "hà nội", "country": "Việt Nam", "description": "test apps",
                   "requirements_text": "Selenium", "benefits": "", "salary": "0.0 triệu", "category": I.VIETJOBS_IT,
                   "salary_min": 0, "salary_max": 0}]).to_csv(p, index=False)
    recs, market = I.load_vietjobs(p)
    assert recs[0]["old_geography"] == "vietnam"
    assert market[0]["salary_status"] == "not_disclosed" and market[0]["salary_min"] is None


def test_dedupe_against_base_and_batch() -> None:
    a = {"record_id": "tinix:1", "duties": "d", "requirements": "r"}
    b = {"record_id": "tinix:2", "duties": "d", "requirements": "r"}        # same text as a
    c = {"record_id": "vietjobs:x", "duties": "old", "requirements": "jd"}  # already in the shared CSV
    kept, stats = I.dedupe([a, b, c], {content_hash("old", "jd")})
    assert [r["record_id"] for r in kept] == ["tinix:1"]
    assert stats == {"in_base": 1, "within_batch": 1, "no_text": 0}
