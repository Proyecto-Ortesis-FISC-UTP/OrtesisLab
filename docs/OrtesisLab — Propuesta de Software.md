# OrtesisLab — Propuesta de Software

Nov 27, 2026 · @Mateo

## 1. Introducción

OrtesisLab convierte el escaneo STL de un molde de yeso de una mano en una ortesis personalizada, parametrizada y lista para imprimir en 3D. Este documento fija qué debe hacer el sistema antes de empezar a construirlo: requisitos, casos de uso, datos, arquitectura y plan de validación.

### 1.1 Propósito del documento

Servir como especificación de requisitos de software (SRS) y propuesta técnica. Sirve de referencia común para diseñar, implementar y probar el sistema, y para decidir si un cambio está dentro o fuera del alcance.

### 1.2 Alcance del producto

El sistema recibe una malla de superficie sin grosor (STL) proveniente del escaneo de un yeso. La repara, le da grosor, la suaviza, le aplica un patrón de diseño y entrega un sólido cerrado exportable a un software de laminado (slicer). Cada ortesis guarda su configuración para poder regenerarla.

### 1.3 Convenciones

- **RF-xx**: requisito funcional. **RNF-xx**: requisito no funcional. **CU-xx**: caso de uso. **O-x**: objetivo.
- Prioridad según MoSCoW: **Must** (imprescindible), **Should** (importante), **Could** (deseable), **Won't** (fuera de esta versión).
- Las cifras marcadas como *propuesta* son metas iniciales que deben confirmarse con pruebas reales.
- Unidades: milímetros (mm) para toda medida geométrica.

### 1.4 Referencias

- OrtesisLab — Documento de Fundación (ideas iniciales, alcance y tabla de fallos de malla).
- ISO/IEC/IEEE 29148 — Ingeniería de requisitos (estructura de esta SRS, sucesora de IEEE 830).
- G. Taubin (1995), *A signal processing approach to fair surface design* — suavizado λ/μ.
- J. Vollmer, R. Mencl, H. Müller (1999), *Improved Laplacian smoothing of noisy surface meshes* — HC Laplacian.
- S. Fleishman, I. Drori, D. Cohen-Or (2003), *Bilateral mesh denoising* — filtrado bilateral.
- P. Liepa (2003), *Filling holes in meshes* — relleno de huecos y de zonas eliminadas.
- P. Eilers (2003), *A perfect smoother* — suavizador de Whittaker usado en la línea de recorte.
- M. Botsch, L. Kobbelt (2004), *An intuitive framework for real-time freeform modeling* — fairing biarmónico.

## 2. Descripción general

OrtesisLab es una aplicación web local para un único diseñador que automatiza el paso de “escaneo crudo” a “pieza imprimible”, sin manejar usuarios, costos ni historiales.

### 2.1 Objetivos

| ID | Objetivo |
| --- | --- |
| O-1 | Filtrar y corregir los fallos de la malla inicial del escaneo. |
| O-2 | Agregar grosor a la malla inicial y cerrar sus bordes para obtener un sólido. |
| O-3 | Suavizar la malla para eliminar ruido del escaneo e imperfecciones del yeso. |
| O-4 | Colocar patrones de diseño sobre la malla engrosada. |
| O-5 | Automatizar los pasos anteriores en un flujo reproducible. |
| O-6 | Guardar la configuración de cada ortesis para poder regenerarla. |

### 2.2 Perspectiva del producto

Es un sistema independiente que se ubica entre dos herramientas externas: el escaneo 3D (que produce el STL de entrada) y el slicer (que recibe el STL de salida para imprimir). No se integra directamente con ninguna de las dos; el intercambio es por archivos.

### 2.3 Alcance

