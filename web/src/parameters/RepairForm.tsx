import { actions, useStore } from "../state/orthosisStore";
import { NumberField } from "./fields";

const DEFECTS: [string, string][] = [
  ["F-01", "Vértices duplicados"],
  ["F-02", "Caras casi sin área"],
  ["F-03", "Caras duplicadas"],
  ["F-04", "Vértices o aristas sueltas"],
  ["F-05", "Piezas separadas"],
  ["F-06", "Normales erróneas"],
  ["F-07", "Aristas con más de dos caras"],
  ["F-08", "Vértice con varios abanicos"],
  ["F-09", "Valores no finitos"],
  ["F-10", "Contorno que se toca"],
  ["F-11", "Orientación inconsistente"],
  ["F-12", "Huecos en la superficie"],
];

export function RepairForm() {
  const config = useStore((s) => s.config?.reparacion);
  if (!config) return null;
  const patch = (changes: Record<string, unknown>) => void actions.patchParameters("reparacion", changes);
  const toggle = (code: string) => {
    const active = new Set(config.fallos_activos);
    if (!active.delete(code)) active.add(code);
    patch({ fallos_activos: DEFECTS.map(([c]) => c).filter((c) => active.has(c)) });
  };

  const trim = config.recorte_contorno ?? {
    activo: true,
    escala_mm: 8,
    recorte_min_mm: 1,
    recortes_extra: [],
  };
  const setTrim = (changes: Partial<typeof trim>) =>
    patch({ recorte_contorno: { ...trim, recortes_extra: trim.recortes_extra ?? [], ...changes } });

  return (
    <div className="form">
      <label className="checks">
        <input type="checkbox" checked={trim.activo} onChange={() => setTrim({ activo: !trim.activo })} />
        Recortar el contorno
      </label>
      <NumberField label="Escala del recorte" unit="mm" min={2} max={20} step={0.5} value={trim.escala_mm}
        help="Ondulaciones más cortas que esto se eliminan" disabled={!trim.activo}
        onCommit={(v) => setTrim({ escala_mm: v })} />
      <NumberField label="Recorte mínimo" unit="mm" min={0} max={10} step={0.1} value={trim.recorte_min_mm}
        help="Distancia mínima entre el borde nuevo y el del escaneo" disabled={!trim.activo}
        onCommit={(v) => setTrim({ recorte_min_mm: v })} />
      <NumberField label="Perímetro máximo de hueco" unit="mm" min={0} max={150} step={1} value={config.max_perimetro_hueco}
        help="0 = no rellenar huecos" testId="repair-hole" onCommit={(v) => patch({ max_perimetro_hueco: v })} />
      <NumberField label="Tolerancia de fusión" unit="mm" min={0} max={0.1} step={0.001} value={config.tolerancia_fusion_mm}
        onCommit={(v) => patch({ tolerancia_fusion_mm: v })} />
      <NumberField label="Área mínima de cara" unit="mm²" min={0} max={0.01} step={0.000001} value={config.area_minima_mm2}
        onCommit={(v) => patch({ area_minima_mm2: v })} />
      <div className="checks">
        {DEFECTS.map(([code, label]) => (
          <label key={code}>
            <input type="checkbox" checked={config.fallos_activos.includes(code)} onChange={() => toggle(code)} />
            {code} {label}
          </label>
        ))}
      </div>
    </div>
  );
}
