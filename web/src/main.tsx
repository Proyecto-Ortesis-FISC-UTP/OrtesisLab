import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { readToken } from "./api/apiClient";
import "./styles.css";

readToken(); // guarda el token del fragmento antes de que React renderice
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
