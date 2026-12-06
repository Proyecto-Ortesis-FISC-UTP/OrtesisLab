"""Clave de cache por etapa (SDD, 6.2).

    clave(etapa_k) = SHA-256(clave(etapa_k-1) + JSON canonico de los parametros
                             + version de core)

La primera etapa usa la huella de la malla de origen como clave anterior.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from core import CORE_VERSION

_DECIMALS = 9


def _normalize(value: Any) -> Any:
    if isinstance(value, bool) or value is None or isinstance(value, (int, str)):
        return value
    if isinstance(value, float):
        return round(value, _DECIMALS)
    if isinstance(value, dict):
        return {str(k): _normalize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize(v) for v in value]
    raise TypeError(f"Valor no serializable en la clave de cache: {type(value)!r}")


def canonical_json(params: Any) -> str:
    """JSON con claves ordenadas y decimales fijos: mismo valor, misma cadena."""
    return json.dumps(
        _normalize(params), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def derive_cache_key(previous_key: str, params: Any, core_version: str = CORE_VERSION) -> str:
    digest = hashlib.sha256()
    for part in (previous_key, canonical_json(params), core_version):
        digest.update(part.encode("utf-8"))
        digest.update(b"\x00")
    return digest.hexdigest()
