# OrtesisLab — Especificación de API

Nov 27, 2026 · @Mateo

## 1. Introducción y convenciones

Esta especificación define la API HTTP y de eventos entre la interfaz web y el servidor local de OrtesisLab. Es el contrato que ambos lados implementan: la interfaz genera sus tipos a partir del OpenAPI de la sección 7 y el servidor lo publica desde FastAPI.

### 1.1 Base y versión

- URL base: `http://127.0.0.1:{puerto}/api/v1`. El puerto es libre y se elige al arrancar.
- La versión va en la ruta (`/v1`). Un cambio incompatible crea `/v2`; agregar campos opcionales no cambia la versión.
- Canal de eventos: `ws://127.0.0.1:{puerto}/api/v1/eventos`.

### 1.2 Seguridad (ADR-09)

| Control | Regla | Si falla |
| --- | --- | --- |
| Interfaz de red | El servidor solo escucha en 127.0.0.1 | No es alcanzable desde otra máquina |
| Token de sesión | Cabecera `Authorization: Bearer <token>` en toda ruta menos `/salud`; en `/eventos`, el primer mensaje del cliente es `{"tipo": "autenticar", "token": "…"}` | 401 `TOKEN_INVALIDO`; el WebSocket se cierra con código 4401 |
| Host | Debe ser `127.0.0.1:{puerto}` o `localhost:{puerto}` | 403 `ACCESO_DENEGADO` |
| Origin | Si viene, debe ser el origen propio del servidor | 403 `ACCESO_DENEGADO` |

El token se genera en cada arranque y se entrega a la interfaz en el fragmento de la URL que abre el navegador (`#token=…`), que nunca viaja al servidor en las peticiones.

### 1.3 Formatos

- Parámetros, estados y reportes: JSON UTF-8 con los mismos nombres del `.ortesis.json` (`snake_case`, sin tildes).
- Mallas: STL binario con tipo `model/stl` (ADR-08). Nunca se envían mallas en JSON.
- Cambios parciales: `application/merge-patch+json` (RFC 7396).
- Unidades: mm, mm², mm³ y grados; decimales con punto.
- Rutas de archivo: absolutas del equipo del diseñador (ADR-06).

### 1.4 Reglas generales

- Hay como máximo una ortesis abierta y una tarea en curso (R-07). Pedir otra tarea mientras corre una responde 409 `TAREA_EN_CURSO`.
- Las operaciones de cálculo responden 202 con una tarea; el resultado llega por eventos y se consulta después.
- Cualquier cambio de parámetros responde con el estado completo de la ortesis, para que la interfaz no tenga que adivinar qué quedó obsoleto.
- Ninguna ruta escribe sobre el STL de origen (RNF-09).

## 2. Resumen de rutas

Veintitrés operaciones sobre veinte rutas HTTP, más un canal de eventos, cubren los nueve casos de uso.

| Método | Ruta | Qué hace | Respuesta |
| --- | --- | --- | --- |
| GET | `/salud` | Comprueba que el servidor responde | 200 |
| GET | `/archivos?ruta=` | Lista carpetas, `.stl` y `.ortesis.json` | 200 |
| POST | `/ortesis` | Importa un STL y abre una ortesis nueva | 201 |
| GET | `/ortesis/actual` | Estado completo de la ortesis abierta | 200 |
| DELETE | `/ortesis/actual` | Cierra la ortesis y borra sus temporales | 204 |
| GET | `/ortesis/actual/malla?etapa=` | Malla de origen o de una etapa, en STL binario | 200 |
| POST | `/ortesis/actual/reescalar` | Corrige las unidades del STL de origen | 200 |
| GET | `/ortesis/actual/configuracion` | Configuración vigente | 200 |
| PUT | `/ortesis/actual/configuracion` | Reemplaza la configuración completa | 200 |
| PATCH | `/ortesis/actual/etapas/{etapa}/parametros` | Cambia parte de los parámetros de una etapa | 200 |
| POST | `/ortesis/actual/diagnostico` | Cuenta los fallos F-01 a F-12 sin corregir | 200 |
| POST | `/ortesis/actual/etapas/{etapa}/ejecutar` | Ejecuta una etapa | 202 |
| GET | `/ortesis/actual/etapas/{etapa}/reporte` | Reporte de la última ejecución de la etapa | 200 |
| POST | `/ortesis/actual/flujo` | Ejecuta el flujo completo y, si se pide, exporta | 202 |
| POST | `/ortesis/actual/reparacion/linea-recorte` | Calcula la vista previa de la línea de recorte del contorno | 200 |
| POST | `/ortesis/actual/reparacion/zona` | Calcula qué abarca una zona de relleno antes de aplicarla | 200 |
| POST | `/ortesis/actual/lineas/proyectar` | Proyecta una línea trazada sobre la malla | 200 |
| POST | `/ortesis/actual/patrones/vista-previa` | Calcula la vista previa de los patrones | 202 |
| POST | `/ortesis/actual/exportar` | Escribe la pieza validada en STL binario | 200 |
| GET | `/tareas/{id}` | Estado de una tarea | 200 |
| DELETE | `/tareas/{id}` | Pide cancelar una tarea | 202 |
| POST | `/configuraciones/guardar` | Guarda el `.ortesis.json` | 200 |
| POST | `/configuraciones/abrir` | Abre un `.ortesis.json` y su STL | 200 |
| WS | `/eventos` | Progreso, fin de etapa, errores y avisos | — |

