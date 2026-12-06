"""Proyectar lineas, formar zonas, generar celdas y perforar (RF-20 a RF-24).

Todas las piezas del patronado estan encapsuladas en sus clases:
- `LineProjector`: lleva una polilinea a S_h y valida cierre o llegada al borde.
- `ZoneBuilder`: subdivide S_h, inunda regiones, aplana cada zona con LSCM y
  calcula la region perforable descontando margen y nervios.
- `PatternGenerator` y sus cinco implementaciones (`PATTERN_REGISTRY`): teselan
  el plano 2D de cada zona.
- `Perforator`: recorta celdas con nervio, comprueba nervios delgados, construye
  los prismas cortadores 3D y ejecuta una sola diferencia con `manifold3d` (ADR-05),
  o genera la malla de vista previa sin perforar (RF-23).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, Sequence

import numpy as np
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.sparse.linalg import spsolve
from scipy.spatial import Voronoi, cKDTree

from core.algorithms import mesh_ops
from core.algorithms.solid import ManifoldAdapter
from core.algorithms.thickening import Offsetter
from core.errors import BlockingRuleError
from core.model.config import Line, Zone
from core.model.mesh import Mesh

Polygon2D = np.ndarray  # (k, 2) float64, coordenadas en el plano de la zona (mm)

SNAP_EDGE_MM = 0.5  # tolerancia para considerar que una linea abierta toca el borde
MAX_DISTORTION = 1.5  # distorsion de area local a partir de la cual se advierte
CAP_SEGMENTS = 12  # lados de los remates redondos en las franjas de nervio
PLANE_EPS = 1e-7
MIN_CELL_FRACTION = 0.15  # descarte de celdas recortadas por debajo del 15 %
LLOYD_ITERATIONS = 3
POISSON_ATTEMPTS = 30
CUTTER_MARGIN_MM = 0.5  # delta para que cada prisma atraviese el solido de lado a lado
PREVIEW_LIFT_MM = 0.15  # separacion de las tapas de vista previa sobre la cara exterior
MAX_SPLIT_DEPTH = 2  # subdivisiones maximas si un prisma no resulta manifold


# ------------------------------------------------------------------ geometria auxiliar
@dataclass(frozen=True)
class Surface:
    """Cara interna S_h con sus normales unitarias de engrosado."""

    vertices: np.ndarray
    faces: np.ndarray
    normals: np.ndarray

    @classmethod
    def of(cls, mesh: Mesh) -> "Surface":
        n = Offsetter.inner_count(mesh)
        if n is None:
            vertices, faces = mesh.vertices, mesh.faces
        else:
            vertices, faces = mesh.vertices[:n], mesh.faces[mesh.inner_face][:, ::-1]
        return cls(vertices, faces, mesh_ops.angle_weighted_normals(vertices, faces))

    def vertex_graph(self) -> csr_matrix:
        edges = mesh_ops.unique_edges(self.faces)
        weight = np.linalg.norm(self.vertices[edges[:, 0]] - self.vertices[edges[:, 1]], axis=1)
        n = len(self.vertices)
        return coo_matrix((weight, (edges[:, 0], edges[:, 1])), shape=(n, n)).tocsr()

    @staticmethod
    def shortest_path(graph: csr_matrix, source: int, target: int) -> list[int]:
        if source == target:
            return [source]
        dist, pred = dijkstra(graph, directed=False, indices=source, return_predecessors=True)
        if not np.isfinite(dist[target]):
            return []
        path = [target]
        while path[-1] != source:
            path.append(int(pred[path[-1]]))
        return path[::-1]

    def slice_plane(self, normal: np.ndarray, origin: np.ndarray) -> "Surface":
        """Parte los triangulos que cruza el plano para que ninguna cara lo atraviese."""
        vertices, faces, normals = self.vertices, self.faces, self.normals
        if len(faces) == 0:
            return self
        distance = (vertices - origin) @ normal
        eps = PLANE_EPS * max(1.0, float(np.abs(vertices).max()))
        distance = np.where(np.abs(distance) < eps, 0.0, distance)
        side = np.sign(distance)
        face_side = side[faces]
        straddle = (face_side > 0).any(axis=1) & (face_side < 0).any(axis=1)
        if not straddle.any():
            return self

        cut = faces[straddle]
        cut_side = face_side[straddle]
        has_zero = (cut_side == 0).any(axis=1)
        special = np.where(
            has_zero,
            np.argmax(cut_side == 0, axis=1),
            np.argmax(cut_side == -cut_side.sum(axis=1, keepdims=True), axis=1),
        )
        rows = np.arange(len(cut))
        rotated = np.stack([cut[rows, (special + k) % 3] for k in range(3)], axis=1)
        a, b, c = rotated[:, 0], rotated[:, 1], rotated[:, 2]

        first_end = np.where(has_zero, b, a)
        second_end = np.where(has_zero, c, b)
        pairs = np.concatenate(
            (np.stack((first_end, second_end), axis=1), np.stack((a, c), axis=1)[~has_zero])
        )
        low, high = np.minimum(pairs[:, 0], pairs[:, 1]), np.maximum(pairs[:, 0], pairs[:, 1])
        keys = low.astype(np.int64) * len(vertices) + high
        unique, first_index, inverse = np.unique(keys, return_index=True, return_inverse=True)
        lo, hi = low[first_index], high[first_index]
        t = distance[lo] / (distance[lo] - distance[hi])
        new_vertices = vertices[lo] + t[:, None] * (vertices[hi] - vertices[lo])
        new_normals = normals[lo] + t[:, None] * (normals[hi] - normals[lo])
        new_ids = len(vertices) + np.arange(len(unique))
        edge_vertex = new_ids[inverse]

        x_first = edge_vertex[: len(cut)]
        x_two = edge_vertex[len(cut) :]

        pieces = [faces[~straddle]]
        z = np.flatnonzero(has_zero)
        if len(z):
            pieces.append(np.stack((a[z], b[z], x_first[z]), axis=1))
            pieces.append(np.stack((a[z], x_first[z], c[z]), axis=1))
        nz = np.flatnonzero(~has_zero)
        if len(nz):
            pieces.append(np.stack((a[nz], x_first[nz], x_two), axis=1))
            pieces.append(np.stack((x_first[nz], b[nz], c[nz]), axis=1))
            pieces.append(np.stack((x_first[nz], c[nz], x_two), axis=1))

        out_normals = np.concatenate((normals, new_normals))
        out_normals /= np.maximum(np.linalg.norm(out_normals, axis=1, keepdims=True), 1e-15)
        return Surface(
            np.concatenate((vertices, new_vertices)),
            np.concatenate(pieces).astype(faces.dtype),
            out_normals,
        )


@dataclass(frozen=True)
class EdgeTable:
    """Aristas sin direccion de una malla y las caras que las comparten."""

    keys: np.ndarray
    base: int
    first: np.ndarray
    second: np.ndarray
    counts: np.ndarray

    @classmethod
    def of(cls, faces: np.ndarray) -> "EdgeTable":
        m = len(faces)
        keys, base = mesh_ops.edge_keys(faces)
        unique, inverse, counts = np.unique(keys, return_inverse=True, return_counts=True)
        order = np.argsort(inverse, kind="stable")
        owner = (np.arange(3 * m) % m)[order]
        start = np.concatenate(([0], np.cumsum(counts)))[:-1]
        second = np.where(counts >= 2, owner[np.minimum(start + 1, len(owner) - 1)], -1)
        return cls(unique, base, owner[start], second, counts)

    def index(self, a: np.ndarray, b: np.ndarray) -> np.ndarray:
        keys = np.minimum(a, b).astype(np.int64) * self.base + np.maximum(a, b)
        position = np.minimum(np.searchsorted(self.keys, keys), len(self.keys) - 1)
        return np.where(self.keys[position] == keys, position, -1)


class SurfaceIndex:
    """Busca la cara y el punto mas cercano sobre una superficie triangulada."""

    CANDIDATES = 8

    def __init__(self, vertices: np.ndarray, faces: np.ndarray) -> None:
        self.vertices, self.faces = vertices, faces
        self._tree = cKDTree(vertices[faces].mean(axis=1))

    def locate(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        points = np.atleast_2d(points)
        k = min(self.CANDIDATES, len(self.faces))
        _, candidates = self._tree.query(points, k=k)
        candidates = candidates.reshape(len(points), k)
        tri = self.vertices[self.faces[candidates]]
        repeated = np.repeat(points, k, axis=0)
        closest = mesh_ops.closest_on_triangles(
            repeated,
            tri[:, :, 0].reshape(-1, 3),
            tri[:, :, 1].reshape(-1, 3),
            tri[:, :, 2].reshape(-1, 3),
        ).reshape(len(points), k, 3)
        distance = np.linalg.norm(closest - points[:, None, :], axis=2)
        best = np.argmin(distance, axis=1)
        rows = np.arange(len(points))
        return candidates[rows, best], closest[rows, best], distance[rows, best]


@dataclass(frozen=True)
class PlaneCut:
    """Plano de corte que separa dos zonas con un nervio continuo (usado por los tramos)."""

    id: str
    origin: np.ndarray
    normal: np.ndarray
    rib_width_mm: float


@dataclass(frozen=True)
class Patch:
    """Zona abierta y aplanada: mapeo bidireccional entre el plano 2D (mm) y S_h."""

    vertices: np.ndarray
    faces: np.ndarray
    normals: np.ndarray
    uv: np.ndarray
    _tree: Any = field(default=None, repr=False, compare=False)

    def lift(self, points_uv: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Lleva puntos 2D a S_h con coordenadas baricentricas; devuelve (posicion, normal)."""
        points_uv = np.atleast_2d(points_uv)
        tree = self._tree if self._tree is not None else cKDTree(self.uv[self.faces].mean(axis=1))
        k = min(12, len(self.faces))
        _, candidates = tree.query(points_uv, k=k)
        candidates = candidates.reshape(len(points_uv), k)
        tri = self.uv[self.faces[candidates]]
        a, b, c = tri[:, :, 0], tri[:, :, 1], tri[:, :, 2]
        p = points_uv[:, None, :]
        d = (b[..., 1] - c[..., 1]) * (a[..., 0] - c[..., 0]) + (c[..., 0] - b[..., 0]) * (a[..., 1] - c[..., 1])
        d = np.where(np.abs(d) < 1e-18, 1e-18, d)
        l0 = ((b[..., 1] - c[..., 1]) * (p[..., 0] - c[..., 0]) + (c[..., 0] - b[..., 0]) * (p[..., 1] - c[..., 1])) / d
        l1 = ((c[..., 1] - a[..., 1]) * (p[..., 0] - c[..., 0]) + (a[..., 0] - c[..., 0]) * (p[..., 1] - c[..., 1])) / d
        bary = np.stack((l0, l1, 1 - l0 - l1), axis=2)
        best = np.argmax(bary.min(axis=2), axis=1)
        rows = np.arange(len(points_uv))
        weights = np.clip(bary[rows, best], 0.0, None)
        weights /= np.maximum(weights.sum(axis=1, keepdims=True), 1e-15)
        corners = self.faces[candidates[rows, best]]
        position = np.einsum("pk,pkc->pc", weights, self.vertices[corners])
        normal = np.einsum("pk,pkc->pc", weights, self.normals[corners])
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-15)
        return position, normal


