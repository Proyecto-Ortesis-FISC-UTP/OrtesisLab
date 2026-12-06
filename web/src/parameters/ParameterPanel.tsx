import { useStore } from "../state/orthosisStore";
import { STAGE_LABEL } from "../stages/labels";
import { PatternsForm } from "./PatternsForm";
import { RepairForm } from "./RepairForm";
import { SmoothingForm } from "./SmoothingForm";
import { ThickeningForm } from "./ThickeningForm";
import { ValidationForm } from "./ValidationForm";

/** Edita los parametros de la etapa activa con su rango y ayuda. */
export function ParameterPanel() {
  const stage = useStore((s) => s.activeStage);
  const hasConfig = useStore((s) => s.config !== null);
  const busy = useStore((s) => s.task !== null);

  return (
    <section className="panel">
      <h2>Parámetros · {STAGE_LABEL[stage]}</h2>
      {!hasConfig && <p className="muted">Importa un STL para editar los parámetros.</p>}
      {hasConfig && (
        // Durante una tarea el servidor rechaza los cambios (409): se bloquea el formulario completo.
        <fieldset className="lock" disabled={busy}>
          {stage === "reparacion" && <RepairForm />}
          {stage === "suavizado_previo" && <SmoothingForm phase="previa" />}
          {stage === "engrosado" && <ThickeningForm />}
          {stage === "suavizado_final" && <SmoothingForm phase="final" />}
          {stage === "patrones" && <PatternsForm />}
          {stage === "validacion" && <ValidationForm />}
        </fieldset>
      )}
    </section>
  );
}
