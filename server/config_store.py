"""Lee, valida, migra y escribe el `.ortesis.json` (RF-29, RF-30, RNF-14)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from core.errors import InvalidConfigError, PathNotFoundError
from core.model import OrthosisConfig
from core.model.config import SCHEMA_VERSION


class ConfigStore:
    def read(self, path: Path) -> OrthosisConfig:
        """Valida contra el esquema y las reglas extra; migra versiones anteriores."""
        path = Path(path)
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise PathNotFoundError(
                "No se puede leer la configuracion.",
                cause=f"{path}: {exc.strerror or exc}",
                action="Revisa que la ruta exista y tengas permiso de lectura.",
            ) from exc
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise InvalidConfigError(
                "El archivo no es un JSON valido.",
                cause=f"{path}: {exc}",
                action="Abre otra configuracion o corrige el archivo.",
            ) from exc
        if not isinstance(raw, dict):
            raise InvalidConfigError(
                "La configuracion debe ser un objeto JSON.",
                cause=str(path),
                action="Abre otra configuracion.",
            )
        config = self._migrate(raw)
        self._ensure_valid(config)
        return config

    def write(self, config: OrthosisConfig, path: Path) -> None:
        """Escritura atomica: archivo temporal en la misma carpeta y reemplazo."""
        self._ensure_valid(config)
        path = Path(path)
        payload = json.dumps(config.to_dict(), indent=2, ensure_ascii=False) + "\n"
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, path)

    @staticmethod
    def _migrate(raw: dict) -> OrthosisConfig:
        version = raw.get("version_esquema")
        if version != SCHEMA_VERSION:
            raise InvalidConfigError(
                "La version del esquema no se puede migrar.",
                cause=f"version_esquema = {version!r}; esta aplicacion usa {SCHEMA_VERSION}",
                action="Abre una configuracion creada con esta version de OrtesisLab.",
            )
        return OrthosisConfig.from_dict(raw)  # v1 es la unica version: sin pasos

    @staticmethod
    def _ensure_valid(config: OrthosisConfig) -> None:
        problems = config.problems()
        if problems:
            first = problems[0]
            raise InvalidConfigError(
                first.message,
                stage=first.stage.value if first.stage else None,
                cause=first.cause,
                action=first.action,
            )
