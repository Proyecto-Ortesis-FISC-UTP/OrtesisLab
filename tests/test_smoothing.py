"""Suavizado (RF-14 a RF-18; algoritmos, seccion 3)."""

from __future__ import annotations

import numpy as np
import pytest

from core.algorithms.proximity import SurfaceProjector
from core.algorithms.smoothing import (
    SMOOTHER_REGISTRY,
    SmoothingPass,
    Topology,
    deviation_message,
)
from core.errors import AlgorithmError, StageCancelled
from core.model import Mesh, StageName
from core.stages.base import ExecutionContext
from core.stages.concrete import SmoothingStage
from tests.meshes import sleeve, uv_sphere

RADIUS = 40.0


def noisy_sphere(seed: int = 1) -> Mesh:
    """Esfera de radio 40 mm con ruido radial de unos 0,4 mm."""
    base = uv_sphere(radius=RADIUS, rings=24, segments=32)
    noise = np.random.default_rng(seed).normal(0.0, 0.01, (len(base.vertices), 1))
    return Mesh.create(base.vertices * (1.0 + noise), base.faces)


DEFAULTS = {
    "laplacian": {"lambda": 0.5, "pesos": "uniforme"},
    "taubin": {"lambda": 0.5, "mu": -0.53},
    "hc": {"alpha": 0.1, "beta": 0.5},
}


def pass_dict(algorithm: str, iterations: int = 10, *, phase: str = "final", **extra) -> dict:
    data = {"fase": phase, "orden": 1, "algoritmo": algorithm, "iteraciones": iterations}
    return {**data, **DEFAULTS.get(algorithm, {}), **extra}


def roughness(vertices: np.ndarray, faces: np.ndarray) -> float:
    """Media de |Laplaciano uniforme|: cuanto se aparta cada vertice del promedio de sus vecinos."""
    topology = Topology(faces, len(vertices))
    return float(np.linalg.norm(topology.neighbour_mean(vertices) - vertices, axis=1).mean())


def smooth(
    mesh: Mesh,
    name: StageName,
    passes: list[dict],
    ctx: ExecutionContext | None = None,
    **options,
):
    return SmoothingStage(name).run(mesh, {"pasadas": passes, **options}, ctx or ExecutionContext())


def signed_volume(mesh: Mesh) -> float:
    a, b, c = (mesh.vertices[mesh.faces[:, k]] for k in range(3))
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)


def with_inner(mesh: Mesh, inner: np.ndarray) -> Mesh:
    return Mesh.create(mesh.vertices, mesh.faces, inner)


def lower_half(mesh: Mesh) -> np.ndarray:
    return mesh.vertices[mesh.faces].mean(axis=1)[:, 2] < 0


def inside_count(points: np.ndarray, reference: Mesh) -> int:
    """Puntos del lado de adentro de la referencia (distancia firmada negativa)."""
    closest, _, normal = SurfaceProjector(reference.vertices, reference.faces).project(points)
    # La GPU calcula en float32: un punto sobre la referencia puede quedar a ~1e-5 mm de ella.
    return int(np.count_nonzero(np.einsum("ij,ij->i", points - closest, normal) < -1e-3))


# ------------------------------------------------------------- algoritmos
@pytest.mark.parametrize("algorithm", ["laplacian", "taubin", "hc"])
def test_every_algorithm_reduces_noise_on_a_sphere(algorithm):
    mesh = noisy_sphere()
    result = smooth(mesh, StageName.FINAL_SMOOTHING, [pass_dict(algorithm)])
    assert roughness(result.mesh.vertices, mesh.faces) < roughness(mesh.vertices, mesh.faces)


def test_taubin_and_hc_keep_the_volume_that_laplacian_loses():
    mesh = noisy_sphere()
    volume = {
        name: signed_volume(smooth(mesh, StageName.FINAL_SMOOTHING, [pass_dict(name)]).mesh)
        for name in ("laplacian", "taubin", "hc")
    }
    original = signed_volume(mesh)
    assert abs(volume["taubin"] - original) < 0.02 * abs(original)
    assert abs(volume["hc"] - original) < 0.02 * abs(original)
    assert volume["laplacian"] < 0.95 * original  # el encogimiento que Taubin y HC corrigen


def test_hc_moves_vertices_back_toward_their_original_positions():
    mesh = noisy_sphere()
    # Con una sola iteracion la posicion original es la actual y alpha no tiene efecto.
    weak = smooth(mesh, StageName.FINAL_SMOOTHING, [pass_dict("hc", 5, alpha=0.9)]).mesh
    free = smooth(mesh, StageName.FINAL_SMOOTHING, [pass_dict("hc", 5, alpha=0.0)]).mesh
    origin = mesh.vertices
    assert np.linalg.norm(weak.vertices - origin) < np.linalg.norm(free.vertices - origin)


