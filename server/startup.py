"""Arranque (vista fisica del SAD): puerto libre, token, servidor y navegador.

Escucha solo en 127.0.0.1. El token viaja en el fragmento de la URL
(`#token=...`), que el navegador nunca envia al servidor.
"""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import multiprocessing
import secrets
import socket
import threading
import webbrowser
from pathlib import Path

import uvicorn

from server.app import create_app
from server.settings import DEFAULT_WEB_DIST, Settings

HOST = "127.0.0.1"


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((HOST, 0))
        return int(sock.getsockname()[1])


def default_log_path() -> Path:
    folder = Path.home() / ".ortesislab"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "ortesislab.log"


def _configure_logging(path: Path) -> None:
    handler = logging.handlers.RotatingFileHandler(
        path, maxBytes=2_000_000, backupCount=2, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="ortesislab", description="OrtesisLab (servidor local)")
    parser.add_argument("--port", type=int, default=0, help="puerto; 0 = elegir uno libre")
    parser.add_argument("--no-browser", action="store_true", help="no abrir el navegador")
    parser.add_argument("--web-dist", type=Path, default=DEFAULT_WEB_DIST)
    args = parser.parse_args(argv)

    port = args.port or find_free_port()
    token = secrets.token_urlsafe(32)
    log_path = default_log_path()
    _configure_logging(log_path)
    settings = Settings(port=port, token=token, web_dist=args.web_dist, log_path=log_path)
    url = f"http://{HOST}:{port}/#token={token}"

    server = uvicorn.Server(uvicorn.Config(create_app(settings), host=HOST, port=port, log_level="info"))

    def open_when_ready() -> None:
        while not server.started and not server.should_exit:
            threading.Event().wait(0.1)
        if server.started:
            print(f"OrtesisLab listo en {url}", flush=True)
            if not args.no_browser:
                webbrowser.open(url)

    threading.Thread(target=open_when_ready, daemon=True).start()
    server.run()


if __name__ == "__main__":
    multiprocessing.freeze_support()  # necesario para PyInstaller en Windows
    main()
