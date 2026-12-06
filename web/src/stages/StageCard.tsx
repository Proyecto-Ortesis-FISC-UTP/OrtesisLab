import type { StageName, StageState } from "../api/types";
import { actions, useStore } from "../state/orthosisStore";
import { STAGE_LABEL, STATUS_LABEL } from "./labels";

export function StageCard({ stage, state }: { stage: StageName; state: StageState }) {
  const active = useStore((s) => s.activeStage === stage);
  const task = useStore((s) => s.task);
  const open = useStore((s) => s.origin !== null);
  const busy = task !== null || !open;
  const running = state.estado === "ejecutando";
  const progress = running && task?.stage === stage ? task.progress : 0;
  const hasResult = state.estado === "completada" || state.estado === "obsoleta";

  return (
    <div
      className={`stage-card status-${state.estado}${active ? " active" : ""}`}
      data-testid={`stage-${stage}`}
      data-status={state.estado}
      onClick={() => actions.selectStage(stage)}
    >
      <div className="stage-head">
        <strong>{STAGE_LABEL[stage]}</strong>
        <span className={`badge badge-${state.estado}`}>{STATUS_LABEL[state.estado]}</span>
      </div>
      {running && (
        <div className="progress" role="progressbar" aria-valuenow={Math.round(progress * 100)}>
          <div style={{ width: `${progress * 100}%` }} />
        </div>
      )}
      {running && task?.stage === stage && task.message && <small className="muted">{task.message}</small>}
      <div className="stage-foot">
        <small className="muted">
          {state.duracion_s != null ? `${state.duracion_s.toFixed(2)} s` : "—"}
          {state.advertencias.length > 0 && ` · ${state.advertencias.length} aviso(s)`}
        </small>
        <button
          disabled={busy}
          onClick={(e) => {
            e.stopPropagation();
            void actions.runStage(stage);
          }}
        >
          {hasResult ? "Repetir" : "Ejecutar"}
        </button>
      </div>
      {state.error && <small className="error-text">{state.error.mensaje}</small>}
    </div>
  );
}
