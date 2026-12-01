import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests/e2e",
  timeout: 60_000,
  fullyParallel: false,
  workers: 1,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:8123",
    channel: "chrome",
    headless: true,
    viewport: { width: 1280, height: 720 },
  },
  webServer: {
    command:
      process.platform === "win32"
        ? ".venv\\Scripts\\otagate.exe serve --host 127.0.0.1 --port 8123"
        : ".venv/bin/otagate serve --host 127.0.0.1 --port 8123",
    url: "http://127.0.0.1:8123/api/health",
    reuseExistingServer: false,
    timeout: 30_000,
  },
});
