// Em desenvolvimento, /api vai para a API local (sem CORS). Em uso diário, `npm run build` gera web/dist, que a
// própria API serve (um processo só).
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
});
