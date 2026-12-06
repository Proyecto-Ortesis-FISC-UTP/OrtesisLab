"""Recorte del contorno (RF-35) y relleno de zonas (RF-36)."""

from __future__ import annotations

import numpy as np
import pytest

from core.algorithms.contour import ContourParams, ContourTrimmer
from core.algorithms.fairing import FillZone, ZoneFiller
from core.algorithms.mesh_ops import boundary_loops, face_component_count, outer_loop
from core.errors import ImpossibleFillError, ParameterOutOfRangeError
from core.model import OrthosisConfig, StageName
from core.model.mesh import Mesh
from core.stages import ExecutionContext
from core.stages.concrete import RepairStage
from tests.meshes import sleeve, uv_sphere


def edge_counts(mesh: Mesh) -> np.ndarray:
    edges = np.concatenate((mesh.faces[:, [0, 1]], mesh.faces[:, [1, 2]], mesh.faces[:, [2, 0]]))
    edges.sort(axis=1)
    _, counts = np.unique(edges, axis=0, return_counts=True)
    return counts


def _area(mesh: Mesh) -> float:
    a = mesh.vertices[mesh.faces[:, 0]]
    return float(0.5 * np.linalg.norm(np.cross(mesh.vertices[mesh.faces[:, 1]] - a, mesh.vertices[mesh.faces[:, 2]] - a), axis=1).sum())


def outward_fraction(mesh: Mesh) -> float:
    centers = mesh.vertices[mesh.faces].mean(axis=1)
    a = mesh.vertices[mesh.faces[:, 0]]
    normals = np.cross(mesh.vertices[mesh.faces[:, 1]] - a, mesh.vertices[mesh.faces[:, 2]] - a)
    return float(np.mean(np.einsum("ij,ij->i", normals, centers) > 0))


def max_turn_deg(points: np.ndarray, span_mm: float = 4.0) -> float:
    closed = np.vstack((points, points[:1]))
    segment = np.linalg.norm(np.diff(closed, axis=0), axis=1)
    distance = np.concatenate(([0.0], np.cumsum(segment)))
    total = float(distance[-1])

    def at(position: float) -> np.ndarray:
        sample = position % total
        return np.array([np.interp(sample, distance[:-1], closed[:-1, axis]) for axis in range(3)])

    turns = []
    half = span_mm / 2
    for position in np.arange(0.0, total, 1.0):
        incoming = at(position) - at(position - half)
        outgoing = at(position + half) - at(position)
        denom = np.linalg.norm(incoming) * np.linalg.norm(outgoing)
        if denom < 1e-9:
            continue
        cos = np.clip(float(np.dot(incoming, outgoing) / denom), -1.0, 1.0)
        turns.append(np.degrees(np.arccos(cos)))
    return max(turns) if turns else 0.0


def notched_sleeve() -> Mesh:
    mesh = sleeve()
    loop = outer_loop(mesh.vertices, mesh.faces)
    assert loop is not None
    vertices = mesh.vertices.copy()
    center = vertices.mean(axis=0)
    start = len(loop) // 5
    for offset in range(-3, 4):
        index = int(loop[(start + offset) % len(loop)])
        direction = center - vertices[index]
        direction[2] = 0.0
        direction /= np.linalg.norm(direction)
        vertices[index] = vertices[index] + direction * (7.0 * np.exp(-0.5 * (offset / 1.2) ** 2))
    return Mesh.create(vertices, mesh.faces)


def repair_params(**patch) -> dict:
    params = OrthosisConfig.default("p", "p.stl", "a" * 64).stage_params(StageName.REPAIR)
    params.update(patch)
    return params


def test_defaults_validate_and_old_files_without_the_new_keys_still_open():
    config = OrthosisConfig.default("p", "p.stl", "a" * 64)
    assert config.problems() == []
    assert config.stage_params(StageName.REPAIR)["recorte_contorno"]["activo"] is True
    data = config.to_dict()
    del data["reparacion"]["recorte_contorno"]
    del data["reparacion"]["zonas_relleno"]
    assert OrthosisConfig.from_dict(data).problems() == []
    too_wide = config.with_stage_params(StageName.REPAIR, {"recorte_contorno": {"escala_mm": 50}})
    assert any(p.stage == StageName.REPAIR for p in too_wide.problems())


def test_closed_mesh_is_not_cut():
    sphere = uv_sphere()
    result = RepairStage().run(sphere, repair_params(), ExecutionContext())
    assert np.array_equal(result.mesh.vertices, sphere.vertices)
    assert np.array_equal(result.mesh.faces, sphere.faces)
    assert result.details["recorte"] is None and result.details["zonas"] == []


