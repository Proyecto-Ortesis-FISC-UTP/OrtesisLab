"""Las cinco etapas concretas; delegan el calculo en `core.algorithms`."""

from __future__ import annotations

from typing import Any

import numpy as np

from core.algorithms import mesh_ops
from core.algorithms.bands import BandCompiler
from core.algorithms.contour import ContourParams, ContourTrimmer, ExtraCut
from core.algorithms.fairing import FillZone, ZoneFiller
from core.algorithms.patterns import MAX_DISTORTION, PATTERN_REGISTRY, PatchCells, Perforator, ZoneBuilder
from core.algorithms.repair import Tolerances, open_contours_mm, repair
from core.algorithms.proximity import SurfaceProjector
from core.algorithms.smoothing import (
    SMOOTHER_REGISTRY,
    WEIGHT_SCHEMES,
    InnerFaceGuard,
    SmoothingPass,
    Topology,
    deviation_message,
    isotropic_remesh,
    open_session,
)
from core.algorithms.thickening import EdgeRounder, Offsetter, SelfIntersectionFixer, ThicknessMeasurer
from core.algorithms.validation import CHECK_REGISTRY, ValidationParams
from core.errors import AlgorithmError
from core.metrics import Metrics
from core.model.config import Band, Line, Zone
from core.model.mesh import Mesh
from core.model.stage_name import StageName
from core.stages.base import ExecutionContext, StageParams, StageResult


class _BaseStage:
    """Plantilla: fija la etapa en el contexto y arma el `StageResult`."""

    name: StageName

    def run(self, source: Mesh, params: StageParams, ctx: ExecutionContext) -> StageResult:
        ctx.stage = self.name
        ctx.check_cancelled()
        mesh, metrics, details = self._compute(source, params, ctx)
        return StageResult(
            stage=self.name,
            mesh=mesh,
            metrics=metrics,
            cache_key="",
            warnings=ctx.drain_warnings(),
            details=details,
        )

    def _compute(
        self, source: Mesh, params: StageParams, ctx: ExecutionContext
    ) -> tuple[Mesh, Metrics, dict[str, Any]]:
        raise NotImplementedError


class RepairStage(_BaseStage):
    name = StageName.REPAIR

    def _compute(self, source, params, ctx):
        tol = Tolerances.from_params(params)
        active = set(params["fallos_activos"])
        outcome = repair(
            source, tol, active, check_cancelled=ctx.check_cancelled, progress=ctx.progress
        )
        for perimeter in outcome.log.large_holes_mm:
            ctx.warn(
                "HUECO_GRANDE",
                f"Hueco de {perimeter:.1f} mm de perimetro sin rellenar (limite {tol.max_hole_perimeter_mm:g} mm).",
            )
        if outcome.log.discarded_pieces:
            ctx.warn("PIEZAS_DESCARTADAS", f"Se descartaron {outcome.log.discarded_pieces} piezas separadas.")
        contours = open_contours_mm(outcome.mesh)
        if contours:  # informativo: un contorno abierto es el borde del escaneo, no un defecto
            ctx.warn(
                "CONTORNO_ABIERTO",
                f"Informativo: la malla tiene {len(contours)} contorno(s) abierto(s); "
                f"el mayor mide {contours[0]:.1f} mm. No es un fallo F-01 a F-12 y no se rellena.",
            )
        mesh, recorte, zonas = _rectify(outcome.mesh, params, ctx)
        ctx.progress(1.0, "Reparacion terminada")
        details = {
            "antes": dict(outcome.before.counts),
            "despues": dict(outcome.after.counts),
            "huecos_rellenados": outcome.log.filled_holes,
            "pasadas": outcome.log.passes,
            "contornos_abiertos_mm": open_contours_mm(mesh),
            "recorte": recorte,
            "zonas": zonas,
        }
        return mesh, Metrics(), details


