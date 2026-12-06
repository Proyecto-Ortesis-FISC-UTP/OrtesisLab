"""Recorte suave del contorno (RF-35): suavizador de Whittaker con restriccion unilateral.

1. El borde del escaneo se remuestrea cada 0,5 mm (referencia P0).
2. La curva P minimiza el ajuste al objetivo mas la curvatura (Eilers, 2003):
   (I + escala^4 D2^T D2) P = Q, cerrada.
3. Donde la curva quedaria a menos de `recorte_min_mm` hacia adentro del borde, el
   objetivo Q se empuja hacia adentro y se resuelve de nuevo: la curva pasa por
   debajo de las muescas y nunca sale del escaneo (algoritmos, 2.5).
4. La malla se corta por la isolinea s = 0 de s(v) = (v - q)·b_q, con q el punto mas
   cercano de la curva y b su direccion hacia adentro. Solo se quita lo que esta
   conectado al borde original.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.sparse import coo_matrix, eye
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import splu
from scipy.spatial import cKDTree

from core.algorithms import mesh_ops
from core.errors import InvalidTrimError
from core.model.mesh import Mesh

SAMPLE_STEP_MM = 0.5  # paso del remuestreo del borde
GAUSS_MM = 2.0  # suavizado de normales y tangentes antes de calcular "hacia adentro"
MAX_ITERS = 30  # iteraciones del empuje del objetivo
PUSH = 1.5  # sobre-relajacion del empuje: converge en menos iteraciones
CLEARANCE_MM = 0.05  # tolerancia numerica de la restriccion unilateral
FAR_MM = 25.0  # mas lejos de la curva el signo de s no es fiable: se toma como adentro
SLIVER_FRACTION = 0.01  # piezas sueltas menores que esto (del area) son astillas del corte
_STAGE = "reparacion"


# ------------------------------------------------------------------ parametros
@dataclass(frozen=True)
class ExtraCut:
    """Recorte adicional con forma de campana alrededor de `point` (RF-35, recortes_extra)."""

    point: np.ndarray
    depth_mm: float
    width_mm: float

    @classmethod
    def from_dict(cls, data: dict) -> "ExtraCut":
        return cls(
            point=np.asarray(data["punto"], dtype=np.float64),
            depth_mm=float(data["profundidad_mm"]),
            width_mm=float(data["ancho_mm"]),
        )


@dataclass(frozen=True)
class ContourParams:
    active: bool = True
    scale_mm: float = 8.0
    min_trim_mm: float = 1.0
    extras: tuple[ExtraCut, ...] = ()

    @classmethod
    def from_dict(cls, data: dict | None) -> "ContourParams":
        data = data or {}
        default = cls()
        return cls(
            active=bool(data.get("activo", default.active)),
            scale_mm=float(data.get("escala_mm", default.scale_mm)),
            min_trim_mm=float(data.get("recorte_min_mm", default.min_trim_mm)),
            extras=tuple(ExtraCut.from_dict(item) for item in data.get("recortes_extra") or []),
        )

    def with_extras(self, extras: Iterable[ExtraCut]) -> "ContourParams":
        return replace(self, extras=self.extras + tuple(extras))

    @property
    def trims(self) -> bool:
        """Hay algo que recortar: el recorte esta activo o hay recortes extra."""
        return self.active or bool(self.extras)

    def min_depth(self, reference: np.ndarray) -> np.ndarray:
        """Recorte minimo en cada punto del borde: el general mas las campanas de los extras."""
        base = self.min_trim_mm if self.active else 0.0
        depth = np.full(len(reference), base)
        for extra in self.extras:
            along = np.linalg.norm(reference - extra.point, axis=1)
            bell = extra.depth_mm * np.exp(-0.5 * (along / max(extra.width_mm, 1e-6)) ** 2)
            depth = np.maximum(depth, base + bell)
        return depth


# ------------------------------------------------------------------ resultados
@dataclass(frozen=True)
class TrimLine:
    points: np.ndarray  # curva de corte, cerrada
    inward: np.ndarray  # direccion hacia adentro en cada punto
    max_trim_mm: float  # cuanto entra la curva, como maximo, desde el borde
    min_clearance_mm: float  # holgura minima sobre el recorte pedido (>= 0 si se cumple)


@dataclass(frozen=True)
class TrimOutcome:
    mesh: Mesh
    line: TrimLine | None = None
    area_removed_mm2: float = 0.0

    @property
    def max_trim_mm(self) -> float:
        return self.line.max_trim_mm if self.line is not None else 0.0


# ------------------------------------------------------------------ la curva
def _resample_closed(points: np.ndarray, step: float) -> np.ndarray:
    closed = np.vstack((points, points[:1]))
    distance = np.concatenate(([0.0], np.cumsum(np.linalg.norm(np.diff(closed, axis=0), axis=1))))
    count = int(distance[-1] / step)
    if count < 8:
        return points
    samples = np.linspace(0.0, distance[-1], count, endpoint=False)
    return np.stack([np.interp(samples, distance, closed[:, axis]) for axis in range(3)], axis=1)


def _whittaker_solver(n: int, scale_mm: float, step: float):
    """Factoriza (I + escala^4 D2^T D2) una vez; D2 es la segunda diferencia de la curva cerrada."""
    index = np.arange(n)
    second = coo_matrix(
        (
            np.concatenate((np.ones(n), -2 * np.ones(n), np.ones(n))),
            (np.tile(index, 3), np.concatenate(((index - 1) % n, index, (index + 1) % n))),
        ),
        shape=(n, n),
    ).tocsr() / step**2
    factor = splu((eye(n) + scale_mm**4 * (second.T @ second)).tocsc())
    return lambda target: np.stack([factor.solve(target[:, axis]) for axis in range(3)], axis=1)


def _inward(vertices: np.ndarray, faces: np.ndarray, loop: np.ndarray, reference: np.ndarray) -> np.ndarray:
    """Direccion tangente a la superficie, perpendicular al borde y hacia la malla."""
    sigma = GAUSS_MM / SAMPLE_STEP_MM
    tree = cKDTree(vertices)
    normal = gaussian_filter1d(mesh_ops.vertex_normals(vertices, faces)[tree.query(reference)[1]], sigma, axis=0, mode="wrap")
    tangent = gaussian_filter1d(np.roll(reference, -1, axis=0) - np.roll(reference, 1, axis=0), sigma, axis=0, mode="wrap")
    inward = np.cross(normal, tangent)
    inward /= np.maximum(np.linalg.norm(inward, axis=1, keepdims=True), 1e-15)
    # Si 2 mm "hacia adentro" cae sobre el borde, el sentido esta invertido.
    from_border = mesh_ops.geodesic_from(vertices, faces, loop)
    if float(np.median(from_border[tree.query(reference + 2.0 * inward)[1]])) < 1.0:
        inward = -inward
    return inward


class _Surface:
    """Proyeccion al punto mas cercano de la malla, entre las caras de centro mas cercano."""

    CANDIDATES = 8

    def __init__(self, vertices: np.ndarray, faces: np.ndarray) -> None:
        self.corners = [vertices[faces[:, k]] for k in range(3)]
        self.tree = cKDTree(vertices[faces].mean(axis=1))

    def snap(self, points: np.ndarray) -> np.ndarray:
        k = min(self.CANDIDATES, len(self.corners[0]))
        candidates = self.tree.query(points, k=k)[1].reshape(len(points), k)
        repeated = np.repeat(points, k, axis=0)
        flat = candidates.ravel()
        closest = mesh_ops.closest_on_triangles(repeated, *(corner[flat] for corner in self.corners))
        closest = closest.reshape(len(points), k, 3)
        best = np.argmin(np.linalg.norm(closest - points[:, None, :], axis=2), axis=1)
        return closest[np.arange(len(points)), best]


def _trim_line(vertices: np.ndarray, faces: np.ndarray, params: ContourParams) -> TrimLine | None:
    loop = mesh_ops.outer_loop(vertices, faces)
    if loop is None:
        return None
    reference = _resample_closed(vertices[loop], SAMPLE_STEP_MM)
    if len(reference) < 8:
        return None
    inward = _inward(vertices, faces, loop, reference)
    min_depth = params.min_depth(reference)

    def shortfall(curve: np.ndarray) -> np.ndarray:
        return min_depth - np.sum((curve - reference) * inward, axis=1)

    solve = _whittaker_solver(len(reference), params.scale_mm, SAMPLE_STEP_MM)
    target = reference + min_depth[:, None] * inward
    for _ in range(MAX_ITERS):
        curve = solve(target)
        short = shortfall(curve)
        if short.max() < CLEARANCE_MM:
            break
        target = target + PUSH * np.clip(short, 0.0, None)[:, None] * inward

    # La curva suavizada se despega de la superficie y se proyecta sobre ella. Donde
    # proyectar le quitaria recorte, el punto se empuja hacia adentro y se reintenta;
    # si aun asi no cabe, queda fuera de la superficie (el corte solo usa su posicion).
    surface = _Surface(vertices, faces)
    for _ in range(5):
        curve = curve + np.clip(shortfall(curve), 0.0, None)[:, None] * inward
        snapped = surface.snap(curve)
        fits = shortfall(snapped) < CLEARANCE_MM
        curve = np.where(fits[:, None], snapped, curve)
        if fits.all():
            break

    depth = np.sum((curve - reference) * inward, axis=1)
    return TrimLine(curve, inward, float(depth.max()), float((depth - min_depth).min()))


# ------------------------------------------------------------------ el corte
def _removal_field(vertices: np.ndarray, faces: np.ndarray, line: TrimLine, border: np.ndarray) -> np.ndarray:
    """Campo con signo: > 0 se conserva, < 0 se quita. Solo se quita lo conectado al borde."""
    far, nearest = cKDTree(line.points).query(vertices)
    signed = np.sum((vertices - line.points[nearest]) * line.inward[nearest], axis=1)
    signed[far > FAR_MM] = FAR_MM
    outside = signed <= 0.0
    edges = mesh_ops.unique_edges(faces)
    edges = edges[outside[edges[:, 0]] & outside[edges[:, 1]]]
    n = len(vertices)
    labels = connected_components(coo_matrix((np.ones(len(edges)), (edges[:, 0], edges[:, 1])), shape=(n, n)), directed=False)[1]
    remove = outside & np.isin(labels, labels[border[outside[border]]])
    return np.where(remove, np.minimum(signed, -1e-6), np.maximum(signed, 1e-6))


def _cut_along_zero(vertices: np.ndarray, faces: np.ndarray, field: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Conserva field > 0 y parte los triangulos que cruzan la isolinea field = 0."""
    keep = field > 0.0
    new_points: list[np.ndarray] = []
    on_edge_cache: dict[tuple[int, int], int] = {}

    def on_edge(i: int, j: int) -> int:
        key = (min(i, j), max(i, j))
        if key not in on_edge_cache:
            t = float(np.clip(field[i] / (field[i] - field[j]), 0.0, 1.0))
            on_edge_cache[key] = len(vertices) + len(new_points)
            new_points.append(vertices[i] + t * (vertices[j] - vertices[i]))
        return on_edge_cache[key]

    added: list[list[int]] = []
    for tri in faces[keep[faces].any(axis=1) & ~keep[faces].all(axis=1)]:
        flags = keep[tri]
        odd = int(np.argmax(flags != (flags.sum() == 2)))  # el vertice distinto de los otros dos
        a, b, c = int(tri[odd]), int(tri[(odd + 1) % 3]), int(tri[(odd + 2) % 3])
        if flags[odd]:  # uno adentro: queda un triangulo
            added.append([a, on_edge(a, b), on_edge(a, c)])
        else:  # dos adentro: quedan dos
            pb, pc = on_edge(a, b), on_edge(a, c)
            added += [[pb, b, c], [pb, c, pc]]
    out_vertices = np.vstack([vertices, *new_points]) if new_points else vertices
    out_faces = np.vstack([faces[keep[faces].all(axis=1)], np.asarray(added, dtype=faces.dtype).reshape(-1, 3)])
    return out_vertices, out_faces


