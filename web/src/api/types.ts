// Tipos alineados con la especificacion de API (seccion 4 y OpenAPI 7).
// Los nombres de tipo estan en ingles; los campos conservan el espanol del JSON.
// Cuando el contrato deje de moverse se pueden generar desde /api/v1/openapi.json.

export const STAGE_ORDER = [
  "reparacion",
  "suavizado_previo",
  "engrosado",
  "suavizado_final",
  "patrones",
  "validacion",
] as const;
export type StageName = (typeof STAGE_ORDER)[number];

export type StageStatus =
  | "pendiente"
  | "ejecutando"
  | "completada"
  | "obsoleta"
  | "fallida"
  | "cancelada";
export type TaskState = "en_cola" | "ejecutando" | "completada" | "fallida" | "cancelada";
export type SaveStatus = "sin_guardar" | "guardada" | "modificada";
export type Point = [number, number, number];

export interface ApiError {
  codigo: string;
  mensaje: string;
  etapa?: string | null;
  causa?: string | null;
  accion?: string | null;
}

export interface StageWarning {
  codigo: string;
  mensaje: string;
}

export interface MeshSummary {
  vertices: number;
  caras: number;
  dimensiones_mm: Point;
  cerrada: boolean;
  huella: string;
}

export interface StageState {
  etapa: StageName;
  estado: StageStatus;
  duracion_s?: number | null;
  advertencias: StageWarning[];
  error?: ApiError | null;
}

export interface Task {
  id: string;
  estado: TaskState;
  etapas: StageName[];
  etapa_actual?: StageName | null;
  progreso: number;
  error?: ApiError | null;
}

export interface OrthosisState {
  origen: { ruta_stl: string; resumen: MeshSummary };
  ruta_configuracion?: string | null;
  guardado: SaveStatus;
  etapas: StageState[];
  tarea?: Task | null;
  exportable: boolean;
}

export interface Metrics {
  hausdorff_mm?: number | null;
  desviacion_media_mm?: number | null;
  cambio_volumen_pct?: number | null;
  grosor_min_mm?: number | null;
}

export interface StageReport {
  etapa: StageName;
  metricas: Metrics;
  antes?: Record<string, number> | null;
  despues?: Record<string, number> | null;
  comprobaciones?: { codigo: string; aprobada: boolean; detalle?: string | null }[] | null;
  recorte?: { area_recortada_mm2: number; recorte_max_mm: number } | null;
  zonas?: { indice: number; toca_contorno: boolean; desplazamiento_max_mm: number; area_mm2: number }[] | null;
  advertencias: StageWarning[];
}

export interface ProjectedLine {
  polilinea: Point[];
  longitud_mm: number;
  valida: boolean;
  motivo?: string | null;
}

export interface BandCurves {
  curva_inicio: Point[];
  curva_fin: Point[];
  cota_inicio: number;
  cota_fin: number;
}

export interface FileList {
  ruta: string;
  padre?: string | null;
  entradas: { nombre: string; tipo: "carpeta" | "stl" | "configuracion"; bytes?: number | null }[];
}

// Configuracion (esquema 7.3 de la propuesta), solo los campos que la interfaz edita.
export interface SmoothingPass {
  fase: "previa" | "final";
  orden: number;
  algoritmo: "laplacian" | "taubin" | "hc";
  iteraciones: number;
  lambda?: number;
  mu?: number;
  alpha?: number;
  beta?: number;
  pesos?: "uniforme" | "distancia" | "cotangente";
}

export type PatternKind = "voronoi" | "hexagonal" | "diamante" | "cuadrado" | "macizo";

/** hueco: celdas perforadas; relieve: capa fina bajo cada celda y nervios por encima del grosor. */
export type PatternFinish = "hueco" | "relieve";

export interface Zone {
  punto_interior: Point;
  tipo: PatternKind;
  tamano_celda_mm?: number;
  ancho_nervio_mm?: number;
  margen_borde_mm?: number;
  rotacion_grados?: number;
  semilla?: number;
  acabado?: PatternFinish;
  capa_mm?: number;
  relieve_mm?: number;
}

export interface DivisionLine {
  id: string;
  puntos: Point[];
  ancho_nervio_mm: number;
}

export interface PatternBand {
  id: string;
  inicio: Point;
  fin: Point;
  tipo: PatternKind;
  tamano_celda_mm?: number;
  ancho_nervio_mm?: number;
  margen_borde_mm?: number;
  rotacion_grados?: number;
  semilla?: number;
  acabado?: PatternFinish;
  capa_mm?: number;
  relieve_mm?: number;
}

export interface SmoothingPhaseOptions {
  tolerancia_cara_interna_mm?: number;
  suavizar_contorno?: boolean;
  remallado_mm?: number | null;
}

export interface OrthosisConfig {
  version_esquema: number;
  nombre: string;
  fecha_modificacion: string;
  origen: { ruta_stl: string; hash_sha256: string };
  reparacion: {
    fallos_activos: string[];
    tolerancia_fusion_mm: number;
    area_minima_mm2: number;
    max_perimetro_hueco: number;
    recorte_contorno?: {
      activo: boolean;
      escala_mm: number;
      recorte_min_mm: number;
      recortes_extra?: { punto: Point; profundidad_mm: number; ancho_mm: number }[];
    };
    zonas_relleno?: { centro: Point; radio_mm: number; margen_contorno_mm?: number }[];
  };
  engrosado: { grosor_mm: number; holgura_mm: number; direccion: "exterior"; radio_borde_mm: number };
  suavizado: SmoothingPass[];
  opciones_suavizado?: {
    previa?: SmoothingPhaseOptions;
    final?: Pick<SmoothingPhaseOptions, "tolerancia_cara_interna_mm">;
  };
  lineas_division: DivisionLine[];
  zonas: Zone[];
  tramos?: PatternBand[];
  exportacion: { formato: "stl"; grosor_minimo_mm: number };
}

// Eventos del WebSocket (API, 5.2).
export type EventType =
  | "progreso"
  | "etapa_completada"
  | "etapa_fallida"
  | "tarea_cancelada"
  | "advertencia"
  | "tarea_completada";

export interface ServerEvent {
  tipo: EventType;
  tarea_id: string;
  etapa: StageName | null;
  instante: string;
  datos: Record<string, unknown>;
}
