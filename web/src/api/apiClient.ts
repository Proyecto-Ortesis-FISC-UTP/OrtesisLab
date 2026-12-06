import type {
  ApiError,
  BandCurves,
  FileList,
  OrthosisConfig,
  OrthosisState,
  Point,
  ProjectedLine,
  StageName,
  StageReport,
  Task,
} from "./types";

const TOKEN_KEY = "ortesislab.token";
const BASE = "/api/v1";

/** El token llega en el fragmento `#token=...`, que nunca viaja al servidor (ADR-09). */
export function readToken(): string {
  const match = /(?:^|[#&])token=([^&]+)/.exec(window.location.hash);
  if (match) {
    sessionStorage.setItem(TOKEN_KEY, decodeURIComponent(match[1]));
    history.replaceState(null, "", window.location.pathname + window.location.search);
  }
  return sessionStorage.getItem(TOKEN_KEY) ?? "";
}

export class ApiException extends Error {
  constructor(
    public readonly status: number,
    public readonly error: ApiError,
  ) {
    super(error.mensaje);
  }
}

async function request(method: string, path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${readToken()}`);
  let response: Response;
  try {
    response = await fetch(BASE + path, { ...init, method, headers });
  } catch {
    throw new ApiException(0, {
      codigo: "SIN_CONEXION",
      mensaje: "No hay conexion con el servidor local.",
      accion: "Revisa que OrtesisLab siga abierto.",
    });
  }
  if (!response.ok) {
    let error: ApiError;
    try {
      error = (await response.json()) as ApiError;
    } catch {
      error = { codigo: "ERROR_ALGORITMO", mensaje: `Respuesta inesperada (${response.status}).` };
    }
    throw new ApiException(response.status, error);
  }
  return response;
}

async function json<T>(method: string, path: string, body?: unknown, contentType = "application/json"): Promise<T> {
  const init: RequestInit = body === undefined ? {} : { body: JSON.stringify(body), headers: { "Content-Type": contentType } };
  const response = await request(method, path, init);
  return (await response.json()) as T;
}

export interface MeshPayload {
  data: ArrayBuffer;
  fingerprint: string;
  stale: boolean;
}

export const apiClient = {
  health: () => json<{ estado: string; version: string }>("GET", "/salud"),
  listFiles: (ruta?: string) => json<FileList>("GET", `/archivos${ruta ? `?ruta=${encodeURIComponent(ruta)}` : ""}`),
  importStl: (ruta_stl: string) => json<OrthosisState>("POST", "/ortesis", { ruta_stl }),
  getState: () => json<OrthosisState>("GET", "/ortesis/actual"),
  closeOrthosis: async () => void (await request("DELETE", "/ortesis/actual")),
  getConfig: () => json<OrthosisConfig>("GET", "/ortesis/actual/configuracion"),
  patchParameters: (stage: StageName, patch: Record<string, unknown>) =>
    json<OrthosisState>("PATCH", `/ortesis/actual/etapas/${stage}/parametros`, patch, "application/merge-patch+json"),
  runStage: (stage: StageName) => json<Task>("POST", `/ortesis/actual/etapas/${stage}/ejecutar`),
  runFlow: (body?: { desde?: StageName; exportar?: { ruta_destino: string; sobrescribir: boolean } }) =>
    json<Task>("POST", "/ortesis/actual/flujo", body ?? {}),
  cancelTask: async (id: string) => void (await request("DELETE", `/tareas/${id}`)),
  getReport: (stage: StageName) => json<StageReport>("GET", `/ortesis/actual/etapas/${stage}/reporte`),
  previewPatterns: () => json<Task>("POST", "/ortesis/actual/patrones/vista-previa"),
  projectLine: (puntos: Point[], cerrada: boolean) =>
    json<ProjectedLine>("POST", "/ortesis/actual/lineas/proyectar", { puntos, cerrada }),
  bandCurves: (inicio: Point, fin: Point) =>
    json<BandCurves>("POST", "/ortesis/actual/patrones/tramo/curvas", { inicio, fin }),
  exportPiece: (ruta_destino: string, sobrescribir: boolean, etapa?: StageName | "origen" | "vista_previa_patrones") =>
    json<{ ruta: string; bytes: number }>("POST", "/ortesis/actual/exportar", {
      ruta_destino,
      sobrescribir,
      ...(etapa ? { etapa } : {}),
    }),
  saveConfig: (ruta?: string, sobrescribir = false) =>
    json<{ ruta: string }>("POST", "/configuraciones/guardar", { ruta: ruta ?? null, sobrescribir }),
  openConfig: (ruta: string, aceptar_huella_distinta = false) =>
    json<OrthosisState>("POST", "/configuraciones/abrir", { ruta, aceptar_huella_distinta }),

  /** Las mallas viajan en STL binario, nunca en JSON (ADR-08). */
  async getMesh(stage: StageName | "origen" | "vista_previa_patrones"): Promise<MeshPayload> {
    const response = await request("GET", `/ortesis/actual/malla?etapa=${stage}`);
    return {
      data: await response.arrayBuffer(),
      fingerprint: response.headers.get("X-Huella") ?? "",
      stale: response.headers.get("X-Obsoleta") === "true",
    };
  },
};
