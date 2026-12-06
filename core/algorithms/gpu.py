"""Kernels CUDA del suavizado y de la consulta de superficie (NVIDIA Warp).

Los vertices se suben una vez al abrir una `DeviceSmoothing`, todas las iteraciones
corren en la GPU y solo se bajan al cerrar la fase. Cada kernel escribe un vertice
y recorre sus vecinos en orden, sin atomicos: dos corridas en la misma GPU dan los
mismos bits. El calculo es float32 (los limites de RNF-02 son de decimas de mm).

Este modulo no usa `from __future__ import annotations`: Warp lee las anotaciones
de los kernels como tipos reales.
"""

import logging
from functools import lru_cache

import numpy as np
import warp as wp

from core.errors import AlgorithmError

log = logging.getLogger("ortesislab.gpu")

SCHEMES = {"uniforme": 0, "distancia": 1, "cotangente": 2}
EPS = 1.0e-6

# Lo que hoy lanza kernels Warp. El resto del calculo pesado no tiene ruta en GPU.
_ON_GPU = (
    "suavizado (Laplaciano, Taubin y HC) y consulta de superficie "
    "(BVH de la proteccion de cara interna y del engrosado)"
)
_ON_CPU = "patronado, reparacion, contorno, relleno, remallado y booleanas (manifold3d, PyMeshLab y SciPy)"
_reported = False


def report_gpu_capability() -> None:
    """Una linea: si hay GPU CUDA y que parte del calculo pesado la usa. No lanza."""
    global _reported
    if _reported:
        return
    _reported = True
    try:
        wp.config.quiet = True
        wp.init()
        if wp.get_cuda_device_count() == 0:
            log.warning(
                "GPU CUDA no habilitada (Warp no encontro ningun dispositivo). "
                "No pueden correr: %s. En CPU: %s.",
                _ON_GPU,
                _ON_CPU,
            )
            return
        device = wp.get_cuda_device()
        log.info(
            "GPU CUDA habilitada (%s, %s). La usan: %s. En CPU: %s.",
            device.alias,
            device.name,
            _ON_GPU,
            _ON_CPU,
        )
    except Exception as exc:  # el trabajador debe seguir aunque el runtime CUDA falle al arrancar
        log.warning(
            "No se pudo comprobar la GPU (%s). Queda sin confirmar: %s. En CPU: %s.",
            exc,
            _ON_GPU,
            _ON_CPU,
        )


@lru_cache(maxsize=1)
def cuda_device() -> str:
    """Primer dispositivo CUDA; sin GPU NVIDIA el suavizado no corre."""
    wp.config.quiet = True
    wp.init()
    if wp.get_cuda_device_count() == 0:
        report_gpu_capability()
        raise AlgorithmError(
            "El suavizado necesita una GPU NVIDIA con CUDA.",
            stage=None,
            cause="Warp no encontro ningun dispositivo CUDA",
            action="Instala el driver de NVIDIA o ejecuta en un equipo con GPU.",
        )
    report_gpu_capability()
    return "cuda:0"


def _vec3_array(values: np.ndarray, device: str) -> "wp.array":
    return wp.array(np.ascontiguousarray(values, dtype=np.float32), dtype=wp.vec3, device=device)


def _int_array(values: np.ndarray, device: str) -> "wp.array":
    return wp.array(np.ascontiguousarray(values, dtype=np.int32), dtype=wp.int32, device=device)


# ----------------------------------------------------------------- kernels
@wp.func
def edge_weight(
    scheme: int,
    p: wp.vec3,
    q: wp.vec3,
    e: int,
    pos: wp.array(dtype=wp.vec3),
    opp_off: wp.array(dtype=wp.int32),
    opps: wp.array(dtype=wp.int32),
) -> float:
    w = float(1.0)
    if scheme == 1:  # distancia
        w = 1.0 / wp.max(wp.length(p - q), 1.0e-6)
    if scheme == 2:  # cotangente: mitad de la suma de cotangentes opuestas, sin negativos
        cot = float(0.0)
        for k in range(opp_off[e], opp_off[e + 1]):
            o = pos[opps[k]]
            u = p - o
            v = q - o
            cot += 0.5 * wp.dot(u, v) / wp.max(wp.length(wp.cross(u, v)), 1.0e-6)
        w = wp.max(cot, 0.0)
    return w