# ------------------------------------------------------------------ proyeccion de lineas
@dataclass(frozen=True)
class ProjectedPolyline:
    points: tuple[tuple[float, float, float], ...]
    length_mm: float
    valid: bool
    reason: str | None = None


class LineProjector:
    """Proyecta puntos a S_h y construye el camino mas corto sobre la superficie (algoritmos, 5.1)."""

    def project(
        self, mesh: Mesh, points: Sequence[tuple[float, float, float]], closed: bool
    ) -> ProjectedPolyline:
        surface = Surface.of(mesh)
        pts = np.asarray(points, dtype=np.float64).reshape(-1, 3)
        if len(surface.faces) == 0 or len(pts) == 0:
            return ProjectedPolyline((), 0.0, False, "La malla no tiene superficie.")
        _, snapped, _ = SurfaceIndex(surface.vertices, surface.faces).locate(pts)
        tree = cKDTree(surface.vertices)
        anchors = tree.query(snapped)[1]
        graph = surface.vertex_graph()

        sequence = list(anchors) + ([anchors[0]] if closed and len(anchors) > 1 else [])
        path: list[int] = [int(sequence[0])]
        for source, target in zip(sequence[:-1], sequence[1:]):
            segment = Surface.shortest_path(graph, int(source), int(target))
            if not segment:
                return ProjectedPolyline((), 0.0, False, "Dos puntos no estan conectados en la superficie.")
            path.extend(segment[1:])

        reason = None
        if not closed:
            loops = mesh_ops.boundary_loops(surface.vertices, surface.faces)
            if not loops:
                reason = "La superficie no tiene borde: la linea debe cerrarse sobre si misma."
            else:
                boundary = np.unique(np.concatenate(loops))
                btree = cKDTree(surface.vertices[boundary])
                gaps = [float(btree.query(snapped[i])[0]) for i in (0, -1)]
                if max(gaps) > SNAP_EDGE_MM:
                    reason = (
                        f"Los extremos quedan a {max(gaps):.1f} mm del borde (maximo {SNAP_EDGE_MM:g} mm): "
                        "la linea debe llegar de borde a borde."
                    )
        coords = surface.vertices[path]
        length = float(np.linalg.norm(np.diff(coords, axis=0), axis=1).sum()) if len(path) > 1 else 0.0
        return ProjectedPolyline(
            points=tuple((float(p[0]), float(p[1]), float(p[2])) for p in coords),
            length_mm=length,
            valid=reason is None,
            reason=reason,
        )


