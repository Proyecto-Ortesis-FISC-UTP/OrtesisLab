"""Publicador de eventos: reenvia progreso y avisos al navegador (API, 5.2)."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Any

PROGRESS_INTERVAL_S = 0.2  # como maximo un `progreso` cada 200 ms por tarea (propuesta)


class EventPublisher:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._last_progress: dict[str, float] = {}

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        subscriber: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._subscribers.add(subscriber)
        return subscriber

    def unsubscribe(self, subscriber: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(subscriber)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)

    def publish(
        self, kind: str, task_id: str, stage: str | None, data: dict[str, Any]
    ) -> None:
        """Envia un mensaje con la envoltura comun a todos los suscriptores."""
        if kind == "progreso":
            now = time.monotonic()
            fraction = float(data.get("fraccion", 0.0))
            last = self._last_progress.get(task_id, 0.0)
            if fraction < 1.0 and now - last < PROGRESS_INTERVAL_S:
                return
            self._last_progress[task_id] = now
        elif kind in ("tarea_completada", "tarea_cancelada", "etapa_fallida"):
            self._last_progress.pop(task_id, None)
        message = {
            "tipo": kind,
            "tarea_id": task_id,
            "etapa": stage,
            "instante": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace(
                "+00:00", "Z"
            ),
            "datos": data,
        }
        for subscriber in self._subscribers:
            subscriber.put_nowait(message)
