"""Free-text profile reader: intent, role and time, on sentences written the way students write."""
from __future__ import annotations

import pytest

from src.skillgap.profile_text import _ROLES, parse_profile

ROLES = {name for name, _ in _ROLES}


@pytest.mark.parametrize("text, skills, learn, excluded, role, hours, weeks", [
    ("Mình là sinh viên năm 3, đã học Java, SQL và Git, muốn làm backend. Mỗi tuần rảnh 6 giờ, trong 4 tuần.",
     ["Java", "SQL", "Git"], [], [], "Backend", 6, 4),
    ("Em biết Python với Pandas, muốn học thêm Power BI để theo data analyst. 2 tiếng mỗi ngày trong 2 tháng",
     ["Python", "Pandas"], ["Power BI"], [], "Data Analyst/BI", 14, 8),
    ("Tôi chưa biết Docker, Kubernetes nhưng đã dùng Linux", ["Linux"], [], ["Docker", "Kubernetes"], None, None, None),
    ("Biết React, Docker thì chưa biết", ["React"], [], ["Docker"], None, None, None),
    ("Từng làm frontend với React, giờ muốn chuyển hướng devops, 10h/tuần", ["React"], [], [], "DevOps/SRE", 10, None),
    ("I know JavaScript and React. I want to learn TypeScript. Target: frontend, 8 hours a week for 6 weeks",
     ["JavaScript", "React"], ["TypeScript"], [], "Frontend", 8, 6),
    ("KỸ NĂNG\n- Ngôn ngữ lập trình: Java, C++\n- CSDL: MySQL\nVị trí ứng tuyển: Fullstack Developer",
     ["Java", "C++", "MySQL"], [], [], "Fullstack", None, None),
    ("Đã học SQL cơ bản, muốn học SQL nâng cao", ["SQL"], [], [], None, None, None),
    ("Tôi dùng js, react được 2 năm, muốn đổi qua làm mobile", ["JavaScript", "React"], [], [], "Mobile", None, None),
    ("Chưa biết gì cả, muốn làm tester", [], [], [], "QA/Testing", None, None),
    ("Mình thích chơi đàn", [], [], [], None, None, None),
    ("", [], [], [], None, None, None),
])
def test_parse_profile(text, skills, learn, excluded, role, hours, weeks) -> None:
    p = parse_profile(text, ROLES)
    assert sorted(p["skills"]) == sorted(skills)
    assert sorted(p["learn"]) == sorted(learn)
    assert sorted(p["excluded"]) == sorted(excluded)
    assert (p["role"], p["hours_per_week"], p["weeks"]) == (role, hours, weeks)


def test_role_must_exist_in_corpus_and_time_stays_in_form_limits() -> None:
    assert parse_profile("muốn làm backend", {"Frontend"})["role"] is None
    assert parse_profile("90 giờ mỗi tuần", ROLES)["hours_per_week"] is None