def _rectify(base: Mesh, params: StageParams, ctx: ExecutionContext):
    """Recorte del contorno y relleno de zonas, en ese orden (algoritmos, 2.7).

    Una zona que toca el contorno no se rellena: se convierte en un recorte extra y
    el corte se repite desde la malla reparada, para no acumular recortes (RN-14).
    Al recortar mas, otra zona puede pasar a tocar el contorno; por eso se repite
    hasta que ninguna zona nueva lo toca (como mucho una vez por zona).
    """
    contour = ContourParams.from_dict(params.get("recorte_contorno"))
    zones = [FillZone.from_dict(item) for item in params.get("zonas_relleno") or []]
    trimmer, filler = ContourTrimmer(), ZoneFiller()

    as_cut: dict[int, tuple[ExtraCut, float]] = {}  # zona -> (recorte extra, area de la zona)
    while True:
        ctx.check_cancelled()
        trim = trimmer.apply(base, contour.with_extras(cut for cut, _ in as_cut.values()))
        touching = {}
        for index, zone in enumerate(zones):
            if index in as_cut:
                continue
            view = filler.describe(trim.mesh, zone)
            if view.touches_contour:
                touching[index] = (filler.as_cut(trim.mesh, zone, view), view.area_mm2)
        if not touching:
            break
        as_cut.update(touching)

    mesh = trim.mesh
    reports: list[dict[str, Any]] = []
    for index, zone in enumerate(zones):
        if index in as_cut:
            cut, area = as_cut[index]
            reports.append(_zone_report(index, True, cut.depth_mm, area))
            continue
        ctx.check_cancelled()
        result = filler.fill(mesh, zone, ctx.check_cancelled)
        mesh = result.mesh
        reports.append(_zone_report(index, False, result.max_displacement_mm, result.area_mm2))

    recorte = None
    if trim.line is not None:
        recorte = {"area_recortada_mm2": trim.area_removed_mm2, "recorte_max_mm": trim.max_trim_mm}
    return mesh, recorte, reports


def _zone_report(index: int, touches: bool, displacement_mm: float, area_mm2: float) -> dict[str, Any]:
    """Para una zona recortada, el desplazamiento es la profundidad del recorte."""
    return {
        "indice": index,
        "toca_contorno": touches,
        "desplazamiento_max_mm": displacement_mm,
        "area_mm2": area_mm2,
    }


def _signed_volume(vertices: np.ndarray, faces: np.ndarray) -> float:
    a, b, c = (vertices[faces[:, k]] for k in range(3))
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)


def _percent(before: float, after: float) -> float | None:
    return None if before == 0 else 100.0 * (after - before) / abs(before)


