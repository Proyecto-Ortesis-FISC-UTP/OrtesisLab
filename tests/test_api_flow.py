"""Recorrido extremo a extremo de la API con el trabajador real (CU-01 a CU-09)."""

from __future__ import annotations

import hashlib
import json
import time

from core.io import StlReader
from core.model import STAGE_ORDER
from tests.conftest import PORT, TOKEN, wait_task

API = "/api/v1"
WS_HOST = {"Host": f"127.0.0.1:{PORT}"}


def import_stl(client, stl_path):
    response = client.post(f"{API}/ortesis", json={"ruta_stl": str(stl_path)})
    assert response.status_code == 201, response.text
    return response.json()


def statuses(state: dict) -> dict[str, str]:
    return {e["etapa"]: e["estado"] for e in state["etapas"]}


def run_flow(client, **body):
    response = client.post(f"{API}/ortesis/actual/flujo", json=body)
    assert response.status_code == 202, response.text
    return response.json()


# ------------------------------------------------------------- CU-01 importar
def test_no_orthosis_open_is_404(client):
    response = client.get(f"{API}/ortesis/actual")
    assert response.status_code == 404 and response.json()["codigo"] == "SIN_ORTESIS"


def test_import_opens_orthosis_with_all_stages_pending(client, stl_path):
    state = import_stl(client, stl_path)
    assert state["origen"]["resumen"]["cerrada"] is True
    assert state["guardado"] == "sin_guardar"
    assert state["exportable"] is True and state["tarea"] is None
    assert [e["etapa"] for e in state["etapas"]] == [s.value for s in STAGE_ORDER]
    assert set(statuses(state).values()) == {"pendiente"}
    assert client.get(f"{API}/ortesis/actual").json() == state


def test_import_errors(client, tmp_path):
    missing = client.post(f"{API}/ortesis", json={"ruta_stl": str(tmp_path / "nada.stl")})
    assert missing.status_code == 404 and missing.json()["codigo"] == "ARCHIVO_NO_ENCONTRADO"
    ascii_stl = tmp_path / "ascii.stl"
    ascii_stl.write_text("solid x\nendsolid x\n")
    bad = client.post(f"{API}/ortesis", json={"ruta_stl": str(ascii_stl)})
    assert bad.status_code == 422 and bad.json()["codigo"] == "STL_NO_BINARIO"


def test_file_browser_lists_stl(client, stl_path):
    listing = client.get(f"{API}/archivos", params={"ruta": str(stl_path.parent)}).json()
    assert [(e["nombre"], e["tipo"]) for e in listing["entradas"]] == [("paciente.stl", "stl")]


def test_origin_mesh_is_served_as_binary_stl_and_original_is_untouched(client, stl_path):
    before = hashlib.sha256(stl_path.read_bytes()).hexdigest()
    import_stl(client, stl_path)
    response = client.get(f"{API}/ortesis/actual/malla")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("model/stl")
    assert response.headers["x-huella"]
    assert StlReader.from_bytes(response.content).is_closed()
    assert hashlib.sha256(stl_path.read_bytes()).hexdigest() == before


def test_concurrent_mesh_reads_never_answer_409(client, stl_path):
    from concurrent.futures import ThreadPoolExecutor

    import_stl(client, stl_path)
    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(lambda _: client.get(f"{API}/ortesis/actual/malla").status_code, range(24)))
    assert set(codes) == {200}


# ---------------------------------------------------------------- parametros
def test_patch_parameters_returns_full_state_and_validates(client, stl_path):
    import_stl(client, stl_path)
    ok = client.patch(
        f"{API}/ortesis/actual/etapas/engrosado/parametros",
        content=json.dumps({"grosor_mm": 4.0}),
        headers={"Content-Type": "application/merge-patch+json"},
    )
    assert ok.status_code == 200
    assert ok.json()["guardado"] == "sin_guardar" and len(ok.json()["etapas"]) == 6
    assert client.get(f"{API}/ortesis/actual/configuracion").json()["engrosado"]["grosor_mm"] == 4.0

    bad = client.patch(
        f"{API}/ortesis/actual/etapas/engrosado/parametros",
        content=json.dumps({"radio_borde_mm": 3.0}),
        headers={"Content-Type": "application/merge-patch+json"},
    )
    assert bad.status_code == 422
    body = bad.json()
    assert body["codigo"] == "PARAMETRO_FUERA_DE_RANGO" and body["etapa"] == "engrosado"
    assert set(body) == {"codigo", "mensaje", "etapa", "causa", "accion"}
    # No cambia nada.
    assert client.get(f"{API}/ortesis/actual/configuracion").json()["engrosado"]["radio_borde_mm"] == 1.0


