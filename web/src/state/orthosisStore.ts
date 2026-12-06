import { useSyncExternalStore } from "react";
import { ApiException, apiClient } from "../api/apiClient";
import {
  STAGE_ORDER,
  type ApiError,
  type BandCurves,
  type FileList,
  type MeshSummary,
  type OrthosisConfig,
  type OrthosisState,
  type PatternBand,
  type Point,
  type ProjectedLine,
  type SaveStatus,
  type ServerEvent,
  type StageName,
  type StageReport,
  type StageState,
} from "../api/types";

/** Unica fuente de verdad del navegador (SDD, 8.2). Solo cambia por acciones. */
export interface OrthosisStoreState {
  origin: { path: string; summary: MeshSummary } | null;
  config: OrthosisConfig | null;
  configPath: string | null;
  stages: Record<StageName, StageState>;
  task: { id: string; stage: StageName; progress: number; message: string | null } | null;
  saveStatus: SaveStatus;
  exportable: boolean;
  view: {
    stage: StageName | "origen" | "vista_previa_patrones";
    compareWith: StageName | "origen" | null;
    mode: "overlay" | "sideBySide";
    deviationMap: boolean;
  };
  activeStage: StageName;
  reports: Partial<Record<StageName, StageReport>>;
  /** Sube cada vez que cambia alguna malla del servidor; el visor la vuelve a pedir. */
  meshRevision: number;
  line: { tracing: boolean; draft: Point[]; projected: ProjectedLine | null };
  band: {
    picking: { target: "new" | string; step: "inicio" | "fin" } | null;
    draftStart: Point | null;
    curves: Record<string, BandCurves>;
  };
  previewTaskId: string | null;
  error: ApiError | null;
  notice: string | null;
}

function emptyStages(): Record<StageName, StageState> {
  return Object.fromEntries(
    STAGE_ORDER.map((etapa) => [etapa, { etapa, estado: "pendiente", advertencias: [] } as StageState]),
  ) as Record<StageName, StageState>;
}

const initialState = (): OrthosisStoreState => ({
  origin: null,
  config: null,
  configPath: null,
  stages: emptyStages(),
  task: null,
  saveStatus: "sin_guardar",
  exportable: false,
  view: { stage: "origen", compareWith: null, mode: "overlay", deviationMap: false },
  activeStage: "reparacion",
  reports: {},
  meshRevision: 0,
  line: { tracing: false, draft: [], projected: null },
  band: { picking: null, draftStart: null, curves: {} },
  previewTaskId: null,
  error: null,
  notice: null,
});

let state: OrthosisStoreState = initialState();
const listeners = new Set<() => void>();

function set(patch: Partial<OrthosisStoreState> | ((s: OrthosisStoreState) => Partial<OrthosisStoreState>)) {
  state = { ...state, ...(typeof patch === "function" ? patch(state) : patch) };
  listeners.forEach((listener) => listener());
}

export const store = {
  getState: () => state,
  subscribe: (listener: () => void) => {
    listeners.add(listener);
    return () => void listeners.delete(listener);
  },
};

export function useStore<T>(selector: (s: OrthosisStoreState) => T): T {
  return useSyncExternalStore(store.subscribe, () => selector(state));
}

function toApiError(error: unknown): ApiError {
  if (error instanceof ApiException) return error.error;
  return { codigo: "ERROR_ALGORITMO", mensaje: error instanceof Error ? error.message : "Error desconocido." };
}

async function guarded<T>(work: () => Promise<T>): Promise<T | undefined> {
  try {
    return await work();
  } catch (error) {
    set({ error: toApiError(error) });
    return undefined;
  }
}

/** Aplica el estado del servidor al almacen. */
function applyServerState(server: OrthosisState, config?: OrthosisConfig) {
  const stages = emptyStages();
  for (const s of server.etapas) stages[s.etapa] = s;
  const task = server.tarea && !["completada", "fallida", "cancelada"].includes(server.tarea.estado)
    ? {
        id: server.tarea.id,
        stage: (server.tarea.etapa_actual ?? server.tarea.etapas[0] ?? "reparacion") as StageName,
        progress: state.task?.id === server.tarea.id ? state.task.progress : 0,
        message: state.task?.id === server.tarea.id ? state.task.message : null,
      }
    : null;
  set((s) => ({
    origin: { path: server.origen.ruta_stl, summary: server.origen.resumen },
    configPath: server.ruta_configuracion ?? null,
    saveStatus: server.guardado,
    exportable: server.exportable,
    stages,
    task,
    ...(config ? { config } : {}),
    // Un reporte deja de valer cuando su etapa deja de estar completada.
    reports: Object.fromEntries(
      Object.entries(s.reports).filter(([stage]) => ["completada", "obsoleta"].includes(stages[stage as StageName].estado)),
    ),
  }));
}

async function refresh(withConfig = false) {
  const server = await apiClient.getState();
  applyServerState(server, withConfig ? await apiClient.getConfig() : undefined);
}

