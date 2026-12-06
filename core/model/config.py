"""Configuracion de la ortesis: el `.ortesis.json` de la propuesta (seccion 7).

Las claves conservan los nombres en espanol del esquema 7.3 porque viajan como
JSON. El codigo que las consume esta en ingles.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from importlib import resources
from typing import Any, Mapping

from jsonschema import Draft202012Validator

from core.errors import ParameterOutOfRangeError
from core.model.stage_name import StageName

SCHEMA_VERSION = 1

DEFAULT_REPAIR = {
    "fallos_activos": [f"F-{i:02d}" for i in range(1, 13)],
    "tolerancia_fusion_mm": 0.001,
    "area_minima_mm2": 1e-6,
    "max_perimetro_hueco": 30,
    "recorte_contorno": {
        "activo": True,
        "escala_mm": 8,
        "recorte_min_mm": 1.0,
        "recortes_extra": [],
    },
    "zonas_relleno": [],
}
DEFAULT_THICKENING = {
    "grosor_mm": 3.0,
    "holgura_mm": 0.0,
    "direccion": "exterior",
    "radio_borde_mm": 1.0,
}
DEFAULT_SMOOTHING_PASS = {
    "fase": "final",
    "orden": 1,
    "algoritmo": "taubin",
    "iteraciones": 10,
    "lambda": 0.5,
    "mu": -0.53,
}
DEFAULT_EXPORT = {"formato": "stl", "grosor_minimo_mm": 1.5}

_SMOOTHING_PHASE = {
    StageName.PRE_SMOOTHING: "previa",
    StageName.FINAL_SMOOTHING: "final",
}


@dataclass(frozen=True)
class Line:
    id: str
    points: tuple[tuple[float, float, float], ...]
    rib_width_mm: float

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Line":
        return cls(
            id=str(data["id"]),
            points=tuple((float(p[0]), float(p[1]), float(p[2])) for p in data["puntos"]),
            rib_width_mm=float(data["ancho_nervio_mm"]),
        )


@dataclass(frozen=True)
class Zone:
    interior_point: tuple[float, float, float]
    kind: str  # voronoi | hexagonal | diamante | cuadrado | macizo
    cell_size_mm: float | None = None
    rib_width_mm: float | None = None
    edge_margin_mm: float | None = None
    rotation_deg: float | None = None
    seed: int | None = None
    finish: str = "hueco"  # hueco: perfora | relieve: capa fina con nervios elevados
    layer_mm: float = 1.0  # relieve: grosor de la capa bajo cada celda
    raise_mm: float = 1.5  # relieve: altura de los nervios sobre el grosor regular

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Zone":
        p = data["punto_interior"]
        return cls(
            interior_point=(float(p[0]), float(p[1]), float(p[2])),
            kind=str(data["tipo"]),
            cell_size_mm=data.get("tamano_celda_mm"),
            rib_width_mm=data.get("ancho_nervio_mm"),
            edge_margin_mm=data.get("margen_borde_mm"),
            rotation_deg=data.get("rotacion_grados"),
            seed=data.get("semilla"),
            finish=str(data.get("acabado", "hueco")),
            layer_mm=float(data.get("capa_mm", 1.0)),
            raise_mm=float(data.get("relieve_mm", 1.5)),
        )


@dataclass(frozen=True)
class Band:
    """Tramo axial con su propio patron entre un punto de inicio y uno de fin."""

    id: str
    start: tuple[float, float, float]
    end: tuple[float, float, float]
    kind: str  # voronoi | hexagonal | diamante | cuadrado | macizo
    cell_size_mm: float | None = None
    rib_width_mm: float | None = None
    edge_margin_mm: float | None = None
    rotation_deg: float | None = None
    seed: int | None = None
    finish: str = "hueco"  # hueco: perfora | relieve: capa fina con nervios elevados
    layer_mm: float = 1.0  # relieve: grosor de la capa bajo cada celda
    raise_mm: float = 1.5  # relieve: altura de los nervios sobre el grosor regular

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Band":
        s, e = data["inicio"], data["fin"]
        return cls(
            id=str(data["id"]),
            start=(float(s[0]), float(s[1]), float(s[2])),
            end=(float(e[0]), float(e[1]), float(e[2])),
            kind=str(data["tipo"]),
            cell_size_mm=data.get("tamano_celda_mm"),
            rib_width_mm=data.get("ancho_nervio_mm"),
            edge_margin_mm=data.get("margen_borde_mm"),
            rotation_deg=data.get("rotacion_grados"),
            seed=data.get("semilla"),
            finish=str(data.get("acabado", "hueco")),
            layer_mm=float(data.get("capa_mm", 1.0)),
            raise_mm=float(data.get("relieve_mm", 1.5)),
        )

    def to_zone(self, interior_point: tuple[float, float, float]) -> Zone:
        return Zone(
            interior_point=interior_point,
            kind=self.kind,
            cell_size_mm=self.cell_size_mm,
            rib_width_mm=self.rib_width_mm,
            edge_margin_mm=self.edge_margin_mm,
            rotation_deg=self.rotation_deg,
            seed=self.seed,
            finish=self.finish,
            layer_mm=self.layer_mm,
            raise_mm=self.raise_mm,
        )


@dataclass(frozen=True)
class ConfigProblem:
    stage: StageName | None
    message: str
    cause: str | None = None
    action: str | None = None


@lru_cache(maxsize=1)
def load_schema() -> dict[str, Any]:
    text = resources.files("core.model").joinpath("ortesis.schema.json").read_text("utf-8")
    return json.loads(text)


def merge_patch(target: Any, patch: Any) -> Any:
    """RFC 7396: los objetos se funden, `null` borra y lo demas reemplaza."""
    if not isinstance(patch, dict):
        return copy.deepcopy(patch)
    result = dict(target) if isinstance(target, dict) else {}
    for key, value in patch.items():
        if value is None:
            result.pop(key, None)
        else:
            result[key] = merge_patch(result.get(key), value)
    return result


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class OrthosisConfig:
    """Documento de configuracion; `data` conserva las claves del esquema 7.3."""

    data: Mapping[str, Any]

    # ------------------------------------------------------------------ creacion
    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "OrthosisConfig":
        return cls(copy.deepcopy(dict(data)))

    @classmethod
    def default(cls, name: str, stl_path: str, fingerprint: str) -> "OrthosisConfig":
        return cls(
            {
                "version_esquema": SCHEMA_VERSION,
                "nombre": name or "ortesis",
                "fecha_modificacion": _now_iso(),
                "origen": {"ruta_stl": stl_path, "hash_sha256": fingerprint},
                "reparacion": copy.deepcopy(DEFAULT_REPAIR),
                "engrosado": copy.deepcopy(DEFAULT_THICKENING),
                "suavizado": [copy.deepcopy(DEFAULT_SMOOTHING_PASS)],
                "lineas_division": [],
                "zonas": [{"punto_interior": [0.0, 0.0, 0.0], "tipo": "macizo"}],
                "exportacion": copy.deepcopy(DEFAULT_EXPORT),
            }
        )

    def to_dict(self) -> dict[str, Any]:
        return copy.deepcopy(dict(self.data))

    # ------------------------------------------------------------------- lectura
    @property
    def origin_path(self) -> str:
        return str(self.data["origen"]["ruta_stl"])

    @property
    def origin_fingerprint(self) -> str:
        return str(self.data["origen"]["hash_sha256"])

    @property
    def lines(self) -> tuple[Line, ...]:
        return tuple(Line.from_dict(d) for d in self.data.get("lineas_division", []))

    @property
    def zones(self) -> tuple[Zone, ...]:
        return tuple(Zone.from_dict(d) for d in self.data.get("zonas", []))

    @property
    def bands(self) -> tuple[Band, ...]:
        return tuple(Band.from_dict(d) for d in self.data.get("tramos", []))

    def stage_params(self, stage: StageName) -> dict[str, Any]:
        """Parametros de una etapa, con la forma que consume su `Stage.run`."""
        d = self.data
        if stage == StageName.REPAIR:
            return copy.deepcopy(dict(d["reparacion"]))
        if stage == StageName.THICKENING:
            return copy.deepcopy(dict(d["engrosado"]))
        if stage in _SMOOTHING_PHASE:
            phase = _SMOOTHING_PHASE[stage]
            passes = sorted(
                (p for p in d["suavizado"] if p.get("fase") == phase),
                key=lambda p: p.get("orden", 0),
            )
            opts = (d.get("opciones_suavizado") or {}).get(phase) or {}
            params: dict[str, Any] = {
                "pasadas": copy.deepcopy(passes),
                "tolerancia_cara_interna_mm": float(opts.get("tolerancia_cara_interna_mm", 0.0)),
            }
            if phase == "previa":
                params["suavizar_contorno"] = bool(opts.get("suavizar_contorno", False))
                params["remallado_mm"] = opts.get("remallado_mm", None)
            return params
        if stage == StageName.PATTERNS:
            return {
                "zonas": copy.deepcopy(d["zonas"]),
                "lineas_division": copy.deepcopy(d.get("lineas_division", [])),
                "tramos": copy.deepcopy(d.get("tramos", [])),
            }
        return copy.deepcopy(dict(d["exportacion"]))  # VALIDATION

    # ----------------------------------------------------------------- escritura
    def with_stage_params(self, stage: StageName, patch: Mapping[str, Any]) -> "OrthosisConfig":
        """Aplica un merge-patch a los parametros de una etapa; no valida."""
        merged = merge_patch(self.stage_params(stage), dict(patch))
        data = self.to_dict()
        if stage == StageName.REPAIR:
            data["reparacion"] = merged
        elif stage == StageName.THICKENING:
            data["engrosado"] = merged
        elif stage in _SMOOTHING_PHASE:
            phase = _SMOOTHING_PHASE[stage]
            allowed = (
                {"pasadas", "tolerancia_cara_interna_mm", "suavizar_contorno", "remallado_mm"}
                if phase == "previa"
                else {"pasadas", "tolerancia_cara_interna_mm"}
            )
            self._reject_unknown(stage, merged, allowed)
            kept = [p for p in data["suavizado"] if p.get("fase") != phase]
            new = [dict(p, fase=phase) for p in merged.get("pasadas", [])]
            data["suavizado"] = kept + new
            phase_opts: dict[str, Any] = {
                "tolerancia_cara_interna_mm": merged.get("tolerancia_cara_interna_mm", 0.0),
            }
            if phase == "previa":
                phase_opts["suavizar_contorno"] = bool(merged.get("suavizar_contorno", False))
                if merged.get("remallado_mm") is not None:
                    phase_opts["remallado_mm"] = merged["remallado_mm"]
            all_opts = dict(data.get("opciones_suavizado") or {})
            all_opts[phase] = phase_opts
            data["opciones_suavizado"] = all_opts
        elif stage == StageName.PATTERNS:
            self._reject_unknown(stage, merged, {"zonas", "lineas_division", "tramos"})
            data["zonas"] = merged.get("zonas", [])
            data["lineas_division"] = merged.get("lineas_division", [])
            data["tramos"] = merged.get("tramos", [])
        else:
            data["exportacion"] = merged
        return OrthosisConfig(data)

    @staticmethod
    def _reject_unknown(stage: StageName, params: Mapping[str, Any], allowed: set[str]) -> None:
        extra = sorted(set(params) - allowed)
        if extra:
            raise ParameterOutOfRangeError(
                "La etapa no acepta esos parametros.",
                stage=stage.value,
                cause=f"claves desconocidas: {', '.join(extra)}",
                action=f"Usa solo: {', '.join(sorted(allowed))}.",
            )

    def with_origin(self, stl_path: str, fingerprint: str) -> "OrthosisConfig":
        data = self.to_dict()
        data["origen"] = {"ruta_stl": stl_path, "hash_sha256": fingerprint}
        return OrthosisConfig(data)

    def touched(self) -> "OrthosisConfig":
        data = self.to_dict()
        data["fecha_modificacion"] = _now_iso()
        return OrthosisConfig(data)

    # ---------------------------------------------------------------- validacion
    def problems(self) -> list[ConfigProblem]:
        """Esquema 7.3 mas las reglas que el esquema no expresa."""
        data = self.data
        found: list[ConfigProblem] = []
        validator = Draft202012Validator(load_schema())
        for err in sorted(validator.iter_errors(data), key=lambda e: [str(p) for p in e.path]):
            path = list(err.path)
            found.append(
                ConfigProblem(
                    stage=_stage_for_path(path, data),
                    message=err.message,
                    cause="/".join(str(p) for p in path) or "(raiz)",
                    action="Corrige el valor segun el esquema de la configuracion.",
                )
            )
        if found:
            return found  # las reglas extra suponen un documento con forma valida

        eng = data["engrosado"]
        if eng["radio_borde_mm"] > eng["grosor_mm"] / 2:
            found.append(
                ConfigProblem(
                    StageName.THICKENING,
                    "El radio de borde no puede superar la mitad del grosor.",
                    f"radio_borde_mm = {eng['radio_borde_mm']} y grosor_mm = {eng['grosor_mm']}",
                    f"Usa un radio de {eng['grosor_mm'] / 2:g} mm o menos, o aumenta el grosor.",
                )
            )
        seen: set[tuple[str, int]] = set()
        for p in data["suavizado"]:
            stage = StageName.PRE_SMOOTHING if p["fase"] == "previa" else StageName.FINAL_SMOOTHING
            if p["algoritmo"] == "taubin" and abs(p["mu"]) <= p["lambda"]:
                found.append(
                    ConfigProblem(
                        stage,
                        "En Taubin, |mu| debe ser mayor que lambda.",
                        f"mu = {p['mu']} y lambda = {p['lambda']}",
                        "Aumenta |mu| o reduce lambda.",
                    )
                )
            key = (p["fase"], p["orden"])
            if key in seen:
                found.append(
                    ConfigProblem(
                        stage,
                        "El orden de las pasadas no puede repetirse dentro de una fase.",
                        f"fase = {p['fase']}, orden = {p['orden']}",
                        "Asigna un orden distinto a cada pasada.",
                    )
                )
            seen.add(key)
        if not any(p["fase"] == "final" for p in data["suavizado"]):
            found.append(
                ConfigProblem(
                    StageName.FINAL_SMOOTHING,
                    "Debe haber al menos una pasada de suavizado en la fase final.",
                    None,
                    "Agrega una pasada con fase final.",
                )
            )
        return found

    def ensure_valid(self) -> None:
        """Lanza `ParameterOutOfRangeError` con el primer problema encontrado."""
        problems = self.problems()
        if problems:
            first = problems[0]
            raise ParameterOutOfRangeError(
                first.message,
                stage=first.stage.value if first.stage else None,
                cause=first.cause,
                action=first.action,
            )


def _stage_for_path(path: list[Any], data: Mapping[str, Any]) -> StageName | None:
    if not path:
        return None
    head = path[0]
    if head == "reparacion":
        return StageName.REPAIR
    if head == "engrosado":
        return StageName.THICKENING
    if head in ("zonas", "lineas_division", "tramos"):
        return StageName.PATTERNS
    if head == "exportacion":
        return StageName.VALIDATION
    if head == "opciones_suavizado":
        if len(path) > 1 and path[1] == "previa":
            return StageName.PRE_SMOOTHING
        return StageName.FINAL_SMOOTHING
    if head == "suavizado":
        if len(path) > 1 and isinstance(path[1], int):
            try:
                phase = data["suavizado"][path[1]].get("fase")
            except (KeyError, IndexError, TypeError, AttributeError):
                phase = None
            if phase == "previa":
                return StageName.PRE_SMOOTHING
        return StageName.FINAL_SMOOTHING
    return None
