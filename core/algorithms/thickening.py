"""Holgura, desplazamiento exterior, autointersecciones y redondeo de borde (RF-10 a RF-13).

Disposicion de los vertices del solido engrosado:
- `[0, n)` es la cara interna S_h (sus caras son las marcadas en `inner_face`, con
  orientacion invertida respecto al escaneo para que las normales del solido apunten
  hacia afuera).
- `[n, 2n)` es la cara exterior E (el vertice `i + n` corresponde al vertice `i`).
- Desde `2n` en adelante, los anillos del perfil redondeado cuando `radio_borde_mm > 0`.
"""

from __future__ import annotations

import numpy as np
from scipy.sparse import coo_matrix

from core.algorithms import mesh_ops, meshlab
from core.algorithms.proximity import SurfaceProjector
from core.algorithms.solid import ManifoldAdapter, ThicknessStats
from core.model.mesh import Mesh

ARC_SEGMENTS = 6  # segmentos de cada cuarto de circunferencia del borde (algoritmos, 4.5)
MAX_FIX_ITERATIONS = 20  # tope de correccion local de autointersecciones (algoritmos, 4.6)
FIX_RINGS = 2  # anillos alrededor de cada cara que se cruza
FIX_STEP = 0.5  # paso laplaciano de correccion local
CONE_DEGREES = 15.0  # semiangulo del cono de 5 rayos para medir grosor (algoritmos, 4.7)
MAX_THICKNESS_SAMPLES = 20000
NORMAL_SMOOTHING_ITERATIONS = 10  # promedia la direccion de desplazamiento: evita pliegues y sierra en E
MAX_PUSH_FRACTION = 0.5  # tope del empuje por volumen, en fracciones de t
THICKNESS_TOLERANCE = 0.02  # fraccion de t por debajo de la cual un vertice de E se considera corto


