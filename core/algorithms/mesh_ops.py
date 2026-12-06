"""Operaciones basicas sobre mallas triangulares, compartidas por los algoritmos.

Todas reciben y devuelven arreglos numpy: `vertices` (n, 3) en mm y `faces` (m, 3).
Las aristas de una malla se arman siempre en tres bloques de m (arista 0, 1 y 2 de
cada cara), asi que la cara duena de la arista k es `k % m`.
"""

from __future__ import annotations

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components, dijkstra

from core.model.mesh import Mesh


# ------------------------------------------------------------------ aristas y areas
def face_edges(faces: np.ndarray) -> np.ndarray:
    """(3m, 2) aristas dirigidas de cada cara, en tres bloques de m."""
    return np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]])).astype(np.int64)


def edge_keys(faces: np.ndarray) -> tuple[np.ndarray, int]:
    """Clave entera de cada arista (sin direccion) de `face_edges`, y la base usada.

    Comparar una clave por arista es mucho mas rapido que `np.unique(..., axis=0)`.
    """
    base = int(faces.max()) + 1 if len(faces) else 1
    edges = np.sort(face_edges(faces), axis=1)
    return edges[:, 0] * base + edges[:, 1], base


def unique_edges(faces: np.ndarray) -> np.ndarray:
    """Aristas sin repetir, con el indice menor primero."""
    if len(faces) == 0:
        return np.zeros((0, 2), dtype=np.int64)
    keys, base = edge_keys(faces)
    unique = np.unique(keys)
    return np.stack((unique // base, unique % base), axis=1)


def face_areas(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    a = vertices[faces[:, 0]]
    return 0.5 * np.linalg.norm(np.cross(vertices[faces[:, 1]] - a, vertices[faces[:, 2]] - a), axis=1)


def surface_area(vertices: np.ndarray, faces: np.ndarray) -> float:
    return float(face_areas(vertices, faces).sum()) if len(faces) else 0.0


def vertex_normals(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """Normales unitarias por vertice, promediadas con el area de las caras."""
    normals = np.zeros_like(vertices)
    if len(faces) == 0:
        return normals
    a = vertices[faces[:, 0]]
    face_normals = np.cross(vertices[faces[:, 1]] - a, vertices[faces[:, 2]] - a)
    for k in range(3):
        np.add.at(normals, faces[:, k], face_normals)
    return normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-15)


def angle_weighted_normals(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """Normales unitarias por vertice, ponderadas por el angulo de cada cara en el vertice.

    Un vertice rodeado de triangulos muy pequenos no se inclina: lo que pesa es el
    angulo, no el area (Thurmer y Wuthrich, 1998; algoritmos, 4.2).
    """
    normals = np.zeros_like(vertices)
    if len(faces) == 0:
        return normals
    corners = vertices[faces]  # (m, 3, 3)
    cross = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    face_normals = cross / np.maximum(np.linalg.norm(cross, axis=1, keepdims=True), 1e-15)
    for k in range(3):
        to_next = corners[:, (k + 1) % 3] - corners[:, k]
        to_prev = corners[:, (k + 2) % 3] - corners[:, k]
        cosine = np.einsum("ij,ij->i", to_next, to_prev) / np.maximum(
            np.linalg.norm(to_next, axis=1) * np.linalg.norm(to_prev, axis=1), 1e-15
        )
        angle = np.arccos(np.clip(cosine, -1.0, 1.0))
        np.add.at(normals, faces[:, k], angle[:, None] * face_normals)
    return normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-15)


def compact(vertices: np.ndarray, faces: np.ndarray) -> Mesh:
    """Quita las caras de area nula y los vertices que no usa ninguna cara."""
    if len(faces):
        faces = faces[face_areas(vertices, faces) > 1e-12]
    used = np.zeros(len(vertices), dtype=bool)
    used[faces.reshape(-1)] = True
    remap = np.full(len(vertices), -1, dtype=np.int64)
    remap[used] = np.arange(int(used.sum()))
    return Mesh.create(vertices[used], remap[faces])


# ------------------------------------------------------------------ piezas
def face_labels(faces: np.ndarray) -> np.ndarray:
    """Pieza de cada cara: dos caras son de la misma pieza si comparten una arista."""
    m = len(faces)
    if m == 0:
        return np.zeros(0, dtype=np.int64)
    _, edge_id = np.unique(edge_keys(faces)[0], return_inverse=True)
    order = np.argsort(edge_id, kind="stable")
    owner = (np.arange(3 * m) % m)[order]
    shared = edge_id[order][1:] == edge_id[order][:-1]
    graph = coo_matrix((np.ones(int(shared.sum())), (owner[:-1][shared], owner[1:][shared])), shape=(m, m))
    return connected_components(graph, directed=False)[1]


def face_component_count(faces: np.ndarray) -> int:
    return int(face_labels(faces).max()) + 1 if len(faces) else 0


# ------------------------------------------------------------------ bordes
def boundary_loops(vertices: np.ndarray, faces: np.ndarray) -> list[np.ndarray]:
    """Lazos de borde ordenados, del de mayor perimetro al menor.

    Cada lazo se recorre arista por arista (no vertice por vertice), asi que un
    vertice pellizcado, que aparece dos veces en el borde, no corta el lazo.
    """
    if len(faces) == 0:
        return []
    directed = face_edges(faces)
    _, edge_id, counts = np.unique(edge_keys(faces)[0], return_inverse=True, return_counts=True)
    border = directed[counts[edge_id] == 1][:, ::-1]  # invertidas: el hueco a la izquierda
    outgoing: dict[int, list[int]] = {}
    for k, start in enumerate(border[:, 0]):
        outgoing.setdefault(int(start), []).append(k)
    used = np.zeros(len(border), dtype=bool)
    loops: list[np.ndarray] = []
    for first in range(len(border)):
        if used[first]:
            continue
        loop, k = [], first
        while not used[k]:
            used[k] = True
            loop.append(int(border[k, 0]))
            following = [e for e in outgoing.get(int(border[k, 1]), []) if not used[e]]
            if not following:
                break
            k = following[0]
        if len(loop) >= 3:
            loops.append(np.asarray(loop, dtype=np.int64))
    return sorted(loops, key=lambda loop: -perimeter(vertices, loop))


def perimeter(vertices: np.ndarray, loop: np.ndarray) -> float:
    points = vertices[loop]
    return float(np.linalg.norm(points - np.roll(points, -1, axis=0), axis=1).sum())


def outer_loop(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray | None:
    """El contorno de la pieza: el lazo de borde mas largo. None si la malla es cerrada."""
    loops = boundary_loops(vertices, faces)
    return loops[0] if loops else None


# ------------------------------------------------------------------ distancias
def geodesic_from(
    vertices: np.ndarray, faces: np.ndarray, sources: np.ndarray, limit: float = np.inf
) -> np.ndarray:
    """Distancia por las aristas (Dijkstra) desde el conjunto `sources`."""
    n = len(vertices)
    dist = np.full(n, np.inf)
    if n == 0 or len(sources) == 0:
        return dist
    edges = unique_edges(faces)
    if len(edges) == 0:
        dist[sources] = 0.0
        return dist
    weight = np.linalg.norm(vertices[edges[:, 0]] - vertices[edges[:, 1]], axis=1)
    graph = coo_matrix((weight, (edges[:, 0], edges[:, 1])), shape=(n, n)).tocsr()
    return np.asarray(
        dijkstra(graph, directed=False, indices=np.asarray(sources, dtype=np.int64), limit=limit, min_only=True)
    )


def closest_on_triangles(point: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Punto mas cercano a `point` (uno, o uno por triangulo) en cada triangulo (a[i], b[i], c[i]).

    Regiones de Voronoi del triangulo (Ericson, 2005, seccion 5.1.5), vectorizado.
    """
    ab, ac, ap = b - a, c - a, point - a
    d1, d2 = np.einsum("ij,ij->i", ab, ap), np.einsum("ij,ij->i", ac, ap)
    bp, cp = point - b, point - c
    d3, d4 = np.einsum("ij,ij->i", ab, bp), np.einsum("ij,ij->i", ac, bp)
    d5, d6 = np.einsum("ij,ij->i", ab, cp), np.einsum("ij,ij->i", ac, cp)
    va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
    denom = np.where(va + vb + vc == 0, 1.0, va + vb + vc)
    out = a + ab * (vb / denom)[:, None] + ac * (vc / denom)[:, None]  # interior de la cara

    def put(mask: np.ndarray, value: np.ndarray) -> None:
        out[mask] = value[mask]

    with np.errstate(divide="ignore", invalid="ignore"):
        put((va <= 0) & (d4 - d3 >= 0) & (d5 - d6 >= 0), b + ((d4 - d3) / ((d4 - d3) + (d5 - d6)))[:, None] * (c - b))
        put((vb <= 0) & (d2 >= 0) & (d6 <= 0), a + (d2 / (d2 - d6))[:, None] * ac)
    put((d6 >= 0) & (d5 <= d6), c)
    with np.errstate(divide="ignore", invalid="ignore"):
        put((vc <= 0) & (d1 >= 0) & (d3 <= 0), a + (d1 / (d1 - d3))[:, None] * ab)
    put((d3 >= 0) & (d4 <= d3), b)
    put((d1 <= 0) & (d2 <= 0), a)
    return out
