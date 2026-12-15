import { defineConfig, devices } from "@playwright/test";

// Starts the API and a production build of the web app, then drives the main flow.
export default defineConfig({
  testDir: "e2e",
  timeout: 60_000,
  retries: process.env["CI"] ? 1 : 0,
  reporter: process.env["CI"] ? "github" : "list",
  use: {
    baseURL: "http://localhost:4173",
    trace: "retain-on-failure",
    launchOptions: { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] },
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "cd .. && PYTHONPATH=api uv run --frozen uvicorn app.main:app --port 8000",
      url: "http://127.0.0.1:8000/healthz",
      reuseExistingServer: !process.env["CI"],
    },
    {
      command: "npm run build && npm run preview",
      url: "http://localhost:4173",
      reuseExistingServer: !process.env["CI"],
      timeout: 120_000,
    },
  ],
});