@wp.kernel
def laplacian_kernel(
    src: wp.array(dtype=wp.vec3),
    dst: wp.array(dtype=wp.vec3),
    fixed: wp.array(dtype=wp.int32),
    offsets: wp.array(dtype=wp.int32),
    nbrs: wp.array(dtype=wp.int32),
    opp_off: wp.array(dtype=wp.int32),
    opps: wp.array(dtype=wp.int32),
    scheme: int,
    lam: float,
):
    i = wp.tid()
    p = src[i]
    out = p
    if fixed[i] == 0:
        total = float(0.0)
        acc = wp.vec3(0.0, 0.0, 0.0)
        for e in range(offsets[i], offsets[i + 1]):
            w = edge_weight(scheme, p, src[nbrs[e]], e, src, opp_off, opps)
            total += w
            acc += w * src[nbrs[e]]
        if total > 0.0:
            out = p + lam * (acc / total - p)
    dst[i] = out


@wp.kernel
def hc_prepare_kernel(
    src: wp.array(dtype=wp.vec3),
    origin: wp.array(dtype=wp.vec3),
    offsets: wp.array(dtype=wp.int32),
    nbrs: wp.array(dtype=wp.int32),
    alpha: float,
    mean: wp.array(dtype=wp.vec3),
    diff: wp.array(dtype=wp.vec3),
):
    i = wp.tid()
    deg = offsets[i + 1] - offsets[i]
    p = src[i]
    if deg > 0:
        acc = wp.vec3(0.0, 0.0, 0.0)
        for e in range(offsets[i], offsets[i + 1]):
            acc += src[nbrs[e]]
        p = acc / float(deg)
    mean[i] = p
    diff[i] = p - (alpha * origin[i] + (1.0 - alpha) * src[i])


@wp.kernel
def hc_finish_kernel(
    src: wp.array(dtype=wp.vec3),
    mean: wp.array(dtype=wp.vec3),
    diff: wp.array(dtype=wp.vec3),
    fixed: wp.array(dtype=wp.int32),
    offsets: wp.array(dtype=wp.int32),
    nbrs: wp.array(dtype=wp.int32),
    beta: float,
    dst: wp.array(dtype=wp.vec3),
):
    i = wp.tid()
    deg = offsets[i + 1] - offsets[i]
    out = src[i]
    if fixed[i] == 0 and deg > 0:
        acc = wp.vec3(0.0, 0.0, 0.0)
        for e in range(offsets[i], offsets[i + 1]):
            acc += diff[nbrs[e]]
        out = mean[i] - (beta * diff[i] + (1.0 - beta) * acc / float(deg))
    dst[i] = out


@wp.kernel
def guard_kernel(
    mesh: wp.uint64,
    ids: wp.array(dtype=wp.int32),
    pos: wp.array(dtype=wp.vec3),
    max_dist: float,
    tolerance: float,
):
    t = wp.tid()
    i = ids[t]
    p = pos[i]
    q = wp.mesh_query_point_no_sign(mesh, p, max_dist)
    if q.result:
        c = wp.mesh_eval_position(mesh, q.face, q.u, q.v)
        n = wp.mesh_eval_face_normal(mesh, q.face)
        if wp.dot(p - c, n) < -tolerance:
            pos[i] = c - tolerance * n


@wp.kernel
def project_kernel(
    mesh: wp.uint64,
    points: wp.array(dtype=wp.vec3),
    max_dist: float,
    closest: wp.array(dtype=wp.vec3),
    distance: wp.array(dtype=float),
    normal: wp.array(dtype=wp.vec3),
):
    t = wp.tid()
    p = points[t]
    q = wp.mesh_query_point_no_sign(mesh, p, max_dist)
    closest[t] = p
    distance[t] = max_dist
    if q.result:
        c = wp.mesh_eval_position(mesh, q.face, q.u, q.v)
        closest[t] = c
        distance[t] = wp.length(p - c)
        normal[t] = wp.mesh_eval_face_normal(mesh, q.face)


