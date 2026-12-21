"""Hosted profile reader: what is sent, what is accepted back, and the fallback. No network."""
from __future__ import annotations

import json

import httpx
import pytest

from src.skillgap import profile_llm as L

SKILLS = ["Python", "SQL", "Docker", "Linux"]
ROLES = {"Backend", "Data Engineer"}


def _server(answer, seen=None, status=200, finish="STOP"):
    def handle(req: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(req)
        body = answer if isinstance(answer, str) else json.dumps(answer)
        return httpx.Response(status, json={"candidates": [{"finishReason": finish, "content": {"parts": [{"text": body}]}}]})
    return httpx.MockTransport(handle)


def _skill(name, status="have", quote=None):
    return {"name": name, "status": status, "quote": quote or name}


def test_answer_is_checked_against_dictionary_text_and_limits() -> None:
    answer = {"skills": [_skill("python"), _skill("Rust"), _skill("Docker"), _skill("SQL", "maybe", "truy vấn  dữ liệu"),
                         _skill("Linux", "expert"), _skill("Python", "learn")],
              "role": "Astronaut", "hours_per_week": 90, "weeks": 4}
    p = L.read_profile("Em biết Python, linux, Rust, truy vấn dữ liệu", ROLES, SKILLS, "k", _server(answer))
    assert p == {"skills": ["Python"], "learn": [], "excluded": [], "maybe": ["SQL"],  # Docker: quote not in the text
                 "role": None, "hours_per_week": None, "weeks": 4}


def test_personal_data_is_masked_and_key_stays_out_of_the_url() -> None:
    seen: list[httpx.Request] = []
    L.read_profile("Python 3 năm, a.b@example.com, 0912 345 678, +84-912-345-678, https://github.com/abc, 2022-2024",
                   ROLES, SKILLS, "secret", _server({"skills": [], "role": None, "hours_per_week": None, "weeks": None}, seen))
    sent = json.loads(seen[0].content)["contents"][0]["parts"][0]["text"]
    assert sent == "Python 3 năm, [email], [phone], [phone], [link] 2022-2024"
    assert "secret" not in str(seen[0].url) and seen[0].headers["x-goog-api-key"] == "secret"


@pytest.mark.parametrize("server", [
    _server({}, status=429), _server("not json"), _server([1]), _server({"skills": []}, finish="SAFETY"),
    httpx.MockTransport(lambda r: httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}})),
])
def test_every_failure_is_a_reader_error(server) -> None:
    with pytest.raises(L.ReaderError):
        L.read_profile("Python", ROLES, SKILLS, "k", server)


def test_timeout_is_a_reader_error() -> None:
    def boom(req):
        raise httpx.ReadTimeout("slow")
    with pytest.raises(L.ReaderError, match="ReadTimeout"):
        L.read_profile("Python", ROLES, SKILLS, "k", httpx.MockTransport(boom))


def test_overloaded_model_is_retried_once_on_the_backup_but_a_bad_key_is_not() -> None:
    urls = []

    def handle(req):
        urls.append(str(req.url))
        if L.DEFAULT_MODEL in urls[-1]:
            return httpx.Response(503)
        return _server({"skills": [_skill("Python")], "role": None, "hours_per_week": None, "weeks": None}).handle_request(req)
    assert L.read_profile("Python", ROLES, SKILLS, "k", httpx.MockTransport(handle))["skills"] == ["Python"]
    assert len(urls) == 2 and L.BACKUP_MODEL in urls[1]
    urls.clear()
    with pytest.raises(L.ReaderError, match="HTTP 400"):
        L.read_profile("Python", ROLES, SKILLS, "k", httpx.MockTransport(lambda r: urls.append(1) or httpx.Response(400)))
    assert len(urls) == 1