`{etapa}` toma uno de seis valores: `reparacion`, `suavizado_previo`, `engrosado`, `suavizado_final`, `patrones`, `validacion`. El parámetro `etapa` de `/malla` acepta además `origen` y `vista_previa_patrones`.

## 3. Detalle de rutas

Se detallan las rutas con reglas propias; el resto queda completo en el OpenAPI de la sección 7.

### 3.1 Importar STL — `POST /ortesis`

```http
POST /api/v1/ortesis
Authorization: Bearer 9f2c…
Content-Type: application/json

{"ruta_stl": "C:/Escaneos/paciente_017.stl"}
```

```json
201 Created
{
  "origen": {
    "ruta_stl": "C:/Escaneos/paciente_017.stl",
    "resumen": {"vertices": 182340, "caras": 364112,
                "dimensiones_mm": [92.4, 61.8, 210.3],
                "cerrada": false, "huella": "5be1…"}
  },
  "ruta_configuracion": null,
  "guardado": "sin_guardar",
  "etapas": [{"etapa": "reparacion", "estado": "pendiente"}, "…"],
  "tarea": null,
  "exportable": false
}
```

| Caso | Respuesta |
| --- | --- |
| El archivo no existe | 404 `ARCHIVO_NO_ENCONTRADO` |
| STL ASCII o no es STL | 422 `STL_NO_BINARIO` |
| Hay una tarea en curso | 409 `TAREA_EN_CURSO` |
| Ya hay una ortesis abierta | Se reemplaza; la interfaz pide confirmación antes si hay cambios sin guardar |

### 3.2 Malla de una etapa — `GET /ortesis/actual/malla`

Devuelve STL binario con la cabecera `X-Huella`. Si la etapa está pendiente, fallida o cancelada responde 404 `RESULTADO_NO_DISPONIBLE`; si está obsoleta devuelve la última malla con la cabecera `X-Obsoleta: true`, para que el visor la muestre con aviso.

### 3.3 Cambiar parámetros — `PATCH /ortesis/actual/etapas/{etapa}/parametros`

```http
PATCH /api/v1/ortesis/actual/etapas/engrosado/parametros
Content-Type: application/merge-patch+json

{"grosor_mm": 3.5, "holgura_mm": 1.0}
```

Responde 200 con el estado completo. La etapa cambiada y todas las siguientes pasan a `obsoleta`. Un valor fuera del rango de la tabla 7.2 de la propuesta, o que rompe una regla extra del esquema (por ejemplo, `radio_borde_mm` mayor que `grosor_mm / 2`), responde 422 `PARAMETRO_FUERA_DE_RANGO` y no cambia nada. Durante una tarea responde 409 `TAREA_EN_CURSO`.

### 3.4 Ejecutar una etapa — `POST /ortesis/actual/etapas/{etapa}/ejecutar`

Si alguna etapa anterior está pendiente u obsoleta, la tarea la incluye primero; la respuesta lo dice en `etapas`.

```json
202 Accepted
Location: /api/v1/tareas/7f3c
{"id": "7f3c", "estado": "en_cola",
 "etapas": ["suavizado_previo", "engrosado"],
 "etapa_actual": null, "progreso": 0}
```

Pedir `validacion` cuando `patrones` no se puede ejecutar por una regla de negocio (por ejemplo, una zona sin patrón) responde 422 `REGLA_BLOQUEANTE` con la regla en `causa`.

### 3.5 Flujo completo — `POST /ortesis/actual/flujo`

Cuerpo opcional: `desde` (por defecto, la primera etapa pendiente) y `exportar` (`ruta_destino`, `sobrescribir`). Con `exportar`, la tarea termina escribiendo el archivo solo si la validación aprueba; si no, termina con `etapa_fallida` en `validacion` y no exporta (CU-09).

### 3.5.1 Recorte del contorno y zonas de relleno (RF-35, RF-36)

El recorte y las zonas son parámetros de la reparación: se guardan con `PATCH /ortesis/actual/etapas/reparacion/parametros` y se aplican al ejecutar la etapa. Dos rutas síncronas dan la vista previa mientras el diseñador ajusta, sin modificar la malla.

```http
PATCH /api/v1/ortesis/actual/etapas/reparacion/parametros
Content-Type: application/merge-patch+json

{"recorte_contorno": {"activo": true, "escala_mm": 8, "recorte_min_mm": 1.0, "recortes_extra": []},
 "zonas_relleno": [{"centro": [29.9, -48.7, 4.0], "radio_mm": 16, "margen_contorno_mm": 4}]}
```

Con *merge patch*, una lista enviada reemplaza a la anterior completa: para deshacer una zona se envía la lista sin ella. Como cualquier cambio de parámetros, la reparación y todas las etapas siguientes pasan a obsoletas.

**`POST /ortesis/actual/reparacion/linea-recorte`.** Cuerpo opcional con los campos de `recorte_contorno`; si falta, usa los vigentes. Calcula la línea sobre la malla reparada (sin recorte ni zonas) y responde 200 con `TrimLinePreview`: `polilinea`, `area_recortada_mm2` y `recorte_max_mm`. Es síncrona porque el diseñador la ajusta en vivo; en el escaneo de prueba tardó 3 s.