def _main_piece(mesh: Mesh) -> Mesh | None:
    """Conserva la pieza mayor. Las astillas que deja el corte junto a un borde dentado se
    descartan; si lo que se separa es grande, el recorte no es valido (None)."""
    if len(mesh.faces) == 0:
        return None
    labels = mesh_ops.face_labels(mesh.faces)
    area = np.bincount(labels, weights=mesh_ops.face_areas(mesh.vertices, mesh.faces))
    main = int(np.argmax(area))
    if area.sum() - area[main] > SLIVER_FRACTION * area[main]:
        return None
    return mesh_ops.compact(mesh.vertices, mesh.faces[labels == main])


class ContourTrimmer:
    def trim_line(self, mesh: Mesh, params: ContourParams) -> TrimLine | None:
        """La curva de corte, sin cortar (vista previa). None si la malla no tiene contorno."""
        return _trim_line(mesh.vertices, mesh.faces, params)

    def trim(self, mesh: Mesh, line: TrimLine) -> Mesh:
        border = mesh_ops.outer_loop(mesh.vertices, mesh.faces)
        if border is None:
            return mesh
        field = _removal_field(mesh.vertices, mesh.faces, line, border)
        result = _main_piece(mesh_ops.compact(*_cut_along_zero(mesh.vertices, mesh.faces, field)))
        if result is None:
            raise InvalidTrimError(
                "El recorte dejaria la pieza en varias partes o sin superficie.",
                stage=_STAGE,
                cause="el corte separo una parte grande de la pieza",
                action="Baja recorte_min_mm o escala_mm.",
            )
        return result

    def apply(self, mesh: Mesh, params: ContourParams) -> TrimOutcome:
        if not params.trims:
            return TrimOutcome(mesh)
        line = self.trim_line(mesh, params)
        if line is None:
            return TrimOutcome(mesh)
        trimmed = self.trim(mesh, line)
        removed = mesh_ops.surface_area(mesh.vertices, mesh.faces) - mesh_ops.surface_area(trimmed.vertices, trimmed.faces)
        return TrimOutcome(trimmed, line, max(0.0, removed))
