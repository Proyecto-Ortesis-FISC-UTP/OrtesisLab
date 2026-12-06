# OrtesisLab — Especificación de requisitos de software (SRS)

Nov 27, 2026 · @Mateo

## 1. Introducción

Esta SRS fija, de forma verificable, todo lo que OrtesisLab versión 1 debe cumplir: 36 requisitos funcionales, 14 no funcionales y sus interfaces. Sigue la estructura de ISO/IEC/IEEE 29148.

### 1.1 Propósito

Servir de contrato técnico para construir, probar y aceptar el sistema. Un requisito que no esté aquí no forma parte de la versión 1; un cambio de alcance se registra modificando este documento.

### 1.2 Alcance del producto

**OrtesisLab** es una aplicación web local que convierte el escaneo STL de un molde de yeso de una mano en una ortesis personalizada lista para imprimir en 3D. El sistema:

- repara la malla del escaneo y rellena sus huecos pequeños;
- la suaviza antes y después de darle grosor;
- la engrosa hacia afuera sin invadir la superficie de contacto con la piel;
- la divide en zonas y perfora cada una con su propio patrón;
- valida la pieza y la exporta en STL binario;
- guarda la configuración de cada ortesis para regenerarla.

Queda fuera de alcance: gestión de usuarios, costos de impresión, historial de configuraciones, escaneo 3D, laminado y control de impresora, expediente clínico, recorte o apertura de la ortesis y ranuras para cierres.

### 1.3 Definiciones y acrónimos

Los términos geométricos (malla, *manifold*, *watertight*, normal, engrosado, nervio, Voronoi, distancia de Hausdorff) están en el glosario del apéndice B.

| Sigla | Significado |
| --- | --- |
| SRS | Especificación de requisitos de software |
| RF / RNF | Requisito funcional / no funcional |
| CU | Caso de uso |
| RN | Regla de negocio |
| F-xx | Tipo de fallo de malla (F-01 a F-12) |
| API | Interfaz de programación entre la interfaz web y el servidor local |
| MoSCoW | Priorización Must, Should, Could, Won't |

### 1.4 Referencias

