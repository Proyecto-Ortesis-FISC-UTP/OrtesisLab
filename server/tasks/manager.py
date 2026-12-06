"""Gestor de tareas: una tarea a la vez en un proceso trabajador (RF-33, R-07).

La cancelacion es cooperativa: se levanta una bandera que el trabajador revisa
entre iteraciones. Si no responde en `kill_timeout_s` (5 s, propuesta del SAD),
el servidor termina el proceso, lo reinicia y publica `tarea_cancelada` con
`motivo: tiempo_agotado`. Los resultados guardados viven en el servidor y no
se pierden.
"""

from __future__ import annotations

import asyncio
import multiprocessing
import queue
import threading
import uuid
from typing import Any, Callable

from core.errors import AlgorithmError, TaskInProgressError, TaskNotFoundError
from server.tasks import worker
from server.tasks.job import Job, Task

Message = dict[str, Any]
_TERMINAL = {"etapa_fallida": "fallida", "tarea_cancelada": "cancelada", "tarea_terminada": "completada"}


class _WorkerHandle:
    """Un proceso trabajador con sus colas, su bandera y su hilo lector."""

    def __init__(self, log_path: str | None) -> None:
        ctx = multiprocessing.get_context("spawn")  # Windows no tiene fork
        self.job_queue = ctx.Queue()
        self.event_queue = ctx.Queue()
        self.cancel_event = ctx.Event()
        self.process = ctx.Process(
            target=worker.main,
            args=(self.job_queue, self.event_queue, self.cancel_event, log_path),
            daemon=True,
        )
        self.stopped = threading.Event()
        self.reader: threading.Thread | None = None

    def terminate(self) -> None:
        self.stopped.set()
        if self.process.is_alive():
            self.process.terminate()
        self.process.join(timeout=3)
        for q in (self.job_queue, self.event_queue):
            q.close()
            q.cancel_join_thread()