# --------------------------------------------------------------- superficie
class Surface:
    """Superficie triangulada fija con su BVH, construido una vez."""

    def __init__(self, vertices: np.ndarray, faces: np.ndarray) -> None:
        if len(faces) == 0:
            raise ValueError("La referencia necesita al menos una cara")
        self.device = cuda_device()
        self._points = _vec3_array(vertices, self.device)
        self._indices = _int_array(np.asarray(faces).reshape(-1), self.device)
        self._mesh = wp.Mesh(points=self._points, indices=self._indices)
        used = np.asarray(vertices, dtype=np.float64)[np.unique(faces)]
        self._low, self._high = used.min(axis=0), used.max(axis=0)

    @property
    def id(self) -> "wp.uint64":
        return self._mesh.id

    def max_distance(self, points: np.ndarray | None = None) -> float:
        """Cota de la busqueda: la diagonal de la caja que cubre la superficie y los puntos."""
        low, high = self._low, self._high
        if points is not None and len(points):
            low, high = np.minimum(low, points.min(axis=0)), np.maximum(high, points.max(axis=0))
        return float(2.0 * np.linalg.norm(high - low) + 1.0)

    def project(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(punto mas cercano, distancia sin signo, normal de la cara del punto)."""
        count = len(points)
        closest = wp.zeros(count, dtype=wp.vec3, device=self.device)
        distance = wp.zeros(count, dtype=float, device=self.device)
        normal = wp.zeros(count, dtype=wp.vec3, device=self.device)
        wp.launch(
            project_kernel,
            dim=count,
            inputs=[self.id, _vec3_array(points, self.device), self.max_distance(points)],
            outputs=[closest, distance, normal],
            device=self.device,
        )
        return (
            closest.numpy().astype(np.float64),
            distance.numpy().astype(np.float64),
            normal.numpy().astype(np.float64),
        )


class InnerGuard:
    """Ids de los vertices protegidos en la GPU y la superficie contra la que se comparan."""

    def __init__(self, surface: Surface, protected_ids: np.ndarray, tolerance: float = 0.0) -> None:
        self.surface = surface
        self.count = len(protected_ids)
        self.ids = _int_array(protected_ids, surface.device)
        self.tolerance = float(tolerance)


# ----------------------------------------------------------------- sesion
class DeviceSmoothing:
    """Vertices y topologia de una fase en la GPU; cada metodo lanza kernels sin bajar datos."""

    def __init__(self, vertices: np.ndarray, topology, fixed: np.ndarray) -> None:
        self.device = cuda_device()
        count = len(vertices)
        self._count = count
        self._pos = _vec3_array(vertices, self.device)
        self._tmp = wp.zeros(count, dtype=wp.vec3, device=self.device)
        self._origin = wp.zeros(count, dtype=wp.vec3, device=self.device)
        self._mean = wp.zeros(count, dtype=wp.vec3, device=self.device)
        self._diff = wp.zeros(count, dtype=wp.vec3, device=self.device)
        self._fixed = _int_array(np.asarray(fixed, dtype=np.int32), self.device)
        self._offsets = _int_array(topology.offsets, self.device)
        self._nbrs = _int_array(topology.neighbours, self.device)
        self._opp_off = _int_array(topology.opposite_offsets, self.device)
        self._opps = _int_array(topology.opposites, self.device)
        self._max_guard = 0.0

    def begin_pass(self) -> None:
        """Fija la posicion de partida de la pasada (el `origin` de HC)."""
        wp.copy(self._origin, self._pos)

    def laplace(self, lam: float, scheme: str) -> None:
        """v <- v + lam * laplaciano(v); los vertices fijos no se mueven."""
        wp.launch(
            laplacian_kernel,
            dim=self._count,
            inputs=[
                self._pos, self._tmp, self._fixed, self._offsets, self._nbrs,
                self._opp_off, self._opps, SCHEMES[scheme], float(lam),
            ],
            device=self.device,
        )  # fmt: skip
        self._pos, self._tmp = self._tmp, self._pos

    def hc(self, alpha: float, beta: float) -> None:
        wp.launch(
            hc_prepare_kernel,
            dim=self._count,
            inputs=[self._pos, self._origin, self._offsets, self._nbrs, float(alpha)],
            outputs=[self._mean, self._diff],
            device=self.device,
        )
        wp.launch(
            hc_finish_kernel,
            dim=self._count,
            inputs=[
                self._pos, self._mean, self._diff, self._fixed, self._offsets, self._nbrs,
                float(beta), self._tmp,
            ],
            device=self.device,
        )  # fmt: skip
        self._pos, self._tmp = self._tmp, self._pos

    def protect(self, guard: InnerGuard) -> None:
        """Devuelve a la referencia los vertices protegidos que quedaron del lado de adentro."""
        if guard.count == 0:
            return
        wp.launch(
            guard_kernel,
            dim=guard.count,
            inputs=[guard.surface.id, guard.ids, self._pos, self._guard_distance(guard), guard.tolerance],
            device=self.device,
        )

    def _guard_distance(self, guard: InnerGuard) -> float:
        # Los vertices solo se alejan unas decimas de mm; cuatro diagonales sobran.
        if self._max_guard == 0.0:
            self._max_guard = 2.0 * guard.surface.max_distance()
        return self._max_guard

    def synchronize(self) -> None:
        wp.synchronize_device(self.device)

    def download(self) -> np.ndarray:
        self.synchronize()
        return self._pos.numpy().astype(np.float64)
