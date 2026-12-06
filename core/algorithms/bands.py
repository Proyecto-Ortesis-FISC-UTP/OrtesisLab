"""Tramos axiales de patron sobre la ortesis (patron por defecto + bandas inicio/fin).

Cada tramo queda definido por un punto de inicio y un punto de fin marcados sobre
la malla. El eje es la normal del plano que mejor ajusta el lazo de borde mas largo
de la cara interna, orientada hacia el centro de la pieza. Cada extremo define una
cota sobre ese eje y un corte plano cerrado; la banda intermedia recibe el patron
del tramo y el resto de la pieza conserva el patron por defecto.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np

from core.algorithms import mesh_ops
from core.algorithms.patterns import PlaneCut, Surface, SurfaceIndex
from core.errors import BlockingRuleError
from core.model.config import Band, Zone
from core.model.mesh import Mesh

MIN_BAND_SPAN_MM = 1.0  # separacion minima entre inicio y fin sobre el eje
OVERLAP_TOL_MM = 0.05  # tolerancia numerica al comprobar solapamiento entre tramos
DEFAULT_DIVISION_RIB_MM = 3.0


@dataclass(frozen=True)
class BandCurves:
    """Dos curvas cerradas sobre la superficie en las cotas de inicio y fin de un tramo."""

    start_curve: tuple[tuple[float, float, float], ...]
    end_curve: tuple[tuple[float, float, float], ...]
    start_coord: float
    end_coord: float


@dataclass(frozen=True)
class BandCompilation:
    """Resultado de compilar los tramos a cortes planos y zonas listas para `ZoneBuilder`."""

    cuts: tuple[PlaneCut, ...]
    zones: tuple[Zone, ...]
    default: Zone


class BandCompiler:
    """Calcula el eje de la abertura, las curvas de cada tramo y su compilacion a zonas."""

    @staticmethod
    def axis(surface: Surface) -> np.ndarray:
        """Normal unitaria del plano que mejor ajusta el borde mas largo, hacia el centro."""
        loops = mesh_ops.boundary_loops(surface.vertices, surface.faces)
        center = surface.vertices.mean(axis=0)
        if loops:
            border = surface.vertices[loops[0]]
            border_center = border.mean(axis=0)
            _, _, vh = np.linalg.svd(border - border_center, full_matrices=False)
            normal = vh[-1]
            if float(np.dot(center - border_center, normal)) < 0:
                normal = -normal
        else:
            # Malla cerrada (por ejemplo, la esfera de pruebas): eje principal mas largo.
            _, _, vh = np.linalg.svd(surface.vertices - center, full_matrices=False)
            normal = vh[0]
        return normal / max(float(np.linalg.norm(normal)), 1e-15)

    @staticmethod
    def _slice_curve(surface: Surface, axis: np.ndarray, coord: float) -> tuple[tuple[float, float, float], ...]:
        """Curva cerrada mas larga donde la superficie corta el plano `x · axis = coord`."""
        vertices, faces = surface.vertices, surface.faces
        if len(faces) == 0:
            return ()
        dist = vertices @ axis - coord
        eps = 1e-6 * max(1.0, float(np.abs(vertices).max()))
        dist = np.where(np.abs(dist) < eps, 0.0, dist)

        # Cada punto de la curva se identifica por la arista (u, v) o vertice (u, u) donde nace.
        points: dict[tuple[int, int], np.ndarray] = {}
        neighbors: dict[tuple[int, int], list[tuple[int, int]]] = {}

        def edge_point(u: int, v: int) -> tuple[int, int]:
            key = (u, v) if u < v else (v, u)
            if key not in points:
                t = float(dist[u] / (dist[u] - dist[v]))
                points[key] = vertices[u] + t * (vertices[v] - vertices[u])
            return key

        def vert_point(u: int) -> tuple[int, int]:
            key = (u, u)
            if key not in points:
                points[key] = vertices[u]
            return key

        for tri in faces:
            d0, d1, d2 = float(dist[tri[0]]), float(dist[tri[1]]), float(dist[tri[2]])
            if (d0 > 0 and d1 > 0 and d2 > 0) or (d0 < 0 and d1 < 0 and d2 < 0):
                continue
            hits: list[tuple[int, int]] = []
            for a, b, da, db in (
                (int(tri[0]), int(tri[1]), d0, d1),
                (int(tri[1]), int(tri[2]), d1, d2),
                (int(tri[2]), int(tri[0]), d2, d0),
            ):
                if da == 0.0:
                    hits.append(vert_point(a))
                elif (da > 0.0 and db < 0.0) or (da < 0.0 and db > 0.0):
                    hits.append(edge_point(a, b))
            # Quitar duplicados preservando orden
            unique_hits: list[tuple[int, int]] = []
            for h in hits:
                if h not in unique_hits:
                    unique_hits.append(h)
            if len(unique_hits) == 2:
                p, q = unique_hits
                neighbors.setdefault(p, []).append(q)
                neighbors.setdefault(q, []).append(p)

        if not neighbors:
            return ()

        # Encadenar segmentos en polilineas y elegir la mas larga.
        visited: set[tuple[tuple[int, int], tuple[int, int]]] = set()
        best: list[np.ndarray] = []
        best_len = -1.0

        def edge_id(a: tuple[int, int], b: tuple[int, int]):
            return (a, b) if a < b else (b, a)

        for start in list(neighbors):
            for nxt in neighbors[start]:
                eid = edge_id(start, nxt)
                if eid in visited:
                    continue
                chain = [start, nxt]
                visited.add(eid)
                while True:
                    cur = chain[-1]
                    following = [k for k in neighbors.get(cur, ()) if edge_id(cur, k) not in visited]
                    if not following:
                        break
                    step = following[0]
                    visited.add(edge_id(cur, step))
                    chain.append(step)
                    if step == chain[0]:
                        break
                coords = [points[k] for k in chain]
                length = float(
                    sum(np.linalg.norm(coords[i + 1] - coords[i]) for i in range(len(coords) - 1))
                )
                if length > best_len:
                    best_len = length
                    best = coords
        return tuple((float(p[0]), float(p[1]), float(p[2])) for p in best)

    def _project_range(
        self, surface: Surface, axis: np.ndarray, start: tuple[float, float, float], end: tuple[float, float, float]
    ) -> tuple[float, float]:
        index = SurfaceIndex(surface.vertices, surface.faces)
        _, snapped, _ = index.locate(np.asarray([start, end], dtype=np.float64))
        c0, c1 = float(snapped[0] @ axis), float(snapped[1] @ axis)
        lo, hi = (c0, c1) if c0 <= c1 else (c1, c0)
        if hi - lo < MIN_BAND_SPAN_MM:
            raise BlockingRuleError(
                "El inicio y el fin del tramo estan demasiado cerca sobre el eje de la ortesis.",
                stage="patrones",
                cause=f"separacion = {hi - lo:.2f} mm (minimo {MIN_BAND_SPAN_MM:g} mm)",
                action="Separa el punto de inicio y el punto de fin a lo largo de la pieza.",
            )
        return lo, hi

    def curves(
        self, mesh: Mesh, start: tuple[float, float, float], end: tuple[float, float, float]
    ) -> BandCurves:
        """Calcula las dos curvas cerradas de un tramo para dibujarlas en el visor."""
        surface = Surface.of(mesh)
        if len(surface.faces) == 0:
            return BandCurves((), (), 0.0, 0.0)
        axis = self.axis(surface)
        lo, hi = self._project_range(surface, axis, start, end)
        return BandCurves(
            start_curve=self._slice_curve(surface, axis, lo),
            end_curve=self._slice_curve(surface, axis, hi),
            start_coord=lo,
            end_coord=hi,
        )

    def validate_no_overlap(self, mesh: Mesh, bands: Sequence[Band]) -> list[tuple[Band, float, float]]:
        """Proyecta cada tramo al eje y rechaza cualquier solapamiento entre dos tramos."""
        if not bands:
            return []
        surface = Surface.of(mesh)
        if len(surface.faces) == 0:
            return []
        axis = self.axis(surface)
        ranges = [(band, *self._project_range(surface, axis, band.start, band.end)) for band in bands]
        ranges.sort(key=lambda item: item[1])
        for (prev_band, _prev_lo, prev_hi), (curr_band, curr_lo, _curr_hi) in zip(ranges[:-1], ranges[1:]):
            if curr_lo < prev_hi - OVERLAP_TOL_MM:
                raise BlockingRuleError(
                    "Dos tramos se solapan a lo largo de la ortesis.",
                    stage="patrones",
                    cause=f"Los tramos '{prev_band.id}' y '{curr_band.id}' comparten parte del eje.",
                    action="Ajusta el inicio o el fin para que los tramos no se superpongan.",
                )
        return ranges

    def compile(self, mesh: Mesh, default_zone: Zone, bands: Sequence[Band]) -> BandCompilation:
        """Compila los tramos a cortes planos y zonas; el resto de la pieza usa `default_zone`."""
        surface = Surface.of(mesh)
        if not bands or len(surface.faces) == 0:
            return BandCompilation((), (default_zone,), default_zone)
        axis = self.axis(surface)
        ranges = self.validate_no_overlap(mesh, bands)
        face_centers = surface.vertices[surface.faces].mean(axis=1)
        face_coords = face_centers @ axis

        cuts: list[PlaneCut] = []
        zones: list[Zone] = []
        for band, lo, hi in ranges:
            rib = float(band.rib_width_mm or default_zone.rib_width_mm or DEFAULT_DIVISION_RIB_MM)
            cuts.append(PlaneCut(f"{band.id}-inicio", lo * axis, axis, rib))
            cuts.append(PlaneCut(f"{band.id}-fin", hi * axis, axis, rib))
            inside = np.flatnonzero((face_coords > lo) & (face_coords < hi))
            if len(inside) == 0:
                raise BlockingRuleError(
                    "Un tramo no encierra ninguna cara de la superficie.",
                    stage="patrones",
                    cause=f"El tramo '{band.id}' entre {lo:.1f} y {hi:.1f} mm quedo vacio.",
                    action="Separa los puntos de inicio y fin del tramo.",
                )
            mid = 0.5 * (lo + hi)
            pick = int(inside[np.argmin(np.abs(face_coords[inside] - mid))])
            pt = face_centers[pick]
            zones.append(band.to_zone((float(pt[0]), float(pt[1]), float(pt[2]))))
        return BandCompilation(tuple(cuts), tuple(zones), default_zone)
