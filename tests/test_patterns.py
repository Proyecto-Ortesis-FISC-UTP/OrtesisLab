"""Pruebas del patronado: proyeccion de lineas, cinco tipos de patron, vista previa y tramos."""

from __future__ import annotations

import numpy as np
import pytest

from core.algorithms.bands import BandCompiler
from core.algorithms.patterns import LineProjector
from core.algorithms.solid import ManifoldAdapter
from core.algorithms.thickening import EdgeRounder, Offsetter
from core.errors import BlockingRuleError
from core.model.config import Band, Zone
from core.stages import ExecutionContext, PatternStage
from tests.meshes import sleeve


def _thickened_sleeve():
    solid = Offsetter().offset(sleeve(), 3.0, 0.0)
    return EdgeRounder().round(solid, 0.5)


def _signed_volume(mesh) -> float:
    a, b, c = (mesh.vertices[mesh.faces[:, k]] for k in range(3))
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)


def _zone_dict(kind: str, point: list[float] | None = None) -> dict:
    pt = point or [40.0, 0.0, 80.0]
    if kind == "macizo":
        return {"punto_interior": pt, "tipo": "macizo"}
    data = {
        "punto_interior": pt,
        "tipo": kind,
        "tamano_celda_mm": 12.0,
        "ancho_nervio_mm": 2.5,
        "margen_borde_mm": 6.0,
        "rotacion_grados": 0.0,
    }
    if kind == "voronoi":
        data["semilla"] = 7
    return data


def test_line_projector_validates_closed_and_border_to_border():
    solid = _thickened_sleeve()
    projector = LineProjector()

    closed = projector.project(
        solid, [(40.0, 0.0, 40.0), (0.0, 40.0, 40.0), (-40.0, 0.0, 40.0), (0.0, -40.0, 40.0)], True
    )
    assert closed.valid is True and closed.length_mm > 50.0

    # Abierta lejos del borde: no valida.
    floating = projector.project(solid, [(40.0, 0.0, 60.0), (0.0, 40.0, 60.0)], False)
    assert floating.valid is False and floating.reason is not None

    # Abierta de borde a borde (z ≈ 0 en sleeve).
    border_to_border = projector.project(
        solid, [(40.0, 0.0, 0.0), (0.0, 40.0, 60.0), (-40.0, 0.0, 0.0)], False
    )
    assert border_to_border.valid is True and border_to_border.length_mm > 50.0


def test_solid_pattern_leaves_mesh_unchanged():
    solid = _thickened_sleeve()
    params = {"zonas": [_zone_dict("macizo")], "lineas_division": [], "tramos": []}
    result = PatternStage().run(solid, params, ExecutionContext())
    assert result.mesh.fingerprint() == solid.fingerprint()
    assert result.details["celdas"] == 0


@pytest.mark.parametrize("kind", ["cuadrado", "diamante", "hexagonal", "voronoi"])
def test_each_pattern_kind_perforates_cleanly_and_stays_closed(kind: str):
    solid = _thickened_sleeve()
    base_volume = _signed_volume(solid)
    params = {"zonas": [_zone_dict(kind)], "lineas_division": [], "tramos": []}

    result = PatternStage().run(solid, params, ExecutionContext(seed=11))
    assert result.details["celdas"] > 0
    assert result.mesh.is_closed()
    assert ManifoldAdapter.is_manifold(result.mesh.vertices, result.mesh.faces)
    assert _signed_volume(result.mesh) < base_volume


def test_pattern_preview_adds_cell_caps_without_subtracting_volume():
    solid = _thickened_sleeve()
    params = {"zonas": [_zone_dict("hexagonal")], "lineas_division": [], "tramos": []}
    preview = PatternStage().preview(solid, params, ExecutionContext())
    assert len(preview.faces) > len(solid.faces)
    # La vista previa no perfora: conserva todas las caras del solido intactas.
    assert np.allclose(preview.vertices[: len(solid.vertices)], solid.vertices)


def test_band_compiler_produces_two_closed_curves_and_perforates_only_band():
    solid = _thickened_sleeve()
    compiler = BandCompiler()
    curves = compiler.curves(solid, (40.0, 0.0, 40.0), (40.0, 0.0, 95.0))
    assert len(curves.start_curve) > 8
    assert len(curves.end_curve) > 8
    assert curves.end_coord > curves.start_coord + 40.0

    # Patron por defecto macizo + un tramo hexagonal entre z=40 y z=95.
    params = {
        "zonas": [_zone_dict("macizo")],
        "lineas_division": [],
        "tramos": [
            {
                "id": "tramo-1",
                "inicio": [40.0, 0.0, 40.0],
                "fin": [40.0, 0.0, 95.0],
                "tipo": "hexagonal",
                "tamano_celda_mm": 12.0,
                "ancho_nervio_mm": 2.5,
                "margen_borde_mm": 4.0,
                "rotacion_grados": 0.0,
            }
        ],
    }
    result = PatternStage().run(solid, params, ExecutionContext())
    assert result.details["celdas"] > 0
    assert result.details["zonas"] == 3
    assert result.mesh.is_closed()
    assert _signed_volume(result.mesh) < _signed_volume(solid)


def test_overlapping_bands_are_rejected():
    solid = _thickened_sleeve()
    default_zone = Zone.from_dict(_zone_dict("macizo"))
    bands = [
        Band("tramo-1", (40.0, 0.0, 30.0), (40.0, 0.0, 80.0), "hexagonal", 10.0, 2.5, 4.0, 0.0),
        Band("tramo-2", (40.0, 0.0, 70.0), (40.0, 0.0, 120.0), "cuadrado", 10.0, 2.5, 4.0, 0.0),
    ]
    with pytest.raises(BlockingRuleError) as info:
        BandCompiler().compile(solid, default_zone, bands)
    assert info.value.code == "REGLA_BLOQUEANTE"


def test_relief_finish_keeps_thin_layer_and_raises_ribs():
    solid = _thickened_sleeve()
    hollow = {"zonas": [_zone_dict("hexagonal")], "lineas_division": [], "tramos": []}
    relief_zone = dict(_zone_dict("hexagonal"), acabado="relieve", capa_mm=1.0, relieve_mm=1.5)
    relief = {"zonas": [relief_zone], "lineas_division": [], "tramos": []}

    holes = PatternStage().run(solid, hollow, ExecutionContext()).mesh
    result = PatternStage().run(solid, relief, ExecutionContext()).mesh
    assert result.is_closed()
    assert ManifoldAdapter.is_manifold(result.vertices, result.faces)
    # La capa fina tapa las celdas: mas volumen que la version perforada.
    assert _signed_volume(result) > _signed_volume(holes)
    # Los nervios sobresalen por encima del grosor regular.
    radial = lambda m: float(np.hypot(m.vertices[:, 0], m.vertices[:, 1]).max())
    assert radial(result) > radial(solid) + 1.0
