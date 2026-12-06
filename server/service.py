"""Servicio de ortesis: la unica ortesis abierta y su configuracion vigente (R-07).

Traduce las operaciones de la API a llamadas al orquestador, al gestor de
tareas y al acceso a archivos. No calcula geometria: eso lo hace el proceso
trabajador con el nucleo.
"""

from __future__ import annotations

import functools
import json
import threading
from pathlib import Path
from typing import Any, Callable, TypeVar

from core.algorithms.bands import BandCompiler
from core.algorithms.contour import ContourParams, ContourTrimmer, TrimOutcome
from core.algorithms.fairing import FillZone, ZoneFiller
from core.algorithms.patterns import LineProjector
from core.algorithms.repair import Tolerances, diagnose, repair
from core.model.config import merge_patch
from core.errors import (
    BlockingRuleError,
    FingerprintMismatchError,
    NoOrthosisError,
    ParameterOutOfRangeError,
    PathNotFoundError,
    ResultNotAvailableError,
    TargetExistsError,
    TaskInProgressError,
)
from core.io import StlWriter, load_mesh_npz, save_mesh_npz
from core.model import STAGE_ORDER, Mesh, OrthosisConfig, StageName
from server import schemas
from server.config_store import ConfigStore
from server.events import EventPublisher
from server.files import FileAccess, TempFolder
from server.orchestrator import Orchestrator, StageRecord, StageStatus
from server.tasks.job import Job, Task
from server.tasks.manager import TaskManager

F = TypeVar("F", bound=Callable[..., Any])
DEFAULT_SEED = 42
ORIGIN_FILE = "origen.npz"
PREVIEW_FILE = "vista_previa_patrones.npz"
PREVIEW_STAGE = "vista_previa_patrones"
ORIGIN_STAGE = "origen"


def _exclusive(method: F) -> F:
    """Una operacion a la vez sobre la sesion; si hay otra en curso, responde 409."""

    @functools.wraps(method)
    def wrapper(self: "OrthosisService", *args: Any, **kwargs: Any) -> Any:
        if not self._lock.acquire(blocking=False):
            raise TaskInProgressError(
                "Hay otra operacion en curso.", action="Espera a que termine e intenta de nuevo."
            )
        try:
            return method(self, *args, **kwargs)
        finally:
            self._lock.release()

    return wrapper  # type: ignore[return-value]


def _reading(method: F) -> F:
    """Lectura de la sesion: espera su turno en vez de responder 409 (varias lecturas pueden coincidir)."""

    @functools.wraps(method)
    def wrapper(self: "OrthosisService", *args: Any, **kwargs: Any) -> Any:
        with self._lock:
            return method(self, *args, **kwargs)

    return wrapper  # type: ignore[return-value]