def test_trim_removes_a_notch_without_opening_holes_or_leaving_the_surface():
    mesh = notched_sleeve()
    outcome = ContourTrimmer().apply(
        mesh, ContourParams(active=True, scale_mm=8.0, min_trim_mm=1.0)
    )
    assert outcome.line is not None
    assert outcome.line.min_clearance_mm >= -0.05
    assert outcome.area_removed_mm2 > 0
    assert max_turn_deg(outcome.line.points) < 60
    assert len(boundary_loops(outcome.mesh.vertices, outcome.mesh.faces)) == 1
    assert set(edge_counts(outcome.mesh).tolist()) <= {1, 2}
    assert outward_fraction(outcome.mesh) > 0.9


def test_disabled_trim_keeps_the_boundary():
    mesh = notched_sleeve()
    outcome = ContourTrimmer().apply(mesh, ContourParams(active=False))
    assert np.array_equal(outcome.mesh.vertices, mesh.vertices)
    assert np.array_equal(outcome.mesh.faces, mesh.faces)


def test_zone_on_the_contour_is_cut_instead_of_filled():
    mesh = sleeve()
    loop = outer_loop(mesh.vertices, mesh.faces)
    assert loop is not None
    params = repair_params(
        recorte_contorno={"activo": False, "escala_mm": 8, "recorte_min_mm": 0.0, "recortes_extra": []},
        zonas_relleno=[{"centro": mesh.vertices[int(loop[0])].tolist(), "radio_mm": 16, "margen_contorno_mm": 4}],
    )
    result = RepairStage().run(mesh, params, ExecutionContext())
    assert result.details["zonas"][0]["toca_contorno"] is True
    assert _area(result.mesh) < _area(mesh)
    assert len(boundary_loops(result.mesh.vertices, result.mesh.faces)) == 1
    assert set(edge_counts(result.mesh).tolist()) <= {1, 2}


def test_interior_zone_on_a_sphere_replaces_a_bump_with_the_sphere():
    mesh = uv_sphere(radius=40.0, rings=32, segments=48)
    center_id = int(np.argmax(mesh.vertices[:, 0]))
    distance = np.linalg.norm(mesh.vertices - mesh.vertices[center_id], axis=1)
    direction = mesh.vertices / np.linalg.norm(mesh.vertices, axis=1, keepdims=True)
    falloff = np.clip(1.0 - distance / 8.0, 0.0, 1.0) ** 2
    bumped = Mesh.create(mesh.vertices + direction * (3.0 * falloff[:, None]), mesh.faces)
    result = ZoneFiller().fill(
        bumped, FillZone(center=bumped.vertices[center_id].copy(), radius_mm=16.0, contour_margin_mm=0.0)
    )
    assert 1.0 < result.max_displacement_mm < 4.0  # el bulto mide 3 mm
    radii = np.linalg.norm(result.mesh.vertices, axis=1)
    assert abs(float(radii.max()) - 40.0) < 0.2
    assert abs(float(radii.min()) - 40.0) < 0.2
    assert outward_fraction(result.mesh) > 0.95
    assert set(edge_counts(result.mesh).tolist()) <= {2}


def test_zone_center_far_from_the_mesh_is_rejected():
    with pytest.raises(ParameterOutOfRangeError):
        ZoneFiller().describe(uv_sphere(), FillZone(center=np.array([0.0, 0.0, 0.0]), radius_mm=10.0))


def test_piece_count_does_not_depend_on_face_order():
    sphere = uv_sphere()
    shuffled = sphere.faces[np.random.default_rng(0).permutation(len(sphere.faces))]
    assert face_component_count(shuffled) == 1
    two = np.vstack((sphere.faces, sphere.faces + len(sphere.vertices)))
    assert face_component_count(two) == 2


def test_zone_on_the_contour_is_not_filled_but_turned_into_a_cut():
    mesh = sleeve()
    loop = outer_loop(mesh.vertices, mesh.faces)
    zone = FillZone(center=mesh.vertices[int(loop[0])].copy(), radius_mm=30.0)
    filler = ZoneFiller()
    view = filler.describe(mesh, zone)
    assert view.touches_contour and len(view.border) > 0
    with pytest.raises(ImpossibleFillError):
        filler.fill(mesh, zone)
    cut = filler.as_cut(mesh, zone, view)
    assert 0 < cut.depth_mm <= 15 and cut.width_mm == 30.0