**`POST /ortesis/actual/reparacion/zona`.** Cuerpo `{centro, radio_mm, margen_contorno_mm}`. Responde 200 con `ZoneSelection`: `vertices`, `area_mm2`, `toca_contorno` y `borde`, la polilínea del límite de la zona para dibujarla. Si `toca_contorno` es verdadero, la interfaz avisa que la zona se recortará en lugar de rellenarse (RN-14).

| Caso | Respuesta |
| --- | --- |
| La reparación de F-01 a F-12 aún no se ejecutó | 404 `RESULTADO_NO_DISPONIBLE` |
| El centro está a más de 1 mm de la malla | 422 `PARAMETRO_FUERA_DE_RANGO` |
| Al ejecutar, el recorte dejaría la pieza en varias partes o sin superficie | Etapa fallida con `RECORTE_INVALIDO` |
| Al ejecutar, el hueco de una zona tiene más de un borde | Etapa fallida con `RELLENO_IMPOSIBLE` |

### 3.6 Proyectar líneas — `POST /ortesis/actual/lineas/proyectar`

Recibe los puntos que el diseñador hizo clic y devuelve la polilínea geodésica sobre la malla. `valida` es falso si la línea no se cierra sobre sí misma ni va de borde a borde; `motivo` lo explica. Es síncrona porque debe responder mientras el diseñador traza.

### 3.7 Exportar — `POST /ortesis/actual/exportar`

| Caso | Respuesta |
| --- | --- |
| Validación aprobada y vigente | 200 `{ruta, bytes}` |
| Validación pendiente, obsoleta o rechazada | 422 `REGLA_BLOQUEANTE` |
| El destino existe y `sobrescribir` es falso | 409 `ARCHIVO_EXISTE` |
| El destino es el STL de origen | 422 `REGLA_BLOQUEANTE` (RNF-09) |

### 3.8 Guardar y abrir configuración

- `POST /configuraciones/guardar` sin `ruta` sobrescribe la ruta usada la última vez; si nunca se guardó, responde 422 `PARAMETRO_FUERA_DE_RANGO` pidiendo una ruta. La escritura es atómica.
- `POST /configuraciones/abrir` valida el archivo contra el esquema (422 `CONFIGURACION_INVALIDA`), busca el STL en `ruta_stl` o en la ruta del cuerpo (404 `ARCHIVO_NO_ENCONTRADO`) y compara la huella. Si no coincide responde 409 `HUELLA_DISTINTA`; repetir con `aceptar_huella_distinta: true` abre igual (flujo alterno 2b de CU-08).

## 4. Modelos

Los modelos de respuesta son propios de la API; la configuración reutiliza tal cual el esquema 7.3 de la propuesta.

| Modelo | Campos principales | Lo devuelve |
| --- | --- | --- |
| `OrthosisState` | `origen`, `ruta_configuracion`, `guardado`, `etapas[6]`, `tarea`, `exportable` | Importar, abrir, cambiar parámetros, estado actual |
| `MeshSummary` | `vertices`, `caras`, `dimensiones_mm`, `cerrada`, `huella` | Dentro de `OrthosisState` |
| `StageState` | `etapa`, `estado`, `duracion_s`, `advertencias`, `error` | Dentro de `OrthosisState` |
| `Task` | `id`, `estado`, `etapas`, `etapa_actual`, `progreso`, `error` | Ejecutar, flujo, vista previa, consultar tarea |
| `Diagnosis` | `fallos[{codigo, cantidad}]`, `huecos[{perimetro_mm, se_rellenara}]` | Diagnóstico |
| `StageReport` | `metricas`, `antes`, `despues`, `comprobaciones`, `advertencias` | Reporte de etapa |
| `Metrics` | `hausdorff_mm`, `desviacion_media_mm`, `cambio_volumen_pct`, `grosor_min_mm` | Dentro de `StageReport` |
| `ProjectedLine` | `polilinea`, `longitud_mm`, `valida`, `motivo` | Proyectar línea |
| `TrimLinePreview` | `polilinea`, `area_recortada_mm2`, `recorte_max_mm` | Vista previa de la línea de recorte |
| `ZoneSelection` | `vertices`, `area_mm2`, `toca_contorno`, `borde` | Vista previa de una zona de relleno |
| `OrthosisConfig` | Esquema JSON 2020-12 de la sección 7.3 | Configuración |
| `ApiError` | `codigo`, `mensaje`, `etapa`, `causa`, `accion` | Cualquier error |

Los nombres de los modelos están en inglés porque generan los tipos del código (SDD, sección 1.4); sus campos están en español porque son lo que viaja en el JSON.

Campos que no aplican van como `null`, nunca se omiten, para que la interfaz no tenga que distinguir entre ausente y vacío.

En `StageReport`, `antes`, `despues`, `recorte` (área recortada y recorte máximo) y `zonas` (por zona: si tocó el contorno, desplazamiento máximo y área) solo aparecen en la reparación (RF-09, RF-35, RF-36) y `comprobaciones` solo en la validación, con los códigos `cerrada`, `manifold`, `autointersecciones`, `invasion` y `grosor_minimo`.

## 5. Tareas asíncronas y eventos

El cálculo nunca bloquea una petición: la ruta crea una tarea, responde 202 y el progreso llega por el WebSocket.

### 5.1 Ciclo de una tarea

