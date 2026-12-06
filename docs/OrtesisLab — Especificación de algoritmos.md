# OrtesisLab — Especificación de algoritmos

Nov 27, 2026 · @Mateo

## 1. Introducción y notación

Este documento fija cómo calcula el núcleo cada etapa, con pseudocódigo, fórmulas y parámetros, de modo que dos implementaciones den la misma pieza con el mismo STL y la misma configuración (RNF-04). Las firmas están en el [SDD](https://claude.ai/artifact/Sn6M5NT19SjLseeAaeNcpG) y los rangos de cada parámetro, en la tabla 7.2 de la propuesta.

### 1.1 Notación

| Símbolo | Significado |
| --- | --- |
| M = (V, F) | Malla: vértices vᵢ ∈ ℝ³ en mm y caras triangulares (i, j, k) |
| N(i) | Vecinos del vértice i (primer anillo); \|N(i)\| es su grado |
| n\_f, nᵢ | Normal unitaria de la cara f y del vértice i |
| ∂M | Borde: aristas con una sola cara, agrupadas en lazos cerrados |
| S | Superficie del escaneo ya reparada; es la referencia de la piel |
| S\_h | S desplazada hacia afuera la holgura h; es la cara interna de la pieza |
| I | Vértices de la cara interna del sólido |
| d(p, S) | Distancia del punto p a la superficie S |
| s(p, S) | Distancia con signo: positiva hacia afuera de la piel, negativa hacia adentro |
| t, h, r | `grosor_mm`, `holgura_mm`, `radio_borde_mm` |
| ε | Tolerancias de reparación (`tolerancia_fusion_mm`, `area_minima_mm2`) |

### 1.2 Convenciones de cálculo

- Coordenadas en `float64` e índices en `int32`.
- Toda aleatoriedad usa `numpy.random.Generator(PCG64(semilla))`; ningún algoritmo depende del orden de un diccionario o conjunto.
- Las iteraciones son de tipo Jacobi: cada iteración lee las posiciones de la anterior, nunca las que acaba de escribir.
- **Afuera** es el lado opuesto a la extremidad. Tras F-06, nᵢ de S apunta afuera.
- Al final de cada etapa se eliminan los vértices sin caras y se reindexa.
- *(propuesta)* marca un valor numérico que no está en la tabla 7.2 y se ajustará con escaneos reales.

## 2. Reparación

La reparación aplica doce correctores en un orden fijo y repite la pasada hasta que el diagnóstico deja de cambiar, con un máximo de 3 pasadas *(propuesta)*. Solo corre los fallos de `fallos_activos` (RF-08).

### 2.1 Bucle principal

```text
repair(M, params, ctx):
    before ← diagnose(M)
    previous ← before
    repetir hasta 3 veces:
        para f en ORDER ∩ params.fallos_activos:
            M ← FIXERS[f].fix(M, params.tolerances)
            ctx.check_cancelled()
        current ← diagnose(M)
        si current no tiene fallos corregibles o current = previous: salir
        previous ← current
    devolver M, Report(before, diagnose(M))
```

### 2.2 Orden y razón

| Paso | Fallo | Por qué va aquí |
| --- | --- | --- |
| 1 | F-09 Coordenadas o normales no finitas | Un NaN rompe cualquier cálculo posterior |
| 2 | F-01 Vértices duplicados | Unir vértices crea las aristas compartidas que necesitan los demás |
| 3 | F-03 Caras duplicadas | Aparecen después de unir vértices |
| 4 | F-02 Caras con área casi nula | También pueden aparecer al unir vértices |
| 5 | F-07 Aristas con más de dos caras | Debe resolverse antes de analizar abanicos |
| 6 | F-08 Vértice con varios abanicos | Requiere aristas ya válidas |
| 7 | F-10 Contorno que se toca en un vértice | Deja cada lazo de borde simple, necesario para F-12 |
| 8 | F-04 Vértices sueltos | Los pasos anteriores dejan vértices sin caras |
| 9 | F-05 Piezas separadas | Las componentes ya son correctas |
| 10 | F-12 Huecos | Necesita lazos simples y una sola pieza |
| 11 | F-11 Orientación inconsistente | Incluye las caras nuevas del relleno |
| 12 | F-06 Normales erróneas | Se calculan sobre la orientación final |

### 2.3 Detección y corrección

| Fallo | Detección | Corrección |
| --- | --- | --- |
| F-09 | Componentes NaN o ±∞ en vértices o normales | Eliminar los vértices afectados y sus caras; las normales se recalculan en F-06 |
| F-01 | Árbol KD; pares a distancia ≤ `tolerancia_fusion_mm` | Reemplazar cada grupo por su vértice de menor índice y reindexar caras |
| F-03 | Clave = tupla ordenada de los tres índices; claves repetidas | Conservar la primera aparición |
| F-02 | Área = ½ ‖(vⱼ − vᵢ) × (vₖ − vᵢ)‖ < `area_minima_mm2`, o índices repetidos | Eliminar la cara; el hueco que deje lo cierra F-12 si es pequeño |
| F-07 | Contar caras por arista no dirigida; más de 2 | Conservar las 2 caras de mayor área y eliminar el resto |
| F-08 | El abanico de caras de un vértice forma más de una componente al recorrerlo por aristas | Duplicar el vértice por cada componente |
| F-10 | Vértice con más de 2 aristas de borde | Duplicar el vértice por cada par de aristas de borde consecutivas |
| F-04 | Vértices sin caras | Eliminar y reindexar |
| F-05 | Componentes conexas por aristas compartidas (union-find) | Conservar la de mayor área |
| F-11 | Recorrido en anchura sobre caras: dos caras vecinas recorren su arista común en el mismo sentido | Invertir la cara vecina; se parte de la cara de mayor área |
| F-06 | Normales de cara distintas de las calculadas, o mayoría apuntando hacia la extremidad | Recalcular; si la mayoría de normales apunta hacia el eje principal de la malla (PCA), invertir todas las caras *(propuesta)* |

F-12 tiene su propia sección porque no elimina nada: agrega caras.

### 2.4 Relleno de huecos (F-12)

El relleno cierra solo los huecos pequeños y sigue la curvatura de alrededor, para que la pieza copie la anatomía que el escaneo no capturó.

1. **Encontrar lazos.** Encadenar las aristas de borde en lazos cerrados y medir el perímetro P de cada uno. Tras F-08 y F-10 cada vértice de borde tiene exactamente dos aristas de borde, así que los lazos son simples.
2. **Clasificar.** El lazo de mayor perímetro es el contorno exterior y nunca se rellena. Los demás se rellenan si P < `max_perimetro_hueco`; si no, se reportan como advertencia `HUECO_GRANDE`. Con `max_perimetro_hueco` = 0 no se rellena nada.
3. **Triangular.** Triangulación de peso mínimo por programación dinámica (Liepa, 2003). El peso de un triángulo es el par (ángulo diedro máximo con sus vecinos, área), comparado en orden lexicográfico. Para lazos de más de 200 vértices *(propuesta)* se usa recorte de orejas para evitar el costo cúbico.
4. **Refinar.** Subdividir los triángulos nuevos hasta que sus aristas midan como la media de las aristas del anillo que rodea el hueco.
5. **Suavizar (fairing).** Resolver la ecuación bi-laplaciana sobre los vértices nuevos, con los dos anillos de alrededor fijos. Así el parche continúa la curvatura vecina.
6. **Marcar.** Las caras nuevas se marcan como rellenadas para el reporte y el mapa de color.

$$
\min_{T}\ \sum_{t \in T} \big(\theta_{\max}(t),\ A(t)\big) \quad \text{(orden lexicográfico)}
$$

$$
\Delta^{2}\mathbf{x}_i = 0 \quad \forall\, i \in V_{\text{nuevos}}, \qquad \mathbf{x}_j \ \text{fijo} \quad \forall\, j \in V_{\text{borde}} \cup N(V_{\text{borde}})
$$

Δ es el laplaciano con pesos cotangente; el sistema es lineal, disperso y se resuelve una vez por hueco.

### 2.5 Recorte suave del contorno (RF-35)

*Línea de recorte (trim line) con suavizador de Whittaker y restricción unilateral.*

El borde de un escaneo de yeso tiene dos defectos: dentado fino (menos de 2 mm) y muescas de 5 a 15 mm de largo y hasta 5 mm de profundidad. Mover los vértices del borde no los quita, porque estira los triángulos vecinos y no puede agregar material donde el escaneo no tiene. Por eso el contorno se **recorta** por una curva nueva, suave y siempre dentro de la superficie (RN-13).

```text
smooth_contour(M, escala_mm, recorte_min_mm, recortes_extra):
    P0 ← lazo exterior de M, ordenado y remuestreado cada 0,5 mm
    b  ← dirección hacia adentro en cada punto (n × t, suavizada y orientada)
    h_min(s) ← recorte_min_mm (+ recortes_extra con forma gaussiana)
    Q  ← P0 + h_min · b                       (objetivo inicial)
    repetir hasta 30 veces:
        P ← whittaker(Q, escala_mm)            (sistema lineal, 3 coordenadas)
        h ← (P − P0) · b                       (cuánto entró cada punto)
        si min(h − h_min) ≥ −0,05 mm: salir
        Q ← Q + 1,5 · max(h_min − h, 0) · b     (empujar hacia adentro donde falta)
    P ← proyectar P sobre M sin perder recorte  (si no cabe, el punto queda fuera)
    devolver cut_along_curve(M, P, b)
```

**Dirección hacia adentro.** En cada punto, t es la tangente de la curva y n la normal de la superficie; b = n × t está en el plano tangente y es perpendicular al borde. Las dos se suavizan con una gaussiana de 2 mm para no heredar el dentado. El signo se elige para que b apunte hacia la malla: un punto 2 mm más adentro debe tener una distancia al borde mayor que 1 mm.

**Suavizador de Whittaker.** Para una curva cerrada de n puntos con paso a, la curva suave P es la que minimiza (Eilers, 2003):

$$
E(P) = \sum_{i} \lVert \mathbf{P}_i - \mathbf{Q}_i \rVert^2 + \lambda \sum_{i} \Big\lVert \frac{\mathbf{P}_{i-1} - 2\mathbf{P}_i + \mathbf{P}_{i+1}}{a^2} \Big\rVert^2, \qquad \lambda = \text{escala}^4
$$

El primer término la mantiene cerca del objetivo y el segundo penaliza la curvatura. Los índices son cíclicos porque la curva es cerrada. El mínimo es la solución de un sistema lineal disperso, que se factoriza una vez y se resuelve para x, y y z:

$$
\big(I + \lambda\, D_2^{\top} D_2\big)\,\mathbf{P} = \mathbf{Q}
$$

Como filtro, atenúa cada ondulación de frecuencia ω por el factor 1 / (1 + λω⁴). Las ondulaciones más cortas que unos `escala_mm` desaparecen y las más largas, como la forma de la mano, se conservan.

**Restricción unilateral.** h = (P − P0) · b mide cuánto entró cada punto. Donde el suavizado quiere salirse del escaneo (h < h_min, típicamente frente a una muesca), el objetivo se empuja hacia adentro y se resuelve otra vez. Es la misma idea que los mínimos cuadrados asimétricos (AsLS; Eilers y Boelens, 2005), que obligan a un suavizador a quedar de un solo lado de los datos; aquí, en vez de cambiar pesos, se mueve el objetivo. Al converger, la curva pasa *por debajo* de las muescas con una curva suave y nunca sale de la superficie. Las puntas más anchas que `escala_mm` se conservan; las más angostas se redondean.

**Corte por la curva.** Para cada vértice v, con q el punto más cercano de P:

$$
s(\mathbf{v}) = (\mathbf{v} - \mathbf{q}) \cdot \mathbf{b}_q \qquad (s > 0 \text{ dentro})
$$

1. Se marcan para quitar los vértices con s ≤ 0 que están conectados al borde original. Las «islas» con s ≤ 0 lejos del borde se conservan, para no abrir agujeros en medio de la pieza.
2. Los triángulos que cruzan s = 0 se parten por interpolación lineal sobre sus aristas (*marching triangles*): con un vértice dentro queda un triángulo; con dos, quedan dos. Se conserva la orientación.
3. El borde nuevo es exactamente la isolínea s = 0. El corte deja triángulos finos junto a ella; el remallado de la fase previa del suavizado (3.7) los regulariza.
4. Se conserva la pieza mayor. Donde la curva roza un borde dentado, el corte puede dejar astillas sueltas de unas pocas caras; se descartan si en total miden menos del 1 % del área. Si se separa algo mayor, el recorte no es válido (`RECORTE_INVALIDO`).

A más de 25 mm de la curva, el signo de s deja de ser fiable (el punto más cercano puede estar en otro tramo del contorno); esos vértices se toman como «dentro».

| Parámetro | Por defecto | Rango | Efecto |
| --- | --- | --- | --- |
| `recorte_contorno.activo` | sí | sí, no | Sin recorte se conserva el borde del escaneo |
| `recorte_contorno.escala_mm` | 8 *(propuesta)* | 2 a 20 | Las ondulaciones más cortas que esto se eliminan |
| `recorte_contorno.recorte_min_mm` | 1,0 *(propuesta)* | 0 a 10 | Distancia mínima entre el borde nuevo y el del escaneo |
| `recorte_contorno.recortes_extra` | ninguno | lista de {punto, profundidad_mm, ancho_mm} | Recorta más en un lugar elegido por el diseñador |

Con el escaneo de prueba (226 592 caras), los giros bruscos del contorno (más de 30° en 4 mm) bajaron de 293 a 39, se perdió el 4,5 % del área y el cálculo tardó 1 s.

**Alternativa descartada.** Cortar por una curva de nivel de un campo de difusión de calor desde el borde también elimina las muescas, pero recorta de más donde la pieza es angosta: dejó la punta del pulgar en pico.

### 2.6 Eliminar y rellenar zona (RF-36)

*Erase & fill resuelto como fairing biarmónico sobre los vértices de la zona.*

Los defectos locales del yeso (bultos, pliegues, hoyuelos) no se pueden quitar con suavizado global sin borrar también la anatomía. El diseñador marca la zona del defecto y el sistema reemplaza su superficie por la más lisa que empalma con la de alrededor. Es lo que herramientas como Meshmixer llaman *Erase & Fill*.

```text
remove_and_fill(M, zona):
    Z ← caras de M a distancia geodésica ≤ radio_mm del centro
    si Z toca el contorno:
        convertir la zona en un recorte extra y repetir smooth_contour   (RN-14)
    si no:
        fijar los bordes y la franja de margen_contorno_mm
        posiciones de Z ← fairing biarmónico            (abajo)
    devolver M
```

**Selección.** La zona es el conjunto de vértices a distancia geodésica menor que `radio_mm` desde el `centro` (Dijkstra sobre las aristas). Se mide sobre la superficie y no en línea recta, para no tomar partes de otra cara de la pieza. La zona debe cubrir el defecto completo con su base: como guía, un radio del doble del ancho visible del defecto. Una zona mal centrada deja el defecto visible; en el escaneo de prueba, el bulto de la palma siguió visible con 8 mm de radio y desapareció con 16 mm.

**Fairing biarmónico.** Las posiciones nuevas minimizan la energía de placa delgada, cuyo mínimo cumple la ecuación bi-laplaciana (Botsch y Kobbelt, 2004):

$$
E(\mathbf{x}) = \int_{Z} \lVert \Delta \mathbf{x} \rVert^{2}\, dA \quad\Longrightarrow\quad \Delta^{2}\mathbf{x} = 0 \ \text{en } Z
$$

En la malla, con L el laplaciano cotangente (Pinkall y Polthier, 1993) y M la matriz de masa, que asigna a cada vértice un tercio del área de sus caras (Meyer et al., 2003):

$$
K = L^{\top} M^{-1} L, \qquad K_{ZZ}\,\mathbf{x}_Z = -K_{ZF}\,\mathbf{x}_F
$$

Z son los vértices de la zona y F todos los demás, que quedan fijos. Es un sistema disperso, simétrico y definido positivo; se factoriza una vez y se resuelve para las tres coordenadas. Solo intervienen las caras de la zona y de su primer anillo, así que el costo depende del tamaño de la zona y no del de la malla.

**Por qué biarmónico y no armónico.** Δx = 0 da una membrana tensa: empalma en posición pero no en pendiente, y deja una arista visible en el límite de la zona. K abarca dos anillos de vecinos, así que Δ²x = 0 empalma en posición y en pendiente, y el parche continúa la curvatura de alrededor. La forma vieja dentro de la zona no interviene en el resultado.

**Por qué no se borra ni se triangula.** Borrar la zona, triangular el hueco (2.4) y refinar el parche hasta la densidad del escaneo da los mismos vértices libres que ya tiene la zona, con su misma conectividad. Como la forma vieja no interviene en el resultado (párrafo anterior), resolver el fairing sobre los vértices existentes da el mismo parche, sin facetas y sin el costo cúbico de la triangulación. En el escaneo de prueba, la versión que borraba y triangulaba ponía 16 vértices donde había 291 (aristas de hasta 6,6 mm contra 0,86 mm del escaneo) y tardaba de 12 a 42 s por zona.

**Cerca del contorno.** Si la zona incluyera vértices del contorno fijos, la placa se tensaría entre ellos y aplanaría las puntas redondeadas (le pasó a la punta del pulgar en las pruebas). Por eso una zona que toca el contorno no se rellena: se recorta. Si la zona no toca el contorno pero está cerca, los vértices a menos de `margen_contorno_mm` (4 mm por defecto, *propuesta*) quedan fijos. En zonas que no son puntas, como un pliegue junto al borde, el diseñador puede bajar el margen a 0.

**Desplazamiento.** En el escaneo de prueba el relleno movió la superficie entre 1,7 y 3,2 mm, y cada zona tardó unos 0,2 s. Como esto corrige el escaneo, el resultado pasa a ser la referencia S de la piel para el suavizado y para la comprobación `invasion` (RN-14); la tolerancia de cara interna del suavizado no lo deshace.

| Parámetro | Por defecto | Rango |
| --- | --- | --- |
| `zonas_relleno[].centro` | — | punto [x, y, z] a menos de 1 mm de la malla |
| `zonas_relleno[].radio_mm` | 10 *(propuesta)* | 2 a 40 |
| `zonas_relleno[].margen_contorno_mm` | 4 *(propuesta)* | 0 a 10 |

### 2.7 Orden dentro de la etapa

1. Correctores F-01 a F-12 (2.1 a 2.4).
2. Recorte suave del contorno (2.5).
3. Eliminar y rellenar cada zona, en el orden de `zonas_relleno` (2.6).

El resultado es el escaneo corregido S. La fase previa del suavizado puede empezar con un remallado isotrópico (3.7), que regulariza los triángulos finos del corte y de los parches. Las zonas y el recorte se guardan en el `.ortesis.json` con coordenadas del STL de origen, así que regenerar la ortesis (CU-08) da la misma pieza.

## 3. Suavizado

Cada fase ejecuta su lista de pasadas en el orden de `orden`; después de cada pasada, los vértices de la cara interna que se movieron hacia la piel se devuelven a su superficie de referencia (RNF-02).

### 3.1 Bucle de una fase

```text
smooth(M, phase, passes, opciones, ctx):
    source ← M
    si phase = previa y opciones.remallado_mm: M ← isotropic_remesh(M, opciones.remallado_mm)
    reference ← S     si phase = previa   (toda la superficie será la cara interna)
                S_h   si phase = final    (solo los vértices de I)
    fixed ← vértices de ∂M  si phase = previa y no opciones.suavizar_contorno, si no ∅
    para p en passes ordenadas por p.orden:
        repetir p.iteraciones veces:
            M ← SMOOTHER_REGISTRY[p.algoritmo].step(M, p, fixed)
            M ← protect_inner_face(M, reference, phase, opciones.tolerancia_cara_interna_mm)
            ctx.check_cancelled()
    devolver M, compute_metrics(M, source)
```

En la fase previa los vértices del borde quedan fijos, para que el contorno de la ortesis no se encoja, salvo que `suavizar_contorno` esté activo (3.7).

### 3.2 Laplaciano (RF-14)

$$
\mathbf{v}_i' = \mathbf{v}_i + \lambda\,\Delta\mathbf{v}_i, \qquad \Delta\mathbf{v}_i = \frac{\sum_{j \in N(i)} w_{ij}\,(\mathbf{v}_j - \mathbf{v}_i)}{\sum_{j \in N(i)} w_{ij}}
$$

| `pesos` | wᵢⱼ | Nota |
| --- | --- | --- |
| uniforme | 1 | El más rápido; tiende a igualar el tamaño de los triángulos |
| distancia | 1 / ‖vⱼ − vᵢ‖ | Se usa max(‖·‖, 10⁻⁶) para no dividir entre cero |
| cotangente | ½ (cot αᵢⱼ + cot βᵢⱼ) | Respeta mejor la forma; los pesos negativos se llevan a 0 *(propuesta)* |

αᵢⱼ y βᵢⱼ son los ángulos opuestos a la arista (i, j) en sus dos caras; en el borde solo hay uno.

### 3.3 Taubin (RF-15)

Cada iteración son dos pasos laplacianos: uno que encoge (λ > 0) y otro que infla (μ < 0, con |μ| > λ). Así se suaviza sin perder volumen.

$$
\mathbf{v}^{(1/2)} = \mathbf{v} + \lambda\,\Delta\mathbf{v}, \qquad \mathbf{v}' = \mathbf{v}^{(1/2)} + \mu\,\Delta\mathbf{v}^{(1/2)}
$$

Con los valores por defecto (λ = 0,5 y μ = −0,53) la frecuencia de paso es k = 1/λ + 1/μ ≈ 0,11.

### 3.4 HC Laplaciano (RF-16)

Cada iteración hace un paso laplaciano uniforme y luego empuja cada vértice de vuelta hacia su posición original (Vollmer et al., 1999). oᵢ es la posición al empezar la pasada y qᵢ la actual.

$$
\mathbf{p}_i = \frac{1}{|N(i)|}\sum_{j \in N(i)} \mathbf{q}_j, \qquad \mathbf{b}_i = \mathbf{p}_i - \big(\alpha\,\mathbf{o}_i + (1-\alpha)\,\mathbf{q}_i\big)
$$

$$
\mathbf{q}_i' = \mathbf{p}_i - \Big(\beta\,\mathbf{b}_i + \frac{1-\beta}{|N(i)|}\sum_{j \in N(i)} \mathbf{b}_j\Big)
$$

Por defecto α = 0,1 y β = 0,5.

### 3.5 Protección de la cara interna

El suavizado tiende a encoger las zonas convexas, y en una ortesis eso empuja la cara interna contra la piel. Después de cada iteración:

1. Para cada vértice protegido, buscar el punto más cercano cᵢ sobre la referencia (un BVH construido una vez por fase).
2. Calcular la distancia con signo sᵢ = (vᵢ − cᵢ) · n(cᵢ).
3. Si sᵢ < −τ, mover el vértice hasta sᵢ = −τ a lo largo de n(cᵢ). Si no, dejarlo donde está. τ es `tolerancia_cara_interna_mm` (0 por defecto, es decir, ningún vértice entra).

En la fase previa se protegen todos los vértices contra S. En la fase final solo los de I, contra S\_h; la cara exterior y la pared lateral se suavizan libres.

**Por qué hace falta τ.** Con τ = 0, el suavizado puede subir los valles del ruido pero no bajar las crestas: cada cresta que baja vuelve a su lugar en la iteración siguiente, y la superficie queda pegada a la envolvente exterior del ruido. Con τ igual a la amplitud del ruido (0,3 a 1,5 mm), las crestas se pueden bajar. Para que la cara interna final siga sin invadir la piel, `holgura_mm` debe ser al menos τ.

### 3.6 Métricas (RF-18)

$$
d_{\max} = \max_i\ d(\mathbf{v}_i', M_{\text{entrada}}), \qquad d_{\text{media}} = \frac{1}{|V|}\sum_i d(\mathbf{v}_i', M_{\text{entrada}})
$$

En la fase final se reporta además el cambio de volumen (sección 6.3); en la previa, el cambio de área, porque la superficie abierta no tiene volumen. Si d\_media > 0,5 mm o d\_max > 1,5 mm sobre la cara interna, la etapa emite la advertencia `DESVIACION_ALTA` (límites de RNF-02).

### 3.7 Opciones de la fase (RF-37)

| Opción | Fase | Por defecto | Rango | Efecto |
| --- | --- | --- | --- | --- |
| `tolerancia_cara_interna_mm` | previa y final | 0 | 0 a 1,5 | τ de la protección de la cara interna (3.5) |
| `suavizar_contorno` | previa | no | sí, no | Los vértices del borde dejan de estar fijos: cada uno se promedia solo con sus dos vecinos del borde, como una curva |
| `remallado_mm` | previa | vacío | 0,3 a 5,0 | Antes de las pasadas, rehace la malla con aristas cercanas a ese valor (remallado isotrópico) |

El remallado hace que el efecto de las iteraciones no dependa de la densidad del escáner: con triángulos de 0,3 mm, 200 iteraciones solo alcanzan unos pocos milímetros. También regulariza los triángulos finos que dejan el recorte del contorno (2.5) y los parches (2.6).

`suavizar_contorno` solo quita el dentado fino: promediar dos vecinos no alcanza las muescas de varios milímetros. Para eso está el recorte suave del contorno (2.5).

## 4. Engrosado

El engrosado crece solo hacia afuera: desplaza la superficie la holgura, crea la cara exterior a `grosor_mm`, une ambas con una pared y corrige lo que se cruce. Ningún paso mueve un punto hacia la piel (RF-10).

### 4.1 Pasos

```text
thicken(S, t, h, r, ctx):
    n   ← angle_weighted_normals(S)
    S_h ← S + h·n                      (cara interna; h = 0 deja S igual)
    E   ← S_h + t·n                    (cara exterior)
    P   ← side_wall(∂S_h, ∂E, r)       (pared o perfil redondeado)
    M   ← flip(S_h) ∪ E ∪ P            (sólido cerrado, normales hacia afuera)
    si has_self_intersections(M): M ← fix_self_intersections(M, S_h, t)
    devolver M, I = vértices de S_h, measured_thickness(M)
```

Los nombres de función del pseudocódigo son los del código (en inglés); los de parámetros como `p.orden` o `params.fallos_activos` son las claves del `.ortesis.json`.

### 4.2 Normales por ángulo

Cada cara aporta a la normal del vértice según el ángulo que forma en ese vértice (Thürmer y Wüthrich, 1998). Esto evita que una zona con triángulos pequeños incline la normal.

$$
\mathbf{n}_i = \frac{\sum_{f \ni i} \theta_{f,i}\,\mathbf{n}_f}{\big\lVert \sum_{f \ni i} \theta_{f,i}\,\mathbf{n}_f \big\rVert}
$$

### 4.3 Holgura y cara exterior

La holgura mueve cada vértice h mm a lo largo de su normal hacia afuera, y la cara exterior lo mueve t mm más. Como h ≥ 0 y t > 0, la cara interna queda siempre sobre la piel o por fuera de ella. La cara interna se invierte para que sus normales apunten hacia la extremidad, que es el exterior del sólido.

### 4.4 Pared lateral

Por cada lazo de borde (el contorno y cualquier hueco grande que no se rellenó), el vértice bₖ de S\_h se une con su copia en E. Cada par de vértices consecutivos forma un cuadrilátero que se divide en dos triángulos, orientados igual que el resto del sólido. El resultado es cerrado y *manifold* (RF-11).

### 4.5 Redondeo del borde (RF-13)

Con r > 0, la pared recta se reemplaza por un perfil: dos cuartos de circunferencia de radio r, uno en la esquina interna y otro en la externa, unidos por un tramo recto de t − 2r. Con r = t/2 el perfil es un semicírculo.

- El perfil se construye en el plano que forman nᵢ y bᵢ, la dirección perpendicular al contorno dentro de la superficie y hacia afuera de ella.
- El arco interno arranca en la cara interna a r mm del contorno, medidos sobre la superficie; los vértices de S\_h dentro de esa franja se reemplazan por el arco.
- Todos los puntos del arco interno tienen componente ≥ 0 a lo largo de nᵢ, así que el borde se separa de la piel y nunca entra en ella.
- Cada cuarto de circunferencia usa 6 segmentos *(propuesta)*.

### 4.6 Autointersecciones (RF-12)

En zonas cóncavas con curvatura mayor que 1/t, las normales convergen y la cara exterior se pliega sobre sí misma.

1. **Detectar.** Árbol de volúmenes envolventes (BVH) sobre las caras y prueba triángulo-triángulo de Möller (1997) entre pares que no comparten vértices.
2. **Corregir localmente.** En la región afectada más dos anillos, alternar un paso laplaciano sobre los vértices de E y una proyección que los deja a distancia ≥ t de S\_h. Repetir hasta que no haya cruces, con un máximo de 20 iteraciones *(propuesta)*.
3. **Alternativa por volumen.** Si siguen los cruces, reconstruir E como la isosuperficie d(x, S\_h) = t del lado exterior, con un campo de distancia en voxéles de lado t/4 *(propuesta)* en una banda alrededor de S\_h y marching cubes (Lorensen y Cline, 1987). Luego se rehace la pared.

Ninguno de los dos caminos toca S\_h, por lo que la cara interna conserva su forma.

### 4.7 Grosor real

Desde cada vértice de I se lanzan 5 rayos dentro de un cono de 15° alrededor de la normal hacia el material *(propuesta)* y se toma la mediana de la distancia al primer impacto. El reporte da el mínimo, la media y los percentiles 5 y 95; si la media se aleja más de ±10 % de t, la etapa emite `GROSOR_FUERA_DE_TOLERANCIA` (RNF-03).

## 5. Líneas, zonas y patrones

Las líneas dividen la superficie en zonas sin cortarla; cada zona recibe celdas 2D de su patrón, que se llevan a 3D y se restan del sólido. El nervio sobre cada línea y el margen junto al borde salen de reducir las regiones en 2D, no de un paso aparte.

Todo el cálculo de zonas ocurre sobre S\_h, la cara interna. La cara exterior es S\_h + t·n con los mismos índices de vértice, así que un punto marcado en la cara exterior se traslada a S\_h por correspondencia de vértices.

### 5.1 Proyectar líneas

1. Llevar cada punto que marcó el diseñador al punto más cercano de S\_h.
2. Unir puntos consecutivos con el camino más corto sobre la malla: Dijkstra sobre el grafo de aristas y después acortamiento iterativo del camino a través de las caras *(propuesta)*.
3. Validar: la línea debe cerrarse sobre sí misma o tener sus dos extremos a menos de 0,5 mm *(propuesta)* del borde, donde se ajustan al borde. Si no, `valida` es falso.
4. Insertar el camino en la malla, partiendo las caras que cruza, para que la línea quede formada por aristas.

### 5.2 Formar zonas

Un recorrido por inundación sobre las caras de S\_h, que no cruza aristas de línea, separa la superficie en regiones. Cada `punto_interior` de la configuración elige la región que contiene la cara más cercana. Si dos puntos caen en la misma región o una región queda sin zona, la etapa se detiene con `REGLA_BLOQUEANTE`.

### 5.3 Aplanar cada zona

1. Si la zona no es un disco (por ejemplo, un anillo alrededor del antebrazo), cortarla por el camino más corto entre sus dos lazos de borde. Ese corte recibe un nervio igual que una línea.
2. Parametrizar con mapas conformes por mínimos cuadrados (LSCM; Lévy et al., 2002), fijando los dos vértices más alejados.
3. Escalar el plano por s = √(A\_3D / A\_UV) para que las medidas en 2D sean milímetros reales.
4. Si la distorsión de área local supera 1,5 en algún triángulo *(propuesta)*, emitir `DISTORSION_ALTA`: las celdas de esa parte se verán de otro tamaño.

### 5.4 Región perforable

La región de cada zona en 2D se reduce antes de colocar celdas:

- `margen_borde_mm` hacia adentro, a lo largo del contorno de la ortesis (RF-22).
- La mitad del `ancho_nervio_mm` de la línea, a lo largo de cada línea. Las dos zonas vecinas hacen lo mismo, así que sobre la línea queda un nervio continuo del ancho completo (RF-24).

### 5.5 Celdas por tipo

Todos los tipos usan `tamano_celda_mm` (c), `ancho_nervio_mm` de la zona (w) y `rotacion_grados` (θ, alrededor del centroide de la zona). Cada celda se reduce w/2 hacia adentro, de modo que entre dos celdas vecinas queda un nervio de ancho w.

| Tipo | Teselado antes de reducir |
| --- | --- |
| Cuadrado | Rejilla de cuadrados de lado c |
| Diamante | Rejilla de cuadrados de lado c girada 45° |
| Hexagonal | Hexágonos regulares con distancia c entre lados opuestos |
| Voronoi | Semillas por muestreo de disco de Poisson con radio c (Bridson, 2007) y 3 iteraciones de Lloyd *(propuesta)*; celdas de Voronoi de esas semillas |
| Macizo | Ninguna celda |

Después, cada celda se intersecta con la región perforable. Se descartan las que quedan con menos del 15 % del área de una celda completa *(propuesta)*, porque serían agujeros demasiado pequeños para imprimir bien. Voronoi usa el generador con la `semilla` de la zona, así que repite siempre las mismas celdas.

### 5.6 Perforar

1. Muestrear el contorno de cada celda cada c/8 *(propuesta)* y llevar cada punto de 2D a S\_h con las coordenadas baricéntricas de la parametrización.
2. Construir un prisma cortador: cada punto p genera p − δ·n y p + (t + δ)·n, con δ = 0,5 mm *(propuesta)*, para que el corte atraviese de lado a lado. Las tapas se triangulan por recorte de orejas.
3. Si un prisma no es *manifold* (curvatura alta frente al tamaño de la celda), subdividir la celda y repetir.
4. Unir todos los cortadores y hacer una sola diferencia con manifold3d: pieza = sólido − ⋃ cortadores (ADR-05).

La vista previa (RF-23) hace los pasos hasta 5.5 y devuelve las celdas llevadas a la cara exterior como una malla de color, sin la diferencia booleana.

### 5.7 Nervio mínimo

En 2D se mide la distancia mínima entre celdas vecinas y entre celdas y el borde de la región. Si alguna es menor que w − 0,1 mm *(propuesta)*, la etapa emite `NERVIO_DELGADO` con su ubicación.

## 6. Validación y métricas

La validación ejecuta siempre sus cinco comprobaciones, aunque una falle, para que el reporte muestre todo lo que hay que corregir. La pieza se aprueba solo si pasan las cinco (RF-25, RF-26).

### 6.1 Comprobaciones

| Código | Algoritmo | Aprueba si |
| --- | --- | --- |
| `cerrada` | Contar caras por arista no dirigida | Toda arista tiene exactamente 2 caras |
| `manifold` | El abanico de cada vértice forma un solo ciclo; cada arista dirigida aparece una sola vez | Ningún vértice ni arista viola la regla |
| `invasion` | Distancia con signo s(vᵢ, S) de cada vértice a la superficie del escaneo reparado, con BVH | min s ≥ −0,05 mm *(propuesta, tolerancia numérica)* |
| `grosor_minimo` | Mediana de 5 rayos en cono desde cada vértice de I y cada centroide de cara de I (como en 4.7) | Grosor ≥ `grosor_minimo_mm` − 0,05 mm |
| `autointersecciones` | BVH y prueba de Möller entre caras que no comparten vértices | Cero cruces |

Se ejecutan en ese orden, de la más barata a la más cara. Cada una que falla devuelve las ubicaciones de los primeros 100 problemas *(propuesta)*, para marcarlos en el visor.

`invasion` compara contra S y no contra S\_h: con holgura, la cara interna queda h mm por fuera, y lo que importa es no entrar en la piel.

### 6.2 Desviación

Se usa la distancia de Hausdorff de un lado, de los vértices de la salida a la superficie de entrada, calculada con un BVH (fórmulas de 3.6). El mapa de color (RF-05) usa la distancia con signo por vértice entre dos estados.

### 6.3 Volumen

Para una malla cerrada y bien orientada, por el teorema de la divergencia:

$$
V = \frac{1}{6}\sum_{(i,j,k) \in F} \mathbf{v}_i \cdot (\mathbf{v}_j \times \mathbf{v}_k)
$$

El cambio de volumen se reporta como porcentaje del volumen de entrada.

### 6.4 Resumen de advertencias

| Advertencia | Etapa | Origen |
| --- | --- | --- |
| `HUECO_GRANDE` | Reparación | 2.4 |
| `DESVIACION_ALTA` | Suavizado | 3.6 |
| `GROSOR_FUERA_DE_TOLERANCIA` | Engrosado | 4.7 |
| `DISTORSION_ALTA` | Patrones | 5.3 |
| `NERVIO_DELGADO` | Patrones | 5.7 |

Las advertencias no detienen el flujo; aparecen en el reporte de su etapa y como evento `advertencia`.

## 7. Complejidad y referencias

Los pasos más caros son la diferencia booleana de los patrones y la detección de autointersecciones; son los primeros a medir contra RNF-05 en la fase 1.

### 7.1 Complejidad

n = vértices, m = caras, k = iteraciones, h = vértices de un hueco, c = celdas de patrón, m\_c = caras de los cortadores.

| Paso | Complejidad | Nota |
| --- | --- | --- |
| Leer y escribir STL | O(m) | Lectura directa con numpy |
| Fusión de vértices (F-01) | O(n log n) | Árbol KD |
| Componentes y orientación (F-05, F-11) | O(m) | Union-find y recorrido en anchura |
| Triangular un hueco (F-12) | O(h³) | Recorte de orejas, O(h²), si h > 200 |
| Fairing de un hueco | Sistema disperso | Proporcional al tamaño del parche |
| Línea de recorte (2.5) | O(p) por iteración, p = puntos de la curva | Sistema en banda; hasta 30 iteraciones |
| Corte por la curva | O(n log p) | Punto más cercano de la curva con árbol KD |
| Selección de una zona | O(m log m) | Dijkstra limitado al radio |
| Fairing de una zona | Sistema disperso | Solo la zona y su primer anillo; unos 0,2 s por zona en el escaneo de prueba |
| Una pasada de suavizado | O(k·m) | Lineal por iteración |
| Protección de la cara interna | O(k·n log m) | Consulta al BVH por vértice |
| Normales y desplazamiento | O(m) |  |
| Autointersecciones | O(m log m) en promedio | BVH; peor caso cuadrático |
| Alternativa por voxéles | Proporcional a los voxéles de la banda | Depende del tamaño de la pieza y de t/4 |
| Camino de una línea | O(m log m) | Dijkstra |
| Zonas | O(m) | Inundación |
| LSCM por zona | Sistema disperso de mínimos cuadrados |  |
| Celdas | O(c log c) | Disco de Poisson y Lloyd |
| Diferencia booleana | O((m + m\_c) log(m + m\_c)) | manifold3d |

### 7.2 Referencias

Citadas de memoria; conviene verificar año y publicación antes de entregar.

- Bridson, R. (2007). Fast Poisson disk sampling in arbitrary dimensions. SIGGRAPH Sketches.
- Botsch, M. y Kobbelt, L. (2004). An intuitive framework for real-time freeform modeling. ACM Transactions on Graphics, 23(3).
- Desbrun, M., Meyer, M., Schröder, P. y Barr, A. (1999). Implicit fairing of irregular meshes using diffusion and curvature flow. SIGGRAPH ’99. Pesos cotangente.
- Eilers, P. (2003). A perfect smoother. Analytical Chemistry, 75(14).
- Eilers, P. y Boelens, H. (2005). Baseline correction with asymmetric least squares smoothing. Informe, Leiden University Medical Centre.
- Lévy, B., Petitjean, S., Ray, N. y Maillot, J. (2002). Least squares conformal maps for automatic texture atlas generation. SIGGRAPH 2002.
- Liepa, P. (2003). Filling holes in meshes. Eurographics Symposium on Geometry Processing.
- Lloyd, S. (1982). Least squares quantization in PCM. IEEE Transactions on Information Theory, 28(2).
- Lorensen, W. y Cline, H. (1987). Marching cubes: a high resolution 3D surface construction algorithm. SIGGRAPH ’87.
- Meyer, M., Desbrun, M., Schröder, P. y Barr, A. (2003). Discrete differential-geometry operators for triangulated 2-manifolds. Visualization and Mathematics III.
- Möller, T. (1997). A fast triangle-triangle intersection test. Journal of Graphics Tools, 2(2).
- Pinkall, U. y Polthier, K. (1993). Computing discrete minimal surfaces and their conjugates. Experimental Mathematics, 2(1).
- Taubin, G. (1995). A signal processing approach to fair surface design. SIGGRAPH ’95.
- Thürmer, G. y Wüthrich, C. (1998). Computing vertex normals from polygonal facets. Journal of Graphics Tools, 3(1).
- Vollmer, J., Mencl, R. y Müller, H. (1999). Improved Laplacian smoothing of noisy surface meshes. Computer Graphics Forum, 18(3).
