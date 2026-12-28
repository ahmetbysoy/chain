import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// allowedHosts: true -> sandbox/tünel preview host'larını kabul et (dev + preview)
export default defineConfig({
  plugins: [react()],
  server: { host: "0.0.0.0", port: 5173, strictPort: true, allowedHosts: true },
  preview: { host: "0.0.0.0", port: 4173, allowedHosts: true },
});
