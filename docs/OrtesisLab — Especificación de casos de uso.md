# OrtesisLab — Especificación de casos de uso

Nov 27, 2026 · @Mateo

## 1. Introducción

Este documento detalla los nueve casos de uso de OrtesisLab con una plantilla completa: es la referencia para diseñar la interfaz, implementar cada flujo y escribir sus casos de prueba.

### 1.1 Propósito y alcance

Cubre todo lo que el diseñador hace con el sistema, desde importar el escaneo STL del yeso hasta exportar la pieza imprimible y guardar su configuración. Los requisitos citados (RF-xx, RNF-xx) están en la [propuesta de software](https://claude.ai/artifact/P2ogRgWQ5yPrASnodQoQ5A) y se formalizan en la SRS.

### 1.2 Plantilla usada

Cada caso de uso sigue la estructura de Cockburn y RUP, en este orden:

1. **Ficha**: actores, objetivo, prioridad, disparador, precondiciones, garantías de éxito y mínimas, requisitos y reglas relacionadas, frecuencia.
2. **Flujo básico**: el camino feliz, paso a paso, indicando quién actúa (Diseñador o Sistema).
3. **Flujos alternos**: variantes válidas que vuelven al flujo básico o terminan bien. Se numeran por el paso donde nacen (3a, 3b…).
4. **Excepciones**: errores que impiden completar el caso (E1, E2…).
5. **Datos de entrada y salida**.
6. **Notas de interfaz**, cuando aplican, y un diagrama de secuencia con el flujo básico, los alternos y las excepciones.

### 1.3 Convenciones

- **Garantía de éxito**: estado del sistema si el caso termina bien.
- **Garantía mínima**: lo que el sistema asegura aunque el caso falle o se cancele.
- **RN-xx**: regla de negocio definida en la sección 3 de este documento.
- Todas las medidas en milímetros; los rangos de cada parámetro están en la sección 7.2 de la propuesta.

## 2. Actores y resumen

El diseñador de ortesis inicia los nueve casos de uso; el slicer solo recibe el archivo exportado y nunca interactúa con el sistema.

### 2.1 Actores

| Actor | Tipo | Descripción | Interacción |
| --- | --- | --- | --- |
| Diseñador de ortesis | Primario, humano | Único usuario. Conoce mallas 3D e impresión 3D a nivel básico; no programa. | Interfaz web en el navegador del equipo local |
| Software de laminado (slicer) | Secundario, externo | Convierte el STL final en instrucciones de impresión. | Ninguna directa; recibe el archivo exportado |

### 2.2 Casos de uso

| ID | Nombre | Objetivo del diseñador | Prioridad | Relación |
| --- | --- | --- | --- | --- |
| CU-01 | Importar escaneo STL | Crear una ortesis a partir del escaneo del yeso | Must | — |
| CU-02 | Diagnosticar y reparar malla | Obtener una malla sin fallos F-01 a F-12, con el contorno recortado y los defectos del yeso corregidos | Must | Incluye «Inspeccionar malla» |
| CU-03 | Generar grosor y bordes | Convertir la superficie en un sólido cerrado | Must | Incluye «Inspeccionar malla» |
| CU-04 | Suavizar malla | Eliminar ruido antes y después de engrosar | Must | Incluye «Inspeccionar malla» |
| CU-05 | Aplicar patrones por zona | Perforar la pieza con un patrón por zona | Must | Incluye «Inspeccionar malla» |
| CU-06 | Validar y exportar ortesis | Obtener un STL imprimible | Must | Incluye «Inspeccionar malla» |
| CU-07 | Guardar configuración | Conservar los parámetros de la ortesis | Must | — |
| CU-08 | Abrir configuración y regenerar | Retomar una ortesis guardada | Must | Extendido por CU-09 |
| CU-09 | Ejecutar flujo automático | Generar la pieza completa con un solo comando | Must | Extiende CU-08 |

«Inspeccionar malla» es un caso incluido, no una función aparte: rotar, hacer zoom y comparar estados en el visor (RF-02 a RF-05). El diagrama de casos de uso y los diagramas de actividad están en la sección 6 de la propuesta.

## 3. Reglas de negocio

Estas catorce reglas valen para todos los casos de uso; cada caso cita las que aplica.

| ID | Regla | Origen |
| --- | --- | --- |
| RN-01 | El STL de origen nunca se modifica; el sistema trabaja sobre copias en memoria. | RNF-09 |
| RN-02 | Solo se aceptan archivos STL binarios; los STL ASCII se rechazan. | RF-01 |
| RN-03 | La cara interna (en contacto con la piel) nunca se desplaza hacia adentro: grosor y holgura crecen solo hacia afuera. La única excepción es la tolerancia de cara interna del suavizado, que permite bajar crestas de ruido hasta ese valor (RF-37). | RNF-02, RF-10 |
| RN-04 | Solo se rellenan huecos internos con perímetro menor a `max_perimetro_hueco`; el contorno exterior de la ortesis nunca se rellena. | F-12 |
| RN-05 | El suavizado se aplica en dos fases: previa (sobre la superficie abierta, antes de engrosar) y final (sobre el sólido, después). | RF-17 |
| RN-06 | Toda la superficie pertenece a exactamente una zona de patrón; sin líneas de división hay una sola zona. Las líneas solo definen zonas, no recortan la pieza. | RF-24 |
| RN-07 | Sobre cada línea de división queda un nervio continuo que une los patrones vecinos. | RF-24 |
| RN-08 | No se exporta ninguna pieza que no pase la validación: cerrada, *manifold*, sin autointersecciones, cara interna intacta y grosor mínimo. | RF-25, RF-26 |
| RN-09 | Cada ortesis tiene una sola configuración vigente; guardar sobrescribe la anterior (sin historial). | RF-30 |
| RN-10 | Un parámetro fuera de su rango se rechaza y no se aplica. | RNF-07 |
| RN-11 | Todo el procesamiento ocurre en el equipo local; ningún dato sale a internet. | RNF-10 |
| RN-12 | El mismo STL con la misma configuración produce siempre la misma pieza. | RNF-04 |
| RN-13 | El borde del escaneo solo se recorta, nunca se extiende: la línea de recorte queda siempre al menos `recorte_min_mm` dentro del borde original. | RF-35 |
| RN-14 | Las zonas de relleno las marca el diseñador. Una zona que toca el contorno se recorta en lugar de rellenarse. El escaneo corregido (recortado y rellenado) es la referencia de la piel para las etapas siguientes. | RF-36, RNF-02 |

## 4. CU-01 — Importar escaneo STL

| Campo | Detalle |
| --- | --- |
| Actor principal | Diseñador de ortesis |
| Actores secundarios | Ninguno |
| Objetivo | Crear una ortesis nueva a partir del escaneo STL del yeso y verla en el visor |
| Prioridad | Must |
| Disparador | El diseñador elige «Nueva ortesis» |
| Precondiciones | La aplicación está abierta en el navegador; existe un STL binario del escaneo en el equipo |
| Garantía de éxito | Existe una ortesis con nombre y su malla de origen cargada; el visor la muestra con sus datos |
| Garantía mínima | No queda ninguna ortesis a medio crear y el STL queda intacto (RN-01) |
| Requisitos | RF-01, RF-02, RF-03, RNF-06, RNF-09 |
| Reglas de negocio | RN-01, RN-02, RN-11 |
| Frecuencia | Una vez por ortesis |

### Flujo básico

1. **Diseñador:** elige «Nueva ortesis».
2. **Sistema:** pide el nombre de la ortesis y el archivo STL.
3. **Diseñador:** escribe el nombre y selecciona o arrastra el archivo.
4. **Sistema:** verifica que el nombre no esté vacío y que el archivo sea STL binario (RN-02).
5. **Sistema:** lee el archivo, calcula su huella SHA-256 y carga la malla en memoria.
6. **Sistema:** muestra la malla en el visor junto con vértices, caras, dimensiones en mm y si es abierta o cerrada.
7. **Diseñador:** inspecciona la malla (rotar, zoom, desplazar). El caso termina.

### Flujos alternos

- **4a. Nombre vacío:** el sistema marca el campo y vuelve al paso 3.
- **6a. Unidades dudosas:** las dimensiones no corresponden a una mano en milímetros (por ejemplo, menos de 1 mm o más de 10 m). El sistema avisa y ofrece reescalar con un factor; el diseñador acepta o mantiene la escala y se vuelve al paso 6.
- **6b. La malla ya es cerrada:** se esperaba una superficie abierta. El sistema avisa; el diseñador continúa o cancela.

### Excepciones

- **E1 (paso 4). Archivo inválido:** es ASCII, está vacío o está corrupto. El sistema muestra la causa y no crea la ortesis.
- **E2 (paso 5). Lectura fallida:** falla la lectura o no hay memoria suficiente. El sistema informa la causa y no crea la ortesis.
- **E3 (pasos 1 a 4). Cancelación:** el diseñador cancela y no se crea nada.

### Diagrama de secuencia

Los diagramas de secuencia muestran cinco participantes: el diseñador, la interfaz web, el servidor local, el núcleo geométrico y los archivos del equipo. Las flechas continuas son solicitudes y las discontinuas, respuestas. Un fragmento `opt` es un flujo alterno, `alt` separa caminos excluyentes y `break` (en rojo) es una excepción que termina el caso.

```mermaid
---
title: "CU-01: el archivo se valida antes de crear la ortesis"
---
sequenceDiagram
    participant D as Diseñador
    participant I as Interfaz web
    participant S as Servidor local
    participant N as Núcleo geométrico
    participant A as Archivos
    D->>I: Nueva ortesis
    I-->>D: Pide nombre y STL
    D->>I: Nombre y archivo
    opt [nombre vacío] 4a
        I-->>D: Marca el campo
    end
    break [cancela en los pasos 1 a 4] E3
        D->>I: Cancelar
        I-->>D: Nada se crea
    end
    I->>S: Crear ortesis
    S->>A: Leer STL
    A-->>S: Bytes del archivo
    S->>N: Validar y cargar
    break [ASCII, vacío, corrupto o sin memoria] E1, E2
        N-->>S: Error y causa
        S-->>I: Error
        I-->>D: Causa, no se crea
    end
    N->>N: SHA-256 y métricas
    N-->>S: Malla y métricas
    S-->>I: Malla y datos
    I-->>D: Visor 3D y datos
    opt [las dimensiones no parecen mm] 6a
        I-->>D: Ofrece reescalar
        D->>I: Factor o mantener
        I->>S: Reescalar
        S-->>I: Malla reescalada
    end
    opt [la malla ya es cerrada] 6b
        I-->>D: Aviso: malla cerrada
    end
```

El servidor local lee el STL directamente desde la carpeta del diseñador; por eso puede guardar su ruta para CU-07 y CU-08.

### Datos

| Entrada | Tipo | Regla |
| --- | --- | --- |
| Nombre de la ortesis | Texto | Obligatorio |
| Archivo del escaneo | STL binario | RN-02 |

| Salida | Descripción |
| --- | --- |
| Malla de origen | Copia en memoria del escaneo |
| Métricas | Vértices, caras, dimensiones (mm), abierta o cerrada |
| Huella | SHA-256 del archivo, para CU-07 y CU-08 |

### Notas de interfaz

- Permitir arrastrar y soltar el archivo sobre la ventana.
- Mostrar una barra de progreso mientras se lee un archivo grande.

## 5. CU-02 — Diagnosticar y reparar malla

| Campo | Detalle |
| --- | --- |
| Actor principal | Diseñador de ortesis |
| Actores secundarios | Ninguno |
| Objetivo | Obtener una malla de superficie sin los fallos F-01 a F-12, con el contorno recortado por una línea suave y sin defectos locales del yeso |
| Prioridad | Must |
| Disparador | El diseñador elige «Diagnosticar» sobre una ortesis abierta |
| Precondiciones | La ortesis tiene su malla de origen cargada (CU-01) |
| Garantía de éxito | Existe una malla reparada sin fallos activos, recortada y con las zonas marcadas corregidas, y un reporte antes/después |
| Garantía mínima | La malla de origen sigue disponible sin cambios; nada parcial reemplaza a la última malla aceptada |
| Requisitos | RF-04 a RF-09, RF-35, RF-36, RNF-01, RNF-02, RNF-08, RNF-09 |
| Reglas de negocio | RN-01, RN-04, RN-10, RN-13, RN-14 |
| Frecuencia | Una o más veces por ortesis |

### Flujo básico

1. **Diseñador:** inicia el diagnóstico.
2. **Sistema:** analiza la malla, cuenta los casos de cada fallo F-01 a F-12, los resalta en el visor y lista los huecos con su perímetro.
3. **Diseñador:** revisa el diagnóstico y, si quiere, desactiva tipos de fallo o ajusta `tolerancia_fusion_mm`, `area_minima_mm2` y `max_perimetro_hueco`.
4. **Sistema:** valida los parámetros (RN-10).
5. **Diseñador:** confirma la reparación.
6. **Sistema:** aplica las correcciones activas en este orden: F-09, F-01, F-03, F-02, F-07, F-08, F-10, F-04, F-05, F-12, F-11, F-06.
7. **Sistema:** vuelve a diagnosticar la malla resultante.
8. **Sistema:** muestra el reporte antes/después y la malla reparada, con opción de compararla con la de origen (RF-04).
9. **Sistema:** calcula la línea de recorte con `escala_mm` y `recorte_min_mm` y la dibuja sobre la malla junto al borde original (RF-35).
10. **Diseñador:** ajusta la escala o el recorte mínimo, o marca recortes extra en puntos del borde, y confirma.
11. **Sistema:** corta la malla por la línea de recorte (RN-13).
12. **Diseñador:** marca cada zona dañada (bulto, pliegue u hoyuelo) con un clic y un radio. Puede no marcar ninguna.
13. **Sistema:** elimina cada zona, rellena el hueco con una superficie que continúa la curvatura de alrededor y muestra cuánto se movió la superficie (RF-36).
14. **Diseñador:** acepta el resultado. La malla corregida pasa a ser la referencia de la piel (RN-14). El caso termina.

### Flujos alternos

- **2a. Sin fallos:** el sistema lo indica y el caso termina sin cambios en la malla.
- **4a. Parámetro fuera de rango:** el sistema lo rechaza, muestra el rango válido y vuelve al paso 3.
- **8a. Quedan fallos:** el sistema los lista y resalta. El diseñador ajusta tolerancias y vuelve al paso 3, o acepta explícitamente el riesgo; esa aceptación queda en el reporte.
- **8b. Huecos mayores al umbral:** se reportan sin rellenar (RN-04). El diseñador sube `max_perimetro_hueco` y vuelve al paso 3, o continúa.
- **9a. Recorte desactivado:** con `recorte_contorno.activo` en falso, el sistema conserva el borde del escaneo y salta al paso 12.
- **10a. El recorte quita demasiado:** el diseñador baja `escala_mm` o `recorte_min_mm` y el sistema vuelve al paso 9.
- **13a. La zona toca el contorno:** el sistema no la rellena; la convierte en un recorte extra y vuelve al paso 9 (RN-14).
- **13b. El defecto sigue visible:** la zona no lo cubre completo. El diseñador mueve el centro o aumenta el radio (como guía, el doble del ancho visible del defecto) y el sistema repite el paso 13.
- **13c. Deshacer una zona:** el sistema la quita de la lista y recalcula desde el paso 11.
- **14a. El diseñador rechaza el resultado:** el sistema descarta la malla reparada y vuelve al paso 3.

### Excepciones

- **E1 (paso 6). Falla un algoritmo:** el sistema se detiene, conserva la malla anterior e indica la corrección que falló y su causa (RNF-08).
- **E2 (paso 6). Resultado inválido:** la reparación dejaría la malla vacía o sin la pieza principal. El sistema la descarta e informa.
- **E3 (paso 6). Cancelación:** el diseñador cancela; el sistema descarta el resultado parcial.
- **E4 (paso 11). Corte inválido:** el recorte dejaría la pieza en varias partes o sin superficie. El sistema lo descarta y sugiere bajar `recorte_min_mm` o `escala_mm`.
- **E5 (paso 13). Relleno imposible:** el hueco de la zona tiene más de un borde (por ejemplo, encierra otro hueco no rellenado). El sistema descarta esa zona e indica que se rellene primero el hueco o se ajuste el radio.

### Diagrama de secuencia

```mermaid
---
title: "CU-02: el diseñador confirma la reparación, ajusta el recorte y marca las zonas"
---
sequenceDiagram
    participant D as Diseñador
    participant I as Interfaz web
    participant S as Servidor local
    participant N as Núcleo geométrico
    D->>I: Diagnosticar
    I->>S: Diagnosticar malla
    S->>N: Diagnosticar fallos
    N-->>S: Conteos y huecos
    S-->>I: Reporte
    I-->>D: Fallos resaltados
    opt [sin fallos] 2a
        I-->>D: Sin fallos, termina
    end
    D->>I: Ajusta y confirma
    I->>S: Reparar (parámetros)
    opt [parámetro fuera de rango] 4a
        S-->>I: Rango válido
        I-->>D: Corrige el valor
    end
    S->>N: Corregir en orden fijo
    break [falla un algoritmo o el resultado es inválido] E1, E2
        N-->>S: Error
        S-->>I: Malla anterior
        I-->>D: Corrección y causa
    end
    break [el diseñador cancela] E3
        D->>I: Cancelar
        I->>S: Cancelar
        S-->>I: Resultado descartado
    end
    N->>N: Re-diagnosticar
    N-->>S: Malla y reporte
    S-->>I: Antes y después
    I-->>D: Reporte comparado
    opt [quedan fallos o huecos mayores al umbral] 8a, 8b
        I-->>D: Fallos pendientes
        D->>I: Ajusta o acepta
    end
    opt [recorte del contorno activo] 9-11
        I->>S: Vista previa de la línea de recorte
        S->>N: Línea de Whittaker con restricción
        N-->>S: Polilínea y área recortada
        S-->>I: Línea de recorte
        I-->>D: Borde original y línea de recorte
        D->>I: Ajusta escala, recorte mínimo o extras
    end
    loop [cada zona dañada] 12
        D->>I: Clic y radio
        I->>S: Vista previa de la zona
        S->>N: Zona geodésica
        N-->>S: Área y si toca el contorno
        S-->>I: Zona
        I-->>D: Zona dibujada
        opt [la zona toca el contorno] 13a
            I-->>D: Aviso: se recortará
        end
    end
    D->>I: Aplicar recorte y zonas
    I->>S: Guardar parámetros y ejecutar reparación
    S->>N: Recortar, eliminar y rellenar
    break [corte inválido o relleno imposible] E4, E5
        N-->>S: Error
        S-->>I: Etapa fallida
        I-->>D: Causa y acción
    end
    N-->>S: Malla corregida y desplazamientos
    S-->>I: Etapa completada
    I-->>D: Malla corregida y reporte
    alt [acepta] 14
        D->>I: Acepta
        I->>S: Fijar malla
    else [rechaza] 14a
        D->>I: Rechaza
        I->>S: Descartar
        S-->>I: Malla anterior
    end
```

El diagrama cubre los pasos 1 a 8. Los pasos 9 a 13 siguen el mismo patrón: la interfaz pide la operación, el servidor crea una tarea y la respuesta llega por eventos.

### Datos

| Entrada | Tipo | Regla |
| --- | --- | --- |
| Malla de origen | Malla abierta | Salida de CU-01 |
| `fallos_activos` | Lista F-01 a F-12 | Por defecto, todos |
| `tolerancia_fusion_mm` | Decimal | 0 a 0,1 |
| `area_minima_mm2` | Decimal | 0 a 0,01 |
| `max_perimetro_hueco` | Decimal (mm) | 0 a 150; 0 = no rellenar |
| `recorte_contorno.activo` | Booleano | Por defecto, verdadero |
| `recorte_contorno.escala_mm` | Decimal (mm) | 2 a 20; por defecto 8 |
| `recorte_contorno.recorte_min_mm` | Decimal (mm) | 0 a 10; por defecto 1 |
| `recorte_contorno.recortes_extra` | Lista de {punto, profundidad_mm, ancho_mm} | Profundidad 0 a 15; ancho 1 a 30 |
| `zonas_relleno` | Lista de {centro, radio_mm, margen_contorno_mm} | Radio 2 a 40; margen 0 a 10, por defecto 4; se aplican en orden |

| Salida | Descripción |
| --- | --- |
| Malla reparada | Superficie abierta sin fallos activos, recortada y con las zonas corregidas |
| Línea de recorte | Polilínea del contorno nuevo |
| Reporte de reparación | Conteo por fallo antes y después, huecos rellenados y no rellenados, área recortada, desplazamiento máximo de cada zona y riesgos aceptados |

### Notas de interfaz

- Cada fallo del reporte se puede seleccionar para ver dónde está en el visor.
- Los huecos no rellenados se marcan con un color distinto.
- El borde original y la línea de recorte se dibujan con colores distintos, para ver cuánto se recorta.
- La herramienta de zona muestra un círculo sobre la superficie con el radio elegido antes de aplicar; cada zona aplicada aparece en una lista desde la que se puede deshacer.

## 6. CU-03 — Generar grosor y bordes

| Campo | Detalle |
| --- | --- |
| Actor principal | Diseñador de ortesis |
| Actores secundarios | Ninguno |
| Objetivo | Convertir la superficie del escaneo en un sólido cerrado con el grosor indicado |
| Prioridad | Must |
| Disparador | El diseñador elige «Engrosar» |
| Precondiciones | Malla reparada (CU-02) y suavizada en la fase previa (CU-04) |
| Garantía de éxito | Existe un sólido cerrado y *manifold* cuya cara interna no invade el escaneo, con grosor medido |
| Garantía mínima | La superficie suavizada previa sigue disponible sin cambios |
| Requisitos | RF-10 a RF-13, RNF-01, RNF-02, RNF-03 |
| Reglas de negocio | RN-03, RN-10 |
| Frecuencia | Una o más veces por ortesis |

### Flujo básico

1. **Diseñador:** indica `grosor_mm`, `holgura_mm` y `radio_borde_mm`.
2. **Sistema:** valida los rangos (RN-10) y que el radio no supere la mitad del grosor.
3. **Sistema:** si la holgura es mayor que 0, desplaza la cara interna hacia afuera esa distancia (RN-03).
4. **Sistema:** genera la superficie exterior desplazada `grosor_mm` hacia afuera siguiendo las normales.
5. **Sistema:** une la cara interna y la exterior por el contorno y obtiene un sólido cerrado.
6. **Sistema:** si el radio es mayor que 0, redondea el borde.
7. **Sistema:** detecta y corrige autointersecciones.
8. **Sistema:** verifica que la cara interna no invada el escaneo original (RN-03) y mide el grosor mínimo y máximo.
9. **Sistema:** muestra el sólido y las medidas de grosor.
10. **Diseñador:** acepta el resultado. El caso termina.

### Flujos alternos

- **2a. Parámetro fuera de rango:** el sistema lo rechaza, muestra el rango válido y vuelve al paso 1.
- **7a. Autointersecciones sin corrección:** el sistema marca las zonas afectadas. El diseñador reduce el grosor (paso 1) o vuelve a CU-04 para reforzar el suavizado previo.
- **9a. Grosor fuera de tolerancia:** el grosor medido difiere más de ±10 % del configurado (RNF-03). El sistema resalta las zonas; el diseñador vuelve al paso 1 o acepta.
- **10a. El diseñador rechaza el resultado:** el sistema descarta el sólido y vuelve al paso 1.

### Excepciones

- **E1 (pasos 3 a 7). Falla un algoritmo:** el sistema se detiene, conserva la superficie previa e indica el paso y la causa.
- **E2 (paso 5). Contorno imposible de cerrar:** quedan bordes con fallos residuales. El sistema lo informa y sugiere repetir CU-02.
- **E3 (paso 8). Invasión de la cara interna:** el sistema descarta el sólido, porque viola RN-03, e indica las zonas.
- **E4. Cancelación:** el diseñador cancela; el sistema descarta el resultado parcial.

### Diagrama de secuencia

```mermaid
---
title: "CU-03: la cara interna se verifica antes de entregar el sólido"
---
sequenceDiagram
    participant D as Diseñador
    participant I as Interfaz web
    participant S as Servidor local
    participant N as Núcleo geométrico
    D->>I: Parámetros de grosor
    I->>S: Engrosar (parámetros)
    opt [parámetro fuera de rango] 2a
        S-->>I: Rango válido
        I-->>D: Corrige el valor
    end
    S->>N: Engrosar
    N->>N: Aplicar holgura
    N->>N: Cara exterior
    N->>N: Cerrar contorno
    N->>N: Redondear borde
    N->>N: Autointersecciones
    break [falla un algoritmo o el contorno no cierra] E1, E2
        N-->>S: Error
        S-->>I: Superficie previa
        I-->>D: Etapa y causa
    end
    N->>N: Chequear invasión
    break [la cara interna invade el escaneo] E3
        N-->>S: Viola RN-03
        S-->>I: Sólido descartado
        I-->>D: Zonas marcadas
    end
    N->>N: Medir grosor
    N-->>S: Sólido y medidas
    S-->>I: Sólido y medidas
    I-->>D: Sólido y grosor
    opt [autointersecciones o grosor fuera de tolerancia] 7a, 9a
        I-->>D: Zonas resaltadas
        D->>I: Ajusta parámetros
    end
    break [el diseñador cancela] E4
        D->>I: Cancelar
        I->>S: Cancelar
        S-->>I: Resultado descartado
    end
    alt [acepta] 10
        D->>I: Acepta
        I->>S: Fijar sólido
    else [rechaza] 10a
        D->>I: Rechaza
        I->>S: Descartar
    end
```

### Datos

| Entrada | Tipo | Regla |
| --- | --- | --- |
| Superficie suavizada | Malla abierta | Salida de CU-04, fase previa |
| `grosor_mm` | Decimal | 1,5 a 6,0 |
| `holgura_mm` | Decimal | 0 a 3,0, solo hacia afuera |
| `radio_borde_mm` | Decimal | 0 a `grosor_mm` / 2 |
| `direccion` | Fija | Siempre exterior |

| Salida | Descripción |
| --- | --- |
| Sólido cerrado | Malla *manifold* y sin autointersecciones |
| Medidas | Grosor mínimo y máximo; zonas corregidas o marcadas |

## 7. CU-04 — Suavizar malla

| Campo | Detalle |
| --- | --- |
| Actor principal | Diseñador de ortesis |
| Actores secundarios | Ninguno |
| Objetivo | Eliminar el ruido del escaneo y las imperfecciones del yeso sin alterar el ajuste |
| Prioridad | Must |
| Disparador | El diseñador elige «Suavizar» e indica la fase |
| Precondiciones | Fase previa: malla reparada (CU-02). Fase final: sólido generado (CU-03) |
| Garantía de éxito | Existe la malla suavizada de la fase, con la cara interna intacta y su desviación medida |
| Garantía mínima | La malla anterior al suavizado sigue disponible sin cambios |
| Requisitos | RF-05, RF-14 a RF-19, RF-33, RF-37, RNF-02 |
| Reglas de negocio | RN-03, RN-05, RN-10 |
| Frecuencia | Dos veces por ortesis (una por fase), con repeticiones |

### Flujo básico

1. **Diseñador:** elige la fase: previa (superficie abierta) o final (sólido).
2. **Sistema:** muestra la secuencia de pasadas de esa fase; por defecto, una pasada Taubin de 10 iteraciones con λ = 0,5 y μ = −0,53.
3. **Diseñador:** agrega, quita o reordena pasadas; en cada una elige algoritmo (Laplacian, Taubin o HC), iteraciones y parámetros. Ajusta también las opciones de la fase (RF-37): tolerancia de la cara interna y, en la previa, suavizar el contorno como curva y el remallado previo.
4. **Sistema:** valida rangos y reglas: |μ| > λ en Taubin y órdenes sin repetir (RN-10).
5. **Diseñador:** ejecuta el suavizado.
6. **Sistema:** en la fase previa, si hay remallado, rehace primero la malla con la arista objetivo; luego ejecuta las pasadas en orden y muestra el progreso con opción de cancelar (RF-33).
7. **Sistema:** después de cada iteración, detecta los vértices de la cara interna que quedaron más de `tolerancia_cara_interna_mm` hacia adentro del escaneo reparado y los devuelve a ese límite (RN-03).
8. **Sistema:** muestra la malla suavizada, el cambio de volumen, la desviación media y máxima, y el mapa de desviación.
9. **Diseñador:** acepta el resultado. El caso termina; tras la fase previa sigue CU-03 y tras la final, CU-05.

### Flujos alternos

- **1a. Aún no hay sólido:** el sistema solo ofrece la fase previa.
- **3a. Algoritmo avanzado:** si la versión lo incluye, el diseñador elige filtrado bilateral, *fairing* o filtrado espectral (RF-19, Could).
- **4a. Parámetro inválido:** el sistema señala la pasada y el parámetro, y vuelve al paso 3.
- **8a. Desviación por encima del límite:** supera 0,5 mm en promedio o 1,5 mm en algún punto (RNF-02). El sistema advierte y resalta las zonas; el diseñador ajusta las pasadas (paso 3) o acepta.
- **9a. El diseñador rechaza el resultado:** el sistema restaura la malla previa y vuelve al paso 3.

### Excepciones

- **E1 (paso 6). Falla un algoritmo:** el sistema descarta las pasadas, conserva la malla previa e informa la pasada que falló.
- **E2 (paso 6, fase final). Malla dañada:** el sólido deja de ser cerrado o *manifold*. El sistema descarta el resultado e informa.
- **E3 (paso 6). Cancelación:** el diseñador cancela; el sistema restaura la malla previa.

### Diagrama de secuencia

```mermaid
---
title: "CU-04: cada fase de suavizado termina protegiendo la cara interna"
---
sequenceDiagram
    participant D as Diseñador
    participant I as Interfaz web
    participant S as Servidor local
    participant N as Núcleo geométrico
    D->>I: Elige la fase
    opt [aún no hay sólido] 1a
        I-->>D: Solo fase previa
    end
    I-->>D: Pasadas de la fase
    D->>I: Edita pasadas
    I->>S: Suavizar (pasadas)
    opt [parámetro inválido] 4a
        S-->>I: Pasada y parámetro
        I-->>D: Corrige la pasada
    end
    S->>N: Ejecutar pasadas
    N->>N: Pasadas 1 a N
    N-->>S: Progreso
    S-->>I: Progreso
    break [falla un algoritmo o el sólido se daña] E1, E2
        N-->>S: Error
        S-->>I: Malla previa
        I-->>D: Pasada y causa
    end
    break [el diseñador cancela] E3
        D->>I: Cancelar
        I->>S: Cancelar
        S-->>I: Malla previa
    end
    N->>N: Fijar cara interna
    N->>N: Medir desviación
    N-->>S: Malla y métricas
    S-->>I: Malla y desviación
    I-->>D: Mapa de desviación
    opt [desviación por encima del límite] 8a
        I-->>D: Zonas resaltadas
    end
    alt [acepta] 9
        D->>I: Acepta
        I->>S: Fijar malla
    else [rechaza] 9a
        D->>I: Rechaza
        I->>S: Restaurar
        S-->>I: Malla previa
    end
```

### Datos

| Entrada | Tipo | Regla |
| --- | --- | --- |
| Fase | previa o final | RN-05 |
| Pasada: `orden` | Entero ≥ 1 | Único por fase |
| Pasada: `algoritmo` | laplacian, taubin, hc | — |
| Pasada: `iteraciones` | Entero | 1 a 200 |
| Pasada: `lambda`, `mu` | Decimal | 0 a 1; −1 a 0; \|μ\| > λ |
| Pasada: `alpha`, `beta` | Decimal | 0 a 1 |
| Pasada: `pesos` | uniforme, distancia, cotangente | Solo Laplacian |
| `tolerancia_cara_interna_mm` | Decimal (mm) | 0 a 1,5; por defecto 0. Subir `holgura_mm` al menos lo mismo |
| `suavizar_contorno` | Booleano | Solo fase previa; por defecto, falso |
| `remallado_mm` | Decimal (mm) o vacío | Solo fase previa; 0,3 a 5,0; vacío = sin remallado |

| Salida | Descripción |
| --- | --- |
| Malla suavizada | Superficie (fase previa) o sólido (fase final) |
| Métricas | Cambio de volumen (%), desviación media y máxima (mm), vértices de la cara interna corregidos |

### Notas de interfaz

- La lista de pasadas se edita como una tabla que se puede reordenar.
- El mapa de desviación usa una escala de color con su leyenda en milímetros.

## 8. CU-05 — Aplicar patrones por zona

| Campo | Detalle |
| --- | --- |
| Actor principal | Diseñador de ortesis |
| Actores secundarios | Ninguno |
| Objetivo | Dividir la ortesis en zonas con líneas y perforar cada zona con su propio patrón |
| Prioridad | Must |
| Disparador | El diseñador elige «Patrones» |
| Precondiciones | Sólido suavizado en la fase final (CU-04) |
| Garantía de éxito | Existe la pieza perforada por zonas, cerrada y *manifold*, con nervio continuo sobre cada línea |
| Garantía mínima | El sólido suavizado sigue disponible sin cambios |
| Requisitos | RF-20 a RF-24, RNF-01, RNF-04 |
| Reglas de negocio | RN-06, RN-07, RN-10, RN-12 |
| Frecuencia | Una o más veces por ortesis |

### Flujo básico

1. **Diseñador:** traza una o más líneas sobre la superficie haciendo clic en puntos, y ajusta el ancho de nervio de cada línea.
2. **Sistema:** proyecta cada línea sobre la malla y verifica que se cierre sobre sí misma o vaya de borde a borde (RN-06).
3. **Sistema:** divide la superficie en zonas y pinta cada una de un color.
4. **Diseñador:** para cada zona elige el tipo de patrón (Voronoi, hexagonal, diamante, cuadrado o macizo) y sus parámetros.
5. **Sistema:** valida los parámetros (RN-10) y que cada zona tenga patrón.
6. **Sistema:** muestra la vista previa de todos los patrones sobre la superficie (RF-23).
7. **Diseñador:** confirma.
8. **Sistema:** perfora cada zona según su patrón (las macizas no se perforan), deja un nervio continuo sobre cada línea (RN-07) y un margen sin perforar junto al borde (RF-22).
9. **Sistema:** verifica que la pieza siga cerrada y *manifold*, mide el nervio más delgado y muestra el resultado.
10. **Diseñador:** acepta el resultado. El caso termina.

### Flujos alternos

- **1a. Sin líneas:** toda la superficie es una sola zona (RN-06); se continúa en el paso 4.
- **2a. Línea que no delimita una zona:** no se cierra ni llega a un borde. El sistema la resalta y vuelve al paso 1.
- **4a. Todas las zonas macizas:** en el paso 8 no se perfora nada y se continúa en el paso 9.
- **5a. Parámetro inválido:** el sistema señala la zona y el parámetro, y vuelve al paso 4.
- **7a. Cambios tras la vista previa:** el diseñador vuelve al paso 1 (líneas) o al 4 (patrones).
- **9a. Nervios demasiado delgados:** quedan por debajo de `grosor_minimo_mm`. El sistema resalta las zonas y sugiere aumentar el ancho de nervio; el diseñador vuelve al paso 4 o acepta.
- **10a. El diseñador rechaza el resultado:** el sistema descarta la pieza perforada y vuelve al paso 4.

### Excepciones

- **E1 (paso 8). Falla la operación booleana:** el sistema conserva el sólido previo e indica la zona donde falló.
- **E2 (paso 8). Cancelación:** el diseñador cancela; el sistema descarta el resultado parcial.

### Diagrama de secuencia

```mermaid
---
title: "CU-05: las líneas definen zonas y cada zona recibe su patrón"
---
sequenceDiagram
    participant D as Diseñador
    participant I as Interfaz web
    participant S as Servidor local
    participant N as Núcleo geométrico
    D->>I: Traza líneas
    opt [sin líneas] 1a
        I-->>D: Una sola zona
    end
    I->>S: Líneas (puntos)
    S->>N: Proyectar y dividir
    alt [una línea no delimita una zona] 2a
        N-->>S: Línea inválida
        S-->>I: Línea inválida
        I-->>D: Línea resaltada
    else [líneas válidas]
        N-->>S: Zonas
        S-->>I: Zonas
        I-->>D: Zonas coloreadas
    end
    D->>I: Patrón por zona
    I->>S: Parámetros de zonas
    opt [parámetro inválido] 5a
        S-->>I: Zona y parámetro
        I-->>D: Corrige la zona
    end
    S->>N: Vista previa
    N-->>S: Previa
    S-->>I: Previa
    I-->>D: Vista previa
    opt [cambios tras la vista previa] 7a
        D->>I: Edita líneas o zonas
    end
    D->>I: Confirma
    I->>S: Aplicar patrones
    S->>N: Perforar zonas
    N->>N: Nervio en líneas
    N->>N: Margen de borde
    break [falla la operación booleana] E1
        N-->>S: Error en zona
        S-->>I: Sólido previo
        I-->>D: Zona y causa
    end
    break [el diseñador cancela] E2
        D->>I: Cancelar
        I->>S: Cancelar
        S-->>I: Resultado descartado
    end
    N->>N: Validar y medir
    N-->>S: Pieza y nervio mín.
    S-->>I: Pieza perforada
    I-->>D: Pieza y métricas
    opt [nervios demasiado delgados] 9a
        I-->>D: Zonas resaltadas
    end
    alt [acepta] 10
        D->>I: Acepta
        I->>S: Fijar pieza
    else [rechaza] 10a
        D->>I: Rechaza
        I->>S: Descartar
    end
```

### Datos

| Entrada | Tipo | Regla |
| --- | --- | --- |
| Sólido suavizado | Malla cerrada | Salida de CU-04, fase final |
| Línea: `puntos` | Lista de puntos \[x, y, z\] | Mínimo 2; cerrada o de borde a borde |
| Línea: `ancho_nervio_mm` | Decimal | 1,5 a 10 |
| Zona: `tipo` | voronoi, hexagonal, diamante, cuadrado, macizo | Una por zona |
| Zona: `tamano_celda_mm` | Decimal | 3 a 30 |
| Zona: `ancho_nervio_mm` | Decimal | 1,5 a 10 |
| Zona: `margen_borde_mm` | Decimal | 0 a 20 |
| Zona: `rotacion_grados` | Decimal | 0 a 360 |
| Zona: `semilla` | Entero | Solo Voronoi; fija la reproducibilidad (RN-12) |

| Salida | Descripción |
| --- | --- |
| Pieza perforada | Sólido cerrado con los patrones aplicados |
| Mapa de zonas | Líneas, zonas y patrón de cada una |
| Métricas | Ancho del nervio más delgado (mm) |

### Notas de interfaz

- Los puntos de una línea se pueden mover o borrar después de trazarla.
- Al hacer clic en una zona se abren sus parámetros.

## 9. CU-06 — Validar y exportar ortesis

| Campo | Detalle |
| --- | --- |
| Actor principal | Diseñador de ortesis |
| Actores secundarios | Slicer (recibe el archivo fuera del sistema) |
| Objetivo | Obtener un STL binario que se imprima sin reparaciones en el slicer |
| Prioridad | Must |
| Disparador | El diseñador elige «Exportar» |
| Precondiciones | Pieza con patrones aplicados (CU-05) |
| Garantía de éxito | Existe un STL binario validado en la ubicación elegida |
| Garantía mínima | Si la validación falla no se escribe ningún archivo; la pieza sigue en memoria y el STL de origen queda intacto |
| Requisitos | RF-25, RF-26, RF-27, RNF-01, RNF-02, RNF-03 |
| Reglas de negocio | RN-01, RN-03, RN-08 |
| Frecuencia | Una o más veces por ortesis |

### Flujo básico

1. **Diseñador:** elige «Exportar».
2. **Sistema:** valida la pieza contra cinco reglas: cerrada, *manifold*, sin autointersecciones, cara interna sin invadir el escaneo (RN-03) y grosor mayor o igual a `grosor_minimo_mm` en todo punto.
3. **Sistema:** muestra el resultado de cada regla; todas aprobadas.
4. **Diseñador:** escribe el nombre del archivo y elige la carpeta de destino.
5. **Sistema:** genera el STL binario y lo guarda en el destino elegido.
6. **Sistema:** confirma el nombre, la carpeta y el tamaño del archivo. El caso termina; el diseñador lleva el archivo al slicer.

### Flujos alternos

- **3a. Falla una o más reglas:** el sistema muestra cada regla fallida, resalta su zona en el visor y sugiere la etapa a repetir (CU-02, CU-03, CU-04 o CU-05). No exporta (RN-08) y el caso termina.
- **4a. El destino es el STL de origen:** el sistema lo rechaza (RN-01) y vuelve al paso 4.
- **4b. Ya existe un archivo con ese nombre:** el sistema pide confirmar si lo sobrescribe; si no, vuelve al paso 4.

### Excepciones

- **E1 (paso 5). Error de escritura:** sin permisos o disco lleno. El sistema informa la causa; la pieza sigue en memoria.
- **E2 (paso 4). Cancelación:** el diseñador cancela y no se escribe nada.

### Diagrama de secuencia

```mermaid
---
title: "CU-06: solo una pieza que aprueba las cinco reglas llega al disco"
---
sequenceDiagram
    participant D as Diseñador
    participant I as Interfaz web
    participant S as Servidor local
    participant N as Núcleo geométrico
    participant A as Archivos
    D->>I: Exportar
    I->>S: Validar pieza
    S->>N: Validar 5 reglas
    N->>N: Cerrada y manifold
    N->>N: Autointersecciones
    N->>N: Cara interna
    N->>N: Grosor mínimo
    break [falla alguna regla] 3a
        N-->>S: Reglas fallidas
        S-->>I: Reporte
        I-->>D: Zonas y etapa
    end
    N-->>S: Aprobada
    S-->>I: Aprobada
    I-->>D: Pide destino
    break [el diseñador cancela] E2
        D->>I: Cancelar
        I-->>D: Nada se escribe
    end
    D->>I: Nombre y carpeta
    I->>S: Exportar (destino)
    opt [el destino es el STL de origen] 4a
        S-->>I: Rechazado (RN-01)
        I-->>D: Elige otro destino
    end
    opt [ya existe un archivo con ese nombre] 4b
        S-->>I: ¿Sobrescribir?
        I-->>D: Pide confirmar
        D->>I: Sí o no
    end
    S->>A: Escribir STL binario
    break [sin permisos o disco lleno] E1
        A-->>S: Error de escritura
        S-->>I: Error
        I-->>D: Causa del error
    end
    A-->>S: Escrito
    S-->>I: Ruta y tamaño
    I-->>D: Confirmación
```

### Datos

| Entrada | Tipo | Regla |
| --- | --- | --- |
| Pieza final | Malla cerrada | Salida de CU-05 |
| `grosor_minimo_mm` | Decimal | 0,8 a 5 |
| Nombre y carpeta | Texto | No puede ser el STL de origen |

| Salida | Descripción |
| --- | --- |
| Archivo exportado | STL binario |
| Reporte de validación | Resultado de cada regla, con zonas marcadas si falla |

## 10. CU-07 — Guardar configuración

| Campo | Detalle |
| --- | --- |
| Actor principal | Diseñador de ortesis |
| Actores secundarios | Ninguno |
| Objetivo | Conservar todos los parámetros de la ortesis para poder regenerarla después |
| Prioridad | Must |
| Disparador | El diseñador elige «Guardar» |
| Precondiciones | Hay una ortesis abierta (CU-01 o CU-08) |
| Garantía de éxito | Existe un archivo `.ortesis.json` válido con la configuración vigente |
| Garantía mínima | Si falla, el archivo anterior queda intacto |
| Requisitos | RF-29, RF-30, RNF-14 |
| Reglas de negocio | RN-09, RN-12 |
| Frecuencia | Varias veces por ortesis |

### Flujo básico

1. **Diseñador:** elige «Guardar».
2. **Sistema:** reúne los parámetros de todas las etapas; las etapas no ejecutadas aportan sus valores por defecto.
3. **Sistema:** valida el contenido contra el esquema JSON y las validaciones adicionales (sección 7.3 de la propuesta).
4. **Sistema:** si es la primera vez, pide nombre de archivo y carpeta; si no, usa el archivo de la ortesis.
5. **Sistema:** escribe el archivo con `version_esquema`, nombre, fecha, ruta y huella del STL de origen y todos los parámetros, primero en un temporal y luego reemplazando el anterior.
6. **Sistema:** confirma que la configuración quedó guardada. El caso termina.

### Flujos alternos

- **3a. Configuración inconsistente:** por ejemplo, una zona sin patrón. El sistema indica el campo y la etapa, no guarda y el caso termina.
- **4a. Ya existe un archivo con ese nombre que no es de esta ortesis:** el sistema pide confirmar si lo sobrescribe; si no, vuelve al paso 4.

### Excepciones

- **E1 (paso 5). Error de escritura:** el sistema informa la causa; el archivo anterior queda intacto gracias al temporal.
- **E2 (paso 4). Cancelación:** el diseñador cancela y no se escribe nada.

### Diagrama de secuencia

```mermaid
---
title: "CU-07: se escribe un temporal para no perder el archivo anterior"
---
sequenceDiagram
    participant D as Diseñador
    participant I as Interfaz web
    participant S as Servidor local
    participant A as Archivos
    D->>I: Guardar
    I->>S: Guardar ortesis
    S->>S: Reunir parámetros
    S->>S: Validar esquema
    break [configuración inconsistente] 3a
        S-->>I: Campo y etapa
        I-->>D: No se guarda
    end
    opt [primera vez que se guarda] 4
        S-->>I: Pide destino
        I-->>D: Pide nombre
        D->>I: Nombre y carpeta
        I->>S: Destino
    end
    opt [existe otro archivo con ese nombre] 4a
        S-->>I: ¿Sobrescribir?
        I-->>D: Pide confirmar
        D->>I: Sí o no
    end
    break [el diseñador cancela] E2
        D->>I: Cancelar
        I-->>D: Nada se escribe
    end
    S->>A: Escribir temporal
    break [error de escritura] E1
        A-->>S: Error
        S-->>I: Error, previo intacto
        I-->>D: Causa
    end
    S->>A: Reemplazar archivo
    A-->>S: Escrito
    S-->>I: Guardado
    I-->>D: Confirmación
```

### Datos

| Entrada | Descripción |
| --- | --- |
| Estado de la ortesis | Parámetros vigentes de cada etapa, líneas y zonas |

| Salida | Descripción |
| --- | --- |
| Archivo `.ortesis.json` | Configuración completa en UTF-8; no incluye mallas, solo la referencia al STL |

### Notas de interfaz

- Indicar cuando hay cambios sin guardar y pedir confirmación antes de cerrar la ortesis.

## 11. CU-08 — Abrir configuración y regenerar

| Campo | Detalle |
| --- | --- |
| Actor principal | Diseñador de ortesis |
| Actores secundarios | Ninguno |
| Objetivo | Retomar una ortesis guardada con su escaneo y todos sus parámetros |
| Prioridad | Must |
| Disparador | El diseñador elige «Abrir» |
| Precondiciones | Existe un archivo `.ortesis.json` en el equipo |
| Garantía de éxito | La ortesis queda abierta con su malla de origen y los parámetros cargados en cada etapa |
| Garantía mínima | Si falla, no se abre nada a medias y el archivo de configuración queda intacto |
| Requisitos | RF-30, RNF-04, RNF-14 |
| Reglas de negocio | RN-01, RN-02, RN-09, RN-12 |
| Frecuencia | Cada vez que se retoma una ortesis |

### Flujo básico

1. **Diseñador:** elige «Abrir» y selecciona el archivo `.ortesis.json`.
2. **Sistema:** valida el archivo contra el esquema y su `version_esquema`.
3. **Sistema:** busca el STL en `ruta_stl`.
4. **Sistema:** calcula la huella del STL y la compara con `hash_sha256`.
5. **Sistema:** carga la malla de origen y los parámetros de cada etapa.
6. **Sistema:** muestra la malla y ofrece dos caminos: generar la ortesis (CU-09) o seguir por etapas.
7. **Diseñador:** elige cómo seguir. El caso termina.

### Flujos alternos

- **2a. Versión anterior del esquema:** el sistema migra el contenido a la versión actual, avisa y continúa en el paso 3.
- **3a. STL no encontrado:** el sistema pide ubicarlo; el diseñador lo selecciona y se continúa en el paso 4.
- **4a. Huella distinta:** el escaneo cambió desde que se guardó. El sistema advierte; el diseñador confirma (la referencia se actualiza y queda como cambio sin guardar) o cancela.
- **7a. Generar:** se ejecuta CU-09, que extiende este caso.
- **7b. Seguir por etapas:** el diseñador continúa con CU-02 a CU-06.

### Excepciones

- **E1 (paso 2). Archivo inválido:** no cumple el esquema o su versión es más nueva que la del sistema. No se abre y se listan los errores.
- **E2 (pasos 3 y 4). STL inválido:** el STL ubicado no es binario o está corrupto. Se aplica la excepción E1 de CU-01.
- **E3. Cancelación:** el diseñador cancela y no se abre nada.

### Diagrama de secuencia

```mermaid
---
title: "CU-08: la configuración y el escaneo se verifican antes de abrir"
---
sequenceDiagram
    participant D as Diseñador
    participant I as Interfaz web
    participant S as Servidor local
    participant N as Núcleo geométrico
    participant A as Archivos
    D->>I: Abrir
    I->>S: Abrir (archivo)
    S->>A: Leer .ortesis.json
    A-->>S: Contenido
    S->>S: Validar esquema
    break [inválido o versión más nueva] E1
        S-->>I: Errores
        I-->>D: Lista de errores
    end
    opt [versión anterior del esquema] 2a
        S->>S: Migrar versión
        S-->>I: Aviso de migración
    end
    S->>A: Leer STL (ruta)
    opt [STL no encontrado] 3a
        A-->>S: No existe
        S-->>I: Ubicar STL
        I-->>D: Pide ubicarlo
        D->>I: Nueva ruta
        I->>S: Ruta
        S->>A: Leer STL
    end
    A-->>S: Bytes del STL
    break [el STL no es binario o está corrupto] E2
        S-->>I: Error de CU-01
        I-->>D: Causa
    end
    S->>S: Comparar SHA-256
    opt [la huella no coincide] 4a
        S-->>I: Escaneo cambió
        I-->>D: Advertencia
        D->>I: Confirma o cancela
    end
    S->>N: Cargar malla
    N-->>S: Malla
    S-->>I: Malla y parámetros
    I-->>D: Generar o por etapas
    break [el diseñador cancela] E3
        D->>I: Cancelar
        I-->>D: Nada se abre
    end
    alt [generar] 7a
        D->>I: Generar: CU-09
    else [por etapas] 7b
        D->>I: Sigue CU-02 a CU-06
    end
```

### Datos

| Entrada | Descripción |
| --- | --- |
| Archivo `.ortesis.json` | Configuración guardada en CU-07 |
| STL referenciado | Escaneo de origen, STL binario |

| Salida | Descripción |
| --- | --- |
| Ortesis abierta | Malla de origen y parámetros listos para CU-09 o para editar |

## 12. CU-09 — Ejecutar flujo automático

| Campo | Detalle |
| --- | --- |
| Actor principal | Diseñador de ortesis |
| Actores secundarios | Ninguno |
| Objetivo | Generar la pieza final con un solo comando a partir del escaneo y la configuración |
| Prioridad | Must |
| Disparador | El diseñador elige «Generar ortesis» |
| Precondiciones | Malla de origen cargada (CU-01 o CU-08) y configuración completa, con zonas y patrones definidos |
| Garantía de éxito | Existe la pieza final validada y un reporte por etapa |
| Garantía mínima | Si se detiene, los resultados de las etapas terminadas se conservan y no se corrompen (RNF-09) |
| Requisitos | RF-31, RF-32, RF-33, RF-34, RNF-04, RNF-05, RNF-08, RNF-09 |
| Reglas de negocio | RN-03, RN-05, RN-08, RN-10, RN-12 |
| Frecuencia | Cada vez que se regenera una ortesis o se prueba un cambio de parámetros |

### Flujo básico

1. **Diseñador:** elige «Generar ortesis».
2. **Sistema:** valida la configuración completa (RN-10).
3. **Sistema:** ejecuta en orden reparar, suavizar (fase previa), engrosar, suavizar (fase final), aplicar patrones y validar, con la misma lógica de CU-02 a CU-06 pero sin pedir confirmaciones.
4. **Sistema:** muestra el progreso de cada etapa con opción de cancelar y guarda el resultado de cada una al terminarla.
5. **Sistema:** muestra la pieza final y el reporte de cada etapa: fallos reparados, desviación, grosor, nervio más delgado, validación y tiempo.
6. **Diseñador:** revisa el resultado. El caso termina; puede exportar (CU-06) o guardar (CU-07).

### Flujos alternos

- **0a. Ejecución por lotes (RF-34, Could):** desde la línea de comandos se procesan varias configuraciones con el mismo flujo; piezas y reportes se escriben en una carpeta.
- **2a. Configuración incompleta:** el sistema indica los campos y etapas faltantes, y el caso termina.
- **3a. Advertencia no bloqueante:** por ejemplo, desviación por encima del límite o huecos mayores al umbral. En modo automático el sistema la registra en el reporte y continúa.
- **6a. Ajustar una etapa:** el diseñador cambia los parámetros de una etapa y la repite desde ahí, reutilizando los resultados anteriores (RF-32).

### Excepciones

- **E1 (paso 3). Falla una etapa:** el sistema se detiene, conserva las etapas anteriores e indica la etapa y la causa (RNF-08).
- **E2 (paso 3). Regla bloqueante:** la cara interna invade el escaneo (RN-03) o la validación final falla (RN-08). El sistema se detiene, no habilita la exportación e indica la etapa a revisar.
- **E3 (paso 4). Cancelación:** el sistema detiene la etapa en curso sin corromper las anteriores.

### Diagrama de secuencia

```mermaid
---
title: "CU-09: las seis etapas corren seguidas y cada resultado se conserva"
---
sequenceDiagram
    participant D as Diseñador
    participant I as Interfaz web
    participant S as Servidor local
    participant N as Núcleo geométrico
    D->>I: Generar ortesis
    I->>S: Ejecutar flujo
    S->>S: Validar config.
    break [configuración incompleta] 2a
        S-->>I: Campos faltantes
        I-->>D: Campos y etapas
    end
    loop [por cada etapa: reparar, suavizar previo, engrosar, suavizar final, patrones, validar]
        S->>N: Ejecutar etapa
        N-->>S: Resultado
        S->>S: Guardar resultado
        S-->>I: Progreso
        I-->>D: Etapa y porcentaje
    end
    opt [advertencia no bloqueante] 3a
        S->>S: Anotar en reporte
    end
    break [falla una etapa o regla bloqueante RN-03, RN-08] E1, E2
        S-->>I: Etapa y causa
        I-->>D: Previas intactas
    end
    break [el diseñador cancela] E3
        D->>I: Cancelar
        I->>S: Cancelar
        S->>N: Detener etapa
        S-->>I: Previas intactas
    end
    S-->>I: Pieza y reportes
    I-->>D: Pieza y reportes
    opt [ajustar una etapa] 6a
        D->>I: Cambia la etapa N
        I->>S: Repetir desde N
        S->>N: Etapas N en adelante
    end
```

La ejecución por lotes (0a) usa la misma secuencia del fragmento `loop`, iniciada desde la línea de comandos en lugar de la interfaz.

### Datos

| Entrada | Descripción |
| --- | --- |
| Malla de origen | Escaneo cargado |
| Configuración | Parámetros de todas las etapas, líneas y zonas |

| Salida | Descripción |
| --- | --- |
| Pieza final | Sólido validado, listo para CU-06 |
| Reporte por etapa | Resultado, advertencias y tiempo de cada etapa |

### Notas de interfaz

- El progreso muestra la etapa actual dentro de las seis y el porcentaje de la etapa.

## 13. Trazabilidad

Los nueve casos de uso cubren los 36 requisitos funcionales vigentes (RF-01 a RF-37; el RF-28 se eliminó) y las catorce reglas de negocio.

| Caso de uso | Requisitos funcionales | Requisitos no funcionales | Reglas de negocio |
| --- | --- | --- | --- |
| CU-01 Importar escaneo STL | RF-01, RF-02, RF-03 | RNF-06, RNF-09 | RN-01, RN-02, RN-11 |
| CU-02 Diagnosticar y reparar malla | RF-04 a RF-09, RF-35, RF-36 | RNF-01, RNF-02, RNF-08, RNF-09 | RN-01, RN-04, RN-10, RN-13, RN-14 |
| CU-03 Generar grosor y bordes | RF-10 a RF-13 | RNF-01, RNF-02, RNF-03 | RN-03, RN-10 |
| CU-04 Suavizar malla | RF-05, RF-14 a RF-19, RF-33, RF-37 | RNF-02 | RN-03, RN-05, RN-10 |
| CU-05 Aplicar patrones por zona | RF-20 a RF-24 | RNF-01, RNF-04 | RN-06, RN-07, RN-10, RN-12 |
| CU-06 Validar y exportar ortesis | RF-25, RF-26, RF-27 | RNF-01, RNF-02, RNF-03 | RN-01, RN-03, RN-08 |
| CU-07 Guardar configuración | RF-29, RF-30 | RNF-14 | RN-09, RN-12 |
| CU-08 Abrir configuración y regenerar | RF-30 | RNF-04, RNF-14 | RN-01, RN-02, RN-09, RN-12 |
| CU-09 Ejecutar flujo automático | RF-31 a RF-34 | RNF-04, RNF-05, RNF-08, RNF-09 | RN-03, RN-05, RN-08, RN-10, RN-12 |

Los requisitos transversales RNF-07 (interfaz en español con rangos), RNF-10 (procesamiento local), RNF-11 (plataforma), RNF-12 y RNF-13 (mantenibilidad) aplican a todos los casos de uso y se verifican en la SRS.