| Incluido | Excluido (Won't) |
| --- | --- |
| Corrección automática de fallos de malla | Gestión de usuarios, roles o inicio de sesión |
| Recorte suave del contorno y corrección de defectos locales del yeso | Edición libre de la malla (esculpido) |
| Suavizado multipasada (Laplacian, Taubin, HC Laplacian) | Cálculo de costos de impresión |
| Engrosado y generación de bordes | Historial de versiones de configuración |
| Patrones Voronoi, hexagonal, diamante, cuadrado y macizo | Escaneo 3D (el STL llega ya generado) |
| Almacenamiento de configuración por ortesis | Laminado (slicing) y control de impresora |
| Validación y exportación de la pieza imprimible | Expediente clínico del paciente |

### 2.4 Usuario

| Perfil | Descripción | Conocimientos esperados |
| --- | --- | --- |
| Diseñador de ortesis | Persona que recibe el escaneo del yeso y prepara la pieza para imprimir. Es el único usuario del sistema. | Conceptos básicos de mallas 3D e impresión 3D; no necesita programar. |

### 2.5 Restricciones

- La entrada es un STL de superficie abierta, sin grosor, en milímetros.
- La salida debe ser un sólido cerrado (*watertight*) y *manifold*, imprimible sin reparación adicional en el slicer.
- Todo el procesamiento ocurre en el equipo local; los escaneos son datos de pacientes y no salen de la máquina.
- El archivo STL original nunca se modifica: el sistema trabaja sobre copias.

### 2.6 Supuestos y dependencias

- El escaneo del yeso representa la superficie que estará en contacto con la piel (cara interna de la ortesis); el grosor se agrega hacia afuera. Confirmado por el diseñador.
- El escaneo cubre una sola mano y ya viene recortado aproximadamente a la zona de la ortesis.
- Se usarán bibliotecas de geometría existentes para las operaciones base en lugar de implementarlas desde cero.

## 3. Flujo de procesamiento propuesto

El escaneo pasa por ocho etapas en orden fijo, con suavizado antes y después de engrosar; cada una lee sus parámetros de la configuración de la ortesis y entrega su resultado a la siguiente.

```mermaid
---
title: "Ocho etapas llevan el escaneo crudo a una pieza imprimible"
---
flowchart TD
    E1["1 · Importar STL<br/>lee STL binario y muestra la malla"]
    E2["2 · Reparar malla<br/>F-01 a F-12 y relleno de huecos<br/>recorte suave del contorno<br/>eliminar y rellenar zonas"]
    E3["3 · Suavizar (previo)<br/>superficie abierta, antes de engrosar<br/>remallado y tolerancia opcionales"]
    E4["4 · Engrosar<br/>grosor y holgura en mm, cierra bordes"]
    E5["5 · Suavizar (final)<br/>sólido cerrado, después de engrosar"]
    E6["6 · Aplicar patrón<br/>un patrón por zona, zonas por líneas"]
    E7{"7 · Validar<br/>cara interna, manifold, grosor mínimo"}
    E8[/"8 · Exportar<br/>STL binario listo para imprimir"/]
    SL["Slicer (externo)<br/>genera el G-code"]
    E1 --> E2 --> E3 --> E4 --> E5 --> E6 --> E7
    E7 -->|"pasa"| E8 --> SL
    E7 -.->|"no pasa: repetir etapa"| E2
    classDef ext stroke-dasharray: 5 5
    class SL ext
```

En modo automático (RF-31) las etapas corren seguidas; en modo por etapas (RF-32) el diseñador revisa cada resultado y puede repetir una etapa con otros parámetros. Si la validación falla, el sistema indica qué etapa repetir y no exporta.

| Etapa | Entrada | Salida | Módulo |
| --- | --- | --- | --- |
| 1. Importar | Archivo STL binario del escaneo | Malla abierta en memoria | M1 |
| 2. Reparar | Malla abierta con fallos | Malla abierta limpia, con contorno suave y zonas corregidas + reporte | M2 |
| 3. Suavizar (previo) | Malla abierta limpia con ruido | Superficie suavizada + desviación | M4 |
| 4. Engrosar | Superficie suavizada | Sólido cerrado | M3 |
| 5. Suavizar (final) | Sólido cerrado | Sólido suavizado + desviación | M4 |
| 6. Patrón | Sólido suavizado | Sólido perforado por zonas (o macizo) | M5 |
| 7. Validar | Pieza final | Aprobada o lista de fallos | M6 |
| 8. Exportar | Pieza aprobada | Archivo STL binario | M6 |

La etapa 2 incluye, además de los fallos F-01 a F-12, el recorte suave del contorno (RF-35) y la eliminación y relleno de las zonas dañadas que marque el diseñador (RF-36). La etapa 3 puede empezar con un remallado isotrópico y permite a la cara interna bajar crestas de ruido hasta una tolerancia (RF-37).

## 4. Requisitos funcionales

El sistema tiene 36 requisitos funcionales en 8 módulos; 24 son Must y forman la primera versión utilizable.

### 4.1 M1 — Importación y visualización

| ID | Requisito | Prioridad |
| --- | --- | --- |
| RF-01 | Importar archivos STL en formato binario (los STL ASCII se rechazan con un mensaje claro). | Must |
| RF-02 | Mostrar la malla en un visor 3D con rotación, zoom y desplazamiento. | Must |
| RF-03 | Mostrar datos de la malla: vértices, caras, dimensiones (mm) y si es cerrada o abierta. | Must |
| RF-04 | Comparar visualmente dos estados de la malla (antes/después de una etapa), superpuestos o lado a lado. | Should |
| RF-05 | Mostrar un mapa de color de desviación entre dos estados de la malla. | Could |

### 4.2 M2 — Diagnóstico y reparación de la malla inicial

| ID | Requisito | Prioridad |
| --- | --- | --- |
| RF-06 | Diagnosticar la malla y reportar cuántos elementos presentan cada uno de los 12 fallos de la tabla 4.2.1. | Must |
| RF-07 | Corregir automáticamente cada fallo según la acción de la tabla 4.2.1, en un orden fijo. | Must |
| RF-08 | Permitir activar o desactivar la corrección de cada tipo de fallo y ajustar sus tolerancias. | Should |
| RF-09 | Generar un reporte de reparación con conteos antes y después. | Must |
| RF-35 | Recortar el borde del escaneo por una curva suave (línea de recorte) que queda siempre dentro de la superficie: elimina el dentado y las muescas del contorno sin agregar material. La escala de suavizado y el recorte mínimo son configurables, y el diseñador puede pedir recortes extra en puntos elegidos. | Must |
| RF-36 | Eliminar una zona dañada del escaneo (bulto, pliegue u hoyuelo), marcada por el diseñador con un punto y un radio, y rellenarla con una superficie que continúa la curvatura de alrededor. Si la zona toca el contorno, se recorta en lugar de rellenarse. | Must |

**Tabla 4.2.1 — Fallos a corregir (del Documento de Fundación)**

| # | Fallo | Acción del sistema |
| --- | --- | --- |
| F-01 | Vértices duplicados | Unificar dentro de una tolerancia de distancia |
| F-02 | Caras con área casi nula | Eliminar las caras bajo un umbral de área |
| F-03 | Caras duplicadas | Eliminar las copias |
| F-04 | Vértices o aristas sueltas | Eliminar |
| F-05 | Piezas separadas | Conservar la pieza más grande y eliminar el resto |
| F-06 | Normales erróneas | Recalcular |
| F-07 | Aristas compartidas por más de dos caras | Eliminar caras hasta que cada arista tenga solo dos |
| F-08 | Vértice con varios abanicos de caras | Duplicar el vértice por cada abanico |
| F-09 | Coordenadas o normales no finitas | Eliminar los elementos afectados |
| F-10 | Contorno que se toca en un vértice | Duplicar el vértice por cada lado del contorno |
| F-11 | Orientación inconsistente de caras | Reorientar según las caras vecinas |
| F-12 | Huecos en la superficie (bordes abiertos internos) | Rellenar automáticamente, siguiendo la curvatura vecina, los huecos con perímetro menor al umbral; el contorno exterior de la ortesis nunca se rellena y los huecos mayores se reportan |

### 4.3 M3 — Engrosado y bordes

| ID | Requisito | Prioridad |
| --- | --- | --- |
| RF-10 | Generar una superficie desplazada hacia afuera a un grosor configurable (mm) siguiendo las normales, sin mover la superficie interna hacia la piel. Antes de engrosar, desplazar la superficie interna hacia afuera según la holgura configurada (0 mm = sin holgura) para acolchado o ajuste. | Must |
| RF-11 | Cerrar el contorno uniendo la superficie original con la desplazada, para obtener un sólido cerrado. | Must |
| RF-12 | Detectar y corregir autointersecciones producidas por el engrosado en zonas cóncavas. | Must |
| RF-13 | Redondear o biselar el borde de la ortesis con un radio configurable. | Should |

### 4.4 M4 — Suavizado

| ID | Requisito | Prioridad |
| --- | --- | --- |
| RF-14 | Aplicar suavizado Laplacian (pesos uniformes, por distancia o cotangente). | Must |
| RF-15 | Aplicar suavizado Taubin con parámetros λ y μ. | Must |
| RF-16 | Aplicar suavizado HC Laplacian con parámetros α y β. | Must |
| RF-17 | Definir dos secuencias de pasadas (algoritmo, iteraciones, parámetros): una sobre la superficie antes de engrosar y otra sobre el sólido después; cada una se ejecuta en orden. | Must |
| RF-18 | Reportar el cambio de volumen y la desviación máxima y media (mm) respecto a la malla antes de suavizar. | Should |
| RF-19 | Ofrecer filtrado bilateral, *fairing* variacional y filtrado espectral. | Could |
| RF-37 | Configurar la fase previa del suavizado con: tolerancia de la cara interna (cuánto puede bajar una cresta de ruido), suavizado del contorno como curva y remallado isotrópico previo con longitud de arista objetivo. La fase final admite también la tolerancia. | Should |

### 4.5 M5 — Patrones de diseño

| ID | Requisito | Prioridad |
| --- | --- | --- |
| RF-20 | Aplicar sobre la malla engrosada uno o varios patrones, uno por zona, elegidos entre cinco: Voronoi, hexagonal, diamante, cuadrado o macizo (sin perforaciones). | Must |
| RF-21 | Configurar el patrón de cada zona por separado: tamaño de celda, ancho de nervio, rotación y semilla (Voronoi). | Must |
| RF-22 | Definir un margen sin perforar junto al borde de la ortesis. | Should |
| RF-23 | Previsualizar el patrón antes de aplicarlo definitivamente. | Should |
| RF-24 | Dividir la superficie en zonas trazando líneas sobre la malla y asignar a cada zona su propio patrón (incluido macizo, por ejemplo en puntos de apoyo). Sobre cada línea se deja un nervio continuo que une los patrones vecinos. | Must |

### 4.6 M6 — Validación y exportación

| ID | Requisito | Prioridad |
| --- | --- | --- |
| RF-25 | Validar que la superficie interna no invada el espacio del escaneo original y que la pieza final sea cerrada, *manifold* y sin autointersecciones. | Must |
| RF-26 | Verificar que ningún punto de la pieza tenga menos del grosor mínimo configurado. | Should |
| RF-27 | Exportar la pieza final en STL binario. | Must |

### 4.7 M7 — Configuraciones por ortesis

| ID | Requisito | Prioridad |
| --- | --- | --- |
| RF-29 | Guardar en un archivo todos los parámetros usados para una ortesis, con referencia al STL de origen. | Must |
| RF-30 | Abrir una configuración guardada y regenerar la ortesis con ella. Guardar de nuevo sobrescribe la anterior (sin historial). | Must |

### 4.8 M8 — Automatización

| ID | Requisito | Prioridad |
| --- | --- | --- |
| RF-31 | Ejecutar el flujo completo (reparar → suavizar → engrosar → suavizar → patrón → validar → exportar) con un solo comando, usando una configuración. | Must |
| RF-32 | Ejecutar el flujo etapa por etapa, con vista previa y posibilidad de volver a ejecutar una etapa con otros parámetros. | Must |
| RF-33 | Mostrar el progreso y permitir cancelar una etapa en ejecución. | Should |
| RF-34 | Procesar varios STL en lote desde línea de comandos. | Could |

## 5. Requisitos no funcionales

La calidad de la pieza importa más que la velocidad: la salida debe ser siempre imprimible y fiel a la anatomía del yeso. Las cifras son *propuesta* y se confirmarán con escaneos reales.

| ID | Categoría | Requisito | Prioridad |
| --- | --- | --- | --- |
| RNF-01 | Calidad de malla | El 100 % de las piezas exportadas debe ser cerrado, *manifold* y sin autointersecciones. | Must |
| RNF-02 | Fidelidad anatómica | La superficie interna (en contacto con la piel) nunca se desplaza hacia adentro: el grosor crece solo hacia afuera y ninguna etapa reduce el espacio interior. Además, el suavizado no debe desplazarla más de 0,5 mm en promedio ni más de 1,5 mm en ningún punto (*propuesta*). | Must |
| RNF-03 | Precisión dimensional | El grosor real de la pieza no debe diferir más de ±10 % del grosor configurado (*propuesta*). | Must |
| RNF-04 | Reproducibilidad | El mismo STL con la misma configuración debe producir siempre la misma pieza (semilla fija en Voronoi). | Must |
| RNF-05 | Rendimiento | El flujo completo para una malla de hasta 500 000 caras debe terminar en menos de 2 minutos en el equipo de referencia, una laptop Acer Predator Triton 500 SE (*propuesta*). | Should |
| RNF-06 | Rendimiento | El visor debe mantener al menos 30 cuadros por segundo con mallas de hasta 1 000 000 de caras (*propuesta*). | Should |
| RNF-07 | Usabilidad | Interfaz en español; cada parámetro con valor por defecto, rango válido y descripción breve. | Must |
| RNF-08 | Usabilidad | Los errores deben indicar la etapa que falló, la causa y una acción sugerida. | Should |
| RNF-09 | Fiabilidad | El STL original nunca se sobrescribe; un fallo en una etapa no corrompe los resultados de las anteriores. | Must |
| RNF-10 | Privacidad | Todo el procesamiento es local; el sistema no envía datos a internet y el servidor solo escucha en 127.0.0.1 (no es accesible desde la red). | Must |
| RNF-11 | Portabilidad | Servidor local en Windows 10/11 de 64 bits (Linux como objetivo secundario); interfaz en versiones actuales de Chrome, Edge o Firefox. | Must |
| RNF-12 | Mantenibilidad | Cada algoritmo (reparación, suavizado, patrón) es un módulo intercambiable con una interfaz común, de modo que agregar uno nuevo no cambie el resto. | Must |
| RNF-13 | Mantenibilidad | Pruebas automatizadas sobre el núcleo geométrico con al menos 70 % de cobertura (*propuesta*). | Should |
| RNF-14 | Interoperabilidad | El archivo de configuración usa un formato de texto legible (JSON) con número de versión de esquema. | Should |

## 6. Actores y casos de uso

Un solo actor, el diseñador, inicia los nueve casos de uso; el slicer solo recibe el archivo exportado.

### 6.1 Actores

| Actor | Tipo | Rol |
| --- | --- | --- |
| Diseñador de ortesis | Primario | Importa el escaneo, ajusta parámetros, revisa resultados y exporta. |
| Software de laminado (slicer) | Secundario, externo | Recibe el STL final para generar el código de impresión. No interactúa con el sistema. |

### 6.2 Lista de casos de uso

| ID | Caso de uso | Prioridad | Requisitos |
| --- | --- | --- | --- |
| CU-01 | Importar escaneo STL | Must | RF-01, RF-02, RF-03 |
| CU-02 | Diagnosticar y reparar malla | Must | RF-06 a RF-09, RF-35, RF-36 |
| CU-03 | Generar grosor y bordes | Must | RF-10 a RF-13 |
| CU-04 | Suavizar malla | Must | RF-14 a RF-19, RF-37 |
| CU-05 | Aplicar patrón de diseño | Must | RF-20 a RF-24 |
| CU-06 | Validar y exportar ortesis | Must | RF-25 a RF-27 |
| CU-07 | Guardar configuración de ortesis | Must | RF-29 |
| CU-08 | Abrir configuración y regenerar ortesis | Must | RF-30 |
| CU-09 | Ejecutar flujo automático | Must | RF-31 a RF-34 |

CU-02 a CU-06 incluyen «Inspeccionar malla en el visor» (RF-02 a RF-05). CU-09 extiende a CU-08: tras abrir una configuración, el diseñador puede, opcionalmente, ejecutar el flujo completo.

```mermaid
---
title: "Un solo actor inicia los nueve casos de uso"
---
flowchart LR
    DIS(["👤 Diseñador de ortesis"])
    SLI(["👤 Slicer (externo)"])
    subgraph SIS["OrtesisLab"]
        CU01(["CU-01 Importar escaneo STL"])
        CU02(["CU-02 Diagnosticar y reparar malla<br/>incluye recorte del contorno y zonas de relleno"])
        CU03(["CU-03 Generar grosor y bordes"])
        CU04(["CU-04 Suavizar malla"])
        CU05(["CU-05 Aplicar patrón de diseño"])
        CU06(["CU-06 Validar y exportar ortesis"])
        CU07(["CU-07 Guardar configuración"])
        CU08(["CU-08 Abrir configuración"])
        CU09(["CU-09 Ejecutar flujo automático"])
        INS(["Inspeccionar malla en el visor"])
    end
    DIS --- CU01 & CU02 & CU03 & CU04 & CU05 & CU06 & CU07 & CU08 & CU09
    CU06 --- SLI
    CU02 & CU03 & CU04 & CU05 & CU06 -.->|"«include»"| INS
    CU09 -.->|"«extend»"| CU08
    classDef ext stroke-dasharray: 5 5
    class SLI ext
```

### 6.3 Especificaciones

#### CU-01 Importar escaneo STL

- **Actor:** Diseñador. **Precondición:** existe un STL del escaneo del yeso.
- **Flujo principal:**
  1. El diseñador elige «Nueva ortesis» y le da un nombre.
  2. Selecciona el archivo STL.
  3. El sistema verifica que el archivo sea STL binario, lo lee y lo carga en memoria.
  4. El sistema muestra la malla en el visor y sus datos: vértices, caras, dimensiones y si está abierta.
- **Flujos alternos:**
  - 3a. El archivo no es un STL binario válido (por ejemplo, es ASCII) o está vacío: el sistema muestra el error y no crea la ortesis.
  - 4a. Las dimensiones sugieren otra unidad (por ejemplo, la mano mide menos de 1 mm o más de 10 m): el sistema avisa y permite reescalar.
- **Postcondición:** la ortesis existe con su malla de origen cargada; el archivo original queda intacto.

#### CU-02 Diagnosticar y reparar malla

- **Actor:** Diseñador. **Precondición:** CU-01 completado.
- **Flujo principal:**
  1. El diseñador inicia el diagnóstico.
  2. El sistema analiza la malla y muestra cuántos casos hay de cada fallo F-01 a F-12, resaltados en el visor.
  3. El diseñador confirma la reparación (opcionalmente desactiva tipos de fallo o ajusta tolerancias).
  4. El sistema aplica las correcciones en orden fijo y vuelve a diagnosticar.
  5. El sistema muestra el reporte antes/después y la malla reparada.
  6. El sistema calcula la línea de recorte suave y la dibuja sobre la malla; el diseñador ajusta la escala, el recorte mínimo o agrega recortes extra, y confirma.
  7. El diseñador marca cada zona dañada (punto y radio); el sistema la elimina, la rellena y muestra cuánto se movió la superficie.
  8. El sistema muestra la malla corregida, que pasa a ser la referencia de la piel para las etapas siguientes.
- **Flujos alternos:**
  - 2a. No hay fallos: el sistema lo indica y permite continuar.
  - 5a. Quedan fallos tras reparar: el sistema los lista y no permite continuar hasta repetir o aceptar explícitamente el riesgo.
  - 7a. La zona toca el contorno: el sistema no la rellena; la recorta y recalcula la línea de recorte.
  - 7b. El diseñador deshace una zona: el sistema la quita de la lista y repite la reparación sin ella.
- **Postcondición:** existe una malla reparada sin fallos F-01 a F-12, con el contorno recortado y las zonas marcadas corregidas.

#### CU-03 Generar grosor y bordes

- **Actor:** Diseñador. **Precondición:** malla reparada (CU-02) y suavizada en la fase previa (CU-04).
- **Flujo principal:**
  1. El diseñador indica el grosor y la holgura en mm y, si aplica, el radio de redondeo del borde.
  2. El sistema genera la superficie desplazada y une ambas superficies por el contorno.
  3. El sistema detecta y corrige autointersecciones.
  4. El sistema muestra el sólido resultante y su grosor mínimo y máximo medido.
- **Flujos alternos:**
  - 1a. Grosor fuera de rango: el sistema rechaza el valor e indica el rango válido.
  - 3a. Las autointersecciones no se pueden corregir: el sistema marca las zonas afectadas y sugiere un grosor menor o un suavizado previo.
- **Postcondición:** existe un sólido cerrado con el grosor indicado.

#### CU-04 Suavizar malla

- **Actor:** Diseñador. **Precondición:** malla reparada (CU-02) para la fase previa; sólido generado (CU-03) para la fase final.
- **Flujo principal:**
  1. El diseñador arma la secuencia de pasadas de la fase (previa o final): por cada una elige algoritmo (Laplacian, Taubin o HC), iteraciones y parámetros.
  2. El sistema ejecuta las pasadas en orden, mostrando el progreso.
  3. El sistema muestra la malla suavizada, el cambio de volumen y la desviación media y máxima.
  4. El diseñador acepta el resultado.
- **Flujos alternos:**
  - 3a. La desviación supera el límite de RNF-02: el sistema advierte y resalta las zonas.
  - 4a. El diseñador rechaza el resultado: el sistema vuelve a la malla previa al suavizado y regresa al paso 1.
- **Postcondición:** existe un sólido suavizado, cerrado y *manifold*.

#### CU-05 Aplicar patrón de diseño

- **Actor:** Diseñador. **Precondición:** sólido suavizado (CU-04).
- **Flujo principal:**
  1. El diseñador traza sobre la superficie una o más líneas que dividen la ortesis en zonas (sin líneas, toda la pieza es una sola zona).
  2. Para cada zona elige un patrón (Voronoi, hexagonal, diamante, cuadrado o macizo) y configura tamaño de celda, ancho de nervio, rotación, semilla y margen de borde.
  3. El sistema muestra una vista previa de todas las zonas con sus patrones.
  4. El diseñador confirma; el sistema perfora cada zona según su patrón (las zonas macizas no se perforan) y deja un nervio continuo sobre cada línea.
- **Flujos alternos:**
  - 1a. Una línea no delimita una zona (no se cierra ni llega a un borde): el sistema la resalta y pide corregirla.
  - 4a. El resultado tiene nervios más delgados que el mínimo imprimible: el sistema advierte y sugiere aumentar el ancho de nervio.
- **Postcondición:** existe la pieza con patrón aplicado.

#### CU-06 Validar y exportar ortesis

- **Actor:** Diseñador; Slicer (recibe el archivo). **Precondición:** pieza con patrón (CU-05).
- **Flujo principal:**
  1. El diseñador solicita exportar.
  2. El sistema valida que la pieza sea cerrada, *manifold*, sin autointersecciones y con grosor mínimo.
  3. El diseñador elige la ubicación; el sistema escribe el archivo STL binario.
- **Flujos alternos:**
  - 2a. La validación falla: el sistema indica qué regla falló, en qué zona y qué etapa conviene repetir; no exporta.
- **Postcondición:** existe un archivo imprimible listo para el slicer.

#### CU-07 Guardar configuración de ortesis

- **Actor:** Diseñador. **Precondición:** una ortesis abierta.
- **Flujo principal:**
  1. El diseñador elige «Guardar».
  2. El sistema escribe el archivo de configuración con todos los parámetros y la referencia y huella (hash) del STL de origen.
- **Flujos alternos:**
  - 2a. Ya existe una configuración para esa ortesis: el sistema la sobrescribe tras confirmar (no se guarda historial).
- **Postcondición:** la configuración queda guardada.

#### CU-08 Abrir configuración y regenerar ortesis

- **Actor:** Diseñador. **Precondición:** existe un archivo de configuración.
- **Flujo principal:**
  1. El diseñador abre la configuración.
  2. El sistema carga los parámetros y el STL referenciado, y verifica su huella.
  3. El sistema muestra la malla de origen con los parámetros listos para ejecutar (CU-09) o editar.
- **Flujos alternos:**
  - 2a. El STL no está en la ruta guardada: el sistema pide ubicarlo.
  - 2b. La huella no coincide: el sistema advierte que el escaneo cambió y pide confirmar.
- **Postcondición:** la ortesis está abierta con su configuración.

#### CU-09 Ejecutar flujo automático

- **Actor:** Diseñador. **Precondición:** STL cargado y configuración completa.
- **Flujo principal:**
  1. El diseñador elige «Generar ortesis».
  2. El sistema ejecuta en orden reparar, suavizar la superficie, engrosar, suavizar el sólido, aplicar patrón y validar, mostrando el progreso.
  3. El sistema muestra la pieza final y el reporte de cada etapa.
  4. El diseñador exporta (CU-06).
- **Flujos alternos:**
  - 2a. Una etapa falla: el sistema se detiene, conserva los resultados de las etapas previas e indica la etapa y la causa.
  - 2b. El diseñador cancela: el sistema detiene la etapa en curso sin corromper las anteriores.
- **Postcondición:** existe la pieza final validada.

### 6.4 Diagramas de actividad

El diseñador decide y el sistema calcula: el flujo alterna entre ambos carriles y tiene cuatro puntos de decisión, cada uno con su camino de regreso.

#### 6.4.1 Flujo completo de diseño (CU-01 a CU-07)

```mermaid
---
title: "Flujo completo: del STL crudo a la configuración guardada"
---
flowchart TD
    INI((" ")) --> A1
    subgraph DIS["Diseñador"]
        A1["Crear ortesis e importar STL"]
        A4["Revisar diagnóstico y confirmar"]
        A6["Revisar línea de recorte<br/>y marcar zonas dañadas"]
        A8["Definir suavizado, grosor, holgura"]
        A10["Definir suavizado final"]
        D3{"¿Acepta el resultado?"}
        A12["Trazar líneas y elegir patrones"]
        AJ["Ajustar la etapa indicada"]
        A16["Guardar configuración"]
    end
    subgraph SIS["Sistema"]
        A2["Verificar STL binario y cargar"]
        D1{"¿Archivo válido?"}
        A3["Diagnosticar fallos F-01 a F-12"]
        A5["Reparar y volver a diagnosticar"]
        D2{"¿Quedan fallos?"}
        A7["Recortar contorno y<br/>eliminar y rellenar zonas"]
        A9["Suavizar superficie y engrosar"]
        A11["Suavizar sólido y medir desvío"]
        A13["Previsualizar y perforar zonas"]
        A14["Validar cara interna y manifold"]
        D4{"¿Pasa la validación?"}
        A15["Exportar STL binario"]
    end
    A1 --> A2 --> D1
    D1 -->|"no"| A1
    D1 -->|"sí"| A3 --> A4 --> A5 --> D2
    D2 -->|"sí"| A4
    D2 -->|"no"| A6 --> A7 --> A8 --> A9 --> A10 --> A11 --> D3
    D3 -->|"no"| A10
    D3 -->|"sí"| A12 --> A13 --> A14 --> D4
    D4 -->|"no"| AJ -.-> A8
    D4 -->|"sí"| A15 --> A16 --> FIN(((" ")))
```

La línea punteada indica que, si la validación falla, el diseñador vuelve a la etapa que el sistema señala (engrosado, suavizado o patrones) y el flujo continúa desde ahí.

#### 6.4.2 Abrir configuración y regenerar (CU-08 y CU-09)

```mermaid
---
title: "Regenerar desde una configuración: abrir, verificar y generar"
---
flowchart TD
    INI((" ")) --> B1
    subgraph DIS["Diseñador"]
        B1["Abrir archivo de configuración"]
        U1["Ubicar el archivo STL"]
        U2["Confirmar escaneo modificado"]
        G{"¿Generar la ortesis?"}
        ED["Editar y seguir por etapas"]
        RV["Revisar la etapa indicada"]
        EX["Exportar la ortesis (CU-06)"]
    end
    subgraph SIS["Sistema"]
        B2["Cargar parámetros y buscar STL"]
        E1{"¿STL encontrado?"}
        E2{"¿Huella coincide?"}
        B3["Mostrar ortesis y parámetros"]
        B4["Ejecutar etapas en orden<br/>(reparación incluye recorte y zonas guardadas)"]
        E5{"¿Falla alguna etapa?"}
        ST["Detener y conservar lo previo"]
        MO["Mostrar pieza y reportes"]
    end
    B1 --> B2 --> E1
    E1 -->|"no"| U1 --> B2
    E1 -->|"sí"| E2
    E2 -->|"no"| U2 --> B3
    E2 -->|"sí"| B3
    B3 --> G
    G -->|"no"| ED --> F1(((" ")))
    G -->|"sí (CU-09)"| B4 --> E5
    E5 -->|"sí"| ST --> RV --> F2(((" ")))
    E5 -->|"no"| MO --> EX --> F3(((" ")))
```

Si una etapa falla durante el flujo automático, el sistema se detiene sin perder las etapas ya completadas; el diseñador corrige esa etapa siguiendo el flujo de 6.4.1.

## 7. Modelo de datos

Cada ortesis es un archivo JSON que guarda la referencia al STL de origen y los parámetros de cada etapa; con él, el sistema regenera la misma pieza. Los valores por defecto son *propuesta*.

### 7.1 Diagrama entidad-relación

```mermaid
---
title: "Una ortesis agrupa su configuración en once entidades"
---
erDiagram
    ORTESIS ||--|| ORIGEN : "tiene"
    ORTESIS ||--|| REPARACION : "tiene"
    ORTESIS ||--|| ENGROSADO : "tiene"
    ORTESIS ||--|| EXPORTACION : "tiene"
    ORTESIS ||--|{ PASADA_SUAVIZADO : "tiene"
    ORTESIS ||--o{ OPCIONES_SUAVIZADO : "por fase"
    ORTESIS ||--o{ LINEA_DIVISION : "tiene"
    ORTESIS ||--|{ ZONA_PATRON : "tiene"
    LINEA_DIVISION }o--o{ ZONA_PATRON : "delimita"
    REPARACION ||--o| RECORTE_CONTORNO : "recorta con"
    RECORTE_CONTORNO ||--o{ RECORTE_EXTRA : "tiene"
    REPARACION ||--o{ ZONA_RELLENO : "rellena"

    ORTESIS {
        string id PK
        string nombre
        int version_esquema
        datetime fecha_modificacion
    }
    ORIGEN {
        string ortesis_id PK, FK
        string ruta_stl
        string hash_sha256
    }
    REPARACION {
        string ortesis_id PK, FK
        list fallos_activos
        float tolerancia_fusion_mm
        float area_minima_mm2
        float max_perimetro_hueco
    }
    RECORTE_CONTORNO {
        string ortesis_id PK, FK
        bool activo
        float escala_mm
        float recorte_min_mm
    }
    RECORTE_EXTRA {
        int id PK
        string ortesis_id FK
        point punto
        float profundidad_mm
        float ancho_mm
    }
    ZONA_RELLENO {
        int orden PK
        string ortesis_id FK
        point centro
        float radio_mm
        float margen_contorno_mm
    }
    ENGROSADO {
        string ortesis_id PK, FK
        float grosor_mm
        string direccion
        float radio_borde_mm
        float holgura_mm
    }
    EXPORTACION {
        string ortesis_id PK, FK
        string formato
        float grosor_minimo_mm
    }
    PASADA_SUAVIZADO {
        int id PK
        string ortesis_id FK
        string fase "previa o final"
        int orden
        string algoritmo
        int iteraciones
        float lambda
        float mu
        float alpha
        float beta
        string pesos
    }
    OPCIONES_SUAVIZADO {
        string ortesis_id PK, FK
        string fase PK "previa o final"
        float tolerancia_cara_interna_mm
        bool suavizar_contorno "solo previa"
        float remallado_mm "solo previa"
    }
    LINEA_DIVISION {
        string id PK
        string ortesis_id FK
        list puntos
        float ancho_nervio_mm
    }
    ZONA_PATRON {
        int id PK
        string ortesis_id FK
        point punto_interior
        string tipo
        float tamano_celda_mm
        float ancho_nervio_mm
        float margen_borde_mm
        float rotacion_grados
        int semilla
    }
```

Todas las relaciones salen de Ortesis: cuatro son 1 a 1 (origen, reparación, engrosado y exportación) y tres son 1 a muchos (pasadas, líneas y zonas). Reparación tiene además un Recorte de contorno (1 a 1) y varias Zonas de relleno (1 a muchos); el diagrama todavía no las muestra. Línea de división y Zona de patrón se relacionan muchos a muchos: una zona puede estar limitada por varias líneas y una línea separa varias zonas.

### 7.2 Valores por defecto y rangos

| Parámetro | Por defecto | Rango / valores |
| --- | --- | --- |
| Reparación · fallos\_activos | F-01 a F-12 | subconjunto de F-01 a F-12 |
| Reparación · max\_perimetro\_hueco (mm) | 30 | 0 a 150 (0 = no rellenar) |
| Reparación · tolerancia\_fusion\_mm | 0,001 | 0 a 0,1 |
| Reparación · area\_minima\_mm2 | 1e-6 | 0 a 0,01 |
| Reparación · recorte\_contorno.activo | sí | sí, no |
| Reparación · recorte\_contorno.escala\_mm | 8 | 2 a 20 |
| Reparación · recorte\_contorno.recorte\_min\_mm | 1,0 | 0 a 10 |
| Reparación · recorte\_contorno.recortes\_extra | ninguno | lista de {punto, profundidad\_mm 0 a 15, ancho\_mm 1 a 30} |
| Zona de relleno · centro | — | punto [x, y, z] sobre la malla |
| Zona de relleno · radio\_mm | 10 | 2 a 40 |
| Zona de relleno · margen\_contorno\_mm | 4 | 0 a 10 |
| Engrosado · grosor\_mm | 3,0 | 1,5 a 6,0 |
| Engrosado · direccion | exterior | solo exterior (fijo) |
| Engrosado · radio\_borde\_mm | 1,0 | 0 a grosor/2 |
| Engrosado · holgura\_mm | 0,0 | 0 a 3,0 (solo hacia afuera) |
| Pasada · fase | final | previa (antes de engrosar), final (después) |
| Pasada · algoritmo | Taubin | Laplacian, Taubin, HC |
| Pasada · iteraciones | 10 | 1 a 200 |
| Pasada · lambda | 0,5 | 0 a 1 |
| Pasada · mu | −0,53 | −1 a 0, con \|μ\| > λ |
| Pasada · alpha / beta | 0,1 / 0,5 | 0 a 1 |
| Pasada · pesos | uniforme | uniforme, distancia, cotangente |
| Fase previa · tolerancia\_cara\_interna\_mm | 0 | 0 a 1,5 |
| Fase previa · suavizar\_contorno | no | sí, no |
| Fase previa · remallado\_mm | sin remallado | 0,3 a 5,0 o vacío |
| Fase final · tolerancia\_cara\_interna\_mm | 0 | 0 a 1,5 |
| Línea · ancho\_nervio\_mm | 3,0 | 1,5 a 10 |
| Zona · tipo | macizo | voronoi, hexagonal, diamante, cuadrado, macizo |
| Zona · tamano\_celda\_mm | 8,0 | 3 a 30 |
| Zona · ancho\_nervio\_mm | 2,5 | 1,5 a 10 |
| Zona · margen\_borde\_mm | 5,0 | 0 a 20 |
| Zona · rotacion\_grados | 0 | 0 a 360 |
| Zona · semilla | 42 | cualquier entero |
| Exportación · grosor\_minimo\_mm | 1,5 | 0,8 a 5 |

### 7.3 Especificación del archivo JSON

Cada ortesis se guarda en un archivo JSON que el sistema valida contra el esquema de abajo al guardar y al abrir; si no cumple, no se carga (CU-08).

**Reglas generales**

- Codificación UTF-8; extensión propuesta `.ortesis.json`.
- Todas las longitudes en milímetros, áreas en mm² y ángulos en grados; decimales con punto.
- Un punto es un arreglo `[x, y, z]` en el sistema de coordenadas del STL de origen.
- `version_esquema` sube cuando cambia la estructura; el sistema migra o rechaza versiones anteriores.
- Guardar sobrescribe el archivo completo (sin historial).

**Esquema (JSON Schema 2020-12)**

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "Configuración de ortesis OrtesisLab",
  "type": "object",
  "additionalProperties": false,
  "required": ["version_esquema", "nombre", "fecha_modificacion", "origen",
               "reparacion", "engrosado", "suavizado", "zonas", "exportacion"],
  "properties": {
    "version_esquema": { "type": "integer", "const": 1 },
    "nombre": { "type": "string", "minLength": 1 },
    "fecha_modificacion": { "type": "string", "format": "date-time" },
    "origen": {
      "type": "object", "additionalProperties": false,
      "required": ["ruta_stl", "hash_sha256"],
      "properties": {
        "ruta_stl": { "type": "string", "minLength": 1 },
        "hash_sha256": { "type": "string", "pattern": "^[a-f0-9]{64}$" }
      }
    },
    "reparacion": {
      "type": "object", "additionalProperties": false,
      "required": ["fallos_activos", "tolerancia_fusion_mm", "area_minima_mm2", "max_perimetro_hueco"],
      "properties": {
        "fallos_activos": {
          "type": "array", "uniqueItems": true,
          "items": { "enum": ["F-01","F-02","F-03","F-04","F-05","F-06",
                              "F-07","F-08","F-09","F-10","F-11","F-12"] }
        },
        "tolerancia_fusion_mm": { "type": "number", "minimum": 0, "maximum": 0.1 },
        "area_minima_mm2": { "type": "number", "minimum": 0, "maximum": 0.01 },
        "max_perimetro_hueco": { "type": "number", "minimum": 0, "maximum": 150 },
        "recorte_contorno": {
          "type": "object", "additionalProperties": false,
          "required": ["activo", "escala_mm", "recorte_min_mm"],
          "properties": {
            "activo": { "type": "boolean" },
            "escala_mm": { "type": "number", "minimum": 2, "maximum": 20 },
            "recorte_min_mm": { "type": "number", "minimum": 0, "maximum": 10 },
            "recortes_extra": { "type": "array", "default": [], "items": { "$ref": "#/$defs/recorte_extra" } }
          }
        },
        "zonas_relleno": { "type": "array", "default": [], "items": { "$ref": "#/$defs/zona_relleno" } }
      }
    },
    "engrosado": {
      "type": "object", "additionalProperties": false,
      "required": ["grosor_mm", "holgura_mm", "direccion", "radio_borde_mm"],
      "properties": {
        "grosor_mm": { "type": "number", "minimum": 1.5, "maximum": 6.0 },
        "holgura_mm": { "type": "number", "minimum": 0, "maximum": 3.0 },
        "direccion": { "const": "exterior" },
        "radio_borde_mm": { "type": "number", "minimum": 0 }
      }
    },
    "opciones_suavizado": {
      "type": "object", "additionalProperties": false,
      "properties": {
        "previa": {
          "type": "object", "additionalProperties": false,
          "properties": {
            "tolerancia_cara_interna_mm": { "type": "number", "minimum": 0, "maximum": 1.5 },
            "suavizar_contorno": { "type": "boolean" },
            "remallado_mm": { "type": ["number", "null"], "minimum": 0.3, "maximum": 5.0 }
          }
        },
        "final": {
          "type": "object", "additionalProperties": false,
          "properties": {
            "tolerancia_cara_interna_mm": { "type": "number", "minimum": 0, "maximum": 1.5 }
          }
        }
      }
    },
    "suavizado": {
      "type": "array", "minItems": 1,
      "items": { "$ref": "#/$defs/pasada" }
    },
    "lineas_division": {
      "type": "array", "default": [],
      "items": {
        "type": "object", "additionalProperties": false,
        "required": ["id", "puntos", "ancho_nervio_mm"],
        "properties": {
          "id": { "type": "string", "minLength": 1 },
          "puntos": { "type": "array", "minItems": 2, "items": { "$ref": "#/$defs/punto" } },
          "ancho_nervio_mm": { "type": "number", "minimum": 1.5, "maximum": 10 }
        }
      }
    },
    "zonas": {
      "type": "array", "minItems": 1,
      "items": { "$ref": "#/$defs/zona" }
    },
    "exportacion": {
      "type": "object", "additionalProperties": false,
      "required": ["formato", "grosor_minimo_mm"],
      "properties": {
        "formato": { "const": "stl" },
        "grosor_minimo_mm": { "type": "number", "minimum": 0.8, "maximum": 5 }
      }
    }
  },
  "$defs": {
    "punto": {
      "type": "array", "minItems": 3, "maxItems": 3,
      "items": { "type": "number" }
    },
    "pasada": {
      "type": "object", "additionalProperties": false,
      "required": ["fase", "orden", "algoritmo", "iteraciones"],
      "properties": {
        "fase": { "enum": ["previa", "final"] },
        "orden": { "type": "integer", "minimum": 1 },
        "algoritmo": { "enum": ["laplacian", "taubin", "hc"] },
        "iteraciones": { "type": "integer", "minimum": 1, "maximum": 200 },
        "lambda": { "type": "number", "minimum": 0, "maximum": 1 },
        "mu": { "type": "number", "minimum": -1, "maximum": 0 },
        "alpha": { "type": "number", "minimum": 0, "maximum": 1 },
        "beta": { "type": "number", "minimum": 0, "maximum": 1 },
        "pesos": { "enum": ["uniforme", "distancia", "cotangente"] }
      },
      "allOf": [
        { "if": { "properties": { "algoritmo": { "const": "laplacian" } } },
          "then": { "required": ["lambda", "pesos"] } },
        { "if": { "properties": { "algoritmo": { "const": "taubin" } } },
          "then": { "required": ["lambda", "mu"] } },
        { "if": { "properties": { "algoritmo": { "const": "hc" } } },
          "then": { "required": ["alpha", "beta"] } }
      ]
    },
    "zona": {
      "type": "object", "additionalProperties": false,
      "required": ["punto_interior", "tipo"],
      "properties": {
        "punto_interior": { "$ref": "#/$defs/punto" },
        "tipo": { "enum": ["voronoi", "hexagonal", "diamante", "cuadrado", "macizo"] },
        "tamano_celda_mm": { "type": "number", "minimum": 3, "maximum": 30 },
        "ancho_nervio_mm": { "type": "number", "minimum": 1.5, "maximum": 10 },
        "margen_borde_mm": { "type": "number", "minimum": 0, "maximum": 20 },
        "rotacion_grados": { "type": "number", "minimum": 0, "maximum": 360 },
        "semilla": { "type": "integer" }
      },
      "allOf": [
        { "if": { "properties": { "tipo": { "not": { "const": "macizo" } } } },
          "then": { "required": ["tamano_celda_mm", "ancho_nervio_mm", "margen_borde_mm", "rotacion_grados"] } },
        { "if": { "properties": { "tipo": { "const": "voronoi" } } },
          "then": { "required": ["semilla"] } }
      ]
    },
    "recorte_extra": {
      "type": "object", "additionalProperties": false,
      "required": ["punto", "profundidad_mm", "ancho_mm"],
      "properties": {
        "punto": { "$ref": "#/$defs/punto" },
        "profundidad_mm": { "type": "number", "minimum": 0, "maximum": 15 },
        "ancho_mm": { "type": "number", "minimum": 1, "maximum": 30 }
      }
    },
    "zona_relleno": {
      "type": "object", "additionalProperties": false,
      "required": ["centro", "radio_mm"],
      "properties": {
        "centro": { "$ref": "#/$defs/punto" },
        "radio_mm": { "type": "number", "minimum": 2, "maximum": 40 },
        "margen_contorno_mm": { "type": "number", "minimum": 0, "maximum": 10, "default": 4 }
      }
    }
  }
}
```

**Validaciones que el esquema no expresa (las hace el sistema al cargar)**

- `radio_borde_mm` ≤ `grosor_mm` / 2.
- En Taubin, |`mu`| > `lambda`.
- `orden` no se repite dentro de una misma `fase`, y hay al menos una pasada `final`.
- Cada línea se cierra sobre sí misma o va de borde a borde de la malla.
- Cada `punto_interior` cae en una región distinta, y toda región tiene una zona.
- El hash de `ruta_stl` coincide con `hash_sha256`; si no, se aplica el flujo alterno 2b de CU-08.
- El `centro` de cada zona de relleno y el `punto` de cada recorte extra están a menos de 1 mm de la malla de origen.
- Las zonas de relleno se aplican en el orden en que aparecen en la lista.
- `recorte_contorno`, `zonas_relleno` y `opciones_suavizado` son opcionales: un archivo anterior que no los tiene se abre con los valores por defecto, así que `version_esquema` sigue en 1.

## 8. Arquitectura propuesta

Se propone una aplicación web local en cuatro capas: la interfaz corre en el navegador y el resto en un servidor dentro del mismo equipo, con el núcleo geométrico aislado de la interfaz para poder probarlo y ejecutarlo también desde línea de comandos (RF-34).

```mermaid
---
title: "Cuatro capas separan la interfaz de los algoritmos geométricos"
---
flowchart TB
    subgraph P["Presentación (navegador web)"]
        P1["Visor 3D<br/>malla, mapa de desviación,<br/>línea de recorte y zonas"]
        P2["Panel de parámetros<br/>valores, rangos y ayuda"]
        P3["Reportes<br/>fallos, volumen, desviación"]
    end
    subgraph A["Aplicación (servidor local con API)"]
        A1["Orquestador del flujo<br/>ejecuta las etapas: completo o una por una"]
        A2["Gestor de configuraciones<br/>lee, valida y guarda el JSON de cada ortesis"]
    end
    subgraph N["Núcleo geométrico (sin interfaz, probado por separado)"]
        N1["Reparación<br/>F-01 a F-12, recorte del contorno,<br/>eliminar y rellenar zonas"]
        N2["Engrosado<br/>offset y bordes"]
        N3["Suavizado<br/>multipasada"]
        N4["Patrones<br/>5 tipos, por zona"]
        N5["Validación<br/>manifold, grosor"]
    end
    subgraph I["Infraestructura"]
        I1["Lectura y escritura<br/>STL binario"]
        I2["Almacenamiento<br/>archivos JSON locales"]
        I3["Bibliotecas de mallas<br/>operaciones base y booleanas"]
    end
    P --> A --> N --> I
