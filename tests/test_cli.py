"""CLI por lotes (RF-34): usa el nucleo directamente, sin servidor."""

from __future__ import annotations

import json
import subprocess
import sys

from cli.batch import main, process_piece
from core.model import OrthosisConfig
from tests.meshes import write_sphere_stl


def make_pair(tmp_path, name="p1"):
    stl = tmp_path / f"{name}.stl"
    mesh = write_sphere_stl(stl)
    from core.io import StlReader

    fingerprint = StlReader.read(stl).fingerprint()
    config = tmp_path / f"{name}.ortesis.json"
    config.write_text(json.dumps(OrthosisConfig.default(name, str(stl), fingerprint).to_dict()), encoding="utf-8")
    del mesh
    return stl, config


def test_batch_processes_each_piece_and_writes_summary(tmp_path):
    stl1, cfg1 = make_pair(tmp_path, "uno")
    stl2, cfg2 = make_pair(tmp_path, "dos")
    batch = tmp_path / "lote.json"
    batch.write_text(
        json.dumps(
            [
                {"stl": str(stl1), "config": str(cfg1)},
                {"stl": str(stl2), "config": str(cfg2)},
                {"stl": str(tmp_path / "nada.stl"), "config": str(cfg1)},
            ]
        ),
        encoding="utf-8",
    )
    out = tmp_path / "salida"
    code = main([str(batch), "--out-dir", str(out)])
    summary = json.loads((out / "resumen.json").read_text(encoding="utf-8"))
    assert [s["estado"] for s in summary] == ["rechazada", "rechazada", "error"]
    assert summary[2]["error"]["codigo"] == "ARCHIVO_NO_ENCONTRADO"
    assert len(summary[0]["etapas"]) == 6 and summary[0]["huella_coincide"] is True
    assert code == 1  # ninguna pieza se exporto: validacion sin aprobar
    assert not list(out.glob("*.stl"))


def test_invalid_configuration_is_reported_per_piece(tmp_path):
    stl, cfg = make_pair(tmp_path)
    data = json.loads(cfg.read_text(encoding="utf-8"))
    data["engrosado"]["radio_borde_mm"] = 2.5
    cfg.write_text(json.dumps(data), encoding="utf-8")
    result = process_piece({"stl": str(stl), "config": str(cfg)}, tmp_path)
    assert result["estado"] == "error" and result["error"]["codigo"] == "CONFIGURACION_INVALIDA"


def test_cli_does_not_load_the_server():
    code = "import sys, cli.batch; sys.exit(1 if any(m == 'server' or m.startswith('server.') for m in sys.modules) else 0)"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


def test_core_does_not_load_server_cli_or_geometry_libraries():
    code = (
        "import sys, core.stages, core.io, core.model, core.metrics;"
        "banned = ('server', 'cli', 'trimesh', 'pymeshlab', 'manifold3d');"
        "sys.exit(1 if any(m.split('.')[0] in banned for m in sys.modules) else 0)"
    )
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0