- [OrtesisLab — Propuesta de Software](https://claude.ai/artifact/P2ogRgWQ5yPrASnodQoQ5A): flujo, modelo de datos, esquema JSON, arquitectura y riesgos.
- [OrtesisLab — Especificación de casos de uso](https://claude.ai/artifact/DDk6aenG4AxY1bPf8mshxr): CU-01 a CU-09 y reglas RN-01 a RN-14.
- OrtesisLab — Documento de Fundación.
- ISO/IEC/IEEE 29148 — Ingeniería de requisitos.
- G. Taubin (1995); J. Vollmer, R. Mencl y H. Müller (1999); S. Fleishman, I. Drori y D. Cohen-Or (2003): algoritmos de suavizado.
- P. Liepa (2003); P. Eilers (2003); M. Botsch y L. Kobbelt (2004): relleno de huecos, línea de recorte y *fairing* biarmónico.

### 1.5 Organización del documento

La sección 2 describe el producto en general. La 3 detalla los requisitos: interfaces (3.1), funcionales (3.2), y rendimiento, datos, restricciones y calidad (3.3 a 3.6). La 4 indica cómo se verifica cada requisito. Los apéndices traen la trazabilidad, el glosario y los pendientes.

## 2. Descripción general

OrtesisLab es un sistema independiente y monousuario que corre por completo en el equipo del diseñador; solo intercambia archivos con el mundo exterior.

### 2.1 Perspectiva del producto

El sistema se ubica entre dos herramientas externas con las que no se integra: el escáner 3D, que produce el STL de entrada, y el slicer, que recibe el STL de salida. Internamente es una aplicación web local con tres partes en el mismo equipo:

| Parte | Función |
| --- | --- |
| Interfaz web | Corre en el navegador; visor 3D, parámetros y reportes |
| Servidor local | Expone una API solo en 127.0.0.1 y orquesta las etapas |
| Núcleo geométrico | Reparación, suavizado, engrosado, patrones y validación; también usable desde línea de comandos |

El diagrama de arquitectura está en la sección 8 de la propuesta.

### 2.2 Funciones del producto

| Módulo | Función | Requisitos |
| --- | --- | --- |
| M1 Importación y visualización | Cargar el STL binario y mostrarlo en 3D | RF-01 a RF-05 |
| M2 Diagnóstico y reparación | Detectar y corregir los fallos F-01 a F-12, recortar el contorno y corregir defectos locales del yeso | RF-06 a RF-09, RF-35, RF-36 |
| M3 Engrosado y bordes | Dar grosor y holgura hacia afuera y cerrar el sólido | RF-10 a RF-13 |
| M4 Suavizado | Pasadas Laplacian, Taubin y HC en dos fases, con tolerancia de la cara interna y remallado previo | RF-14 a RF-19, RF-37 |
| M5 Patrones | Zonas definidas por líneas, un patrón por zona | RF-20 a RF-24 |
| M6 Validación y exportación | Verificar la pieza y exportar STL binario | RF-25 a RF-27 |
| M7 Configuraciones | Guardar y abrir la configuración de cada ortesis | RF-29, RF-30 |
| M8 Automatización | Flujo completo, por etapas o por lotes | RF-31 a RF-34 |

### 2.3 Características del usuario

Un único perfil: el diseñador de ortesis. Conoce mallas 3D e impresión 3D a nivel básico, no programa y trabaja en español. No hay roles, permisos ni inicio de sesión.

### 2.4 Restricciones

| ID | Restricción |
| --- | --- |
| R-01 | Todo el procesamiento ocurre en el equipo local; ningún dato sale a internet. |
| R-02 | La entrada es un STL binario de superficie abierta, en milímetros. |
| R-03 | La salida es un STL binario cerrado y *manifold*. |
| R-04 | El servidor corre en Windows 10/11 de 64 bits (Linux, objetivo secundario); la interfaz, en Chrome, Edge o Firefox actuales. |
| R-05 | El núcleo geométrico se implementa en Python 3 sobre bibliotecas existentes. |
| R-06 | Las licencias de las bibliotecas usadas deben ser compatibles con el uso previsto. |
| R-07 | Un solo usuario y una ortesis abierta a la vez. |

### 2.5 Supuestos y dependencias

| ID | Supuesto o dependencia |
| --- | --- |
| S-01 | El escaneo del yeso es la cara interna de la ortesis (en contacto con la piel). Confirmado. |
| S-02 | El escaneo cubre una sola mano y viene recortado aproximadamente a la zona de la ortesis. |
| S-03 | El escaneo está en milímetros; si no, el sistema ofrece reescalar (CU-01). |
| S-04 | Las bibliotecas de geometría candidatas (PyMeshLab, trimesh, manifold3d) cubren las operaciones base. |
| S-05 | El equipo de referencia es una Acer Predator Triton 500 SE con Intel Core i7 de 13.ª generación, 32 GB de RAM y NVIDIA RTX 3080 (6 GB declarados). |

### 2.6 Distribución de requisitos

La versión 1 entrega los 24 requisitos funcionales Must. Los 9 Should se incluyen si el plan lo permite y los 3 Could quedan para versiones posteriores.

| Prioridad | Requisitos funcionales | Cantidad |
| --- | --- | --- |
| Must | RF-01, RF-02, RF-03, RF-06, RF-07, RF-09, RF-10, RF-11, RF-12, RF-14, RF-15, RF-16, RF-17, RF-20, RF-21, RF-24, RF-25, RF-27, RF-29, RF-30, RF-31, RF-32, RF-35, RF-36 | 24 |
| Should | RF-04, RF-08, RF-13, RF-18, RF-22, RF-23, RF-26, RF-33, RF-37 | 9 |
| Could | RF-05, RF-19, RF-34 | 3 |

## 3. Requisitos específicos

### 3.1 Interfaces externas

El sistema tiene cuatro fronteras: el diseñador (navegador), el equipo (hardware), el sistema operativo con sus archivos, y la comunicación local entre la interfaz y el servidor.

#### 3.1.1 Interfaz de usuario

| ID | Requisito | Prioridad |
| --- | --- | --- |
| IU-01 | La pantalla principal tiene cuatro áreas: visor 3D, lista de etapas con su estado, panel de parámetros de la etapa activa y panel de reportes. | Must |
| IU-02 | Todos los textos están en español y todas las medidas en milímetros. | Must |
| IU-03 | Cada parámetro muestra su valor por defecto, su rango y una ayuda breve; un valor fuera de rango se marca y no se aplica. | Must |
| IU-04 | El visor permite rotar, hacer zoom y desplazar con el ratón, y resaltar fallos, zonas y desviaciones con color. | Must |
| IU-05 | Toda operación que tarde más de 1 segundo muestra progreso y un botón para cancelar (*propuesta*). | Should |
| IU-06 | Cada error indica la etapa, la causa y una acción sugerida. | Should |
| IU-07 | La interfaz indica cuando hay cambios sin guardar y pide confirmar antes de cerrar la ortesis. | Should |
| IU-08 | El trazado de líneas se hace con clics sobre la superficie; los puntos se pueden mover y borrar. | Must |
| IU-09 | Las zonas de relleno se marcan con un clic sobre la superficie y un radio; antes de aplicar se ven la zona y la línea de recorte, y cada zona se puede deshacer. | Must |

#### 3.1.2 Interfaz de hardware

| ID | Requisito |
| --- | --- |
| IH-01 | No se requiere hardware especial: solo un equipo con teclado, ratón y pantalla. |
| IH-02 | La tarjeta gráfica debe soportar WebGL 2 para el visor 3D. |
| IH-03 | Los requisitos de rendimiento (sección 3.3) se miden en el equipo de referencia S-05. |

#### 3.1.3 Interfaz de software

| ID | Sistema externo | Uso | Formato |
| --- | --- | --- | --- |
| IS-01 | Sistema de archivos | Leer el STL de origen | STL binario: encabezado de 80 bytes, número de triángulos y 50 bytes por triángulo |
| IS-02 | Sistema de archivos | Escribir la pieza exportada | STL binario |
| IS-03 | Sistema de archivos | Leer y escribir la configuración | `.ortesis.json` en UTF-8, según el esquema de la sección 3.4 |
| IS-04 | Navegador | Ejecutar la interfaz web | Chrome, Edge o Firefox actuales |
| IS-05 | Bibliotecas de geometría | Operaciones base de malla y booleanas | API de cada biblioteca; las candidatas están en la sección 8.1 de la propuesta |

#### 3.1.4 Interfaz de comunicaciones

| ID | Requisito | Prioridad |
| --- | --- | --- |
| IC-01 | La interfaz y el servidor se comunican por HTTP en 127.0.0.1, en un puerto local configurable. | Must |
| IC-02 | Parámetros, reportes y estados viajan en JSON; las mallas, en binario. | Must |
| IC-03 | El progreso de las etapas se envía al navegador en tiempo real (por ejemplo, con WebSocket o *Server-Sent Events*). | Should |
| IC-04 | El sistema no abre conexiones salientes a internet. | Must |

Las rutas y formatos exactos de la API se definirán en una especificación OpenAPI aparte.

### 3.2 Requisitos funcionales

Cada requisito tiene un criterio de aceptación medible y un método de verificación: **P** prueba, **D** demostración, **I** inspección, **A** análisis. Se conservan los ID de la propuesta; RF-28 quedó eliminado.

#### 3.2.1 M1 — Importación y visualización

| ID | El sistema deberá… | Criterio de aceptación | Prioridad | CU | Verif. |
| --- | --- | --- | --- | --- | --- |
| RF-01 | Importar archivos STL binarios y rechazar los ASCII. | Un STL binario válido se carga; uno ASCII, vacío o corrupto muestra la causa y no crea la ortesis. | Must | CU-01 | P |
| RF-02 | Mostrar la malla en un visor 3D con rotación, zoom y desplazamiento. | Los tres controles responden con el ratón sobre una malla de 1 000 000 de caras, cumpliendo RNF-06. | Must | CU-01 | D |
| RF-03 | Mostrar vértices, caras, dimensiones (mm) y si la malla es abierta o cerrada. | En 3 mallas de prueba los valores coinciden con los de una herramienta de referencia. | Must | CU-01 | P |
| RF-04 | Comparar dos estados de la malla, superpuestos o lado a lado. | Se puede alternar entre el estado anterior y posterior de cualquier etapa terminada. | Should | CU-02 a CU-05 | D |
| RF-05 | Mostrar un mapa de color de desviación entre dos estados. | El color de cada vértice corresponde a su distancia en mm al otro estado, con leyenda. | Could | CU-04 | P |

#### 3.2.2 M2 — Diagnóstico y reparación

| ID | El sistema deberá… | Criterio de aceptación | Prioridad | CU | Verif. |
| --- | --- | --- | --- | --- | --- |
| RF-06 | Diagnosticar la malla y contar los casos de cada fallo F-01 a F-12. | En una malla sintética con cantidades conocidas de cada fallo, los conteos coinciden. | Must | CU-02 | P |
| RF-07 | Corregir cada fallo activo con la acción definida y en el orden fijo de CU-02. | Tras corregir la malla sintética, el nuevo diagnóstico da 0 en todos los fallos activos, salvo huecos mayores al umbral. | Must | CU-02 | P |
| RF-08 | Permitir activar o desactivar cada tipo de fallo y ajustar sus tolerancias. | Un fallo desactivado conserva su conteo después de reparar. | Should | CU-02 | P |
| RF-09 | Generar un reporte de reparación con conteos antes y después. | El reporte lista los 12 fallos con ambos conteos y los huecos rellenados y no rellenados. | Must | CU-02 | I |
| RF-35 | Recortar el borde por una línea de recorte suave que queda siempre dentro de la superficie, con escala, recorte mínimo y recortes extra configurables. | En un escaneo con muescas inyectadas, el contorno nuevo no tiene giros mayores de 60° en 4 mm fuera de las puntas reales, queda en todo su largo al menos `recorte_min_mm` dentro del borde original y no abre agujeros en la pieza. | Must | CU-02 | P, A |
| RF-36 | Eliminar y rellenar cada zona marcada por el diseñador con una superficie que continúa la curvatura de alrededor; una zona que toca el contorno se recorta en lugar de rellenarse. | Sobre una esfera con un bulto de 3 mm inyectado, la zona rellenada queda a menos de 0,2 mm de la esfera ideal (*propuesta*); una zona que toca el contorno produce recorte y no relleno. | Must | CU-02 | P |

#### 3.2.3 M3 — Engrosado y bordes

| ID | El sistema deberá… | Criterio de aceptación | Prioridad | CU | Verif. |
| --- | --- | --- | --- | --- | --- |
| RF-10 | Desplazar la cara interna hacia afuera según `holgura_mm` y generar la cara exterior a `grosor_mm` hacia afuera. | Ningún vértice de la cara interna queda dentro del escaneo original y el grosor medido cumple RNF-03. | Must | CU-03 | P, A |
| RF-11 | Unir ambas caras por el contorno para formar un sólido. | La salida es cerrada y *manifold*. | Must | CU-03 | P |
| RF-12 | Detectar y corregir autointersecciones del engrosado. | Cero autointersecciones en los 10 escaneos de validación; las no corregibles se marcan en el visor. | Must | CU-03 | P |
| RF-13 | Redondear el borde con un radio entre 0 y `grosor_mm` / 2. | El radio medido en 5 puntos del borde difiere menos de 10 % del configurado (*propuesta*). | Should | CU-03 | A |

#### 3.2.4 M4 — Suavizado

| ID | El sistema deberá… | Criterio de aceptación | Prioridad | CU | Verif. |
| --- | --- | --- | --- | --- | --- |
| RF-14 | Aplicar suavizado Laplacian con pesos uniformes, por distancia o cotangente. | Sobre una esfera con ruido, la desviación respecto a la esfera ideal disminuye. | Must | CU-04 | P |
| RF-15 | Aplicar suavizado Taubin con λ y μ. | Sobre la misma esfera reduce el ruido con menos pérdida de volumen que Laplacian con iguales iteraciones. | Must | CU-04 | P |
| RF-16 | Aplicar suavizado HC Laplacian con α y β. | Sobre la misma esfera reduce el ruido con menos pérdida de volumen que Laplacian con iguales iteraciones. | Must | CU-04 | P |
| RF-17 | Ejecutar dos secuencias de pasadas: previa, sobre la superficie, y final, sobre el sólido. | Se aplican las pasadas configuradas en su orden y fase, y ningún vértice de la cara interna queda hacia adentro del escaneo. | Must | CU-04 | P |
| RF-18 | Reportar el cambio de volumen y la desviación media y máxima en mm. | Los valores coinciden con los calculados aparte por distancia de Hausdorff. | Should | CU-04 | P |
| RF-19 | Ofrecer filtrado bilateral, *fairing* variacional y filtrado espectral. | Cada algoritmo reduce el ruido de la esfera de prueba. | Could | CU-04 | P |
| RF-37 | Configurar en la fase previa la tolerancia de la cara interna, el suavizado del contorno como curva y un remallado isotrópico previo; en la fase final, la tolerancia. | Con tolerancia t, ningún vértice de la cara interna queda más de t mm hacia adentro del escaneo reparado; con remallado, la arista media queda a ±20 % de la objetivo (*propuesta*). | Should | CU-04 | P |

#### 3.2.5 M5 — Patrones

| ID | El sistema deberá… | Criterio de aceptación | Prioridad | CU | Verif. |
| --- | --- | --- | --- | --- | --- |
| RF-20 | Aplicar uno o varios patrones, uno por zona: Voronoi, hexagonal, diamante, cuadrado o macizo. | Cada tipo aplicado a una malla de prueba deja la pieza cerrada y *manifold*. | Must | CU-05 | P |
| RF-21 | Configurar tamaño de celda, ancho de nervio, rotación y semilla por zona. | Cambiar los parámetros de una zona no altera las demás. | Must | CU-05 | P |
| RF-22 | Dejar un margen sin perforar junto al borde. | Ninguna perforación queda a menos de `margen_borde_mm` del borde. | Should | CU-05 | A |
| RF-23 | Mostrar una vista previa de los patrones antes de aplicarlos. | La vista previa aparece sin modificar la malla. | Should | CU-05 | D |
| RF-24 | Dividir la superficie en zonas con líneas trazadas y dejar un nervio continuo sobre cada línea. | Las líneas válidas generan las zonas esperadas, sobre cada línea hay material continuo de al menos `ancho_nervio_mm` y la pieza no queda cortada. | Must | CU-05 | P, A |

#### 3.2.6 M6 — Validación y exportación

| ID | El sistema deberá… | Criterio de aceptación | Prioridad | CU | Verif. |
| --- | --- | --- | --- | --- | --- |
| RF-25 | Validar que la pieza sea cerrada, *manifold*, sin autointersecciones y con la cara interna sin invadir el escaneo. | Una pieza con cada defecto inyectado se rechaza indicando la regla; una correcta se aprueba. | Must | CU-06 | P |
| RF-26 | Verificar que ningún punto tenga menos de `grosor_minimo_mm`. | Una pieza con una zona más delgada se rechaza y la zona se marca. | Should | CU-06 | P |
| RF-27 | Exportar la pieza validada en STL binario sin sobrescribir el STL de origen. | El archivo abre en el slicer sin advertencias de reparación. | Must | CU-06 | P, D |

#### 3.2.7 M7 — Configuraciones

| ID | El sistema deberá… | Criterio de aceptación | Prioridad | CU | Verif. |
| --- | --- | --- | --- | --- | --- |
| RF-29 | Guardar todos los parámetros en un `.ortesis.json` con la ruta y la huella SHA-256 del STL. | El archivo valida contra el esquema de la sección 3.4. | Must | CU-07 | P |
| RF-30 | Abrir una configuración y regenerar la ortesis; guardar de nuevo sobrescribe sin historial. | Regenerar desde la configuración produce un STL idéntico al exportado originalmente. | Must | CU-08 | P |

#### 3.2.8 M8 — Automatización

| ID | El sistema deberá… | Criterio de aceptación | Prioridad | CU | Verif. |
| --- | --- | --- | --- | --- | --- |
| RF-31 | Ejecutar el flujo completo con un solo comando a partir de una configuración. | Desde una configuración válida se obtiene la pieza validada sin intervención. | Must | CU-09 | P |
| RF-32 | Ejecutar el flujo etapa por etapa y repetir una etapa reutilizando las anteriores. | Repetir la etapa N no recalcula las etapas 1 a N−1. | Must | CU-09 | P |
| RF-33 | Mostrar el progreso y permitir cancelar la etapa en curso. | Tras cancelar, los resultados de las etapas anteriores siguen intactos. | Should | CU-04, CU-09 | P |
| RF-34 | Procesar varias configuraciones en lote desde la línea de comandos. | Un lote de 3 configuraciones produce 3 piezas y 3 reportes. | Could | CU-09 | P |

### 3.3 Requisitos de rendimiento

Todas las cifras son *propuesta* y se miden en el equipo de referencia S-05.

| ID | Requisito | Criterio | Prioridad | Verif. |
| --- | --- | --- | --- | --- |
| RNF-05 | El flujo completo termina rápido para mallas típicas. | Menos de 2 minutos para una malla de hasta 500 000 caras. | Should | P |
| RNF-06 | El visor se mueve con fluidez. | Al menos 30 cuadros por segundo con mallas de hasta 1 000 000 de caras. | Should | P |
| CAP-01 | El sistema admite escaneos grandes. | Carga y procesa mallas de hasta 1 000 000 de caras sin agotar la memoria. | Must | P |

### 3.4 Requisitos de datos

Los datos persistentes son solo archivos de configuración; no hay base de datos. El modelo entidad-relación, los valores por defecto y el esquema JSON completo están en las secciones 7.1 a 7.3 de la propuesta y forman parte de esta SRS por referencia.

| ID | Requisito | Prioridad | Verif. |
| --- | --- | --- | --- |
| DAT-01 | Cada ortesis se guarda en un archivo `.ortesis.json` en UTF-8 que valida contra JSON Schema 2020-12 (propuesta, 7.3). | Must | P |
| DAT-02 | El archivo guarda parámetros, líneas y zonas, el recorte del contorno y las zonas de relleno, y la ruta y huella SHA-256 del STL; no guarda mallas. | Must | I |
| DAT-03 | Longitudes en mm, áreas en mm² y ángulos en grados; un punto es `[x, y, z]` en el sistema de coordenadas del STL. | Must | I |
| DAT-04 | `version_esquema` identifica la estructura; las versiones anteriores se migran y las más nuevas se rechazan. | Should | P |
| DAT-05 | Las mallas intermedias de cada etapa solo existen en memoria o en una carpeta temporal durante la sesión. | Must | I |

### 3.5 Restricciones de diseño

| ID | Restricción |
| --- | --- |
| DIS-01 | Arquitectura en cuatro capas: presentación (navegador), aplicación (servidor local), núcleo geométrico e infraestructura. |
| DIS-02 | El núcleo geométrico no depende de la interfaz y se puede ejecutar desde la línea de comandos. |
| DIS-03 | Cada algoritmo implementa una interfaz común (patrón *Strategy*). |
| DIS-04 | El orquestador encadena las etapas (patrón *Pipeline*) y conserva el resultado de cada una. |
| DIS-05 | El servidor escucha solo en 127.0.0.1. |
| DIS-06 | Formatos estándar: STL binario para mallas y JSON Schema 2020-12 para la configuración. |

### 3.6 Atributos de calidad

| ID | Atributo | Requisito | Criterio | Prioridad | Verif. |
| --- | --- | --- | --- | --- | --- |
| RNF-01 | Calidad de malla | Toda pieza exportada es cerrada, *manifold* y sin autointersecciones. | 100 % de las piezas exportadas en las pruebas | Must | P |
| RNF-02 | Fidelidad anatómica | La cara interna nunca se desplaza hacia adentro; el suavizado no la mueve más de lo permitido. Las correcciones de RF-35 y RF-36 cambian la referencia de la piel, así que la desviación se mide contra la malla reparada. | Desviación ≤ 0,5 mm media y ≤ 1,5 mm máxima (*propuesta*) | Must | P, A |
| RNF-03 | Precisión dimensional | El grosor real respeta el configurado. | ±10 % en 20 puntos por pieza (*propuesta*) | Must | A |
| RNF-04 | Reproducibilidad | Mismo STL y configuración producen la misma pieza. | Archivos STL idénticos en dos ejecuciones | Must | P |
| RNF-07 | Usabilidad | Interfaz en español, con valor por defecto, rango y ayuda por parámetro. | Inspección de todos los parámetros | Must | I |
| RNF-08 | Usabilidad | Los errores indican etapa, causa y acción sugerida. | Cada excepción de los CU muestra los tres datos | Should | P |
| RNF-09 | Fiabilidad | El STL de origen nunca se sobrescribe y una etapa fallida no corrompe las anteriores. | Pruebas de fallo inyectado en cada etapa | Must | P |
| RNF-10 | Privacidad y seguridad | Sin envío de datos a internet; servidor solo en 127.0.0.1. | Monitoreo de red durante una sesión completa: cero conexiones salientes | Must | P |
| RNF-11 | Portabilidad | Servidor en Windows 10/11 de 64 bits (Linux secundario); interfaz en Chrome, Edge y Firefox actuales. | Flujo completo ejecutado en cada combinación | Must | D |
| RNF-12 | Mantenibilidad | Algoritmos intercambiables con interfaz común. | Agregar un algoritmo nuevo no modifica el orquestador | Must | I |
| RNF-13 | Mantenibilidad | Pruebas automatizadas del núcleo. | Cobertura ≥ 70 % (*propuesta*) | Should | A |
| RNF-14 | Interoperabilidad | Configuración en JSON legible y versionada. | Cumple DAT-01 y DAT-04 | Should | I |

## 4. Verificación

Cada requisito se verifica con el método indicado en su columna «Verif.»; la versión 1 se acepta cuando se cumplen todos los criterios de 4.4.

### 4.1 Métodos

| Método | Cómo se aplica | Ejemplos |
| --- | --- | --- |
| P — Prueba | Se ejecuta el sistema con datos conocidos y se compara el resultado con el esperado, de forma automatizada cuando es posible | RF-06, RF-25, RNF-04 |
| D — Demostración | Se muestra la función en uso, sin medir valores | RF-02, RF-23, RNF-11 |
| I — Inspección | Se revisa la interfaz, un archivo o el código contra el requisito | RF-09, RNF-07, DAT-02 |
| A — Análisis | Se miden y calculan valores sobre la geometría resultante | RF-13, RF-22, RNF-03 |

### 4.2 Entorno

- Equipo de referencia S-05 con Windows 11 de 64 bits.
- Versiones actuales de Chrome, Edge y Firefox.
- Un slicer de uso común para verificar RF-27.

### 4.3 Datos de prueba

| Conjunto | Contenido | Uso |
| --- | --- | --- |
| Mallas sintéticas básicas | Cubo, cilindro y esfera, con y sin ruido | Suavizado, engrosado, patrones |
| Malla con fallos inyectados | Cantidades conocidas de cada fallo F-01 a F-12 | RF-06 a RF-09 |
| Malla con defectos de yeso inyectados | Muescas en el borde y un bulto, un pliegue y un hoyuelo de tamaño conocido | RF-35, RF-36 |
| Piezas con defectos | Una por cada regla de validación de RF-25 y RF-26 | Validación |
| Escaneos reales | Al menos 10 escaneos de yeso de mano | Integración, rendimiento y calibración |
| Configuraciones de referencia | Archivos `.ortesis.json` válidos e inválidos | DAT-01, DAT-04, RF-30 |

### 4.4 Criterios de aceptación de la versión 1

- [ ] Los 24 requisitos funcionales Must pasan su verificación.
- [ ] Todos los requisitos no funcionales Must pasan su verificación.
- [ ] La malla con fallos inyectados queda con cero fallos activos tras la reparación.
- [ ] Los 10 escaneos reales producen piezas que cumplen RNF-01, RNF-02 y RNF-03 con el flujo automático.
- [ ] Regenerar una ortesis desde su configuración produce un STL idéntico (RNF-04).
- [ ] Al menos 3 prototipos impresos ajustan sobre su yeso de origen sin interferencias.

## Apéndice A. Trazabilidad

Cada objetivo del Documento de Fundación llega a requisitos verificables y a casos de uso; la trazabilidad detallada caso por caso está en la sección 13 de la especificación de casos de uso.

| Objetivo | Requisitos funcionales | Requisitos no funcionales | Casos de uso |
| --- | --- | --- | --- |
| O-1 Filtrar y corregir fallos de la malla | RF-06 a RF-09, RF-35, RF-36 | RNF-01, RNF-02, RNF-09 | CU-02 |
| O-2 Agregar grosor y cerrar bordes | RF-10 a RF-13 | RNF-01, RNF-02, RNF-03 | CU-03 |
| O-3 Suavizar la malla | RF-14 a RF-19, RF-37 | RNF-02 | CU-04 |
| O-4 Colocar patrones | RF-20 a RF-24 | RNF-04 | CU-05 |
| O-5 Automatizar el flujo | RF-31 a RF-34 | RNF-04, RNF-05, RNF-09 | CU-09 |
| O-6 Guardar la configuración | RF-29, RF-30 | RNF-14, DAT-01 a DAT-04 | CU-07, CU-08 |
| Soporte: importar, ver y exportar | RF-01 a RF-05, RF-25 a RF-27 | RNF-06, RNF-07, RNF-11 | CU-01, CU-06 |

## Apéndice B. Glosario

| Término | Definición |
| --- | --- |
| STL | Formato que describe una superficie como lista de triángulos; aquí solo en variante binaria. |
| Malla | Conjunto de vértices, aristas y caras triangulares que representa una superficie. |
| Cara interna | Superficie de la ortesis en contacto con la piel; coincide con el escaneo del yeso. |
| Holgura | Desplazamiento de la cara interna hacia afuera antes de engrosar, para acolchado o ajuste. |
| Normal | Vector perpendicular a una cara que indica hacia dónde mira. |
| *Manifold* | Malla donde cada arista pertenece a exactamente dos caras y cada vértice tiene un solo abanico de caras. |
| Cerrada (*watertight*) | Malla sin bordes abiertos, que encierra un volumen. |
| Engrosado | Generación de una segunda superficie a distancia fija y unión de ambas en un sólido. |
| Autointersección | Caras de una misma malla que se cruzan entre sí. |
| Pasada | Aplicación de un algoritmo de suavizado con sus iteraciones y parámetros. |
| Línea de división | Línea trazada sobre la superficie que separa zonas de patrón; no corta la pieza. |
| Zona de patrón | Región de la superficie con un único patrón y sus parámetros. |
| Nervio | Material que queda entre perforaciones, o sobre una línea de división. |
| Voronoi | Patrón de celdas irregulares formado por las regiones más cercanas a puntos semilla. |
| Distancia de Hausdorff | Mayor distancia entre un punto de una malla y la otra malla; mide desviación. |
| Slicer | Software que convierte el modelo 3D en instrucciones de impresión. |
| Rectificación | Corrección del escaneo del yeso antes de diseñar la pieza. |
| Línea de recorte | Curva suave por la que se corta el borde del escaneo (RF-35). |
| Zona de relleno | Región dañada que el diseñador marca para eliminarla y rellenarla (RF-36). |
| *Fairing* | Dar a una superficie la forma más lisa posible minimizando su curvatura. |
| Tolerancia de cara interna | Cuánto puede bajar el suavizado una cresta de ruido de la cara interna (RF-37). |
| Remallado isotrópico | Rehacer la malla con triángulos de tamaño parecido a una arista objetivo. |

## Apéndice C. Pendientes

- [ ] Confirmar la tarjeta gráfica del equipo de referencia: las RTX 3080 de laptop suelen tener 8 o 16 GB, no 6 GB.
- [ ] Calibrar con los 10 escaneos reales las cifras marcadas como *propuesta*.
- [ ] Elegir las bibliotecas definitivas y revisar sus licencias (R-06).
- [ ] Decidir si la selección de zonas de relleno agrega un pincel para defectos alargados (hoy: punto y radio).
- [ ] Redactar la especificación de la API (OpenAPI) que detalla IC-01 a IC-03.
- [ ] Redactar la especificación de algoritmos de reparación, suavizado, engrosado y patrones.
