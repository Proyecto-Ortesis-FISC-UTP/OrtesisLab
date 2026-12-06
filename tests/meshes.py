"""Mallas de prueba (SAD, seccion 7: `tests/` guarda las mallas de prueba)."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from core.io import StlWriter
from core.model import Mesh


def uv_sphere(radius: float = 40.0, rings: int = 12, segments: int = 16) -> Mesh:
    """Esfera cerrada y manifold con polos; sirve de escaneo de prueba."""
    vertices = [[0.0, 0.0, radius]]
    for i in range(1, rings):
        phi = np.pi * i / rings
        for j in range(segments):
            theta = 2 * np.pi * j / segments
            vertices.append(
                [radius * np.sin(phi) * np.cos(theta), radius * np.sin(phi) * np.sin(theta), radius * np.cos(phi)]
            )
    vertices.append([0.0, 0.0, -radius])
    south = len(vertices) - 1

    def ring(i: int, j: int) -> int:
        return 1 + (i - 1) * segments + (j % segments)

    faces = []
    for j in range(segments):
        faces.append([0, ring(1, j), ring(1, j + 1)])
    for i in range(1, rings - 1):
        for j in range(segments):
            a, b, c, d = ring(i, j), ring(i, j + 1), ring(i + 1, j + 1), ring(i + 1, j)
            faces += [[a, d, c], [a, c, b]]
    for j in range(segments):
        faces.append([south, ring(rings - 1, j + 1), ring(rings - 1, j)])
    return Mesh.create(np.array(vertices), np.array(faces))


def write_sphere_stl(path: Path, **kwargs: float) -> Mesh:
    mesh = uv_sphere(**kwargs)
    StlWriter.write(mesh, path)
    return mesh


def sleeve() -> Mesh:
    """Media elipsoide alargada (160 mm) y abierta por un extremo: una extremidad con un solo borde."""
    full = uv_sphere(radius=40.0, rings=24, segments=32)
    vertices = full.vertices * np.array([1.0, 1.0, 4.0])
    keep_face = (vertices[full.faces][:, :, 2] > -1e-9).all(axis=1)
    used = np.unique(full.faces[keep_face])
    remap = np.full(len(vertices), -1)
    remap[used] = np.arange(len(used))
    return Mesh.create(vertices[used], remap[full.faces[keep_face]])

