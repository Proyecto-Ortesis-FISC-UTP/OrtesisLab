import { useEffect } from "react";
import { connectEvents } from "./api/eventClient";
import { ParameterPanel } from "./parameters/ParameterPanel";
import { ReportPanel } from "./reports/ReportPanel";
import { StagePanel } from "./stages/StagePanel";
import { actions, useStore } from "./state/orthosisStore";
import { TopBar } from "./TopBar";
import { Viewer } from "./viewer/Viewer";

function Banners() {
  const error = useStore((s) => s.error);
  const notice = useStore((s) => s.notice);
  return (
    <>
      {error && (
        <div className="banner error" role="alert" data-testid="error-banner" data-code={error.codigo}>
          <div>
            <strong>{error.mensaje}</strong>
            {error.causa && <div className="muted">{error.causa}</div>}
            {error.accion && <div>{error.accion}</div>}
          </div>
          <button onClick={() => actions.clearError()}>Cerrar</button>
        </div>
      )}
      {notice && (
        <div className="banner notice" role="status" data-testid="notice-banner">
          <span>{notice}</span>
          <button onClick={() => actions.clearNotice()}>Cerrar</button>
        </div>
      )}
    </>
  );
}

export function App() {
  useEffect(() => {
    void actions.recover();
    return connectEvents({
      onEvent: (event) => actions.handleEvent(event),
      onReconnect: () => void actions.recover(),
    });
  }, []);

  return (
    <div className="app">
      <TopBar />
      <Banners />
      <main className="layout">
        <aside className="left">
          <StagePanel />
        </aside>
        <div className="center">
          <Viewer />
        </div>
        <aside className="right">
          <ParameterPanel />
          <ReportPanel />
        </aside>
      </main>
    </div>
  );
}
