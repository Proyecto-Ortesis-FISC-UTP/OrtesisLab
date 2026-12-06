"""Etapas del flujo, pipeline y contexto de ejecucion."""

from core.stages.base import ExecutionContext, Stage, StageParams, StageResult, StageWarning
from core.stages.cache import canonical_json, derive_cache_key
from core.stages.concrete import (
    PatternStage,
    RepairStage,
    SmoothingStage,
    ThickeningStage,
    ValidationStage,
)
from core.stages.pipeline import Pipeline, default_pipeline

__all__ = [
    "ExecutionContext",
    "PatternStage",
    "Pipeline",
    "RepairStage",
    "SmoothingStage",
    "Stage",
    "StageParams",
    "StageResult",
    "StageWarning",
    "ThickeningStage",
    "ValidationStage",
    "canonical_json",
    "default_pipeline",
    "derive_cache_key",
]
