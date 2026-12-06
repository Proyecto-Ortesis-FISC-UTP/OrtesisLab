"""Malla triangular inmutable en memoria (longitudes en mm)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class MeshSummary:
    vertices: int
    faces: int
    dimensions_mm: tuple[float, float, float]
    closed: bool
    fingerprint: str


@dataclass(frozen=True)
class Mesh:
    vertices: np.ndarray  # (n, 3) float64, mm
    faces: np.ndarray  # (m, 3) int32
    inner_face: np.ndarray | None = None  # (m,) bool; None antes de engrosar

    def __post_init__(self) -> None:
        if self.vertices.ndim != 2 or self.vertices.shape[1] != 3:
            raise ValueError("vertices debe tener forma (n, 3)")
        if self.faces.ndim != 2 or self.faces.shape[1] != 3:
            raise ValueError("faces debe tener forma (m, 3)")
        if self.inner_face is not None and self.inner_face.shape != (len(self.faces),):
            raise ValueError("inner_face debe tener forma (m,)")
        # La malla es inmutable: los arreglos tambien.
        for array in (self.vertices, self.faces, self.inner_face):
            if array is not None:
                array.setflags(write=False)

    @classmethod
    def create(
        cls,
        vertices: np.ndarray,
        faces: np.ndarray,
        inner_face: np.ndarray | None = None,
    ) -> "Mesh":
        """Normaliza tipos y copia los arreglos de entrada."""
        return cls(
            np.array(vertices, dtype=np.float64).reshape(-1, 3),
            np.array(faces, dtype=np.int32).reshape(-1, 3),
            None if inner_face is None else np.array(inner_face, dtype=bool),
        )

    def copy(self) -> "Mesh":
        return Mesh.create(self.vertices, self.faces, self.inner_face)

    def with_inner_face(self, inner_face: np.ndarray | None) -> "Mesh":
        return Mesh.create(self.vertices, self.faces, inner_face)

    def fingerprint(self) -> str:
        """SHA-256 de vertices y caras (huella unica de la malla)."""
        digest = hashlib.sha256()
        digest.update(np.ascontiguousarray(self.vertices).tobytes())
        digest.update(np.ascontiguousarray(self.faces).tobytes())
        return digest.hexdigest()

    def is_closed(self) -> bool:
        """Cerrada: cada arista no dirigida pertenece a exactamente dos caras."""
        if len(self.faces) == 0:
            return False
        f = self.faces
        edges = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
        edges.sort(axis=1)
        keys = edges[:, 0].astype(np.int64) * len(self.vertices) + edges[:, 1]
        _, counts = np.unique(keys, return_counts=True)
        return bool(np.all(counts == 2))

    def summary(self) -> MeshSummary:
        if len(self.vertices):
            extent = self.vertices.max(axis=0) - self.vertices.min(axis=0)
        else:
            extent = np.zeros(3)
        return MeshSummary(
            vertices=int(len(self.vertices)),
            faces=int(len(self.faces)),
            dimensions_mm=(float(extent[0]), float(extent[1]), float(extent[2])),
            closed=self.is_closed(),
            fingerprint=self.fingerprint(),
        )

    def fixed_vertices(self) -> np.ndarray:
        """Vertices de la cara interna, que los suavizados no deben mover."""
        fixed = np.zeros(len(self.vertices), dtype=bool)
        if self.inner_face is not None:
            fixed[self.faces[self.inner_face].ravel()] = True
        return fixed
