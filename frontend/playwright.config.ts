import { defineConfig } from "@playwright/test";

// Tests de bout en bout (P9.6) : API en mode `mock`, PostgreSQL et Neo4j démarrés.
export default defineConfig({
  testDir: "./e2e",
  workers: 1, // une seule base locale, journal et historique anti-recoupement partagés
  timeout: 90_000,
  expect: { timeout: 30_000 },
  reporter: "list",
  // Edge est déjà présent sous Windows : aucun navigateur à télécharger
  use: { baseURL: "http://localhost:3000", channel: "msedge", screenshot: "only-on-failure" },
  webServer: [
    {
      command: "uv run --no-sync --directory ../backend python scripts/dev_api.py --mock",
      url: "http://127.0.0.1:8000/health",
      reuseExistingServer: true,
      timeout: 120_000,
    },
    { command: "npm run dev", url: "http://localhost:3000/connexion", reuseExistingServer: true, timeout: 180_000 },
  ],
});
