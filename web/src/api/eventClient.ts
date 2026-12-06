import { readToken } from "./apiClient";
import type { ServerEvent } from "./types";

export interface EventClientHandlers {
  onEvent: (event: ServerEvent) => void;
  /** Se llama al reconectar, para recuperar el estado con `GET /ortesis/actual` (API, 5.4). */
  onReconnect: () => void;
}

/** WebSocket de eventos: autentica con el primer mensaje y reconecta con espera creciente. */
export function connectEvents(handlers: EventClientHandlers): () => void {
  let socket: WebSocket | null = null;
  let attempt = 0;
  let closed = false;
  let timer: number | undefined;
  let everConnected = false;

  const open = () => {
    const scheme = window.location.protocol === "https:" ? "wss" : "ws";
    socket = new WebSocket(`${scheme}://${window.location.host}/api/v1/eventos`);
    socket.onopen = () => {
      socket?.send(JSON.stringify({ tipo: "autenticar", token: readToken() }));
      attempt = 0;
      if (everConnected) handlers.onReconnect();
      everConnected = true;
    };
    socket.onmessage = (message) => {
      try {
        handlers.onEvent(JSON.parse(message.data as string) as ServerEvent);
      } catch {
        /* mensaje ajeno al contrato: se ignora */
      }
    };
    socket.onclose = (event) => {
      if (closed || event.code === 4401 || event.code === 4403) return; // sin permiso: no insistir
      const delay = Math.min(10_000, 500 * 2 ** attempt++);
      timer = window.setTimeout(open, delay);
    };
  };

  open();
  return () => {
    closed = true;
    window.clearTimeout(timer);
    socket?.close();
  };
}
