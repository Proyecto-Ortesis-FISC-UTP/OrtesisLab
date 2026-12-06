import { useState } from "react";
import { FileDialog, type FileDialogMode } from "./FileDialog";
import { actions, useStore } from "./state/orthosisStore";

const SAVE_LABEL = {
  sin_guardar: "Sin guardar",
  guardada: "Guardada",
  modificada: "Modificada",
} as const;

/** Ruta del STL, estado de guardado y las acciones de archivo. */
export function TopBar() {
  const origin = useStore((s) => s.origin);
  const saveStatus = useStore((s) => s.saveStatus);
  const configPath = useStore((s) => s.configPath);
  const viewStage = useStore((s) => s.view.stage);
  const busy = useStore((s) => s.task !== null);
  const [dialog, setDialog] = useState<FileDialogMode | null>(null);

  const unsaved = origin !== null && saveStatus !== "guardada";
  const confirmLoss = () => !unsaved || window.confirm("Hay cambios sin guardar. ¿Continuar y descartarlos?");
  const open = (mode: FileDialogMode) => confirmLoss() && setDialog(mode);

  const onPick = async (path: string, overwrite: boolean) => {
    const mode = dialog;
    setDialog(null);
    if (mode === "open-stl") await actions.importStl(path);
    else if (mode === "open-config") {
      const opened = await actions.openConfig(path);
      if (!opened && window.confirm("El STL de origen cambió desde que se guardó la configuración. ¿Abrirla de todos modos?")) {
        await actions.openConfig(path, true);
      }
    } else if (mode === "save-config") await actions.saveConfig(path, overwrite);
    else if (mode === "export-stl") await actions.exportPiece(path, overwrite);
  };

  const stem = origin ? origin.path.split(/[\\/]/).pop()!.replace(/\.stl$/i, "") : "";

  return (
    <header className="topbar">
      <div className="brand">OrtesisLab</div>
      <div className="origin" data-testid="origin-path" title={origin?.path}>
        {origin ? origin.path : "Sin ortesis abierta"}
      </div>
      {origin && (
        <span className={`badge badge-save-${saveStatus}`} data-testid="save-status" title={configPath ?? ""}>
          {SAVE_LABEL[saveStatus]}
        </span>
      )}
      <div className="actions">
        <button disabled={busy} onClick={() => open("open-stl")} data-testid="btn-import">Importar STL</button>
        <button disabled={busy} onClick={() => open("open-config")}>Abrir configuración</button>
        <button disabled={busy || !origin} onClick={() => (configPath ? void actions.saveConfig() : setDialog("save-config"))}>Guardar</button>
        <button disabled={busy || !origin} onClick={() => setDialog("save-config")}>Guardar como</button>
        <button className="primary" disabled={busy || !origin} onClick={() => setDialog("export-stl")}
          title={origin ? `Exportar la malla visible (${viewStage})` : "Importa un STL para exportar"} data-testid="btn-export">
          Exportar
        </button>
        <button disabled={busy || !origin} onClick={() => confirmLoss() && void actions.closeOrthosis()}>Cerrar</button>
      </div>
      {dialog && (
        <FileDialog
          mode={dialog}
          initialName={
            dialog === "save-config"
              ? `${stem}.ortesis.json`
              : dialog === "export-stl"
                ? `${stem}-${viewStage}.stl`
                : ""
          }
          onCancel={() => setDialog(null)}
          onPick={(path, overwrite) => void onPick(path, overwrite)}
        />
      )}
    </header>
  );
}
