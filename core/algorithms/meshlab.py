"""Adaptador de PyMeshLab: unico modulo del repositorio que lo importa.

`Mesh` entra y sale como arreglos numpy (float64 e int32); cada llamada arma un
`MeshSet` nuevo, asi que no queda estado entre filtros y el resultado depende
solo de la entrada y de los parametros (RNF-04). `pymeshlab` se importa la
primera vez que se usa, para no encarecer el arranque del servidor.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import numpy as np

from core.model.mesh import Mesh

Filter = tuple[str, dict[str, Any]]


@lru_cache(maxsize=1)
def _pymeshlab() -> Any:
    import pymeshlab

    return pymeshlab


def filter_error() -> type[Exception]:
    """Excepcion que lanza un filtro que no puede aplicarse a la malla recibida."""
    return _pymeshlab().PyMeshLabException


def pure_value(value: float) -> Any:
    """Longitud absoluta en mm (los filtros usan por defecto un porcentaje de la diagonal)."""
    return _pymeshlab().PureValue(float(value))


def percentage(value: float) -> Any:
    return _pymeshlab().PercentageValue(float(value))


def new_set(vertices: np.ndarray, faces: np.ndarray, face_scalar: np.ndarray | None = None) -> Any:
    """`MeshSet` con una sola malla; `face_scalar` queda como calidad de cara (`fq`) para seleccionar."""
    pml = _pymeshlab()
    arguments: dict[str, Any] = {}
    if face_scalar is not None:
        arguments["f_scalar_array"] = np.ascontiguousarray(face_scalar, dtype=np.float64)
    ms = pml.MeshSet()
    ms.add_mesh(
        pml.Mesh(
            np.ascontiguousarray(vertices, dtype=np.float64),
            np.ascontiguousarray(faces, dtype=np.int32),
            **arguments,
        )
    )
    return ms


def arrays(ms: Any) -> tuple[np.ndarray, np.ndarray]:
    current = ms.current_mesh()
    return np.array(current.vertex_matrix(), dtype=np.float64), np.array(current.face_matrix(), dtype=np.int32)


def run_filters(vertices: np.ndarray, faces: np.ndarray, *filters: Filter) -> tuple[np.ndarray, np.ndarray]:
    """Aplica los filtros en orden sobre una copia de la malla y devuelve vertices y caras."""
    if len(faces) == 0:
        return vertices, faces
    ms = new_set(vertices, faces)
    for name, parameters in filters:
        getattr(ms, name)(**parameters)
    return arrays(ms)


def apply(mesh: Mesh, *filters: Filter) -> Mesh:
    vertices, faces = run_filters(mesh.vertices, mesh.faces, *filters)
    return Mesh.create(vertices, faces)


def self_intersecting_faces(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """(m,) bool: caras que cruzan a otra cara con la que no comparten arista."""
    if len(faces) == 0:
        return np.zeros(0, dtype=bool)
    ms = new_set(vertices, faces)
    ms.compute_selection_by_self_intersections_per_face()
    return np.asarray(ms.current_mesh().face_selection_array(), dtype=bool)


def measures(mesh: Mesh) -> dict[str, Any]:
    """Medidas topologicas de MeshLab: huecos, aristas y vertices no-manifold, componentes, etc."""
    if len(mesh.faces) == 0:
        return {
            "number_holes": 0,
            "non_two_manifold_edges": 0,
            "non_two_manifold_vertices": 0,
            "unreferenced_vertices": len(mesh.vertices),
            "connected_components_number": 0,
        }
    return dict(new_set(mesh.vertices, mesh.faces).get_topological_measures())