# ------------------------------------------------------------------ zonas y parametrizacion
@dataclass(frozen=True)
class Region:
    """Zona aplanada con su mapa a 3D y la region perforable reducida en 2D."""

    zone: Zone
    region_uv: Polygon2D
    patch: Patch | None = None
    perforable: Any = None  # CrossSection 2D de manifold3d
    distortion: float = 1.0


class ZoneBuilder:
    """Divide S_h en zonas, aplana cada zona con LSCM y descuenta margen y nervios (5.2 a 5.4)."""

    @staticmethod
    def _ccw(polygon: np.ndarray) -> np.ndarray:
        x, y = polygon[:, 0], polygon[:, 1]
        area = 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))
        return polygon if area >= 0 else polygon[::-1]

    @staticmethod
    def _cut_edge_mask(surface: Surface, table: EdgeTable, cut: PlaneCut) -> np.ndarray:
        side = np.sign((surface.vertices[surface.faces] - cut.origin) @ cut.normal).sum(axis=1)
        side = np.where(side == 0, 1.0, np.sign(side))
        interior = table.second >= 0
        mask = np.zeros(len(table.keys), dtype=bool)
        mask[interior] = side[table.first[interior]] != side[table.second[interior]]
        return mask

    @staticmethod
    def _flood_labels(surface: Surface, table: EdgeTable, division: np.ndarray) -> np.ndarray:
        link = (table.second >= 0) & ~division
        m = len(surface.faces)
        graph = coo_matrix(
            (np.ones(int(link.sum())), (table.first[link], table.second[link])), shape=(m, m)
        )
        return connected_components(graph, directed=False)[1]

    @staticmethod
    def _cut_open(faces: np.ndarray, n: int, path: list[int]) -> tuple[np.ndarray, list[int]]:
        faces = faces.copy()
        origin = list(range(n))
        seam = {frozenset(pair) for pair in zip(path[:-1], path[1:])}
        for vertex in path:
            incident = np.flatnonzero((faces == vertex).any(axis=1))
            parent = {int(f): int(f) for f in incident}

            def find(f: int) -> int:
                while parent[f] != f:
                    parent[f] = parent[parent[f]]
                    f = parent[f]
                return f

            for i, f in enumerate(incident):
                for g in incident[i + 1 :]:
                    shared = set(faces[f].tolist()) & set(faces[g].tolist())
                    if len(shared) == 2:
                        (other,) = shared - {vertex}
                        if frozenset((vertex, other)) not in seam:
                            parent[find(int(f))] = find(int(g))
            groups: dict[int, list[int]] = {}
            for f in incident:
                groups.setdefault(find(int(f)), []).append(int(f))
            for members in list(groups.values())[1:]:
                new_id = len(origin)
                origin.append(vertex)
                for f in members:
                    faces[f][faces[f] == vertex] = new_id
        return faces, origin

    def _open_to_disk(
        self, vertices: np.ndarray, faces: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[np.ndarray]]:
        origin = np.arange(len(vertices))
        loops = mesh_ops.boundary_loops(vertices, faces)
        while len(loops) > 1:
            edges = mesh_ops.unique_edges(faces)
            weight = np.linalg.norm(vertices[edges[:, 0]] - vertices[edges[:, 1]], axis=1)
            graph = coo_matrix(
                (weight, (edges[:, 0], edges[:, 1])), shape=(len(vertices), len(vertices))
            ).tocsr()
            main, other = loops[0], np.unique(np.concatenate(loops[1:]))
            dist, pred, _ = dijkstra(
                graph, directed=False, indices=main, return_predecessors=True, min_only=True
            )
            target = int(other[np.argmin(dist[other])])
            if not np.isfinite(dist[target]):
                raise BlockingRuleError(
                    "Una zona esta formada por piezas separadas y no se puede aplanar.",
                    stage="patrones",
                    action="Revisa las lineas o los tramos de la zona.",
                )
            path = [target]
            while pred[path[-1]] >= 0:
                path.append(int(pred[path[-1]]))
            path = path[::-1]
            cut_faces, extra = self._cut_open(faces, len(vertices), path)
            vertices = vertices[np.asarray(extra)]
            origin = origin[np.asarray(extra)]
            faces = cut_faces
            loops = mesh_ops.boundary_loops(vertices, faces)
        return vertices, faces, origin, loops

    @staticmethod
    def _lscm(vertices: np.ndarray, faces: np.ndarray, pins: tuple[int, int]) -> np.ndarray:
        """Mapas conformes por minimos cuadrados (Levy et al., 2002)."""
        n = len(vertices)
        a, b, c = (vertices[faces[:, k]] for k in range(3))
        e1, e2 = b - a, c - a
        length = np.maximum(np.linalg.norm(e1, axis=1), 1e-15)
        x1, y1 = length, np.zeros(len(faces))
        x2 = (e1 * e2).sum(1) / length
        y2 = np.linalg.norm(np.cross(e1, e2), axis=1) / length
        x0 = y0 = np.zeros(len(faces))
        area2 = np.maximum(x1 * y2 - x2 * y1, 1e-15)
        scale = 1.0 / np.sqrt(area2)
        coords = ((x0, y0), (x1, y1), (x2, y2))
        rows, cols, data = [], [], []
        m = len(faces)
        for j in range(3):
            xa, ya = coords[(j + 2) % 3]
            xb, yb = coords[(j + 1) % 3]
            wr, wi = (xa - xb) * scale, (ya - yb) * scale
            index = np.arange(m)
            rows += [index, index, index + m, index + m]
            cols += [faces[:, j], faces[:, j] + n, faces[:, j], faces[:, j] + n]
            data += [wr, -wi, wi, wr]
        system = coo_matrix(
            (np.concatenate(data), (np.concatenate(rows), np.concatenate(cols))),
            shape=(2 * m, 2 * n),
        ).tocsc()
        fixed = np.array([pins[0], pins[1], pins[0] + n, pins[1] + n])
        span = float(np.linalg.norm(vertices[pins[0]] - vertices[pins[1]]))
        fixed_values = np.array([0.0, span, 0.0, 0.0])
        free = np.setdiff1d(np.arange(2 * n), fixed)
        free_part, fixed_part = system[:, free], system[:, fixed]
        solution = spsolve((free_part.T @ free_part).tocsc(), -(free_part.T @ (fixed_part @ fixed_values)))
        result = np.zeros(2 * n)
        result[free] = solution
        result[fixed] = fixed_values
        return np.stack((result[:n], result[n:]), axis=1)

    def _stadiums(self, points: np.ndarray, ends: np.ndarray, radius: np.ndarray) -> list[np.ndarray]:
        polygons: list[np.ndarray] = []
        angle = np.linspace(0, 2 * np.pi, CAP_SEGMENTS, endpoint=False)
        ring = np.stack((np.cos(angle), np.sin(angle)), axis=1)
        for (i, j), d in zip(ends, radius):
            p, q = points[i], points[j]
            direction = q - p
            length = float(np.linalg.norm(direction))
            if length < 1e-12 or d <= 0:
                continue
            normal = np.array([-direction[1], direction[0]]) / length * d
            polygons.append(self._ccw(np.array([p - normal, q - normal, q + normal, p + normal])))
            polygons.append(p + ring * d)
            polygons.append(q + ring * d)
        return polygons

    @staticmethod
    def _distortion(vertices: np.ndarray, faces: np.ndarray, uv: np.ndarray) -> float:
        a3 = mesh_ops.face_areas(vertices, faces)
        flat = np.concatenate((uv, np.zeros((len(uv), 1))), axis=1)
        a2 = mesh_ops.face_areas(flat, faces)
        ok = (a3 > 1e-12) & (a2 > 1e-12)
        if not ok.any():
            return 1.0
        ratio = a2[ok] / a3[ok]
        return float(max(ratio.max(), 1.0 / ratio.min()))

    def _flatten_zone(
        self,
        surface: Surface,
        table: EdgeTable,
        division_rib: np.ndarray,
        component: np.ndarray,
        zone: Zone,
    ) -> Region:
        used = np.unique(surface.faces[component])
        remap = np.full(len(surface.vertices), -1, dtype=np.int64)
        remap[used] = np.arange(len(used))
        faces = remap[surface.faces[component]]
        vertices = surface.vertices[used]
        normals = surface.normals[used]
        comp_table = EdgeTable.of(faces)
        if len(mesh_ops.boundary_loops(vertices, faces)) == 0:
            raise BlockingRuleError(
                "La zona no tiene borde y no se puede aplanar.",
                stage="patrones",
                action="Una pieza abierta necesita al menos una linea o un contorno para llevar un patron.",
            )

        cut_vertices, cut_faces, origin, loops = self._open_to_disk(vertices, faces)
        loop = loops[0]
        boundary_points = cut_vertices[loop]
        far = int(np.argmax(np.linalg.norm(boundary_points - boundary_points[0], axis=1)))
        other = int(np.argmax(np.linalg.norm(boundary_points - boundary_points[far], axis=1)))
        uv = self._lscm(cut_vertices, cut_faces, (int(loop[far]), int(loop[other])))
        a3 = float(mesh_ops.face_areas(cut_vertices, cut_faces).sum())
        a2 = float(
            mesh_ops.face_areas(np.concatenate((uv, np.zeros((len(uv), 1))), axis=1), cut_faces).sum()
        )
        uv = uv * np.sqrt(a3 / max(a2, 1e-15))
        distortion = self._distortion(cut_vertices, cut_faces, uv)

        patch = Patch(cut_vertices, cut_faces, normals[origin], uv, cKDTree(uv[cut_faces].mean(axis=1)))
        outline = self._ccw(uv[loop])

        full_a = used[origin[loop]]
        full_b = np.roll(full_a, -1)
        loop_a, loop_b = origin[loop], np.roll(origin[loop], -1)
        in_zone = comp_table.index(loop_a, loop_b)
        in_surface = table.index(full_a, full_b)
        is_seam = (in_zone >= 0) & (comp_table.counts[np.maximum(in_zone, 0)] == 2)
        is_contour = (in_surface >= 0) & (table.counts[np.maximum(in_surface, 0)] == 1) & ~is_seam
        rib = division_rib[np.maximum(in_surface, 0)]
        distance = np.where(
            is_seam,
            (zone.rib_width_mm or 0.0) / 2,
            np.where(is_contour, zone.edge_margin_mm or 0.0, rib / 2),
        )
        loop_uv = uv[loop]
        ends = np.stack((np.arange(len(loop)), (np.arange(len(loop)) + 1) % len(loop)), axis=1)
        blockers = self._stadiums(loop_uv, ends, distance)
        section = ManifoldAdapter.cross_section([outline])
        if blockers:
            section = section - ManifoldAdapter.cross_section(blockers)
        return Region(zone, outline, patch, section, distortion)

    def build(
        self,
        mesh: Mesh,
        lines: Sequence[Line],
        zones: Sequence[Zone],
        cuts: Sequence[PlaneCut] = (),
        default: Zone | None = None,
    ) -> list[Region]:
        """Divide S_h con las lineas y cortes y asigna cada region a su zona."""
        surface = Surface.of(mesh)
        for cut in cuts:
            surface = surface.slice_plane(cut.normal, cut.origin)
        if len(surface.faces) == 0:
            return [Region(zone, np.zeros((0, 2))) for zone in zones]

        table = EdgeTable.of(surface.faces)
        division = np.zeros(len(table.keys), dtype=bool)
        rib = np.zeros(len(table.keys))
        for cut in cuts:
            mask = self._cut_edge_mask(surface, table, cut)
            division |= mask
            rib[mask] = np.maximum(rib[mask], cut.rib_width_mm)

        if lines:
            graph = surface.vertex_graph()
            tree = cKDTree(surface.vertices)
            for line in lines:
                points = np.asarray(line.points, dtype=np.float64)
                anchors = [int(v) for v in tree.query(points)[1]]
                for source, target in zip(anchors[:-1], anchors[1:]):
                    path = Surface.shortest_path(graph, source, target)
                    if len(path) > 1:
                        index = table.index(np.asarray(path[:-1]), np.asarray(path[1:]))
                        index = index[index >= 0]
                        division[index] = True
                        rib[index] = np.maximum(rib[index], line.rib_width_mm)

        labels = self._flood_labels(surface, table, division)
        locate = SurfaceIndex(surface.vertices, surface.faces)
        claimed: dict[int, Zone] = {}
        for zone in zones:
            face = int(locate.locate(np.asarray(zone.interior_point, dtype=np.float64))[0][0])
            label = int(labels[face])
            if label in claimed:
                raise BlockingRuleError(
                    "Dos zonas quedan en la misma region de la pieza.",
                    stage="patrones",
                    cause=f"Los puntos interiores de dos zonas caen en la region {label + 1}.",
                    action="Traza una linea que las separe o mueve uno de los puntos.",
                )
            claimed[label] = zone

        regions: list[Region] = []
        for label in range(int(labels.max()) + 1):
            zone = claimed.get(label) or default
            if zone is None:
                raise BlockingRuleError(
                    "Hay una region de la pieza sin zona.",
                    stage="patrones",
                    cause=f"La region {label + 1} no contiene ningun punto interior.",
                    action="Agrega una zona dentro de esa region o quita la linea que la separa.",
                )
            if zone.kind == "macizo":
                regions.append(Region(zone, np.zeros((0, 2))))
            else:
                component = np.flatnonzero(labels == label)
                regions.append(self._flatten_zone(surface, table, rib, component, zone))
        return regions


