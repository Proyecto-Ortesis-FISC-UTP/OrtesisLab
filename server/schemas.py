"""Modelos de peticion y respuesta de la API (especificacion de API, seccion 4).

Los nombres de los modelos estan en ingles; sus campos conservan el espanol
porque son lo que viaja en el JSON. Los campos que no aplican van como `None`.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from core.model import StageName

StageStatusValue = Literal["pendiente", "ejecutando", "completada", "obsoleta", "fallida", "cancelada"]
TaskStateValue = Literal["en_cola", "ejecutando", "completada", "fallida", "cancelada"]
SaveStatusValue = Literal["sin_guardar", "guardada", "modificada"]
Point = Annotated[list[float], Field(min_length=3, max_length=3)]


class ApiError(BaseModel):
    codigo: str
    mensaje: str
    etapa: str | None = None
    causa: str | None = None
    accion: str | None = None


class StageWarning(BaseModel):
    codigo: str
    mensaje: str


class MeshSummary(BaseModel):
    vertices: int
    caras: int
    dimensiones_mm: Point
    cerrada: bool
    huella: str


class StageState(BaseModel):
    etapa: StageName
    estado: StageStatusValue
    duracion_s: float | None = None
    advertencias: list[StageWarning] = Field(default_factory=list)
    error: ApiError | None = None


class Task(BaseModel):
    id: str
    estado: TaskStateValue
    etapas: list[StageName]
    etapa_actual: StageName | None = None
    progreso: float = 0.0
    error: ApiError | None = None


class OrthosisOrigin(BaseModel):
    ruta_stl: str
    resumen: MeshSummary


class OrthosisState(BaseModel):
    origen: OrthosisOrigin
    ruta_configuracion: str | None = None
    guardado: SaveStatusValue
    etapas: list[StageState]
    tarea: Task | None = None
    exportable: bool = False


class Metrics(BaseModel):
    hausdorff_mm: float | None = None
    desviacion_media_mm: float | None = None
    cambio_volumen_pct: float | None = None
    grosor_min_mm: float | None = None


class CheckReport(BaseModel):
    codigo: str
    aprobada: bool
    detalle: str | None = None


class TrimReport(BaseModel):
    area_recortada_mm2: float
    recorte_max_mm: float


class ZoneFillReport(BaseModel):
    indice: int
    toca_contorno: bool
    desplazamiento_max_mm: float
    area_mm2: float


class StageReport(BaseModel):
    etapa: StageName
    metricas: Metrics
    antes: dict[str, int] | None = None
    despues: dict[str, int] | None = None
    comprobaciones: list[CheckReport] | None = None
    recorte: TrimReport | None = None
    zonas: list[ZoneFillReport] | None = None
    advertencias: list[StageWarning] = Field(default_factory=list)


class DiagnosisFault(BaseModel):
    codigo: str
    cantidad: int


class DiagnosisHole(BaseModel):
    perimetro_mm: float
    se_rellenara: bool


class Diagnosis(BaseModel):
    fallos: list[DiagnosisFault]
    huecos: list[DiagnosisHole] = Field(default_factory=list)


class TrimParams(BaseModel):
    activo: bool | None = None
    escala_mm: float | None = Field(default=None, ge=2, le=20)
    recorte_min_mm: float | None = Field(default=None, ge=0, le=10)
    recortes_extra: list[dict[str, Any]] | None = None


class TrimLinePreview(BaseModel):
    polilinea: list[Point]
    area_recortada_mm2: float
    recorte_max_mm: float


class FillZoneRequest(BaseModel):
    centro: Point
    radio_mm: float = Field(ge=2, le=40)
    margen_contorno_mm: float = Field(default=4.0, ge=0, le=10)


class ZoneSelection(BaseModel):
    vertices: int
    area_mm2: float
    toca_contorno: bool
    borde: list[Point]


class ProjectedLine(BaseModel):
    polilinea: list[Point]
    longitud_mm: float
    valida: bool
    motivo: str | None = None


class BandCurvesRequest(BaseModel):
    inicio: Point
    fin: Point


class BandCurvesResponse(BaseModel):
    curva_inicio: list[Point]
    curva_fin: list[Point]
    cota_inicio: float
    cota_fin: float


class ExportRequest(BaseModel):
    ruta_destino: str
    sobrescribir: bool = False
    etapa: str | None = None


class ExportResult(BaseModel):
    ruta: str
    bytes: int


class FileEntryModel(BaseModel):
    nombre: str
    tipo: Literal["carpeta", "stl", "configuracion"]
    bytes: int | None = None


class FileList(BaseModel):
    ruta: str
    padre: str | None = None
    entradas: list[FileEntryModel]


class ImportRequest(BaseModel):
    ruta_stl: str


class RescaleRequest(BaseModel):
    factor: float = Field(gt=0)


class FlowRequest(BaseModel):
    desde: StageName | None = None
    exportar: ExportRequest | None = None


class LineProjectionRequest(BaseModel):
    puntos: list[Point] = Field(min_length=2)
    cerrada: bool = False


class SaveRequest(BaseModel):
    ruta: str | None = None
    sobrescribir: bool = False


class SaveResult(BaseModel):
    ruta: str


class OpenRequest(BaseModel):
    ruta: str
    ruta_stl: str | None = None
    aceptar_huella_distinta: bool = False


class Health(BaseModel):
    estado: Literal["ok"] = "ok"
    version: str


JsonDict = dict[str, Any]