| Estado | Cuándo |
| --- | --- |
| `en_cola` | Justo después de crearla |
| `ejecutando` | El proceso trabajador empezó la primera etapa |
| `completada` | Terminó la última etapa pedida (y la exportación, si se pidió) |
| `fallida` | Una etapa lanzó un error; las anteriores conservan su resultado |
| `cancelada` | El diseñador la canceló o el trabajador no respondió a tiempo |

La tarea se puede consultar con `GET /tareas/{id}` hasta que se crea la siguiente; solo se guarda la última.

### 5.2 Mensajes del servidor

Todos los mensajes tienen la misma envoltura:

```json
{"tipo": "progreso", "tarea_id": "7f3c", "etapa": "engrosado",
 "instante": "2026-11-27T15:04:12.381Z", "datos": {"fraccion": 0.42, "mensaje": "Corrigiendo autointersecciones"}}
```

| `tipo` | `datos` | Qué hace la interfaz |
| --- | --- | --- |
| `progreso` | `fraccion` (0 a 1), `mensaje` | Mueve la barra de la etapa |
| `etapa_completada` | `duracion_s`, `huella`, `metricas` | Marca la etapa y pide la malla nueva |
| `etapa_fallida` | `ApiError` | Muestra el mensaje y la acción sugerida |
| `tarea_cancelada` | `etapa`, `motivo` (`usuario` o `tiempo_agotado`) | Restaura los botones |
| `advertencia` | `StageWarning` (`codigo`, `mensaje`) | Muestra un aviso que no detiene el flujo |
| `tarea_completada` | `etapas`, `ruta_exportada` (o `null`) | Cierra la tarea |

El servidor envía `progreso` como máximo cada 200 ms por tarea *(propuesta)*, para no saturar la interfaz.

### 5.3 Cancelación

`DELETE /tareas/{id}` responde 202 de inmediato. El trabajador revisa la bandera entre iteraciones; si en 5 s *(propuesta)* no se detiene, el servidor termina el proceso, lo reinicia y publica `tarea_cancelada` con `motivo: tiempo_agotado`. En ambos casos la etapa interrumpida queda en `cancelada` y las anteriores conservan su resultado.

### 5.4 Reconexión

Si el WebSocket se corta, la interfaz se reconecta con espera creciente y, al volver, llama a `GET /ortesis/actual` para recuperar el estado. Los eventos perdidos no se reenvían.

## 6. Errores

Toda respuesta de error usa el mismo cuerpo, y `mensaje` y `accion` ya están escritos para el diseñador (RNF-08).

```json
422 Unprocessable Content
{
  "codigo": "PARAMETRO_FUERA_DE_RANGO",
  "mensaje": "El radio de borde no puede superar la mitad del grosor.",
  "etapa": "engrosado",
  "causa": "radio_borde_mm = 2.0 y grosor_mm = 3.0",
  "accion": "Usa un radio de 1.5 mm o menos, o aumenta el grosor."
}
```

| Código | HTTP | Cuándo |
| --- | --- | --- |
| `TOKEN_INVALIDO` | 401 | Falta el token o no coincide |
| `ACCESO_DENEGADO` | 403 | Host u Origin no permitidos |
| `ARCHIVO_NO_ENCONTRADO` | 404 | La ruta no existe o no se puede leer |
| `SIN_ORTESIS` | 404 | La ruta necesita una ortesis abierta y no la hay |
| `RESULTADO_NO_DISPONIBLE` | 404 | Se pide la malla o el reporte de una etapa sin resultado |
| `TAREA_NO_ENCONTRADA` | 404 | El identificador no es la tarea actual |
| `HUELLA_DISTINTA` | 409 | El STL cambió desde que se guardó la configuración |
| `ARCHIVO_EXISTE` | 409 | El destino existe y no se pidió sobrescribir |
| `TAREA_EN_CURSO` | 409 | Ya hay una tarea corriendo |
| `STL_NO_BINARIO` | 422 | El archivo es STL ASCII o no es STL |
| `PARAMETRO_FUERA_DE_RANGO` | 422 | Un valor no cumple el esquema o sus reglas extra |
| `CONFIGURACION_INVALIDA` | 422 | El `.ortesis.json` no cumple el esquema o su versión no se puede migrar |
| `REGLA_BLOQUEANTE` | 422 | Una regla de negocio impide la operación (RN-03, RN-08) |
| `RECORTE_INVALIDO` | 422 | El recorte del contorno dejaría la pieza en varias partes o sin superficie |
| `RELLENO_IMPOSIBLE` | 422 | El hueco de una zona de relleno tiene más de un borde |
| `ERROR_ALGORITMO` | 500 | Un algoritmo falló o hubo un error inesperado |

Los códigos son estables: la interfaz decide qué hacer por `codigo`, nunca por el texto de `mensaje`.

## 7. Especificación OpenAPI 3.1

Este es el contrato completo. El servidor lo publica en `/api/v1/openapi.json` y la interfaz genera sus tipos a partir de él; si el código y este documento difieren, se corrige el que esté mal y se revisa el otro.