```

Cada algoritmo del núcleo implementa una interfaz común (patrón *Strategy*), así agregar un suavizado o un patrón nuevo no cambia el orquestador (RNF-12). El orquestador trata cada etapa como un paso de una cadena (*Pipeline*) y guarda el resultado de cada uno, lo que permite repetir una etapa sin recalcular las anteriores (RF-32).

### 8.1 Tecnologías candidatas

La elección final se hace en la fase 1, tras una prueba de concepto con escaneos reales.

| Necesidad | Opción propuesta | Alternativa | Observación |
| --- | --- | --- | --- |
| Lenguaje del núcleo | Python 3 | C++ | Python acelera el prototipo; C++ solo si no se alcanza RNF-05 |
| Servidor local y API | FastAPI (solo en 127.0.0.1) | Flask | Expone el núcleo a la interfaz y sirve la página |
| Reparación y suavizado | PyMeshLab + trimesh | Open3D, libigl | PyMeshLab ya trae filtros de reparación, Taubin y HC Laplacian; revisar su licencia (GPL) |
| Booleanos para patrones | manifold3d | CGAL | Diseñada para producir salidas *manifold* |
| Interfaz web | React + TypeScript | Vue | Se abre en el navegador del mismo equipo |
| Visor 3D | Three.js (WebGL) | Babylon.js | Mapas de color por vértice para la desviación; las mallas viajan en binario |
| Configuración | JSON + validación de esquema (pydantic) | jsonschema | Valida rangos de la sección 7 |
| Pruebas | pytest + Playwright | — | Mallas sintéticas para el núcleo; pruebas de la interfaz en navegador |
| Distribución | PyInstaller (servidor + interfaz compilada) | Docker | Un ejecutable que inicia el servidor y abre la app en el navegador |

## 9. Matriz de trazabilidad

Cada objetivo del Documento de Fundación queda cubierto por al menos un requisito Must y un caso de uso.

| Objetivo | Requisitos funcionales | Requisitos no funcionales | Casos de uso |
| --- | --- | --- | --- |
| O-1 Filtrar fallos de la malla | RF-06 a RF-09, RF-35, RF-36 | RNF-01, RNF-02, RNF-09 | CU-02 |
| O-2 Agregar grosor y bordes | RF-10, RF-11, RF-12, RF-13 | RNF-01, RNF-03 | CU-03 |
| O-3 Suavizar la malla | RF-14 a RF-19, RF-37 | RNF-02 | CU-04 |
| O-4 Colocar patrones | RF-20 a RF-24 | RNF-04 | CU-05 |
| O-5 Automatizar el flujo | RF-31 a RF-34 | RNF-04, RNF-05 | CU-09 |
| O-6 Guardar configuración | RF-29, RF-30 | RNF-14 | CU-07, CU-08 |
| (soporte) Importar, inspeccionar y exportar | RF-01 a RF-05, RF-25 a RF-27 | RNF-06, RNF-07, RNF-11 | CU-01, CU-06 |

## 10. Criterios de aceptación y plan de validación

La versión 1 se acepta cuando un escaneo real pasa de STL crudo a pieza impresa que ajusta en la mano, sin reparaciones manuales en el slicer.

### 10.1 Criterios de aceptación

- [ ] Los 24 requisitos Must están implementados y cada uno tiene al menos una prueba automatizada.
- [ ] Una malla sintética con cada fallo F-01 a F-12 inyectado queda con cero fallos tras CU-02.
- [ ] En los 10 escaneos reales, el contorno recortado no tiene muescas visibles y cada zona rellenada queda lisa bajo luz rasante.
- [ ] Al menos 10 escaneos reales de yeso producen piezas cerradas y *manifold* (RNF-01) con el flujo automático.
- [ ] La desviación de la superficie interna tras suavizar cumple RNF-02 en los 10 escaneos.
- [ ] El grosor medido en 20 puntos de cada pieza cumple RNF-03.
- [ ] Regenerar una ortesis desde su configuración produce un archivo idéntico al original (RNF-04).
- [ ] Los cinco patrones se imprimen en al menos un prototipo físico sin fallos de laminado.
- [ ] Al menos 3 prototipos impresos ajustan sobre el yeso de origen sin interferencias.

### 10.2 Niveles de prueba

| Nivel | Qué se prueba | Cómo |
| --- | --- | --- |
| Unitario | Cada algoritmo de reparación, suavizado y patrón | Mallas sintéticas pequeñas (cubo, cilindro, esfera con ruido) con resultado conocido |
| Integración | El flujo completo y el guardado/carga de configuración | Escaneos reales de referencia; comparar con resultados aprobados previamente |
| Regresión geométrica | Que un cambio de código no altere las piezas | Distancia de Hausdorff entre la salida nueva y la aprobada, con tolerancia |
| Validación física | Imprimibilidad y ajuste | Laminado en el slicer, impresión y prueba sobre el yeso |
| Usabilidad | Que el diseñador complete el flujo sin ayuda | Sesión guiada con tareas CU-01 a CU-09 |

## 11. Riesgos y mitigaciones

El mayor riesgo técnico está en el engrosado y los patrones: son las etapas con más probabilidad de romper la malla en zonas cóncavas como el pulgar y entre dedos.

| Riesgo | Probabilidad | Impacto | Mitigación |
| --- | --- | --- | --- |
| El engrosado genera autointersecciones en zonas cóncavas | Alta | Alto | Suavizar antes de engrosar; detección y corrección (RF-12); como alternativa, engrosado por campo de distancia y reconstrucción |
| Las operaciones booleanas de los patrones fallan o son muy lentas | Alta | Alto | Usar una biblioteca booleana robusta; generar el patrón en 2D sobre una parametrización de la superficie; limitar la densidad de malla |
| El suavizado encoge la pieza y altera el ajuste | Media | Alto | Taubin y HC en lugar de Laplacian puro; límite de desviación (RNF-02) con advertencia |
| El escaneo trae huecos demasiado grandes para rellenar bien | Media | Medio | Relleno automático de huecos (F-12); los mayores al umbral se reportan para revisión |
| El recorte del contorno o el relleno de zonas borra anatomía real | Media | Alto | Zonas marcadas solo por el diseñador, vista previa de la línea de recorte, reporte de cuánto se movió la superficie y opción de deshacer cada zona |
| Reparación de aristas no-manifold elimina caras útiles | Media | Medio | Reporte antes/después y resaltado en el visor; tolerancias configurables |
| Mallas muy densas (más de 1 millón de caras) hacen lento el flujo | Media | Medio | Diezmado opcional al importar, con desviación controlada |
| Licencias de bibliotecas incompatibles con el uso previsto | Baja | Medio | Revisar licencias (GPL, LGPL, MIT, Apache) antes de elegir el stack |
| Parámetros óptimos desconocidos para escaneos reales | Alta | Medio | Calibrar con los 10 escaneos de validación y fijar valores por defecto a partir de ellos |

## 12. Plan de trabajo por fases

El desarrollo avanza en siete fases que siguen el orden del flujo; cada fase termina en una puerta con un criterio comprobable.

```mermaid
---
title: "Siete fases, cada una cerrada por una puerta verificable"
---
flowchart TD
    F0["F0 · Especificación<br/>cerrar las decisiones abiertas (13.1) y aprobar este documento"]
    G0{{"SRS aprobada y decisiones abiertas cerradas"}}
    F1["F1 · Base técnica (M1)<br/>importar STL, visor 3D y prueba de concepto<br/>de bibliotecas con escaneos reales"]
    G1{{"Un escaneo real se importa y se muestra; stack elegido"}}
    F2["F2 · Reparación (M2)<br/>F-01 a F-12 con reporte antes y después,<br/>recorte suave del contorno y zonas de relleno"]
    G2{{"Cero fallos en mallas sintéticas; contorno sin muescas<br/>y zonas lisas en escaneos reales"}}
    F3["F3 · Engrosado y suavizado (M3, M4)<br/>offset, cierre de bordes, autointersecciones<br/>y pasadas Laplacian, Taubin y HC"]
    G3{{"Sólidos manifold en 10 escaneos; RNF-02 y RNF-03 cumplidos"}}
    F4["F4 · Patrones y exportación (M5, M6)<br/>cinco patrones, validación final y exportación STL"]
    G4{{"Primer prototipo impreso sin reparaciones en el slicer"}}
    F5["F5 · Configuración y automatización (M7, M8)<br/>guardar y abrir configuraciones; flujo automático y por etapas"]
    G5{{"Regenerar una ortesis produce un archivo idéntico (RNF-04)"}}
    F6["F6 · Validación final<br/>pruebas físicas y de usabilidad; calibrar valores por defecto"]
    G6{{"Criterios de 10.1 cumplidos: versión 1 aceptada"}}
    F0 --> G0 --> F1 --> G1 --> F2 --> G2 --> F3 --> G3 --> F4 --> G4 --> F5 --> G5 --> F6 --> G6
