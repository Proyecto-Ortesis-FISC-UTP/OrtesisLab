import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// El servidor local sirve `web/dist` y la API en el mismo origen (ADR-09),
// asi que Vite solo compila: no hay proxy ni CORS.
export default defineConfig({
  plugins: [react()],
  build: { outDir: "dist", sourcemap: true },
  worker: { format: "es" },
});