def test_unknown_stage_is_422(client, stl_path):
    import_stl(client, stl_path)
    response = client.post(f"{API}/ortesis/actual/etapas/magia/ejecutar")
    assert response.status_code == 422


def test_replace_configuration_marks_affected_stages(client, stl_path):
    import_stl(client, stl_path)
    wait_task(client, run_flow(client)["id"])
    config = client.get(f"{API}/ortesis/actual/configuracion").json()
    config["engrosado"]["grosor_mm"] = 5.0
    state = client.put(f"{API}/ortesis/actual/configuracion", json=config).json()
    assert list(statuses(state).values()) == ["completada", "completada"] + ["obsoleta"] * 4


# ---------------------------------------------------------- flujo y etapas
def test_full_flow_completes_all_stages_and_exports_at_any_stage(client, stl_path, tmp_path):
    import_stl(client, stl_path)
    # Se puede exportar el origen inmediatamente tras importar.
    origin_out = tmp_path / "origen.stl"
    exported_origin = client.post(
        f"{API}/ortesis/actual/exportar", json={"ruta_destino": str(origin_out), "etapa": "origen"}
    )
    assert exported_origin.status_code == 200 and origin_out.exists()

    task = run_flow(client)
    assert task["estado"] in ("en_cola", "ejecutando") and task["etapas"] == [s.value for s in STAGE_ORDER]
    final = wait_task(client, task["id"])
    assert final["estado"] == "completada" and final["progreso"] == 1.0

    state = client.get(f"{API}/ortesis/actual").json()
    assert set(statuses(state).values()) == {"completada"}
    assert state["exportable"] is True

    report = client.get(f"{API}/ortesis/actual/etapas/validacion/reporte").json()
    assert [c["codigo"] for c in report["comprobaciones"]] == [
        "cerrada", "manifold", "autointersecciones", "invasion", "grosor_minimo",
    ]
    assert not any(c["aprobada"] for c in report["comprobaciones"])
    repair = client.get(f"{API}/ortesis/actual/etapas/reparacion/reporte").json()
    assert len(repair["antes"]) == 12 and repair["comprobaciones"] is None

    # Exportar sin indicar etapa toma la ultima etapa disponible; con etapa toma esa etapa.
    out = tmp_path / "out.stl"
    exported = client.post(f"{API}/ortesis/actual/exportar", json={"ruta_destino": str(out)})
    assert exported.status_code == 200 and out.exists() and exported.json()["bytes"] > 0

    thick_out = tmp_path / "engrosado.stl"
    exported_thick = client.post(
        f"{API}/ortesis/actual/exportar", json={"ruta_destino": str(thick_out), "etapa": "engrosado"}
    )
    assert exported_thick.status_code == 200 and thick_out.exists()

    for stage in STAGE_ORDER:
        mesh = client.get(f"{API}/ortesis/actual/malla", params={"etapa": stage.value})
        assert mesh.status_code == 200 and mesh.headers["x-huella"]


def test_flow_with_export_writes_final_mesh(client, stl_path, tmp_path):
    import_stl(client, stl_path)
    target = tmp_path / "pieza.stl"
    task = run_flow(client, exportar={"ruta_destino": str(target), "sobrescribir": False})
    final = wait_task(client, task["id"])
    assert final["estado"] == "completada"
    assert target.exists() and target.stat().st_size > 0
    state = client.get(f"{API}/ortesis/actual").json()
    assert statuses(state)["validacion"] == "completada"


def test_flow_export_preflight_rejects_existing_target_and_origin(client, stl_path, tmp_path):
    import_stl(client, stl_path)
    existing = tmp_path / "ya-existe.stl"
    existing.write_bytes(b"x")
    exists = client.post(f"{API}/ortesis/actual/flujo", json={"exportar": {"ruta_destino": str(existing)}})
    assert exists.status_code == 409 and exists.json()["codigo"] == "ARCHIVO_EXISTE"
    origin = client.post(f"{API}/ortesis/actual/flujo", json={"exportar": {"ruta_destino": str(stl_path), "sobrescribir": True}})
    assert origin.status_code == 422 and origin.json()["codigo"] == "REGLA_BLOQUEANTE"
    assert client.get(f"{API}/ortesis/actual").json()["tarea"] is None