```

Las duraciones se fijan al cerrar la fase F0, según el tiempo disponible y el resultado de la prueba de concepto de F1. F3 es la fase de mayor riesgo técnico (sección 11).

## 13. Decisiones abiertas y glosario

### 13.1 Decisiones abiertas

Estas preguntas cambian requisitos o arquitectura y conviene cerrarlas antes de la fase 1.

- [ ] **Superficie del escaneo:** resuelta. El escaneo es la cara interna de la ortesis y el grosor se agrega hacia afuera (ver 2.6).
- [ ] **Holgura de ajuste:** resuelta. Se agregó el parámetro holgura\_mm en Engrosado: desplaza la cara interna hacia afuera antes de engrosar (por defecto 0 mm).
- [ ] **Orden del suavizado:** resuelta. El suavizado se aplica en dos fases: antes de engrosar (sobre la superficie) y después (sobre el sólido).
- [ ] **Relleno de huecos:** resuelta. Se agregó el fallo F-12 con relleno automático de huecos bajo un umbral de perímetro.
- [ ] **Líneas sobre la ortesis:** resuelta. Las líneas que traza el diseñador solo definen qué zonas llevan cada patrón (RF-24); el sistema no recorta ni abre la ortesis.
- [ ] **Cierres:** resuelta. El sistema no genera ranuras para correas ni velcro; queda fuera de alcance.
- [ ] **Plataforma:** resuelta. Aplicación web local: servidor en el equipo del diseñador e interfaz en el navegador.
- [ ] **Equipo de referencia:** resuelta. Laptop Acer Predator Triton 500 SE con Intel Core i7 de 13.ª generación, 32 GB de RAM y NVIDIA RTX 3080 de 6 GB.
- [ ] **Borde dentado del escaneo:** resuelta. Se recorta por una línea de recorte suave que nunca sale de la superficie (RF-35); no se mueve el borde existente.
- [ ] **Defectos locales del yeso:** resuelta. El diseñador marca la zona y el sistema la elimina y la rellena (RF-36); las correcciones pasan a ser la referencia de la piel.
- [ ] **Selección de zonas:** abierta. La versión 1 usa punto y radio; falta decidir si se agrega un pincel para defectos alargados.

### 13.2 Glosario

| Término | Definición |
| --- | --- |
| STL | Formato de archivo que describe una superficie como lista de triángulos. |
| Malla | Conjunto de vértices, aristas y caras (triángulos) que representa una superficie. |
| Normal | Vector perpendicular a una cara que indica hacia dónde «mira». |
| Manifold | Malla en la que cada arista pertenece a exactamente dos caras y cada vértice tiene un solo abanico de caras. |
| Watertight (cerrada) | Malla sin bordes abiertos; encierra un volumen. |
| Engrosado (offset) | Generar una segunda superficie a distancia fija de la original y unirlas en un sólido. |
| Autointersección | Caras de una misma malla que se cruzan entre sí. |
| Nervio (strut) | Material que queda entre las perforaciones de un patrón. |
| Voronoi | Patrón de celdas irregulares formado por las regiones más cercanas a un conjunto de puntos semilla. |
| Distancia de Hausdorff | Mayor distancia entre un punto de una malla y la malla más cercana de otra; mide desviación. |
| Slicer | Software que convierte el modelo 3D en instrucciones de impresión (G-code). |
| MoSCoW | Método de priorización: Must, Should, Could, Won't. |
| Rectificación | Corrección del escaneo del yeso antes de diseñar la pieza (en ortesis y prótesis). |
| Línea de recorte (trim line) | Curva por la que se corta el borde de la ortesis. |
| Eliminar y rellenar (erase & fill) | Borrar una zona dañada de la malla y rellenar el hueco con una superficie nueva. |
| Fairing | Dar a una superficie la forma más lisa posible; aquí, minimizando la curvatura (energía de placa delgada). |
| Remallado isotrópico | Rehacer la malla con triángulos de tamaño parecido, cerca de una longitud de arista objetivo. |