# ------------------------------------------------------------------ generadores de celdas
class PatternGenerator(Protocol):
    kind: str

    def cells(
        self, region_uv: Polygon2D, zone: Zone, rng: np.random.Generator
    ) -> list[Polygon2D]: ...


class _BasePattern:
    kind: str

    @staticmethod
    def _centroid(polygon: np.ndarray) -> np.ndarray:
        x, y = polygon[:, 0], polygon[:, 1]
        x1, y1 = np.roll(x, -1), np.roll(y, -1)
        cross = x * y1 - x1 * y
        area = cross.sum() / 2
        if abs(area) < 1e-12:
            return polygon.mean(axis=0)
        return np.array([((x + x1) * cross).sum(), ((y + y1) * cross).sum()]) / (6 * area)

    @staticmethod
    def _rotate(points: np.ndarray, center: np.ndarray, degrees: float) -> np.ndarray:
        angle = np.radians(degrees)
        c, s = np.cos(angle), np.sin(angle)
        return (points - center) @ np.array([[c, s], [-s, c]]) + center

    def _frame(self, region_uv: Polygon2D, zone: Zone, extra_degrees: float = 0.0):
        center = self._centroid(region_uv)
        degrees = float(zone.rotation_deg or 0.0) + extra_degrees
        inverse = self._rotate(region_uv, center, -degrees)
        size = float(zone.cell_size_mm or 8.0)
        return center, degrees, inverse.min(axis=0), inverse.max(axis=0), size

    def cells(self, region_uv: Polygon2D, zone: Zone, rng: np.random.Generator) -> list[Polygon2D]:
        return []


