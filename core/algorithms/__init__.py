"""Algoritmos intercambiables por etapa (ADR-04).

Es el unico paquete que puede importar bibliotecas de geometria (PyMeshLab,
trimesh, manifold3d). Cada tipo de etapa expone un registro cuyas claves son
los valores del `.ortesis.json`.
"""

from core.algorithms.patterns import PATTERN_REGISTRY
from core.algorithms.repair import FIXER_REGISTRY
from core.algorithms.smoothing import SMOOTHER_REGISTRY
from core.algorithms.validation import CHECK_REGISTRY

__all__ = ["CHECK_REGISTRY", "FIXER_REGISTRY", "PATTERN_REGISTRY", "SMOOTHER_REGISTRY"]