@pytest.mark.parametrize("scheme", ["uniforme", "distancia", "cotangente"])
def test_each_weight_scheme_gives_finite_smoothing(scheme):
    mesh = noisy_sphere()
    result = smooth(mesh, StageName.FINAL_SMOOTHING, [pass_dict("laplacian", 5, pesos=scheme)])
    assert np.isfinite(result.mesh.vertices).all()
    assert roughness(result.mesh.vertices, mesh.faces) < roughness(mesh.vertices, mesh.faces)


def test_topology_lists_neighbours_and_opposite_vertices_of_each_edge():
    faces = np.array([[0, 1, 2], [0, 2, 3]])
    topology = Topology(faces, 4)
    assert topology.neighbours[topology.offsets[0] : topology.offsets[1]].tolist() == [1, 2, 3]
    assert topology.degree.tolist() == [3, 2, 3, 2]
    edge = lambda i, j: topology.offsets[i] + topology.neighbours[topology.offsets[i] : topology.offsets[i + 1]].tolist().index(j)  # noqa: E731
    shared = edge(0, 2)  # arista compartida: sus dos caras aportan un vertice opuesto cada una
    opposite = topology.opposites[topology.opposite_offsets[shared] : topology.opposite_offsets[shared + 1]]
    assert sorted(opposite.tolist()) == [1, 3]
    border = edge(0, 1)
    assert topology.opposite_offsets[border + 1] - topology.opposite_offsets[border] == 1
    assert topology.boundary.all()


def test_cotangent_weights_differ_from_uniform_on_an_irregular_mesh():
    mesh = noisy_sphere()
    uniform = smooth(mesh, StageName.FINAL_SMOOTHING, [pass_dict("laplacian", 3, pesos="uniforme")])
    cotangent = smooth(mesh, StageName.FINAL_SMOOTHING, [pass_dict("laplacian", 3, pesos="cotangente")])
    assert np.isfinite(cotangent.mesh.vertices).all()
    assert not np.allclose(uniform.mesh.vertices, cotangent.mesh.vertices, atol=1e-4)


def test_unknown_algorithm_and_weights_are_rejected():
    mesh = noisy_sphere()
    with pytest.raises(AlgorithmError):
        smooth(mesh, StageName.FINAL_SMOOTHING, [pass_dict("inexistente")])
    with pytest.raises(AlgorithmError):
        smooth(mesh, StageName.FINAL_SMOOTHING, [pass_dict("laplacian", pesos="magico")])


def test_missing_parameter_is_reported_as_algorithm_error():
    mesh = noisy_sphere()
    with pytest.raises(AlgorithmError):
        SMOOTHER_REGISTRY["taubin"].step(None, SmoothingPass("final", 1, "taubin", 1, lam=0.5, mu=None))


def test_smoothing_is_deterministic():
    mesh = noisy_sphere()
    first = smooth(mesh, StageName.FINAL_SMOOTHING, [pass_dict("taubin")]).mesh
    again = smooth(mesh, StageName.FINAL_SMOOTHING, [pass_dict("taubin")]).mesh
    assert np.array_equal(first.vertices, again.vertices)


# -------------------------------------------------------- cara interna
def test_previa_fixes_the_boundary_of_an_open_surface():
    mesh = sleeve()
    topology = Topology(mesh.faces, len(mesh.vertices))
    result = smooth(mesh, StageName.PRE_SMOOTHING, [pass_dict("taubin", phase="previa")])
    assert np.array_equal(result.mesh.vertices[topology.boundary], mesh.vertices[topology.boundary])
    assert not np.array_equal(result.mesh.vertices[~topology.boundary], mesh.vertices[~topology.boundary])


def test_previa_never_moves_a_vertex_into_the_original_surface():
    mesh = noisy_sphere()
    result = smooth(mesh, StageName.PRE_SMOOTHING, [pass_dict("laplacian", 10, phase="previa")])
    assert inside_count(result.mesh.vertices, mesh) == 0


def test_inner_face_tolerance_allows_lowering_noise_crests_up_to_margin():
    mesh = noisy_sphere()
    strict = smooth(mesh, StageName.PRE_SMOOTHING, [pass_dict("laplacian", 10, phase="previa")]).mesh
    relaxed = smooth(
        mesh,
        StageName.PRE_SMOOTHING,
        [pass_dict("laplacian", 10, phase="previa")],
        tolerancia_cara_interna_mm=0.4,
    ).mesh
    assert roughness(relaxed.vertices, mesh.faces) < roughness(strict.vertices, mesh.faces)
    closest, _, normal = SurfaceProjector(mesh.vertices, mesh.faces).project(relaxed.vertices)
    signed = np.einsum("ij,ij->i", relaxed.vertices - closest, normal)
    assert signed.min() >= -0.4 - 1e-2