def test_running_a_stage_includes_pending_predecessors(client, stl_path):
    import_stl(client, stl_path)
    response = client.post(f"{API}/ortesis/actual/etapas/engrosado/ejecutar")
    assert response.status_code == 202
    assert response.headers["location"].startswith(f"{API}/tareas/")
    task = response.json()
    assert task["etapas"] == ["reparacion", "suavizado_previo", "engrosado"]
    wait_task(client, task["id"])
    state = client.get(f"{API}/ortesis/actual").json()
    assert list(statuses(state).values()) == ["completada"] * 3 + ["pendiente"] * 3


def test_second_task_while_running_is_409_and_changes_are_blocked(client, stl_path):
    import_stl(client, stl_path)
    config = client.get(f"{API}/ortesis/actual/configuracion").json()
    config["suavizado"] = [
        {"fase": "final", "orden": i + 1, "algoritmo": "laplacian", "iteraciones": 200, "lambda": 0.5, "pesos": "uniforme"}
        for i in range(3000)
    ]
    # 3000 pasadas de 200 iteraciones: la etapa dura varios segundos y se puede cancelar.
    assert client.put(f"{API}/ortesis/actual/configuracion", json=config).status_code == 200
    task = run_flow(client)
    deadline = time.monotonic() + 30
    while statuses(client.get(f"{API}/ortesis/actual").json())["suavizado_final"] != "ejecutando":
        assert time.monotonic() < deadline, "la etapa larga no arranco"
        time.sleep(0.02)
    again = client.post(f"{API}/ortesis/actual/flujo", json={})
    assert again.status_code == 409 and again.json()["codigo"] == "TAREA_EN_CURSO"
    patch = client.patch(
        f"{API}/ortesis/actual/etapas/reparacion/parametros",
        content=json.dumps({"max_perimetro_hueco": 5}),
        headers={"Content-Type": "application/merge-patch+json"},
    )
    assert patch.status_code == 409
    assert client.delete(f"{API}/tareas/{task['id']}").status_code == 202
    final = wait_task(client, task["id"])
    assert final["estado"] == "cancelada"
    state = client.get(f"{API}/ortesis/actual").json()
    # La etapa interrumpida queda cancelada y las anteriores conservan su resultado.
    assert statuses(state)["reparacion"] == "completada"
    assert statuses(state)["suavizado_final"] == "cancelada"
    assert statuses(state)["patrones"] == "pendiente"


def test_unknown_task_is_404(client, stl_path):
    import_stl(client, stl_path)
    response = client.get(f"{API}/tareas/inexistente")
    assert response.status_code == 404 and response.json()["codigo"] == "TAREA_NO_ENCONTRADA"


def test_pending_stage_has_no_mesh_or_report(client, stl_path):
    import_stl(client, stl_path)
    mesh = client.get(f"{API}/ortesis/actual/malla", params={"etapa": "engrosado"})
    assert mesh.status_code == 404 and mesh.json()["codigo"] == "RESULTADO_NO_DISPONIBLE"
    assert client.get(f"{API}/ortesis/actual/etapas/engrosado/reporte").status_code == 404


def test_stale_mesh_is_served_with_warning_header(client, stl_path):
    import_stl(client, stl_path)
    wait_task(client, run_flow(client)["id"])
    client.patch(
        f"{API}/ortesis/actual/etapas/engrosado/parametros",
        content=json.dumps({"grosor_mm": 4.5}),
        headers={"Content-Type": "application/merge-patch+json"},
    )
    stale = client.get(f"{API}/ortesis/actual/malla", params={"etapa": "engrosado"})
    assert stale.status_code == 200 and stale.headers["x-obsoleta"] == "true"
    fresh = client.get(f"{API}/ortesis/actual/malla", params={"etapa": "reparacion"})
    assert "x-obsoleta" not in fresh.headers


def test_rerunning_after_parameter_change_only_recomputes_from_that_stage(client, stl_path):
    import_stl(client, stl_path)
    wait_task(client, run_flow(client)["id"])
    client.patch(
        f"{API}/ortesis/actual/etapas/engrosado/parametros",
        content=json.dumps({"grosor_mm": 4.5}),
        headers={"Content-Type": "application/merge-patch+json"},
    )
    task = run_flow(client)
    assert task["etapas"] == [s.value for s in STAGE_ORDER[2:]]
    wait_task(client, task["id"])
    # Todo vigente: pedir el flujo otra vez no ejecuta nada (cache por etapa, RF-32).
    again = run_flow(client)
    assert again["etapas"] == [] and again["estado"] == "completada"


