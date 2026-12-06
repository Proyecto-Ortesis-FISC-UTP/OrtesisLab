# OrtesisLab

Aplicación web local para el diseño de ortesis de mano a partir de escaneos 3D. El sistema recibe la malla STL de superficie obtenida del escaneo de un molde de yeso y genera un sólido cerrado, *manifold*, parametrizado y apto para impresión 3D.

El procesamiento se ejecuta íntegramente en el equipo del diseñador. El servidor atiende exclusivamente en `127.0.0.1` y ningún archivo se transmite fuera de la máquina, dado que los escaneos constituyen datos de pacientes.

> **Estado del desarrollo (v0.1.0).** La arquitectura se encuentra implementada y verificada de extremo a extremo: servidor, API, tareas cancelables, caché por etapa, interfaz web, CLI por lotes y formato de configuración. **Los algoritmos geométricos permanecen en estado de esqueleto**: cada etapa está registrada e integrada en el flujo, pero devuelve la malla sin modificaciones. Las comprobaciones de validación informan el resultado "no calculada", por lo que la exportación permanece bloqueada de forma deliberada hasta disponer de los cálculos reales. Véase la sección [Hoja de ruta](#10-hoja-de-ruta).

---

## Contenido

1. [Contexto del sistema](#1-contexto-del-sistema)
2. [Flujo de procesamiento](#2-flujo-de-procesamiento)
3. [Arquitectura](#3-arquitectura)
4. [Requisitos previos](#4-requisitos-previos)
5. [Instalación y ejecución](#5-instalación-y-ejecución)
6. [Procesamiento por lotes](#6-procesamiento-por-lotes)
7. [API](#7-api)
8. [Desarrollo](#8-desarrollo)
9. [Documentación](#9-documentación)
10. [Hoja de ruta](#10-hoja-de-ruta)
11. [Alcance](#11-alcance)
12. [Referencias](#12-referencias)

---

## 1. Contexto del sistema

OrtesisLab es un sistema independiente situado entre el escaneo 3D y el software de laminado (*slicer*). No mantiene integración directa con ninguno de ellos: el intercambio se realiza exclusivamente mediante archivos.

```mermaid
flowchart LR
    scanner["Escáner 3D<br/><i>externo</i>"]
    slicer["Slicer<br/><i>externo</i>"]
    printer["Impresora 3D<br/><i>externo</i>"]
    designer(["Diseñador de ortesis"])

    subgraph local["Equipo local — los datos no salen de este límite"]
        app["OrtesisLab"]
        cfg[("archivo .ortesis.json")]
    end

    scanner -- "STL binario<br/>(superficie abierta)" --> app
    designer -- "navegador web" --> app
    app -- "guarda / abre" --> cfg
    app -- "STL binario<br/>(sólido cerrado)" --> slicer
    slicer --> printer

    classDef ext stroke-dasharray: 5 5
    class scanner,slicer,printer ext
```

---

## 2. Flujo de procesamiento

El escaneo atraviesa un conjunto de etapas en orden fijo. Cada etapa obtiene sus parámetros de la configuración de la ortesis y transfiere su resultado a la siguiente. El suavizado se aplica dos veces: sobre la superficie abierta, antes del engrosado, y sobre el sólido, después de él.

```mermaid
flowchart TD
    A[/"STL binario del escaneo"/] --> I["Importar<br/>RF-01 – RF-03"]
    I --> R["1 · Reparación<br/>fallos F-01 a F-12"]
    R --> S1["2 · Suavizado previo<br/>Laplacian · Taubin · HC"]
    S1 --> E["3 · Engrosado<br/>holgura · desplazamiento · cierre de borde"]
    E --> S2["4 · Suavizado final<br/>cara interna protegida"]
    S2 --> P["5 · Patrones<br/>zonas: Voronoi · hexagonal · diamante · cuadrado · macizo"]
    P --> V{"6 · Validación<br/>RF-25, RF-26"}
    V -- "aprobada" --> X[/"Exportar STL binario"/]
    V -- "con fallos" --> F["Reporte: etapa a repetir"]
    F -. "nuevos parámetros" .-> R
```

| Etapa | Entrada | Salida | Requisitos |
|-------|---------|--------|------------|
| Importar | STL binario (el formato ASCII se rechaza) | Malla abierta en memoria | RF-01 – RF-03 |
| Reparación | Malla abierta con defectos | Malla limpia, con el contorno recortado y las zonas dañadas rellenadas, y reporte de conteos antes/después | RF-06 – RF-09, RF-35, RF-36 |
| Suavizado previo | Malla limpia con ruido | Superficie suavizada y desviación (mm) | RF-14 – RF-18, RF-37 |
| Engrosado | Superficie suavizada | Sólido cerrado | RF-10 – RF-13 |
| Suavizado final | Sólido cerrado | Sólido suavizado y desviación (mm) | RF-17 |
| Patrones | Sólido suavizado | Sólido perforado por zonas, o macizo | RF-20 – RF-24 |
| Validación | Pieza final | Aprobación o lista de fallos | RF-25, RF-26 |
| Exportar | Pieza aprobada | STL binario | RF-27 |

### 2.1 Modos de ejecución

- **Automático (RF-31):** las etapas se ejecutan de forma consecutiva mediante una única orden.
- **Por etapas (RF-32):** el diseñador revisa cada resultado y puede repetir cualquier etapa con otros parámetros. Las etapas cuyos parámetros y entrada no cambiaron se recuperan de la caché, cuya clave se deriva de forma determinista de ambos.

### 2.2 Estados de una etapa

Una modificación de parámetros invalida la etapa afectada y todas las posteriores, que pasan al estado `obsoleta`.

```mermaid
stateDiagram-v2
    [*] --> pendiente
    pendiente --> ejecutando : ejecutar
    ejecutando --> completada
    ejecutando --> fallida : error
    ejecutando --> cancelada : cancelación / tiempo agotado
    completada --> obsoleta : cambio de parámetros<br/>en esta etapa o una anterior
    obsoleta --> ejecutando : reejecutar
    fallida --> ejecutando : reejecutar
    cancelada --> ejecutando : reejecutar
```

### 2.3 Configuración por ortesis

Los parámetros de cada ortesis se almacenan en un archivo `.ortesis.json`, validado contra el esquema `core/model/ortesis.schema.json`. El archivo incluye la referencia y la huella del STL de origen, lo que permite regenerar la pieza posteriormente. Guardar de nuevo sobrescribe la versión anterior, ya que el sistema no mantiene historial. El STL de origen nunca se modifica.

---

## 3. Arquitectura

### 3.1 Contenedores

El sistema se compone de cinco contenedores que se ejecutan en el mismo equipo. El núcleo geométrico concentra todo el cálculo; la interfaz web se limita a visualizar y editar.

```mermaid
flowchart TB
    user(["Diseñador"])

    subgraph host["Equipo local (127.0.0.1)"]
        web["<b>Interfaz web</b><br/>React · TypeScript · Three.js<br/><i>visualización y edición</i>"]
        server["<b>Servidor local</b><br/>Python · FastAPI · uvicorn<br/><i>API, sesión, orquestación, archivos</i>"]
        worker["<b>Proceso trabajador</b><br/>Python<br/><i>ejecución aislada y cancelable</i>"]
        core["<b>Núcleo geométrico</b><br/>Python · numpy<br/><i>cálculo de mallas</i>"]
        cli["<b>CLI por lotes</b><br/>Python<br/><i>procesamiento sin interfaz</i>"]
        fs[("Sistema de archivos<br/>STL · .ortesis.json · caché .npz")]
    end

    user --> web
    user --> cli
    web <-- "HTTP /api/v1<br/>WebSocket /eventos" --> server
    server -- "tareas" --> worker
    worker --> core
    cli --> core
    server --> fs
    cli --> fs
```

### 3.2 Estructura del repositorio

| Ruta | Responsabilidad |
|------|-----------------|
| `core/model` | Malla inmutable, configuración `.ortesis.json` con su JSON Schema y nombres de etapa |
| `core/algorithms` | Reparación, suavizado, engrosado, patrones y validación. Único paquete autorizado a importar bibliotecas de geometría |
| `core/stages` | Etapas concretas, `Pipeline` y derivación de claves de caché |
| `core/io` | Lectura y escritura de STL binario; persistencia de caché en `.npz` |
| `core/metrics` | Métricas y reportes por etapa |
| `server/` | Aplicación FastAPI, rutas `/api/v1`, controles de seguridad, gestor de tareas y publicación de eventos |
| `cli/` | Procesamiento por lotes sin servidor |
| `web/` | Visor 3D, panel de etapas, formularios de parámetros, editor de líneas y zonas, y reportes |
| `tests/` | Pruebas del núcleo, la API, las tareas, la seguridad, la CLI y la arquitectura |

### 3.3 Reglas de dependencia

Las dependencias permitidas entre paquetes se verifican con **import-linter** (`make lint`), según los contratos definidos en `pyproject.toml`:

```mermaid
flowchart LR
    server["server"] --> core["core"]
    cli["cli"] --> core
    server -. "prohibido" .-x cli
    cli -. "prohibido" .-x server
    core -. "prohibido" .-x server
    core -. "prohibido" .-x cli

    subgraph core_pkg["core"]
        algorithms["core.algorithms"] --> geo["bibliotecas de geometría"]
    end
```

- `core` no depende de `server` ni de `cli`.
- `server` y `cli` no dependen entre sí.
- Las bibliotecas de geometría (`trimesh`, `pymeshlab`, `manifold3d`) solo pueden importarse desde `core.algorithms`.

### 3.4 Ejecución de una etapa

Las operaciones de cálculo no bloquean la petición HTTP. El servidor crea una tarea, responde `202 Accepted` y notifica el progreso a través del canal WebSocket.

```mermaid
sequenceDiagram
    autonumber
    participant W as Interfaz web
    participant S as Servidor local
    participant T as Proceso trabajador
    participant C as Núcleo geométrico

    W->>S: POST /ortesis/actual/etapas/{etapa}/ejecutar
    S->>T: encolar tarea
    S-->>W: 202 Accepted { tarea_id }
    T->>C: Pipeline.run(etapa, malla, configuración)
    loop cada ≤ 200 ms
        T-->>S: progreso
        S-->>W: WS { tipo: "progreso", fraccion }
    end
    C-->>T: StageResult (malla, métricas, advertencias)
    T-->>S: etapa completada
    S-->>W: WS { tipo: "etapa_completada", huella, metricas }
    W->>S: GET /ortesis/actual/malla?etapa={etapa}
    S-->>W: 200 model/stl
    S-->>W: WS { tipo: "tarea_completada" }

    opt Cancelación
        W->>S: DELETE /tareas/{id}
        S-->>W: 202 Accepted
        Note over S,T: Si el trabajador no se detiene en 5 s,<br/>el servidor termina y reinicia el proceso.
        S-->>W: WS { tipo: "tarea_cancelada", motivo }
    end
```

---

## 4. Requisitos previos

| Componente | Versión |
|------------|---------|
| Python | 3.11 o superior |
| GPU NVIDIA con CUDA | Requerida por el suavizado (NVIDIA Warp); sin ella la etapa falla con un mensaje claro |
| Node.js y npm | Requeridos para compilar la interfaz web |
| make | Opcional. En Windows puede obtenerse mediante Chocolatey (`choco install make`) o MinGW |
| Sistema operativo | Windows 10/11 de 64 bits (plataforma objetivo). Linux y macOS son compatibles para desarrollo |

---

## 5. Instalación y ejecución

### 5.1 Con make

```bash
make install   # crea .venv, instala el paquete en modo editable con dependencias de desarrollo y ejecuta npm install en web/
make run       # compila la interfaz si es necesario, inicia el servidor y abre el navegador
```

El puerto por defecto es `8765` y puede modificarse con `make run PORT=9000`. El objetivo `make run-dev` inicia el servidor sin abrir el navegador.

### 5.2 Sin make

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"       # Linux/macOS: .venv/bin/python
npm --prefix web install
npm --prefix web run build
.venv/Scripts/python -m server.startup --port 8765     # --port 0 selecciona un puerto libre
```

La instalación del paquete registra además los comandos `ortesislab` (servidor) y `ortesislab-batch` (procesamiento por lotes).

### 5.3 Seguridad de la sesión

| Control | Regla | Respuesta ante incumplimiento |
|---------|-------|-------------------------------|
| Interfaz de red | El servidor escucha solo en `127.0.0.1` | No es accesible desde otros equipos |
| Token de sesión | Cabecera `Authorization: Bearer <token>` en todas las rutas excepto `/salud` | `401 TOKEN_INVALIDO`; en WebSocket, cierre con código `4401` |
| Host | `127.0.0.1:{puerto}` o `localhost:{puerto}` | `403 ACCESO_DENEGADO` |
| Origin | Si está presente, debe coincidir con el origen del servidor | `403 ACCESO_DENEGADO` |

El token se genera en cada arranque y se entrega a la interfaz en el fragmento de la URL (`#token=…`), que no se transmite al servidor en las peticiones.

---

## 6. Procesamiento por lotes

La CLI regenera varias ortesis sin interfaz gráfica (RF-34). La entrada es un archivo JSON con la lista de piezas:

```json
[
  { "stl": "C:/escaneos/p1.stl", "config": "C:/cfg/p1.ortesis.json", "salida": "C:/out/p1.stl" },
  { "stl": "C:/escaneos/p2.stl", "config": "C:/cfg/p2.ortesis.json" }
]
```

```bash
make batch LOTE=lote.json OUT=salida
# equivalente: .venv/Scripts/python -m cli.batch lote.json --out-dir salida
```

El campo `salida` es opcional; su valor por defecto es `<OUT>/<nombre del STL>`. Al finalizar se genera `resumen.json` en la carpeta de salida, con una entrada por pieza que indica el estado, las etapas ejecutadas y su duración, las advertencias y la coincidencia entre la huella del STL y la registrada en la configuración.

---

## 7. API

- URL base: `http://127.0.0.1:{puerto}/api/v1`
- Canal de eventos: `ws://127.0.0.1:{puerto}/api/v1/eventos`

| Método | Ruta | Descripción |
|--------|------|-------------|
| `GET` | `/salud` | Comprobación de disponibilidad |
| `POST` | `/ortesis` | Importa un STL y abre una ortesis |
| `GET` | `/ortesis/actual` | Estado completo de la ortesis abierta |
| `PATCH` | `/ortesis/actual/etapas/{etapa}/parametros` | Modificación parcial de parámetros (`application/merge-patch+json`) |
| `POST` | `/ortesis/actual/etapas/{etapa}/ejecutar` | Ejecuta una etapa (`202`) |
| `POST` | `/ortesis/actual/flujo` | Ejecuta el flujo completo (`202`) |
| `POST` | `/ortesis/actual/reparacion/linea-recorte` | Vista previa de la línea de recorte del contorno |
| `POST` | `/ortesis/actual/reparacion/zona` | Vista previa de una zona de relleno |
| `GET` | `/ortesis/actual/malla?etapa=` | Malla de origen o de una etapa, en `model/stl` |
| `POST` | `/ortesis/actual/exportar` | Exporta la pieza validada |
| `DELETE` | `/tareas/{id}` | Solicita la cancelación de una tarea |
| `POST` | `/configuraciones/guardar` · `/configuraciones/abrir` | Persistencia del `.ortesis.json` |

El parámetro `{etapa}` admite los valores `reparacion`, `suavizado_previo`, `engrosado`, `suavizado_final`, `patrones` y `validacion`.

El sistema admite como máximo una ortesis abierta y una tarea en curso; una segunda solicitud de tarea recibe `409 TAREA_EN_CURSO`. Las mallas se transmiten siempre en STL binario y nunca en JSON. La especificación completa, que incluye el documento OpenAPI 3.1, el catálogo de errores y los mensajes de eventos, se encuentra en la [Especificación de API](docs/OrtesisLab%20—%20Especificación%20de%20API.md).

---

## 8. Desarrollo

| Comando | Función |
|---------|---------|
| `make test` | Pruebas de Python (pytest) |
| `make lint` | Verificación de los contratos de importación (import-linter) |
| `make types` | Comprobación de tipos de la interfaz (tsc) |
| `make check` | Ejecuta `test`, `lint` y `types` |
| `make web` | Compila la interfaz en `web/dist` |
| `make clean` | Elimina cachés y la compilación de la interfaz |

**Incorporación de algoritmos.** Los algoritmos de suavizado se registran en `SMOOTHER_REGISTRY` (`core/algorithms/smoothing.py`). Para incorporar uno nuevo basta con definir la clase correspondiente y añadir su entrada al registro; la configuración, la API y los formularios de la interfaz se apoyan en ese registro.

---

## 9. Documentación

La especificación completa del sistema se encuentra en [`docs/`](docs/):

| Documento | Contenido |
|-----------|-----------|
| [Propuesta de Software](docs/OrtesisLab%20—%20Propuesta%20de%20Software.md) | Visión, objetivos, alcance y flujo de procesamiento |
| [SRS](docs/OrtesisLab%20—%20Especificación%20de%20requisitos%20de%20software%20(SRS).md) | Requisitos funcionales (RF) y no funcionales (RNF), según ISO/IEC/IEEE 29148 |
| [Casos de uso](docs/OrtesisLab%20—%20Especificación%20de%20casos%20de%20uso.md) | Especificación de los casos de uso CU-xx |
| [SAD](docs/OrtesisLab%20—%20Documento%20de%20arquitectura%20(SAD).md) | Arquitectura según el modelo 4+1 y C4 (niveles 1 y 2); decisiones ADR |
| [SDD](docs/OrtesisLab%20—%20Diseño%20de%20software%20(SDD).md) | Diseño detallado de clases y módulos |
| [Especificación de API](docs/OrtesisLab%20—%20Especificación%20de%20API.md) | Rutas, eventos, errores y OpenAPI 3.1 |
| [Especificación de algoritmos](docs/OrtesisLab%20—%20Especificación%20de%20algoritmos.md) | Cálculo geométrico de cada etapa |

---

## 10. Hoja de ruta

- [x] Modelo de malla, configuración `.ortesis.json` y validación contra JSON Schema
- [x] Pipeline de seis etapas con caché determinista
- [x] Servidor local con controles de seguridad, API v1, tareas cancelables y eventos
- [x] Interfaz web: visor 3D, etapas, parámetros, líneas y zonas, y reportes
- [x] CLI por lotes y verificación automática de las reglas de arquitectura
- [x] Diagnóstico y corrección de los fallos F-01 a F-12 (sobre PyMeshLab, GPL-3; el rellenado de huecos relaja los vértices nuevos con un suavizado Laplaciano en lugar del bi-Laplaciano de Liepa)
- [x] Suavizado Laplacian, Taubin y HC Laplacian en dos fases (previa con contorno fijo y superficie protegida; final con cara interna protegida), con pesos uniforme, por distancia y cotangente, y métricas de desviación. Se implementa en la GPU con NVIDIA Warp (float32) y no con PyMeshLab porque su HC no expone α/β y su Laplacian no ofrece pesos por distancia; la proyección a la superficie de referencia es exacta, con un BVH construido una vez por fase
- [x] Opciones de la fase previa del suavizado: tolerancia de la cara interna, suavizado del contorno como curva y remallado isotrópico previo (RF-37)
- [ ] Recorte suave del contorno por una línea de recorte con suavizador de Whittaker y restricción unilateral (RF-35)
- [x] Eliminar y rellenar zonas con *fairing* biarmónico sobre los vértices de la zona (RF-36); el relleno de F-12 pasará a usar el mismo *fairing*
- [ ] Engrosado, cierre de bordes y corrección de autointersecciones
- [ ] Patrones Voronoi, hexagonal, diamante y cuadrado por zonas
- [ ] Comprobaciones de validación y habilitación de la exportación

---

## 11. Alcance

| Incluido | Excluido |
|----------|----------|
| Corrección automática de defectos de malla | Gestión de usuarios, roles o autenticación |
| Recorte suave del contorno y relleno de zonas dañadas del yeso | Esculpido libre de la malla |
| Suavizado multipasada | Cálculo de costos de impresión |
| Engrosado y generación de bordes | Historial de versiones de configuración |
| Patrones por zonas | Escaneo 3D |
| Configuración persistente por ortesis | Laminado y control de la impresora |
| Validación y exportación | Expediente clínico del paciente |

---

## 12. Referencias

- ISO/IEC/IEEE 29148, *Systems and software engineering — Life cycle processes — Requirements engineering*.
- G. Taubin (1995), *A signal processing approach to fair surface design*.
- J. Vollmer, R. Mencl, H. Müller (1999), *Improved Laplacian smoothing of noisy surface meshes*.
- S. Fleishman, I. Drori, D. Cohen-Or (2003), *Bilateral mesh denoising*.
- P. Liepa (2003), *Filling holes in meshes*.
- P. Eilers (2003), *A perfect smoother*.
- M. Botsch, L. Kobbelt (2004), *An intuitive framework for real-time freeform modeling*.