```yaml
openapi: 3.1.0
info:
  title: OrtesisLab API local
  version: 1.0.0
  description: >
    API del servidor local de OrtesisLab. Solo escucha en 127.0.0.1.
    Todas las longitudes en mm. Las mallas viajan como STL binario.
servers:
  - url: http://127.0.0.1:{puerto}/api/v1
    variables:
      puerto:
        default: "8765"
        description: Puerto libre elegido al arrancar (propuesta)
security:
  - sessionToken: []
tags:
  - name: sistema
  - name: ortesis
  - name: etapas
  - name: tareas
  - name: patrones
  - name: configuraciones
paths:
  /salud:
    get:
      tags: [sistema]
      summary: Comprueba que el servidor responde
      security: []
      responses:
        "200":
          description: Servidor activo
          content:
            application/json:
              schema:
                type: object
                required: [estado, version]
                properties:
                  estado: { type: string, const: ok }
                  version: { type: string, examples: ["1.0.0"] }
  /archivos:
    get:
      tags: [sistema]
      summary: Lista una carpeta del equipo (solo carpetas, .stl y .ortesis.json)
      parameters:
        - name: ruta
          in: query
          required: false
          description: Carpeta absoluta; vacía = carpeta personal del usuario
          schema: { type: string }
      responses:
        "200":
          description: Contenido de la carpeta
          content:
            application/json:
              schema: { $ref: "#/components/schemas/FileList" }
        "404": { $ref: "#/components/responses/Error" }
  /ortesis:
    post:
      tags: [ortesis]
      summary: Importa un STL binario y abre una ortesis nueva (CU-01)
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [ruta_stl]
              properties:
                ruta_stl: { type: string, description: Ruta absoluta del STL de origen }
      responses:
        "201":
          description: Ortesis abierta
          content:
            application/json:
              schema: { $ref: "#/components/schemas/OrthosisState" }
        "404": { $ref: "#/components/responses/Error" }
        "409": { $ref: "#/components/responses/Error" }
        "422": { $ref: "#/components/responses/Error" }
  /ortesis/actual:
    get:
      tags: [ortesis]
      summary: Devuelve el estado de la ortesis abierta
      responses:
        "200":
          description: Estado actual
          content:
            application/json:
              schema: { $ref: "#/components/schemas/OrthosisState" }
        "404": { $ref: "#/components/responses/Error" }
    delete:
      tags: [ortesis]
      summary: Cierra la ortesis abierta y borra sus resultados temporales
      responses:
        "204": { description: Cerrada }
        "409": { $ref: "#/components/responses/Error" }
  /ortesis/actual/malla:
    get:
      tags: [ortesis]
      summary: Descarga la malla de origen o la de una etapa completada
      parameters:
        - name: etapa
          in: query
          required: false
          schema:
            oneOf:
              - { $ref: "#/components/schemas/StageName" }
              - { type: string, enum: [origen, vista_previa_patrones] }
            default: origen
      responses:
        "200":
          description: STL binario
          headers:
            X-Huella:
              description: SHA-256 de la malla
              schema: { type: string }
            X-Obsoleta:
              description: true si la etapa está obsoleta
              schema: { type: boolean }
          content:
            model/stl:
              schema: { type: string, contentMediaType: model/stl }
        "404": { $ref: "#/components/responses/Error" }
  /ortesis/actual/reescalar:
    post:
      tags: [ortesis]
      summary: Corrige las unidades de la malla de origen (flujo alterno de CU-01)
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [factor]
              properties:
                factor: { type: number, exclusiveMinimum: 0, examples: [1000, 25.4] }
      responses:
        "200":
          description: Malla reescalada; todas las etapas quedan pendientes
          content:
            application/json:
              schema: { $ref: "#/components/schemas/OrthosisState" }
        "409": { $ref: "#/components/responses/Error" }
        "422": { $ref: "#/components/responses/Error" }
  /ortesis/actual/configuracion:
    get:
      tags: [ortesis]
      summary: Devuelve la configuración vigente (esquema 7.3 de la propuesta)
      responses:
        "200":
          description: Configuración
          content:
            application/json:
              schema: { $ref: "#/components/schemas/OrthosisConfig" }
    put:
      tags: [ortesis]
      summary: Reemplaza la configuración completa
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: "#/components/schemas/OrthosisConfig" }
      responses:
        "200":
          description: Aplicada; las etapas afectadas quedan obsoletas
          content:
            application/json:
              schema: { $ref: "#/components/schemas/OrthosisState" }
        "409": { $ref: "#/components/responses/Error" }
        "422": { $ref: "#/components/responses/Error" }
  /ortesis/actual/etapas/{etapa}/parametros:
    patch:
      tags: [etapas]
      summary: Cambia algunos parámetros de una etapa
      parameters:
        - $ref: "#/components/parameters/Stage"
      requestBody:
        required: true
        content:
          application/merge-patch+json:
            schema: { type: object, description: Parámetros de la etapa con la forma del esquema 7.3 }
      responses:
        "200":
          description: Aplicado; la etapa y las siguientes quedan obsoletas
          content:
            application/json:
              schema: { $ref: "#/components/schemas/OrthosisState" }
        "409": { $ref: "#/components/responses/Error" }
        "422": { $ref: "#/components/responses/Error" }
  /ortesis/actual/diagnostico:
    post:
      tags: [etapas]
      summary: Diagnostica la malla de origen sin corregirla (CU-02)
      responses:
        "200":
          description: Conteo por fallo
          content:
            application/json:
              schema: { $ref: "#/components/schemas/Diagnosis" }
        "404": { $ref: "#/components/responses/Error" }
  /ortesis/actual/etapas/{etapa}/ejecutar:
    post:
      tags: [etapas]
      summary: Ejecuta una etapa (y las anteriores pendientes) en segundo plano
      parameters:
        - $ref: "#/components/parameters/Stage"
      responses:
        "202":
          description: Tarea creada
          headers:
            Location:
              schema: { type: string, examples: [/api/v1/tareas/7f3c] }
          content:
            application/json:
              schema: { $ref: "#/components/schemas/Task" }
        "409": { $ref: "#/components/responses/Error" }
        "422": { $ref: "#/components/responses/Error" }
  /ortesis/actual/etapas/{etapa}/reporte:
    get:
      tags: [etapas]
      summary: Reporte de la última ejecución de una etapa
      parameters:
        - $ref: "#/components/parameters/Stage"
      responses:
        "200":
          description: Reporte
          content:
            application/json:
              schema: { $ref: "#/components/schemas/StageReport" }
        "404": { $ref: "#/components/responses/Error" }
  /ortesis/actual/flujo:
    post:
      tags: [etapas]
      summary: Ejecuta el flujo completo y, si se pide, exporta (CU-09)
      requestBody:
        required: false
        content:
          application/json:
            schema:
              type: object
              properties:
                desde: { $ref: "#/components/schemas/StageName" }
                exportar: { $ref: "#/components/schemas/ExportRequest" }
      responses:
        "202":
          description: Tarea creada
          content:
            application/json:
              schema: { $ref: "#/components/schemas/Task" }
        "409": { $ref: "#/components/responses/Error" }
        "422": { $ref: "#/components/responses/Error" }
  /ortesis/actual/reparacion/linea-recorte:
    post:
      tags: [etapas]
      summary: Vista previa de la línea de recorte del contorno (RF-35, CU-02)
      requestBody:
        required: false
        content:
          application/json:
            schema: { $ref: "#/components/schemas/TrimParams" }
      responses:
        "200":
          description: Línea de recorte sobre la malla reparada
          content:
            application/json:
              schema: { $ref: "#/components/schemas/TrimLinePreview" }
        "404": { $ref: "#/components/responses/Error" }
        "422": { $ref: "#/components/responses/Error" }
  /ortesis/actual/reparacion/zona:
    post:
      tags: [etapas]
      summary: Vista previa de una zona de relleno (RF-36, CU-02)
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: "#/components/schemas/FillZone" }
      responses:
        "200":
          description: Lo que abarca la zona
          content:
            application/json:
              schema: { $ref: "#/components/schemas/ZoneSelection" }
        "404": { $ref: "#/components/responses/Error" }
        "422": { $ref: "#/components/responses/Error" }
  /ortesis/actual/lineas/proyectar:
    post:
      tags: [patrones]
      summary: Proyecta los puntos de una línea sobre la superficie (CU-05)
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [puntos]
              properties:
                puntos:
                  type: array
                  minItems: 2
                  items: { $ref: "#/components/schemas/Point" }
                cerrada: { type: boolean, default: false }
      responses:
        "200":
          description: Polilínea sobre la malla
          content:
            application/json:
              schema: { $ref: "#/components/schemas/ProjectedLine" }
        "422": { $ref: "#/components/responses/Error" }
  /ortesis/actual/patrones/vista-previa:
    post:
      tags: [patrones]
      summary: Calcula una vista previa del patrón sin perforar (RF-23)
      responses:
        "202":
          description: Tarea creada; el resultado se lee con malla?etapa=vista_previa_patrones
          content:
            application/json:
              schema: { $ref: "#/components/schemas/Task" }
        "409": { $ref: "#/components/responses/Error" }
        "422": { $ref: "#/components/responses/Error" }
  /ortesis/actual/exportar:
    post:
      tags: [ortesis]
      summary: Escribe la pieza validada como STL binario (CU-06)
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: "#/components/schemas/ExportRequest" }
      responses:
        "200":
          description: Archivo escrito
          content:
            application/json:
              schema:
                type: object
                required: [ruta, bytes]
                properties:
                  ruta: { type: string }
                  bytes: { type: integer }
        "409": { $ref: "#/components/responses/Error" }
        "422": { $ref: "#/components/responses/Error" }
  /tareas/{id}:
    parameters:
      - name: id
        in: path
        required: true
        schema: { type: string }
    get:
      tags: [tareas]
      summary: Estado de una tarea
      responses:
        "200":
          description: Tarea
          content:
            application/json:
              schema: { $ref: "#/components/schemas/Task" }
        "404": { $ref: "#/components/responses/Error" }
    delete:
      tags: [tareas]
      summary: Pide cancelar la tarea (cooperativa)
      responses:
        "202": { description: Cancelación solicitada; llega el evento tarea_cancelada }
        "404": { $ref: "#/components/responses/Error" }
  /configuraciones/guardar:
    post:
      tags: [configuraciones]
      summary: Guarda la configuración vigente en un .ortesis.json (CU-07)
      requestBody:
        required: false
        content:
          application/json:
            schema:
              type: object
              properties:
                ruta: { type: [string, "null"], description: Vacía = sobrescribir la ruta ya usada }
                sobrescribir: { type: boolean, default: false }
      responses:
        "200":
          description: Guardada
          content:
            application/json:
              schema:
                type: object
                required: [ruta]
                properties:
                  ruta: { type: string }
        "409": { $ref: "#/components/responses/Error" }
        "422": { $ref: "#/components/responses/Error" }
  /configuraciones/abrir:
    post:
      tags: [configuraciones]
      summary: Abre un .ortesis.json y su STL de origen (CU-08)
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [ruta]
              properties:
                ruta: { type: string }
                ruta_stl: { type: string, description: Otra ubicación del STL si se movió }
                aceptar_huella_distinta: { type: boolean, default: false }
      responses:
        "200":
          description: Ortesis abierta con todas las etapas pendientes
          content:
            application/json:
              schema: { $ref: "#/components/schemas/OrthosisState" }
        "404": { $ref: "#/components/responses/Error" }
        "409": { $ref: "#/components/responses/Error" }
        "422": { $ref: "#/components/responses/Error" }
components:
  securitySchemes:
    sessionToken:
      type: http
      scheme: bearer
      description: Token aleatorio generado en cada arranque
  parameters:
    Stage:
      name: etapa
      in: path
      required: true
      schema: { $ref: "#/components/schemas/StageName" }
  responses:
    Error:
      description: Error con causa y acción sugerida
      content:
        application/json:
          schema: { $ref: "#/components/schemas/ApiError" }
  schemas:
    StageName:
      type: string
      enum: [reparacion, suavizado_previo, engrosado, suavizado_final, patrones, validacion]
    StageStatus:
      type: string
      enum: [pendiente, ejecutando, completada, obsoleta, fallida, cancelada]
    Point:
      type: array
      items: { type: number }
      minItems: 3
      maxItems: 3
    MeshSummary:
      type: object
      required: [vertices, caras, dimensiones_mm, cerrada, huella]
      properties:
        vertices: { type: integer }
        caras: { type: integer }
        dimensiones_mm: { $ref: "#/components/schemas/Point" }
        cerrada: { type: boolean }
        huella: { type: string }
    StageState:
      type: object
      required: [etapa, estado]
      properties:
        etapa: { $ref: "#/components/schemas/StageName" }
        estado: { $ref: "#/components/schemas/StageStatus" }
        duracion_s: { type: [number, "null"] }
        advertencias: { type: array, items: { $ref: "#/components/schemas/StageWarning" } }
        error: { oneOf: [{ $ref: "#/components/schemas/ApiError" }, { type: "null" }] }
    OrthosisState:
      type: object
      required: [origen, etapas, guardado, tarea]
      properties:
        origen:
          type: object
          required: [ruta_stl, resumen]
          properties:
            ruta_stl: { type: string }
            resumen: { $ref: "#/components/schemas/MeshSummary" }
        ruta_configuracion: { type: [string, "null"] }
        guardado: { type: string, enum: [sin_guardar, guardada, modificada] }
        etapas: { type: array, items: { $ref: "#/components/schemas/StageState" }, minItems: 6, maxItems: 6 }
        tarea: { oneOf: [{ $ref: "#/components/schemas/Task" }, { type: "null" }] }
        exportable: { type: boolean }
    Task:
      type: object
      required: [id, estado, etapas]
      properties:
        id: { type: string }
        estado: { type: string, enum: [en_cola, ejecutando, completada, fallida, cancelada] }
        etapas: { type: array, items: { $ref: "#/components/schemas/StageName" } }
        etapa_actual: { oneOf: [{ $ref: "#/components/schemas/StageName" }, { type: "null" }] }
        progreso: { type: number, minimum: 0, maximum: 1 }
        error: { oneOf: [{ $ref: "#/components/schemas/ApiError" }, { type: "null" }] }
    Diagnosis:
      type: object
      required: [fallos]
      properties:
        fallos:
          type: array
          items:
            type: object
            required: [codigo, cantidad]
            properties:
              codigo: { type: string, pattern: "^F-(0[1-9]|1[0-2])$" }
              cantidad: { type: integer, minimum: 0 }
        huecos:
          type: array
          items:
            type: object
            properties:
              perimetro_mm: { type: number }
              se_rellenara: { type: boolean }
    Metrics:
      type: object
      properties:
        hausdorff_mm: { type: number }
        desviacion_media_mm: { type: number }
        cambio_volumen_pct: { type: number }
        grosor_min_mm: { type: number }
    StageReport:
      type: object
      required: [etapa, metricas]
      properties:
        etapa: { $ref: "#/components/schemas/StageName" }
        metricas: { $ref: "#/components/schemas/Metrics" }
        antes: { type: object, additionalProperties: { type: integer } }
        despues: { type: object, additionalProperties: { type: integer } }
        comprobaciones:
          type: array
          items:
            type: object
            required: [codigo, aprobada]
            properties:
              codigo: { type: string, enum: [cerrada, manifold, autointersecciones, invasion, grosor_minimo] }
              aprobada: { type: boolean }
              detalle: { type: string }
        recorte:
          type: [object, "null"]
          properties:
            area_recortada_mm2: { type: number }
            recorte_max_mm: { type: number }
        zonas:
          type: array
          items:
            type: object
            properties:
              indice: { type: integer }
              toca_contorno: { type: boolean }
              desplazamiento_max_mm: { type: number }
              area_mm2: { type: number }
        advertencias: { type: array, items: { $ref: "#/components/schemas/StageWarning" } }
    TrimParams:
      type: object
      properties:
        activo: { type: boolean }
        escala_mm: { type: number, minimum: 2, maximum: 20 }
        recorte_min_mm: { type: number, minimum: 0, maximum: 10 }
        recortes_extra:
          type: array
          items:
            type: object
            required: [punto, profundidad_mm, ancho_mm]
            properties:
              punto: { $ref: "#/components/schemas/Point" }
              profundidad_mm: { type: number, minimum: 0, maximum: 15 }
              ancho_mm: { type: number, minimum: 1, maximum: 30 }
    TrimLinePreview:
      type: object
      required: [polilinea, area_recortada_mm2, recorte_max_mm]
      properties:
        polilinea: { type: array, items: { $ref: "#/components/schemas/Point" } }
        area_recortada_mm2: { type: number }
        recorte_max_mm: { type: number }
    FillZone:
      type: object
      required: [centro, radio_mm]
      properties:
        centro: { $ref: "#/components/schemas/Point" }
        radio_mm: { type: number, minimum: 2, maximum: 40 }
        margen_contorno_mm: { type: number, minimum: 0, maximum: 10, default: 4 }
    ZoneSelection:
      type: object
      required: [vertices, area_mm2, toca_contorno, borde]
      properties:
        vertices: { type: integer }
        area_mm2: { type: number }
        toca_contorno: { type: boolean }
        borde: { type: array, items: { $ref: "#/components/schemas/Point" } }
    ProjectedLine:
      type: object
      required: [polilinea, valida]
      properties:
        polilinea: { type: array, items: { $ref: "#/components/schemas/Point" } }
        longitud_mm: { type: number }
        valida: { type: boolean }
        motivo: { type: [string, "null"], description: Por qué no es válida (no cierra ni llega de borde a borde) }
    ExportRequest:
      type: object
      required: [ruta_destino]
      properties:
        ruta_destino: { type: string }
        sobrescribir: { type: boolean, default: false }
    FileList:
      type: object
      required: [ruta, entradas]
      properties:
        ruta: { type: string }
        padre: { type: [string, "null"] }
        entradas:
          type: array
          items:
            type: object
            required: [nombre, tipo]
            properties:
              nombre: { type: string }
              tipo: { type: string, enum: [carpeta, stl, configuracion] }
              bytes: { type: integer }
    StageWarning:
      type: object
      required: [codigo, mensaje]
      properties:
        codigo: { type: string }
        mensaje: { type: string }
    ApiError:
      type: object
      required: [codigo, mensaje]
      properties:
        codigo: { type: string, examples: [STL_NO_BINARIO] }
        mensaje: { type: string }
        etapa: { type: [string, "null"] }
        causa: { type: [string, "null"] }
        accion: { type: [string, "null"] }
    OrthosisConfig:
      description: Esquema JSON 2020-12 de la sección 7.3 de la propuesta
      $ref: "https://ortesislab.local/esquemas/ortesis.schema.json"
```

