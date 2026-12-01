import { spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const webDir = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(webDir, "..");
const nodeModulesDir = path.join(webDir, "node_modules");
const cliPath = path.join(nodeModulesDir, "@playwright", "test", "cli.js");

const env = {
  ...process.env,
  NODE_PATH: process.env.NODE_PATH
    ? `${nodeModulesDir}${path.delimiter}${process.env.NODE_PATH}`
    : nodeModulesDir,
};

const result = spawnSync(
  process.execPath,
  [cliPath, "test", "-c", path.join(repoRoot, "playwright.config.ts"), ...process.argv.slice(2)],
  {
    cwd: repoRoot,
    env,
    stdio: "inherit",
  },
);

process.exit(result.status ?? 1);
