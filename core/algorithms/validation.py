"""Las cinco comprobaciones finales (RF-25, RF-26).

Esqueleto: cada `Check` devuelve `passed=None` ("no calculada"). Una
validacion con alguna comprobacion sin calcular nunca queda aprobada, de modo
que la exportacion permanece bloqueada hasta que existan los calculos reales.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from core.model.mesh import Mesh


@dataclass(frozen=True)
class ValidationParams:
    min_thickness_mm: float = 1.5


@dataclass(frozen=True)
class CheckResult:
    code: str
    passed: bool | None  # None = no calculada
    detail: str | None = None


class Check(Protocol):
    code: str  # cerrada | manifold | autointersecciones | invasion | grosor_minimo

    def evaluate(self, part: Mesh, scan: Mesh, params: ValidationParams) -> CheckResult: ...


class _SkeletonCheck:
    code: str

    def evaluate(self, part: Mesh, scan: Mesh, params: ValidationParams) -> CheckResult:
        return CheckResult(self.code, None, "No calculada: algoritmo pendiente.")


class ClosedCheck(_SkeletonCheck):
    code = "cerrada"


class ManifoldCheck(_SkeletonCheck):
    code = "manifold"


class SelfIntersectionCheck(_SkeletonCheck):
    code = "autointersecciones"


class InvasionCheck(_SkeletonCheck):
    code = "invasion"


class MinThicknessCheck(_SkeletonCheck):
    code = "grosor_minimo"


CHECK_REGISTRY: dict[str, Check] = {
    c.code: c
    for c in (ClosedCheck(), ManifoldCheck(), SelfIntersectionCheck(), InvasionCheck(), MinThicknessCheck())
}