El canal `/eventos` no aparece porque OpenAPI no describe WebSocket; sus mensajes están en la sección 5. `OrthosisConfig` apunta al esquema 7.3 de la propuesta, que se empaqueta con el servidor; la URL es solo un identificador y nunca se descarga.

## 8. Trazabilidad

Cada caso de uso tiene al menos una ruta, y ninguna ruta existe sin un caso de uso que la pida.

| Caso de uso | Rutas | RF |
| --- | --- | --- |
| CU-01 Importar escaneo STL | `GET /archivos`, `POST /ortesis`, `GET /malla?etapa=origen`, `POST /reescalar` | RF-01 a RF-03 |
| CU-02 Diagnosticar y reparar | `POST /diagnostico`, `POST /reparacion/linea-recorte`, `POST /reparacion/zona`, `PATCH /etapas/reparacion/parametros`, `POST /etapas/reparacion/ejecutar`, `GET /etapas/reparacion/reporte` | RF-06 a RF-09, RF-35, RF-36 |
| CU-03 Generar grosor y bordes | `PATCH` y `POST …/etapas/engrosado/…` | RF-10 a RF-13 |
| CU-04 Suavizar malla | `PATCH` y `POST …/etapas/suavizado_previo/…` y `…/suavizado_final/…`, `DELETE /tareas/{id}` | RF-14 a RF-18, RF-33, RF-37 |
| CU-05 Aplicar patrón | `POST /lineas/proyectar`, `POST /patrones/vista-previa`, `PATCH` y `POST …/etapas/patrones/…` | RF-20 a RF-24 |
| CU-06 Validar y exportar | `POST /etapas/validacion/ejecutar`, `GET /etapas/validacion/reporte`, `POST /exportar` | RF-25 a RF-27 |
| CU-07 Guardar configuración | `POST /configuraciones/guardar` | RF-29 |
| CU-08 Abrir y regenerar | `GET /archivos`, `POST /configuraciones/abrir` | RF-30 |
| CU-09 Flujo automático | `POST /flujo`, `GET /tareas/{id}`, `DELETE /tareas/{id}`, `WS /eventos` | RF-31 a RF-33 |
| Todos | `GET /ortesis/actual`, `GET /malla`, `GET` y `PUT /configuracion`, `GET /salud` | RF-02, RF-04, RF-05 |

RF-34 (lotes) no usa la API: la CLI llama al núcleo directamente.
