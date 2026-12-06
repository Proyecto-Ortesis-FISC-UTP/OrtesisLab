"""Eliminar y rellenar una zona (RF-36).

Los vertices de la zona se reemplazan por la superficie mas lisa que empalma con la
de alrededor: el fairing bi-armonico de Botsch y Kobbelt (2004). Se minimiza la
energia de curvatura K = L^T M^-1 L (L laplaciano cotangente, M masa concentrada)
con los vertices de fuera fijos:

    K_ZZ x_Z = -K_ZF x_F

Como los vertices fijos rodean la zona por varios anillos, el parche continua la
posicion y la pendiente del borde. Se resuelve sobre los vertices que la zona ya
tiene: con la densidad del escaneo da el mismo parche que borrar, triangular y
refinar, sin facetas y en una fraccion del tiempo (algoritmos, 2.6).

Una zona que toca el contorno no se rellena: el bi-laplaciano aplanaria las puntas.
Se convierte en un recorte extra del contorno (RN-14).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
from scipy.sparse import coo_matrix, diags
from scipy.sparse.linalg import splu
from scipy.spatial import cKDTree

from core.algorithms import mesh_ops
from core.algorithms.contour import ExtraCut
from core.errors import ImpossibleFillError, ParameterOutOfRangeError
from core.model.mesh import Mesh

MAX_CENTER_DISTANCE_MM = 1.0  # el centro tiene que estar sobre la malla
MAX_EXTRA_DEPTH_MM = 15.0  # limites del recorte extra en que se convierte una zona del borde
EXTRA_WIDTH_MM = (1.0, 30.0)
_STAGE = "reparacion"


@dataclass(frozen=True)
class FillZone:
    center: np.ndarray
    radius_mm: float
    contour_margin_mm: float = 4.0  # franja junto al contorno que no se mueve

    @classmethod
    def from_dict(cls, data: dict) -> "FillZone":
        return cls(
            center=np.asarray(data["centro"], dtype=np.float64),
            radius_mm=float(data["radio_mm"]),
            contour_margin_mm=float(data.get("margen_contorno_mm", cls.contour_margin_mm)),
        )


@dataclass(frozen=True)
class ZoneView:
    """Lo que dibuja la vista previa y lo que decide si la zona se rellena o se recorta."""

    inside: np.ndarray  # (n,) bool: vertices a distancia geodesica <= radio
    vertex_count: int
    area_mm2: float
    touches_contour: bool
    border: np.ndarray  # polilinea del borde de la zona, para dibujarla


@dataclass(frozen=True)
class FillResult:
    mesh: Mesh
    max_displacement_mm: float  # lo que mas se movio un vertice
    area_mm2: float  # area de la superficie que se reemplazo


# ------------------------------------------------------------------ fairing
def cotangent_laplacian(vertices: np.ndarray, faces: np.ndarray):
    """Laplaciano cotangente con diagonal negativa (Pinkall y Polthier, 1993)."""
    n = len(vertices)
    rows, cols, data = [], [], []
    for k in range(3):
        i, j, opposite = faces[:, k], faces[:, (k + 1) % 3], faces[:, (k + 2) % 3]
        u, v = vertices[i] - vertices[opposite], vertices[j] - vertices[opposite]
        cot = np.einsum("ij,ij->i", u, v) / np.maximum(np.linalg.norm(np.cross(u, v), axis=1), 1e-12)
        weight = 0.5 * np.clip(cot, -1e3, 1e3)
        rows += [i, j]
        cols += [j, i]
        data += [weight, weight]
    matrix = coo_matrix((np.concatenate(data), (np.concatenate(rows), np.concatenate(cols))), shape=(n, n)).tocsr()
    return matrix - diags(np.asarray(matrix.sum(axis=1)).ravel())


def lumped_mass(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """Un tercio del area de las caras incidentes (Meyer et al., 2003)."""
    third = mesh_ops.face_areas(vertices, faces) / 3.0
    mass = np.zeros(len(vertices))
    for k in range(3):
        np.add.at(mass, faces[:, k], third)
    return np.maximum(mass, 1e-12)


def biharmonic_fairing(vertices: np.ndarray, faces: np.ndarray, free: np.ndarray) -> np.ndarray:
    """Mueve los vertices `free` a la superficie bi-armonica que fijan los demas."""
    if not free.any():
        return vertices
    # Las filas de K de la zona solo usan L y M de la zona y su primer anillo; basta
    # con las caras que tocan esos vertices, no con toda la malla.
    ring = free.copy()
    ring[faces[free[faces].any(axis=1)].ravel()] = True
    local = faces[ring[faces].any(axis=1)]
    laplacian = cotangent_laplacian(vertices, local)
    stiffness = (laplacian.T @ diags(1.0 / lumped_mass(vertices, local)) @ laplacian).tocsr()
    zone, fixed = np.flatnonzero(free), np.flatnonzero(~free)
    block = stiffness[zone][:, zone] + diags(np.full(len(zone), 1e-10))
    rhs = -(stiffness[zone][:, fixed] @ vertices[fixed])
    try:
        factor = splu(block.tocsc())
        solved = np.column_stack([factor.solve(np.asarray(rhs[:, axis]).ravel()) for axis in range(3)])
    except RuntimeError as error:  # matriz singular: la zona no tiene borde fijo
        raise _fill_error("el sistema del fairing es singular") from error
    if not np.isfinite(solved).all():
        raise _fill_error("el fairing no convergio")
    out = vertices.copy()
    out[zone] = solved
    return out


def _fill_error(cause: str) -> ImpossibleFillError:
    return ImpossibleFillError(
        "La zona no se puede rellenar.",
        stage=_STAGE,
        cause=cause,
        action="Reduce el radio o mueve el centro.",
    )


# ------------------------------------------------------------------ zona
def _start_vertex(mesh: Mesh, point: np.ndarray) -> int:
    """Vertice desde el que se mide la zona. El centro tiene que estar sobre la malla."""
    nearest = int(cKDTree(mesh.vertices).query(point)[1])
    around = mesh.faces[(mesh.faces == nearest).any(axis=1)]
    corners = [mesh.vertices[around[:, k]] for k in range(3)]
    distance = float(np.linalg.norm(mesh_ops.closest_on_triangles(point, *corners) - point, axis=1).min()) if len(around) else np.inf
    distance = min(distance, float(np.linalg.norm(mesh.vertices[nearest] - point)))
    if distance > MAX_CENTER_DISTANCE_MM:
        raise ParameterOutOfRangeError(
            f"El centro de la zona tiene que estar a menos de {MAX_CENTER_DISTANCE_MM:g} mm de la malla.",
            stage=_STAGE,
            cause=f"distancia = {distance:.2f} mm",
            action="Acerca el centro a la superficie.",
        )
    return nearest


class ZoneFiller:
    def describe(self, mesh: Mesh, zone: FillZone) -> ZoneView:
        return self._describe(mesh, zone, mesh_ops.boundary_loops(mesh.vertices, mesh.faces))

    def _describe(self, mesh: Mesh, zone: FillZone, loops: list[np.ndarray]) -> ZoneView:
        start = _start_vertex(mesh, zone.center)
        geodesic = mesh_ops.geodesic_from(mesh.vertices, mesh.faces, np.array([start]), limit=zone.radius_mm * 1.5)
        inside = geodesic <= zone.radius_mm
        zone_faces = mesh.faces[inside[mesh.faces].all(axis=1)]
        zone_border = mesh_ops.boundary_loops(mesh.vertices, zone_faces)
        return ZoneView(
            inside=inside,
            vertex_count=int(inside.sum()),
            area_mm2=mesh_ops.surface_area(mesh.vertices, zone_faces),
            touches_contour=bool(loops) and bool(inside[loops[0]].any()),
            border=mesh.vertices[zone_border[0]] if zone_border else np.zeros((0, 3)),
        )

    def as_cut(self, mesh: Mesh, zone: FillZone, view: ZoneView) -> ExtraCut:
        """Recorte extra equivalente a una zona que toca el contorno (RN-14): llega tan
        hondo como la zona, centrado en el punto del contorno mas cercano al centro."""
        contour = mesh_ops.outer_loop(mesh.vertices, mesh.faces)
        if contour is None or not view.inside.any():
            raise _fill_error("la zona no toca ningun contorno")
        depth = float(mesh_ops.geodesic_from(mesh.vertices, mesh.faces, contour)[view.inside].max())
        on_contour = contour[view.inside[contour]]
        point = mesh.vertices[on_contour[np.argmin(np.linalg.norm(mesh.vertices[on_contour] - zone.center, axis=1))]]
        return ExtraCut(
            point=point.copy(),
            depth_mm=float(np.clip(depth if depth > 1e-6 else zone.radius_mm, 0.0, MAX_EXTRA_DEPTH_MM)),
            width_mm=float(np.clip(zone.radius_mm, *EXTRA_WIDTH_MM)),
        )

    def fill(self, mesh: Mesh, zone: FillZone, check_cancelled: Callable[[], None] = lambda: None) -> FillResult:
        """Rellena una zona interior. Las que tocan el contorno se recortan con `as_cut`."""
        loops = mesh_ops.boundary_loops(mesh.vertices, mesh.faces)
        view = self._describe(mesh, zone, loops)
        if view.touches_contour:
            raise ImpossibleFillError(
                "La zona toca el contorno: se recorta, no se rellena.",
                stage=_STAGE,
                action="Aplica la zona como recorte extra (RN-14).",
            )
        free = view.inside.copy()
        for loop in loops:
            free[loop] = False  # ningun borde se mueve
        if loops and zone.contour_margin_mm > 0:
            from_contour = mesh_ops.geodesic_from(
                mesh.vertices, mesh.faces, loops[0], limit=zone.contour_margin_mm
            )
            free &= from_contour >= zone.contour_margin_mm
        if not free.any():
            return FillResult(mesh, 0.0, 0.0)
        check_cancelled()
        moved = biharmonic_fairing(mesh.vertices, mesh.faces, free)
        replaced = mesh.faces[free[mesh.faces].any(axis=1)]
        return FillResult(
            mesh=Mesh.create(moved, mesh.faces, mesh.inner_face),
            max_displacement_mm=float(np.linalg.norm(moved[free] - mesh.vertices[free], axis=1).max()),
            area_mm2=mesh_ops.surface_area(mesh.vertices, replaced),
        )
