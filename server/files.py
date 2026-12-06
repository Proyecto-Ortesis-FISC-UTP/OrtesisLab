"""Acceso a archivos del disenador y carpeta temporal de la sesion (ADR-06).

Es el unico modulo del servidor que toca los archivos del disenador. Nunca abre
el STL de origen en escritura (RNF-09).
"""

from __future__ import annotations

import os
import shutil
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

from core.errors import BlockingRuleError, PathNotFoundError, TargetExistsError
from core.io import StlReader, StlWriter
from core.model import Mesh

CONFIG_SUFFIX = ".ortesis.json"
_TEMP_PREFIX = "ortesislab-"


@dataclass(frozen=True)
class FileEntry:
    name: str
    kind: str  # carpeta | stl | configuracion
    size: int | None = None


@dataclass(frozen=True)
class FileListing:
    path: str
    parent: str | None
    entries: list[FileEntry]


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        process_query_limited_information = 0x1000
        handle = ctypes.windll.kernel32.OpenProcess(process_query_limited_information, False, pid)
        if not handle:
            return False
        ctypes.windll.kernel32.CloseHandle(handle)
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class TempFolder:
    """Resultados intermedios de la sesion; se borra al cerrar (SDD, 6.4)."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = Path(root) if root else Path(tempfile.gettempdir())
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / f"{_TEMP_PREFIX}{os.getpid()}-{uuid.uuid4().hex[:8]}"
        self.path.mkdir()

    def clear(self) -> None:
        """Vacia la carpeta (importar otro STL o abrir otra configuracion)."""
        for child in self.path.iterdir():
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)

    def close(self) -> None:
        shutil.rmtree(self.path, ignore_errors=True)

    def remove_orphans(self) -> int:
        """Borra carpetas de arranques que terminaron mal (su proceso ya no existe)."""
        removed = 0
        for folder in self.root.glob(f"{_TEMP_PREFIX}*"):
            if folder == self.path or not folder.is_dir():
                continue
            try:
                pid = int(folder.name[len(_TEMP_PREFIX) :].split("-", 1)[0])
            except ValueError:
                continue
            if not _pid_alive(pid):
                shutil.rmtree(folder, ignore_errors=True)
                removed += 1
        return removed


class FileAccess:
    def list(self, folder: str | None) -> FileListing:
        """Carpetas, `.stl` y `.ortesis.json` (RF-01); vacio = carpeta del usuario."""
        base = Path(folder).expanduser() if folder else Path.home()
        if not base.is_dir():
            raise PathNotFoundError(
                "La carpeta no existe.",
                cause=str(base),
                action="Elige otra carpeta.",
            )
        entries: list[FileEntry] = []
        try:
            children = sorted(base.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except OSError as exc:
            raise PathNotFoundError(
                "No se puede leer la carpeta.", cause=f"{base}: {exc.strerror or exc}"
            ) from exc
        for child in children:
            try:
                if child.name.startswith("."):
                    continue
                if child.is_dir():
                    entries.append(FileEntry(child.name, "carpeta"))
                elif child.name.lower().endswith(CONFIG_SUFFIX):
                    entries.append(FileEntry(child.name, "configuracion", child.stat().st_size))
                elif child.suffix.lower() == ".stl":
                    entries.append(FileEntry(child.name, "stl", child.stat().st_size))
            except OSError:
                continue  # entrada ilegible (permisos, enlace roto): se omite
        resolved = base.resolve()
        parent = str(resolved.parent) if resolved.parent != resolved else None
        return FileListing(str(resolved), parent, entries)

    def read_stl(self, path: str | Path) -> Mesh:
        return StlReader.read(path)

    def write_export(
        self, mesh: Mesh, target: str | Path, overwrite: bool, origin: str | Path
    ) -> int:
        """Escribe la pieza en STL binario sin tocar el original (RNF-09)."""
        self.check_export_target(target, overwrite, origin)
        return StlWriter.write(mesh, Path(target))

    def check_export_target(self, target: str | Path, overwrite: bool, origin: str | Path) -> None:
        """Comprobaciones previas, para fallar antes de calcular."""
        target_path = Path(target)
        try:
            if target_path.resolve() == Path(origin).resolve():
                raise BlockingRuleError(
                    "El destino es el STL de origen.",
                    cause=str(target_path),
                    action="Elige otro nombre o carpeta; el escaneo original no se sobrescribe.",
                )
        except OSError:
            pass
        if not target_path.parent.is_dir():
            raise PathNotFoundError(
                "La carpeta de destino no existe.",
                cause=str(target_path.parent),
                action="Elige una carpeta existente.",
            )
        if target_path.exists() and not overwrite:
            raise TargetExistsError(
                "El archivo de destino ya existe.",
                cause=str(target_path),
                action="Activa sobrescribir o elige otro nombre.",
            )