export const actions = {
  clearError: () => set({ error: null }),
  clearNotice: () => set({ notice: null }),

  async listFiles(path?: string): Promise<FileList | undefined> {
    return guarded(() => apiClient.listFiles(path));
  },

  async importStl(path: string) {
    await guarded(async () => {
      const server = await apiClient.importStl(path);
      set({ reports: {}, meshRevision: state.meshRevision + 1, view: { ...state.view, stage: "origen" }, activeStage: "reparacion" });
      applyServerState(server, await apiClient.getConfig());
    });
  },

  async openConfig(path: string, acceptMismatch = false) {
    try {
      const server = await apiClient.openConfig(path, acceptMismatch);
      set({ reports: {}, meshRevision: state.meshRevision + 1, view: { ...state.view, stage: "origen" } });
      applyServerState(server, await apiClient.getConfig());
      return true;
    } catch (error) {
      const apiError = toApiError(error);
      if (apiError.codigo === "HUELLA_DISTINTA") return false; // la interfaz pide confirmacion
      set({ error: apiError });
      return true;
    }
  },

  async saveConfig(path?: string, overwrite = false) {
    return guarded(async () => {
      const result = await apiClient.saveConfig(path, overwrite);
      await refresh();
      set({ notice: `Configuracion guardada en ${result.ruta}` });
      return result.ruta;
    });
  },

  async exportPiece(path: string, overwrite: boolean) {
    return guarded(async () => {
      const stage = state.view.stage;
      const result = await apiClient.exportPiece(path, overwrite, stage);
      set({ notice: `Malla (${stage}) exportada en ${result.ruta}` });
      return result.ruta;
    });
  },

  async closeOrthosis() {
    await guarded(async () => {
      await apiClient.closeOrthosis();
      set({ ...initialState(), meshRevision: state.meshRevision + 1 });
    });
  },

  selectStage(stage: StageName) {
    set({ activeStage: stage });
    const status = state.stages[stage].estado;
    if (status === "completada" || status === "obsoleta") {
      set((s) => ({ view: { ...s.view, stage } }));
      void actions.loadReport(stage);
    }
  },

  setView(patch: Partial<OrthosisStoreState["view"]>) {
    set((s) => ({ view: { ...s.view, ...patch } }));
  },

  async loadReport(stage: StageName) {
    try {
      const report = await apiClient.getReport(stage);
      set((s) => ({ reports: { ...s.reports, [stage]: report } }));
    } catch {
      /* sin reporte todavia: el panel lo muestra vacio */
    }
  },

  async patchParameters(stage: StageName, patch: Record<string, unknown>) {
    await guarded(async () => {
      const server = await apiClient.patchParameters(stage, patch);
      applyServerState(server, await apiClient.getConfig());
      set((s) => ({ meshRevision: s.meshRevision + 1 })); // el visor relee y marca la malla obsoleta
    });
  },

  async runStage(stage: StageName) {
    await guarded(async () => {
      const task = await apiClient.runStage(stage);
      set({ task: { id: task.id, stage, progress: 0, message: null } });
      await refresh();
    });
  },

  async runFlow(exportTo?: { ruta_destino: string; sobrescribir: boolean }) {
    await guarded(async () => {
      const task = await apiClient.runFlow(exportTo ? { exportar: exportTo } : undefined);
      set({ task: { id: task.id, stage: task.etapas[0] ?? "reparacion", progress: 0, message: null } });
      await refresh();
    });
  },

  async previewPatterns() {
    await guarded(async () => {
      const task = await apiClient.previewPatterns();
      set({
        task: { id: task.id, stage: "patrones", progress: 0, message: null },
        previewTaskId: task.id,
      });
    });
  },

  async cancelTask() {
    const task = state.task;
    if (task) await guarded(() => apiClient.cancelTask(task.id));
  },

  // ----------------------------------------------------------- lineas
  setTracing(tracing: boolean) {
    set((s) => ({ line: { ...s.line, tracing, ...(tracing ? { projected: null } : {}) } }));
  },
  addLinePoint(point: Point) {
    set((s) => ({ line: { ...s.line, draft: [...s.line.draft, point], projected: null } }));
  },
  clearLineDraft() {
    set((s) => ({ line: { ...s.line, draft: [], projected: null } }));
  },
  async projectLine(closed: boolean) {
    const draft = state.line.draft;
    if (draft.length < 2) return;
    await guarded(async () => {
      const projected = await apiClient.projectLine(draft, closed);
      set((s) => ({ line: { ...s.line, projected } }));
    });
  },
  async commitLine(ribWidth: number) {
    const projected = state.line.projected;
    const config = state.config;
    if (!projected?.valida || !config) return;
    const id = `linea-${config.lineas_division.length + 1}`;
    const lines = [...config.lineas_division, { id, puntos: projected.polilinea, ancho_nervio_mm: ribWidth }];
    await actions.patchParameters("patrones", { lineas_division: lines });
    set((s) => ({ line: { ...s.line, draft: [], projected: null, tracing: false } }));
  },

  // ----------------------------------------------------------- tramos
  startNewBand() {
    set((s) => ({
      band: { ...s.band, picking: { target: "new", step: "inicio" }, draftStart: null },
      line: { ...s.line, tracing: false },
    }));
  },
  repickBandPoint(id: string, step: "inicio" | "fin") {
    set((s) => ({
      band: { ...s.band, picking: { target: id, step }, draftStart: null },
      line: { ...s.line, tracing: false },
    }));
  },
  cancelBandPick() {
    set((s) => ({ band: { ...s.band, picking: null, draftStart: null } }));
  },
  async pickBandPoint(point: Point) {
    const { picking, draftStart } = state.band;
    const config = state.config;
    if (!picking || !config) return;
    const current = config.tramos ?? [];
    if (picking.target === "new") {
      if (picking.step === "inicio") {
        set((s) => ({
          band: { ...s.band, picking: { target: "new", step: "fin" }, draftStart: point },
        }));
        return;
      }
      if (!draftStart) return;
      const usedIds = new Set(current.map((b) => b.id));
      let n = current.length + 1;
      while (usedIds.has(`tramo-${n}`)) n += 1;
      const created: PatternBand = {
        id: `tramo-${n}`,
        inicio: draftStart,
        fin: point,
        tipo: "hexagonal",
        tamano_celda_mm: 8,
        ancho_nervio_mm: 2.5,
        margen_borde_mm: 5,
        rotacion_grados: 0,
      };
      const before = state.config;
      await actions.patchParameters("patrones", { tramos: [...current, created] });
      if (state.config !== before) {
        set((s) => ({ band: { ...s.band, picking: null, draftStart: null } }));
        await actions.refreshBandCurves();
      }
      return;
    }
    const next = current.map((b) => (b.id === picking.target ? { ...b, [picking.step]: point } : b));
    const before = state.config;
    await actions.patchParameters("patrones", { tramos: next });
    if (state.config !== before) {
      set((s) => ({ band: { ...s.band, picking: null, draftStart: null } }));
      await actions.refreshBandCurves();
    }
  },
  async refreshBandCurves() {
    const bands = state.config?.tramos ?? [];
    if (!state.origin || bands.length === 0) {
      set((s) => ({ band: { ...s.band, curves: {} } }));
      return;
    }
    const entries = await Promise.all(
      bands.map(async (b) => {
        try {
          return [b.id, await apiClient.bandCurves(b.inicio, b.fin)] as const;
        } catch {
          return null;
        }
      }),
    );
    const curves: Record<string, BandCurves> = {};
    for (const entry of entries) {
      if (entry) curves[entry[0]] = entry[1];
    }
    set((s) => ({ band: { ...s.band, curves } }));
  },

  // ----------------------------------------------------------- eventos
  /** Unico lugar donde los eventos del servidor se vuelven acciones (SDD, 8.2). */
  handleEvent(event: ServerEvent) {
    const stage = event.etapa;
    switch (event.tipo) {
      case "progreso": {
        const task = state.task;
        const fraction = Number(event.datos.fraccion ?? 0);
        const message = String(event.datos.mensaje ?? "");
        if (stage && state.stages[stage].estado !== "ejecutando" && event.datos.fraccion !== 1) {
          void refresh(); // `etapa_iniciada` es interno: el estado "ejecutando" se lee del servidor
        }
        if (task && task.id === event.tarea_id) {
          // La barra es la de la etapa en curso (API, 5.2).
          set({ task: { ...task, stage: stage ?? task.stage, progress: fraction, message } });
        } else if (!task) {
          set({ task: { id: event.tarea_id, stage: stage ?? "reparacion", progress: fraction, message } });
        }
        break;
      }
      case "etapa_completada":
        set((s) => ({ meshRevision: s.meshRevision + 1 }));
        void refresh().then(() => {
          if (stage) {
            set((s) => ({ view: { ...s.view, stage } }));
            void actions.loadReport(stage);
          }
        });
        break;
      case "etapa_fallida":
        set({ error: event.datos as unknown as ApiError });
        void refresh();
        break;
      case "tarea_cancelada":
        set({ notice: "La tarea fue cancelada." });
        void refresh();
        break;
      case "advertencia":
        void refresh();
        break;
      case "tarea_completada": {
        const wasPreview = state.previewTaskId !== null && state.previewTaskId === event.tarea_id;
        set((s) => ({
          task: null,
          previewTaskId: wasPreview ? null : s.previewTaskId,
          meshRevision: s.meshRevision + 1,
          ...(wasPreview ? { view: { ...s.view, stage: "vista_previa_patrones" } } : {}),
        }));
        void refresh();
        break;
      }
    }
  },

  /** Recupera el estado tras abrir la pagina o reconectar el WebSocket (API, 5.4). */
  async recover() {
    try {
      await refresh(true);
      set((s) => ({ meshRevision: s.meshRevision + 1 }));
    } catch (error) {
      if (!(error instanceof ApiException && error.error.codigo === "SIN_ORTESIS")) set({ error: toApiError(error) });
    }
  },
};
