import { useCallback, useEffect, useState } from "react";
import type { FileList } from "./api/types";
import { actions } from "./state/orthosisStore";

export type FileDialogMode = "open-stl" | "open-config" | "save-config" | "export-stl";

const TITLES: Record<FileDialogMode, string> = {
  "open-stl": "Importar escaneo STL",
  "open-config": "Abrir configuración",
  "save-config": "Guardar configuración",
  "export-stl": "Exportar pieza (STL binario)",
};

function join(folder: string, name: string): string {
  const sep = folder.includes("\\") ? "\\" : "/";
  return folder.endsWith(sep) ? folder + name : folder + sep + name;
}

interface Props {
  mode: FileDialogMode;
  initialName?: string;
  onPick: (path: string, overwrite: boolean) => void;
  onCancel: () => void;
}

/** Selector de archivos del servidor (ADR-06): el navegador no ve las rutas del disco. */
export function FileDialog({ mode, initialName = "", onPick, onCancel }: Props) {
  const [listing, setListing] = useState<FileList | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [name, setName] = useState(initialName);
  const [overwrite, setOverwrite] = useState(false);
  const saving = mode === "save-config" || mode === "export-stl";
  const wanted = mode === "open-config" ? "configuracion" : "stl";

  const go = useCallback(async (path?: string) => {
    const result = await actions.listFiles(path);
    if (result) {
      setListing(result);
      setSelected(null);
    }
  }, []);
  useEffect(() => void go(), [go]);

  const target = saving ? (listing ? join(listing.ruta, name) : "") : selected ? join(listing!.ruta, selected) : "";

  return (
    <div className="dialog-backdrop" role="dialog" aria-label={TITLES[mode]}>
      <div className="dialog" data-testid="file-dialog">
        <h2>{TITLES[mode]}</h2>
        <div className="row">
          <input
            data-testid="dialog-path"
            value={listing?.ruta ?? ""}
            onChange={(e) => setListing(listing && { ...listing, ruta: e.target.value })}
            onKeyDown={(e) => e.key === "Enter" && void go(e.currentTarget.value)}
          />
          <button onClick={() => void go(listing?.ruta)}>Ir</button>
          <button disabled={!listing?.padre} onClick={() => void go(listing?.padre ?? undefined)}>Subir</button>
        </div>
        <ul className="files">
          {listing?.entradas.map((entry) => (
            <li
              key={entry.nombre}
              className={`${entry.tipo}${selected === entry.nombre ? " selected" : ""}`}
              onClick={() => (entry.tipo === "carpeta" ? void go(join(listing.ruta, entry.nombre)) : entry.tipo === wanted && (saving ? setName(entry.nombre) : setSelected(entry.nombre)))}
              onDoubleClick={() => !saving && entry.tipo === wanted && onPick(join(listing.ruta, entry.nombre), false)}
            >
              {entry.tipo === "carpeta" ? "📁" : entry.tipo === "stl" ? "🧩" : "⚙"} {entry.nombre}
            </li>
          ))}
          {listing && listing.entradas.length === 0 && <li className="muted">Carpeta sin archivos compatibles.</li>}
        </ul>
        {saving && (
          <div className="row">
            <input data-testid="dialog-name" placeholder="nombre del archivo" value={name} onChange={(e) => setName(e.target.value)} />
            <label className="inline">
              <input type="checkbox" checked={overwrite} onChange={(e) => setOverwrite(e.target.checked)} /> Sobrescribir
            </label>
          </div>
        )}
        <div className="row end">
          <button onClick={onCancel}>Cancelar</button>
          <button className="primary" data-testid="dialog-confirm" disabled={!target || (saving && !name.trim())} onClick={() => onPick(target, overwrite)}>
            {saving ? "Guardar aquí" : "Elegir"}
          </button>
        </div>
      </div>
    </div>
  );
}
