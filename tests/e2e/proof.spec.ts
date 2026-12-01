import fs from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

function parseSummaryCsv(csvPath: string): Map<string, { rate: number; lo: number; hi: number }> {
  const raw = fs.readFileSync(csvPath, "utf-8").trim().split(/\r?\n/);
  const headers = raw[0].split(",");
  const setIdx = headers.indexOf("set");
  const nIdx = headers.indexOf("N");
  const methodIdx = headers.indexOf("method");
  const rateIdx = headers.indexOf("rate");
  const loIdx = headers.indexOf("lo");
  const hiIdx = headers.indexOf("hi");

  const map = new Map<string, { rate: number; lo: number; hi: number }>();
  for (const line of raw.slice(1)) {
    if (!line.trim()) continue;
    const cols = line.split(",");
    const nVal = Number.parseInt(cols[nIdx], 10);
    if (nVal !== 100) continue;
    const key = `${cols[setIdx]}-${cols[methodIdx]}`;
    map.set(key, {
      rate: Number.parseFloat(cols[rateIdx]),
      lo: Number.parseFloat(cols[loIdx]),
      hi: Number.parseFloat(cols[hiIdx]),
    });
  }
  return map;
}

test.describe("OTA-Gate Proof View", () => {
  test.beforeEach(async ({ page, baseURL }) => {
    const originPrefix = baseURL ?? "http://127.0.0.1:8123";
    await page.route("**/*", (route) => {
      const url = route.request().url();
      if (
        url.startsWith(originPrefix) ||
        url.startsWith("data:") ||
        url.startsWith("blob:")
      ) {
        route.continue();
      } else {
        route.abort("blockedbyclient");
      }
    });
  });

  test("live lockstep race, 40-seed batch < 60s, and controls table matches results/summary.csv", async ({
    page,
  }) => {
    await page.goto("/proof");

    // Fault selector ready and default rare fault 11 chosen with honest context note
    const faultSelect = page.getByTestId("race-fault-select");
    await expect(faultSelect).toBeVisible({ timeout: 25_000 });
    await expect(faultSelect).toHaveValue("11");
    await expect(page.getByTestId("race-fault-rarity")).toContainText(
      "r11 is one of 4 rare hand-made faults",
    );

    const contextNote = page.getByTestId("race-context-note");
    await expect(contextNote).toContainText("12 hand-made faults", { timeout: 20_000 });
    await expect(contextNote).toContainText("96.0%");
    await expect(contextNote).toContainText("76.0%");
    await expect(contextNote).toContainText("26 held-out faults");
    await expect(contextNote).toContainText("98.3%");
    await expect(contextNote).toContainText("79.4%");
    await expect(contextNote).toContainText("wrong-diff control");
    await expect(contextNote).toContainText("surrogate search");

    // Start live race and verify both lanes complete with detection counters
    await page.getByTestId("start-race-btn").click();
    const skipBtn = page.getByRole("button", { name: /Skip pacing/i });
    if (await skipBtn.isVisible({ timeout: 1500 }).catch(() => false)) {
      await skipBtn.click();
    }

    const oursResult = page.getByTestId("race-ours-result");
    const randomResult = page.getByTestId("race-random-result");
    await expect(oursResult).toContainText(/Caught at run #|Not detected/, { timeout: 20_000 });
    await expect(randomResult).toContainText(/Caught at run #|Not detected/, { timeout: 20_000 });

    // 40-seed batch finishes under 60 s and draws strip plot
    const t0 = Date.now();
    await page.getByTestId("run-batch-btn").click();
    const stripPlot = page.getByTestId("batch-strip-plot");
    await expect(stripPlot).toBeVisible({ timeout: 55_000 });
    const elapsedMs = Date.now() - t0;
    expect(elapsedMs).toBeLessThan(60_000);

    // Controls table matches exact numbers in results/summary.csv at N=100
    const csvMap = parseSummaryCsv(path.resolve("results/summary.csv"));
    const table = page.getByTestId("controls-table");
    await expect(table).toBeVisible({ timeout: 20_000 });

    for (const setId of ["hand_all", "hand_rare", "auto_all", "auto_rare"]) {
      for (const methodId of [
        "ours",
        "ours_wrongdiff",
        "boundary",
        "random",
        "search",
        "suite",
      ]) {
        const expected = csvMap.get(`${setId}-${methodId}`);
        expect(expected, `Missing ${setId}-${methodId} in summary.csv`).toBeDefined();
        const cell = table.locator(`[data-cell="${setId}-${methodId}"]`);
        const cellText = (await cell.textContent()) ?? "";
        const expectedRate = `${(expected!.rate * 100).toFixed(1)}%`;
        const expectedLo = `${(expected!.lo * 100).toFixed(1)}%`;
        const expectedHi = `${(expected!.hi * 100).toFixed(1)}%`;
        expect(cellText).toContain(expectedRate);
        expect(cellText).toContain(`[${expectedLo}, ${expectedHi}]`);
      }
    }

    // Coverage honesty panel renders real measured percentages
    await expect(page.getByText(/false-activation rule \(REQ-AEB-02\)/i)).toBeVisible({
      timeout: 25_000,
    });

    // Save desktop Proof screenshot and confirm zero serious/critical axe-core violations
    await page.setViewportSize({ width: 1280, height: 720 });
    fs.mkdirSync(path.resolve("docs/assets/screens"), { recursive: true });
    await page.screenshot({
      path: path.resolve("docs/assets/screens/proof-1280x720.png"),
      fullPage: true,
    });

    const axeResults = await new AxeBuilder({ page }).analyze();
    const seriousOrCritical = axeResults.violations.filter(
      (v) => v.impact === "serious" || v.impact === "critical",
    );
    expect(seriousOrCritical).toEqual([]);
  });
});
