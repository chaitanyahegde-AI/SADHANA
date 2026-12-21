// Builds the React cart + admin into ../static/react/sadhana-react.js (committed to git),
// so START_SADHANA.bat never needs Node. Rebuild after editing src/:  npm run build
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "../static/react",
    emptyOutDir: true,
    target: "es2019",
    rollupOptions: {
      input: "src/main.jsx",
      output: { entryFileNames: "sadhana-react.js", inlineDynamicImports: true, format: "iife" },
    },
  },
});