class TaskManager:
    def __init__(
        self,
        listener: Callable[[Message], None],
        kill_timeout_s: float = 5.0,
        log_path: str | None = None,
    ) -> None:
        self._listener = listener  # se llama siempre en el hilo del bucle de eventos
        self._kill_timeout_s = kill_timeout_s
        self._log_path = log_path
        self._loop: asyncio.AbstractEventLoop | None = None
        self._handle: _WorkerHandle | None = None
        self._task: Task | None = None
        self._cancel_timer: asyncio.TimerHandle | None = None

    # ------------------------------------------------------------------ ciclo
    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._spawn()

    def shutdown(self) -> None:
        if self._cancel_timer:
            self._cancel_timer.cancel()
        if self._handle:
            try:
                self._handle.job_queue.put(None)
            except (OSError, ValueError):
                pass
            self._handle.terminate()
            self._handle = None

    def _spawn(self) -> None:
        handle = _WorkerHandle(self._log_path)
        handle.process.start()
        handle.reader = threading.Thread(
            target=self._read_events, args=(handle,), name="worker-events", daemon=True
        )
        handle.reader.start()
        self._handle = handle

    def _read_events(self, handle: _WorkerHandle) -> None:
        """Hilo lector: pasa cada mensaje al hilo del bucle de eventos."""
        assert self._loop is not None
        while not handle.stopped.is_set():
            try:
                msg = handle.event_queue.get(timeout=0.2)
            except queue.Empty:
                if not handle.process.is_alive() and not handle.stopped.is_set():
                    self._loop.call_soon_threadsafe(self._on_crash, handle)
                    return
                continue
            except (EOFError, OSError, ValueError):
                return
            try:
                self._loop.call_soon_threadsafe(self._dispatch, handle, msg)
            except RuntimeError:  # el bucle ya se cerro
                return

    # ------------------------------------------------------------------- API
    @property
    def current(self) -> Task | None:
        return self._task

    @property
    def busy(self) -> bool:
        return self._task is not None and not self._task.is_final

    def new_task_id(self) -> str:
        return uuid.uuid4().hex[:8]

    def submit(self, job: Job) -> Task:
        if self.busy:
            raise TaskInProgressError(
                "Ya hay una tarea en curso.",
                cause=f"tarea {self._task.id}" if self._task else None,
                action="Espera a que termine o cancelala.",
            )
        if self._handle is None or not self._handle.process.is_alive():
            self._respawn()
        assert self._handle is not None
        self._handle.cancel_event.clear()
        self._task = Task(id=job.task_id, stages=list(job.stages))
        self._handle.job_queue.put(job)
        return self._task

    def register_completed(self, task_id: str, stages: list[str]) -> Task:
        """Tarea sin trabajo (todo estaba vigente): nace completada."""
        if self.busy:
            raise TaskInProgressError("Ya hay una tarea en curso.", action="Espera o cancela.")
        self._task = Task(id=task_id, stages=stages, state="completada", progress=1.0)
        return self._task

    def status(self, task_id: str) -> Task:
        if self._task is None or self._task.id != task_id:
            raise TaskNotFoundError(
                "La tarea no existe.",
                cause=task_id,
                action="Solo se conserva la ultima tarea; consulta el estado de la ortesis.",
            )
        return self._task

    def cancel(self, task_id: str) -> None:
        task = self.status(task_id)
        if task.is_final or self._handle is None:
            return
        self._handle.cancel_event.set()
        if self._cancel_timer is None and self._loop is not None:
            self._cancel_timer = self._loop.call_later(
                self._kill_timeout_s, self._force_cancel, task.id
            )

    # --------------------------------------------------------------- mensajes
    def _dispatch(self, handle: _WorkerHandle, msg: Message) -> None:
        task = self._task
        if handle is not self._handle or task is None or task.is_final:
            return
        if msg.get("tarea_id") != task.id:
            return
        kind = msg["tipo"]
        stage = msg.get("etapa")
        count = max(len(task.stages), 1)
        index = task.stages.index(stage) if stage in task.stages else 0
        if kind == "etapa_iniciada":
            task.state = "ejecutando"
            task.current_stage = stage
            task.progress = index / count
        elif kind == "progreso":
            task.state = "ejecutando"
            task.current_stage = stage or task.current_stage
            task.progress = (index + float(msg["datos"].get("fraccion", 0.0))) / count
        elif kind == "etapa_completada":
            task.progress = (index + 1) / count
        elif kind in _TERMINAL:
            task.state = _TERMINAL[kind]
            task.current_stage = stage or task.current_stage
            if kind == "etapa_fallida":
                task.error = msg["datos"]
            if kind == "tarea_terminada":
                task.progress = 1.0
                task.extra = msg["datos"]
            self._clear_timer()
        self._listener(msg)

    def _clear_timer(self) -> None:
        if self._cancel_timer:
            self._cancel_timer.cancel()
            self._cancel_timer = None

    def _force_cancel(self, task_id: str) -> None:
        self._cancel_timer = None
        task = self._task
        if task is None or task.id != task_id or task.is_final:
            return
        self._respawn()
        task.state = "cancelada"
        self._listener(
            {
                "tipo": "tarea_cancelada",
                "tarea_id": task.id,
                "etapa": task.current_stage,
                "datos": {"etapa": task.current_stage, "motivo": "tiempo_agotado"},
            }
        )

    def _on_crash(self, handle: _WorkerHandle) -> None:
        if handle is not self._handle:
            return
        self._respawn()
        task = self._task
        if task is None or task.is_final:
            return
        stage = task.current_stage or (task.stages[0] if task.stages else None)
        error = AlgorithmError(
            "El proceso de calculo se detuvo.",
            stage=stage,
            action="Vuelve a ejecutar la etapa.",
        ).to_dict()
        task.state = "fallida"
        task.error = error
        self._clear_timer()
        self._listener(
            {"tipo": "etapa_fallida", "tarea_id": task.id, "etapa": stage, "datos": error}
        )

    def _respawn(self) -> None:
        if self._handle is not None:
            self._handle.terminate()
        self._spawn()
