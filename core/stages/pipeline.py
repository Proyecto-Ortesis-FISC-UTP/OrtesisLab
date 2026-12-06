"""Cadena de seis etapas con resultado inmutable por etapa (ADR-03)."""

from __future__ import annotations

import dataclasses
import time
from typing import Callable, Mapping

from core.model.config import OrthosisConfig
from core.model.mesh import Mesh
from core.model.stage_name import STAGE_ORDER, StageName
from core.stages.base import ExecutionContext, Stage, StageResult
from core.stages.cache import derive_cache_key
from core.stages.concrete import (
    PatternStage,
    RepairStage,
    SmoothingStage,
    ThickeningStage,
    ValidationStage,
)


class Pipeline:
    ORDER: tuple[StageName, ...] = STAGE_ORDER

    def __init__(self, stages: Mapping[StageName, Stage]) -> None:
        missing = [name.value for name in self.ORDER if name not in stages]
        if missing:
            raise ValueError(f"Faltan etapas en el pipeline: {', '.join(missing)}")
        self._stages = dict(stages)

    def run(
        self,
        start: StageName,
        source: Mesh,
        config: OrthosisConfig,
        ctx: ExecutionContext,
        on_stage_done: Callable[[StageResult], None] | None = None,
        *,
        end: StageName | None = None,
        source_key: str | None = None,
        on_stage_start: Callable[[StageName], None] | None = None,
    ) -> list[StageResult]:
        """Corre desde `start` hasta `end` (por defecto, la validacion).

        `source` es la entrada de `start`. `source_key` es la clave de cache de
        la etapa anterior; si falta se usa la huella de `source`. Despues de
        cada etapa se llama a `on_stage_done`, asi quien llama guarda cada
        resultado en cuanto existe.
        """
        order = self.ORDER
        first = order.index(start)
        last = order.index(end) if end is not None else len(order) - 1
        if last < first:
            raise ValueError("`end` no puede ir antes que `start`")

        key = source_key if source_key is not None else source.fingerprint()
        mesh = source
        results: list[StageResult] = []
        for name in order[first : last + 1]:
            ctx.check_cancelled()
            if on_stage_start is not None:
                on_stage_start(name)
            params = config.stage_params(name)
            began = time.monotonic()
            result = self._stages[name].run(mesh, params, ctx)
            key = derive_cache_key(key, params)
            result = dataclasses.replace(
                result, cache_key=key, duration_s=time.monotonic() - began
            )
            results.append(result)
            if on_stage_done is not None:
                on_stage_done(result)
            mesh = result.mesh
        return results


def default_pipeline() -> Pipeline:
    """Las seis etapas con sus algoritmos registrados."""
    return Pipeline(
        {
            StageName.REPAIR: RepairStage(),
            StageName.PRE_SMOOTHING: SmoothingStage(StageName.PRE_SMOOTHING),
            StageName.THICKENING: ThickeningStage(),
            StageName.FINAL_SMOOTHING: SmoothingStage(StageName.FINAL_SMOOTHING),
            StageName.PATTERNS: PatternStage(),
            StageName.VALIDATION: ValidationStage(),
        }
    )
