import { existsSync } from "node:fs";
import path from "node:path";
import { defineConfig } from "@playwright/test";

function resolveOtagateBin(): string {
  const fromEnv = process.env.OTAGATE_BIN?.trim();
  if (fromEnv) {
    return fromEnv;
  }

  const candidates =
    process.platform === "win32"
      ? [
          path.join(__dirname, ".venv", "Scripts", "otagate.exe"),
          path.join(__dirname, ".venv", "Scripts", "otagate"),
        ]
      : [path.join(__dirname, ".venv", "bin", "otagate")];

  for (const candidate of candidates) {
    if (existsSync(candidate)) {
      return candidate;
    }
  }
  return "otagate";
}

const otagateBin = resolveOtagateBin();
const quotedBin = otagateBin.includes(" ") ? `"${otagateBin}"` : otagateBin;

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
    command: `${quotedBin} serve --host 127.0.0.1 --port 8123`,
    url: "http://127.0.0.1:8123/api/health",
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
