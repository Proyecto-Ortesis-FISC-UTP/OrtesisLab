"""Pruebas del engrosado: holgura, desplazamiento exterior, pared, autointersecciones y borde."""

from __future__ import annotations

import numpy as np

from core.algorithms import thickening
from core.algorithms.proximity import SurfaceProjector
from core.algorithms.solid import ManifoldAdapter
from core.algorithms.thickening import EdgeRounder, Offsetter, SelfIntersectionFixer, ThicknessMeasurer
from core.model.mesh import Mesh
from core.stages import ExecutionContext, ThickeningStage
from tests.meshes import sleeve


def _dented_sleeve() -> Mesh:
    base = sleeve()
    v = base.vertices.copy()
    dent = np.exp(-(((v[:, 2] - 80.0) / 12.0) ** 2 + (np.arctan2(v[:, 1], v[:, 0]) / 0.35) ** 2))
    factor = 1.0 - 0.8 * dent
    v[:, 0] *= factor
    v[:, 1] *= factor
    return Mesh.create(v, base.faces)


def test_offsetter_builds_closed_manifold_with_clearance_and_outward_growth():
    base = sleeve()
    thickness, clearance = 3.0, 0.5
    normals = Offsetter.smoothed_normals(base.vertices, base.faces)

    solid = Offsetter().offset(base, thickness, clearance)
    assert solid.is_closed()
    assert ManifoldAdapter.is_manifold(solid.vertices, solid.faces)
    assert solid.inner_face is not None
    assert int(solid.inner_face.sum()) == len(base.faces)

    n = len(base.vertices)
    inner_shift = np.einsum("ij,ij->i", solid.vertices[:n] - base.vertices, normals)
    outer_shift = np.einsum("ij,ij->i", solid.vertices[n : 2 * n] - base.vertices, normals)
    assert np.allclose(inner_shift, clearance, atol=1e-6)
    assert np.allclose(outer_shift, clearance + thickness, atol=1e-6)
    # Ningun vertice de la cara interna entra hacia la piel.
    assert float(inner_shift.min()) >= 0.0


def test_edge_rounder_rounds_only_when_radius_positive():
    base = Offsetter().offset(sleeve(), 3.0, 0.0)
    unchanged = EdgeRounder().round(base, 0.0)
    assert unchanged.fingerprint() == base.fingerprint()

    rounded = EdgeRounder().round(base, 1.0)
    assert rounded.is_closed()
    assert ManifoldAdapter.is_manifold(rounded.vertices, rounded.faces)
    assert len(rounded.faces) > len(base.faces)
    assert len(rounded.vertices) > len(base.vertices)
    # La cara interna conserva exactamente sus vertices originales.
    n = Offsetter.inner_count(base)
    assert n is not None
    assert np.allclose(rounded.vertices[:n], base.vertices[:n])


def test_smoothed_offset_avoids_folds_of_raw_normals(monkeypatch):
    dented = _dented_sleeve()
    fixer = SelfIntersectionFixer()
    smoothed = fixer.count(Offsetter().offset(dented, 5.0, 0.0))
    monkeypatch.setattr(thickening, "NORMAL_SMOOTHING_ITERATIONS", 0)
    assert smoothed < fixer.count(Offsetter().offset(dented, 5.0, 0.0))


def test_volume_fallback_leaves_vertices_already_at_thickness_in_place():
    # Antes recolocaba cada vertice sobre la normal de su cara mas cercana: dientes de sierra.
    solid = Offsetter().offset(sleeve(), 3.0, 0.0)
    n = Offsetter.inner_count(solid)
    assert n is not None
    surface = SurfaceProjector(solid.vertices[:n], solid.faces[solid.inner_face][:, ::-1])
    after = SelfIntersectionFixer()._volume_fallback(solid, surface, 3.0)
    assert np.allclose(after.vertices, solid.vertices)


def test_self_intersection_fixer_opens_concave_folds_without_moving_inner_face(monkeypatch):
    monkeypatch.setattr(thickening, "NORMAL_SMOOTHING_ITERATIONS", 0)  # fuerza los pliegues
    dented = _dented_sleeve()
    raw = Offsetter().offset(dented, 5.0, 0.0)
    fixer = SelfIntersectionFixer()
    before = fixer.count(raw)
    assert before > 0

    fixed = fixer.fix(raw)
    assert fixer.count(fixed) < before
    n = Offsetter.inner_count(raw)
    assert n is not None
    assert np.allclose(fixed.vertices[:n], raw.vertices[:n])


def test_thickening_stage_reports_measured_thickness():
    stage = ThickeningStage()
    params = {"grosor_mm": 3.0, "holgura_mm": 0.2, "direccion": "exterior", "radio_borde_mm": 1.0}
    result = stage.run(sleeve(), params, ExecutionContext())
    assert result.mesh.is_closed()
    assert result.metrics.min_thickness_mm is not None
    assert 2.5 < result.metrics.min_thickness_mm < 3.5
    assert abs(result.details["grosor_medio_mm"] - 3.0) < 0.3
    stats = ThicknessMeasurer().measure(result.mesh)
    assert stats is not None and abs(stats.mean_mm - 3.0) < 0.3
