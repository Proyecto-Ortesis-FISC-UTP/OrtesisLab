"""Lectura y escritura de STL binario con numpy (ADR-08, RF-01, RF-27)."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np

from core.errors import PathNotFoundError, StlNotBinaryError
from core.model.mesh import Mesh

_HEADER_BYTES = 80
_RECORD = np.dtype([("normal", "<f4", 3), ("tri", "<f4", (3, 3)), ("attr", "<u2")])
assert _RECORD.itemsize == 50


class StlReader:
    """Lee un STL binario; une los vertices con coordenadas identicas."""

    @staticmethod
    def read(path: str | Path) -> Mesh:
        path = Path(path)
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise PathNotFoundError(
                "No se puede leer el archivo.",
                cause=f"{path}: {exc.strerror or exc}",
                action="Revisa que la ruta exista y tengas permiso de lectura.",
            ) from exc
        return StlReader.from_bytes(data, source=str(path))

    @staticmethod
    def from_bytes(data: bytes, source: str = "(memoria)") -> Mesh:
        not_binary = StlNotBinaryError(
            "El archivo no es un STL binario.",
            cause=source,
            action="Exporta el escaneo como STL binario (no ASCII) y vuelve a importarlo.",
        )
        if len(data) < _HEADER_BYTES + 4:
            raise not_binary
        count = int(np.frombuffer(data, dtype="<u4", count=1, offset=_HEADER_BYTES)[0])
        if len(data) != _HEADER_BYTES + 4 + count * _RECORD.itemsize:
            raise not_binary  # incluye STL ASCII, que nunca cumple este tamano
        records = np.frombuffer(data, dtype=_RECORD, count=count, offset=_HEADER_BYTES + 4)
        corners = records["tri"].reshape(-1, 3).astype(np.float64)
        if count == 0:
            return Mesh.create(np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int32))
        vertices, inverse = np.unique(corners, axis=0, return_inverse=True)
        faces = inverse.reshape(-1, 3).astype(np.int32)
        return Mesh.create(vertices, faces)


class StlWriter:
    """Escribe un STL binario; la escritura a disco es atomica."""

    @staticmethod
    def to_bytes(mesh: Mesh) -> bytes:
        tri = mesh.vertices[mesh.faces].astype(np.float32)  # (m, 3, 3)
        edge1 = tri[:, 1] - tri[:, 0]
        edge2 = tri[:, 2] - tri[:, 0]
        normals = np.cross(edge1, edge2)
        length = np.linalg.norm(normals, axis=1, keepdims=True)
        normals = np.divide(normals, length, out=np.zeros_like(normals), where=length > 0)
        records = np.zeros(len(tri), dtype=_RECORD)
        records["normal"] = normals
        records["tri"] = tri
        header = b"OrtesisLab binary STL".ljust(_HEADER_BYTES, b" ")
        return header + np.uint32(len(tri)).tobytes() + records.tobytes()

    @staticmethod
    def write(mesh: Mesh, path: str | Path) -> int:
        """Escribe el archivo y devuelve los bytes escritos."""
        path = Path(path)
        payload = StlWriter.to_bytes(mesh)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(payload)
        os.replace(tmp, path)
        return len(payload)