class SmoothingStage(_BaseStage):
    """Se instancia dos veces con el mismo codigo: fase previa y fase final."""

    def __init__(self, name: StageName) -> None:
        if name not in (StageName.PRE_SMOOTHING, StageName.FINAL_SMOOTHING):
            raise ValueError("SmoothingStage solo sirve para las etapas de suavizado")
        self.name = name

    def _compute(self, source, params, ctx):
        passes = [SmoothingPass.from_dict(p) for p in params["pasadas"]]
        for smoothing_pass in passes:
            if smoothing_pass.algorithm not in SMOOTHER_REGISTRY:
                raise AlgorithmError(
                    "Algoritmo de suavizado desconocido.",
                    stage=self.name.value,
                    cause=smoothing_pass.algorithm,
                    action="Usa laplacian, taubin o hc.",
                )
            if (smoothing_pass.weights or "uniforme") not in WEIGHT_SCHEMES:
                raise AlgorithmError(
                    "Pesos de suavizado desconocidos.",
                    stage=self.name.value,
                    cause=str(smoothing_pass.weights),
                    action="Usa uniforme, distancia o cotangente.",
                )
        total = sum(p.iterations for p in passes) or 1
        done = 0
        previa = self.name == StageName.PRE_SMOOTHING
        tolerance = float(params.get("tolerancia_cara_interna_mm") or 0.0)
        smooth_boundary = bool(params.get("suavizar_contorno", False)) if previa else False
        remesh_mm = params.get("remallado_mm") if previa else None

        working = source
        if remesh_mm is not None:
            ctx.check_cancelled()
            ctx.progress(0.0, "Remallado isotropico")
            working = isotropic_remesh(source, float(remesh_mm))

        faces = working.faces
        topology = Topology(faces, len(working.vertices), smooth_boundary=smooth_boundary)
        # Previa: el contorno queda fijo salvo que se suavice como curva; toda la superficie es cara interna (RN-05).
        fixed = (
            topology.boundary
            if (previa and not smooth_boundary)
            else np.zeros(len(working.vertices), dtype=bool)
        )
        protected = np.ones(len(working.vertices), dtype=bool) if previa else working.fixed_vertices()
        guard = None
        if len(source.faces) and protected.any():
            reference = source.faces if previa else source.faces[source.inner_face]
            if len(reference):
                guard = InnerFaceGuard(source.vertices, reference, protected & ~fixed, tolerance)

        # La fase entera corre en la GPU: los vertices suben una vez y bajan al terminar.
        session = open_session(working.vertices, topology, fixed)
        for smoothing_pass in passes:
            smoother = SMOOTHER_REGISTRY[smoothing_pass.algorithm]
            session.begin_pass()
            for _ in range(smoothing_pass.iterations):
                ctx.check_cancelled()
                smoother.step(session, smoothing_pass)
                if guard is not None:
                    guard.apply(session)
                session.synchronize()  # progreso y cancelacion siguen el ritmo de la GPU
                done += 1
                ctx.progress(done / total, f"Suavizado {smoothing_pass.algorithm}")

        vertices = session.download()
        vertices[fixed] = working.vertices[fixed]  # el contorno fijo no pasa por float32
        return self._result(source, working, vertices, protected, ctx, previa)

    def _result(self, source, working, vertices, protected, ctx, previa):
        """Metricas (RF-18): desviacion frente a la malla de entrada y cambio de volumen o area."""
        out = Mesh.create(vertices, working.faces, working.inner_face)
        if len(source.faces) == 0 or len(working.faces) == 0:
            return out, Metrics(), {}
        _, distance, _ = SurfaceProjector(source.vertices, source.faces).project(vertices)
        hausdorff = float(distance.max())
        mean = float(distance.mean())
        details: dict[str, Any] = {"desviacion_media_mm": mean, "desviacion_max_mm": hausdorff}
        message = deviation_message(distance[protected])
        if message is not None:
            ctx.warn("DESVIACION_ALTA", message)
        volume_change = None
        if previa:
            before = mesh_ops.surface_area(source.vertices, source.faces)
            after = mesh_ops.surface_area(vertices, working.faces)
            details["cambio_area_pct"] = _percent(before, after)
        else:
            before = _signed_volume(source.vertices, source.faces)
            after = _signed_volume(vertices, working.faces)
            volume_change = _percent(before, after)
            details["cambio_volumen_pct"] = volume_change
        metrics = Metrics(
            hausdorff_mm=hausdorff, mean_deviation_mm=mean, volume_change_pct=volume_change
        )
        return out, metrics, details


class ThickeningStage(_BaseStage):
    name = StageName.THICKENING

    def __init__(self) -> None:
        self._offsetter = Offsetter()
        self._intersections = SelfIntersectionFixer()
        self._rounder = EdgeRounder()
        self._measurer = ThicknessMeasurer()

    def _compute(self, source, params, ctx):
        thickness = float(params["grosor_mm"])
        ctx.progress(0.0, "Desplazando hacia afuera")
        mesh = self._offsetter.offset(source, thickness, params["holgura_mm"])
        ctx.check_cancelled()
        ctx.progress(0.4, "Corrigiendo autointersecciones")
        mesh = self._intersections.fix(mesh)
        remaining = self._intersections.count(mesh) if len(mesh.faces) else 0
        if remaining:
            ctx.warn(
                "AUTOINTERSECCIONES",
                f"Quedan {remaining} caras que se cruzan en zonas concavas; reduce el grosor "
                "o refuerza el suavizado previo.",
            )
        ctx.check_cancelled()
        ctx.progress(0.7, "Redondeando el borde")
        mesh = self._rounder.round(mesh, params["radio_borde_mm"])
        ctx.check_cancelled()
        ctx.progress(0.85, "Midiendo el grosor")
        stats = self._measurer.measure(mesh) if len(mesh.faces) else None
        metrics, details = Metrics(), {}
        if stats is not None:
            metrics = Metrics(min_thickness_mm=stats.minimum_mm)
            details = {
                "grosor_medio_mm": stats.mean_mm,
                "grosor_p5_mm": stats.p5_mm,
                "grosor_p95_mm": stats.p95_mm,
            }
            if abs(stats.mean_mm - thickness) > 0.1 * thickness:
                ctx.warn(
                    "GROSOR_FUERA_DE_TOLERANCIA",
                    f"El grosor medio medido es {stats.mean_mm:.2f} mm y el configurado {thickness:g} mm "
                    "(tolerancia de 10 %).",
                )
        ctx.progress(1.0, "Engrosado terminado")
        return mesh, metrics, details