class SquarePattern(_BasePattern):
    kind = "cuadrado"
    extra_degrees = 0.0

    def cells(self, region_uv: Polygon2D, zone: Zone, rng: np.random.Generator) -> list[Polygon2D]:
        if len(region_uv) < 3:
            return []
        center, degrees, low, high, size = self._frame(region_uv, zone, self.extra_degrees)
        xs = np.arange(np.floor(low[0] / size) * size, high[0], size)
        ys = np.arange(np.floor(low[1] / size) * size, high[1], size)
        corner = np.array([[0.0, 0.0], [size, 0.0], [size, size], [0.0, size]])
        return [self._rotate(corner + np.array([x, y]), center, degrees) for x in xs for y in ys]


class DiamondPattern(SquarePattern):
    kind = "diamante"
    extra_degrees = 45.0


class HexagonalPattern(_BasePattern):
    kind = "hexagonal"

    def cells(self, region_uv: Polygon2D, zone: Zone, rng: np.random.Generator) -> list[Polygon2D]:
        if len(region_uv) < 3:
            return []
        center, degrees, low, high, size = self._frame(region_uv, zone)
        radius = size / np.sqrt(3)
        angles = np.radians(30 + 60 * np.arange(6))
        ring = radius * np.stack((np.cos(angles), np.sin(angles)), axis=1)
        step_y = 1.5 * radius
        cells: list[Polygon2D] = []
        row = int(np.floor(low[1] / step_y)) - 1
        while row * step_y < high[1] + radius:
            offset = size / 2 if row % 2 else 0.0
            x = np.floor(low[0] / size) * size - size + offset
            while x < high[0] + size:
                cells.append(self._rotate(ring + np.array([x, row * step_y]), center, degrees))
                x += size
            row += 1
        return cells


