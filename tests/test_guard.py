"""Guardia de seguridad (ADR-09): token, Host y Origin."""

from __future__ import annotations

import pytest
from starlette.websockets import WebSocketDisconnect

from tests.conftest import AUTH, BASE, PORT, TOKEN

# El cliente de pruebas conecta los WebSocket a `testserver`; se fija el Host real.
WS_HOST = {"Host": f"127.0.0.1:{PORT}"}


def test_health_is_open_without_token(client):
    response = client.get("/api/v1/salud", headers={"Authorization": ""})
    assert response.status_code == 200
    assert response.json()["estado"] == "ok"


def test_missing_token_is_401(client):
    response = client.get("/api/v1/archivos", headers={"Authorization": ""})
    assert response.status_code == 401
    assert response.json()["codigo"] == "TOKEN_INVALIDO"


def test_wrong_token_is_401(client):
    response = client.get("/api/v1/archivos", headers={"Authorization": "Bearer otro"})
    assert response.status_code == 401


def test_valid_token_is_accepted(client, tmp_path):
    assert client.get("/api/v1/archivos", params={"ruta": str(tmp_path)}).status_code == 200


@pytest.mark.parametrize("host", ["evil.example", "127.0.0.1:9999", "127.0.0.1", f"192.168.1.5:{PORT}"])
def test_foreign_host_is_403_even_on_health(client, host):
    response = client.get("/api/v1/salud", headers={"Host": host})
    assert response.status_code == 403
    assert response.json()["codigo"] == "ACCESO_DENEGADO"


def test_localhost_host_is_allowed(client):
    assert client.get("/api/v1/salud", headers={"Host": f"localhost:{PORT}"}).status_code == 200


def test_foreign_origin_is_403_and_own_origin_is_allowed(client):
    denied = client.get("/api/v1/salud", headers={"Origin": "http://evil.example"})
    assert denied.status_code == 403
    assert denied.json()["codigo"] == "ACCESO_DENEGADO"
    assert client.get("/api/v1/salud", headers={"Origin": BASE}).status_code == 200


def test_websocket_requires_token_as_first_message(client):
    with client.websocket_connect("/api/v1/eventos", headers=WS_HOST) as ws:
        ws.send_json({"tipo": "autenticar", "token": "incorrecto"})
        with pytest.raises(WebSocketDisconnect) as info:
            ws.receive_json()
        assert info.value.code == 4401


def test_websocket_accepts_valid_token(client):
    with client.websocket_connect("/api/v1/eventos", headers=WS_HOST) as ws:
        ws.send_json({"tipo": "autenticar", "token": TOKEN})
        # Sin eventos pendientes: la conexion sigue abierta y se cierra limpia.


def test_websocket_with_foreign_origin_is_rejected(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/v1/eventos", headers={**WS_HOST, "Origin": "http://evil.example"}) as ws:
            ws.receive_json()


def test_unknown_api_route_does_not_leak_without_token(client):
    assert AUTH["Authorization"].endswith(TOKEN)
    assert client.get("/api/v1/ortesis/actual", headers={"Authorization": ""}).status_code == 401

