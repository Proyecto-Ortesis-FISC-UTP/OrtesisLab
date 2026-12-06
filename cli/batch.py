"""Procesa varios pares STL + `.ortesis.json` con `Pipeline`, sin servidor (RF-34).

Entrada: un JSON con la lista de piezas

    [{"stl": "C:/escaneos/p1.stl", "config": "C:/cfg/p1.ortesis.json", "salida": "C:/out/p1.stl"}]

`salida` es opcional (por defecto, `<carpeta de salida>/<nombre del STL>`).
Escribe `resumen.json` en la carpeta de salida con una entrada por pieza.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

from core.errors import InvalidConfigError, OrthosisError
from core.io import StlReader, StlWriter
from core.model import OrthosisConfig, StageName
from core.stages import ExecutionContext, default_pipeline


def _load_config(path: Path) -> OrthosisConfig:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InvalidConfigError(
            "No se puede leer la configuracion.", cause=f"{path}: {exc}", action="Revisa el archivo."
        ) from exc
    config = OrthosisConfig.from_dict(raw)
    problems = config.problems()
    if problems:
        first = problems[0]
        raise InvalidConfigError(first.message, cause=first.cause, action=first.action)
    return config


def process_piece(entry: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    """Corre el flujo completo de una pieza y devuelve su entrada del resumen."""
    summary: dict[str, Any] = {
        "stl": entry["stl"],
        "config": entry["config"],
        "estado": "error",
        "salida": None,
        "etapas": [],
        "error": None,
    }
    try:
        config = _load_config(Path(entry["config"]))
        mesh = StlReader.read(entry["stl"])
        summary["huella_coincide"] = mesh.fingerprint() == config.origin_fingerprint
        results = default_pipeline().run(StageName.REPAIR, mesh, config, ExecutionContext(scan=mesh))
        summary["etapas"] = [
            {
                "etapa": r.stage.value,
                "duracion_s": round(r.duration_s, 6),
                "huella": r.mesh.fingerprint(),
                "advertencias": [{"codigo": w.code, "mensaje": w.message} for w in r.warnings],
            }
            for r in results
        ]
        validation = results[-1]
        if validation.details.get("aprobada"):
            target = Path(entry.get("salida") or out_dir / Path(entry["stl"]).name)
            StlWriter.write(validation.mesh, target)
            summary["estado"] = "exportada"
            summary["salida"] = str(target)
        else:
            summary["estado"] = "rechazada"
            summary["comprobaciones"] = validation.details.get("comprobaciones")
    except OrthosisError as exc:
        summary["error"] = exc.to_dict()
    except (KeyError, TypeError) as exc:
        summary["error"] = {"codigo": "CONFIGURACION_INVALIDA", "mensaje": f"Entrada incompleta: {exc}"}
    return summary


def run_batch(batch_file: Path, out_dir: Path) -> list[dict[str, Any]]:
    entries = json.loads(batch_file.read_text(encoding="utf-8"))
    out_dir.mkdir(parents=True, exist_ok=True)
    summaries = [process_piece(entry, out_dir) for entry in entries]
    (out_dir / "resumen.json").write_text(
        json.dumps(summaries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return summaries


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ortesislab-batch", description=__doc__.splitlines()[0])
    parser.add_argument("lote", type=Path, help="JSON con la lista de piezas")
    parser.add_argument("--out-dir", type=Path, default=Path("salida"), help="carpeta de salida")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    from core.algorithms.gpu import report_gpu_capability

    report_gpu_capability()
    summaries = run_batch(args.lote, args.out_dir)
    for item in summaries:
        print(f"{item['estado']:<10} {item['stl']}")
    return 0 if all(s["estado"] == "exportada" for s in summaries) else 1


if __name__ == "__main__":
    sys.exit(main())
