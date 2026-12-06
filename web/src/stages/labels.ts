import type { StageName, StageStatus } from "../api/types";

export const STAGE_LABEL: Record<StageName, string> = {
  reparacion: "1 · Reparación",
  suavizado_previo: "2 · Suavizado previo",
  engrosado: "3 · Engrosado",
  suavizado_final: "4 · Suavizado final",
  patrones: "5 · Patrones",
  validacion: "6 · Validación",
};

export const STATUS_LABEL: Record<StageStatus, string> = {
  pendiente: "Pendiente",
  ejecutando: "Ejecutando",
  completada: "Completada",
  obsoleta: "Obsoleta",
  fallida: "Fallida",
  cancelada: "Cancelada",
};
