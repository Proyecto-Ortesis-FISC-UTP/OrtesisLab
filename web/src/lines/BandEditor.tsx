import type { PatternBand, PatternKind } from "../api/types";
import { Group, NumberField, SelectField } from "../parameters/fields";
import { actions, useStore } from "../state/orthosisStore";
import { FinishFields, finishOf } from "./ZoneList";

const KINDS: { value: PatternKind; label: string }[] = [
  { value: "macizo", label: "Macizo (sin perforaciones)" },
  { value: "voronoi", label: "Voronoi" },
  { value: "hexagonal", label: "Hexagonal" },
  { value: "diamante", label: "Diamante" },
  { value: "cuadrado", label: "Cuadrado" },
];

function bandFor(kind: PatternKind, previous: PatternBand): PatternBand {
  if (kind === "macizo") {
    return { id: previous.id, inicio: previous.inicio, fin: previous.fin, tipo: kind };
  }
  return {
    id: previous.id,
    inicio: previous.inicio,
    fin: previous.fin,
    tipo: kind,
    tamano_celda_mm: previous.tamano_celda_mm ?? 8,
    ancho_nervio_mm: previous.ancho_nervio_mm ?? 2.5,
    margen_borde_mm: previous.margen_borde_mm ?? 5,
    rotacion_grados: previous.rotacion_grados ?? 0,
    ...(kind === "voronoi" ? { semilla: previous.semilla ?? 42 } : {}),
    ...finishOf(previous),
  };
}

const EMPTY_BANDS: PatternBand[] = [];

/** Control de tramos por inicio y fin integrados con el visor 3D (RF-24). */
export function BandEditor() {
  const bands = useStore((s) => s.config?.tramos) ?? EMPTY_BANDS;
  const picking = useStore((s) => s.band.picking);
  const busy = useStore((s) => s.task !== null);

  const send = (next: PatternBand[]) => void actions.patchParameters("patrones", { tramos: next });
  const replace = (id: string, changes: Partial<PatternBand>) =>
    send(bands.map((b) => (b.id === id ? { ...b, ...changes } : b)));
  const remove = (id: string) => send(bands.filter((b) => b.id !== id));

  const guide = !picking
    ? null
    : picking.target === "new"
      ? picking.step === "inicio"
        ? "Haz clic en la malla para marcar el punto de inicio del tramo."
        : "Haz clic en la malla para marcar el punto de fin del tramo."
      : `Haz clic en la malla para cambiar el ${picking.step} de ${picking.target}.`;

  return (
    <div className="form">
      <h3>Tramos con otro patrón</h3>
      {bands.length === 0 && (
        <p className="muted">Sin tramos: toda la pieza usa el patrón por defecto.</p>
      )}
      {bands.map((band) => (
        <Group key={band.id} title={band.id}>
          <SelectField
            label="Patrón"
            value={band.tipo}
            options={KINDS}
            testId={`band-${band.id}-kind`}
            onCommit={(kind) => send(bands.map((b) => (b.id === band.id ? bandFor(kind, b) : b)))}
          />
          {band.tipo !== "macizo" && (
            <>
              <NumberField
                label="Tamaño de celda"
                unit="mm"
                min={3}
                max={30}
                step={0.5}
                value={band.tamano_celda_mm ?? 8}
                onCommit={(v) => replace(band.id, { tamano_celda_mm: v })}
              />
              <NumberField
                label="Ancho de nervio"
                unit="mm"
                min={1.5}
                max={10}
                step={0.1}
                value={band.ancho_nervio_mm ?? 2.5}
                onCommit={(v) => replace(band.id, { ancho_nervio_mm: v })}
              />
              <NumberField
                label="Margen de borde"
                unit="mm"
                min={0}
                max={20}
                step={0.5}
                value={band.margen_borde_mm ?? 5}
                onCommit={(v) => replace(band.id, { margen_borde_mm: v })}
              />
              <NumberField
                label="Rotación"
                unit="°"
                min={0}
                max={360}
                step={1}
                value={band.rotacion_grados ?? 0}
                onCommit={(v) => replace(band.id, { rotacion_grados: v })}
              />
              <FinishFields value={band} onChange={(v) => replace(band.id, v)} />
            </>
          )}
          {band.tipo === "voronoi" && (
            <NumberField
              label="Semilla"
              min={-2147483648}
              max={2147483647}
              step={1}
              value={band.semilla ?? 42}
              onCommit={(v) => replace(band.id, { semilla: Math.round(v) })}
            />
          )}
          <div className="row">
            <button disabled={busy} onClick={() => actions.repickBandPoint(band.id, "inicio")}>
              Marcar inicio
            </button>
            <button disabled={busy} onClick={() => actions.repickBandPoint(band.id, "fin")}>
              Marcar fin
            </button>
            <button disabled={busy} onClick={() => remove(band.id)}>
              Borrar
            </button>
          </div>
        </Group>
      ))}
      <div className="row">
        <button
          data-testid="add-band"
          disabled={busy}
          onClick={() => (picking ? actions.cancelBandPick() : actions.startNewBand())}
        >
          {picking ? "Cancelar selección" : "Agregar tramo"}
        </button>
      </div>
      {guide && <p className="muted" data-testid="band-guide">{guide}</p>}
    </div>
  );
}
