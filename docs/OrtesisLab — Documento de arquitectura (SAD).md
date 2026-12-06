# OrtesisLab — Documento de arquitectura (SAD)

Nov 27, 2026 · @Mateo

## 1. Introducción

OrtesisLab es una aplicación web local de cuatro capas en la que un núcleo geométrico en Python hace todo el trabajo pesado, y el navegador solo muestra y edita. Este documento describe esa arquitectura con el modelo 4+1 y los niveles 1 y 2 de C4, y justifica cada decisión importante.

### 1.1 Alcance

Cubre la versión 1 definida en la [SRS](https://claude.ai/artifact/Y38wFxAuTwQh3SrBEgBC4x). El detalle de clases está en el [SDD](https://claude.ai/artifact/Sn6M5NT19SjLseeAaeNcpG); las rutas del servidor, en la [especificación de API](https://claude.ai/artifact/RhN7mnQy4mGLkcnZvXLjqC); y el cálculo geométrico, en la [especificación de algoritmos](https://claude.ai/artifact/DFWJvqfiXRYDuabzM59Fp7).

### 1.2 Interesados y preocupaciones

| Interesado | Preocupación principal | Vista que la responde |
| --- | --- | --- |
| Diseñador de ortesis | Que la pieza ajuste y salga imprimible; que la interfaz responda | Escenarios, procesos |
| Desarrollador | Agregar algoritmos sin romper el resto; probar el núcleo aislado | Lógica, desarrollo |
| Evaluador (validación) | Reproducibilidad y verificación de cada requisito | Lógica, decisiones |
| Responsable de privacidad | Que los escaneos de pacientes no salgan del equipo | Física, contexto |

## 2. Impulsores y restricciones

Cinco atributos de calidad guían la arquitectura; el resto son restricciones fijas.

| Impulsor | Requisito | Efecto en la arquitectura |
| --- | --- | --- |
| Calidad de malla y fidelidad | RNF-01, RNF-02 | Validación como etapa obligatoria antes de exportar |
| Reproducibilidad | RNF-04 | Etapas deterministas con semilla fija y parámetros versionados |
| Rendimiento e interactividad | RNF-05, RNF-06 | Cálculo pesado fuera del hilo del servidor; visor en GPU (WebGL) |
| Fiabilidad | RNF-09, RF-32 | Resultado inmutable por etapa y caché para repetir desde la etapa N |
| Mantenibilidad | RNF-12, RNF-13 | Núcleo independiente de la interfaz, algoritmos intercambiables |

| Restricción | Origen |
| --- | --- |
| Todo local; servidor solo en 127.0.0.1; sin internet | R-01, RNF-10, DIS-05 |
| Entrada y salida en STL binario | R-02, R-03 |
| Windows 10/11 de 64 bits; navegadores actuales | R-04, RNF-11 |
| Núcleo en Python 3 sobre bibliotecas existentes | R-05 |
| Un usuario y una ortesis abierta a la vez | R-07 |

## 3. Vista de contexto (C4 nivel 1)

El sistema tiene un solo usuario y ninguna integración directa: el escáner y el slicer solo se conectan a través de archivos.

```mermaid
---
title: "OrtesisLab solo intercambia archivos con el mundo exterior"
---
flowchart LR
    DIS(["Diseñador de ortesis<br/><i>[Persona]</i><br/>prepara la pieza"])
    ESC["Escáner 3D<br/><i>[Externo]</i><br/>escanea el yeso"]
    SLI["Slicer<br/><i>[Externo]</i><br/>genera el G-code"]
    subgraph EQ["Equipo del diseñador · sin internet"]
        SYS["<b>OrtesisLab</b><br/><i>[Sistema de software]</i><br/>repara, recorta, suaviza, engrosa,<br/>perfora y valida la ortesis"]
        FS[("Sistema de archivos<br/><i>[Externo]</i><br/>STL, .ortesis.json, exportados")]
    end
    DIS -->|"usa desde el navegador"| SYS
    ESC -->|"deja el STL"| FS
    SYS <-->|"lee el STL · escribe STL y .ortesis.json"| FS
    FS -->|"STL final"| SLI
    classDef ext stroke-dasharray: 5 5
    class ESC,SLI,FS ext
```

Los elementos con borde punteado son externos al sistema. El límite punteado grande marca lo que nunca sale del equipo.

## 4. Vista de contenedores (C4 nivel 2)

Cinco contenedores propios corren en el mismo equipo. Solo el núcleo geométrico toca las bibliotecas de geometría, y solo el servidor toca los archivos del diseñador.

```mermaid
---
title: "El servidor local coordina y el núcleo geométrico hace el cálculo"
---
flowchart TB
    DIS(["Diseñador de ortesis<br/><i>[Persona]</i>"])
    subgraph OL["OrtesisLab · equipo del diseñador, sin internet"]
        WEB["Interfaz web<br/><i>[React, TypeScript, Three.js]</i><br/>visor 3D, parámetros y reportes"]
        SRV["Servidor local<br/><i>[Python, FastAPI, 127.0.0.1]</i><br/>API, orquestador y tareas"]
        WRK["Proceso trabajador<br/><i>[Python, proceso separado]</i><br/>ejecuta una etapa a la vez"]
        CORE["<b>Núcleo geométrico</b><br/><i>[Biblioteca Python]</i><br/>etapas, algoritmos y métricas"]
        CLI["CLI por lotes<br/><i>[Python]</i><br/>RF-34 (Could)"]
        TMP[("Carpeta temporal<br/><i>[Archivos de sesión]</i><br/>se borra al cerrar")]
    end
    FILES[("Archivos del equipo<br/><i>[Externo]</i><br/>STL y .ortesis.json")]
    LIBS["Bibliotecas de geometría<br/><i>[Externas]</i><br/>PyMeshLab, trimesh, manifold3d"]
    DIS -->|"usa en el navegador"| WEB
    WEB <-->|"HTTP y eventos, 127.0.0.1"| SRV
    SRV <-->|"tareas y progreso (cola)"| WRK
    WRK -->|"llama"| CORE
    CLI -->|"llama"| CORE
    SRV <-->|"lee y escribe"| FILES
    SRV <-->|"resultados"| TMP
    CORE -->|"usa"| LIBS
    classDef ext stroke-dasharray: 5 5
    class FILES,LIBS,DIS ext
```

| Contenedor | Tecnología | Responsabilidad |
| --- | --- | --- |
| Interfaz web | React, TypeScript, Three.js | Mostrar, editar y comunicar; no calcula geometría |
| Servidor local | Python, FastAPI | API en 127.0.0.1, sesión de la ortesis, orquestación y archivos |
| Proceso trabajador | Python | Ejecutar etapas aisladas para poder cancelarlas |
| Núcleo geométrico | Biblioteca Python | Todo el cálculo de mallas |
| CLI por lotes | Python | Procesar varias configuraciones sin interfaz |

## 5. Vista lógica

Cada contenedor se divide en componentes con una sola responsabilidad; el núcleo no conoce al servidor ni a la interfaz.

### 5.1 Interfaz web

| Componente | Responsabilidad |
| --- | --- |
| Visor 3D | Dibuja la malla con WebGL, resalta fallos, zonas y desviación, y captura los clics para trazar líneas |
| Panel de etapas | Muestra las seis etapas, su estado y permite ejecutarlas o repetirlas |
| Panel de parámetros | Edita los parámetros de la etapa activa con su rango y ayuda |
| Editor de líneas y zonas | Crea, mueve y borra puntos de línea; asigna patrón a cada zona |
| Panel de reportes | Muestra reportes de reparación, desviación, grosor y validación |
| Cliente de API | Llama a la API por HTTP y recibe eventos de progreso |
| Almacén de estado | Única fuente de verdad del lado del navegador |

### 5.2 Servidor local

| Componente | Responsabilidad |
| --- | --- |
| Rutas de API | Traduce HTTP a llamadas de servicio y valida entradas |
| Guardia de seguridad | Acepta solo peticiones con Host 127.0.0.1, el origen propio y el token de sesión |
| Servicio de ortesis | Mantiene la única ortesis abierta y su configuración vigente |
| Orquestador | Encadena las etapas, decide qué recalcular y guarda el resultado de cada una |
| Gestor de tareas | Envía trabajo al proceso de cálculo, controla una tarea a la vez y la cancelación |
| Publicador de eventos | Reenvía el progreso y los avisos al navegador |
| Repositorio de configuración | Lee, valida, migra y escribe el `.ortesis.json` de forma atómica |
| Acceso a archivos | Navega carpetas, lee el STL y escribe exportaciones sin tocar el original |

### 5.3 Núcleo geométrico

| Componente | Responsabilidad |
| --- | --- |
| Modelo | Malla, configuración de la ortesis, líneas y zonas |
| Etapas | Reparación, suavizado, engrosado, patrones y validación con una interfaz común |
| Algoritmos | Estrategias intercambiables por etapa (por ejemplo, Laplacian, Taubin y HC), más la línea de recorte del contorno y el relleno de zonas de la reparación |
| Métricas | Desviación, volumen, grosor y nervio mínimo |
| E/S de mallas | Lectura y escritura de STL binario y huella SHA-256 |

La línea de comandos (RF-34) usa el núcleo directamente, sin servidor.

## 6. Vista de procesos

El servidor nunca calcula geometría: un proceso trabajador separado hace el cálculo, y así la interfaz sigue respondiendo y una etapa se puede cancelar.

| Proceso o hilo | Qué hace |
| --- | --- |
| Proceso del servidor (asíncrono) | Atiende HTTP y eventos; guarda los resultados de cada etapa |
| Proceso trabajador (uno) | Ejecuta una etapa a la vez con el núcleo geométrico |
| Hilo principal del navegador | Interfaz y dibujo del visor |
| *Web Worker* del navegador | Convierte la malla binaria en buffers para el visor sin congelar la interfaz |

Ciclo de una tarea:

1. El navegador pide ejecutar una etapa o el flujo completo; el servidor responde de inmediato con el identificador de la tarea.
2. El gestor de tareas envía la etapa al trabajador con su entrada y parámetros. Si ya hay una tarea en curso, responde con conflicto (R-07).
3. El trabajador informa el progreso por una cola; el publicador lo reenvía al navegador.
4. Al terminar, el resultado se guarda como inmutable y queda disponible para la etapa siguiente.

La cancelación es cooperativa: el trabajador revisa una bandera entre iteraciones. Si no responde en 5 segundos (*propuesta*), el servidor termina el proceso y lo reinicia; los resultados de etapas anteriores no se pierden porque viven en el servidor.

## 7. Vista de desarrollo

Un solo repositorio con cuatro paquetes y reglas de dependencia verificadas automáticamente. Los nombres de módulos, paquetes y carpetas van en inglés; el detalle de cada módulo está en el SDD.

```text
ortesislab/
  core/          núcleo geométrico (sin dependencias de server ni web)
    model/  stages/  algorithms/  metrics/  io/
  server/        API local, servicios, tareas y seguridad
  cli/           ejecución por lotes
  web/           interfaz (React + TypeScript + Three.js)
  tests/         pruebas de core, server y extremo a extremo; mallas de prueba
  docs/
```

| Regla | Consecuencia |
| --- | --- |
| `web` solo habla con `server` por HTTP | La interfaz se puede cambiar sin tocar el cálculo |
| `server` y `cli` dependen de `core`; `core` no depende de nadie del proyecto | El núcleo se prueba aislado (RNF-13) |
| Solo `core/algorithms` importa las bibliotecas de geometría | Cambiar de biblioteca afecta un solo paquete |

Las reglas se comprueban en integración continua con un verificador de importaciones (por ejemplo, import-linter).

## 8. Vista física

Todo corre en un solo equipo: el del diseñador.

| Elemento | Detalle |
| --- | --- |
| Ejecutable | Un paquete creado con PyInstaller que incluye Python, el servidor, el núcleo y la interfaz ya compilada |
| Arranque | Elige un puerto libre, genera un token de sesión, inicia el servidor en 127.0.0.1 y abre el navegador predeterminado |
| Carpetas del diseñador | STL de origen, archivos `.ortesis.json` y exportaciones |
| Carpeta temporal | Resultados intermedios de la sesión; se borra al cerrar |
| Red | Ninguna conexión saliente (RNF-10) |
| Equipo de referencia | Acer Predator Triton 500 SE, i7 de 13.ª generación, 32 GB de RAM |

## 9. Escenarios

Los casos de uso más exigentes recorren todas las vistas; sus diagramas de secuencia están en la [especificación de casos de uso](https://claude.ai/artifact/DDk6aenG4AxY1bPf8mshxr).

| Escenario | Recorrido por la arquitectura | Atributo que pone a prueba |
| --- | --- | --- |
| CU-01 Importar | Navegador → API → acceso a archivos → núcleo valida → malla binaria al visor | Fiabilidad, rendimiento de carga |
| CU-04 Suavizar con cancelación | API → gestor de tareas → trabajador; cancelación cooperativa | Interactividad, fiabilidad |
| CU-09 Flujo automático | Orquestador encola seis etapas; progreso por eventos; resultado por etapa en caché | Rendimiento, reproducibilidad |
| CU-06 Exportar | Validación obligatoria → escritura en la carpeta elegida | Calidad de malla |
| CU-08 Reabrir | Repositorio valida el JSON → acceso a archivos compara la huella | Reproducibilidad |

## 10. Decisiones de arquitectura

Diez decisiones fijan la forma del sistema; cambiar cualquiera de ellas obliga a revisar este documento.

| ADR | Decisión | Alternativas descartadas | Por qué | Consecuencias |
| --- | --- | --- | --- | --- |
| ADR-01 | Aplicación web local: navegador + servidor en 127.0.0.1 | Escritorio con Qt; aplicación en la nube | Interfaz moderna con WebGL y datos que no salen del equipo | Hay que proteger el servidor local contra otros sitios del navegador (ADR-09) |
| ADR-02 | Núcleo en Python sobre bibliotecas de geometría | C++ con CGAL | Prototipo rápido y bibliotecas maduras | Riesgo de rendimiento; C++ solo para partes críticas si falla RNF-05 |
| ADR-03 | Flujo como cadena de etapas con resultado inmutable por etapa | Un solo proceso monolítico | Repetir desde la etapa N sin recalcular (RF-32) | Más memoria; se mitiga guardando resultados en la carpeta temporal |
| ADR-04 | Algoritmos como estrategias con interfaz común | Condicionales por tipo | Agregar un algoritmo sin tocar el orquestador (RNF-12) | Se define y mantiene una interfaz por tipo de etapa |
| ADR-05 | Booleanas de patrones con manifold3d | CGAL, booleanas de trimesh | Garantiza salida *manifold* (RNF-01) | Dependencia adicional; revisar licencia |
| ADR-06 | El servidor lee y escribe archivos por ruta | Subir el STL desde el navegador | Permite guardar `ruta_stl` y reabrir (CU-08) | El servidor ofrece su propio selector de carpetas |
| ADR-07 | Cálculo en un proceso trabajador separado | Hilos dentro del servidor | Cancelación segura y servidor siempre disponible | Las mallas se copian entre procesos; se usan buffers binarios |
| ADR-08 | Mallas por HTTP en binario; parámetros y reportes en JSON | Todo en JSON | Mallas de 1 000 000 de caras en tamaño razonable | Dos formatos de respuesta en la API |
| ADR-09 | Token de sesión y verificación de Host y Origin | Sin protección por ser local | Evita que una página web cualquiera use la API local | El token se pasa al abrir el navegador |
| ADR-10 | Recorte del contorno y relleno de zonas dentro de la etapa de reparación; su resultado es la referencia de la piel | Hacerlos en el suavizado; mover el borde existente | El relleno mueve la superficie hasta unos 3 mm y la tolerancia del suavizado lo desharía; recortar no agrega material donde no hay escaneo (RN-13, RN-14) | Cambiar el recorte o una zona deja obsoletas todas las etapas; las zonas se guardan en el `.ortesis.json` para regenerar igual |

## 11. Atributos de calidad y riesgos

Cada atributo prioritario tiene al menos una táctica concreta en la arquitectura.

| Atributo | Táctica | Dónde |
| --- | --- | --- |
| Calidad de malla (RNF-01) | Validación obligatoria; booleanas robustas | Etapa de validación; ADR-05 |
| Fidelidad (RNF-02) | Protección de la cara interna después de cada suavizado y engrosado | Núcleo, etapas |
| Reproducibilidad (RNF-04) | Semilla fija, parámetros en JSON versionado, algoritmos deterministas | Modelo, repositorio de configuración |
| Rendimiento (RNF-05, RNF-06) | Proceso trabajador; caché por etapa; visor en GPU; conversión en *Web Worker* | Procesos; interfaz |
| Fiabilidad (RNF-09) | Resultados inmutables; escritura atómica; el original nunca se abre en escritura | Orquestador; acceso a archivos |
| Privacidad (RNF-10) | 127.0.0.1, token, sin conexiones salientes | Guardia de seguridad; vista física |
| Mantenibilidad (RNF-12, RNF-13) | Capas con reglas de dependencia verificadas; estrategias | Vista de desarrollo |

| Riesgo técnico | Impacto en la arquitectura | Respuesta prevista |
| --- | --- | --- |
| Python no alcanza RNF-05 en patrones o engrosado | Etapas lentas | Medir en F1; llevar la parte crítica a C++ o a una biblioteca compilada |
| Copiar mallas grandes entre procesos | Latencia y memoria | Memoria compartida o archivos temporales en lugar de serializar |
| Licencia GPL de PyMeshLab | Puede impedir ciertos usos de distribución | Revisar antes de F1; alternativa trimesh u Open3D |
| Resultados intermedios llenan la memoria | Caída del trabajador | Guardar resultados en la carpeta temporal y conservar solo el último en memoria |