class PatternStage(_BaseStage):
    name = StageName.PATTERNS

    def __init__(self) -> None:
        self._band_compiler = BandCompiler()
        self._zone_builder = ZoneBuilder()
        self._perforator = Perforator()

    def _prepare(
        self, source: Mesh, params: StageParams, ctx: ExecutionContext
    ) -> tuple[list[PatchCells], int, int]:
        lines = [Line.from_dict(d) for d in params.get("lineas_division") or []]
        zones = [Zone.from_dict(d) for d in params["zonas"]]
        bands = [Band.from_dict(d) for d in params.get("tramos") or []]
        if bands:
            compiled = self._band_compiler.compile(source, zones[0], bands)
            regions = self._zone_builder.build(
                source, lines, compiled.zones, cuts=compiled.cuts, default=compiled.default
            )
        else:
            regions = self._zone_builder.build(source, lines, zones)

        perforations: list[PatchCells] = []
        total_cells = 0
        for i, region in enumerate(regions):
            ctx.check_cancelled()
            if region.distortion > MAX_DISTORTION:
                ctx.warn(
                    "DISTORSION_ALTA",
                    f"La zona {i + 1} ({region.zone.kind}) tiene distorsion de area {region.distortion:.2f} "
                    f"(limite {MAX_DISTORTION:g}); algunas celdas cambiaran de tamano.",
                )
            generator = PATTERN_REGISTRY[region.zone.kind]
            seed = region.zone.seed if region.zone.seed is not None else ctx.seed
            raw = generator.cells(region.region_uv, region.zone, np.random.default_rng(seed))
            finished = self._perforator.finish_cells(raw, region)
            if self._perforator.thin_rib_count(finished, region.zone):
                ctx.warn(
                    "NERVIO_DELGADO",
                    f"La zona {i + 1} ({region.zone.kind}) tiene celdas separadas por menos de "
                    f"{(region.zone.rib_width_mm or 0.0) - 0.1:.1f} mm.",
                )
            if region.patch is not None and finished:
                zone = region.zone
                relief = zone.finish == "relieve"
                perforations.append(
                    PatchCells(
                        region.patch,
                        tuple(finished),
                        float(zone.cell_size_mm or 8.0),
                        zone.finish,
                        zone.layer_mm,
                        zone.raise_mm,
                        tuple(self._perforator.relief_area(region)) if relief else (),
                    )
                )
                total_cells += len(finished)
            ctx.progress(0.6 * (i + 1) / max(len(regions), 1), f"Patron {region.zone.kind}")
        return perforations, total_cells, len(regions)

    def _compute(self, source, params, ctx):
        perforations, total_cells, zone_count = self._prepare(source, params, ctx)
        ctx.check_cancelled()
        ctx.progress(0.7, "Perforando el solido")
        mesh = self._perforator.perforate(source, perforations)
        ctx.progress(1.0, "Patrones terminados")
        return mesh, Metrics(), {"celdas": total_cells, "zonas": zone_count}

    def preview(self, source: Mesh, params: StageParams, ctx: ExecutionContext) -> Mesh:
        """Vista previa (RF-23): genera las celdas sobre la cara exterior sin perforar."""
        ctx.stage = self.name
        perforations, _, _ = self._prepare(source, params, ctx)
        return self._perforator.preview(source, perforations)


class ValidationStage(_BaseStage):
    name = StageName.VALIDATION

    def _compute(self, source, params, ctx):
        scan = ctx.scan if ctx.scan is not None else source
        check_params = ValidationParams(min_thickness_mm=float(params["grosor_minimo_mm"]))
        results = []
        for i, check in enumerate(CHECK_REGISTRY.values()):
            ctx.check_cancelled()
            ctx.progress(i / len(CHECK_REGISTRY), f"Comprobando {check.code}")
            results.append(check.evaluate(source, scan, check_params))
        details = {
            "comprobaciones": [
                {"codigo": r.code, "aprobada": r.passed is True, "detalle": r.detail}
                for r in results
            ],
            "aprobada": all(r.passed is True for r in results),
        }
        ctx.progress(1.0, "Validacion terminada")
        return source, Metrics(), details
