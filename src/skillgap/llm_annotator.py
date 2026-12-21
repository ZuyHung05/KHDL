"""LLM-generated reference labels for H1 (skill extraction): the API-calling half.

The LLM reads exactly the text the extractors read (``labeling.jd_text``) and the
dictionary's canonical skill names, and answers with JSON: each skill it finds plus a
verbatim ``evidence_quote``. It never sees what keyword / alias / proposed extracted,
so the reference cannot copy the system it is used to score.

These are **nhãn tham chiếu do LLM tạo** (``annotation_origin = "llm"``), not ground
truth: F1 against them measures agreement with the LLM reference, not verified accuracy.

Raw answers go to an append-only ``llm_raw.jsonl``. A (jd_id, pass, prompt version,
model, text hash) that already has an ``ok`` record is never sent again, so a stopped
or failed run resumes where it left off and costs nothing twice. Transport errors and
rate limits are retried with backoff by the SDK (``SKILLGAP_LLM_MAX_RETRIES``); a JD
that still fails is logged as ``error`` and retried on the next run.

Credentials come only from ``SKILLGAP_LLM_API_KEY`` (environment, or a line in the
git-ignored ``.env.local``). The key and base URL are passed to the client explicitly,
so the SDK never falls back to other ``ANTHROPIC_*`` variables in the environment.

``python -m src.skillgap.llm_annotator --help``; then ``python -m src.skillgap.llm_reference``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

import pandas as pd

from ..mining.loader import DEFAULT_DATASET, DEFAULT_DICTIONARY, ROOT, load_skill_dictionary
from .labeling import LABEL_DIR, _load_df, jd_text, load_batch

PROMPT_VERSION = "h1-skill-v1"
RAW_PATH = LABEL_DIR / "llm_raw.jsonl"
ENV_FILE = ROOT / ".env.local"
KEY_VAR = "SKILLGAP_LLM_API_KEY"
DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_BASE_URL = "https://api.anthropic.com"
PASS_SEED = 4930  # vocabulary order of pass k is shuffled with PASS_SEED + k

SYSTEM_TEMPLATE = """You annotate Vietnamese IT job descriptions (JDs) for a research study on skill extraction. \
Your labels are compared with automatic extractors, so precision matters as much as recall.

Task: list every skill from the VOCABULARY that the JD requires, asks for, or names as preferred \
("nice to have", "ưu tiên"), and support each with a verbatim quote.

Rules (the same rules human annotators follow):
1. Mark a skill only when the JD mentions it, or an unambiguous abbreviation, spelling variant or \
Vietnamese equivalent of it. Ignore technology names that only describe the company or its products, \
not the job.
2. Do not infer. "React" does not imply JavaScript; "Data Analyst" does not imply SQL; "CI/CD" does \
not imply Git. Java is not JavaScript. Choose "Spring Boot" only if the JD says Spring Boot.
3. If you are not sure a skill is meant, leave it out.
4. canonical_skill must be copied exactly from the VOCABULARY.
5. evidence_quote must be an exact, contiguous substring of the JD (at most about 15 words) that \
contains the mention. Copy it character for character: no paraphrase, translation, typo fixes, \
added ellipses, or joining of separate passages.
6. Technical skills (tools, languages, frameworks, platforms, methods) that the JD asks for but \
that are not in the VOCABULARY go to other_skills, with their name as written and a verbatim quote. \
Do not put soft skills, degrees, foreign languages, years of experience or benefits there.
7. List each skill once. If nothing applies, return empty lists.

