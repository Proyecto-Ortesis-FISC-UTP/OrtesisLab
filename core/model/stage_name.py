"""Nombres de las seis etapas del flujo; los valores son los de la API."""

from __future__ import annotations

from enum import StrEnum


class StageName(StrEnum):
    REPAIR = "reparacion"
    PRE_SMOOTHING = "suavizado_previo"
    THICKENING = "engrosado"
    FINAL_SMOOTHING = "suavizado_final"
    PATTERNS = "patrones"
    VALIDATION = "validacion"


STAGE_ORDER: tuple[StageName, ...] = (
    StageName.REPAIR,
    StageName.PRE_SMOOTHING,
    StageName.THICKENING,
    StageName.FINAL_SMOOTHING,
    StageName.PATTERNS,
    StageName.VALIDATION,
)
