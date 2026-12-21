"""Skill-gap HTTP API (Person 4 — interactive dashboard backend).

A thin, read-only API over the same pure computation as the offline pipeline. It loads
the corpus + role profiles once at startup, serves an interactive dashboard at ``/``,
and handles per-user queries (their own skills / target role / what-if additions) by
calling the exact same functions as ``run.py`` — ``family_fit``, ``gap`` and ``whatif``.
No data is written, no pipeline is re-run per request, and no credentials live here:
it is public and stateless.

Run locally from the repo root (this starts FE + BE in one process):

    uvicorn src.skillgap.api:app --reload --port 8000

Then open http://127.0.0.1:8000/ (live dashboard) or http://127.0.0.1:8000/docs (API).

Configuration is via environment variables (offsets the defaults in ``mining.loader``):

    SKILLGAP_DATASET, SKILLGAP_DICTIONARY, SKILLGAP_TAXONOMY, SKILLGAP_MIN_JDS, SKILLGAP_COSTS
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..mining.loader import (
    canonicalize_user_skills,
    DEFAULT_DATASET,
    DEFAULT_DICTIONARY,
    DEFAULT_TAXONOMY,
)
from .context import SkillGapContext, load_context
from .family_fit import fit_user_families
from .gap import compute_skill_gap
from .research import (
    build_explorer,
    build_provenance,
    build_skill_graph_preview,
    explorer_facets,
    load_mining,
)
from .optimizer import DEFAULT_COSTS, MAX_BUDGET_HOURS, load_cost_assumptions, plan_learning
from . import labeling
from .story import SOURCE_LABELS, build_story
from . import insights
from .whatif import simulate_whatif


_SKILLS_EXAMPLE = ["Python", "SQL", "Docker"]


class UserSkills(BaseModel):
    """A user's self-declared skill set (canonical names or aliases)."""

    skills: list[str] = Field(
        default_factory=list,
        title="User-declared skills",
        description="Canonical skill names or dictionary aliases. Unrecognized strings are returned separately, never silently dropped.",
        examples=[_SKILLS_EXAMPLE],
    )


class GapRequest(UserSkills):
    """Skill-gap query for a target role or family."""

    target: str = Field(default="Backend", title="Target role or family name.")
    target_kind: Literal["role", "family"] = "role"


class WhatIfRequest(GapRequest):
    """What-if simulation over a base skill set plus skills to add."""

    add: list[str] = Field(
        default_factory=list,
        title="Skills to simulate adding",
        examples=[["Docker", "Kubernetes"]],
    )


class PlanRequest(GapRequest):
    """Budget-aware learning plan (M09): which skills to learn within ``budget_hours``."""

    budget_hours: int | None = Field(
        default=24,
        ge=0,
        le=MAX_BUDGET_HOURS,
        title="Learning budget in hours (null → coverage_only ranking)",
        examples=[24],
    )
    costs: dict[str, int] = Field(
        default_factory=dict,
        title="Per-skill hour overrides",
        description="Optional user assumptions, e.g. {\"Docker\": 10}. Must be ≥ 1 hour.",
        examples=[{"Docker": 10}],
    )


class LabelRecord(BaseModel):
    """One annotator's blind label for one JD (gold set for H1 / M03)."""

    jd_id: str
    annotator: str = Field(min_length=1, max_length=40)
    skills: list[str] = Field(default_factory=list)
    other_skills: list[str] = Field(default_factory=list, description="Skills not in the dictionary (free text).")
    role: str = "unknown"
    note: str = ""


# --------------------------------------------------------------------------- #
# Settings (env-overridable) and shared lifespan
# --------------------------------------------------------------------------- #
def _env_path(name: str, default: Path) -> Path:
    raw = os.environ.get(name)
    return Path(raw) if raw else default


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


# Learning-cost assumptions (M09); env-overridable like the other inputs.
_COSTS = load_cost_assumptions(_env_path("SKILLGAP_COSTS", DEFAULT_COSTS))


