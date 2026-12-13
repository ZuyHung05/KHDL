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

    SKILLGAP_DATASET, SKILLGAP_DICTIONARY, SKILLGAP_TAXONOMY, SKILLGAP_MIN_JDS
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..mining.loader import (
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


def build_default_context() -> SkillGapContext:
    return load_context(
        input_csv=_env_path("SKILLGAP_DATASET", DEFAULT_DATASET),
        dictionary_path=_env_path("SKILLGAP_DICTIONARY", DEFAULT_DICTIONARY),
        taxonomy_path=_env_path("SKILLGAP_TAXONOMY", DEFAULT_TAXONOMY),
        min_jds=_env_int("SKILLGAP_MIN_JDS", 30),
    )


@asynccontextmanager
async def _lifespan(app: FastAPI):
    if app.state.skillgap_ctx is None:
        app.state.skillgap_ctx = build_default_context()
    yield


def create_app(context: SkillGapContext | None = None) -> FastAPI:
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

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # public demo dashboard; lock down before any real deploy
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def get_context(request: Request) -> SkillGapContext:
        ctx: SkillGapContext | None = request.app.state.skillgap_ctx
        if ctx is None:
            raise HTTPException(status_code=503, detail="Analysis context not loaded.")
        return ctx

    # ------------------------------- routes ------------------------------- #
    @app.get("/api/health")
    def health(ctx: SkillGapContext = Depends(get_context)) -> dict[str, Any]:
        return {"status": "ok", "context": ctx.summary()}

    @app.get("/api/meta")
    def get_meta(ctx: SkillGapContext = Depends(get_context)) -> dict[str, Any]:
        """Dataset / taxonomy metadata and the canonical skill list (for autocomplete)."""
        summary = ctx.summary()
        catalog = ctx.taxonomy
        return {
            **summary,
            "families": sorted(catalog["families"].values()),
            "roles": sorted(catalog["roles_by_name"].keys()),
            "skills": sorted(ctx.meta["skill_meta"].keys()),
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
        return compute_skill_gap(
            req.skills, req.target, ctx.df, ctx.profiles, ctx.alias_lookup, ctx.taxonomy,
            target_kind=req.target_kind, min_jds=ctx.min_jds,
        )

    @app.post("/api/whatif")
    def whatif(req: WhatIfRequest, ctx: SkillGapContext = Depends(get_context)) -> dict[str, Any]:
        """Coverage before/after adding skills to the user set (Task 3)."""
        return simulate_whatif(
            req.skills, req.add, req.target, ctx.df, ctx.alias_lookup, ctx.taxonomy,
            target_kind=req.target_kind, min_jds=ctx.min_jds,
        )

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

    if _static.is_dir():
        app.mount("/", StaticFiles(directory=str(_static), html=True), name="dashboard")

    return app


app = create_app()
