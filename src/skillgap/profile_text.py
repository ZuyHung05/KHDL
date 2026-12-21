"""Read a self-description or a pasted CV into the structured profile the API works with.

Rules only, no LLM and no network (``profile_llm`` reads complex sentences and falls back here): skills come from the same versioned dictionary extractor that reads
the job ads, so "what the user has" and "what the ad asks for" are recognised the same way. On top of it:

* intent  — a skill after "muốn học / định học" is a plan, after "chưa biết / không biết" is left out,
            anything else counts as known (known > planned > left out when a skill appears twice);
* role    — a role named after a goal phrase ("muốn làm", "hướng", "ứng tuyển"...) wins over any other;
* time    — "6 giờ mỗi tuần", "2 giờ mỗi ngày", "trong 4 tuần", "3 tháng".

The result only pre-fills the form: the user sees and edits every value. Nothing is stored.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

from ..preparation.skill_dictionary import DEFAULT as DEFAULT_DICTIONARY, extract

MAX_CHARS = 20_000

_NOT = (r"(?:chưa|không|ko|chẳng)\s+(?:\w+\s+){0,2}?(?:biết|học|dùng|làm|rành|có kinh nghiệm|có kiến thức|tiếp xúc|sử dụng)"
        r"|(?:don'?t|do not|never|haven'?t|have not)\s+(?:\w+\s+){0,2}?(?:know|used?|learn(?:ed|t)?)|no experience")
_WANT = (r"(?:muốn|định|dự định|sẽ|cần|tính|sắp|đang định|mong)\s+(?:\w+\s+){0,2}?(?:học|tìm hiểu|bổ sung|nâng cao)"
         r"|(?:want|plan|going|hope|like)\s+to\s+(?:learn|study|pick up)")
_HAVE = (r"biết|thành thạo|từng|đã|có kinh nghiệm|có kiến thức|quen|nắm|sử dụng|dùng|làm việc với"
         r"|know|used|experienced?|proficient|familiar|skilled")
_MARK = re.compile(rf"(?P<no>\b(?:{_NOT}))|(?P<want>\b(?:{_WANT}))|(?P<have>\b(?:{_HAVE})\b)", re.I)
_CLAUSE = re.compile(r"[\n;!?]|\.(?=\s|$)|\b(?:nhưng|tuy nhiên|còn lại|but|however)\b", re.I)
_TRAILING_NOT = re.compile(r"\s*(?:thì\s+|là\s+)?(?:(?:mình|tôi|em|t)\s+)?(?:vẫn\s+|còn\s+)?(?:chưa|không|ko)\s+"
                           r"(?:biết|học|dùng|làm|rành)", re.I)
_GOAL = re.compile(r"\b(?:muốn (?:làm|theo|thành|trở thành|xin|ứng tuyển|apply)|trở thành|hướng(?: tới| đến| theo)?|mục tiêu|"
                   r"ứng tuyển|apply|theo nghề|vị trí|định hướng|want to (?:be|become|work as)|target|looking for)\b", re.I)

# Order matters: the specific name is tried before the word it contains.
_ROLES: list[tuple[str, str]] = [
    ("Fullstack", r"full[\s-]?stack"),
    ("Backend", r"back[\s-]?end"),
    ("Frontend", r"front[\s-]?end"),
    ("Mobile", r"mobile|lập trình di động|android developer|ios developer"),
    ("Embedded", r"embedded|lập trình nhúng|kỹ sư nhúng|firmware"),
    ("UI/UX", r"ui\s*/?\s*ux|ux\s*/?\s*ui|thiết kế giao diện|product designer"),
    ("Data Engineer", r"data engineer|kỹ sư dữ liệu"),
    ("Data Scientist", r"data scientist|data science|khoa học dữ liệu"),
    ("AI/ML Engineer", r"(?:ai|ml|machine learning)(?:\s*/\s*ml)?\s*engineer|kỹ sư (?:ai|trí tuệ nhân tạo)|làm ai\b"),
    ("Data Analyst/BI", r"data analy(?:st|tics)|phân tích dữ liệu|bi analyst|business intelligence"),
    ("DevOps/SRE", r"devops|\bsre\b|site reliability"),
    ("Cloud", r"cloud engineer|kỹ sư cloud|cloud architect"),
    ("Cybersecurity", r"cyber\s?security|an ninh mạng|an toàn thông tin|bảo mật|pentest\w*|security engineer"),
    ("System/Network/IT Support", r"quản trị (?:mạng|hệ thống)|system admin\w*|network engineer|it support|helpdesk"),
    ("QA/Testing", r"\bqa\b|\bqc\b|tester|kiểm thử|testing engineer"),
    ("Business Analyst", r"business analyst|phân tích nghiệp vụ"),
    ("ERP/SAP", r"\berp\b|\bsap\b"),
]
_ROLE_RE = [(name, re.compile(p if p.startswith(r"\b") else rf"\b(?:{p})", re.I)) for name, p in _ROLES]

# Short forms people type about themselves; too ambiguous for job ads, so they are not dictionary aliases.
_SHORT = {"js": "JavaScript", "ts": "TypeScript", "py": "Python", "k8s": "Kubernetes", "postgres": "PostgreSQL", "vue": "Vue.js"}
_SHORT_RE = re.compile(r"(?<![\w.])(" + "|".join(_SHORT) + r")(?![\w.]*\w)", re.I)

_NUM = r"(\d{1,3})"
_PER_WEEK = re.compile(rf"{_NUM}\s*(?:h|giờ|tiếng|hours?)\s*(?:/|mỗi|một|1|per|a|trong)?\s*(?:tuần|week)"
                       rf"|(?:mỗi tuần|một tuần|1 tuần|weekly)\D{{0,25}}?{_NUM}\s*(?:h|giờ|tiếng|hours?)\b", re.I)
_PER_DAY = re.compile(rf"{_NUM}\s*(?:h|giờ|tiếng|hours?)\s*(?:/|mỗi|một|1|per|a)?\s*(?:ngày|day)"
                      rf"|(?:mỗi ngày|một ngày|1 ngày|daily)\D{{0,25}}?{_NUM}\s*(?:h|giờ|tiếng|hours?)\b", re.I)
_WEEKS = re.compile(rf"{_NUM}\s*(?:tuần|weeks?)\b", re.I)
_MONTHS = re.compile(rf"(?:trong|khoảng|còn|for|in|within)\s+(?:vòng\s+|khoảng\s+)?{_NUM}\s*(?:tháng|months?)\b", re.I)


def _first_number(m: re.Match[str]) -> int:
    return int(next(g for g in m.groups() if g))


def _intent(text: str, start: int, end: int) -> str:
    """Intent of the skill at ``text[start:end]``: the closest marker before it in the same clause."""
    lo = max([m.end() for m in _CLAUSE.finditer(text, 0, start)], default=0)
    if _TRAILING_NOT.match(text, end):  # "Docker thì chưa biết"
        return "no"
    marks = list(_MARK.finditer(text, lo, start))
    return marks[-1].lastgroup if marks else "have"


def _role(text: str, roles: set[str]) -> str | None:
    hits = [(m.start(), name) for name, rx in _ROLE_RE if name in roles for m in rx.finditer(text)]
    if not hits:
        return None
    for goal in _GOAL.finditer(text):
        near = [h for h in hits if goal.end() <= h[0] <= goal.end() + 60]
        if near:
            return min(near)[1]
    return min(hits)[1]


def _time(text: str) -> tuple[int | None, int | None]:
    hours = None
    if m := _PER_WEEK.search(text):
        hours = _first_number(m)
    elif m := _PER_DAY.search(text):
        hours = _first_number(m) * 7
    rest = _PER_WEEK.sub(" ", text)
    weeks = None
    if m := _WEEKS.search(rest):
        weeks = _first_number(m)
    elif m := _MONTHS.search(rest):
        weeks = _first_number(m) * 4
    ok = lambda v, hi: v if v and 1 <= v <= hi else None  # noqa: E731  same limits as the form
    return ok(hours, 60), ok(weeks, 52)


def parse_profile(text: str, roles: set[str], dictionary_path: Path = DEFAULT_DICTIONARY) -> dict[str, Any]:
    text = unicodedata.normalize("NFC", text or "")[:MAX_CHARS]
    found: dict[str, set[str]] = {}
    for hit in extract(text, field="profile", path=dictionary_path):
        found.setdefault(hit["canonical_name"], set()).add(_intent(text, hit["start"], hit["end"]))
    for m in _SHORT_RE.finditer(text):
        found.setdefault(_SHORT[m.group().lower()], set()).add(_intent(text, m.start(), m.end()))
    pick = lambda cond: [s for s, i in found.items() if cond(i)]  # noqa: E731  keeps order of appearance
    hours, weeks = _time(text)
    return {
        "skills": pick(lambda i: "have" in i),
        "learn": pick(lambda i: "have" not in i and "want" in i),
        "excluded": pick(lambda i: i == {"no"}),
        "maybe": [],
        "role": _role(text, roles),
        "hours_per_week": hours,
        "weeks": weeks,
    }
