import { apiClient } from "../api/apiClient";
import type { StageName } from "../api/types";
import type { ParseRequest, ParseResponse } from "./meshWorker";

export interface LoadedMesh {
  positions: Float32Array;
  normals: Float32Array;
  triangles: number;
  min: [number, number, number];
  max: [number, number, number];
  fingerprint: string;
  stale: boolean;
}

let worker: Worker | null = null;
let nextId = 1;
const pending = new Map<number, { resolve: (r: Extract<ParseResponse, { ok: true }>) => void; reject: (e: Error) => void }>();

function getWorker(): Worker {
  if (!worker) {
    worker = new Worker(new URL("./meshWorker.ts", import.meta.url), { type: "module" });
    worker.onmessage = (event: MessageEvent<ParseResponse>) => {
      const entry = pending.get(event.data.id);
      if (!entry) return;
      pending.delete(event.data.id);
      if (event.data.ok) entry.resolve(event.data);
      else entry.reject(new Error(event.data.message));
    };
  }
  return worker;
}

/** Pide la malla de una etapa al servidor y la convierte en buffers en el Web Worker. */
export async function loadMesh(stage: StageName | "origen" | "vista_previa_patrones"): Promise<LoadedMesh> {
  const payload = await apiClient.getMesh(stage);
  const id = nextId++;
  const parsed = await new Promise<Extract<ParseResponse, { ok: true }>>((resolve, reject) => {
    pending.set(id, { resolve, reject });
    const request: ParseRequest = { id, data: payload.data };
    getWorker().postMessage(request, [payload.data]);
  });
  return { ...parsed, fingerprint: payload.fingerprint, stale: payload.stale };
}
