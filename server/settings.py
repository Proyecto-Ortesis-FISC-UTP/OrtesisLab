"""Configuracion de una ejecucion del servidor (vista fisica del SAD)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_WEB_DIST = Path(__file__).resolve().parent.parent / "web" / "dist"


@dataclass(frozen=True)
class Settings:
    port: int
    token: str
    temp_root: Path | None = None  # None = carpeta temporal del sistema
    web_dist: Path | None = field(default=DEFAULT_WEB_DIST)
    kill_timeout_s: float = 5.0
    log_path: Path | None = None