# ---------------------------------------------------------------- diagnostico
def test_diagnosis_counts_twelve_defects(client, stl_path):
    import_stl(client, stl_path)
    result = client.post(f"{API}/ortesis/actual/diagnostico").json()
    assert [f["codigo"] for f in result["fallos"]] == [f"F-{i:02d}" for i in range(1, 13)]


# ----------------------------------------------------------- guardar y abrir
def test_save_and_reopen_configuration(client, stl_path, tmp_path):
    import_stl(client, stl_path)
    target = tmp_path / "paciente.ortesis.json"

    no_path = client.post(f"{API}/configuraciones/guardar", json={})
    assert no_path.status_code == 422 and no_path.json()["codigo"] == "PARAMETRO_FUERA_DE_RANGO"

    saved = client.post(f"{API}/configuraciones/guardar", json={"ruta": str(target)})
    assert saved.status_code == 200 and saved.json()["ruta"] == str(target)
    assert client.get(f"{API}/ortesis/actual").json()["guardado"] == "guardada"

    client.patch(
        f"{API}/ortesis/actual/etapas/engrosado/parametros",
        content=json.dumps({"grosor_mm": 4.0}),
        headers={"Content-Type": "application/merge-patch+json"},
    )
    assert client.get(f"{API}/ortesis/actual").json()["guardado"] == "modificada"
    assert client.post(f"{API}/configuraciones/guardar", json={}).status_code == 200  # misma ruta
    other = tmp_path / "otra.ortesis.json"
    other.write_text("{}", encoding="utf-8")
    clash = client.post(f"{API}/configuraciones/guardar", json={"ruta": str(other)})
    assert clash.status_code == 409 and clash.json()["codigo"] == "ARCHIVO_EXISTE"
    assert other.read_text(encoding="utf-8") == "{}"  # no se toco
    forced = client.post(f"{API}/configuraciones/guardar", json={"ruta": str(other), "sobrescribir": True})
    assert forced.status_code == 200
    # Guardar bajo otro nombre cambia la ruta usada; se vuelve al archivo original para reabrirlo.
    assert client.post(f"{API}/configuraciones/guardar", json={"ruta": str(target), "sobrescribir": True}).status_code == 200

    client.delete(f"{API}/ortesis/actual")
    assert client.get(f"{API}/ortesis/actual").status_code == 404

    opened = client.post(f"{API}/configuraciones/abrir", json={"ruta": str(target)})
    assert opened.status_code == 200
    state = opened.json()
    assert state["guardado"] == "guardada" and state["ruta_configuracion"] == str(target)
    assert set(statuses(state).values()) == {"pendiente"}
    assert client.get(f"{API}/ortesis/actual/configuracion").json()["engrosado"]["grosor_mm"] == 4.0


def test_open_configuration_with_changed_stl_needs_confirmation(client, stl_path, tmp_path):
    from tests.meshes import write_sphere_stl

    import_stl(client, stl_path)
    target = tmp_path / "p.ortesis.json"
    client.post(f"{API}/configuraciones/guardar", json={"ruta": str(target)})
    write_sphere_stl(stl_path, radius=55.0)  # el escaneo cambio

    mismatch = client.post(f"{API}/configuraciones/abrir", json={"ruta": str(target)})
    assert mismatch.status_code == 409 and mismatch.json()["codigo"] == "HUELLA_DISTINTA"
    accepted = client.post(f"{API}/configuraciones/abrir", json={"ruta": str(target), "aceptar_huella_distinta": True})
    assert accepted.status_code == 200 and accepted.json()["guardado"] == "modificada"


def test_open_invalid_configuration_is_422(client, stl_path, tmp_path):
    import_stl(client, stl_path)
    bad = tmp_path / "bad.ortesis.json"
    bad.write_text(json.dumps({"version_esquema": 1}), encoding="utf-8")
    response = client.post(f"{API}/configuraciones/abrir", json={"ruta": str(bad)})
    assert response.status_code == 422 and response.json()["codigo"] == "CONFIGURACION_INVALIDA"


