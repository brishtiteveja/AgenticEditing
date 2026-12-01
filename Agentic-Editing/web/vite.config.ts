import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev server on 4611 forwards /api to the studio on 4610. `npm run build` writes dist/, which the studio serves.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 4611,
    strictPort: true,
    proxy: { "/api": "http://127.0.0.1:4610" },
  },
});
