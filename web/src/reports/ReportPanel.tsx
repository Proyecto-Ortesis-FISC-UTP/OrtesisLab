import type { Metrics, StageReport } from "../api/types";
import { useStore } from "../state/orthosisStore";
import { STAGE_LABEL } from "../stages/labels";

const METRIC_LABELS: [keyof Metrics, string, string][] = [
  ["hausdorff_mm", "Desviación máxima", "mm"],
  ["desviacion_media_mm", "Desviación media", "mm"],
  ["cambio_volumen_pct", "Cambio de volumen", "%"],
  ["grosor_min_mm", "Grosor mínimo", "mm"],
];

function MetricsTable({ metrics }: { metrics: Metrics }) {
  return (
    <table className="report">
      <tbody>
        {METRIC_LABELS.map(([key, label, unit]) => (
          <tr key={key}>
            <td>{label}</td>
            <td>{metrics[key] == null ? <span className="muted">no calculado</span> : `${metrics[key]!.toFixed(3)} ${unit}`}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Conteo por fallo antes y despues de reparar (RF-09). */
export function RepairReport({ report }: { report: StageReport }) {
  const before = report.antes ?? {};
  const after = report.despues ?? {};
  return (
    <>
    <table className="report" data-testid="repair-report">
      <thead>
        <tr><th>Fallo</th><th>Antes</th><th>Después</th></tr>
      </thead>
      <tbody>
        {Object.keys(before).map((code) => (
          <tr key={code}><td>{code}</td><td>{before[code]}</td><td>{after[code] ?? "—"}</td></tr>
        ))}
      </tbody>
    </table>
    {report.recorte && (
      <p className="muted">
        Recorte: {report.recorte.area_recortada_mm2.toFixed(1)} mm², máximo {report.recorte.recorte_max_mm.toFixed(2)} mm.
      </p>
    )}
    {(report.zonas ?? []).length > 0 && (
      <ul className="plain">
        {report.zonas!.map((zone) => (
          <li key={zone.indice}>
            Zona {zone.indice + 1}: {zone.toca_contorno ? "recortada por tocar el contorno" : `rellenada, se movió ${zone.desplazamiento_max_mm.toFixed(2)} mm`}
          </li>
        ))}
      </ul>
    )}
    </>
  );
}

/** Cambio de volumen y desviacion de una pasada de suavizado (RF-18). */
export function SmoothingReport({ report }: { report: StageReport }) {
  return <MetricsTable metrics={report.metricas} />;
}

/** Las cinco comprobaciones finales (RF-25, RF-26). */
export function ValidationReport({ report }: { report: StageReport }) {
  return (
    <ul className="plain" data-testid="validation-report">
      {(report.comprobaciones ?? []).map((c) => (
        <li key={c.codigo} className={c.aprobada ? "ok-text" : "error-text"}>
          {c.aprobada ? "✔" : "✖"} {c.codigo}
          {c.detalle && <small className="muted"> — {c.detalle}</small>}
        </li>
      ))}
    </ul>
  );
}

/** Muestra el reporte de la etapa activa. */
export function ReportPanel() {
  const stage = useStore((s) => s.activeStage);
  const report = useStore((s) => s.reports[stage]);

  return (
    <section className="panel">
      <h2>Reporte · {STAGE_LABEL[stage]}</h2>
      {!report && <p className="muted">Sin reporte: ejecuta la etapa.</p>}
      {report && (
        <>
          {stage === "reparacion" && <RepairReport report={report} />}
          {(stage === "suavizado_previo" || stage === "suavizado_final") && <SmoothingReport report={report} />}
          {stage === "validacion" && (() => {
            const approved =
              (report.comprobaciones ?? []).length > 0 &&
              (report.comprobaciones ?? []).every((c) => c.aprobada);
            return (
              <>
                <ValidationReport report={report} />
                <p className={approved ? "ok-text" : "warn-text"} data-testid="exportable">
                  {approved
                    ? "Validación aprobada."
                    : "Validación sin aprobar: puedes exportar igualmente la malla actual."}
                </p>
              </>
            );
          })()}
          {(stage === "engrosado" || stage === "patrones") && <MetricsTable metrics={report.metricas} />}
          {report.advertencias.length > 0 && (
            <ul className="plain">
              {report.advertencias.map((w, i) => (
                <li key={i} className="warn-text">⚠ {w.mensaje}</li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}
