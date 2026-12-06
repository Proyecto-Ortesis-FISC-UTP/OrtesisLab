import { actions, useStore } from "../state/orthosisStore";
import { NumberField } from "./fields";

export function ThickeningForm() {
  const config = useStore((s) => s.config?.engrosado);
  if (!config) return null;
  const patch = (changes: Record<string, unknown>) => void actions.patchParameters("engrosado", changes);
  return (
    <div className="form">
      <NumberField label="Grosor" unit="mm" min={1.5} max={6} step={0.1} value={config.grosor_mm}
        testId="thickening-thickness" onCommit={(v) => patch({ grosor_mm: v })} />
      <NumberField label="Holgura" unit="mm" min={0} max={3} step={0.1} value={config.holgura_mm}
        help="Desplaza la cara interna hacia afuera antes de engrosar" onCommit={(v) => patch({ holgura_mm: v })} />
      <NumberField label="Radio de borde" unit="mm" min={0} max={config.grosor_mm / 2} step={0.1} value={config.radio_borde_mm}
        help="Máximo: la mitad del grosor" testId="thickening-radius" onCommit={(v) => patch({ radio_borde_mm: v })} />
      <p className="muted">Dirección: exterior (fija). El escaneo es la cara interna.</p>
    </div>
  );
}
