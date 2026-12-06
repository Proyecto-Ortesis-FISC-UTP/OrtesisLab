"""Orquestador: que etapas estan al dia, cuales recalcular y donde viven (RF-32).

Las mallas viven en la carpeta temporal (`.npz`, escritas por el proceso
trabajador); aqui solo se guardan registros livianos. En memoria queda el
ultimo resultado como maximo en forma de registro, nunca como malla (SAD,
riesgo "resultados intermedios llenan la memoria").
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Mapping

from core.model import STAGE_ORDER, OrthosisConfig, StageName
from core.stages import derive_cache_key


class StageStatus(StrEnum):
    PENDING = "pendiente"
    RUNNING = "ejecutando"
    COMPLETED = "completada"
    STALE = "obsoleta"
    FAILED = "fallida"
    CANCELLED = "cancelada"


@dataclass
class StageRecord:
    """Resultado guardado de una etapa (sin la malla)."""

    stage: StageName
    cache_key: str
    fingerprint: str
    mesh_path: Path
    metrics: Mapping[str, Any]
    warnings: list[dict[str, str]]
    details: Mapping[str, Any]
    duration_s: float


@dataclass
class _Slot:
    status: StageStatus = StageStatus.PENDING
    record: StageRecord | None = None
    error: dict[str, Any] | None = None


class ResultCache:
    """Un registro por etapa, con su estado."""

    def __init__(self) -> None:
        self._slots: dict[StageName, _Slot] = {s: _Slot() for s in STAGE_ORDER}

    def slot(self, stage: StageName) -> _Slot:
        return self._slots[stage]

    def clear(self) -> None:
        self._slots = {s: _Slot() for s in STAGE_ORDER}


class Orchestrator:
    def __init__(self) -> None:
        self._cache = ResultCache()
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ consulta
    def status(self, stage: StageName) -> StageStatus:
        return self._cache.slot(stage).status

    def result(self, stage: StageName) -> StageRecord | None:
        return self._cache.slot(stage).record

    def error(self, stage: StageName) -> dict[str, Any] | None:
        return self._cache.slot(stage).error

    def first_pending(self) -> StageName | None:
        """Primera etapa que no esta completada (pendiente, obsoleta, fallida...)."""
        for stage in STAGE_ORDER:
            if self.status(stage) != StageStatus.COMPLETED:
                return stage
        return None

    def stale_stages(self, changed: StageName) -> list[StageName]:
        """La etapa cambiada y todas las siguientes."""
        return list(STAGE_ORDER[STAGE_ORDER.index(changed) :])

    def input_of(self, stage: StageName) -> StageRecord | None:
        """Registro de la etapa anterior; `None` para la primera (usa el origen)."""
        index = STAGE_ORDER.index(stage)
        return self.result(STAGE_ORDER[index - 1]) if index else None

    # ----------------------------------------------------------------- cambios
    def reset(self) -> None:
        with self._lock:
            self._cache.clear()

    def invalidate(self, changed: StageName) -> None:
        """Marca la etapa y las siguientes como obsoletas; las anteriores se conservan.

        Solo pasan a obsoleta las que tienen resultado; las demas siguen pendientes.
        """
        with self._lock:
            for stage in self.stale_stages(changed):
                slot = self._cache.slot(stage)
                if slot.record is not None:
                    slot.status = StageStatus.STALE
                else:
                    slot.status = StageStatus.PENDING
                    slot.error = None

    def mark_running(self, stage: StageName) -> None:
        with self._lock:
            slot = self._cache.slot(stage)
            slot.status = StageStatus.RUNNING
            slot.error = None

    def store(self, record: StageRecord) -> None:
        with self._lock:
            slot = self._cache.slot(record.stage)
            slot.record = record
            slot.status = StageStatus.COMPLETED
            slot.error = None

    def fail(self, stage: StageName, error: dict[str, Any], cancelled: bool = False) -> None:
        """Sin resultado nuevo; las etapas siguientes vuelven a pendiente (SDD, 5)."""
        with self._lock:
            slot = self._cache.slot(stage)
            slot.record = None
            slot.status = StageStatus.CANCELLED if cancelled else StageStatus.FAILED
            slot.error = error
            for later in STAGE_ORDER[STAGE_ORDER.index(stage) + 1 :]:
                later_slot = self._cache.slot(later)
                later_slot.record = None
                later_slot.status = StageStatus.PENDING
                later_slot.error = None

    def interrupted(self, stage: StageName, error: dict[str, Any], cancelled: bool) -> None:
        """Una etapa que estaba ejecutando termina sin resultado."""
        if self.status(stage) == StageStatus.RUNNING:
            self.fail(stage, error, cancelled=cancelled)

    # ------------------------------------------------------------------- cache
    def expected_keys(self, config: OrthosisConfig, origin_fingerprint: str) -> dict[StageName, str]:
        """Clave de cache que tendria cada etapa con la configuracion vigente."""
        keys: dict[StageName, str] = {}
        previous = origin_fingerprint
        for stage in STAGE_ORDER:
            previous = derive_cache_key(previous, config.stage_params(stage))
            keys[stage] = previous
        return keys

    def plan(
        self,
        target: StageName,
        config: OrthosisConfig,
        origin_fingerprint: str,
        force_from: StageName | None = None,
    ) -> list[StageName]:
        """Etapas por ejecutar hasta `target`, incluidas las anteriores no vigentes.

        Una etapa con resultado cuya clave coincide con la esperada no se vuelve
        a ejecutar (SDD, 6.2); si estaba obsoleta se revalida como completada.
        `force_from` obliga a repetir esa etapa y las siguientes (RF-32).
        """
        keys = self.expected_keys(config, origin_fingerprint)
        forced_index = STAGE_ORDER.index(force_from) if force_from else len(STAGE_ORDER)
        to_run: list[StageName] = []
        with self._lock:
            for stage in STAGE_ORDER[: STAGE_ORDER.index(target) + 1]:
                slot = self._cache.slot(stage)
                up_to_date = (
                    not to_run
                    and STAGE_ORDER.index(stage) < forced_index
                    and slot.record is not None
                    and slot.record.cache_key == keys[stage]
                    and slot.status in (StageStatus.COMPLETED, StageStatus.STALE)
                )
                if up_to_date:
                    slot.status = StageStatus.COMPLETED
                else:
                    to_run.append(stage)
        return to_run
