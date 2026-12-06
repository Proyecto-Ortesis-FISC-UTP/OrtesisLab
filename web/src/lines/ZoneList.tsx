import type { PatternFinish, PatternKind, Zone } from "../api/types";
import { Group, NumberField, SelectField } from "../parameters/fields";
import { actions, useStore } from "../state/orthosisStore";

const KINDS: { value: PatternKind; label: string }[] = [
  { value: "macizo", label: "Macizo (sin perforaciones)" },
  { value: "voronoi", label: "Voronoi" },
  { value: "hexagonal", label: "Hexagonal" },
  { value: "diamante", label: "Diamante" },
  { value: "cuadrado", label: "Cuadrado" },
];

const FINISHES: { value: PatternFinish; label: string }[] = [
  { value: "hueco", label: "Hueco (perforado)" },
  { value: "relieve", label: "Relieve (capa fina + nervios elevados)" },
];

type FinishParams = Pick<Zone, "acabado" | "capa_mm" | "relieve_mm">;

/** Conserva el acabado al cambiar de patron. */
export function finishOf(previous: FinishParams): FinishParams {
  return previous.acabado === "relieve"
    ? { acabado: "relieve", capa_mm: previous.capa_mm ?? 1, relieve_mm: previous.relieve_mm ?? 1.5 }
    : {};
}

/** Acabado de las celdas: perforadas o en relieve sobre una capa fina. */
export function FinishFields({ value, onChange }: { value: FinishParams; onChange: (v: FinishParams) => void }) {
  const relief = value.acabado === "relieve";
  return (
    <>
      <SelectField label="Acabado" value={value.acabado ?? "hueco"} options={FINISHES}
        onCommit={(acabado) => onChange(acabado === "relieve" ? finishOf({ ...value, acabado }) : { acabado })} />
      {relief && (
        <>
          <NumberField label="Capa fina" unit="mm" min={0.4} max={10} step={0.1} value={value.capa_mm ?? 1}
            onCommit={(v) => onChange({ capa_mm: v })} />
          <NumberField label="Altura sobre el grosor" unit="mm" min={0} max={20} step={0.5} value={value.relieve_mm ?? 1.5}
            onCommit={(v) => onChange({ relieve_mm: v })} />
        </>
      )}
    </>
  );
}

function zoneFor(kind: PatternKind, previous: Zone): Zone {
  if (kind === "macizo") return { punto_interior: previous.punto_interior, tipo: kind };
  return {
    punto_interior: previous.punto_interior,
    tipo: kind,
    tamano_celda_mm: previous.tamano_celda_mm ?? 8,
    ancho_nervio_mm: previous.ancho_nervio_mm ?? 2.5,
    margen_borde_mm: previous.margen_borde_mm ?? 5,
    rotacion_grados: previous.rotacion_grados ?? 0,
    ...(kind === "voronoi" ? { semilla: previous.semilla ?? 42 } : {}),
    ...finishOf(previous),
  };
}

/** Asigna un patron a cada zona (RF-20, RF-21, RF-24). */
export function ZoneList() {
  const zones = useStore((s) => s.config?.zonas);
  if (!zones) return null;
  const send = (next: Zone[]) => void actions.patchParameters("patrones", { zonas: next });
  const replace = (i: number, changes: Partial<Zone>) => send(zones.map((z, j) => (j === i ? { ...z, ...changes } : z)));

  return (
    <div className="form">
      {zones.map((zone, i) => (
        <Group key={i} title={i === 0 ? "Patrón por defecto" : `Zona ${i + 1}`}>
          <SelectField label="Patrón" value={zone.tipo} options={KINDS} testId={`zone-${i}-kind`}
            onCommit={(kind) => send(zones.map((z, j) => (j === i ? zoneFor(kind, z) : z)))} />
          {zone.tipo !== "macizo" && (
            <>
              <NumberField label="Tamaño de celda" unit="mm" min={3} max={30} step={0.5} value={zone.tamano_celda_mm ?? 8}
                onCommit={(v) => replace(i, { tamano_celda_mm: v })} />
              <NumberField label="Ancho de nervio" unit="mm" min={1.5} max={10} step={0.1} value={zone.ancho_nervio_mm ?? 2.5}
                onCommit={(v) => replace(i, { ancho_nervio_mm: v })} />
              <NumberField label="Margen de borde" unit="mm" min={0} max={20} step={0.5} value={zone.margen_borde_mm ?? 5}
                onCommit={(v) => replace(i, { margen_borde_mm: v })} />
              <NumberField label="Rotación" unit="°" min={0} max={360} step={1} value={zone.rotacion_grados ?? 0}
                onCommit={(v) => replace(i, { rotacion_grados: v })} />
              <FinishFields value={zone} onChange={(v) => replace(i, v)} />
            </>
          )}
          {zone.tipo === "voronoi" && (
            <NumberField label="Semilla" min={-2147483648} max={2147483647} step={1} value={zone.semilla ?? 42}
              onCommit={(v) => replace(i, { semilla: Math.round(v) })} />
          )}
        </Group>
      ))}
    </div>
  );
}
