"""Compare the rules and the hosted LLM on sentences with a known answer.

    python scripts/check_profile_reader.py [cases.jsonl]

The default file holds a few sentences written while building the reader. It is a development check, not an
evaluation: figures for the report need sentences and answers written by people who did not build it.
Each line: {"text", "skills", "learn", "excluded", "role", "hours_per_week", "weeks"}; "maybe" is optional.
"""
from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.preparation.skill_dictionary import DEFAULT  # noqa: E402
from src.skillgap import profile_llm  # noqa: E402
from src.skillgap.profile_text import _ROLES, parse_profile  # noqa: E402

LISTS, VALUES = ("skills", "learn", "excluded"), ("role", "hours_per_week", "weeks")


def wrong(got: dict, want: dict) -> list[str]:
    bad = [f"{f}: {sorted(got[f])} ≠ {sorted(want[f])}" for f in LISTS if set(got[f]) != set(want[f])]
    if "maybe" in want and set(got["maybe"]) != set(want["maybe"]):
        bad.append(f"maybe: {sorted(got['maybe'])} ≠ {sorted(want['maybe'])}")
    return bad + [f"{f}: {got[f]} ≠ {want[f]}" for f in VALUES if got[f] != want[f]]


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "tests" / "skillgap" / "profile_cases_dev.jsonl"
    cases = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    roles = {n for n, _ in _ROLES}
    skills = [s["canonical_name"] for s in json.loads(Path(DEFAULT).read_text(encoding="utf-8"))["skills"]]
    key = profile_llm.api_key()
    if not key:
        print(f"{profile_llm.KEY_VAR} is not set: rules only")
    def ask(i: int) -> tuple[dict | None, str, float]:
        t0 = time.time()
        try:
            return profile_llm.read_profile(cases[i]["text"], roles, skills, key), "", time.time() - t0
        except profile_llm.ReaderError as e:
            return None, str(e), time.time() - t0

    answers: dict[int, tuple[dict | None, str, float]] = {}
    if key:  # free tier: about 15 requests a minute, so a long file goes out in batches
        for start in range(0, len(cases), 12):
            if start:
                time.sleep(61)
            batch = range(start, min(start + 12, len(cases)))
            with ThreadPoolExecutor(3) as pool:
                answers.update(zip(batch, pool.map(ask, batch)))

    right, failed = {"rules": 0, "llm": 0}, 0
    for i, c in enumerate(cases):
        print(f"\n{c['text']}")
        bad = wrong(parse_profile(c["text"], roles), c)
        right["rules"] += not bad
        print(f"  rules  {' | '.join(bad) or 'ok'}")
        if key:
            got, problem, took = answers[i]
            bad = [f"call failed: {problem}"] if got is None else wrong(got, c)
            failed += got is None
            right["llm"] += not bad
            print(f"  llm    {' | '.join(bad) or 'ok'}  ({took:.1f}s)")
    print(f"\nfully right: rules {right['rules']}/{len(cases)}" + (f", llm {right['llm']}/{len(cases)} ({failed} calls failed)" if key else ""))


if __name__ == "__main__":
    main()
