"""Pasadas de suavizado y proteccion de la cara interna (RF-14 a RF-18).

Laplaciano, Taubin y HC Laplaciano corren en la GPU (`core.algorithms.gpu`): PyMeshLab
no expone los pesos por distancia ni los parametros alpha y beta de HC, y la
especificacion los pide. Cada iteracion mueve los vertices y luego `InnerFaceGuard`
devuelve a la superficie de referencia los protegidos que se metieron en ella (RNF-02).
La topologia se arma una vez en numpy; los vertices viven en la GPU durante la fase.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Protocol

import numpy as np

from core.algorithms import meshlab
from core.algorithms.proximity import SurfaceProjector, gpu
from core.errors import AlgorithmError
from core.model.mesh import Mesh

WEIGHT_SCHEMES = ("uniforme", "distancia", "cotangente")
DEVIATION_MEAN_MM = 0.5  # RNF-02: desviacion media sobre la cara interna (algoritmos, 3.6)
DEVIATION_MAX_MM = 1.5  # RNF-02: desviacion maxima sobre la cara interna


@dataclass(frozen=True)
class SmoothingPass:
    phase: str  # previa | final
    order: int
    algorithm: str  # laplacian | taubin | hc
    iterations: int
    lam: float | None = None
    mu: float | None = None
    alpha: float | None = None
    beta: float | None = None
    weights: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SmoothingPass":
        return cls(
            phase=str(data["fase"]),
            order=int(data["orden"]),
            algorithm=str(data["algoritmo"]),
            iterations=int(data["iteraciones"]),
            lam=data.get("lambda"),
            mu=data.get("mu"),
            alpha=data.get("alpha"),
            beta=data.get("beta"),
            weights=data.get("pesos"),
        )


class Topology:
    """Vecinos y borde de la malla en formato CSR; no cambian durante el suavizado.

    `neighbours[offsets[i]:offsets[i + 1]]` son los vecinos de i. Para cada una de esas
    aristas dirigidas, `opposites[opposite_offsets[e]:opposite_offsets[e + 1]]` son los
    vertices opuestos de sus caras: con ellos el kernel calcula las cotangentes.
    """

    def __init__(self, faces: np.ndarray, vertex_count: int, *, smooth_boundary: bool = False) -> None:
        faces = np.asarray(faces, dtype=np.int64).reshape(-1, 3)
        n = vertex_count
        self.faces = faces
        self.n = n
        # Aristas de borde: las que pertenecen a una sola cara.
        directed = np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
        low, high = directed.min(axis=1), directed.max(axis=1)
        undirected, face_count = np.unique(low * n + high, return_counts=True)
        once = undirected[face_count == 1]
        self.boundary = np.zeros(n, dtype=bool)
        self.boundary[once // n] = True
        self.boundary[once % n] = True

        v0, v1, v2 = faces[:, 0], faces[:, 1], faces[:, 2]
        # Cada cara aporta sus seis aristas dirigidas con el vertice opuesto a cada una.
        origin = np.concatenate((v0, v1, v2, v1, v2, v0))
        target = np.concatenate((v1, v2, v0, v0, v1, v2))
        opposite = np.concatenate((v2, v0, v1, v2, v0, v1))
        if smooth_boundary and len(once):
            # Los vertices de borde solo promedian a lo largo de la curva del contorno.
            edge_id = np.minimum(origin, target) * n + np.maximum(origin, target)
            keep = (~self.boundary[origin]) | np.isin(edge_id, once)
            origin, target, opposite = origin[keep], target[keep], opposite[keep]
        keys = origin * n + target
        order = np.argsort(keys, kind="stable")
        edge_keys, counts = np.unique(keys[order], return_counts=True)
        self.neighbours = edge_keys % n
        self.degree = np.bincount(edge_keys // n, minlength=n).astype(np.float64)
        self.offsets = np.concatenate(([0], np.cumsum(self.degree))).astype(np.int64)
        self.opposite_offsets = np.concatenate(([0], np.cumsum(counts))).astype(np.int64)
        self.opposites = opposite[order]

    def neighbour_mean(self, values: np.ndarray) -> np.ndarray:
        """Promedio de `values` sobre los vecinos de cada vertice (0 si no tiene)."""
        sums = np.zeros_like(values, dtype=np.float64)
        np.add.at(sums, np.repeat(np.arange(self.n), np.diff(self.offsets)), values[self.neighbours])
        return sums / np.maximum(self.degree, 1.0)[:, None]


def open_session(vertices: np.ndarray, topology: Topology, fixed: np.ndarray) -> Any:
    """Sube la fase a la GPU; los vertices `fixed` conservan su posicion."""
    return gpu().DeviceSmoothing(vertices, topology, fixed)


def _pass_value(smoothing_pass: SmoothingPass, name: str) -> float:
    value = getattr(smoothing_pass, name)
    if value is None:
        raise AlgorithmError(
            "Falta un parametro de suavizado.",
            stage=None,
            cause=f"{name} no esta definido para {smoothing_pass.algorithm}",
            action="Completa el parametro en la pasada.",
        )
    return float(value)


class Smoother(Protocol):
    algorithm: str

    def step(self, session: Any, smoothing_pass: SmoothingPass) -> None:
        """Una iteracion sobre los vertices de la sesion en la GPU."""
        ...


class LaplacianSmoother:
    algorithm = "laplacian"

    def step(self, session, smoothing_pass):
        session.laplace(
            _pass_value(smoothing_pass, "lam"), smoothing_pass.weights or "uniforme"
        )


class TaubinSmoother:
    """Dos pasos por iteracion: uno que encoge (lambda) y otro que infla (mu) (RF-15)."""

    algorithm = "taubin"

    def step(self, session, smoothing_pass):
        scheme = smoothing_pass.weights or "uniforme"
        lam = _pass_value(smoothing_pass, "lam")
        mu = _pass_value(smoothing_pass, "mu")
        session.laplace(lam, scheme)
        session.laplace(mu, scheme)


class HCSmoother:
    """HC Laplaciano (Vollmer et al., 1999): corrige el encogimiento con la posicion original (RF-16)."""

    algorithm = "hc"

    def step(self, session, smoothing_pass):
        session.hc(_pass_value(smoothing_pass, "alpha"), _pass_value(smoothing_pass, "beta"))


SMOOTHER_REGISTRY: dict[str, Smoother] = {
    s.algorithm: s for s in (LaplacianSmoother(), TaubinSmoother(), HCSmoother())
}


def deviation_message(inner_distances: np.ndarray) -> str | None:
    """Texto de la advertencia DESVIACION_ALTA, o None si la cara interna cumple RNF-02."""
    if len(inner_distances) == 0:
        return None
    mean, peak = float(inner_distances.mean()), float(inner_distances.max())
    if mean <= DEVIATION_MEAN_MM and peak <= DEVIATION_MAX_MM:
        return None
    return (
        f"Cara interna desviada {mean:.2f} mm en media y {peak:.2f} mm como maximo "
        f"(limites {DEVIATION_MEAN_MM:g} y {DEVIATION_MAX_MM:g} mm)."
    )


class InnerFaceGuard:
    """Devuelve a la superficie de referencia los vertices protegidos que se hundieron en ella.

    Con (v - c) . n < -tolerance_mm, siendo c el punto mas cercano de la referencia y n su
    normal, el vertice se paso del margen interior y se proyecta a c - tolerance_mm * n
    (algoritmos, 3.5). El BVH de la referencia se construye una vez y corre en la GPU.
    """

    def __init__(
        self,
        reference_vertices,
        reference_faces,
        protected: np.ndarray,
        tolerance_mm: float = 0.0,
    ) -> None:
        projector = SurfaceProjector(reference_vertices, reference_faces)
        self._guard = gpu().InnerGuard(projector.surface, np.flatnonzero(protected), tolerance_mm)

    def apply(self, session) -> None:
        session.protect(self._guard)


def isotropic_remesh(mesh: Mesh, target_edge_mm: float, iterations: int = 3) -> Mesh:
    """Remallado isotropico de la superficie antes del suavizado previo (PyMeshLab)."""
    if target_edge_mm <= 0:
        raise AlgorithmError(
            "La longitud objetivo del remallado debe ser positiva.",
            stage=None,
            cause=f"remallado_mm = {target_edge_mm}",
            action="Usa una longitud de arista mayor que cero.",
        )
    if len(mesh.faces) == 0:
        return mesh
    try:
        return meshlab.apply(
            mesh,
            (
                "meshing_isotropic_explicit_remeshing",
                {
                    "iterations": iterations,
                    "targetlen": meshlab.pure_value(target_edge_mm),
                    "reprojectflag": True,
                },
            ),
        )
    except meshlab.filter_error() as exc:
        raise AlgorithmError(
            "Fallo el remallado isotropico.",
            stage=None,
            cause=str(exc),
            action="Prueba con otra longitud objetivo o desactiva el remallado.",
        ) from exc
