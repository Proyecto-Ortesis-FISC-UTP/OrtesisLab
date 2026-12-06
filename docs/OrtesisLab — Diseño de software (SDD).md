# OrtesisLab — Diseño de software (SDD)

Nov 27, 2026 · @Mateo

## 1. Introducción

Este documento baja la arquitectura del [SAD](https://claude.ai/artifact/UujJRKZzKbu9jQXoJsREV2) a módulos, clases, firmas, estados y manejo de errores, siguiendo IEEE 1016-2009. Es la guía directa para programar la versión 1 (los 22 requisitos Must).

### 1.1 Alcance

Cubre el núcleo geométrico, el servidor local, la interfaz web y la CLI. El cálculo de cada algoritmo está en la [especificación de algoritmos](https://claude.ai/artifact/DFWJvqfiXRYDuabzM59Fp7) y cada ruta HTTP en la [especificación de API](https://claude.ai/artifact/RhN7mnQy4mGLkcnZvXLjqC); aquí solo se nombran.

### 1.2 Documentos relacionados

| Documento | Qué aporta a este diseño |
| --- | --- |
| Propuesta de software | RF-01 a RF-37, RNF-01 a RNF-14, modelo de datos (sección 7) y esquema JSON (7.3) |
| [SRS](https://claude.ai/artifact/Y38wFxAuTwQh3SrBEgBC4x) | Requisitos de interfaz IU, IH, IS e IC |
| [Especificación de casos de uso](https://claude.ai/artifact/DDk6aenG4AxY1bPf8mshxr) | Flujos, diagramas de secuencia y reglas RN-01 a RN-14 |
| SAD | Contenedores, procesos, estructura del repositorio y ADR-01 a ADR-09 |

### 1.3 Puntos de vista de IEEE 1016

| Punto de vista | Sección |
| --- | --- |
| Composición | 2. Descomposición en módulos |
| Lógico | 3. Diagrama de clases y 4. Interfaces y firmas |
| Dinámica de estados | 5. Estados |
| Información | 6. Datos internos y caché |
| Interacción | 7. Manejo de errores |
| Interfaz de usuario | 8. Interfaz web |

### 1.4 Convenciones

- Todo el código va en inglés: módulos, carpetas, clases, funciones, métodos y variables (`core.algorithms.smoothing`, `SmoothingStage`, `check_cancelled()`).
- Excepción: lo que viaja como JSON conserva los nombres en español del esquema 7.3 y de la especificación de API. Eso incluye las claves del `.ortesis.json` (`grosor_mm`), los campos de peticiones y respuestas, los valores de etapa (`suavizado_previo`) y los códigos de error (`STL_NO_BINARIO`). `OrthosisConfig` expone esas claves tal cual.
- Longitudes en mm, áreas en mm², ángulos en grados.
- Firmas en Python 3.11 con anotaciones de tipo; las de la interfaz, en TypeScript.
- *(propuesta)* marca un valor o decisión que se confirmará en la fase 1.

## 2. Descomposición en módulos

Cada paquete del repositorio (SAD, sección 7) se divide en módulos con una sola responsabilidad. Las dependencias apuntan siempre hacia `core`, y solo `core.algorithms` importa PyMeshLab, trimesh o manifold3d.

### 2.1 Núcleo geométrico (`core`)

| Módulo | Responsabilidad | Clases principales | RF |
| --- | --- | --- | --- |
| `core.model` | Malla en memoria, configuración de la ortesis, líneas y zonas | `Mesh`, `OrthosisConfig`, `Line`, `Zone` | RF-29 |
| `core.io` | Leer y escribir STL binario con numpy; calcular la huella SHA-256 | `StlReader`, `StlWriter` | RF-01, RF-27 |
| `core.stages` | Interfaz común de etapa, cadena de seis etapas y contexto de ejecución | `Stage`, `Pipeline`, `ExecutionContext`, `StageResult` | RF-31, RF-32, RF-33 |
| `core.algorithms.repair` | Diagnóstico y corrección de F-01 a F-12 en orden fijo | `Diagnosis`, `DefectFixer` y sus 12 implementaciones | RF-06 a RF-09 |
| `core.algorithms.contour` | Línea de recorte suave (suavizador de Whittaker con restricción unilateral) y corte de la malla por ella | `ContourTrimmer`, `TrimLine` | RF-35 |
| `core.algorithms.fairing` | Eliminar y rellenar zonas: selección geodésica, fairing biarmónico sobre los vértices de la zona y conversión en recorte extra de las que tocan el contorno | `ZoneFiller`, `FillZone`, `biharmonic_fairing` | RF-36 |
| `core.algorithms.mesh_ops` | Operaciones básicas compartidas: aristas, áreas, normales, piezas, lazos de borde, distancia geodésica y punto más cercano | funciones | — |
| `core.algorithms.smoothing` | Pasadas de suavizado, protección de la cara interna con tolerancia y remallado isotrópico previo | `Smoother`, `LaplacianSmoother`, `TaubinSmoother`, `HCSmoother`, `InnerFaceGuard`, `isotropic_remesh` | RF-14 a RF-17, RF-37 |
| `core.algorithms.thickening` | Holgura, desplazamiento exterior, pared lateral, autointersecciones y redondeo de borde | `Offsetter`, `SelfIntersectionFixer`, `EdgeRounder` | RF-10 a RF-13 |
| `core.algorithms.patterns` | Proyectar líneas, formar zonas, generar celdas y perforar | `LineProjector`, `ZoneBuilder`, `PatternGenerator` y sus 5 implementaciones | RF-20 a RF-24 |
| `core.algorithms.validation` | Las cinco comprobaciones finales | `Check` y sus implementaciones | RF-25, RF-26 |
| `core.metrics` | Desviación, volumen, grosor y reporte de la sesión | `Metrics`, `Report` | RF-09, RF-18 |
| `core.errors` | Jerarquía de excepciones del núcleo | `OrthosisError` y derivadas | RNF-08 |

Las etapas concretas (`RepairStage`, `SmoothingStage`, `ThickeningStage`, `PatternStage`, `ValidationStage`) viven en `core.stages` y delegan el cálculo en `core.algorithms`. `RepairStage` corre en orden los correctores F-01 a F-12, `ContourTrimmer` y un `ZoneFiller` por cada zona de relleno (especificación de algoritmos, 2.7).

### 2.2 Servidor local (`server`)

| Módulo | Componente del SAD | Clases principales | RF / RNF |
| --- | --- | --- | --- |
| `server.api` | Rutas de API | Routers FastAPI y modelos pydantic de petición y respuesta | Todas las rutas |
| `server.guard` | Guardia de seguridad | `Guard` (dependencia de FastAPI) | RNF-10 |
| `server.service` | Servicio de ortesis | `OrthosisService` | RF-29 a RF-32 |
| `server.orchestrator` | Orquestador | `Orchestrator`, `ResultCache` | RF-32 |
| `server.tasks` | Gestor de tareas | `TaskManager`, `Task`, `worker.main` | RF-33 |
| `server.events` | Publicador de eventos | `EventPublisher` | RF-33 |
| `server.config_store` | Repositorio de configuración | `ConfigStore` | RF-29, RF-30 |
| `server.files` | Acceso a archivos | `FileAccess`, `TempFolder` | RNF-09 |
| `server.startup` | Arranque (vista física) | `main()`: puerto, token, servidor y navegador | RNF-11 |

### 2.3 Interfaz web (`web`)

| Carpeta | Componente del SAD | Piezas principales | RF |
| --- | --- | --- | --- |
| `web/src/api` | Cliente de API | `apiClient`, `eventClient`, tipos generados del OpenAPI | — |
| `web/src/state` | Almacén de estado | `orthosisStore` | — |
| `web/src/viewer` | Visor 3D | `Viewer`, `ComparisonLayer`, `DeviationMap`, `meshWorker` (*Web Worker*) | RF-02 a RF-05 |
| `web/src/repair` | Herramientas de rectificación | `TrimLineLayer`, `FillZoneTool`, `FillZoneList` | RF-35, RF-36 |
| `web/src/stages` | Panel de etapas | `StagePanel`, `StageCard` | RF-31 a RF-33 |
| `web/src/parameters` | Panel de parámetros | Un formulario por etapa (`RepairForm`, `SmoothingForm`, …) | RF-08, RF-17, RF-21 |
| `web/src/lines` | Editor de líneas y zonas | `LineEditor`, `ZoneList` | RF-24 |
| `web/src/reports` | Panel de reportes | `RepairReport`, `SmoothingReport`, `ValidationReport` | RF-09, RF-18, RF-25 |

### 2.4 Línea de comandos (`cli`)

| Módulo | Responsabilidad | RF |
| --- | --- | --- |
| `cli.batch` | Leer una lista de pares STL y `.ortesis.json`, ejecutar `Pipeline` sin servidor y escribir un resumen por pieza | RF-34 |

## 3. Diagrama de clases

El núcleo combina dos patrones: **Pipeline** encadena las etapas y **Strategy** permite cambiar el algoritmo de cada una sin tocar el resto.

```mermaid
---
title: "Las cinco etapas comparten una interfaz y delegan el cálculo en estrategias"
---
classDiagram
    direction TB
    class Pipeline {
        +ORDER: tuple~StageName~
        +run(start, source, config, ctx, on_stage_done) list~StageResult~
    }
    class Stage {
        <<interface>>
        +name: StageName
        +run(source, params, ctx) StageResult
    }
    class ExecutionContext {
        +seed: int
        +progress(fraction, message)
        +check_cancelled()
        +warn(code, message)
    }
    class RepairStage
    class SmoothingStage
    class ThickeningStage
    class PatternStage
    class ValidationStage
    class DefectFixer {
        <<interface>>
        +defect: DefectCode
        +detect(mesh, tol) int
        +fix(mesh, tol) Mesh
    }
    class ContourTrimmer {
        +trim_line(mesh, params) TrimLine
        +trim(mesh, line) Mesh
    }
    class ZoneFiller {
        +describe(mesh, zone) ZoneView
        +as_cut(mesh, zone, view) ExtraCut
        +fill(mesh, zone, check_cancelled) FillResult
    }
    class Smoother {
        <<interface>>
        +algorithm: str
        +step(mesh, smoothing_pass, fixed) Mesh
    }
    class PatternGenerator {
        <<interface>>
        +kind: str
        +cells(region_uv, zone, rng) list~Polygon2D~
    }
    class Check {
        <<interface>>
        +code: str
        +evaluate(part, scan, params) CheckResult
    }
    class Mesh {
        +vertices: ndarray
        +faces: ndarray
        +inner_face: ndarray
        +fingerprint() str
    }
    class StageResult {
        +stage: StageName
        +mesh: Mesh
        +metrics: Metrics
        +cache_key: str
    }
    class Metrics {
        +hausdorff_mm
        +volume_mm3
        +mean_deviation_mm
        +min_thickness_mm
    }
    class Report {
        +stages: list~StageResult~
        +passed: bool
    }
    class OrthosisConfig {
        +version_esquema: int
        +from_json()
        +to_json()
    }
    class FillZone {
        +center: ndarray
        +radius_mm: float
        +contour_margin_mm: float
    }
    Pipeline *-- "1..6" Stage
    Pipeline ..> OrthosisConfig : usa
    Stage ..> ExecutionContext : usa
    Stage <|.. RepairStage
    Stage <|.. SmoothingStage
    Stage <|.. ThickeningStage
    Stage <|.. PatternStage
    Stage <|.. ValidationStage
    RepairStage ..> DefectFixer : usa
    RepairStage ..> ContourTrimmer : usa
    RepairStage ..> ZoneFiller : usa
    ZoneFiller ..> FillZone : usa
    SmoothingStage ..> Smoother : usa
    PatternStage ..> PatternGenerator : usa
    ValidationStage ..> Check : usa
    Stage ..> StageResult : devuelve
    StageResult *-- Mesh
    StageResult *-- Metrics
    Report o-- "1..6" StageResult
```

Los datos son inmutables: cada etapa recibe un `Mesh` y devuelve un `StageResult` nuevo, nunca modifica el de la etapa anterior (RNF-09). `ThickeningStage` no usa estrategias en la versión 1; su cálculo está en `core.algorithms.thickening`.

## 4. Interfaces y firmas

Estas firmas son el contrato entre módulos. Las implementaciones pueden cambiar; las firmas solo cambian con una revisión de este documento.

### 4.1 Núcleo: modelo y etapas

```python
class StageName(StrEnum):                # los valores son los de la API
    REPAIR = "reparacion"
    PRE_SMOOTHING = "suavizado_previo"
    THICKENING = "engrosado"
    FINAL_SMOOTHING = "suavizado_final"
    PATTERNS = "patrones"
    VALIDATION = "validacion"

@dataclass(frozen=True)
class Mesh:
    vertices: np.ndarray                 # (n, 3) float64, mm
    faces: np.ndarray                    # (m, 3) int32
    inner_face: np.ndarray | None = None # (m,) bool; None antes de engrosar
    def fingerprint(self) -> str: ...    # SHA-256 de vertices + faces
    def summary(self) -> MeshSummary: ...  # vértices, caras, dimensiones, cerrada

class ExecutionContext:
    seed: int
    def progress(self, fraction: float, message: str) -> None: ...
    def check_cancelled(self) -> None: ...          # lanza StageCancelled
    def warn(self, code: str, message: str) -> None: ...

@dataclass(frozen=True)
class StageResult:
    stage: StageName
    mesh: Mesh
    metrics: Metrics
    cache_key: str
    warnings: tuple[StageWarning, ...] = ()

class Stage(Protocol):
    name: StageName
    def run(self, source: Mesh, params: StageParams,
            ctx: ExecutionContext) -> StageResult: ...

class Pipeline:
    ORDER: tuple[StageName, ...]         # las seis, en orden fijo
    def __init__(self, stages: Mapping[StageName, Stage]): ...
    def run(self, start: StageName, source: Mesh,
            config: OrthosisConfig, ctx: ExecutionContext,
            on_stage_done: Callable[[StageResult], None] | None = None
            ) -> list[StageResult]: ...
```

`Pipeline.run` corre desde `start` hasta `VALIDATION` y llama a `on_stage_done` después de cada etapa; así el servidor guarda cada resultado en cuanto existe. `SmoothingStage` se instancia dos veces, una por fase, con el mismo código.

### 4.2 Núcleo: estrategias

```python
class DefectFixer(Protocol):
    defect: DefectCode                   # F-01 … F-12
    def detect(self, mesh: Mesh, tol: Tolerances) -> int: ...
    def fix(self, mesh: Mesh, tol: Tolerances) -> Mesh: ...

class Smoother(Protocol):
    algorithm: str                       # "laplacian" | "taubin" | "hc"
    def step(self, mesh: Mesh, smoothing_pass: SmoothingPass,
              fixed: np.ndarray) -> Mesh: ...   # una iteración

class PatternGenerator(Protocol):
    kind: str                            # voronoi | hexagonal | diamante | cuadrado | macizo
    def cells(self, region_uv: Polygon2D, zone: Zone,
              rng: np.random.Generator) -> list[Polygon2D]: ...

class Check(Protocol):
    code: str                            # cerrada | manifold | autointersecciones | invasion | grosor_minimo
    def evaluate(self, part: Mesh, scan: Mesh,
                 params: ValidationParams) -> CheckResult: ...
```

```python
@dataclass(frozen=True)
class TrimLine:
    points: np.ndarray                   # (p, 3), curva cerrada sobre la malla
    inward: np.ndarray                   # (p, 3), dirección hacia adentro en cada punto
    max_trim_mm: float
    min_clearance_mm: float              # >= 0 si se cumple recorte_min_mm

@dataclass(frozen=True)
class ExtraCut:                          # recortes_extra, y la zona que toca el contorno
    point: np.ndarray
    depth_mm: float
    width_mm: float

class ContourTrimmer:
    def trim_line(self, mesh: Mesh, params: ContourParams) -> TrimLine: ...   # vista previa
    def trim(self, mesh: Mesh, line: TrimLine) -> Mesh: ...                   # corta por la curva

@dataclass(frozen=True)
class FillZone:
    center: np.ndarray                   # [x, y, z] en coordenadas del STL de origen
    radius_mm: float
    contour_margin_mm: float = 4.0

@dataclass(frozen=True)
class FillResult:
    mesh: Mesh
    max_displacement_mm: float           # lo que más se movió un vértice
    area_mm2: float                      # área reemplazada

class ZoneFiller:
    def describe(self, mesh: Mesh, zone: FillZone) -> ZoneView: ...          # vista previa; toca o no el contorno
    def as_cut(self, mesh: Mesh, zone: FillZone, view: ZoneView) -> ExtraCut: ...  # RN-14
    def fill(self, mesh: Mesh, zone: FillZone, check_cancelled) -> FillResult: ...  # solo zonas interiores

def biharmonic_fairing(vertices, faces, free) -> np.ndarray: ...           # K_ZZ x_Z = −K_ZF x_F
```

`ContourParams` y `FillZone` se construyen desde `reparacion.recorte_contorno` y `reparacion.zonas_relleno` del `.ortesis.json`. `RepairStage` primero clasifica las zonas sobre la malla recortada: las que tocan el contorno pasan a ser recortes extra (`as_cut`) y el recorte se repite desde la malla reparada; luego rellena las demás en orden. El servidor guarda la superficie reparada y la recortada de la última vista previa, para no repetir F-01 a F-12 en cada cambio de un control.

Cada estrategia se registra en un diccionario (`SMOOTHER_REGISTRY["taubin"]`). Las claves son los valores del JSON, así el `.ortesis.json` elige la estrategia sin traducir nada. Agregar un algoritmo es agregar una clase y una entrada al registro (ADR-04, RNF-12).

### 4.3 Servidor

```python
class OrthosisService:
    def import_stl(self, stl_path: Path) -> MeshSummary: ...
    def mesh(self, stage: StageName | None) -> bytes: ...      # STL binario
    def update_parameters(self, stage: StageName, changes: dict) -> OrthosisState: ...
    def run(self, start: StageName, end: StageName | None) -> TaskId: ...
    def export(self, target: Path, overwrite: bool) -> Path: ...
    def save_config(self, path: Path | None) -> Path: ...
    def open_config(self, path: Path) -> OrthosisState: ...

class Orchestrator:
    def stale_stages(self, changed: StageName) -> list[StageName]: ...
    def first_pending(self) -> StageName: ...
    def store(self, result: StageResult) -> None: ...
    def result(self, stage: StageName) -> StageResult | None: ...

class TaskManager:
    def submit(self, job: Job) -> TaskId: ...        # TaskInProgressError si hay otra
    def cancel(self, task_id: TaskId) -> None: ...
    def status(self, task_id: TaskId) -> TaskStatus: ...

class ConfigStore:
    def read(self, path: Path) -> OrthosisConfig: ...                 # valida y migra
    def write(self, config: OrthosisConfig, path: Path) -> None: ...  # atómica
```

El `Job` que viaja al proceso trabajador lleva la ruta del resultado de entrada en la carpeta temporal, los parámetros y la etapa inicial; nunca objetos vivos del servidor (ADR-07).

## 5. Estados

Dos máquinas de estado gobiernan la interfaz: la de cada etapa (qué se puede ejecutar o exportar) y la de la ortesis abierta (si hay cambios sin guardar).

```mermaid
---
title: "Una etapa completada queda obsoleta cuando cambia algo antes de ella"
---
stateDiagram-v2
    state "Etapa del pipeline" as ETAPA {
        [*] --> Pendiente
        Pendiente --> Ejecutando : ejecutar
        Ejecutando --> Completada : termina
        Ejecutando --> Fallida : error
        Ejecutando --> Cancelada : cancelar
        Completada --> Obsoleta : cambia su entrada o sus parámetros
        Obsoleta --> Ejecutando : ejecutar de nuevo
        Fallida --> Ejecutando : reintentar
        Cancelada --> Ejecutando : reintentar
    }
    state "Ortesis abierta" as ORT {
        [*] --> SinGuardar : importar STL
        [*] --> Guardada : abrir .ortesis.json
        SinGuardar --> Guardada : guardar
        Guardada --> Modificada : cambia algo
        Modificada --> Guardada : guardar
        SinGuardar : Sin guardar
    }
```

| Estado de etapa | Significado | Se puede exportar |
| --- | --- | --- |
| Pendiente | Nunca se ejecutó con la entrada actual | No |
| Ejecutando | Hay una tarea en curso para esta etapa | No |
| Completada | Su resultado corresponde a la entrada y parámetros actuales | Solo si es la validación aprobada |
| Obsoleta | Tiene resultado, pero cambió su entrada o sus parámetros; se ve en el visor con un aviso | No |
| Fallida | La última ejecución lanzó un error; no hay resultado | No |
| Cancelada | El diseñador detuvo la ejecución; no hay resultado nuevo | No |

Cuando una etapa pasa a obsoleta, todas las siguientes también. Una etapa fallida o cancelada deja las siguientes en pendiente.

## 6. Datos internos y caché

El modelo persistente es el `.ortesis.json` de la propuesta (sección 7); aquí solo se describe lo que vive durante una sesión.

### 6.1 Estado de la sesión

| Dato | Dónde vive | Contenido |
| --- | --- | --- |
| Ortesis abierta | `OrthosisService` | Configuración vigente, ruta del STL de origen, ruta del `.ortesis.json` y estado de guardado |
| Resultado por etapa | `ResultCache` | Un `StageResult` por etapa, con su clave y estado |
| Mallas intermedias | Carpeta temporal | Un STL binario por etapa completada |
| Tarea en curso | `TaskManager` | Identificador, etapa actual, progreso, bandera de cancelación |
| Estado de la interfaz | `orthosisStore` | Copia de lo anterior más la vista activa del visor |

### 6.2 Clave de caché

Cada resultado guarda una clave que depende de su entrada y de sus parámetros:

```text
clave(etapa_k) = SHA-256( clave(etapa_k-1)
                          + JSON canónico de los parámetros de etapa_k
                          + versión de core )
clave(reparacion) usa la huella del STL de origen en lugar de clave(etapa_k-1)
```

El JSON canónico ordena las claves y fija los decimales, de modo que el mismo valor siempre da la misma clave. Si la clave calculada coincide con la guardada, la etapa no se vuelve a ejecutar.

### 6.3 Invalidación

- Cambiar un parámetro de la etapa *k* marca *k* y todas las siguientes como **obsoletas**; las anteriores se conservan.
- Abrir otra configuración o importar otro STL vacía la caché.
- Las etapas obsoletas siguen visibles en el visor, pero no se pueden exportar.

### 6.4 Memoria y disco

En memoria se conserva solo el último resultado; los demás se leen desde la carpeta temporal cuando se piden (riesgo del SAD, sección 11). La carpeta temporal se crea al arrancar con un nombre único y se borra al cerrar; si el proceso termina mal, el siguiente arranque borra las carpetas huérfanas.

## 7. Manejo de errores

El núcleo lanza excepciones con la etapa, la causa y una acción sugerida (RNF-08). El servidor las convierte en una respuesta con el formato `{codigo, mensaje, etapa, causa, accion}` de la especificación de API; la interfaz muestra `mensaje` y `accion` sin reinterpretarlos.

### 7.1 Jerarquía de excepciones

| Excepción | Se lanza cuando | Código de API | HTTP |
| --- | --- | --- | --- |
| `OrthosisError` | Base de todas; nunca se lanza directamente | — | — |
| `StlNotBinaryError` | El archivo es STL ASCII o no es STL | `STL_NO_BINARIO` | 422 |
| `PathNotFoundError` | La ruta no existe o no se puede leer | `ARCHIVO_NO_ENCONTRADO` | 404 |
| `ParameterOutOfRangeError` | Un valor no cumple el esquema o una regla extra (por ejemplo, radio de borde mayor que la mitad del grosor) | `PARAMETRO_FUERA_DE_RANGO` | 422 |
| `InvalidConfigError` | El `.ortesis.json` no cumple el esquema o su versión no se puede migrar | `CONFIGURACION_INVALIDA` | 422 |
| `FingerprintMismatchError` | El STL de origen cambió desde que se guardó la configuración | `HUELLA_DISTINTA` | 409 |
| `TargetExistsError` | El destino existe y no se pidió sobrescribir | `ARCHIVO_EXISTE` | 409 |
| `TaskInProgressError` | Se pide ejecutar mientras otra tarea corre | `TAREA_EN_CURSO` | 409 |
| `BlockingRuleError` | Una regla de negocio impide seguir (por ejemplo, exportar sin validación aprobada) | `REGLA_BLOQUEANTE` | 422 |
| `InvalidTrimError` | El recorte del contorno dejaría la pieza en varias partes o sin superficie | `RECORTE_INVALIDO` | 422 |
| `ZoneFillError` | El hueco de una zona tiene más de un borde y no se puede rellenar | `RELLENO_IMPOSIBLE` | 422 |
| `AlgorithmError` | Un algoritmo no converge o produce una malla no válida | `ERROR_ALGORITMO` | 500 |
| `StageCancelled` | El diseñador canceló la tarea | evento `tarea_cancelada` | — |

Los nombres de excepción evitan los de Python (`FileNotFoundError`, `FileExistsError`) para no capturar por error excepciones del sistema.

### 7.2 Reglas

- **Una etapa que falla no toca las anteriores.** El resultado de la etapa fallida no se guarda y las anteriores siguen completadas (RNF-09).
- **Los errores dentro del trabajador viajan como datos.** El trabajador captura la excepción, la serializa con su código y la envía por la cola; el servidor la vuelve a crear y publica `etapa_fallida`.
- **Las advertencias no detienen.** Huecos mayores que el umbral o una desviación alta se reportan con `ctx.warn` y aparecen en el reporte.
- **Errores inesperados.** Cualquier excepción que no derive de `OrthosisError` se registra con su traza en el archivo de registro local y se devuelve como `ERROR_ALGORITMO` con un mensaje genérico.
- **Caída del trabajador.** Si el proceso termina sin responder, el gestor lo reinicia, marca la etapa como fallida y publica `etapa_fallida` con la acción "Vuelve a ejecutar la etapa".

## 8. Interfaz web

La interfaz es una sola pantalla: el visor ocupa el centro, el panel de etapas la izquierda y los parámetros y reportes la derecha (IU-01 a IU-09 de la SRS).

### 8.1 Componentes

| Componente | Recibe del almacén | Envía |
| --- | --- | --- |
| `StagePanel` | Estado de cada etapa, tarea en curso | Ejecutar, repetir o cancelar una etapa; ejecutar el flujo |
| `StageCard` | Estado, duración, advertencias de una etapa | Seleccionar la etapa activa |
| Formularios de parámetros (`RepairForm`, …) | Parámetros de la etapa activa, rangos del esquema | Cambios de parámetros |
| `Viewer` | Malla de la etapa seleccionada | Clics sobre la malla (para líneas) |
| `ComparisonLayer` | Dos mallas | — |
| `DeviationMap` | Desviación por vértice | — |
| `LineEditor` | Líneas y zonas | Puntos nuevos, movidos o borrados; patrón por zona |
| `TrimLineLayer` | Borde original y línea de recorte de la vista previa | — |
| `FillZoneTool` | Zona en edición (centro y radio) | Clic sobre la malla para el centro; radio; aplicar |
| `FillZoneList` | Zonas aplicadas con su desplazamiento máximo | Deshacer o editar una zona |
| Paneles de reporte (`RepairReport`, …) | Reporte de reparación, suavizado o validación | — |
| `TopBar` | Ruta del STL, estado de guardado | Importar, abrir, guardar, exportar |

### 8.2 Almacén de estado

```ts
// MeshSummary, OrthosisConfig, StageName, StageState y ApiError
// son tipos generados del OpenAPI; sus campos llevan los nombres de la API.
interface OrthosisStoreState {
  origin: { path: string; summary: MeshSummary } | null;
  config: OrthosisConfig;
  stages: Record<StageName, StageState>;
  task: { id: string; stage: StageName; progress: number } | null;
  saveStatus: "sin_guardar" | "guardada" | "modificada";   // valores de la API
  view: { stage: StageName | "origen"; compareWith: StageName | null;
          mode: "overlay" | "sideBySide"; deviationMap: boolean };
  repairPreview: { trimLine: Point[] | null;                 // vista previa de RF-35
                   zoneDraft: { center: Point; radiusMm: number } | null };
  error: ApiError | null;
}
```

- El almacén solo cambia por acciones; los componentes no llaman a la API directamente.
- Los eventos del servidor (`progreso`, `etapa_completada`, `etapa_fallida`, `tarea_cancelada`, `advertencia`, `tarea_completada`) se traducen a acciones en un solo lugar.
- Las mallas no se guardan en el almacén: el visor las pide por etapa y el *Web Worker* las convierte en buffers.
- Los formularios validan contra los mismos rangos del esquema antes de enviar; el servidor vuelve a validar.

### 8.3 Reglas de interacción

- Mientras corre una tarea, los botones de ejecutar se deshabilitan y aparece cancelar (RF-33).
- Una operación que tarda más de 1 s muestra progreso *(propuesta)*.
- Exportar solo se habilita con la validación aprobada y vigente.
- Cerrar o importar con cambios sin guardar pide confirmación.

## 9. Trazabilidad

Cada requisito funcional tiene al menos un módulo responsable; la prueba unitaria de ese módulo es la primera evidencia de que se cumple.

| Requisitos | Caso de uso | Módulos del núcleo | Módulos del servidor y la interfaz |
| --- | --- | --- | --- |
| RF-01 a RF-03 | CU-01 | `core.io`, `core.model` | `server.files`, `web/src/viewer` |
| RF-04, RF-05 | CU-02 a CU-06 | `core.metrics` | `web/src/viewer` |
| RF-06 a RF-09 | CU-02 | `core.algorithms.repair`, `core.algorithms.fairing` | `web/src/parameters`, `web/src/reports` |
| RF-35 | CU-02 | `core.algorithms.contour` | `web/src/repair` (`TrimLineLayer`), `web/src/parameters` |
| RF-36 | CU-02 | `core.algorithms.fairing` (`ZoneFiller`) | `web/src/repair` (`FillZoneTool`, `FillZoneList`) |
| RF-10 a RF-13 | CU-03 | `core.algorithms.thickening` | `web/src/parameters` |
| RF-14 a RF-19, RF-37 | CU-04 | `core.algorithms.smoothing`, `core.metrics` | `web/src/parameters`, `web/src/reports` |
| RF-20 a RF-24 | CU-05 | `core.algorithms.patterns` | `web/src/lines` |
| RF-25 a RF-27 | CU-06 | `core.algorithms.validation`, `core.io` | `server.files`, `web/src/reports` |
| RF-29 | CU-07 | `core.model` | `server.config_store` |
| RF-30 | CU-08 | `core.model` | `server.config_store`, `server.orchestrator` |
| RF-31, RF-32 | CU-09 | `core.stages` | `server.orchestrator`, `web/src/stages` |
| RF-33 | CU-04, CU-09 | `core.stages` (`ExecutionContext`) | `server.tasks`, `server.events` |
| RF-34 | CU-09 | `core.stages` | `cli.batch` |

RF-19 (Could) no tiene implementación en la versión 1; queda reservado un lugar en el registro de suavizadores.
