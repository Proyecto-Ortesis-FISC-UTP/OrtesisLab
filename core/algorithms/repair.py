"""Diagnostico y correccion de los fallos F-01 a F-12 (RF-06 a RF-09).

Casi todos los correctores delegan en filtros de PyMeshLab (`core.algorithms.meshlab`).
Solo se calculan con numpy las reglas propias de la especificacion: no finitos,
caras sin area, pieza principal, orientacion hacia la extremidad y el perimetro
en mm de los huecos.

Los correctores corren en el orden fijo de CU-02 (F-09, F-01, F-03, F-02, F-07,
F-08, F-10, F-04, F-05, F-12, F-11, F-06) y la pasada completa se repite hasta
que el diagnostico deja de cambiar, con un maximo de 3 pasadas. La malla es
inmutable: cada corrector devuelve una nueva.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Callable, Mapping, Protocol

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from core.algorithms import meshlab
from core.errors import AlgorithmError
from core.model.mesh import Mesh

MAX_PASSES = 3  # propuesta
INWARD_MAJORITY = 0.5  # fraccion de area hacia dentro que dispara F-06 (propuesta)
FAIRING_ITERATIONS = 40  # relajacion de los vertices nuevos de un hueco (propuesta)


class DefectCode(StrEnum):
    F01 = "F-01"  # vertices duplicados
    F02 = "F-02"  # caras con area casi nula
    F03 = "F-03"  # caras duplicadas
    F04 = "F-04"  # vertices o aristas sueltas
    F05 = "F-05"  # piezas separadas
    F06 = "F-06"  # normales erroneas
    F07 = "F-07"  # aristas compartidas por mas de dos caras
    F08 = "F-08"  # vertice con varios abanicos de caras
    F09 = "F-09"  # coordenadas o normales no finitas
    F10 = "F-10"  # contorno que se toca en un vertice
    F11 = "F-11"  # orientacion inconsistente
    F12 = "F-12"  # huecos en la superficie


@dataclass(frozen=True)
class Tolerances:
    merge_tolerance_mm: float = 0.001
    min_area_mm2: float = 1e-6
    max_hole_perimeter_mm: float = 30.0

    @classmethod
    def from_params(cls, params: Mapping[str, object]) -> "Tolerances":
        return cls(
            merge_tolerance_mm=float(params.get("tolerancia_fusion_mm", 0.001)),  # type: ignore[arg-type]
            min_area_mm2=float(params.get("area_minima_mm2", 1e-6)),  # type: ignore[arg-type]
            max_hole_perimeter_mm=float(params.get("max_perimetro_hueco", 30)),  # type: ignore[arg-type]
        )


@dataclass(frozen=True)
class Diagnosis:
    """Cuantos elementos presentan cada fallo."""

    counts: Mapping[str, int]


@dataclass
class RepairLog:
    """Lo que los correctores informan al reporte y a las advertencias de la etapa."""

    filled_holes: int = 0
    large_holes_mm: list[float] = field(default_factory=list)  # perimetros de los huecos sin rellenar
    discarded_pieces: int = 0
    passes: int = 0


class DefectFixer(Protocol):
    defect: DefectCode

    def detect(self, mesh: Mesh, tol: Tolerances) -> int: ...

    def fix(self, mesh: Mesh, tol: Tolerances, log: RepairLog | None = None) -> Mesh: ...


# ------------------------------------------------------------------ numpy
def _face_cross(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    a = vertices[faces[:, 0]]
    return np.cross(vertices[faces[:, 1]] - a, vertices[faces[:, 2]] - a)


def _face_areas(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    return 0.5 * np.linalg.norm(_face_cross(vertices, faces), axis=1)


def _used(mesh: Mesh) -> np.ndarray:
    used = np.zeros(len(mesh.vertices), dtype=bool)
    used[mesh.faces.reshape(-1)] = True
    return used


def _keep_vertices(mesh: Mesh, keep: np.ndarray, faces: np.ndarray | None = None) -> Mesh:
    """Conserva los vertices de `keep` y reindexa las caras (que solo deben usar vertices conservados)."""
    faces = mesh.faces if faces is None else faces
    remap = (np.cumsum(keep) - 1).astype(np.int32)
    return Mesh.create(mesh.vertices[keep], remap[faces])


def _boundary_edges(faces: np.ndarray, vertex_count: int) -> tuple[np.ndarray, np.ndarray]:
    """Aristas con una sola cara: pares de vertices (k, 2) y la cara de cada una."""
    if len(faces) == 0:
        return np.zeros((0, 2), dtype=np.int64), np.zeros(0, dtype=np.int64)
    edges = np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]])).astype(np.int64)
    low, high = edges.min(axis=1), edges.max(axis=1)
    keys = low * max(vertex_count, 1) + high
    _, first, counts = np.unique(keys, return_index=True, return_counts=True)
    once = first[counts == 1]
    return np.stack((low[once], high[once]), axis=1), once % len(faces)


def _vertex_labels(faces: np.ndarray, vertex_count: int) -> np.ndarray:
    """Etiqueta de componente de cada vertice, conectando los de una misma cara."""
    pairs = np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]]))
    graph = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(vertex_count, vertex_count))
    return connected_components(graph, directed=False)[1]


# ------------------------------------------------------------------- F-09
class NonFiniteFixer:
    defect = DefectCode.F09

    def detect(self, mesh: Mesh, tol: Tolerances) -> int:
        return int((~np.isfinite(mesh.vertices).all(axis=1)).sum())

    def fix(self, mesh: Mesh, tol: Tolerances, log: RepairLog | None = None) -> Mesh:
        finite = np.isfinite(mesh.vertices).all(axis=1)
        if finite.all():
            return mesh
        return _keep_vertices(mesh, finite, mesh.faces[finite[mesh.faces].all(axis=1)])


# --------------------------------------------- filtros de PyMeshLab (F-01, F-03, F-04, F-07, F-08, F-10, F-11)
class _MeshLabFixer:
    """Corrector que aplica filtros de PyMeshLab. `detect` cuenta lo que el filtro cambiaria."""

    defect: DefectCode
    filters: tuple[meshlab.Filter, ...] = ()

    def _filters(self, tol: Tolerances) -> tuple[meshlab.Filter, ...]:
        return self.filters

    def _measure(self, mesh: Mesh, tol: Tolerances) -> int:
        raise NotImplementedError

    def detect(self, mesh: Mesh, tol: Tolerances) -> int:
        return self._measure(mesh, tol) if len(mesh.faces) else 0

    def fix(self, mesh: Mesh, tol: Tolerances, log: RepairLog | None = None) -> Mesh:
        if len(mesh.faces) == 0 or self.detect(mesh, tol) == 0:
            return mesh
        return meshlab.apply(mesh, *self._filters(tol))


class DuplicateVerticesFixer(_MeshLabFixer):
    defect = DefectCode.F01

    def _filters(self, tol: Tolerances) -> tuple[meshlab.Filter, ...]:
        threshold = meshlab.pure_value(max(tol.merge_tolerance_mm, 0.0))
        return (("meshing_merge_close_vertices", {"threshold": threshold}),)

    def _measure(self, mesh: Mesh, tol: Tolerances) -> int:
        # El filtro tambien descarta vertices sueltos (F-04); solo cuentan los que una cara usa.
        fixed = meshlab.apply(mesh, *self._filters(tol))
        return max(int(_used(mesh).sum()) - int(_used(fixed).sum()), 0) if len(fixed.faces) else 0


class DuplicateFacesFixer(_MeshLabFixer):
    defect = DefectCode.F03
    filters = (("meshing_remove_duplicate_faces", {}),)

    def _measure(self, mesh: Mesh, tol: Tolerances) -> int:
        return max(len(mesh.faces) - len(meshlab.apply(mesh, *self.filters).faces), 0)


class NonManifoldEdgesFixer:
    """Arista con mas de dos caras: se conservan las 2 de mayor area y se eliminan las demas.

    PyMeshLab solo ofrece quitar todas las caras de la arista, que deja un hueco; la regla de la
    especificacion es corta en numpy.
    """

    defect = DefectCode.F07

    @staticmethod
    def _excess_faces(mesh: Mesh) -> tuple[int, np.ndarray]:
        faces = mesh.faces.astype(np.int64)
        edges = np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
        keys = edges.min(axis=1) * max(len(mesh.vertices), 1) + edges.max(axis=1)
        owner = np.tile(np.arange(len(faces)), 3)
        area = _face_areas(mesh.vertices, faces)[owner]
        order = np.lexsort((owner, -area, keys))  # por arista, de mayor a menor area
        sorted_keys = keys[order]
        _, start, counts = np.unique(sorted_keys, return_index=True, return_counts=True)
        rank = np.arange(len(order)) - np.repeat(start, counts)
        remove = np.zeros(len(faces), dtype=bool)
        remove[owner[order][rank >= 2]] = True
        return int((counts > 2).sum()), remove

    def detect(self, mesh: Mesh, tol: Tolerances) -> int:
        return self._excess_faces(mesh)[0] if len(mesh.faces) else 0

    def fix(self, mesh: Mesh, tol: Tolerances, log: RepairLog | None = None) -> Mesh:
        if len(mesh.faces) == 0:
            return mesh
        _, remove = self._excess_faces(mesh)
        return mesh if not remove.any() else Mesh.create(mesh.vertices, mesh.faces[~remove])


def _pinched_vertices(mesh: Mesh) -> int:
    """Vertices con mas de 2 aristas de borde: el contorno se toca en ellos (F-10)."""
    edges, _ = _boundary_edges(mesh.faces, len(mesh.vertices))
    if len(edges) == 0:
        return 0
    return int((np.bincount(edges.reshape(-1), minlength=len(mesh.vertices)) > 2).sum())


class NonManifoldVerticesFixer(_MeshLabFixer):
    """Vertices con varios abanicos (F-08). PyMeshLab los separa todos, tambien los de F-10."""

    defect = DefectCode.F08
    filters = (("meshing_repair_non_manifold_vertices", {"vertdispratio": 0}),)

    def _measure(self, mesh: Mesh, tol: Tolerances) -> int:
        total = int(meshlab.measures(mesh)["non_two_manifold_vertices"])
        return max(total - _pinched_vertices(mesh), 0)

    def fix(self, mesh: Mesh, tol: Tolerances, log: RepairLog | None = None) -> Mesh:
        if len(mesh.faces) == 0 or int(meshlab.measures(mesh)["non_two_manifold_vertices"]) == 0:
            return mesh
        return meshlab.apply(mesh, *self.filters)


class PinchedBoundaryFixer(NonManifoldVerticesFixer):
    defect = DefectCode.F10

    def _measure(self, mesh: Mesh, tol: Tolerances) -> int:
        return _pinched_vertices(mesh)


class LooseElementsFixer(_MeshLabFixer):
    defect = DefectCode.F04
    filters = (("meshing_remove_unreferenced_vertices", {}),)

    def _measure(self, mesh: Mesh, tol: Tolerances) -> int:
        return int((~_used(mesh)).sum())


class InconsistentOrientationFixer(_MeshLabFixer):
    defect = DefectCode.F11
    filters = (("meshing_re_orient_faces_coherently", {}),)

    def _measure(self, mesh: Mesh, tol: Tolerances) -> int:
        """Aristas recorridas dos veces en el mismo sentido por dos caras vecinas."""
        faces = mesh.faces.astype(np.int64)
        directed = np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
        keys = directed[:, 0] * max(len(mesh.vertices), 1) + directed[:, 1]
        return int((np.unique(keys, return_counts=True)[1] > 1).sum())

    def fix(self, mesh: Mesh, tol: Tolerances, log: RepairLog | None = None) -> Mesh:
        if len(mesh.faces) == 0 or self.detect(mesh, tol) == 0:
            return mesh
        try:
            return meshlab.apply(mesh, *self.filters)
        except meshlab.filter_error():
            return mesh  # aun hay aristas no-manifold: otra pasada lo reintenta tras corregirlas


# ------------------------------------------------------------------- F-02
class DegenerateFacesFixer:
    defect = DefectCode.F02

    @staticmethod
    def _bad(mesh: Mesh, tol: Tolerances) -> np.ndarray:
        f = mesh.faces
        repeated = (f[:, 0] == f[:, 1]) | (f[:, 1] == f[:, 2]) | (f[:, 2] == f[:, 0])
        return repeated | (_face_areas(mesh.vertices, f) < tol.min_area_mm2)

    def detect(self, mesh: Mesh, tol: Tolerances) -> int:
        return int(self._bad(mesh, tol).sum())

    def fix(self, mesh: Mesh, tol: Tolerances, log: RepairLog | None = None) -> Mesh:
        bad = self._bad(mesh, tol)
        return mesh if not bad.any() else Mesh.create(mesh.vertices, mesh.faces[~bad])


# ------------------------------------------------------------------- F-05
class DetachedPiecesFixer:
    """Conserva la pieza de mayor area y descarta las demas."""

    defect = DefectCode.F05

    @staticmethod
    def _face_labels(mesh: Mesh) -> np.ndarray:
        return _vertex_labels(mesh.faces, len(mesh.vertices))[mesh.faces[:, 0]]

    def detect(self, mesh: Mesh, tol: Tolerances) -> int:
        if len(mesh.faces) == 0:
            return 0
        return len(np.unique(self._face_labels(mesh))) - 1

    def fix(self, mesh: Mesh, tol: Tolerances, log: RepairLog | None = None) -> Mesh:
        if len(mesh.faces) == 0:
            return mesh
        labels = self._face_labels(mesh)
        unique, inverse = np.unique(labels, return_inverse=True)
        if len(unique) <= 1:
            return mesh
        area = np.bincount(inverse, weights=_face_areas(mesh.vertices, mesh.faces), minlength=len(unique))
        if log is not None:
            log.discarded_pieces += len(unique) - 1
        return Mesh.create(mesh.vertices, mesh.faces[inverse == int(np.argmax(area))])


# ------------------------------------------------------------------- F-06
def _inward_fraction(mesh: Mesh) -> tuple[np.ndarray, float]:
    """Caras cuya normal apunta hacia el eje principal y su fraccion del area total."""
    if len(mesh.faces) == 0:
        return np.zeros(0, dtype=bool), 0.0
    vertices = mesh.vertices[_used(mesh)]
    center = vertices.mean(axis=0)
    _, vectors = np.linalg.eigh(np.cov((vertices - center).T))
    axis = vectors[:, -1]
    cross = _face_cross(mesh.vertices, mesh.faces)
    area = 0.5 * np.linalg.norm(cross, axis=1)
    offset = mesh.vertices[mesh.faces].mean(axis=1) - center
    radial = offset - np.outer(offset @ axis, axis)
    inward = ((cross * radial).sum(axis=1) < 0) & (area > 0)
    total = float(area.sum())
    return inward, float(area[inward].sum() / total) if total > 0 else 0.0


class WrongNormalsFixer:
    defect = DefectCode.F06

    def detect(self, mesh: Mesh, tol: Tolerances) -> int:
        inward, fraction = _inward_fraction(mesh)
        return int(inward.sum()) if fraction > INWARD_MAJORITY else 0

    def fix(self, mesh: Mesh, tol: Tolerances, log: RepairLog | None = None) -> Mesh:
        if _inward_fraction(mesh)[1] <= INWARD_MAJORITY:
            return mesh
        return Mesh.create(mesh.vertices, mesh.faces[:, [0, 2, 1]])


# ------------------------------------------------------------------- F-12
@dataclass(frozen=True)
class _Hole:
    perimeter_mm: float
    edge_count: int
    faces: np.ndarray  # caras que tocan el borde del hueco


def _boundary_loops(mesh: Mesh) -> list[_Hole]:
    """Lazos de borde con su perimetro en mm, su cantidad de aristas y las caras que los tocan."""
    edges, faces = _boundary_edges(mesh.faces, len(mesh.vertices))
    if len(edges) == 0:
        return []
    vertices, inverse = np.unique(edges.reshape(-1), return_inverse=True)
    local = inverse.reshape(-1, 2)
    graph = coo_matrix((np.ones(len(local)), (local[:, 0], local[:, 1])), shape=(len(vertices),) * 2)
    count, label = connected_components(graph, directed=False)
    edge_label = label[local[:, 0]]
    length = np.linalg.norm(mesh.vertices[edges[:, 0]] - mesh.vertices[edges[:, 1]], axis=1)
    perimeter = np.bincount(edge_label, weights=length, minlength=count)
    edge_count = np.bincount(edge_label, minlength=count)
    return [_Hole(float(perimeter[c]), int(edge_count[c]), np.unique(faces[edge_label == c])) for c in range(count)]


def open_contours_mm(mesh: Mesh) -> list[float]:
    """Perimetros de los contornos abiertos, del mayor al menor. Es informativo: no es un fallo F-01 a F-12."""
    return sorted((loop.perimeter_mm for loop in _boundary_loops(mesh)), reverse=True)


def _inner_holes(mesh: Mesh) -> list[_Hole]:
    """Todos los lazos menos el de mayor perimetro, que es el contorno exterior y no se rellena."""
    loops = _boundary_loops(mesh)
    if len(loops) <= 1:
        return []
    outer = max(range(len(loops)), key=lambda k: loops[k].perimeter_mm)
    return [loop for k, loop in enumerate(loops) if k != outer]


def _relax(vertices: np.ndarray, faces: np.ndarray, free: np.ndarray, iterations: int) -> np.ndarray:
    """Promedio con los vecinos solo en los vertices `free`; los demas quedan fijos (Jacobi)."""
    n = len(vertices)
    pairs = np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
    adjacency = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(n, n)).tocsr()
    adjacency = (adjacency + adjacency.T).tocsr()
    adjacency.data[:] = 1.0
    degree = np.asarray(adjacency.sum(axis=1)).ravel()
    out = vertices.copy()
    for _ in range(iterations):
        mean = (adjacency @ out) / np.maximum(degree, 1.0)[:, None]
        out[free] = mean[free]
    return out


class HoleFiller:
    defect = DefectCode.F12

    def detect(self, mesh: Mesh, tol: Tolerances) -> int:
        return len(_inner_holes(mesh)) if len(mesh.faces) else 0

    def fix(self, mesh: Mesh, tol: Tolerances, log: RepairLog | None = None) -> Mesh:
        if len(mesh.faces) == 0:
            return mesh
        holes = _inner_holes(mesh)
        limit = tol.max_hole_perimeter_mm
        eligible = [h for h in holes if limit > 0 and h.perimeter_mm < limit]
        if log is not None:
            log.large_holes_mm = [h.perimeter_mm for h in holes if limit > 0 and h.perimeter_mm >= limit]
        if not eligible:
            return mesh
        marked = np.zeros(len(mesh.faces))
        for hole in eligible:
            marked[hole.faces] = 1.0
        edge_length = float(np.mean([h.perimeter_mm / h.edge_count for h in eligible]))
        diagonal = float(np.linalg.norm(mesh.vertices.max(axis=0) - mesh.vertices.min(axis=0)))
        ms = meshlab.new_set(mesh.vertices, mesh.faces, face_scalar=marked)
        ms.compute_selection_by_condition_per_face(condselect="fq > 0.5")
        ms.meshing_close_holes(
            maxholesize=max(h.edge_count for h in eligible) + 1,  # MeshLab cierra los lazos de menos de N aristas
            selected=True,
            newfaceselected=False,
            selfintersection=False,
            refinehole=True,
            refineholeedgelen=meshlab.percentage(100.0 * edge_length / max(diagonal, 1e-9)),
        )
        vertices, faces = meshlab.arrays(ms)
        original = len(mesh.vertices)
        if len(faces) <= len(mesh.faces) or not np.array_equal(vertices[:original], mesh.vertices):
            return mesh  # el filtro no anadio caras o reordeno vertices: no se arriesga la malla
        free = np.zeros(len(vertices), dtype=bool)
        free[original:] = True  # solo los vertices nuevos; el anillo del hueco queda fijo
        if free.any():
            vertices = _relax(vertices, faces, free, FAIRING_ITERATIONS)
        if log is not None:
            log.filled_holes += len(eligible)
        return Mesh.create(vertices, faces)


# El orden de insercion es el orden fijo de correccion de CU-02.
FIXER_REGISTRY: dict[DefectCode, DefectFixer] = {
    fixer.defect: fixer
    for fixer in (
        NonFiniteFixer(),
        DuplicateVerticesFixer(),
        DuplicateFacesFixer(),
        DegenerateFacesFixer(),
        NonManifoldEdgesFixer(),
        NonManifoldVerticesFixer(),
        PinchedBoundaryFixer(),
        LooseElementsFixer(),
        DetachedPiecesFixer(),
        HoleFiller(),
        InconsistentOrientationFixer(),
        WrongNormalsFixer(),
    )
}


def diagnose(mesh: Mesh, tol: Tolerances) -> Diagnosis:
    """Cuenta los fallos F-01 a F-12 sin corregir (RF-06)."""
    non_finite = FIXER_REGISTRY[DefectCode.F09].detect(mesh, tol)
    # Las demas medidas no admiten coordenadas no finitas: se calculan sobre la malla sin ellas.
    clean = mesh if non_finite == 0 else FIXER_REGISTRY[DefectCode.F09].fix(mesh, tol)
    counts = {
        code.value: non_finite if code is DefectCode.F09 else FIXER_REGISTRY[code].detect(clean, tol)
        for code in sorted(DefectCode)
    }
    return Diagnosis(counts)


@dataclass(frozen=True)
class RepairOutcome:
    mesh: Mesh
    before: Diagnosis
    after: Diagnosis
    log: RepairLog


def repair(
    mesh: Mesh,
    tol: Tolerances,
    active: set[str],
    *,
    check_cancelled: Callable[[], None] = lambda: None,
    progress: Callable[[float, str], None] = lambda fraction, message: None,
) -> RepairOutcome:
    """Bucle principal de la reparacion: correctores activos en orden fijo, hasta 3 pasadas."""
    log = RepairLog()
    before = diagnose(mesh, tol)
    previous = before
    fixers = [fixer for code, fixer in FIXER_REGISTRY.items() if code.value in active]
    total_steps = max(MAX_PASSES * len(fixers), 1)
    for pass_number in range(MAX_PASSES):
        log.passes = pass_number + 1
        for step, fixer in enumerate(fixers):
            check_cancelled()
            progress((pass_number * len(fixers) + step) / total_steps, f"Corrigiendo {fixer.defect.value}")
            mesh = fixer.fix(mesh, tol, log)
        current = diagnose(mesh, tol)
        pending = any(current.counts[code] for code in active if code in current.counts)
        if not pending or current.counts == previous.counts:
            break
        previous = current
    if len(mesh.faces) == 0:
        raise AlgorithmError(
            "La reparacion elimino todas las caras de la malla.",
            stage="reparacion",
            cause="la malla quedo vacia tras corregir los fallos",
            action="Revisa el escaneo o relaja las tolerancias de reparacion.",
        )
    used = _used(mesh)
    if not used.all():  # al final de cada etapa se quitan los vertices sin caras
        mesh = _keep_vertices(mesh, used)
    return RepairOutcome(mesh, before, diagnose(mesh, tol), log)
