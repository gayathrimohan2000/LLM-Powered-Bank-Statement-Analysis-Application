import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => {
  // Reads VITE_API_PROXY from the shell or from .env / .env.development.local in this folder.
  const env = loadEnv(mode, process.cwd(), "");
  const apiTarget = env.VITE_API_PROXY || "http://localhost:8000";
  console.log(`  ➜  API proxy: /api → ${apiTarget}`);
  return {
    plugins: [react()],
    server: {
      port: 5173,
      proxy: { "/api": { target: apiTarget, changeOrigin: true } },
    },
    build: {
      chunkSizeWarningLimit: 800,
      rollupOptions: { output: { manualChunks: { charts: ["apexcharts", "react-apexcharts"], mui: ["@mui/material", "@mui/icons-material"], react: ["react", "react-dom", "react-router-dom", "@reduxjs/toolkit", "react-redux", "axios"] } } },
    },
  };
});
