import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  // Relative paths also work when the site is in a subfolder (GitHub Pages).
  base: "./",
  plugins: [react()],
});