def build_default_context() -> SkillGapContext:
    return load_context(
        input_csv=_env_path("SKILLGAP_DATASET", DEFAULT_DATASET),
        dictionary_path=_env_path("SKILLGAP_DICTIONARY", DEFAULT_DICTIONARY),
        taxonomy_path=_env_path("SKILLGAP_TAXONOMY", DEFAULT_TAXONOMY),
        min_jds=_env_int("SKILLGAP_MIN_JDS", 30),
    )


@asynccontextmanager
async def _lifespan(app: FastAPI):
    # Load the corpus in a background thread so the server (and the pages) answer at
    # once; data endpoints return 503 "loading" until the context is ready.
    if app.state.skillgap_ctx is None:
        import threading

        def _load() -> None:
            try:
                app.state.skillgap_ctx = build_default_context()
            except Exception as exc:  # surfaced via /api/health
                app.state.load_error = repr(exc)

        threading.Thread(target=_load, name="skillgap-load", daemon=True).start()
    yield


def create_app(context: SkillGapContext | None = None, label_dir: Path | None = None) -> FastAPI:
    """Application factory.

    Passing an explicit ``context`` lets tests inject a toy corpus; otherwise the
    default corpus is loaded from the (env-overridable) paths at startup.
    """
    app = FastAPI(
        title="Skill Gap Analysis API",
        description="Read-only API for multi-role fit, skill-gap and what-if over the curated JD corpus.",
        version="1.0.0",
        lifespan=_lifespan,
    )
    app.state.skillgap_ctx = context
    app.state.load_error = None
    _labels_dir = label_dir or _env_path("SKILLGAP_LABEL_DIR", labeling.LABEL_DIR)
    batch_path, labels_path = _labels_dir / "batch.json", _labels_dir / "gold_labels.jsonl"

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # public demo dashboard; lock down before any real deploy
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def get_context(request: Request) -> SkillGapContext:
        ctx: SkillGapContext | None = request.app.state.skillgap_ctx
        if ctx is None:
            err = request.app.state.load_error
            raise HTTPException(status_code=503, detail=f"load_failed: {err}" if err else "loading")
        return ctx

    # ------------------------------- routes ------------------------------- #
    @app.get("/api/health")
    def health(request: Request) -> dict[str, Any]:
        """Always answers: ``loading`` while the corpus loads, ``ok`` once ready."""
        ctx = request.app.state.skillgap_ctx
        if ctx is None:
            err = request.app.state.load_error
            return {"status": "error" if err else "loading", "error": err}
        return {"status": "ok", "context": ctx.summary()}

    @app.get("/api/meta")
    def get_meta(ctx: SkillGapContext = Depends(get_context)) -> dict[str, Any]:
        """Dataset / taxonomy metadata and the canonical skill list (for autocomplete)."""
        summary = ctx.summary()
        catalog = ctx.taxonomy
        pos = ctx.df[ctx.df["extracted_skill_count"] > 0]
        role_n = pos["primary_role"].value_counts()
        role_avg = pos.groupby("primary_role")["extracted_skill_count"].mean()
        return {
            **summary,
            "families": sorted(catalog["families"].values()),
            "roles": sorted(catalog["roles_by_name"].keys()),
            "role_counts": {r: int(role_n.get(r, 0)) for r in catalog["roles_by_name"]},
            # average recognised skills per JD: low values inflate coverage (see /story)
            "role_avg_skills": {r: round(float(role_avg.get(r, 0.0)), 2) for r in catalog["roles_by_name"]},
            "skills": sorted(ctx.meta["skill_meta"].keys()),
            "aliases": ctx.alias_lookup,
        }

    @app.post("/api/coverage")
    def coverage(req: UserSkills, ctx: SkillGapContext = Depends(get_context)) -> dict[str, Any]:
        """Rank the four role families for the user's skill set (Task 1)."""
        return fit_user_families(
            req.skills, ctx.df, ctx.profiles, ctx.alias_lookup, ctx.taxonomy, min_jds=ctx.min_jds
        )

    @app.post("/api/gap")
    def gap(req: GapRequest, ctx: SkillGapContext = Depends(get_context)) -> dict[str, Any]:
        """Matched vs. missing skills for a target role/family (Task 2)."""
        result = compute_skill_gap(
            req.skills, req.target, ctx.df, ctx.profiles, ctx.alias_lookup, ctx.taxonomy,
            target_kind=req.target_kind, min_jds=ctx.min_jds,
        )
        # readable evidence (title / company / link / snippet) for the gaps shown in the UI
        for item in result.get("missing_skills", [])[:12]:
            item["evidence"] = ctx.jd_briefs(item.get("evidence_jd_ids", []), skill=item["skill"])
        return result

    @app.post("/api/whatif")
    def whatif(req: WhatIfRequest, ctx: SkillGapContext = Depends(get_context)) -> dict[str, Any]:
        """Coverage before/after adding skills to the user set (Task 3)."""
        return simulate_whatif(
            req.skills, req.add, req.target, ctx.df, ctx.alias_lookup, ctx.taxonomy,
            target_kind=req.target_kind, min_jds=ctx.min_jds,
        )

    @app.post("/api/plan")
    def plan(req: PlanRequest, ctx: SkillGapContext = Depends(get_context)) -> dict[str, Any]:
        """Budget-aware learning set (M09): exact knapsack + frequency/greedy baselines,
        validated on held-out JDs split by duplicate cluster."""
        bad = {k: v for k, v in req.costs.items() if v < 1}
        if bad:
            raise HTTPException(status_code=422, detail=f"costs must be >= 1 hour: {bad}")
        result = plan_learning(
            req.skills, req.target, ctx.df, ctx.alias_lookup, ctx.taxonomy, ctx.meta["skill_meta"],
            budget_hours=req.budget_hours, target_kind=req.target_kind,
            cost_overrides=req.costs, assumptions=_COSTS, min_jds=ctx.min_jds,
        )
        for item in (result.get("plan") or {}).get("skills", []):
            item["evidence"] = ctx.jd_briefs(item.get("evidence_jd_ids", []), skill=item["skill"])
        return result

    @app.get("/api/story")
    def story(request: Request, ctx: SkillGapContext = Depends(get_context)) -> dict[str, Any]:
        """Data story: seven findings about the corpus, each with its numbers, n and a
        takeaway computed from those numbers. Cached per process (read-only corpus)."""
        cache = getattr(request.app.state, "story_cache", None)
        if cache is None:
            cache = build_story(ctx)
            request.app.state.story_cache = cache
        return cache

    def _graph(request: Request, ctx: SkillGapContext) -> "insights.SkillGraph":
        g = getattr(request.app.state, "skill_graph", None)
        if g is None or getattr(request.app.state, "skill_graph_ctx", None) is not ctx:
            g = insights.build_graph(ctx.df)
            request.app.state.skill_graph, request.app.state.skill_graph_ctx = g, ctx
        return g

    @app.get("/api/insights")
    def market_insights(request: Request, ctx: SkillGapContext = Depends(get_context)) -> dict[str, Any]:
        """Salary by role, normalised skill trend, skills/JD by source, role×skill heatmap, JD clusters,
        bridge skills and the next-skill experiment summary. Cached per process."""
        cache = getattr(request.app.state, "insights_cache", None)
        if cache is None:
            cache = insights.build_insights(ctx.df, labels=SOURCE_LABELS, graph=_graph(request, ctx), min_jds=ctx.min_jds)
            request.app.state.insights_cache = cache
        return cache

    @app.post("/api/next-skills")
    def next_skills(req: GapRequest, request: Request, ctx: SkillGapContext = Depends(get_context)) -> dict[str, Any]:
        """Skills close to the user's own set on the co-occurrence graph (personalised PageRank),
        weighted by the target role's demand. Explains each pick by the user skill it co-occurs with."""
        have, unknown = canonicalize_user_skills(req.skills, ctx.alias_lookup)
        demand = insights.role_demand(ctx.df, req.target) if req.target_kind == "role" else None
        if demand is not None and not demand:
            demand = None
        recs = insights.recommend_next(_graph(request, ctx), have, demand=demand)
        ev = insights.load_next_skill()
        return {"target": req.target, "user_skills": sorted(have), "unrecognized": unknown, "skills": recs,
                "method": "personalised PageRank × role demand" if demand is not None else "personalised PageRank",
                "evaluation": {k: ev[k] for k in ("methods", "best_baseline", "best_graph", "diff_hit5", "diff_mrr") if k in ev}
                if ev else None}

    # ------------------------- gold labeling (H1 / M03) ------------------------- #
    def _batch() -> dict[str, Any]:
        b = labeling.load_batch(batch_path)
        if not b:
            raise HTTPException(status_code=404, detail="Chưa có batch. Chạy: python -m src.skillgap.labeling sample")
        return b

    @app.get("/api/label/annotators")
    def label_annotators() -> dict[str, Any]:
        """Names only: opening the page must not run (or show) the evaluation."""
        return {"annotators": _batch()["annotators"]}

    @app.get("/api/label/task")
    def label_task(annotator: str, ctx: SkillGapContext = Depends(get_context)) -> dict[str, Any]:
        """The annotator's queue with done flags, plus the vocabularies for the form."""
        b = _batch()
        if annotator not in b["assignments"]:
            raise HTTPException(status_code=404, detail=f"annotator không có trong batch: {b['annotators']}")
        done = {j for (j, a) in labeling.load_labels(labels_path) if a == annotator}
        ids = b["assignments"][annotator]
        return {
            "annotator": annotator,
            "items": [{"jd_id": j, "done": j in done, "shared": j in b["shared"]} for j in ids],
            "skills": sorted(ctx.meta["skill_meta"].keys()),
            # resolves a word the annotator clicked; the page never marks matches beforehand
            "aliases": ctx.alias_lookup,
            "roles": sorted(ctx.taxonomy["roles_by_name"].keys()) + list(labeling.NON_ROLES),
        }

    @app.get("/api/label/jd/{jd_id}")
    def label_jd(jd_id: str, annotator: str | None = None, ctx: SkillGapContext = Depends(get_context)) -> dict[str, Any]:
        """Blind view: the extractor's input text and title only — never the system's
        skills or role. Returns this annotator's previous label if any (to edit)."""
        if jd_id not in _batch()["split"]:
            raise HTTPException(status_code=404, detail="JD không thuộc batch.")
        row = ctx.df[ctx.df["jd_id"].astype(str) == jd_id]
        if row.empty:
            raise HTTPException(status_code=404, detail="Không tìm thấy JD.")
        r = row.iloc[0]
        prev = labeling.load_labels(labels_path).get((jd_id, annotator)) if annotator else None
        title = r.get("title")
        return {"jd_id": jd_id, "title": None if pd.isna(title) else str(title),
                "text": labeling.jd_text(r), "previous": prev}

    @app.post("/api/label")
    def label_save(rec: LabelRecord, ctx: SkillGapContext = Depends(get_context)) -> dict[str, Any]:
        b = _batch()
        if rec.annotator not in b["assignments"] or rec.jd_id not in b["assignments"][rec.annotator]:
            raise HTTPException(status_code=422, detail="JD không được giao cho annotator này.")
        bad = [x for x in rec.skills if x not in ctx.meta["skill_meta"]]
        roles = set(ctx.taxonomy["roles_by_name"]) | set(labeling.NON_ROLES)
        if bad or rec.role not in roles:
            raise HTTPException(status_code=422, detail={"unknown_skills": bad, "role_ok": rec.role in roles})
        return labeling.append_label(rec.model_dump(), labels_path)

    @app.get("/api/label/progress")
    def label_progress(ctx: SkillGapContext = Depends(get_context)) -> dict[str, Any]:
        """Progress per annotator and the live H1 / M03 / kappa evaluation."""
        b = _batch()
        labels = labeling.load_labels(labels_path)
        progress = {a: {"done": sum((j, a) in labels for j in ids), "total": len(ids)}
                    for a, ids in b["assignments"].items()}
        ev = labeling.evaluate(ctx.df, labels, batch=b, n_boot=500)
        ev.pop("_role_rows", None)
        return {"progress": progress, "evaluation": ev}

    @app.get("/api/research/facets")
    def research_facets(ctx: SkillGapContext = Depends(get_context)) -> dict[str, Any]:
        """Distinct filter values for the analyst explorer."""
        return explorer_facets(ctx.df)

    @app.get("/api/research/provenance")
    def research_provenance(ctx: SkillGapContext = Depends(get_context)) -> dict[str, Any]:
        """Dataset / dictionary quality + role-classification audit (Người 1 / m03)."""
        return build_provenance(ctx)

    @app.get("/api/research/explorer")
    def research_explorer(
        family: str | None = None,
        role: str | None = None,
        location: str | None = None,
        seniority: str | None = None,
        top_n: int = 15,
        ctx: SkillGapContext = Depends(get_context),
    ) -> dict[str, Any]:
        """Live, presentational market aggregation over the shared corpus."""
        return build_explorer(
            ctx,
            family=family,
            role=role,
            location=location,
            seniority=seniority,
            top_n=top_n,
        )

    @app.get("/api/research/graph-preview")
    def research_graph_preview(
        family: str | None = None,
        role: str | None = None,
        min_edges: int = 2,
        top_nodes: int = 40,
        max_edges: int = 200,
        ctx: SkillGapContext = Depends(get_context),
    ) -> dict[str, Any]:
        """Live *demo* co-occurrence graph (presentational, not the research artifact)."""
        return build_skill_graph_preview(
            ctx,
            family=family,
            role=role,
            min_edges=min_edges,
            top_nodes=top_nodes,
            max_edges=max_edges,
        )

    @app.get("/api/research/mining")
    def research_mining() -> dict[str, Any]:
        """Người-2 artifacts (EDA / role profiles / H2) + pending research slots."""
        return load_mining()

    @app.middleware("http")
    async def _no_stale_pages(request: Request, call_next):
        # Pages are plain HTML with inline JS: make browsers revalidate them so an
        # old cached copy never runs against a newer API / markup.
        response = await call_next(request)
        if response.headers.get("content-type", "").startswith("text/html"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    # Live dashboard served from the same origin as the API (no CORS needed).
    # Mounted last so it never shadows the /api/* routes above.
    _static = Path(__file__).resolve().parent / "static"

    @app.get("/research")
    def research_page():
        """Analyst/teacher view (read-only), clean URL without the .html suffix."""
        page = _static / "research.html"
        if page.is_file():
            return FileResponse(str(page))
        raise HTTPException(status_code=404, detail="research.html not found")

    @app.get("/label")
    def label_page():
        """Blind annotation page for the gold set."""
        page = _static / "label.html"
        if page.is_file():
            return FileResponse(str(page))
        raise HTTPException(status_code=404, detail="label.html not found")

    @app.get("/story")
    def story_page():
        """Data story page (what the data says, and what it cannot say)."""
        page = _static / "story.html"
        if page.is_file():
            return FileResponse(str(page))
        raise HTTPException(status_code=404, detail="story.html not found")

    if _static.is_dir():
        app.mount("/", StaticFiles(directory=str(_static), html=True), name="dashboard")

    return app


app = create_app()
