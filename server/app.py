"""Fabrica de la aplicacion FastAPI: guardia, rutas, eventos e interfaz estatica."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from core.errors import AlgorithmError, OrthosisError, ParameterOutOfRangeError
from server.api.routes import build_router
from server.config_store import ConfigStore
from server.events import EventPublisher
from server.files import FileAccess, TempFolder
from server.guard import (
    WS_CLOSE_UNAUTHORIZED,
    AccessDeniedError,
    Guard,
    HostGuardMiddleware,
    InvalidTokenError,
    first_message_token,
)
from server.service import OrthosisService
from server.settings import Settings

log = logging.getLogger("ortesislab.server")
_WS_AUTH_TIMEOUT_S = 5.0


def create_app(settings: Settings) -> FastAPI:
    guard = Guard(settings.token, settings.port)
    publisher = EventPublisher()
    files = FileAccess()
    temp = TempFolder(settings.temp_root)
    service = OrthosisService(
        files,
        ConfigStore(),
        temp,
        publisher,
        kill_timeout_s=settings.kill_timeout_s,
        log_path=str(settings.log_path) if settings.log_path else None,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        removed = temp.remove_orphans()
        if removed:
            log.info("Carpetas temporales huerfanas borradas: %d", removed)
        service.tasks.start(asyncio.get_running_loop())
        try:
            yield
        finally:
            service.shutdown()

    app = FastAPI(
        title="OrtesisLab API local",
        version="1.0.0",
        openapi_url="/api/v1/openapi.json",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.service = service
    app.state.publisher = publisher
    app.state.guard = guard
    app.add_middleware(HostGuardMiddleware, guard=guard)

    # ------------------------------------------------------------- errores
    def error_response(exc: OrthosisError) -> JSONResponse:
        return JSONResponse(exc.to_dict(), status_code=exc.http_status or 500)

    @app.exception_handler(OrthosisError)
    async def orthosis_error_handler(_: Request, exc: OrthosisError) -> JSONResponse:
        return error_response(exc)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", ()))
        return error_response(
            ParameterOutOfRangeError(
                "La peticion tiene un valor no valido.",
                cause=f"{where}: {first.get('msg', '')}".strip(": "),
                action="Corrige el valor y vuelve a enviar.",
            )
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(_: Request, exc: Exception) -> JSONResponse:
        log.exception("Error inesperado en la API", exc_info=exc)
        return error_response(
            AlgorithmError(
                "Ocurrio un error inesperado.",
                action="Vuelve a intentarlo; si persiste, revisa el registro local.",
            )
        )

    # ------------------------------------------------------------- rutas
    app.include_router(build_router(service, files, guard))

    @app.websocket("/api/v1/eventos")
    async def events(ws: WebSocket) -> None:
        try:
            guard.check_origin(ws.headers.get("origin"))
        except AccessDeniedError:
            await ws.close(code=4403)
            return
        await ws.accept()
        try:
            first: Any = await asyncio.wait_for(ws.receive_json(), _WS_AUTH_TIMEOUT_S)
            guard.check_token(first_message_token(first))
        except WebSocketDisconnect:
            return
        except (asyncio.TimeoutError, ValueError, InvalidTokenError):
            try:
                await ws.close(code=WS_CLOSE_UNAUTHORIZED)
            except (WebSocketDisconnect, RuntimeError):
                pass
            return

        subscriber = publisher.subscribe()
        incoming = asyncio.create_task(ws.receive_text())
        outgoing = asyncio.create_task(subscriber.get())
        try:
            while True:
                done, _ = await asyncio.wait(
                    {incoming, outgoing}, return_when=asyncio.FIRST_COMPLETED
                )
                if outgoing in done:
                    await ws.send_json(outgoing.result())
                    outgoing = asyncio.create_task(subscriber.get())
                if incoming in done:
                    incoming.result()  # lanza WebSocketDisconnect si el cliente se fue
                    incoming = asyncio.create_task(ws.receive_text())  # mensajes extra: se ignoran
        except WebSocketDisconnect:
            pass
        finally:
            incoming.cancel()
            outgoing.cancel()
            publisher.unsubscribe(subscriber)

    # ------------------------------------------------- interfaz estatica
    if settings.web_dist and settings.web_dist.is_dir():
        app.mount("/", StaticFiles(directory=settings.web_dist, html=True), name="web")

    return app
