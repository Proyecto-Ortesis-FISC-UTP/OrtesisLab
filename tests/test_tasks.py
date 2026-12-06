"""Gestor de tareas y proceso trabajador (ADR-07, RF-33, R-07)."""

from __future__ import annotations

import asyncio
import dataclasses
import pickle
from pathlib import Path
from typing import Any

import pytest

from core.errors import TaskInProgressError, TaskNotFoundError
from core.io import load_mesh_npz, save_mesh_npz
from core.model import STAGE_ORDER, OrthosisConfig, StageName
from server.tasks.job import Job
from server.tasks.manager import TaskManager
from tests.meshes import uv_sphere

LONG_PASSES = [
    {"fase": "final", "orden": i + 1, "algoritmo": "laplacian", "iteraciones": 200, "lambda": 0.5, "pesos": "uniforme"}
    for i in range(3000)
]


def make_job(tmp_path: Path, *, long: bool = False, stages: tuple[StageName, ...] = STAGE_ORDER) -> Job:
    mesh = uv_sphere()
    origin = tmp_path / "origen.npz"
    save_mesh_npz(mesh, origin)
    config = OrthosisConfig.default("p", "p.stl", mesh.fingerprint()).to_dict()
    if long:
        config["suavizado"] = LONG_PASSES
    return Job(
        task_id="t1",
        kind="stages",
        stages=tuple(s.value for s in stages),
        input_path=str(origin),
        source_key=mesh.fingerprint(),
        config=config,
        output_dir=str(tmp_path),
        scan_path=str(origin),
    )


async def until(predicate, timeout: float = 60.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not predicate():
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError("condicion no cumplida a tiempo")
        await asyncio.sleep(0.02)


def run(coro) -> None:
    asyncio.run(coro)


def test_job_only_carries_paths_and_plain_data(tmp_path):
    job = make_job(tmp_path)
    allowed = (str, int, float, bool, tuple, list, dict, type(None))
    for field in dataclasses.fields(job):
        assert isinstance(getattr(job, field.name), allowed), field.name
    assert pickle.loads(pickle.dumps(job)) == job  # cruza el limite de proceso sin objetos vivos


def test_full_job_completes_and_stores_every_stage(tmp_path):
    async def scenario() -> None:
        messages: list[dict[str, Any]] = []
        manager = TaskManager(messages.append, kill_timeout_s=5)
        manager.start(asyncio.get_running_loop())
        try:
            task = manager.submit(make_job(tmp_path))
            with pytest.raises(TaskInProgressError):  # R-07: una tarea a la vez
                manager.submit(make_job(tmp_path))
            await until(lambda: manager.status("t1").is_final)
            assert task.state == "completada" and task.progress == 1.0
            kinds = [m["tipo"] for m in messages]
            assert kinds.count("etapa_completada") == 6 and kinds[-1] == "tarea_terminada"
            for stage in STAGE_ORDER:
                assert load_mesh_npz(tmp_path / f"{stage.value}.npz").faces.size
            with pytest.raises(TaskNotFoundError):
                manager.status("otra")
            manager.submit(dataclasses.replace(make_job(tmp_path), task_id="t2"))  # libre otra vez
            await until(lambda: manager.status("t2").is_final)
        finally:
            manager.shutdown()

    run(scenario())


def test_cooperative_cancellation(tmp_path):
    async def scenario() -> None:
        messages: list[dict[str, Any]] = []
        manager = TaskManager(messages.append, kill_timeout_s=30)
        manager.start(asyncio.get_running_loop())
        try:
            manager.submit(make_job(tmp_path, long=True))
            # El progreso del suavizado largo indica que la reparacion ya termino y quedo en disco.
            await until(lambda: any(m["tipo"] == "progreso" and m["etapa"] == "suavizado_final" for m in messages))
            manager.cancel("t1")
            await until(lambda: manager.status("t1").is_final)
            last = messages[-1]
            assert last["tipo"] == "tarea_cancelada" and last["datos"]["motivo"] == "usuario"
            assert manager.status("t1").state == "cancelada"
            # Las etapas anteriores a la cancelada conservan su resultado en disco.
            assert (tmp_path / "reparacion.npz").exists()
        finally:
            manager.shutdown()

    run(scenario())


def test_unresponsive_worker_is_killed_after_timeout_and_restarted(tmp_path):
    async def scenario() -> None:
        messages: list[dict[str, Any]] = []
        manager = TaskManager(messages.append, kill_timeout_s=0.0)  # no hay tiempo para cooperar
        manager.start(asyncio.get_running_loop())
        try:
            manager.submit(make_job(tmp_path, long=True))
            await until(lambda: any(m["tipo"] == "progreso" for m in messages))
            manager.cancel("t1")
            await until(lambda: manager.status("t1").is_final)
            cancelled = [m for m in messages if m["tipo"] == "tarea_cancelada"]
            assert cancelled and cancelled[0]["datos"]["motivo"] == "tiempo_agotado"
            # El trabajador reiniciado acepta una tarea nueva.
            manager.submit(dataclasses.replace(make_job(tmp_path), task_id="t2"))
            await until(lambda: manager.status("t2").is_final)
            assert manager.status("t2").state == "completada"
        finally:
            manager.shutdown()

    run(scenario())


def test_worker_crash_marks_stage_failed_with_suggested_action(tmp_path):
    async def scenario() -> None:
        messages: list[dict[str, Any]] = []
        manager = TaskManager(messages.append)
        manager.start(asyncio.get_running_loop())
        try:
            manager.submit(make_job(tmp_path, long=True))
            await until(lambda: any(m["tipo"] == "progreso" for m in messages))
            manager._handle.process.kill()  # simula una caida del trabajador
            await until(lambda: manager.status("t1").is_final)
            failed = [m for m in messages if m["tipo"] == "etapa_fallida"]
            assert failed and failed[0]["datos"]["accion"] == "Vuelve a ejecutar la etapa."
            assert manager.status("t1").state == "fallida"
            manager.submit(dataclasses.replace(make_job(tmp_path), task_id="t2"))
            await until(lambda: manager.status("t2").is_final)
            assert manager.status("t2").state == "completada"
        finally:
            manager.shutdown()

    run(scenario())


def test_algorithm_errors_travel_as_data(tmp_path):
    async def scenario() -> None:
        messages: list[dict[str, Any]] = []
        manager = TaskManager(messages.append)
        manager.start(asyncio.get_running_loop())
        try:
            job = make_job(tmp_path)
            config = dict(job.config)
            config["suavizado"] = [{"fase": "final", "orden": 1, "algoritmo": "inexistente", "iteraciones": 1}]
            manager.submit(dataclasses.replace(job, config=config))
            await until(lambda: manager.status("t1").is_final)
            failed = next(m for m in messages if m["tipo"] == "etapa_fallida")
            assert failed["datos"]["codigo"] == "ERROR_ALGORITMO"
            assert failed["etapa"] == StageName.PRE_SMOOTHING.value or failed["etapa"] == StageName.FINAL_SMOOTHING.value
            assert manager.status("t1").state == "fallida"
        finally:
            manager.shutdown()

    run(scenario())
