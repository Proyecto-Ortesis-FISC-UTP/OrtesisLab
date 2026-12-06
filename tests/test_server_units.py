"""Pruebas unitarias del servidor: orquestador, repositorio de configuracion y archivos."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.errors import InvalidConfigError, PathNotFoundError, TargetExistsError
from core.model import STAGE_ORDER, OrthosisConfig, StageName
from server.config_store import ConfigStore
from server.files import FileAccess, TempFolder
from server.orchestrator import Orchestrator, StageRecord, StageStatus


def record(stage: StageName, key: str = "k") -> StageRecord:
    return StageRecord(stage, key, "h", Path("x.npz"), {}, [], {}, 0.1)


@pytest.fixture
def config() -> OrthosisConfig:
    return OrthosisConfig.default("p", "p.stl", "a" * 64)


# --------------------------------------------------------------- orquestador
def test_invalidating_stage_k_marks_k_and_following_as_stale_but_keeps_previous():
    orch = Orchestrator()
    for stage in STAGE_ORDER:
        orch.store(record(stage))
    orch.invalidate(StageName.THICKENING)
    statuses = [orch.status(s) for s in STAGE_ORDER]
    assert statuses[:2] == [StageStatus.COMPLETED] * 2
    assert statuses[2:] == [StageStatus.STALE] * 4
    assert orch.first_pending() == StageName.THICKENING


def test_stages_without_result_stay_pending_when_invalidated():
    orch = Orchestrator()
    orch.store(record(StageName.REPAIR))
    orch.invalidate(StageName.REPAIR)
    assert orch.status(StageName.REPAIR) == StageStatus.STALE
    assert orch.status(StageName.PRE_SMOOTHING) == StageStatus.PENDING


def test_failed_stage_leaves_following_pending_and_previous_untouched():
    orch = Orchestrator()
    for stage in STAGE_ORDER[:4]:
        orch.store(record(stage))
    orch.fail(StageName.THICKENING, {"codigo": "ERROR_ALGORITMO", "mensaje": "x"})
    assert orch.status(StageName.THICKENING) == StageStatus.FAILED
    assert orch.result(StageName.THICKENING) is None
    assert orch.status(StageName.FINAL_SMOOTHING) == StageStatus.PENDING
    assert orch.status(StageName.PRE_SMOOTHING) == StageStatus.COMPLETED


def test_cancelled_stage_is_marked_cancelled():
    orch = Orchestrator()
    orch.mark_running(StageName.REPAIR)
    orch.interrupted(StageName.REPAIR, {"codigo": "TAREA_CANCELADA", "mensaje": "x"}, cancelled=True)
    assert orch.status(StageName.REPAIR) == StageStatus.CANCELLED


def test_plan_skips_up_to_date_stages_and_revalidates_stale_with_same_key(config):
    orch = Orchestrator()
    keys = orch.expected_keys(config, "o" * 64)
    for stage in STAGE_ORDER:
        orch.store(record(stage, keys[stage]))
    assert orch.plan(StageName.VALIDATION, config, "o" * 64) == []

    orch.invalidate(StageName.THICKENING)  # obsoleta, pero la clave sigue coincidiendo
    assert orch.plan(StageName.VALIDATION, config, "o" * 64) == []
    assert all(orch.status(s) == StageStatus.COMPLETED for s in STAGE_ORDER)


def test_plan_reruns_from_first_stage_whose_key_changed(config):
    orch = Orchestrator()
    keys = orch.expected_keys(config, "o" * 64)
    for stage in STAGE_ORDER:
        orch.store(record(stage, keys[stage]))
    changed = config.with_stage_params(StageName.THICKENING, {"grosor_mm": 4.0})
    orch.invalidate(StageName.THICKENING)
    assert orch.plan(StageName.VALIDATION, changed, "o" * 64) == list(STAGE_ORDER[2:])


def test_plan_force_from_repeats_that_stage_and_following(config):
    orch = Orchestrator()
    keys = orch.expected_keys(config, "o" * 64)
    for stage in STAGE_ORDER:
        orch.store(record(stage, keys[stage]))
    plan = orch.plan(StageName.FINAL_SMOOTHING, config, "o" * 64, force_from=StageName.PRE_SMOOTHING)
    assert plan == [StageName.PRE_SMOOTHING, StageName.THICKENING, StageName.FINAL_SMOOTHING]


def test_plan_includes_previous_pending_stages(config):
    orch = Orchestrator()
    assert orch.plan(StageName.THICKENING, config, "o" * 64) == list(STAGE_ORDER[:3])


# ------------------------------------------------------ repositorio de config
def test_config_store_roundtrip_and_atomic_write(tmp_path, config):
    store = ConfigStore()
    path = tmp_path / "p.ortesis.json"
    store.write(config, path)
    assert store.read(path).to_dict() == config.to_dict()
    assert not list(tmp_path.glob("*.tmp"))  # el temporal se reemplazo


def test_config_store_failed_write_keeps_previous_file(tmp_path, config):
    store = ConfigStore()
    path = tmp_path / "p.ortesis.json"
    store.write(config, path)
    original = path.read_text(encoding="utf-8")
    bad = config.with_stage_params(StageName.THICKENING, {"grosor_mm": 99})
    with pytest.raises(InvalidConfigError):
        store.write(bad, path)
    assert path.read_text(encoding="utf-8") == original


def test_config_store_rejects_schema_violation(tmp_path, config):
    data = config.to_dict()
    data["engrosado"]["grosor_mm"] = 50
    path = tmp_path / "bad.ortesis.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(InvalidConfigError) as info:
        ConfigStore().read(path)
    assert info.value.stage == "engrosado"


def test_config_store_rejects_edge_radius_rule(tmp_path, config):
    data = config.to_dict()
    data["engrosado"]["radio_borde_mm"] = 2.0
    path = tmp_path / "bad.ortesis.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(InvalidConfigError):
        ConfigStore().read(path)


def test_config_store_rejects_unknown_version_and_bad_json(tmp_path, config):
    data = config.to_dict()
    data["version_esquema"] = 0
    path = tmp_path / "old.ortesis.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(InvalidConfigError, match="version"):
        ConfigStore().read(path)
    path.write_text("{no es json", encoding="utf-8")
    with pytest.raises(InvalidConfigError):
        ConfigStore().read(path)


def test_config_store_missing_file(tmp_path):
    with pytest.raises(PathNotFoundError):
        ConfigStore().read(tmp_path / "nada.ortesis.json")


# ------------------------------------------------------------------ archivos
def test_file_listing_shows_only_folders_stl_and_configs(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "a.stl").write_bytes(b"x")
    (tmp_path / "b.ortesis.json").write_text("{}")
    (tmp_path / "c.txt").write_text("no")
    (tmp_path / ".oculto").mkdir()
    listing = FileAccess().list(str(tmp_path))
    assert [(e.name, e.kind) for e in listing.entries] == [
        ("sub", "carpeta"), ("a.stl", "stl"), ("b.ortesis.json", "configuracion"),
    ]


def test_file_listing_missing_folder(tmp_path):
    with pytest.raises(PathNotFoundError):
        FileAccess().list(str(tmp_path / "no-existe"))


def test_export_never_overwrites_without_permission_or_the_origin(tmp_path):
    from core.errors import BlockingRuleError

    from tests.meshes import uv_sphere

    files = FileAccess()
    origin = tmp_path / "origen.stl"
    origin.write_bytes(b"original")
    target = tmp_path / "salida.stl"
    files.write_export(uv_sphere(), target, False, origin)
    with pytest.raises(TargetExistsError):
        files.write_export(uv_sphere(), target, False, origin)
    with pytest.raises(BlockingRuleError):
        files.write_export(uv_sphere(), origin, True, origin)
    assert origin.read_bytes() == b"original"


def test_temp_folder_is_removed_and_orphans_are_cleaned(tmp_path):
    root = tmp_path / "tmp"
    orphan = root / "ortesislab-99999999-deadbeef"
    orphan.mkdir(parents=True)
    temp = TempFolder(root)
    assert temp.path.is_dir()
    assert temp.remove_orphans() == 1
    assert not orphan.exists() and temp.path.exists()
    temp.close()
    assert not temp.path.exists()