class VoronoiPattern(_BasePattern):
    kind = "voronoi"

    @staticmethod
    def _poisson_disk(low: np.ndarray, high: np.ndarray, radius: float, rng: np.random.Generator) -> np.ndarray:
        """Muestreo de disco de Poisson (Bridson, 2007)."""
        cell = radius / np.sqrt(2)
        shape = np.maximum(np.ceil((high - low) / cell).astype(int), 1)
        grid = -np.ones(shape, dtype=np.int64)
        points: list[np.ndarray] = []
        active: list[int] = []

        def insert(p: np.ndarray) -> None:
            points.append(p)
            idx = np.minimum(((p - low) / cell).astype(int), shape - 1)
            grid[idx[0], idx[1]] = len(points) - 1
            active.append(len(points) - 1)

        insert(low + rng.random(2) * (high - low))
        while active:
            pick = int(rng.integers(len(active)))
            base = points[active[pick]]
            for _ in range(POISSON_ATTEMPTS):
                distance = radius * (1 + rng.random())
                angle = 2 * np.pi * rng.random()
                candidate = base + distance * np.array([np.cos(angle), np.sin(angle)])
                if np.any(candidate < low) or np.any(candidate > high):
                    continue
                idx = np.minimum(((candidate - low) / cell).astype(int), shape - 1)
                near = grid[max(idx[0] - 2, 0) : idx[0] + 3, max(idx[1] - 2, 0) : idx[1] + 3].ravel()
                near = near[near >= 0]
                if len(near) and np.min(np.linalg.norm(np.asarray(points)[near] - candidate, axis=1)) < radius:
                    continue
                insert(candidate)
                break
            else:
                active.pop(pick)
        return np.asarray(points)

    @staticmethod
    def _voronoi_cells(points: np.ndarray, low: np.ndarray, high: np.ndarray) -> list[np.ndarray]:
        mirrored = [points]
        for axis in (0, 1):
            for bound in (low, high):
                reflected = points.copy()
                reflected[:, axis] = 2 * bound[axis] - reflected[:, axis]
                mirrored.append(reflected)
        diagram = Voronoi(np.concatenate(mirrored))
        cells: list[np.ndarray] = []
        for i, p in enumerate(points):
            vertices = diagram.vertices[diagram.regions[diagram.point_region[i]]]
            order = np.argsort(np.arctan2(vertices[:, 1] - p[1], vertices[:, 0] - p[0]))
            cells.append(vertices[order])
        return cells

    def cells(self, region_uv: Polygon2D, zone: Zone, rng: np.random.Generator) -> list[Polygon2D]:
        if len(region_uv) < 3:
            return []
        size = float(zone.cell_size_mm or 8.0)
        low, high = region_uv.min(axis=0) - size, region_uv.max(axis=0) + size
        points = self._poisson_disk(low, high, size, rng)
        if len(points) < 4:
            return []
        for _ in range(LLOYD_ITERATIONS):
            points = np.array([self._centroid(c) for c in self._voronoi_cells(points, low, high)])
        return self._voronoi_cells(points, low, high)


