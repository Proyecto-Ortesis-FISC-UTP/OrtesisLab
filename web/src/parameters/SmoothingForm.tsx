import type { SmoothingPass } from "../api/types";
import { actions, useStore } from "../state/orthosisStore";
import { Group, NumberField, SelectField } from "./fields";

type Phase = "previa" | "final";

const ALGORITHMS = [
  { value: "laplacian", label: "Laplacian" },
  { value: "taubin", label: "Taubin" },
  { value: "hc", label: "HC Laplacian" },
] as const;

const WEIGHTS = [
  { value: "uniforme", label: "Uniforme" },
  { value: "distancia", label: "Por distancia" },
  { value: "cotangente", label: "Cotangente" },
] as const;

function defaultsFor(algorithm: SmoothingPass["algoritmo"]): Partial<SmoothingPass> {
  if (algorithm === "laplacian") return { lambda: 0.5, pesos: "uniforme" };
  if (algorithm === "taubin") return { lambda: 0.5, mu: -0.53 };
  return { alpha: 0.1, beta: 0.5 };
}

export function SmoothingForm({ phase }: { phase: Phase }) {
  const config = useStore((s) => s.config);
  const all = config?.suavizado;
  const stage = phase === "previa" ? "suavizado_previo" : "suavizado_final";
  if (!all) return null;
  const opts = config?.opciones_suavizado?.[phase];
  const tolerance = opts?.tolerancia_cara_interna_mm ?? 0;
  const smoothBoundary = phase === "previa" && Boolean(opts && "suavizar_contorno" in opts && opts.suavizar_contorno);
  const remeshMm = phase === "previa" && opts && "remallado_mm" in opts ? (opts.remallado_mm ?? null) : null;
  const passes = all.filter((p) => p.fase === phase).sort((a, b) => a.orden - b.orden);
  const send = (next: SmoothingPass[]) => void actions.patchParameters(stage, { pasadas: next });
  const patchOpt = (patch: Record<string, unknown>) => void actions.patchParameters(stage, patch);
  const replace = (index: number, changes: Partial<SmoothingPass>) =>
    send(passes.map((p, i) => (i === index ? { ...p, ...changes } : p)));

  return (
    <div className="form">
      <Group title="Opciones de fase">
        <NumberField
          label="Tolerancia cara interna"
          unit="mm"
          min={0}
          max={1.5}
          step={0.05}
          value={tolerance}
          testId={`smooth-${phase}-tolerance`}
          help={
            phase === "previa"
              ? "Permite bajar crestas de ruido; sube la holgura al menos esta misma cantidad."
              : "Margen maximo hacia adentro respecto a la cara interna."
          }
          onCommit={(v) => patchOpt({ tolerancia_cara_interna_mm: v })}
        />
        {phase === "previa" && (
          <>
            <label className="inline">
              <input
                type="checkbox"
                data-testid="smooth-previa-boundary"
                checked={smoothBoundary}
                onChange={(e) => patchOpt({ suavizar_contorno: e.target.checked })}
              />
              <span>Suavizar contorno como curva</span>
            </label>
            <label className="inline">
              <input
                type="checkbox"
                data-testid="smooth-previa-remesh-toggle"
                checked={remeshMm !== null}
                onChange={(e) => patchOpt({ remallado_mm: e.target.checked ? 1.0 : null })}
              />
              <span>Remallado isotrópico previo</span>
            </label>
            {remeshMm !== null && (
              <NumberField
                label="Arista objetivo"
                unit="mm"
                min={0.3}
                max={5.0}
                step={0.1}
                value={remeshMm}
                testId="smooth-previa-remesh-mm"
                onCommit={(v) => patchOpt({ remallado_mm: v })}
              />
            )}
          </>
        )}
      </Group>
      {passes.length === 0 && <p className="muted">Sin pasadas: esta fase no suaviza nada.</p>}
      {passes.map((pass, i) => (
        <Group key={`${pass.orden}-${i}`} title={`Pasada ${pass.orden}`}>
          <SelectField label="Algoritmo" value={pass.algoritmo} options={[...ALGORITHMS]} testId={`smooth-${phase}-${i}-algorithm`}
            onCommit={(algoritmo) => send(passes.map((p, j) => j === i
              ? ({ fase: p.fase, orden: p.orden, iteraciones: p.iteraciones, algoritmo, ...defaultsFor(algoritmo) } as SmoothingPass)
              : p))} />
          <NumberField label="Iteraciones" min={1} max={200} step={1} value={pass.iteraciones} testId={`smooth-${phase}-${i}-iterations`}
            onCommit={(v) => replace(i, { iteraciones: Math.round(v) })} />
          {(pass.algoritmo === "laplacian" || pass.algoritmo === "taubin") && (
            <NumberField label="λ (lambda)" min={0} max={1} step={0.01} value={pass.lambda ?? 0.5}
              onCommit={(v) => replace(i, { lambda: v })} />
          )}
          {pass.algoritmo === "taubin" && (
            <NumberField label="μ (mu)" min={-1} max={0} step={0.01} value={pass.mu ?? -0.53}
              help="|μ| debe ser mayor que λ" onCommit={(v) => replace(i, { mu: v })} />
          )}
          {(pass.algoritmo === "laplacian" || pass.algoritmo === "taubin") && (
            <SelectField label="Pesos" value={pass.pesos ?? "uniforme"} options={[...WEIGHTS]}
              onCommit={(pesos) => replace(i, { pesos })} />
          )}
          {pass.algoritmo === "hc" && (
            <>
              <NumberField label="α (alpha)" min={0} max={1} step={0.01} value={pass.alpha ?? 0.1}
                onCommit={(v) => replace(i, { alpha: v })} />
              <NumberField label="β (beta)" min={0} max={1} step={0.01} value={pass.beta ?? 0.5}
                onCommit={(v) => replace(i, { beta: v })} />
            </>
          )}
          <button disabled={phase === "final" && passes.length === 1} onClick={() => send(passes.filter((_, j) => j !== i))}>
            Quitar pasada
          </button>
        </Group>
      ))}
      <button
        data-testid={`smooth-${phase}-add`}
        onClick={() =>
          send([
            ...passes,
            { fase: phase, orden: Math.max(0, ...passes.map((p) => p.orden)) + 1, algoritmo: "taubin", iteraciones: 10, ...defaultsFor("taubin") } as SmoothingPass,
          ])
        }
      >
        Agregar pasada
      </button>
    </div>
  );
}
