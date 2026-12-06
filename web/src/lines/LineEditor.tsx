import { useState } from "react";
import { actions, useStore } from "../state/orthosisStore";

/** Traza lineas sobre la malla y las guarda como lineas de division (RF-24). */
export function LineEditor() {
  const lines = useStore((s) => s.config?.lineas_division ?? []);
  const { tracing, draft, projected } = useStore((s) => s.line);
  const busy = useStore((s) => s.task !== null);
  const [closed, setClosed] = useState(false);
  const [rib, setRib] = useState(3);

  const remove = (id: string) =>
    void actions.patchParameters("patrones", { lineas_division: lines.filter((l) => l.id !== id) });

  return (
    <div className="form">
      <h3>Líneas de división</h3>
      {lines.length === 0 && <p className="muted">Sin líneas: toda la pieza es una zona.</p>}
      <ul className="plain">
        {lines.map((line) => (
          <li key={line.id}>
            {line.id} · {line.puntos.length} puntos · nervio {line.ancho_nervio_mm} mm{" "}
            <button disabled={busy} onClick={() => remove(line.id)}>Borrar</button>
          </li>
        ))}
      </ul>
      <button data-testid="trace-toggle" disabled={busy} onClick={() => actions.setTracing(!tracing)}>
        {tracing ? "Terminar trazado" : "Trazar línea"}
      </button>
      {tracing && (
        <div className="trace">
          <p className="muted">Haz clic sobre la malla para agregar puntos ({draft.length} hasta ahora).</p>
          <label className="inline">
            <input type="checkbox" checked={closed} onChange={(e) => setClosed(e.target.checked)} /> Línea cerrada
          </label>
          <label className="inline">
            Nervio (mm)
            <input type="number" min={1.5} max={10} step={0.1} value={rib} onChange={(e) => setRib(Number(e.target.value))} />
          </label>
          <div className="row">
            <button disabled={draft.length < 2} onClick={() => void actions.projectLine(closed)}>Proyectar</button>
            <button onClick={() => actions.clearLineDraft()}>Descartar</button>
            <button disabled={!projected?.valida || rib < 1.5 || rib > 10} onClick={() => void actions.commitLine(rib)}>
              Guardar línea
            </button>
          </div>
          {projected && (
            <p className={projected.valida ? "ok-text" : "error-text"}>
              {projected.valida ? `Línea válida · ${projected.longitud_mm.toFixed(1)} mm` : projected.motivo ?? "Línea no válida."}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
