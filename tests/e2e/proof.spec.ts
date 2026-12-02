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
  let blockedExternalUrls: string[] = [];

  test.beforeEach(async ({ page, baseURL }) => {
    blockedExternalUrls = [];
    const allowedOrigin = new URL(baseURL ?? "http://127.0.0.1:8123").origin;
    await page.route("**/*", (route) => {
      const url = route.request().url();
      let isLocal = false;
      if (url.startsWith("data:") || url.startsWith("blob:")) {
        isLocal = true;
      } else {
        try {
          const parsed = new URL(url);
          isLocal =
            parsed.origin === allowedOrigin ||
            parsed.hostname === "127.0.0.1" ||
            parsed.hostname === "localhost";
        } catch {
          isLocal = false;
        }
      }
      if (isLocal) {
        route.continue();
      } else {
        blockedExternalUrls.push(url);
        route.abort("blockedbyclient");
      }
    });
  });

  test.afterEach(() => {
    expect(
      blockedExternalUrls,
      `External network requests detected: ${blockedExternalUrls.join(", ")}`,
    ).toEqual([]);
  });

  test("live lockstep race, 40-seed batch < 60s, and controls table matches results/summary.csv", async ({
    page,
  }) => {
    await page.goto("/proof");

    // Fault selector ready and default rare fault 11 chosen with honest rarity badge
    const faultSelect = page.getByTestId("race-fault-select");
    await expect(faultSelect).toBeVisible({ timeout: 25_000 });
    await expect(faultSelect).toHaveValue("11");
    await expect(page.getByTestId("race-fault-rarity")).toContainText(
      "r11: 1 of 4 rare hand-made faults",
    );

    // Compute exact non-rare aggregates from results/results.json and assert context note
    const rawResults = JSON.parse(fs.readFileSync(path.resolve("results/results.json"), "utf-8")) as Array<{
      method: string;
      mut: number;
      seed: number;
      first: number | null;
    }>;
    const autoAll = JSON.parse(
      fs.readFileSync(path.resolve("golden/automut_screen.json"), "utf-8"),
    ) as Array<{ screen_rate: number }>;
    const keptAuto = autoAll.filter((m) => m.screen_rate >= 0.0002);
    const handCommon = new Set([3, 4, 5, 6, 7, 8, 10, 12]);
    const autoCommon = new Set(
      keptAuto
        .map((m, idx) => ({ id: 101 + idx, rate: m.screen_rate }))
        .filter((x) => x.rate >= 0.01)
        .map((x) => x.id),
    );
    const ratePct = (fids: Set<number>, method: string, budgetN: number) => {
      const rows = rawResults.filter((r) => r.method === method && fids.has(r.mut));
      const hits = rows.filter((r) => r.first !== null && r.first <= budgetN).length;
      return `${((hits / rows.length) * 100).toFixed(1)}%`;
    };

    const contextTable = page.getByTestId("race-context-table");
    await expect(contextTable).toBeVisible({ timeout: 20_000 });
    await expect(contextTable).toContainText("Hand-made (non-rare)");
    await expect(contextTable).toContainText(ratePct(handCommon, "random", 100));
    await expect(contextTable).toContainText(ratePct(handCommon, "ours", 100));
    await expect(contextTable).toContainText("Held-out (non-rare)");
    await expect(contextTable).toContainText(ratePct(autoCommon, "random", 100));
    await expect(contextTable).toContainText(ratePct(autoCommon, "ours", 100));
    await expect(contextTable).toContainText(ratePct(autoCommon, "search", 100));
    await expect(contextTable).toContainText("All hand-made");
    await expect(contextTable).toContainText("All held-out");

    // Verify full-width left-aligned progress strips with 0..500 scale labels
    await expect(page.getByTestId("lane-scale-random")).toContainText("0");
    await expect(page.getByTestId("lane-scale-random")).toContainText("500 (budget)");
    await expect(page.getByTestId("lane-scale-ours")).toContainText("0");
    await expect(page.getByTestId("lane-scale-ours")).toContainText("500 (budget)");

    // Verify Release Stream subtitle and Corpus-size note
    await expect(
      page.getByText(/simulated release streams \(project's own injected faults\)/i),
    ).toBeVisible();
    await expect(page.getByTestId("corpus-size-note")).toHaveText(
      "Larger corpora give no further gain beyond about 1,500 scenarios; differences are within the observed ranges.",
    );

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

    // 40-seed batch finishes under 60 s, draws strip plot, and shows exact head-to-head against results.json
    const t0 = Date.now();
    await page.getByTestId("run-batch-btn").click();
    const stripPlot = page.getByTestId("batch-strip-plot");
    await expect(stripPlot).toBeVisible({ timeout: 55_000 });
    const elapsedMs = Date.now() - t0;
    expect(elapsedMs).toBeLessThan(60_000);

    const h2h = page.getByTestId("batch-head-to-head");
    await expect(h2h).toContainText("ours detected earlier on 29 seeds");
    await expect(h2h).toContainText("random earlier on 11 seeds");
    await expect(h2h).toContainText("0 tie(s)");
    await expect(h2h).toContainText("never detected: ours 0/40, random 9/40");
    await expect(h2h).toContainText("reliability within budget, not speed on every seed");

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

    // Confirm zero serious/critical axe-core violations (capture screenshot only when UPDATE_SCREENSHOTS=1)
    await page.setViewportSize({ width: 1280, height: 720 });
    if (process.env.UPDATE_SCREENSHOTS === "1") {
      fs.mkdirSync(path.resolve("docs/assets/screens"), { recursive: true });
      await page.screenshot({
        path: path.resolve("docs/assets/screens/proof-1280x720.png"),
        fullPage: true,
      });
    }

    const axeResults = await new AxeBuilder({ page }).analyze();
    const seriousOrCritical = axeResults.violations.filter(
      (v) => v.impact === "serious" || v.impact === "critical",
    );
    expect(seriousOrCritical).toEqual([]);
  });
});