# ------------------------------------------------------------------ lineas
def test_line_projection_and_pattern_preview(client, stl_path):
    import_stl(client, stl_path)
    points = [[40.0, 0.0, 0.0], [0.0, 40.0, 0.0], [-40.0, 0.0, 0.0]]
    open_line = client.post(f"{API}/ortesis/actual/lineas/proyectar", json={"puntos": points}).json()
    assert open_line["valida"] is False and open_line["motivo"]
    closed = client.post(f"{API}/ortesis/actual/lineas/proyectar", json={"puntos": points, "cerrada": True}).json()
    assert closed["valida"] is True and closed["longitud_mm"] > 0

    early = client.post(f"{API}/ortesis/actual/patrones/vista-previa")
    assert early.status_code == 422 and early.json()["codigo"] == "REGLA_BLOQUEANTE"
    wait_task(client, run_flow(client)["id"])
    task = client.post(f"{API}/ortesis/actual/patrones/vista-previa")
    assert task.status_code == 202
    wait_task(client, task.json()["id"])
    preview = client.get(f"{API}/ortesis/actual/malla", params={"etapa": "vista_previa_patrones"})
    assert preview.status_code == 200


def test_band_curves_and_overlap_rejection_via_api(client, stl_path):
    import_stl(client, stl_path)
    curves = client.post(
        f"{API}/ortesis/actual/patrones/tramo/curvas",
        json={"inicio": [40.0, 0.0, -15.0], "fin": [40.0, 0.0, 15.0]},
    )
    assert curves.status_code == 200
    body = curves.json()
    assert len(body["curva_inicio"]) >= 4 and len(body["curva_fin"]) >= 4
    assert body["cota_fin"] > body["cota_inicio"]

    overlapping = [
        {
            "id": "tramo-1",
            "inicio": [40.0, 0.0, -20.0],
            "fin": [40.0, 0.0, 10.0],
            "tipo": "hexagonal",
            "tamano_celda_mm": 8.0,
            "ancho_nervio_mm": 2.5,
            "margen_borde_mm": 4.0,
            "rotacion_grados": 0.0,
        },
        {
            "id": "tramo-2",
            "inicio": [40.0, 0.0, 0.0],
            "fin": [40.0, 0.0, 25.0],
            "tipo": "cuadrado",
            "tamano_celda_mm": 8.0,
            "ancho_nervio_mm": 2.5,
            "margen_borde_mm": 4.0,
            "rotacion_grados": 0.0,
        },
    ]
    rejected = client.patch(
        f"{API}/ortesis/actual/etapas/patrones/parametros",
        json={"tramos": overlapping},
    )
    assert rejected.status_code == 422 and rejected.json()["codigo"] == "REGLA_BLOQUEANTE"


def test_rescale_resets_stages_and_changes_dimensions(client, stl_path):
    state = import_stl(client, stl_path)
    wait_task(client, run_flow(client)["id"])
    scaled = client.post(f"{API}/ortesis/actual/reescalar", json={"factor": 2.0}).json()
    assert set(statuses(scaled).values()) == {"pendiente"}
    before = state["origen"]["resumen"]["dimensiones_mm"][0]
    assert abs(scaled["origen"]["resumen"]["dimensiones_mm"][0] - 2 * before) < 1e-3
    assert client.post(f"{API}/ortesis/actual/reescalar", json={"factor": 0}).status_code == 422


# ----------------------------------------------------------------- eventos
def test_events_are_published_over_websocket(client, stl_path):
    import_stl(client, stl_path)
    with client.websocket_connect(f"{API}/eventos", headers=WS_HOST) as ws:
        ws.send_json({"tipo": "autenticar", "token": TOKEN})
        task = run_flow(client)
        seen: list[dict] = []
        while True:
            message = ws.receive_json()
            seen.append(message)
            if message["tipo"] == "tarea_completada":
                break
    kinds = [m["tipo"] for m in seen]
    assert kinds.count("etapa_completada") == 6
    assert all(m["tarea_id"] == task["id"] and m["instante"].endswith("Z") for m in seen)
    first = next(m for m in seen if m["tipo"] == "etapa_completada")
    assert set(first["datos"]) == {"duracion_s", "huella", "metricas"}
    assert seen[-1]["datos"] == {"etapas": [s.value for s in STAGE_ORDER], "ruta_exportada": None}


def test_close_clears_session(client, stl_path):
    import_stl(client, stl_path)
    assert client.delete(f"{API}/ortesis/actual").status_code == 204
    assert client.get(f"{API}/ortesis/actual").status_code == 404
    assert client.get(f"{API}/ortesis/actual/malla").status_code == 404
