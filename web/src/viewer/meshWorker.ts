/// <reference lib="webworker" />
// Convierte un STL binario en buffers para Three.js sin congelar la interfaz.

export interface ParseRequest {
  id: number;
  data: ArrayBuffer;
}

export type ParseResponse =
  | {
      id: number;
      ok: true;
      positions: Float32Array;
      normals: Float32Array;
      triangles: number;
      min: [number, number, number];
      max: [number, number, number];
    }
  | { id: number; ok: false; message: string };

const HEADER = 80;
const RECORD = 50;

self.onmessage = (event: MessageEvent<ParseRequest>) => {
  const { id, data } = event.data;
  try {
    if (data.byteLength < HEADER + 4) throw new Error("STL demasiado corto");
    const view = new DataView(data);
    const count = view.getUint32(HEADER, true);
    if (data.byteLength !== HEADER + 4 + count * RECORD) throw new Error("No es un STL binario");

    const positions = new Float32Array(count * 9);
    const normals = new Float32Array(count * 9);
    const min: [number, number, number] = [Infinity, Infinity, Infinity];
    const max: [number, number, number] = [-Infinity, -Infinity, -Infinity];

    for (let t = 0; t < count; t++) {
      const base = HEADER + 4 + t * RECORD;
      const nx = view.getFloat32(base, true);
      const ny = view.getFloat32(base + 4, true);
      const nz = view.getFloat32(base + 8, true);
      for (let v = 0; v < 3; v++) {
        const at = base + 12 + v * 12;
        for (let axis = 0; axis < 3; axis++) {
          const value = view.getFloat32(at + axis * 4, true);
          positions[t * 9 + v * 3 + axis] = value;
          if (value < min[axis]) min[axis] = value;
          if (value > max[axis]) max[axis] = value;
        }
        normals[t * 9 + v * 3] = nx;
        normals[t * 9 + v * 3 + 1] = ny;
        normals[t * 9 + v * 3 + 2] = nz;
      }
    }
    const response: ParseResponse = { id, ok: true, positions, normals, triangles: count, min, max };
    (self as DedicatedWorkerGlobalScope).postMessage(response, [positions.buffer, normals.buffer]);
  } catch (error) {
    const response: ParseResponse = {
      id,
      ok: false,
      message: error instanceof Error ? error.message : "Error al leer el STL",
    };
    (self as DedicatedWorkerGlobalScope).postMessage(response);
  }
};