VOCABULARY (canonical name — category):
{vocabulary}"""

OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "jd_id": {"type": "string"},
        "skills": {"type": "array", "items": {
            "type": "object",
            "properties": {"canonical_skill": {"type": "string"}, "evidence_quote": {"type": "string"}},
            "required": ["canonical_skill", "evidence_quote"], "additionalProperties": False}},
        "other_skills": {"type": "array", "items": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "evidence_quote": {"type": "string"}},
            "required": ["name", "evidence_quote"], "additionalProperties": False}},
    },
    "required": ["jd_id", "skills", "other_skills"],
    "additionalProperties": False,
}


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class LLMConfig:
    model: str = DEFAULT_MODEL
    base_url: str = DEFAULT_BASE_URL
    effort: str = "medium"
    max_tokens: int = 16000
    max_retries: int = 4
    timeout: float = 300.0
    workers: int = 4

    @classmethod
    def from_env(cls) -> "LLMConfig":
        e = os.environ.get
        return cls(model=e("SKILLGAP_LLM_MODEL") or DEFAULT_MODEL,
                   base_url=e("SKILLGAP_LLM_BASE_URL") or DEFAULT_BASE_URL,
                   effort=e("SKILLGAP_LLM_EFFORT") or "medium",
                   max_tokens=int(e("SKILLGAP_LLM_MAX_TOKENS") or 16000),
                   max_retries=int(e("SKILLGAP_LLM_MAX_RETRIES") or 4),
                   timeout=float(e("SKILLGAP_LLM_TIMEOUT") or 300),
                   workers=int(e("SKILLGAP_LLM_WORKERS") or 4))


def read_api_key(env_file: Path = ENV_FILE, name: str = KEY_VAR) -> str | None:
    """The key ``name`` from the environment, else from ``.env.local``. Never logged."""
    key = os.environ.get(name, "").strip()
    if key:
        return key
    try:
        for line in env_file.read_text(encoding="utf-8").splitlines():
            var, sep, value = line.strip().partition("=")
            if sep and var.strip().removeprefix("export ").strip() == name:
                return value.strip().strip("'\"") or None
    except OSError:
        pass
    return None


def make_client(cfg: LLMConfig, api_key: str):
    import anthropic  # imported here so tests and evaluation never need the SDK

    # Explicit api_key and base_url: the SDK then reads no credential or URL from ANTHROPIC_*.
    return anthropic.Anthropic(api_key=api_key, base_url=cfg.base_url,
                               max_retries=cfg.max_retries, timeout=cfg.timeout)


# --------------------------------------------------------------------------- #
# Prompt
# --------------------------------------------------------------------------- #
def vocabulary(dictionary_path: Path = DEFAULT_DICTIONARY) -> list[tuple[str, str]]:
    _, _, meta, _ = load_skill_dictionary(dictionary_path)
    return sorted(((m["canonical_name"], m["category"]) for m in meta.values()), key=lambda x: x[0].casefold())


def system_prompt(vocab: list[tuple[str, str]], pass_no: int) -> str:
    """Pass 1 lists the vocabulary alphabetically; later passes use a seeded shuffle, so the
    two passes are not anchored on the same order."""
    items = list(vocab)
    if pass_no > 1:
        random.Random(PASS_SEED + pass_no).shuffle(items)
    return SYSTEM_TEMPLATE.format(vocabulary="\n".join(f"- {n} — {c}" for n, c in items))


def user_prompt(jd_id: str, text: str) -> str:
    return f"jd_id: {jd_id}\n\n<job_description>\n{text}\n</job_description>"


def build_request(cfg: LLMConfig, system: str, jd_id: str, text: str) -> dict[str, Any]:
    return {
        "model": cfg.model,
        "max_tokens": cfg.max_tokens,
        # the vocabulary block is identical for every JD of a pass: cache it
        "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        "messages": [{"role": "user", "content": user_prompt(jd_id, text)}],
        "output_config": {"effort": cfg.effort, "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
    }


# --------------------------------------------------------------------------- #
# Raw store (append-only, resumable)
# --------------------------------------------------------------------------- #
def run_key(jd_id: str, pass_no: int, model: str, text_hash: str, prompt_version: str = PROMPT_VERSION) -> str:
    return f"{jd_id}|{pass_no}|{prompt_version}|{model}|{text_hash}"


def load_raw(path: Path = RAW_PATH) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue  # a line cut by a crash mid-write; the JD is simply redone
    return out


def done_keys(records: Iterable[dict[str, Any]]) -> set[str]:
    return {r["key"] for r in records if r.get("status") == "ok"}


class RawWriter:
    def __init__(self, path: Path = RAW_PATH):
        self.path = path
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, rec: dict[str, Any]) -> None:
        line = json.dumps(rec, ensure_ascii=False) + "\n"
        with self._lock, self.path.open("a", encoding="utf-8") as fh:
            fh.write(line)
            fh.flush()


# --------------------------------------------------------------------------- #
# One call
# --------------------------------------------------------------------------- #
def _text_of(response: Any) -> str:
    return "".join(getattr(b, "text", "") for b in (response.content or []) if getattr(b, "type", "") == "text")


def _usage(response: Any) -> dict[str, int]:
    u = getattr(response, "usage", None)
    keys = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    return {k: int(getattr(u, k, 0) or 0) for k in keys} if u is not None else {}


def annotate_one(client: Any, cfg: LLMConfig, system: str, jd_id: str, text: str, pass_no: int) -> dict[str, Any]:
    """Call the model once; always returns a record (``status`` ok / error), never raises."""
    th = sha256(text)
    rec: dict[str, Any] = {
        "key": run_key(jd_id, pass_no, cfg.model, th), "jd_id": jd_id, "pass": pass_no,
        "prompt_version": PROMPT_VERSION, "prompt_sha256": sha256(system), "model": cfg.model,
        "effort": cfg.effort, "text_sha256": th, "annotation_origin": "llm",
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    t0 = time.monotonic()
    try:
        resp = client.messages.create(**build_request(cfg, system, jd_id, text))
    except Exception as exc:  # SDK has already retried what is retryable
        status = getattr(exc, "status_code", None)
        return {**rec, "status": "error", "error": f"{type(exc).__name__}" + (f" {status}" if status else ""),
                "seconds": round(time.monotonic() - t0, 2)}
    rec.update(served_model=getattr(resp, "model", cfg.model), stop_reason=getattr(resp, "stop_reason", None),
               request_id=getattr(resp, "_request_id", None), usage=_usage(resp),
               seconds=round(time.monotonic() - t0, 2))
    if rec["stop_reason"] != "end_turn":
        return {**rec, "status": "error", "error": f"stop_reason={rec['stop_reason']}"}
    raw = _text_of(resp)
    try:
        out = json.loads(raw)
    except ValueError:
        return {**rec, "status": "error", "error": "invalid_json", "raw_text": raw[:2000]}
    return {**rec, "status": "ok", "output": out}


# --------------------------------------------------------------------------- #
# Batch run
# --------------------------------------------------------------------------- #
def plan_jobs(texts: dict[str, str], passes: Iterable[int], model: str, already: set[str]) -> list[tuple[str, int]]:
    return [(j, p) for p in passes for j in texts if run_key(j, p, model, sha256(texts[j])) not in already]


def run(texts: dict[str, str], *, client: Any, cfg: LLMConfig, passes: Iterable[int] = (1, 2),
        raw_path: Path = RAW_PATH, dictionary_path: Path = DEFAULT_DICTIONARY,
        progress: Callable[[str], None] = print) -> dict[str, int]:
    passes = list(passes)
    vocab = vocabulary(dictionary_path)
    systems = {p: system_prompt(vocab, p) for p in passes}
    jobs = plan_jobs(texts, passes, cfg.model, done_keys(load_raw(raw_path)))
    stats = {"planned": len(jobs), "skipped_done": len(texts) * len(passes) - len(jobs), "ok": 0, "error": 0}
    if not jobs:
        return stats
    writer = RawWriter(raw_path)
    with ThreadPoolExecutor(max_workers=max(1, cfg.workers)) as pool:
        futs = {pool.submit(annotate_one, client, cfg, systems[p], j, texts[j], p): (j, p) for j, p in jobs}
        for i, f in enumerate(as_completed(futs), 1):
            rec = f.result()
            writer.write(rec)
            stats[rec["status"]] += 1
            msg = rec.get("error") or f"{len((rec.get('output') or {}).get('skills') or [])} kỹ năng"
            progress(f"[{i}/{len(jobs)}] {rec['jd_id']} lượt {rec['pass']}: {rec['status']} ({msg})")
    return stats


def batch_texts(df: pd.DataFrame, batch: dict[str, Any]) -> dict[str, str]:
    rows = df.assign(jd_id=df["jd_id"].astype(str)).drop_duplicates("jd_id").set_index("jd_id")
    ids = list(batch.get("split") or {})
    missing = [j for j in ids if j not in rows.index]
    if missing:
        raise SystemExit(f"{len(missing)} JD trong batch.json không có trong dataset (vd. {missing[:3]}).")
    return {j: jd_text(rows.loc[j]) for j in ids}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", type=Path, default=DEFAULT_DATASET)
    ap.add_argument("--passes", type=int, default=2, choices=(1, 2), help="independent LLM passes per JD")
    ap.add_argument("--limit", type=int, default=0, help="only the first N JDs of the batch (smoke test)")
    ap.add_argument("--dry-run", action="store_true", help="show what would be sent; call nothing")
    args = ap.parse_args(argv)

    cfg = LLMConfig.from_env()
    batch = load_batch()
    if not batch:
        raise SystemExit("Chưa có datasets/labels/batch.json (chạy: python -m src.skillgap.labeling sample).")
    texts = batch_texts(_load_df(args.input), batch)
    if args.limit:
        texts = dict(list(texts.items())[: args.limit])
    passes = range(1, args.passes + 1)
    jobs = plan_jobs(texts, passes, cfg.model, done_keys(load_raw()))
    print(f"model={cfg.model} effort={cfg.effort} base_url={cfg.base_url} prompt={PROMPT_VERSION}")
    print(f"{len(texts)} JD × {args.passes} lượt: {len(jobs)} lời gọi cần chạy, "
          f"{len(texts) * args.passes - len(jobs)} đã có kết quả.")
    if args.dry_run or not jobs:
        return 0
    key = read_api_key()
    if not key:
        print(f"Không tìm thấy {KEY_VAR}: đặt biến môi trường hoặc thêm dòng `{KEY_VAR}=...` vào .env.local "
              "(file này đã bị git bỏ qua). Không có lời gọi nào được gửi.")
        return 2
    stats = run(texts, client=make_client(cfg, key), cfg=cfg, passes=passes)
    print(f"xong: {stats['ok']} ok, {stats['error']} lỗi -> {RAW_PATH.relative_to(ROOT)}")
    if stats["error"]:
        print("Chạy lại cùng lệnh để thử lại các JD lỗi (JD đã ok không bị gọi lại).")
    return 0 if not stats["error"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
