import { BandEditor } from "../lines/BandEditor";
import { ZoneList } from "../lines/ZoneList";
import { actions, useStore } from "../state/orthosisStore";

export function PatternsForm() {
  const busy = useStore((s) => s.task !== null);
  const previewReady = useStore((s) => s.stages.suavizado_final.estado === "completada");
  return (
    <div className="form">
      <ZoneList />
      <BandEditor />
      <button
        disabled={busy || !previewReady}
        title={previewReady ? "" : "Ejecuta hasta el suavizado final"}
        onClick={() => void actions.previewPatterns()}
      >
        Vista previa de patrones
      </button>
    </div>
  );
}