class Offsetter:
    """Genera el solido hacia afuera: holgura S_h, cara exterior E y pared lateral (RF-10, RF-11)."""

    @staticmethod
    def inner_count(mesh: Mesh) -> int | None:
        """Numero n de vertices de la cara interna; None si la malla no esta engrosada."""
        if mesh.inner_face is None or not bool(mesh.inner_face.any()):
            return None
        return int(mesh.faces[mesh.inner_face].max()) + 1

    @classmethod
    def inner_surface(cls, mesh: Mesh) -> tuple[np.ndarray, np.ndarray, int]:
        """(vertices de S_h, caras de S_h orientadas como el escaneo, n)."""
        n = cls.inner_count(mesh)
        if n is None:
            raise ValueError("La malla no tiene cara interna.")
        return mesh.vertices[:n], mesh.faces[mesh.inner_face][:, ::-1], n

    @staticmethod
    def boundary_edges(faces: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Aristas de borde `a -> b` en el sentido de su cara, y la cara dueña de cada una."""
        if len(faces) == 0:
            return np.zeros((0, 2), dtype=np.int64), np.zeros(0, dtype=np.int64)
        directed = mesh_ops.face_edges(faces)
        _, edge_id, counts = np.unique(mesh_ops.edge_keys(faces)[0], return_inverse=True, return_counts=True)
        selected = np.flatnonzero(counts[edge_id] == 1)
        return directed[selected], selected % len(faces)

    @staticmethod
    def smoothed_normals(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
        """Normales por vertice promediadas con sus vecinos: el ruido del escaneo no se amplifica por t."""
        normals = mesh_ops.angle_weighted_normals(vertices, faces)
        edges = mesh_ops.unique_edges(faces)
        n = len(vertices)
        rows = np.concatenate((edges[:, 0], edges[:, 1]))
        cols = np.concatenate((edges[:, 1], edges[:, 0]))
        adjacency = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n)).tocsr()
        degree = np.maximum(np.asarray(adjacency.sum(axis=1)).ravel(), 1)[:, None]
        for _ in range(NORMAL_SMOOTHING_ITERATIONS):
            normals = normals + (adjacency @ normals) / degree
            normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-15)
        return normals

    def offset(self, mesh: Mesh, thickness_mm: float, clearance_mm: float) -> Mesh:
        """S_h = S + h*n, E = S_h + t*n y pared recta en cada lazo de borde (algoritmos, 4.1)."""
        vertices, faces = mesh.vertices, mesh.faces
        if len(faces) == 0:
            return mesh.with_inner_face(np.zeros(0, dtype=bool))
        n = len(vertices)
        normals = self.smoothed_normals(vertices, faces)
        inner = vertices + clearance_mm * normals
        outer = inner + thickness_mm * normals

        edges, _ = self.boundary_edges(faces)
        a, b = edges[:, 0], edges[:, 1]
        wall = np.concatenate((np.stack((a, b, b + n), axis=1), np.stack((a, b + n, a + n), axis=1)))
        all_faces = np.concatenate((faces[:, ::-1], faces + n, wall))
        inner_face = np.zeros(len(all_faces), dtype=bool)
        inner_face[: len(faces)] = True
        return Mesh.create(np.concatenate((inner, outer)), all_faces, inner_face)


class SelfIntersectionFixer:
    """Detecta y corrige autointersecciones de la cara exterior sin mover S_h (RF-12; algoritmos, 4.6)."""

    def intersecting_faces(self, mesh: Mesh) -> np.ndarray:
        """(m,) bool: caras del solido que se cruzan con otra cara no adyacente."""
        return meshlab.self_intersecting_faces(mesh.vertices, mesh.faces)

    def count(self, mesh: Mesh) -> int:
        return int(self.intersecting_faces(mesh).sum())

    @staticmethod
    def _outer_adjacency(faces: np.ndarray, n: int):
        edges = mesh_ops.unique_edges(faces - n)
        rows = np.concatenate((edges[:, 0], edges[:, 1]))
        cols = np.concatenate((edges[:, 1], edges[:, 0]))
        return coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n)).tocsr()

    def fix(self, mesh: Mesh) -> Mesh:
        """Abre los pliegues de E con suavizado local + proyeccion >= t; nunca toca S_h."""
        n = Offsetter.inner_count(mesh)
        if n is None or len(mesh.vertices) < 2 * n or not bool(self.intersecting_faces(mesh).any()):
            return mesh

        vertices = mesh.vertices.copy()
        faces = mesh.faces
        inner = mesh.inner_face
        surface = SurfaceProjector(vertices[:n], faces[inner][:, ::-1])
        wanted = np.linalg.norm(vertices[n : 2 * n] - vertices[:n], axis=1)
        outer_faces = faces[~inner & (faces.min(axis=1) >= n) & (faces.max(axis=1) < 2 * n)]
        adjacency = self._outer_adjacency(outer_faces, n)
        degree = np.asarray(adjacency.sum(axis=1)).ravel()

        for _ in range(MAX_FIX_ITERATIONS):
            bad = self.intersecting_faces(Mesh.create(vertices, faces, inner))
            if not bad.any():
                break
            touched = np.zeros(n, dtype=bool)
            for vertex in np.unique(faces[bad]):
                if vertex < 2 * n:
                    touched[vertex % n] = True
            for _ring in range(FIX_RINGS):
                touched |= (adjacency @ touched.astype(np.float64)) > 0
            free = touched & (degree > 0)

            outer = vertices[n : 2 * n]
            mean = (adjacency @ outer) / np.maximum(degree, 1)[:, None]
            moved = outer + FIX_STEP * (mean - outer)
            closest, distance, _ = surface.project(moved[free])
            away = moved[free] - closest
            norm = np.linalg.norm(away, axis=1)
            short = distance < wanted[free] * (1 - THICKNESS_TOLERANCE)
            direction = away / np.maximum(norm, 1e-12)[:, None]
            pushed = closest + direction * wanted[free][:, None]
            moved[np.flatnonzero(free)[short]] = pushed[short]
            outer = outer.copy()
            outer[free] = moved[free]
            vertices[n : 2 * n] = outer

        result = Mesh.create(vertices, faces, inner)
        if bool(self.intersecting_faces(result).any()):
            return self._volume_fallback(result, surface, float(np.median(wanted)))
        return result

    def _volume_fallback(self, mesh: Mesh, surface: SurfaceProjector, thickness_mm: float) -> Mesh:
        """Alternativa por volumen: empuja los vertices cortos de E por su propia direccion de engrosado.

        Solo mueve los que faltan mas de la tolerancia y nunca los recoloca sobre la normal de la
        cara mas cercana: esa normal es constante por triangulo y dibuja dientes de sierra en E.
        """
        n = Offsetter.inner_count(mesh)
        if n is None or thickness_mm <= 0:
            return mesh
        vertices = mesh.vertices.copy()
        outer = vertices[n : 2 * n]
        closest, distance, face_normal = surface.project(outer)
        sign = np.where(np.einsum("ij,ij->i", outer - closest, face_normal) >= 0, 1.0, -1.0)
        deficit = thickness_mm - sign * distance
        move = deficit > THICKNESS_TOLERANCE * thickness_mm
        if move.any():
            rise = outer[move] - vertices[:n][move]
            direction = rise / np.maximum(np.linalg.norm(rise, axis=1, keepdims=True), 1e-15)
            # Tope de medio grosor: si falta mas, el vecino mas cercano esta al otro lado de una
            # muesca y empujar todo el deficit levanta un pico; queda la advertencia de cruces.
            push = np.minimum(deficit[move], MAX_PUSH_FRACTION * thickness_mm)
            outer[move] += push[:, None] * direction
            vertices[n : 2 * n] = outer
        return Mesh.create(vertices, mesh.faces, mesh.inner_face)


class EdgeRounder:
    """Reemplaza la pared recta por un perfil redondeado de radio r (RF-13; algoritmos, 4.5)."""

    @staticmethod
    def _profile(radius: np.ndarray, thickness: np.ndarray) -> tuple[np.ndarray, np.ndarray, int]:
        """Perfil (s, z) por vertice del borde: dos cuartos de circunferencia y un tramo recto t - 2r."""
        theta = np.arange(0, ARC_SEGMENTS + 1) * (np.pi / 2) / ARC_SEGMENTS
        r, t = radius[:, None], thickness[:, None]
        lower = (r * np.sin(theta[1:])[None, :], r * (1 - np.cos(theta[1:]))[None, :])
        upper = (r * np.cos(theta[:-1])[None, :], t - r + r * np.sin(theta[:-1])[None, :])
        if bool(np.all(thickness - 2 * radius < 1e-7)):  # semicirculo: ambos arcos se tocan
            upper = (upper[0][:, 1:], upper[1][:, 1:])
        s = np.concatenate((lower[0], upper[0]), axis=1)
        z = np.concatenate((lower[1], upper[1]), axis=1)
        return s, z, s.shape[1]

    def round(self, mesh: Mesh, radius_mm: float) -> Mesh:
        """Sustituye la pared recta por el perfil redondeado sin mover la cara interna."""
        n = Offsetter.inner_count(mesh)
        if radius_mm <= 0 or n is None or len(mesh.vertices) < 2 * n:
            return mesh
        faces, vertices = mesh.faces, mesh.vertices
        surface_faces = faces[mesh.inner_face][:, ::-1]
        edges, owner = Offsetter.boundary_edges(surface_faces)
        if len(edges) == 0:
            return mesh

        ids = np.unique(edges.ravel())
        base, top = vertices[ids], vertices[ids + n]
        rise = top - base
        thickness = np.linalg.norm(rise, axis=1)
        up = rise / np.maximum(thickness[:, None], 1e-15)
        radius = np.minimum(radius_mm, thickness / 2)

        centroid = vertices[surface_faces[owner]].mean(axis=1)
        midpoint = (vertices[edges[:, 0]] + vertices[edges[:, 1]]) / 2
        sideways = np.zeros_like(base)
        for column in (0, 1):
            np.add.at(sideways, np.searchsorted(ids, edges[:, column]), midpoint - centroid)
        sideways -= np.einsum("ij,ij->i", sideways, up)[:, None] * up
        sideways /= np.maximum(np.linalg.norm(sideways, axis=1, keepdims=True), 1e-15)

        s, z, rings = self._profile(radius, thickness)
        profile = base[:, None, :] + s[:, :, None] * sideways[:, None, :] + z[:, :, None] * up[:, None, :]
        first = len(vertices)

        def column_index(vertex: np.ndarray, level: int) -> np.ndarray:
            if level == 0:
                return vertex
            if level == rings + 1:
                return vertex + n
            return first + np.searchsorted(ids, vertex) * rings + (level - 1)

        a, b = edges[:, 0], edges[:, 1]
        wall = []
        for level in range(rings + 1):
            a0, b0 = column_index(a, level), column_index(b, level)
            a1, b1 = column_index(a, level + 1), column_index(b, level + 1)
            wall.append(np.stack((a0, b0, b1), axis=1))
            wall.append(np.stack((a0, b1, a1), axis=1))

        is_wall = ~mesh.inner_face & (faces.min(axis=1) < n)
        kept = ~is_wall
        new_faces = np.concatenate((faces[kept], *wall))
        inner_face = np.concatenate(
            (mesh.inner_face[kept], np.zeros(len(new_faces) - int(kept.sum()), dtype=bool))
        )
        return Mesh.create(np.concatenate((vertices, profile.reshape(-1, 3))), new_faces, inner_face)


class ThicknessMeasurer:
    """Mide el grosor real del solido desde la cara interna (algoritmos, 4.7)."""

    @staticmethod
    def _cone_directions(direction: np.ndarray) -> np.ndarray:
        helper = np.where(
            np.abs(direction[:, :1]) < 0.9,
            np.array([[1.0, 0.0, 0.0]]),
            np.array([[0.0, 1.0, 0.0]]),
        )
        u = np.cross(direction, helper)
        u /= np.maximum(np.linalg.norm(u, axis=1, keepdims=True), 1e-15)
        w = np.cross(direction, u)
        angle = np.radians(CONE_DEGREES)
        rays = [direction]
        for phi in (0.0, np.pi / 2, np.pi, 3 * np.pi / 2):
            rays.append(np.cos(angle) * direction + np.sin(angle) * (np.cos(phi) * u + np.sin(phi) * w))
        return np.stack(rays, axis=1)

    def measure(self, mesh: Mesh) -> ThicknessStats | None:
        """Mediana de 5 rayos en un cono de 15 grados desde cada vertice de S_h."""
        n = Offsetter.inner_count(mesh)
        if n is None or not ManifoldAdapter.is_manifold(mesh.vertices, mesh.faces):
            return None
        surface = mesh.vertices[:n]
        surface_faces = mesh.faces[mesh.inner_face][:, ::-1]
        used = np.unique(surface_faces)
        if len(used) > MAX_THICKNESS_SAMPLES:
            used = used[np.linspace(0, len(used) - 1, MAX_THICKNESS_SAMPLES).astype(np.int64)]
        toward_material = mesh_ops.angle_weighted_normals(surface, surface_faces)[used]
        origins = surface[used]
        rays = self._cone_directions(toward_material)

        solid = ManifoldAdapter.to_manifold(mesh.vertices, mesh.faces)
        length = float(np.linalg.norm(mesh.vertices.max(axis=0) - mesh.vertices.min(axis=0)))
        nudge = 1e-4 * max(length, 1.0)
        medians = np.full(len(used), np.nan)
        for i, origin in enumerate(origins):
            start = origin + nudge * toward_material[i]
            distances = []
            for ray in rays[i]:
                hits = solid.ray_cast(start.tolist(), (start + ray * length).tolist())
                if hits:
                    distances.append(float(np.linalg.norm(np.asarray(hits[0].position) - origin)))
            if distances:
                medians[i] = float(np.median(distances))
        medians = medians[np.isfinite(medians)]
        if len(medians) == 0:
            return None
        p5, p95 = np.percentile(medians, [5, 95])
        return ThicknessStats(float(medians.min()), float(medians.mean()), float(p5), float(p95))
