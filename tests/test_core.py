"""Pruebas del nucleo aislado (RNF-13): E/S, configuracion y pipeline."""

from __future__ import annotations

import numpy as np
import pytest

from core.errors import ParameterOutOfRangeError, StageCancelled, StlNotBinaryError
from core.io import StlReader, StlWriter, load_mesh_npz, save_mesh_npz
from core.model import STAGE_ORDER, OrthosisConfig, StageName
from core.stages import ExecutionContext, Pipeline, canonical_json, default_pipeline, derive_cache_key
from tests.meshes import uv_sphere


@pytest.fixture
def mesh():
    return uv_sphere()


@pytest.fixture
def config(mesh):
    return OrthosisConfig.default("p", "p.stl", mesh.fingerprint())


# ------------------------------------------------------------------- STL
def test_stl_roundtrip_conserves_geometry(mesh):
    again = StlReader.from_bytes(StlWriter.to_bytes(mesh))
    assert again.summary().vertices == mesh.summary().vertices
    assert again.summary().faces == mesh.summary().faces
    assert again.is_closed()
    # Leer el mismo archivo dos veces da la misma huella (determinista).
    data = StlWriter.to_bytes(mesh)
    assert StlReader.from_bytes(data).fingerprint() == StlReader.from_bytes(data).fingerprint()


def test_stl_ascii_is_rejected():
    ascii_stl = b"solid x\n facet normal 0 0 1\n  outer loop\n   vertex 0 0 0\n   vertex 1 0 0\n   vertex 0 1 0\n  endloop\n endfacet\nendsolid x\n"
    with pytest.raises(StlNotBinaryError) as info:
        StlReader.from_bytes(ascii_stl)
    assert info.value.code == "STL_NO_BINARIO"


def test_stl_truncated_is_rejected(mesh):
    with pytest.raises(StlNotBinaryError):
        StlReader.from_bytes(StlWriter.to_bytes(mesh)[:-10])


def test_inner_face_marks_fixed_vertices(mesh):
    assert not mesh.fixed_vertices().any()
    marked = mesh.with_inner_face(np.ones(len(mesh.faces), dtype=bool))
    assert marked.fixed_vertices().all()


def test_npz_roundtrip(tmp_path, mesh):
    marked = mesh.with_inner_face(np.arange(len(mesh.faces)) % 2 == 0)
    save_mesh_npz(marked, tmp_path / "m.npz")
    loaded = load_mesh_npz(tmp_path / "m.npz")
    assert loaded.fingerprint() == marked.fingerprint()
    assert np.array_equal(loaded.inner_face, marked.inner_face)


def test_mesh_is_immutable(mesh):
    with pytest.raises(ValueError):
        mesh.vertices[0, 0] = 1.0


# ------------------------------------------------------------ configuracion
def test_default_config_is_valid(config):
    assert config.problems() == []


def test_edge_radius_cannot_exceed_half_thickness(config):
    bad = config.with_stage_params(StageName.THICKENING, {"grosor_mm": 3.0, "radio_borde_mm": 2.0})
    with pytest.raises(ParameterOutOfRangeError) as info:
        bad.ensure_valid()
    assert info.value.stage == "engrosado"
    assert "mitad del grosor" in info.value.message


def test_taubin_mu_must_exceed_lambda(config):
    bad = config.with_stage_params(
        StageName.FINAL_SMOOTHING,
        {"pasadas": [{"orden": 1, "algoritmo": "taubin", "iteraciones": 5, "lambda": 0.6, "mu": -0.5}]},
    )
    problems = bad.problems()
    assert problems and problems[0].stage == StageName.FINAL_SMOOTHING


def test_out_of_range_value_is_reported_with_its_stage(config):
    bad = config.with_stage_params(StageName.THICKENING, {"grosor_mm": 9.0})
    problems = bad.problems()
    assert problems[0].stage == StageName.THICKENING


def test_merge_patch_deletes_with_null_and_keeps_other_keys(config):
    patched = config.with_stage_params(StageName.REPAIR, {"max_perimetro_hueco": 10})
    assert patched.stage_params(StageName.REPAIR)["max_perimetro_hueco"] == 10
    assert patched.stage_params(StageName.REPAIR)["tolerancia_fusion_mm"] == 0.001


def test_smoothing_phases_are_independent(config):
    patched = config.with_stage_params(
        StageName.PRE_SMOOTHING,
        {"pasadas": [{"orden": 1, "algoritmo": "hc", "iteraciones": 3, "alpha": 0.1, "beta": 0.5}]},
    )
    assert patched.problems() == []
    assert len(patched.stage_params(StageName.PRE_SMOOTHING)["pasadas"]) == 1
    assert patched.stage_params(StageName.FINAL_SMOOTHING) == config.stage_params(StageName.FINAL_SMOOTHING)


