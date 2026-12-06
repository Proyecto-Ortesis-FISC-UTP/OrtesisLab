"""`Job`: lo unico que viaja al proceso trabajador (ADR-07).

Solo contiene rutas de la carpeta temporal, parametros en JSON y la etapa
inicial; nunca objetos vivos del servidor.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


@dataclass(frozen=True)
class Job:
    task_id: str
    kind: Literal["stages", "preview"]
    stages: tuple[str, ...]  # valores de StageName, consecutivos; vacio en la vista previa
    input_path: str  # `.npz` de la entrada de la primera etapa
    source_key: str  # clave de cache de la etapa anterior
    config: dict[str, Any]  # `.ortesis.json` vigente
    output_dir: str
    seed: int = 42
    scan_path: str | None = None  # `.npz` del escaneo de origen, para la validacion
    export: dict[str, Any] | None = None  # {"ruta_destino": str, "sobrescribir": bool}


@dataclass
class Task:
    """Estado de la tarea actual; solo se conserva la ultima (API, 5.1)."""

    id: str
    stages: list[str]
    state: str = "en_cola"  # en_cola | ejecutando | completada | fallida | cancelada
    current_stage: str | None = None
    progress: float = 0.0
    error: dict[str, Any] | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def is_final(self) -> bool:
        return self.state in ("completada", "fallida", "cancelada")
