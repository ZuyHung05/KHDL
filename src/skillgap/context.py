"""Shared analysis context for the skill-gap pipeline and API.

Both the CLI (``run.py``) and the FastAPI app (``api.py``) compute against the same
in-memory state: the eligible-JD DataFrame, the normalized skill dictionary, the open
role taxonomy and the per-role demand profiles. Keeping that assembly in one place
(`load_context`) means the numbers the API returns are computed by exactly the same
code path as the offline artifacts — no divergence between report and live query.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from ..mining.loader import (
    DEFAULT_DATASET,
    DEFAULT_DICTIONARY,
    DEFAULT_TAXONOMY,
    load_jds,
)
from ..mining.role_matching import build_role_profiles


@dataclass
class SkillGapContext:
    """Loaded corpus + derived profiles, ready for the pure Task 1-3 helpers."""

    df: pd.DataFrame
    meta: dict[str, Any]
    profiles: dict[str, dict[str, Any]]
    min_jds: int = field(default=30)

    @property
    def taxonomy(self) -> dict[str, Any]:
        return self.meta["taxonomy"]

    @property
    def alias_lookup(self) -> dict[str, str]:
        return self.meta["alias_lookup"]

    @property
    def dataset_path(self) -> Path:
        return Path(self.meta["dataset_path"])

    def summary(self) -> dict[str, Any]:
        """Small, JSON-safe description used by the health/meta endpoints."""
        return {
            "dataset_path": self.meta["dataset_path"],
            "dictionary_version": self.meta["dictionary_version"],
            "taxonomy_version": self.meta["taxonomy_version"],
            "skill_source": self.meta["skill_source"],
            "total_eligible_jds": self.meta["total_eligible_jds"],
            "jds_with_skills": self.meta["jds_with_skills"],
            "min_jds": self.min_jds,
        }


def load_context(
    *,
    input_csv: Path = DEFAULT_DATASET,
    dictionary_path: Path = DEFAULT_DICTIONARY,
    taxonomy_path: Path = DEFAULT_TAXONOMY,
    min_jds: int = 30,
) -> SkillGapContext:
    """Load the corpus, dictionary, taxonomy and role profiles once into a context."""
    df, meta = load_jds(
        input_csv,
        skill_source="dictionary",
        dictionary_path=dictionary_path,
        taxonomy_path=taxonomy_path,
        roles=None,
    )
    profiles = build_role_profiles(df, meta["taxonomy"], min_jds=min_jds)
    return SkillGapContext(df=df, meta=meta, profiles=profiles, min_jds=min_jds)
