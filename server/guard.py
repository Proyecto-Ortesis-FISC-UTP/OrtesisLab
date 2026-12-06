"""Guardia de seguridad (ADR-09, RNF-10).

Acepta solo peticiones con Host `127.0.0.1` o `localhost` en el puerto de
arranque, Origin ausente o igual al origen propio, y el token de sesion.

- `HostGuardMiddleware` revisa el Host de todo el trafico (HTTP y WebSocket),
  incluida la interfaz estatica, para frenar el DNS rebinding.
- `Guard` es la dependencia de FastAPI de las rutas de la API: Origin y token.
"""

from __future__ import annotations

import json
import secrets
from typing import Any

from fastapi import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from core.errors import OrthosisError


class AccessDeniedError(OrthosisError):
    code = "ACCESO_DENEGADO"
    http_status = 403


class InvalidTokenError(OrthosisError):
    code = "TOKEN_INVALIDO"
    http_status = 401


WS_CLOSE_UNAUTHORIZED = 4401


class Guard:
    def __init__(self, token: str, port: int) -> None:
        self._token = token
        self.port = port
        self.allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        self.allowed_origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}

    # --------------------------------------------------------------- reglas
    def check_host(self, host: str | None) -> None:
        if (host or "").lower() not in self.allowed_hosts:
            raise AccessDeniedError(
                "Host no permitido.",
                cause=f"Host = {host!r}",
                action="Abre la aplicacion desde la direccion que muestra el programa.",
            )

    def check_origin(self, origin: str | None) -> None:
        if origin is not None and origin.lower() not in self.allowed_origins:
            raise AccessDeniedError(
                "Origen no permitido.",
                cause=f"Origin = {origin!r}",
                action="Usa la interfaz que sirve este mismo programa.",
            )

    def check_token(self, token: str | None) -> None:
        if not token or not secrets.compare_digest(token, self._token):
            raise InvalidTokenError(
                "Falta el token de sesion o no coincide.",
                action="Vuelve a abrir la aplicacion desde la direccion que muestra el programa.",
            )

    # -------------------------------------------------------- dependencias
    async def __call__(self, request: Request) -> None:
        """Dependencia de las rutas con token."""
        self.check_origin(request.headers.get("origin"))
        auth = request.headers.get("authorization", "")
        scheme, _, value = auth.partition(" ")
        self.check_token(value.strip() if scheme.lower() == "bearer" else None)

    async def public(self, request: Request) -> None:
        """Dependencia de `/salud`: sin token, pero con la regla de Origin."""
        self.check_origin(request.headers.get("origin"))


class HostGuardMiddleware:
    """Middleware ASGI puro: rechaza Host ajeno antes de llegar a cualquier ruta."""

    def __init__(self, app: ASGIApp, guard: Guard) -> None:
        self.app = app
        self.guard = guard

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = dict(scope["headers"])
        host = headers.get(b"host", b"").decode("latin-1")
        try:
            self.guard.check_host(host)
        except AccessDeniedError as exc:
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 4403})
                return
            body = json.dumps(exc.to_dict()).encode()
            await send(
                {
                    "type": "http.response.start",
                    "status": exc.http_status,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
            return
        await self.app(scope, receive, send)


def first_message_token(message: Any) -> str | None:
    """Token del primer mensaje del WebSocket: `{"tipo": "autenticar", "token": ...}`."""
    if isinstance(message, dict) and message.get("tipo") == "autenticar":
        token = message.get("token")
        return token if isinstance(token, str) else None
    return None
