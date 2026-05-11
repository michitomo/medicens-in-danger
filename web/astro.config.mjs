import { defineConfig } from "astro/config";

// GitHub Pages base path: set via env var when deploying to user.github.io/<repo>/.
// Empty string when serving from the apex.
const base = process.env.PUBLIC_BASE_PATH ?? "/medicens-in-danger";

export default defineConfig({
  site: "https://michitomo.github.io",
  base,
  output: "static",
  trailingSlash: "ignore",
  build: {
    format: "directory",
  },
});
