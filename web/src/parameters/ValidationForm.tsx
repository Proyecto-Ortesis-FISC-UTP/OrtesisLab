import { actions, useStore } from "../state/orthosisStore";
import { NumberField } from "./fields";

export function ValidationForm() {
  const config = useStore((s) => s.config?.exportacion);
  if (!config) return null;
  return (
    <div className="form">
      <NumberField label="Grosor mínimo" unit="mm" min={0.8} max={5} step={0.1} value={config.grosor_minimo_mm}
        onCommit={(v) => void actions.patchParameters("validacion", { grosor_minimo_mm: v })} />
      <p className="muted">Formato de exportación: STL binario.</p>
    </div>
  );
}
