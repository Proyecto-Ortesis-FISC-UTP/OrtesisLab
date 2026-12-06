from __future__ import annotations

import time
from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from server.settings import Settings
from tests.meshes import write_sphere_stl

PORT = 8765
TOKEN = "token-de-prueba"
BASE = f"http://127.0.0.1:{PORT}"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def stl_path(tmp_path: Path) -> Path:
    path = tmp_path / "scans" / "paciente.stl"
    path.parent.mkdir()
    write_sphere_stl(path)
    return path


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    settings = Settings(port=PORT, token=TOKEN, temp_root=tmp_path / "tmp", web_dist=None, kill_timeout_s=1.0)
    with TestClient(create_app(settings), base_url=BASE, headers=AUTH) as test_client:
        yield test_client


def wait_task(client: TestClient, task_id: str, timeout: float = 60.0) -> dict:
    """Espera a que la tarea llegue a un estado final."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        task = client.get(f"/api/v1/tareas/{task_id}").json()
        if task["estado"] in ("completada", "fallida", "cancelada"):
            return task
        time.sleep(0.05)
    raise AssertionError(f"La tarea {task_id} no termino en {timeout} s")