class OrthosisService:
    def __init__(
        self,
        files: FileAccess,
        config_store: ConfigStore,
        temp: TempFolder,
        publisher: EventPublisher,
        kill_timeout_s: float = 5.0,
        log_path: str | None = None,
    ) -> None:
        self.files = files
        self.config_store = config_store
        self.temp = temp
        self.publisher = publisher
        self.orchestrator = Orchestrator()
        self.tasks = TaskManager(self._on_worker_message, kill_timeout_s, log_path)
        self._lock = threading.RLock()
        self._config: OrthosisConfig | None = None
        self._config_path: Path | None = None
        self._origin_path: str | None = None
        self._origin_summary: schemas.MeshSummary | None = None
        self._origin_fp: str = ""
        self._saved = "sin_guardar"
        self._previews: dict[str, tuple[str, Any]] = {}  # vista previa -> (clave, resultado)

    # ------------------------------------------------------------ utilidades
    def _require(self) -> OrthosisConfig:
        if self._config is None:
            raise NoOrthosisError(
                "No hay una ortesis abierta.",
                action="Importa un STL o abre una configuracion.",
            )
        return self._config

    def _ensure_idle(self) -> None:
        if self.tasks.busy:
            raise TaskInProgressError(
                "Hay una tarea en curso.", action="Espera a que termine o cancelala."
            )

    @property
    def _origin_file(self) -> Path:
        return self.temp.path / ORIGIN_FILE

    @property
    def _preview_file(self) -> Path:
        return self.temp.path / PREVIEW_FILE

    def _mark_modified(self) -> None:
        if self._saved == "guardada":
            self._saved = "modificada"

    def _drop_preview(self) -> None:
        self._preview_file.unlink(missing_ok=True)

    def _open_origin(self, mesh: Mesh, stl_path: str, config: OrthosisConfig) -> None:
        """Importar otro STL o abrir otra configuracion vacia la cache (SDD, 6.3)."""
        self.temp.clear()
        self.orchestrator.reset()
        save_mesh_npz(mesh, self._origin_file)
        summary = mesh.summary()
        self._origin_fp = summary.fingerprint
        self._origin_path = stl_path
        self._origin_summary = schemas.MeshSummary(
            vertices=summary.vertices,
            caras=summary.faces,
            dimensiones_mm=list(summary.dimensions_mm),
            cerrada=summary.closed,
            huella=summary.fingerprint,
        )
        self._config = config

    # ---------------------------------------------------------------- estado
    def state(self) -> schemas.OrthosisState:
        self._require()
        assert self._origin_summary is not None and self._origin_path is not None
        stages = []
        for stage in STAGE_ORDER:
            record = self.orchestrator.result(stage)
            error = self.orchestrator.error(stage)
            stages.append(
                schemas.StageState(
                    etapa=stage,
                    estado=self.orchestrator.status(stage).value,  # type: ignore[arg-type]
                    duracion_s=record.duration_s if record else None,
                    advertencias=[schemas.StageWarning(**w) for w in (record.warnings if record else [])],
                    error=schemas.ApiError(**error) if error else None,
                )
            )
        return schemas.OrthosisState(
            origen=schemas.OrthosisOrigin(ruta_stl=self._origin_path, resumen=self._origin_summary),
            ruta_configuracion=str(self._config_path) if self._config_path else None,
            guardado=self._saved,  # type: ignore[arg-type]
            etapas=stages,
            tarea=self._task_model(self.tasks.current),
            exportable=self._exportable(),
        )

    def _exportable(self) -> bool:
        return self._origin_path is not None

    @staticmethod
    def _task_model(task: Task | None) -> schemas.Task | None:
        if task is None:
            return None
        return schemas.Task(
            id=task.id,
            estado=task.state,  # type: ignore[arg-type]
            etapas=task.stages,  # type: ignore[arg-type]
            etapa_actual=task.current_stage,  # type: ignore[arg-type]
            progreso=task.progress,
            error=schemas.ApiError(**task.error) if task.error else None,
        )

    def task(self, task_id: str) -> schemas.Task:
        task = self._task_model(self.tasks.status(task_id))
        assert task is not None
        return task

    # --------------------------------------------------------------- importar
    @_exclusive
    def import_stl(self, stl_path: str) -> schemas.OrthosisState:
        self._ensure_idle()
        mesh = self.files.read_stl(stl_path)
        resolved = str(Path(stl_path).resolve())
        fingerprint = mesh.fingerprint()
        config = OrthosisConfig.default(Path(resolved).stem, resolved, fingerprint)
        self._open_origin(mesh, resolved, config)
        self._config_path = None
        self._saved = "sin_guardar"
        return self.state()

    @_exclusive
    def close(self) -> None:
        self._require()
        self._ensure_idle()
        self.temp.clear()
        self.orchestrator.reset()
        self._config = None
        self._config_path = None
        self._origin_path = None
        self._origin_summary = None
        self._origin_fp = ""
        self._saved = "sin_guardar"

    @_exclusive
    def rescale(self, factor: float) -> schemas.OrthosisState:
        """Corrige las unidades del origen; todas las etapas quedan pendientes."""
        config = self._require()
        self._ensure_idle()
        origin = load_mesh_npz(self._origin_file)
        scaled = Mesh.create(origin.vertices * factor, origin.faces)
        assert self._origin_path is not None
        new_config = config.with_origin(self._origin_path, scaled.fingerprint())
        self._open_origin(scaled, self._origin_path, new_config)
        self._mark_modified()
        return self.state()

    # ---------------------------------------------------------------- mallas
    @_reading
    def mesh(self, stage: str | None) -> tuple[bytes, str, bool]:
        """STL binario de la malla pedida, su huella y si esta obsoleta."""
        self._require()
        name = stage or ORIGIN_STAGE
        if name == ORIGIN_STAGE:
            mesh = load_mesh_npz(self._origin_file)
            return StlWriter.to_bytes(mesh), self._origin_fp, False
        if name == PREVIEW_STAGE:
            if not self._preview_file.exists():
                raise ResultNotAvailableError(
                    "No hay vista previa de patrones.",
                    stage="patrones",
                    action="Calcula la vista previa primero.",
                )
            mesh = load_mesh_npz(self._preview_file)
            return StlWriter.to_bytes(mesh), mesh.fingerprint(), False
        try:
            stage_name = StageName(name)
        except ValueError as exc:
            raise ParameterOutOfRangeError(
                "Etapa desconocida.", cause=name, action="Usa una etapa valida u `origen`."
            ) from exc
        record = self._available_record(stage_name)
        mesh = load_mesh_npz(record.mesh_path)
        stale = self.orchestrator.status(stage_name) == StageStatus.STALE
        return StlWriter.to_bytes(mesh), record.fingerprint, stale

    def _available_record(self, stage: StageName) -> StageRecord:
        record = self.orchestrator.result(stage)
        status = self.orchestrator.status(stage)
        if record is None or status in (
            StageStatus.PENDING,
            StageStatus.FAILED,
            StageStatus.CANCELLED,
        ):
            raise ResultNotAvailableError(
                "La etapa no tiene resultado.",
                stage=stage.value,
                cause=f"estado: {status.value}",
                action="Ejecuta la etapa.",
            )
        return record

    # ---------------------------------------------------------- configuracion
    def get_config(self) -> dict[str, Any]:
        return self._require().to_dict()

    @_exclusive
    def replace_config(self, data: dict[str, Any]) -> schemas.OrthosisState:
        current = self._require()
        self._ensure_idle()
        assert self._origin_path is not None
        candidate = OrthosisConfig.from_dict(data).with_origin(self._origin_path, self._origin_fp)
        candidate.ensure_valid()
        if candidate.bands:
            BandCompiler().validate_no_overlap(self._pattern_surface(), candidate.bands)
        for stage in STAGE_ORDER:
            if candidate.stage_params(stage) != current.stage_params(stage):
                self.orchestrator.invalidate(stage)
                if STAGE_ORDER.index(stage) <= STAGE_ORDER.index(StageName.PATTERNS):
                    self._drop_preview()
                break
        self._config = candidate
        self._mark_modified()
        return self.state()

    @_exclusive
    def update_parameters(self, stage: StageName, patch: dict[str, Any]) -> schemas.OrthosisState:
        config = self._require()
        self._ensure_idle()
        candidate = config.with_stage_params(stage, patch)
        candidate.ensure_valid()  # si falla, no cambia nada
        if stage == StageName.PATTERNS and candidate.bands:
            BandCompiler().validate_no_overlap(self._pattern_surface(), candidate.bands)
        self._config = candidate
        self.orchestrator.invalidate(stage)
        if STAGE_ORDER.index(stage) <= STAGE_ORDER.index(StageName.PATTERNS):
            self._drop_preview()
        self._mark_modified()
        return self.state()

    # --------------------------------------------------------------- calculo
    def diagnose(self) -> schemas.Diagnosis:
        config = self._require()
        mesh = load_mesh_npz(self._origin_file)
        result = diagnose(mesh, Tolerances.from_params(config.stage_params(StageName.REPAIR)))
        return schemas.Diagnosis(
            fallos=[schemas.DiagnosisFault(codigo=c, cantidad=n) for c, n in result.counts.items()]
        )

    @_exclusive
    def run_stage(self, stage: StageName) -> schemas.Task:
        """Ejecuta (o repite) una etapa y las anteriores que no esten vigentes."""
        return self._start(stage, force_from=stage, export=None)

    @_exclusive
    def run_flow(
        self, start: StageName | None, export: schemas.ExportRequest | None
    ) -> schemas.Task:
        if export is not None:
            assert self._origin_path is not None
            self._require()
            self.files.check_export_target(export.ruta_destino, export.sobrescribir, self._origin_path)
        return self._start(StageName.VALIDATION, force_from=start, export=export)

    def _start(
        self,
        target: StageName,
        force_from: StageName | None,
        export: schemas.ExportRequest | None,
    ) -> schemas.Task:
        config = self._require()
        self._ensure_idle()
        plan = self.orchestrator.plan(target, config, self._origin_fp, force_from)
        task_id = self.tasks.new_task_id()
        if not plan:
            exported = self._export_now(export) if export else None
            task = self.tasks.register_completed(task_id, [])
            self.publisher.publish("tarea_completada", task.id, None, {"etapas": [], "ruta_exportada": exported})
            model = self._task_model(task)
            assert model is not None
            return model
        previous = self.orchestrator.input_of(plan[0])
        job = Job(
            task_id=task_id,
            kind="stages",
            stages=tuple(s.value for s in plan),
            input_path=str(previous.mesh_path if previous else self._origin_file),
            source_key=previous.cache_key if previous else self._origin_fp,
            config=config.to_dict(),
            output_dir=str(self.temp.path),
            seed=DEFAULT_SEED,
            scan_path=str(self._origin_file),
            export={"ruta_destino": export.ruta_destino, "sobrescribir": export.sobrescribir}
            if export
            else None,
        )
        task = self.tasks.submit(job)
        model = self._task_model(task)
        assert model is not None
        return model

    @_exclusive
    def preview_patterns(self) -> schemas.Task:
        config = self._require()
        self._ensure_idle()
        if self.orchestrator.plan(StageName.FINAL_SMOOTHING, config, self._origin_fp):
            raise BlockingRuleError(
                "La vista previa necesita el suavizado final al dia.",
                stage=StageName.PATTERNS.value,
                action="Ejecuta el flujo hasta el suavizado final.",
            )
        source = self.orchestrator.result(StageName.FINAL_SMOOTHING)
        assert source is not None
        self._drop_preview()
        job = Job(
            task_id=self.tasks.new_task_id(),
            kind="preview",
            stages=(StageName.PATTERNS.value,),
            input_path=str(source.mesh_path),
            source_key=source.cache_key,
            config=config.to_dict(),
            output_dir=str(self.temp.path),
            seed=DEFAULT_SEED,
        )
        model = self._task_model(self.tasks.submit(job))
        assert model is not None
        return model

    def cancel_task(self, task_id: str) -> None:
        self.tasks.cancel(task_id)

    def report(self, stage: StageName) -> schemas.StageReport:
        self._require()
        record = self._available_record(stage)
        details = record.details
        checks = details.get("comprobaciones")
        recorte = details.get("recorte")
        zonas = details.get("zonas")
        return schemas.StageReport(
            etapa=stage,
            metricas=schemas.Metrics(**record.metrics),
            antes=details.get("antes"),
            despues=details.get("despues"),
            comprobaciones=[schemas.CheckReport(**c) for c in checks] if checks is not None else None,
            recorte=schemas.TrimReport(**recorte) if recorte else None,
            zonas=[schemas.ZoneFillReport(**z) for z in zonas] if zonas is not None else None,
            advertencias=[schemas.StageWarning(**w) for w in record.warnings],
        )

    def preview_trim(self, patch: dict[str, Any] | None) -> schemas.TrimLinePreview:
        """Linea de recorte sobre la malla reparada, sin aplicarla (RF-35)."""
        params = self._repair_params(patch)
        outcome = self._trimmed_surface(params)
        return schemas.TrimLinePreview(
            polilinea=outcome.line.points.tolist() if outcome.line is not None else [],
            area_recortada_mm2=outcome.area_removed_mm2,
            recorte_max_mm=outcome.max_trim_mm,
        )

    def preview_zone(self, center: list[float], radius_mm: float, margin_mm: float) -> schemas.ZoneSelection:
        """Extension de una zona de relleno sobre la malla ya recortada (RF-36)."""
        zone = FillZone.from_dict({"centro": center, "radio_mm": radius_mm, "margen_contorno_mm": margin_mm})
        view = ZoneFiller().describe(self._trimmed_surface(self._repair_params()).mesh, zone)
        return schemas.ZoneSelection(
            vertices=view.vertex_count,
            area_mm2=view.area_mm2,
            toca_contorno=view.touches_contour,
            borde=view.border.tolist(),
        )

    # Las vistas previas se piden en cada cambio de un control. La reparacion (F-01 a
    # F-12) y el recorte se guardan con una clave de lo que los determina y solo se
    # recalculan cuando cambia el escaneo o sus parametros.
    def _repair_params(self, contour_patch: dict[str, Any] | None = None) -> dict[str, Any]:
        config = self._require()
        self._available_record(StageName.REPAIR)
        params = config.stage_params(StageName.REPAIR)
        if contour_patch:
            params = merge_patch(params, {"recorte_contorno": contour_patch})
        return params

    def _repaired_surface(self, params: dict[str, Any]) -> Mesh:
        """F-01 a F-12 sobre el origen: la base del recorte y de las zonas, sin aplicarlos."""
        own = {k: v for k, v in params.items() if k not in ("recorte_contorno", "zonas_relleno")}
        key = self._origin_fp + json.dumps(own, sort_keys=True, default=str)

        def compute() -> Mesh:
            origin = load_mesh_npz(self._origin_file)
            return repair(origin, Tolerances.from_params(params), set(params["fallos_activos"])).mesh

        return self._cached("reparada", key, compute)

    def _trimmed_surface(self, params: dict[str, Any]) -> TrimOutcome:
        surface = self._repaired_surface(params)
        contour = ContourParams.from_dict(params.get("recorte_contorno"))
        key = surface.fingerprint() + json.dumps(params.get("recorte_contorno"), sort_keys=True, default=str)
        return self._cached("recortada", key, lambda: ContourTrimmer().apply(surface, contour))

    def _cached(self, slot: str, key: str, compute: Callable[[], Any]) -> Any:
        hit = self._previews.get(slot)
        if hit is None or hit[0] != key:
            hit = (key, compute())
            self._previews[slot] = hit
        return hit[1]

    def _pattern_surface(self) -> Mesh:
        """Malla sobre la que se proyectan lineas y tramos: suavizado final si existe, si no el origen."""
        final = self.orchestrator.result(StageName.FINAL_SMOOTHING)
        return load_mesh_npz(final.mesh_path if final else self._origin_file)

    def project_line(self, points: list[list[float]], closed: bool) -> schemas.ProjectedLine:
        self._require()
        surface = self._pattern_surface()
        result = LineProjector().project(surface, [tuple(p) for p in points], closed)  # type: ignore[arg-type]
        return schemas.ProjectedLine(
            polilinea=[list(p) for p in result.points],
            longitud_mm=result.length_mm,
            valida=result.valid,
            motivo=result.reason,
        )

    def band_curves(self, start: list[float], end: list[float]) -> schemas.BandCurvesResponse:
        self._require()
        surface = self._pattern_surface()
        result = BandCompiler().curves(
            surface,
            (float(start[0]), float(start[1]), float(start[2])),
            (float(end[0]), float(end[1]), float(end[2])),
        )
        return schemas.BandCurvesResponse(
            curva_inicio=[list(p) for p in result.start_curve],
            curva_fin=[list(p) for p in result.end_curve],
            cota_inicio=result.start_coord,
            cota_fin=result.end_coord,
        )

    # -------------------------------------------------------------- exportar
    @_exclusive
    def export(self, target: str, overwrite: bool, stage: str | None = None) -> schemas.ExportResult:
        self._require()
        self._ensure_idle()
        return schemas.ExportResult(ruta=target, bytes=self._write_export(target, overwrite, stage))

    def _export_now(self, export: schemas.ExportRequest) -> str:
        self._write_export(export.ruta_destino, export.sobrescribir, export.etapa)
        return export.ruta_destino

    def _mesh_for_export(self, stage: str | None) -> Mesh:
        if stage is not None:
            if stage == ORIGIN_STAGE:
                return load_mesh_npz(self._origin_file)
            if stage == PREVIEW_STAGE:
                if not self._preview_file.exists():
                    raise ResultNotAvailableError(
                        "No hay vista previa de patrones.",
                        stage="patrones",
                        action="Calcula la vista previa primero.",
                    )
                return load_mesh_npz(self._preview_file)
            try:
                stage_name = StageName(stage)
            except ValueError as exc:
                raise ParameterOutOfRangeError(
                    "Etapa desconocida.", cause=stage, action="Usa una etapa valida u `origen`."
                ) from exc
            return load_mesh_npz(self._available_record(stage_name).mesh_path)
        for candidate in reversed(STAGE_ORDER):
            record = self.orchestrator.result(candidate)
            if record is not None and self.orchestrator.status(candidate) in (
                StageStatus.COMPLETED,
                StageStatus.STALE,
            ):
                return load_mesh_npz(record.mesh_path)
        return load_mesh_npz(self._origin_file)

    def _write_export(self, target: str, overwrite: bool, stage: str | None = None) -> int:
        assert self._origin_path is not None
        mesh = self._mesh_for_export(stage)
        return self.files.write_export(mesh, target, overwrite, self._origin_path)

    # ---------------------------------------------- guardar y abrir configuracion
    @_exclusive
    def save_config(self, path: str | None, overwrite: bool) -> schemas.SaveResult:
        config = self._require()
        if path:
            target = Path(path)
            if not target.name.lower().endswith(".ortesis.json"):
                target = target.with_name(target.name + ".ortesis.json")
            if target.exists() and not overwrite and target != self._config_path:
                raise TargetExistsError(
                    "El archivo de destino ya existe.",
                    cause=str(target),
                    action="Activa sobrescribir o elige otro nombre.",
                )
        elif self._config_path is not None:
            target = self._config_path
        else:
            raise ParameterOutOfRangeError(
                "Falta la ruta para guardar la configuracion.",
                cause="La ortesis nunca se guardo.",
                action="Indica la ruta del archivo .ortesis.json.",
            )
        if not target.parent.is_dir():
            raise PathNotFoundError(
                "La carpeta de destino no existe.",
                cause=str(target.parent),
                action="Elige una carpeta existente.",
            )
        touched = config.touched()
        self.config_store.write(touched, target)
        self._config = touched
        self._config_path = target
        self._saved = "guardada"
        return schemas.SaveResult(ruta=str(target))

    @_exclusive
    def open_config(
        self, path: str, stl_path: str | None, accept_mismatch: bool
    ) -> schemas.OrthosisState:
        self._ensure_idle()
        config = self.config_store.read(Path(path))
        stl = stl_path or config.origin_path
        mesh = self.files.read_stl(stl)
        fingerprint = mesh.fingerprint()
        matches = fingerprint == config.origin_fingerprint
        if not matches and not accept_mismatch:
            raise FingerprintMismatchError(
                "El STL de origen cambio desde que se guardo la configuracion.",
                cause=f"huella guardada {config.origin_fingerprint[:12]}..., actual {fingerprint[:12]}...",
                action="Repite con aceptar_huella_distinta para abrirla de todos modos.",
            )
        resolved = str(Path(stl).resolve())
        opened = config.with_origin(resolved, fingerprint)
        self._open_origin(mesh, resolved, opened)
        self._config_path = Path(path)
        self._saved = "guardada" if matches and resolved == config.origin_path else "modificada"
        return self.state()

    # ------------------------------------------------------ mensajes del trabajador
    def _on_worker_message(self, msg: dict[str, Any]) -> None:
        """Se llama en el hilo del bucle de eventos para cada mensaje del trabajador."""
        kind: str = msg["tipo"]
        task_id: str = msg["tarea_id"]
        stage_value: str | None = msg.get("etapa")
        data: dict[str, Any] = msg["datos"]
        stage = StageName(stage_value) if stage_value else None

        if kind == "etapa_iniciada":  # interno: no se publica
            if stage:
                self.orchestrator.mark_running(stage)
            return
        if kind == "etapa_completada" and stage:
            self.orchestrator.store(
                StageRecord(
                    stage=stage,
                    cache_key=data["cache_key"],
                    fingerprint=data["huella"],
                    mesh_path=Path(data["ruta_malla"]),
                    metrics=data["metricas"],
                    warnings=data["advertencias"],
                    details=data["detalles"],
                    duration_s=data["duracion_s"],
                )
            )
            data = {"duracion_s": data["duracion_s"], "huella": data["huella"], "metricas": data["metricas"]}
            if STAGE_ORDER.index(stage) <= STAGE_ORDER.index(StageName.PATTERNS):
                self._drop_preview()
        elif kind == "etapa_fallida":
            # Si la validacion ya termino sin aprobar, la etapa sigue completada con su
            # reporte; el evento solo avisa que no se exporto (CU-09).
            if stage and self.orchestrator.status(stage) == StageStatus.RUNNING:
                self.orchestrator.fail(stage, data)
        elif kind == "tarea_cancelada":
            if stage:
                self.orchestrator.interrupted(
                    stage,
                    {"codigo": "TAREA_CANCELADA", "mensaje": "La etapa fue cancelada.", "etapa": stage.value},
                    cancelled=True,
                )
            data = {"etapa": data.get("etapa", stage_value), "motivo": data.get("motivo", "usuario")}
        elif kind == "tarea_terminada":
            kind = "tarea_completada"
            stage_value = None
        self.publisher.publish(kind, task_id, stage_value, data)

    # ---------------------------------------------------------------- cierre
    def shutdown(self) -> None:
        self.tasks.shutdown()
        self.temp.close()
