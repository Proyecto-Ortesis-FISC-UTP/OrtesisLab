"""Metricas y reporte de la sesion como datos.

En el esqueleto no se calcula ninguna: todos los campos quedan en `None`
("no calculado") hasta que se implementen desviacion, volumen y grosor.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Metrics:
    hausdorff_mm: float | None = None
    mean_deviation_mm: float | None = None
    volume_change_pct: float | None = None
    min_thickness_mm: float | None = None

    def to_api(self) -> dict[str, float | None]:
        """Claves del modelo `Metrics` de la API."""
        return {
            "hausdorff_mm": self.hausdorff_mm,
            "desviacion_media_mm": self.mean_deviation_mm,
            "cambio_volumen_pct": self.volume_change_pct,
            "grosor_min_mm": self.min_thickness_mm,
        }

    @classmethod
    def from_api(cls, data: dict[str, Any] | None) -> "Metrics":
        data = data or {}
        return cls(
            hausdorff_mm=data.get("hausdorff_mm"),
            mean_deviation_mm=data.get("desviacion_media_mm"),
            volume_change_pct=data.get("cambio_volumen_pct"),
            min_thickness_mm=data.get("grosor_min_mm"),
        )


@dataclass
class Report:
    """Reporte de la sesion: las metricas de cada etapa ejecutada."""

    stages: dict[str, Metrics] = field(default_factory=dict)

    def add(self, stage: str, metrics: Metrics) -> None:
        self.stages[stage] = metrics

    def to_dict(self) -> dict[str, Any]:
        return {stage: asdict(metrics) for stage, metrics in self.stages.items()}
