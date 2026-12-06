"""Reparacion F-01 a F-12 (RF-06 a RF-09; algoritmos, seccion 2)."""

from __future__ import annotations

import numpy as np
import pytest

from core.algorithms.repair import (
    FIXER_REGISTRY,
    DefectCode,
    Tolerances,
    diagnose,
    open_contours_mm,
    repair,
)
from core.errors import StageCancelled
from core.model import Mesh
from tests.meshes import sleeve, uv_sphere

ALL = {code.value for code in DefectCode}
TOL = Tolerances()


def with_faces(mesh: Mesh, faces: np.ndarray, extra_vertices: np.ndarray | None = None) -> Mesh:
    vertices = mesh.vertices if extra_vertices is None else np.vstack((mesh.vertices, extra_vertices))
    return Mesh.create(vertices, faces)


def run(mesh: Mesh, **tol_overrides: float):
    tol = Tolerances(**tol_overrides) if tol_overrides else TOL
    return repair(mesh, tol, ALL)


def interior_vertex(mesh: Mesh) -> int:
    rim = mesh.vertices[:, 2] < 1e-6
    return int(np.flatnonzero(~rim & (mesh.vertices[:, 2] > 20))[0])


def interior_edge(mesh: Mesh) -> tuple[int, int]:
    a, b, _ = mesh.faces[mesh.faces.shape[0] // 2]
    return int(a), int(b)


# Un inyector por fallo: devuelve la malla danada y la cantidad minima que debe diagnosticarse.
def inject_f01(mesh: Mesh) -> Mesh:
    v = interior_vertex(mesh)
    faces = mesh.faces.copy()
    touching = np.flatnonzero((faces == v).any(axis=1))[:3]
    faces[touching] = np.where(faces[touching] == v, len(mesh.vertices), faces[touching])
    return with_faces(mesh, faces, mesh.vertices[[v]])


def inject_f02(mesh: Mesh) -> Mesh:
    a, b, c = (int(x) for x in mesh.faces[10])
    extra = (mesh.vertices[a] + mesh.vertices[b]) / 2
    n = len(mesh.vertices)
    return with_faces(mesh, np.vstack((mesh.faces, [[a, n, b]])), extra[None, :])  # sliver de area cero


def inject_f03(mesh: Mesh) -> Mesh:
    return with_faces(mesh, np.vstack((mesh.faces, mesh.faces[[7]])))


def inject_f04(mesh: Mesh) -> Mesh:
    return with_faces(mesh, mesh.faces, np.array([[500.0, 0.0, 0.0]]))


def inject_f05(mesh: Mesh) -> Mesh:
    piece = uv_sphere(radius=3.0, rings=6, segments=8)
    shifted = piece.vertices + np.array([300.0, 0.0, 0.0])
    return Mesh.create(
        np.vstack((mesh.vertices, shifted)), np.vstack((mesh.faces, piece.faces + len(mesh.vertices)))
    )


def inject_f06(mesh: Mesh) -> Mesh:
    return Mesh.create(mesh.vertices, mesh.faces[:, [0, 2, 1]])


def inject_f07(mesh: Mesh) -> Mesh:
    a, b = interior_edge(mesh)
    n = len(mesh.vertices)
    outside = (mesh.vertices[a] + mesh.vertices[b]) / 2 * 1.02  # cara pequena: la regla conserva las mayores
    return with_faces(mesh, np.vstack((mesh.faces, [[a, b, n]])), outside[None, :])


def _attach_triangle(mesh: Mesh, vertex: int) -> Mesh:
    n = len(mesh.vertices)
    p = mesh.vertices[vertex]
    extra = np.array([p + [4.0, 0.0, 0.0], p + [0.0, 4.0, 0.0]]) * 1.2
    return with_faces(mesh, np.vstack((mesh.faces, [[vertex, n, n + 1]])), extra)


def inject_f08(mesh: Mesh) -> Mesh:
    return _attach_triangle(mesh, interior_vertex(mesh))


def inject_f09(mesh: Mesh) -> Mesh:
    n = len(mesh.vertices)
    bad = np.array([[np.nan, 0.0, 0.0]])
    return with_faces(mesh, np.vstack((mesh.faces, [[0, 1, n]])), bad)


def inject_f10(mesh: Mesh) -> Mesh:
    rim = int(np.flatnonzero(mesh.vertices[:, 2] < 1e-6)[0])
    return _attach_triangle(mesh, rim)


def inject_f11(mesh: Mesh) -> Mesh:
    faces = mesh.faces.copy()
    faces[[3, 40, 200]] = faces[[3, 40, 200]][:, [0, 2, 1]]
    return Mesh.create(mesh.vertices, faces)


def inject_f12(mesh: Mesh) -> Mesh:
    return Mesh.create(mesh.vertices, np.delete(mesh.faces, 100, axis=0))


INJECTORS = {
    "F-01": inject_f01,
    "F-02": inject_f02,
    "F-03": inject_f03,
    "F-04": inject_f04,
    "F-05": inject_f05,
    "F-06": inject_f06,
    "F-07": inject_f07,
    "F-08": inject_f08,
    "F-09": inject_f09,
    "F-10": inject_f10,
    "F-11": inject_f11,
    "F-12": inject_f12,
}


def test_clean_meshes_have_no_defects():
    assert not any(diagnose(sleeve(), TOL).counts.values())
    assert not any(diagnose(uv_sphere(), TOL).counts.values())


def test_registry_runs_in_the_fixed_order_of_cu02():
    order = [code.value for code in FIXER_REGISTRY]
    assert order == ["F-09", "F-01", "F-03", "F-02", "F-07", "F-08", "F-10", "F-04", "F-05", "F-12", "F-11", "F-06"]


@pytest.mark.parametrize("code", sorted(INJECTORS))
def test_each_defect_is_diagnosed_and_removed(code):
    damaged = INJECTORS[code](sleeve())
    outcome = run(damaged)
    assert outcome.before.counts[code] > 0, f"{code} no se detecto"
    assert not any(outcome.after.counts.values()), dict(outcome.after.counts)
    assert len(outcome.mesh.faces) > 0 and np.isfinite(outcome.mesh.vertices).all()


def test_repair_restores_a_closed_surface_of_similar_size():
    clean = sleeve()
    outcome = run(inject_f12(clean))
    assert len(outcome.mesh.faces) >= len(clean.faces) - 1
    assert outcome.log.filled_holes == 1
    extent = outcome.mesh.vertices.max(axis=0) - clean.vertices.max(axis=0)
    assert np.abs(extent).max() < 1e-6  # rellenar no estira la malla


def test_filled_hole_keeps_original_vertices_fixed():
    clean = sleeve()
    damaged = inject_f12(clean)
    mesh = run(damaged).mesh
    assert np.array_equal(mesh.vertices[: len(damaged.vertices)], damaged.vertices)


def test_big_hole_is_reported_not_filled():
    damaged = inject_f12(sleeve())
    outcome = run(damaged, max_hole_perimeter_mm=5.0)
    assert outcome.log.filled_holes == 0 and len(outcome.log.large_holes_mm) == 1
    assert outcome.log.large_holes_mm[0] > 5.0
    assert outcome.after.counts["F-12"] == 1
    assert len(outcome.mesh.faces) == len(damaged.faces)


def test_zero_limit_fills_nothing():
    outcome = run(inject_f12(sleeve()), max_hole_perimeter_mm=0.0)
    assert outcome.log.filled_holes == 0 and outcome.log.large_holes_mm == []
    assert outcome.after.counts["F-12"] == 1


def test_outer_boundary_is_never_filled():
    clean = sleeve()
    outcome = run(clean, max_hole_perimeter_mm=10_000.0)
    assert len(outcome.mesh.faces) == len(clean.faces) and outcome.log.filled_holes == 0


def test_open_contour_is_reported_but_not_a_defect():
    open_mesh = sleeve()
    assert len(open_contours_mm(open_mesh)) == 1
    assert open_contours_mm(open_mesh)[0] > 0
    assert open_contours_mm(uv_sphere()) == []
    outcome = run(open_mesh, max_hole_perimeter_mm=10_000.0)
    assert outcome.after.counts["F-12"] == 0 and len(outcome.mesh.faces) == len(open_mesh.faces)


def test_inactive_defects_are_left_alone():
    outcome = repair(inject_f05(sleeve()), TOL, ALL - {"F-05"})
    assert outcome.after.counts["F-05"] == 1 and outcome.log.discarded_pieces == 0


def test_closed_mesh_comes_back_unchanged():
    sphere = uv_sphere()
    outcome = run(sphere)
    assert np.array_equal(outcome.mesh.vertices, sphere.vertices)
    assert np.array_equal(outcome.mesh.faces, sphere.faces)


def test_repair_is_idempotent_and_deterministic():
    damaged = inject_f12(inject_f01(inject_f06(sleeve())))
    first = run(damaged).mesh
    again = run(damaged).mesh
    assert np.array_equal(first.vertices, again.vertices) and np.array_equal(first.faces, again.faces)
    second = run(first).mesh
    assert np.array_equal(first.vertices, second.vertices) and np.array_equal(first.faces, second.faces)


def test_several_defects_at_once():
    damaged = inject_f12(inject_f05(inject_f04(inject_f03(inject_f06(sleeve())))))
    outcome = run(damaged)
    assert not any(outcome.after.counts.values())
    assert outcome.log.discarded_pieces == 1 and outcome.log.passes <= 3


def test_cancellation_stops_between_fixers():
    calls = []

    def cancel() -> None:
        calls.append(1)
        if len(calls) == 3:
            raise StageCancelled("cancelada")

    with pytest.raises(StageCancelled):
        repair(inject_f12(sleeve()), TOL, ALL, check_cancelled=cancel)