class SolidPattern(_BasePattern):
    kind = "macizo"


PATTERN_REGISTRY: dict[str, PatternGenerator] = {
    g.kind: g
    for g in (VoronoiPattern(), HexagonalPattern(), DiamondPattern(), SquarePattern(), SolidPattern())
}


# ------------------------------------------------------------------ perforacion y vista previa
@dataclass(frozen=True)
class PatchCells:
    """Celdas 2D recortadas de una zona, asociadas a su `Patch` para subirlas a 3D."""

    patch: Patch
    cells: tuple[Polygon2D, ...]
    cell_size_mm: float
    finish: str = "hueco"  # hueco | relieve
    layer_mm: float = 1.0
    raise_mm: float = 0.0
    relief_area: tuple[Polygon2D, ...] = ()  # contornos 2D que se elevan raise_mm en relieve


class Perforator:
    """Recorta celdas con nervio, construye prismas 3D y perfora con manifold3d (5.5 a 5.7)."""

    @staticmethod
    def _ccw(polygon: np.ndarray) -> np.ndarray:
        x, y = polygon[:, 0], polygon[:, 1]
        area = 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))
        return polygon if area >= 0 else polygon[::-1]

    def finish_cells(self, cells: Sequence[Polygon2D], region: Region) -> list[Polygon2D]:
        """Encoge cada celda w/2, la intersecta con la region perforable y descarta las < 15 %."""
        if region.perforable is None or not cells:
            return []
        half_rib = float(region.zone.rib_width_mm or 0.0) / 2
        finished: list[Polygon2D] = []
        for cell in cells:
            polygon = np.asarray(cell, dtype=np.float64)
            if len(polygon) < 3:
                continue
            shrunk = ManifoldAdapter.cross_section([self._ccw(polygon)])
            if half_rib > 0:
                shrunk = shrunk.offset(-half_rib)
            reference = shrunk.area()
            if reference <= 1e-9:
                continue
            clipped = shrunk ^ region.perforable
            for piece in clipped.decompose():
                contours = piece.to_polygons()
                if len(contours) != 1 or piece.area() < MIN_CELL_FRACTION * reference:
                    continue
                finished.append(np.asarray(contours[0], dtype=np.float64))
        return finished

    def relief_area(self, region: Region) -> list[Polygon2D]:
        """Region perforable crecida medio nervio (sin salir de la zona): lo que se eleva en relieve."""
        if region.perforable is None:
            return []
        half_rib = float(region.zone.rib_width_mm or 0.0) / 2
        grown = region.perforable.offset(half_rib) ^ ManifoldAdapter.cross_section([region.region_uv])
        outlines: list[Polygon2D] = []
        for piece in grown.decompose():
            contours = [np.asarray(c, dtype=np.float64) for c in piece.to_polygons()]
            # shortcut: usa solo el contorno exterior (rellena huecos internos), basta con zonas abiertas a disco.
            outlines.append(max(contours, key=lambda c: float(np.prod(np.ptp(c, axis=0)))))
        return outlines

    def thin_rib_count(self, cells: Sequence[Polygon2D], zone: Zone) -> int:
        """Devuelve > 0 si alguna pareja de celdas queda a menos de w - 0,1 mm (5.7)."""
        rib = float(zone.rib_width_mm or 0.0)
        if rib <= 0.1 or len(cells) < 2:
            return 0
        grown = [ManifoldAdapter.cross_section([self._ccw(c)]).offset((rib - 0.1) / 2) for c in cells]
        total = sum(g.area() for g in grown)
        union = ManifoldAdapter.union_sections(grown).area()
        return int(total - union > 1e-6 * max(total, 1.0))

    @staticmethod
    def _sample_contour(polygon: np.ndarray, step: float) -> np.ndarray:
        """Muestrea el contorno de una celda cada `step` mm (algoritmos, 5.6)."""
        polygon = np.asarray(polygon, dtype=np.float64)
        points: list[np.ndarray] = []
        k = len(polygon)
        for i in range(k):
            a, b = polygon[i], polygon[(i + 1) % k]
            length = float(np.linalg.norm(b - a))
            segments = max(1, int(np.ceil(length / max(step, 1e-3))))
            for s in range(segments):
                points.append(a + (s / segments) * (b - a))
        return np.asarray(points, dtype=np.float64)

    @staticmethod
    def _estimate_thickness(mesh: Mesh) -> float:
        n = Offsetter.inner_count(mesh)
        if n is not None and len(mesh.vertices) >= 2 * n:
            dist = np.linalg.norm(mesh.vertices[n : 2 * n] - mesh.vertices[:n], axis=1)
            positive = dist[dist > 1e-3]
            if len(positive):
                return float(np.percentile(positive, 95))
        return 6.0

    def _build_prism(
        self, patch: Patch, polygon: np.ndarray, step: float, bottom_mm: float, top_mm: float, depth: int = 0
    ) -> list[Mesh]:
        """Prisma manifold entre `bottom_mm` y `top_mm` sobre S_h; si no lo es, subdivide y reintenta."""
        poly = self._ccw(polygon)
        sampled = self._sample_contour(poly, step)
        if len(sampled) < 3:
            return []
        caps = ManifoldAdapter.triangulate(sampled)
        if len(caps) == 0:
            return []
        base, normals = patch.lift(sampled)
        k = len(sampled)
        bottom = base + bottom_mm * normals
        top = base + top_mm * normals
        vertices = np.concatenate((bottom, top))
        idx = np.arange(k, dtype=np.int32)
        nxt = (idx + 1) % k
        wall = np.concatenate(
            (np.stack((idx, nxt, nxt + k), axis=1), np.stack((idx, nxt + k, idx + k), axis=1))
        )
        faces = np.concatenate((caps[:, ::-1], caps + k, wall))
        if ManifoldAdapter.is_manifold(vertices, faces):
            return [Mesh.create(vertices, faces)]
        if depth >= MAX_SPLIT_DEPTH:
            return []
        # Subdivide la celda por la mitad de su eje mayor y reintenta.
        low, high = poly.min(axis=0), poly.max(axis=0)
        axis = int(np.argmax(high - low))
        mid = 0.5 * (low[axis] + high[axis])
        pad = float(np.max(high - low)) + 1.0
        section = ManifoldAdapter.cross_section([poly])
        halves = (
            np.array([[low[0] - pad, low[1] - pad], [mid, low[1] - pad], [mid, high[1] + pad], [low[0] - pad, high[1] + pad]])
            if axis == 0
            else np.array([[low[0] - pad, low[1] - pad], [high[0] + pad, low[1] - pad], [high[0] + pad, mid], [low[0] - pad, mid]]),
            np.array([[mid, low[1] - pad], [high[0] + pad, low[1] - pad], [high[0] + pad, high[1] + pad], [mid, high[1] + pad]])
            if axis == 0
            else np.array([[low[0] - pad, mid], [high[0] + pad, mid], [high[0] + pad, high[1] + pad], [low[0] - pad, high[1] + pad]]),
        )
        prisms: list[Mesh] = []
        for half in halves:
            piece = section ^ ManifoldAdapter.cross_section([self._ccw(half)])
            for sub in piece.decompose():
                contours = sub.to_polygons()
                if len(contours) == 1:
                    prisms.extend(
                        self._build_prism(patch, np.asarray(contours[0], dtype=np.float64), step, bottom_mm, top_mm, depth + 1)
                    )
        return prisms

    def perforate(self, mesh: Mesh, perforations: Sequence[PatchCells]) -> Mesh:
        """Resta todos los cortadores del solido en una sola operacion booleana (ADR-05)."""
        if not perforations or len(mesh.faces) == 0:
            return mesh
        thickness = self._estimate_thickness(mesh)
        cutters: list[Mesh] = []
        additions: list[Mesh] = []
        for group in perforations:
            step = max(group.cell_size_mm / 8.0, 0.4)
            relief = group.finish == "relieve"
            # hueco: atraviesa todo el solido; relieve: deja la capa y vacia hasta la cima de los nervios.
            bottom = group.layer_mm if relief else -CUTTER_MARGIN_MM
            top = thickness + (group.raise_mm if relief else 0.0) + CUTTER_MARGIN_MM
            for cell in group.cells:
                cutters.extend(self._build_prism(group.patch, cell, step, bottom, top))
            if relief and group.raise_mm > 0:
                for outline in group.relief_area:
                    # Arranca a media pared para solaparse con el solido aunque el grosor real varie.
                    additions.extend(
                        self._build_prism(group.patch, outline, step, 0.5 * thickness, thickness + group.raise_mm)
                    )
        if not cutters and not additions:
            return mesh
        result = ManifoldAdapter.difference(mesh, cutters, additions)
        return self._mark_inner_face(mesh, result)

    def preview(self, mesh: Mesh, perforations: Sequence[PatchCells]) -> Mesh:
        """Vista previa (RF-23): el solido mas las tapas de las celdas sobre la cara exterior."""
        if not perforations or len(mesh.faces) == 0:
            return mesh
        thickness = self._estimate_thickness(mesh)
        extra_vertices = [mesh.vertices]
        extra_faces = [mesh.faces]
        offset = len(mesh.vertices)
        for group in perforations:
            step = max(group.cell_size_mm / 8.0, 0.4)
            for cell in group.cells:
                sampled = self._sample_contour(self._ccw(cell), step)
                if len(sampled) < 3:
                    continue
                caps = ManifoldAdapter.triangulate(sampled)
                if len(caps) == 0:
                    continue
                base, normals = group.patch.lift(sampled)
                raised = group.raise_mm if group.finish == "relieve" else 0.0
                lifted = base + (thickness + raised + PREVIEW_LIFT_MM) * normals
                extra_vertices.append(lifted)
                extra_faces.append(caps + offset)
                offset += len(lifted)
        if len(extra_vertices) == 1:
            return mesh
        vertices = np.concatenate(extra_vertices)
        faces = np.concatenate(extra_faces)
        inner = None
        if mesh.inner_face is not None:
            inner = np.concatenate((mesh.inner_face, np.zeros(len(faces) - len(mesh.faces), dtype=bool)))
        return Mesh.create(vertices, faces, inner)

    @staticmethod
    def _mark_inner_face(original: Mesh, perforated: Mesh) -> Mesh:
        """Recupera la mascara `inner_face` tras la booleana usando cercania a S_h."""
        n = Offsetter.inner_count(original)
        if n is None or len(perforated.faces) == 0:
            return perforated
        inner_v = original.vertices[:n]
        inner_f = original.faces[original.inner_face][:, ::-1]
        centers = perforated.vertices[perforated.faces].mean(axis=1)
        _, _, dist = SurfaceIndex(inner_v, inner_f).locate(centers)
        return perforated.with_inner_face(dist < 0.05)
