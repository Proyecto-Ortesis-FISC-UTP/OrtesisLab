"""Resultados intermedios de etapa en `.npz`.

El STL no guarda `inner_face` ni los float64 exactos, asi que las mallas que
viajan entre etapas y procesos usan este formato. El STL queda para las
fronteras del sistema (importar, exportar, enviar al navegador).
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np

from core.model.mesh import Mesh


def save_mesh_npz(mesh: Mesh, path: str | Path) -> None:
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    arrays = {"vertices": mesh.vertices, "faces": mesh.faces}
    if mesh.inner_face is not None:
        arrays["inner_face"] = mesh.inner_face
    with open(tmp, "wb") as handle:
        np.savez(handle, **arrays)
    os.replace(tmp, path)


def load_mesh_npz(path: str | Path) -> Mesh:
    with np.load(Path(path)) as data:
        inner = data["inner_face"] if "inner_face" in data.files else None
        return Mesh.create(data["vertices"], data["faces"], inner)
