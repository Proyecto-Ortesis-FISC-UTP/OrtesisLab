"""Rutas de la API v1: traducen HTTP a llamadas al servicio (API, seccion 2)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Response
from fastapi.concurrency import run_in_threadpool

from core import CORE_VERSION
from core.model import StageName
from server import schemas
from server.files import FileAccess
from server.guard import Guard
from server.service import OrthosisService

ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    404: {"model": schemas.ApiError},
    409: {"model": schemas.ApiError},
    422: {"model": schemas.ApiError},
}


def build_router(service: OrthosisService, files: FileAccess, guard: Guard) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    # ---------------------------------------------------------------- sistema
    @router.get("/salud", tags=["sistema"], response_model=schemas.Health,
                dependencies=[Depends(guard.public)])
    async def health() -> schemas.Health:
        return schemas.Health(version=CORE_VERSION)

    secured = APIRouter(dependencies=[Depends(guard)], responses=ERROR_RESPONSES)

    @secured.get("/archivos", tags=["sistema"], response_model=schemas.FileList)
    async def list_files(ruta: str | None = Query(default=None)) -> schemas.FileList:
        listing = await run_in_threadpool(files.list, ruta)
        return schemas.FileList(
            ruta=listing.path,
            padre=listing.parent,
            entradas=[
                schemas.FileEntryModel(nombre=e.name, tipo=e.kind, bytes=e.size)  # type: ignore[arg-type]
                for e in listing.entries
            ],
        )

    # ---------------------------------------------------------------- ortesis
    @secured.post("/ortesis", tags=["ortesis"], status_code=201,
                  response_model=schemas.OrthosisState)
    async def import_stl(body: schemas.ImportRequest) -> schemas.OrthosisState:
        return await run_in_threadpool(service.import_stl, body.ruta_stl)

    @secured.get("/ortesis/actual", tags=["ortesis"], response_model=schemas.OrthosisState)
    async def current() -> schemas.OrthosisState:
        return service.state()

    @secured.delete("/ortesis/actual", tags=["ortesis"], status_code=204)
    async def close() -> Response:
        await run_in_threadpool(service.close)
        return Response(status_code=204)

    @secured.get("/ortesis/actual/malla", tags=["ortesis"],
                 responses={200: {"content": {"model/stl": {}}}})
    async def mesh(etapa: str = Query(default="origen")) -> Response:
        payload, fingerprint, stale = await run_in_threadpool(service.mesh, etapa)
        headers = {"X-Huella": fingerprint}
        if stale:
            headers["X-Obsoleta"] = "true"
        return Response(payload, media_type="model/stl", headers=headers)

    @secured.post("/ortesis/actual/reescalar", tags=["ortesis"],
                  response_model=schemas.OrthosisState)
    async def rescale(body: schemas.RescaleRequest) -> schemas.OrthosisState:
        return await run_in_threadpool(service.rescale, body.factor)

    @secured.get("/ortesis/actual/configuracion", tags=["ortesis"])
    async def get_config() -> dict[str, Any]:
        return service.get_config()

    @secured.put("/ortesis/actual/configuracion", tags=["ortesis"],
                 response_model=schemas.OrthosisState)
    async def put_config(body: dict[str, Any] = Body(...)) -> schemas.OrthosisState:
        return service.replace_config(body)

    # ----------------------------------------------------------------- etapas
    @secured.patch("/ortesis/actual/etapas/{etapa}/parametros", tags=["etapas"],
                   response_model=schemas.OrthosisState)
    async def patch_parameters(
        etapa: StageName, body: dict[str, Any] = Body(..., media_type="application/merge-patch+json")
    ) -> schemas.OrthosisState:
        return service.update_parameters(etapa, body)

    @secured.post("/ortesis/actual/diagnostico", tags=["etapas"], response_model=schemas.Diagnosis)
    async def diagnose() -> schemas.Diagnosis:
        return await run_in_threadpool(service.diagnose)

    @secured.post("/ortesis/actual/etapas/{etapa}/ejecutar", tags=["etapas"],
                  status_code=202, response_model=schemas.Task)
    async def run_stage(etapa: StageName, response: Response) -> schemas.Task:
        task = service.run_stage(etapa)
        response.headers["Location"] = f"/api/v1/tareas/{task.id}"
        return task

    @secured.get("/ortesis/actual/etapas/{etapa}/reporte", tags=["etapas"],
                 response_model=schemas.StageReport)
    async def report(etapa: StageName) -> schemas.StageReport:
        return service.report(etapa)

    @secured.post("/ortesis/actual/flujo", tags=["etapas"], status_code=202,
                  response_model=schemas.Task)
    async def run_flow(response: Response, body: schemas.FlowRequest | None = None) -> schemas.Task:
        body = body or schemas.FlowRequest()
        task = service.run_flow(body.desde, body.exportar)
        response.headers["Location"] = f"/api/v1/tareas/{task.id}"
        return task

    # --------------------------------------------------------------- reparacion
    @secured.post("/ortesis/actual/reparacion/linea-recorte", tags=["etapas"],
                  response_model=schemas.TrimLinePreview)
    async def preview_trim(body: schemas.TrimParams | None = Body(default=None)) -> schemas.TrimLinePreview:
        patch = body.model_dump(exclude_none=True) if body else None
        return await run_in_threadpool(service.preview_trim, patch)

    @secured.post("/ortesis/actual/reparacion/zona", tags=["etapas"],
                  response_model=schemas.ZoneSelection)
    async def preview_zone(body: schemas.FillZoneRequest) -> schemas.ZoneSelection:
        return await run_in_threadpool(
            service.preview_zone, body.centro, body.radio_mm, body.margen_contorno_mm
        )

    # --------------------------------------------------------------- patrones
    @secured.post("/ortesis/actual/lineas/proyectar", tags=["patrones"],
                  response_model=schemas.ProjectedLine)
    async def project_line(body: schemas.LineProjectionRequest) -> schemas.ProjectedLine:
        return await run_in_threadpool(service.project_line, body.puntos, body.cerrada)

    @secured.post("/ortesis/actual/patrones/tramo/curvas", tags=["patrones"],
                  response_model=schemas.BandCurvesResponse)
    async def band_curves(body: schemas.BandCurvesRequest) -> schemas.BandCurvesResponse:
        return await run_in_threadpool(service.band_curves, body.inicio, body.fin)

    @secured.post("/ortesis/actual/patrones/vista-previa", tags=["patrones"],
                  status_code=202, response_model=schemas.Task)
    async def preview_patterns(response: Response) -> schemas.Task:
        task = service.preview_patterns()
        response.headers["Location"] = f"/api/v1/tareas/{task.id}"
        return task

    # --------------------------------------------------------------- exportar
    @secured.post("/ortesis/actual/exportar", tags=["ortesis"],
                  response_model=schemas.ExportResult)
    async def export(body: schemas.ExportRequest) -> schemas.ExportResult:
        return await run_in_threadpool(
            service.export, body.ruta_destino, body.sobrescribir, body.etapa
        )

    # ----------------------------------------------------------------- tareas
    @secured.get("/tareas/{task_id}", tags=["tareas"], response_model=schemas.Task)
    async def get_task(task_id: str) -> schemas.Task:
        return service.task(task_id)

    @secured.delete("/tareas/{task_id}", tags=["tareas"], status_code=202)
    async def cancel_task(task_id: str) -> Response:
        service.task(task_id)  # 404 si no es la tarea actual
        service.cancel_task(task_id)
        return Response(status_code=202)

    # ---------------------------------------------------------- configuraciones
    @secured.post("/configuraciones/guardar", tags=["configuraciones"],
                  response_model=schemas.SaveResult)
    async def save_config(body: schemas.SaveRequest | None = None) -> schemas.SaveResult:
        body = body or schemas.SaveRequest()
        return await run_in_threadpool(service.save_config, body.ruta, body.sobrescribir)

    @secured.post("/configuraciones/abrir", tags=["configuraciones"],
                  response_model=schemas.OrthosisState)
    async def open_config(body: schemas.OpenRequest) -> schemas.OrthosisState:
        return await run_in_threadpool(
            service.open_config, body.ruta, body.ruta_stl, body.aceptar_huella_distinta
        )

    router.include_router(secured)
    return router
