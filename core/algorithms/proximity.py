"""Punto mas cercano sobre una superficie triangulada (RNF-02, RF-18).

Consulta exacta contra un BVH de triangulos en la GPU (NVIDIA Warp), construido
una vez por superficie, como pide la especificacion (algoritmos, 3.5).

`core.algorithms.gpu` se importa la primera vez que se usa, como PyMeshLab en
`meshlab.py`, para que el servidor no cargue Warp.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import numpy as np


@lru_cache(maxsize=1)
def gpu() -> Any:
    from core.algorithms import gpu as module

    return module


class SurfaceProjector:
    """Consulta de distancia y punto mas cercano contra una superficie fija."""

    def __init__(self, vertices: np.ndarray, faces: np.ndarray) -> None:
        self.surface = gpu().Surface(vertices, faces)

    def project(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Devuelve (punto mas cercano, distancia sin signo, normal de la cara del punto)."""
        return self.surface.project(points)
