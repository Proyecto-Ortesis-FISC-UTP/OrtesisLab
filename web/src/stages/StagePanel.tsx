import { STAGE_ORDER } from "../api/types";
import { actions, useStore } from "../state/orthosisStore";
import { StageCard } from "./StageCard";

/** Muestra las seis etapas, su estado y permite ejecutarlas o repetirlas. */
export function StagePanel() {
  const stages = useStore((s) => s.stages);
  const hasOrthosis = useStore((s) => s.origin !== null);
  const task = useStore((s) => s.task);

  return (
    <section className="panel">
      <h2>Etapas</h2>
      <div className="stage-actions">
        <button className="primary" disabled={!hasOrthosis || task !== null} onClick={() => void actions.runFlow()}>
          Ejecutar flujo completo
        </button>
        {task && (
          <button className="danger" onClick={() => void actions.cancelTask()}>
            Cancelar
          </button>
        )}
      </div>
      <div className="stage-list">
        {STAGE_ORDER.map((stage) => (
          <StageCard key={stage} stage={stage} state={stages[stage]} />
        ))}
      </div>
    </section>
  );
}
