"""Adaptador de manifold3d: unico modulo del repositorio que lo importa (ADR-05).

Encapsula la conversion entre `Mesh` y `manifold3d.Manifold`, las operaciones 2D
(`CrossSection`) y la diferencia booleana de los patrones. `manifold3d` se importa
la primera vez que se usa para no encarecer el arranque del servidor.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Sequence

import numpy as np

from core.model.mesh import Mesh


@lru_cache(maxsize=1)
def _manifold3d() -> Any:
    import manifold3d

    return manifold3d


@dataclass(frozen=True)
class ThicknessStats:
    minimum_mm: float
    mean_mm: float
    p5_mm: float
    p95_mm: float


class ManifoldAdapter:
    """Puente sin estado entre `Mesh`/numpy y `manifold3d`."""

    @staticmethod
    def lib() -> Any:
        return _manifold3d()

    @classmethod
    def to_manifold(cls, vertices: np.ndarray, faces: np.ndarray) -> Any:
        """`Manifold` de la malla; `status()` distinto de `NoError` indica que no es manifold."""
        m = cls.lib()
        # Copias escribibles: las mallas de `Mesh` son de solo lectura y manifold3d no las acepta.
        return m.Manifold(
            m.Mesh64(
                np.array(vertices, dtype=np.float64, order="C"),
                np.array(faces, dtype=np.uint64, order="C"),
            )
        )

    @classmethod
    def is_manifold(cls, vertices: np.ndarray, faces: np.ndarray) -> bool:
        if len(faces) == 0:
            return False
        return str(cls.to_manifold(vertices, faces).status()).endswith("NoError")

    @classmethod
    def from_manifold(cls, manifold: Any) -> Mesh:
        data = manifold.to_mesh64()
        vertices = np.asarray(data.vert_properties, dtype=np.float64)[:, :3]
        faces = np.asarray(data.tri_verts, dtype=np.int32)
        return Mesh.create(vertices, faces)

    @classmethod
    def cross_section(cls, polygons: Sequence[np.ndarray]) -> Any:
        """`CrossSection` 2D: union de poligonos antihorarios (los horarios restan)."""
        m = cls.lib()
        return m.CrossSection(
            [np.array(p, dtype=np.float64, order="C") for p in polygons],
            m.FillRule.Positive,
        )

    @classmethod
    def union_sections(cls, sections: Sequence[Any]) -> Any:
        m = cls.lib()
        return m.CrossSection.batch_boolean(list(sections), m.OpType.Add)

    @classmethod
    def triangulate(cls, polygon: np.ndarray) -> np.ndarray:
        """Triangulacion 2D por recorte de orejas de un poligono simple antihorario."""
        m = cls.lib()
        return np.asarray(m.triangulate([np.array(polygon, dtype=np.float64, order="C")]), dtype=np.int32)

    @classmethod
    def difference(cls, solid: Mesh, cutters: Sequence[Mesh], additions: Sequence[Mesh] = ()) -> Mesh:
        """pieza = (solido + adiciones) - union de los cortadores (algoritmos, 5.6)."""
        if not cutters and not additions:
            return solid
        m = cls.lib()
        base = cls.to_manifold(solid.vertices, solid.faces)
        if additions:
            base = m.Manifold.batch_boolean(
                [base] + [cls.to_manifold(a.vertices, a.faces) for a in additions], m.OpType.Add
            )
        if not cutters:
            return cls.from_manifold(base)
        tool = m.Manifold.batch_boolean(
            [cls.to_manifold(c.vertices, c.faces) for c in cutters],
            m.OpType.Add,
        )
        return cls.from_manifold(base - tool)