def test_smoothing_phase_options_validate_and_merge(config):
    patched = config.with_stage_params(
        StageName.PRE_SMOOTHING,
        {"tolerancia_cara_interna_mm": 0.3, "suavizar_contorno": True, "remallado_mm": 1.0},
    )
    assert patched.problems() == []
    pre = patched.stage_params(StageName.PRE_SMOOTHING)
    assert pre["tolerancia_cara_interna_mm"] == 0.3
    assert pre["suavizar_contorno"] is True
    assert pre["remallado_mm"] == 1.0
    cleared = patched.with_stage_params(StageName.PRE_SMOOTHING, {"remallado_mm": None})
    assert cleared.problems() == []
    assert cleared.stage_params(StageName.PRE_SMOOTHING)["remallado_mm"] is None
    bad = config.with_stage_params(StageName.PRE_SMOOTHING, {"tolerancia_cara_interna_mm": 5.0})
    assert any(p.stage == StageName.PRE_SMOOTHING for p in bad.problems())


# ----------------------------------------------------------------- pipeline
def test_pipeline_runs_six_stages_in_fixed_order(mesh, config):
    done: list[StageName] = []
    results = default_pipeline().run(
        StageName.REPAIR, mesh, config, ExecutionContext(), on_stage_done=lambda r: done.append(r.stage)
    )
    assert tuple(r.stage for r in results) == STAGE_ORDER
    assert tuple(done) == STAGE_ORDER  # el servidor guarda cada resultado en cuanto existe


def test_pipeline_does_not_mutate_input_and_returns_new_results(mesh, config):
    before = mesh.fingerprint()
    results = default_pipeline().run(StageName.REPAIR, mesh, config, ExecutionContext())
    assert mesh.fingerprint() == before
    assert len({id(r) for r in results}) == len(results)


def test_pipeline_can_start_and_end_midway(mesh, config):
    results = default_pipeline().run(
        StageName.THICKENING, mesh, config, ExecutionContext(), end=StageName.FINAL_SMOOTHING
    )
    assert [r.stage for r in results] == [StageName.THICKENING, StageName.FINAL_SMOOTHING]


def test_thickening_marks_inner_face_and_final_smoothing_protects_it(mesh, config):
    results = default_pipeline().run(StageName.REPAIR, mesh, config, ExecutionContext())
    by_stage = {r.stage: r for r in results}
    assert by_stage[StageName.REPAIR].mesh.inner_face is None
    thickened = by_stage[StageName.THICKENING].mesh
    assert thickened.inner_face is not None
    assert thickened.inner_face.any() and not thickened.inner_face.all()
    fixed = by_stage[StageName.FINAL_SMOOTHING].mesh.fixed_vertices()
    assert fixed.any() and not fixed.all()


def test_pipeline_requires_all_stages():
    with pytest.raises(ValueError):
        Pipeline({})


def test_cancellation_is_checked_between_stages(mesh, config):
    calls = {"n": 0}

    def cancelled() -> bool:
        calls["n"] += 1
        return calls["n"] > 3

    with pytest.raises(StageCancelled):
        default_pipeline().run(StageName.REPAIR, mesh, config, ExecutionContext(is_cancelled=cancelled))


def test_validation_without_real_checks_is_never_approved(mesh, config):
    last = default_pipeline().run(StageName.REPAIR, mesh, config, ExecutionContext())[-1]
    assert last.details["aprobada"] is False
    assert {c["codigo"] for c in last.details["comprobaciones"]} == {
        "cerrada", "manifold", "autointersecciones", "invasion", "grosor_minimo",
    }


# --------------------------------------------------------------- cache key
def test_cache_key_is_stable_and_depends_on_inputs(mesh, config):
    a = default_pipeline().run(StageName.REPAIR, mesh, config, ExecutionContext())
    b = default_pipeline().run(StageName.REPAIR, mesh, config, ExecutionContext())
    assert [r.cache_key for r in a] == [r.cache_key for r in b]

    changed = config.with_stage_params(StageName.THICKENING, {"grosor_mm": 4.0})
    c = default_pipeline().run(StageName.REPAIR, mesh, changed, ExecutionContext())
    keys = {r.stage: r.cache_key for r in a}
    new = {r.stage: r.cache_key for r in c}
    # Las etapas anteriores se conservan; la cambiada y las siguientes cambian.
    assert keys[StageName.REPAIR] == new[StageName.REPAIR]
    assert keys[StageName.PRE_SMOOTHING] == new[StageName.PRE_SMOOTHING]
    assert all(keys[s] != new[s] for s in STAGE_ORDER[2:])


def test_canonical_json_ignores_key_order_and_float_noise():
    assert canonical_json({"b": 1, "a": 0.1 + 0.2}) == canonical_json({"a": 0.3, "b": 1})
    assert derive_cache_key("x", {"a": 1}) != derive_cache_key("x", {"a": 2})
    assert derive_cache_key("x", {"a": 1}, "1") != derive_cache_key("x", {"a": 1}, "2")
