"""Interfaz comun de etapa, contexto de ejecucion y resultado (SDD, 4.1)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol

from core.errors import StageCancelled
from core.metrics import Metrics
from core.model.mesh import Mesh
from core.model.stage_name import StageName

StageParams = Mapping[str, Any]


@dataclass(frozen=True)
class StageWarning:
    code: str
    message: str


class ExecutionContext:
    """Lo que una etapa necesita del entorno: semilla, progreso y cancelacion."""

    def __init__(
        self,
        seed: int = 42,
        on_progress: Callable[[StageName | None, float, str], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
        scan: Mesh | None = None,
    ) -> None:
        self.seed = seed
        self.scan = scan  # escaneo de origen, para la validacion
        self.stage: StageName | None = None
        self._on_progress = on_progress
        self._is_cancelled = is_cancelled
        self._warnings: list[StageWarning] = []

    def progress(self, fraction: float, message: str) -> None:
        if self._on_progress is not None:
            self._on_progress(self.stage, max(0.0, min(1.0, fraction)), message)

    def check_cancelled(self) -> None:
        if self._is_cancelled is not None and self._is_cancelled():
            raise StageCancelled(
                "La tarea fue cancelada.",
                stage=self.stage.value if self.stage else None,
            )

    def warn(self, code: str, message: str) -> None:
        self._warnings.append(StageWarning(code, message))

    def drain_warnings(self) -> tuple[StageWarning, ...]:
        warnings, self._warnings = tuple(self._warnings), []
        return warnings


@dataclass(frozen=True)
class StageResult:
    stage: StageName
    mesh: Mesh
    metrics: Metrics
    cache_key: str  # lo asigna `Pipeline`, que conoce la clave de la etapa anterior
    warnings: tuple[StageWarning, ...] = ()
    # Datos extra del reporte: `antes`, `despues`, `comprobaciones`, `aprobada`.
    details: Mapping[str, Any] = field(default_factory=dict)
    duration_s: float = 0.0


class Stage(Protocol):
    name: StageName

    def run(self, source: Mesh, params: StageParams, ctx: ExecutionContext) -> StageResult: ...