def test_smooth_boundary_smooths_jagged_rim_as_a_1d_curve():
    base = sleeve()
    topology = Topology(base.faces, len(base.vertices), smooth_boundary=True)
    # En una manga abierta, cada vertice del borde solo tiene sus 2 vecinos del contorno.
    assert (topology.degree[topology.boundary] == 2).all()
    vertices = base.vertices.copy()
    rim = np.flatnonzero(topology.boundary)
    vertices[rim[::2], 2] += 2.0  # borde dentado
    jagged = Mesh.create(vertices, base.faces)
    result = smooth(
        jagged,
        StageName.PRE_SMOOTHING,
        [pass_dict("taubin", 10, phase="previa")],
        suavizar_contorno=True,
        tolerancia_cara_interna_mm=0.5,
    ).mesh
    assert result.vertices[rim, 2].std() < jagged.vertices[rim, 2].std()


def test_previa_with_isotropic_remesh_rebuilds_surface_and_computes_metrics():
    mesh = sleeve()
    result = smooth(
        mesh,
        StageName.PRE_SMOOTHING,
        [pass_dict("taubin", 5, phase="previa")],
        remallado_mm=4.0,
        tolerancia_cara_interna_mm=0.3,
    )
    assert len(result.mesh.faces) > 0
    assert np.isfinite(result.mesh.vertices).all()
    assert len(result.mesh.faces) != len(mesh.faces)
    assert result.metrics.hausdorff_mm is not None and result.metrics.hausdorff_mm >= 0.0


def test_final_phase_protects_only_the_inner_face():
    mesh = noisy_sphere()
    inner = lower_half(mesh)
    result = smooth(with_inner(mesh, inner), StageName.FINAL_SMOOTHING, [pass_dict("laplacian", 10)])
    protected = result.mesh.vertices[np.unique(mesh.faces[inner])]
    free = np.setdiff1d(np.arange(len(mesh.vertices)), np.unique(mesh.faces[inner]))
    assert inside_count(protected, mesh) == 0
    assert inside_count(result.mesh.vertices[free], mesh) > 0  # la cara exterior se encoge libre


def test_final_phase_without_inner_face_smooths_freely():
    mesh = noisy_sphere()
    result = smooth(mesh, StageName.FINAL_SMOOTHING, [pass_dict("laplacian", 10)])
    assert inside_count(result.mesh.vertices, mesh) > 0
    assert result.mesh.inner_face is None


def test_inner_face_flags_survive_smoothing():
    mesh = with_inner(noisy_sphere(), lower_half(noisy_sphere()))
    result = smooth(mesh, StageName.FINAL_SMOOTHING, [pass_dict("taubin")])
    assert np.array_equal(result.mesh.inner_face, mesh.inner_face)


# --------------------------------------------------- metricas y advertencias
def test_final_metrics_report_volume_change_and_hausdorff():
    result = smooth(noisy_sphere(), StageName.FINAL_SMOOTHING, [pass_dict("laplacian", 10)])
    assert result.metrics.volume_change_pct < -5.0
    assert result.metrics.hausdorff_mm > result.metrics.mean_deviation_mm > 0.0
    assert "cambio_volumen_pct" in result.details


def test_previa_metrics_report_area_change():
    result = smooth(sleeve(), StageName.PRE_SMOOTHING, [pass_dict("taubin", phase="previa")])
    assert result.metrics.volume_change_pct is None
    assert "cambio_area_pct" in result.details


def test_deviation_warning_follows_the_rnf02_limits():
    assert deviation_message(np.full(100, 0.4)) is None  # media y maximo dentro del limite
    assert deviation_message(np.array([0.2] * 99 + [0.6])) is None  # el maximo 0,6 no supera 1,5
    assert deviation_message(np.full(100, 0.6)) is not None  # media > 0,5
    assert deviation_message(np.array([0.1] * 99 + [1.6])) is not None  # maximo > 1,5
    assert deviation_message(np.zeros(0)) is None


def test_clean_smoothing_does_not_warn():
    mesh = with_inner(noisy_sphere(), np.ones(len(noisy_sphere().faces), dtype=bool))
    result = smooth(mesh, StageName.FINAL_SMOOTHING, [pass_dict("taubin")])
    assert "DESVIACION_ALTA" not in [w.code for w in result.warnings]


def test_projector_matches_exact_closest_distance():
    from trimesh.triangles import closest_point

    mesh = noisy_sphere()
    points = mesh.vertices[::40] + np.random.default_rng(3).normal(0.0, 0.3, (len(mesh.vertices[::40]), 3))
    _, distance, _ = SurfaceProjector(mesh.vertices, mesh.faces).project(points)
    # Referencia exacta por fuerza bruta: el punto mas cercano entre todas las caras.
    tri = mesh.vertices[mesh.faces]
    exact = np.array(
        [np.linalg.norm(closest_point(tri, np.repeat(p[None], len(tri), 0)) - p, axis=1).min() for p in points]
    )
    assert np.abs(distance - exact).max() < 0.02


# ----------------------------------------------------------- cancelacion
def test_cancellation_stops_between_iterations():
    calls = []

    def cancelled() -> bool:
        calls.append(1)
        return len(calls) > 3

    ctx = ExecutionContext(is_cancelled=cancelled)
    with pytest.raises(StageCancelled):
        smooth(noisy_sphere(), StageName.FINAL_SMOOTHING, [pass_dict("taubin", 50)], ctx)
