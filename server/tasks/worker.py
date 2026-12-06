"""Proceso trabajador: ejecuta una etapa a la vez con el nucleo (SAD, 6).

Solo importa `core`; corre en un proceso separado para poder cancelarlo.
Se comunica por dos colas y una bandera de cancelacion cooperativa. Los errores
viajan como datos (SDD, 7.2).
"""

from __future__ import annotations

import logging
import time
import traceback
from pathlib import Path
from typing import Any

from core.errors import AlgorithmError, BlockingRuleError, OrthosisError, StageCancelled
from core.io import StlWriter, load_mesh_npz, save_mesh_npz
from core.model import OrthosisConfig, StageName
from core.stages import ExecutionContext, PatternStage, StageResult, default_pipeline

log = logging.getLogger("ortesislab.worker")

_PROGRESS_INTERVAL_S = 0.1


def _message(job_id: str, kind: str, stage: str | None, data: dict[str, Any]) -> dict[str, Any]:
    return {"tipo": kind, "tarea_id": job_id, "etapa": stage, "datos": data}


def main(job_queue: Any, event_queue: Any, cancel_event: Any, log_path: str | None = None) -> None:
    """Bucle del trabajador; una entrada `None` en `job_queue` lo detiene."""
    if log_path:
        logging.basicConfig(filename=log_path, level=logging.INFO, encoding="utf-8")
    # Warp solo en este proceso: el servidor no lo carga.
    from core.algorithms.gpu import report_gpu_capability

    report_gpu_capability()
    while True:
        job = job_queue.get()
        if job is None:
            return
        current: list[str | None] = [job.stages[0] if job.stages else None]
        try:
            _run_job(job, event_queue, cancel_event, current)
        except StageCancelled:
            event_queue.put(
                _message(job.task_id, "tarea_cancelada", current[0],
                         {"etapa": current[0], "motivo": "usuario"})
            )
        except OrthosisError as exc:
            data = exc.to_dict()
            data["etapa"] = data["etapa"] or current[0]
            event_queue.put(_message(job.task_id, "etapa_fallida", current[0], data))
        except Exception:  # noqa: BLE001 - cualquier fallo inesperado se informa al servidor
            log.error("Error inesperado en el trabajador:\n%s", traceback.format_exc())
            error = AlgorithmError(
                "Un algoritmo fallo de forma inesperada.",
                stage=current[0],
                action="Vuelve a ejecutar la etapa; si persiste, revisa el registro local.",
            )
            event_queue.put(_message(job.task_id, "etapa_fallida", current[0], error.to_dict()))


def _run_job(job: Any, event_queue: Any, cancel_event: Any, current: list[str | None]) -> None:
    config = OrthosisConfig.from_dict(job.config)
    source = load_mesh_npz(job.input_path)
    scan = load_mesh_npz(job.scan_path) if job.scan_path else None
    last_progress = [0.0]

    def on_progress(stage: StageName | None, fraction: float, text: str) -> None:
        now = time.monotonic()
        if fraction < 1.0 and now - last_progress[0] < _PROGRESS_INTERVAL_S:
            return
        last_progress[0] = now
        name = stage.value if stage else current[0]
        event_queue.put(
            _message(job.task_id, "progreso", name, {"fraccion": fraction, "mensaje": text})
        )

    ctx = ExecutionContext(
        seed=job.seed, on_progress=on_progress, is_cancelled=cancel_event.is_set, scan=scan
    )
    out_dir = Path(job.output_dir)

    if job.kind == "preview":
        current[0] = StageName.PATTERNS.value
        preview = PatternStage().preview(source, config.stage_params(StageName.PATTERNS), ctx)
        save_mesh_npz(preview, out_dir / "vista_previa_patrones.npz")
        event_queue.put(
            _message(job.task_id, "tarea_terminada", None, {"etapas": [], "ruta_exportada": None})
        )
        return

    def on_stage_start(stage: StageName) -> None:
        current[0] = stage.value
        event_queue.put(_message(job.task_id, "etapa_iniciada", stage.value, {}))

    def on_stage_done(result: StageResult) -> None:
        path = out_dir / f"{result.stage.value}.npz"
        save_mesh_npz(result.mesh, path)
        warnings = [{"codigo": w.code, "mensaje": w.message} for w in result.warnings]
        for warning in warnings:
            event_queue.put(_message(job.task_id, "advertencia", result.stage.value, warning))
        event_queue.put(
            _message(
                job.task_id,
                "etapa_completada",
                result.stage.value,
                {
                    "duracion_s": result.duration_s,
                    "huella": result.mesh.fingerprint(),
                    "metricas": result.metrics.to_api(),
                    "cache_key": result.cache_key,
                    "ruta_malla": str(path),
                    "advertencias": warnings,
                    "detalles": dict(result.details),
                },
            )
        )

    stages = [StageName(s) for s in job.stages]
    results = default_pipeline().run(
        stages[0],
        source,
        config,
        ctx,
        on_stage_done,
        end=stages[-1],
        source_key=job.source_key,
        on_stage_start=on_stage_start,
    )

    exported: str | None = None
    if job.export:
        final = results[-1]
        StlWriter.write(final.mesh, job.export["ruta_destino"])
        exported = str(job.export["ruta_destino"])
    event_queue.put(
        _message(
            job.task_id,
            "tarea_terminada",
            None,
            {"etapas": list(job.stages), "ruta_exportada": exported},
        )
    )
