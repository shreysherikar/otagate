import fs from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test.describe("OTA-Gate Web UI", () => {
  let blockedExternalUrls: string[] = [];

  test.beforeEach(async ({ page, baseURL }) => {
    // Enforce zero outbound network access during UI execution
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

  test("(a) r00 refactor shows GO after 20 runs without claiming safety", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByTestId("release-select")).toBeVisible({ timeout: 25_000 });

    await page.getByTestId("release-select").selectOption("release/r00-refactor");
    await page.getByTestId("run-gate-btn").click();

    // Playback can be skipped cleanly or completes in ~0.5s
    const skipBtn = page.getByTestId("skip-playback-btn");
    if (await skipBtn.isVisible({ timeout: 2000 }).catch(() => false)) {
      await skipBtn.click();
    }

    const banner = page.getByTestId("verdict-banner");
    await expect(banner).toBeVisible({ timeout: 20_000 });
    const bannerText = (await banner.textContent()) ?? "";
    expect(bannerText).toContain("Verdict: GO");
    expect(bannerText).toContain("No regression found within this budget (20 runs)");
    // Honest wording assertion: never claim the software is safe
    expect(bannerText.toLowerCase()).not.toContain("safe");

    await expect(page.getByTestId("counter-runs")).toHaveText("20 / 20");

    // GO verdict reproduction must show otagate gate command, never replay --counterexample
    const reproPre = page.getByLabel("Local reproduce commands");
    await expect(reproPre).toContainText(
      "otagate gate --base baseline --head release/r00-refactor --seed 1",
    );
    await expect(reproPre).not.toContainText("--counterexample");
    await expect(reproPre).not.toContainText("otagate replay");

    // Check full GO page text: no standalone "safe", only allowed descriptive phrases
    const bodyText = await page.locator("body").innerText();
    const safeTokens = bodyText.match(/[a-z-]+safe[a-z-]*/gi) ?? [];
    const allowedSafeWords = new Set(["safety", "safety-critical", "non-safety", "fail-safe"]);
    for (const rawWord of safeTokens) {
      const normalized = rawWord.replace(/^[+-]+|[+-]+$/g, "").toLowerCase();
      expect(
        allowedSafeWords.has(normalized),
        `Disallowed 'safe' wording on GO page: ${rawWord}`,
      ).toBe(true);
    }

    // Ensure zero workstation-local absolute paths leak into rendered UI text
    expect(bodyText).not.toMatch(/[A-Za-z]:[/\\]Users[/\\]|\/Users\/|\/home\//);

    if (process.env.UPDATE_SCREENSHOTS === "1") {
      const fallbackDir = path.resolve("docs/assets/fallback");
      fs.mkdirSync(fallbackDir, { recursive: true });
      await page.setViewportSize({ width: 1280, height: 720 });
      await page.screenshot({ path: path.join(fallbackDir, "r00-go.png"), fullPage: true });
    }

    // Link in GO banner navigates to the Limitations & Assumptions panel
    const limLink = banner.getByRole("link", { name: /limitations/i });
    await expect(limLink).toBeVisible();
    await limLink.click();
    await expect(
      page.getByRole("heading", { name: /Limitations & Assumptions/i }),
    ).toBeVisible();
    await expect(page.locator("main")).toContainText(
      "never constitutes proof of the absence of defects",
    );
  });

  test("(b, c) r11 shows NO-GO at run 39, draws replay canvas, scrubs, downloads evidence zip, and re-verifies", async ({
    page,
    request,
  }) => {
    await page.goto("/");
    await expect(page.getByTestId("release-select")).toBeVisible({ timeout: 25_000 });
    await page.getByTestId("release-select").selectOption("release/r11-lowgrip-trigger-floor");
    await page.getByTestId("run-gate-btn").click();

    const skipBtn = page.getByTestId("skip-playback-btn");
    if (await skipBtn.isVisible({ timeout: 2000 }).catch(() => false)) {
      await skipBtn.click();
    }

    const banner = page.getByTestId("verdict-banner");
    await expect(banner).toBeVisible({ timeout: 20_000 });
    await expect(banner).toContainText("Verdict: NO-GO");
    await expect(banner).toContainText("collides");

    // r11 risk formula must show 9.0 (5/1 + 4/1 = 9.0) and never 9.8
    await expect(page.getByTestId("risk-formula")).toContainText("9.0");
    expect(await page.locator("body").innerText()).not.toContain("9.8");

    // Server compute and browser playback times shown separately
    const statusBanner = page.getByTestId("playback-status");
    await expect(statusBanner).toContainText("Server compute time:");
    await expect(statusBanner).toContainText("Browser playback time:");

    // Failing run indicator at run #39, non-blank Run Grid canvas, and collision gap display
    await expect(page.getByTestId("failing-run-cell")).toContainText("#39");
    await page.getByTestId("failing-run-cell").click();
    await expect(page.getByText("0 m (collision)").first()).toBeVisible();
    const gridPixels = await page.getByTestId("run-grid-canvas").evaluate((c) => {
      const canvas = c as HTMLCanvasElement;
      const ctx = canvas.getContext("2d");
      if (!ctx) return 0;
      const data = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
      let nonZero = 0;
      for (let i = 3; i < data.length; i += 4) {
        if (data[i] > 0) nonZero++;
      }
      return nonZero;
    });
    expect(gridPixels).toBeGreaterThan(100);

    // Replay canvas draws non-blank scene and scrubber updates time readout
    const replayCanvas = page.getByTestId("replay-canvas");
    await expect(replayCanvas).toBeVisible();
    const scrubber = page.getByTestId("replay-scrubber");
    await expect(scrubber).toBeVisible();
    await scrubber.fill("3.5");
    await scrubber.dispatchEvent("change");
    await expect(page.getByTestId("replay-time-readout")).toContainText("3.50s / 4.04s");
    await expect(
      page.getByRole("img", { name: "Ego Speed (km/h) chart comparing baseline and candidate" }),
    ).toContainText("4.04s");

    const replayPixels = await replayCanvas.evaluate((c) => {
      const canvas = c as HTMLCanvasElement;
      const ctx = canvas.getContext("2d");
      if (!ctx) return 0;
      const data = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
      let nonZero = 0;
      for (let i = 3; i < data.length; i += 4) {
        if (data[i] > 0) nonZero++;
      }
      return nonZero;
    });
    expect(replayPixels).toBeGreaterThan(1000);

    // Evidence zip download contains verdict.json
    const dlHref = await page.getByTestId("download-evidence-btn").getAttribute("href");
    expect(dlHref).toBeTruthy();
    const dlResp = await request.get(dlHref!);
    expect(dlResp.status()).toBe(200);
    const buf = await dlResp.body();
    expect(buf.includes(Buffer.from("verdict.json"))).toBe(true);

    // Re-verify button shows REPRODUCED
    await page.getByTestId("reverify-btn").click();
    await expect(page.getByTestId("verify-status")).toContainText("REPRODUCED", {
      timeout: 20_000,
    });

    // Ensure relative evidence/... command with zero workstation-local paths in rendered DOM
    const r11ReproText = await page.getByLabel("Local reproduce commands").innerText();
    expect(r11ReproText).toContain("otagate replay evidence/");
    const r11BodyText = await page.locator("body").innerText();
    expect(r11BodyText).not.toMatch(/[A-Za-z]:[/\\]Users[/\\]|\/Users\/|\/home\//);

    if (process.env.UPDATE_SCREENSHOTS === "1") {
      const fallbackDir = path.resolve("docs/assets/fallback");
      fs.mkdirSync(fallbackDir, { recursive: true });
      await page.setViewportSize({ width: 1280, height: 720 });
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.screenshot({ path: path.join(fallbackDir, "r11-nogo.png"), fullPage: true });
      await page.getByTestId("replay-canvas").scrollIntoViewIfNeeded();
      await page.screenshot({ path: path.join(fallbackDir, "r11-replay.png"), fullPage: false });
    }
  });

  test("(d) reduced-motion mode renders final states immediately", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto("/");
    await expect(page.getByTestId("release-select")).toBeVisible({ timeout: 25_000 });
    await page.getByTestId("release-select").selectOption("release/r11-lowgrip-trigger-floor");
    await page.getByTestId("run-gate-btn").click();

    await expect(page.getByTestId("verdict-banner")).toBeVisible({ timeout: 20_000 });
    await expect(page.getByTestId("skip-playback-btn")).toHaveCount(0);
    await expect(page.getByTestId("replay-canvas")).toBeVisible();
  });

  test("(e) dark theme passes axe-core accessibility check with zero serious violations and captures screenshots", async ({
    page,
  }) => {
    await page.goto("/");
    await expect(page.getByTestId("release-select")).toBeVisible({ timeout: 25_000 });
    await page.getByTestId("release-select").selectOption("release/r11-lowgrip-trigger-floor");
    await page.getByTestId("run-gate-btn").click();
    const skipBtn = page.getByTestId("skip-playback-btn");
    if (await skipBtn.isVisible({ timeout: 2000 }).catch(() => false)) {
      await skipBtn.click();
    }
    await expect(page.getByTestId("verdict-banner")).toBeVisible({ timeout: 20_000 });
    await expect(page.getByTestId("replay-canvas")).toBeVisible();

    const updateScreens = process.env.UPDATE_SCREENSHOTS === "1";
    const screensDir = path.resolve("docs/assets/screens");
    if (updateScreens) {
      fs.mkdirSync(screensDir, { recursive: true });
    }

    // Light theme 1280x720 screenshot (only written when UPDATE_SCREENSHOTS=1)
    await page.setViewportSize({ width: 1280, height: 720 });
    if (updateScreens) {
      await page.screenshot({ path: path.join(screensDir, "gate-1280x720.png"), fullPage: true });
    }

    // Switch to dark theme and run axe-core audit
    const themeBtn = page.getByTestId("theme-toggle");
    const themeAttr = await page.locator("html").getAttribute("data-theme");
    if (themeAttr !== "dark") {
      await themeBtn.click();
    }
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

    await page.setViewportSize({ width: 1920, height: 1080 });

    const axeResults = await new AxeBuilder({ page }).analyze();
    const seriousOrCritical = axeResults.violations.filter(
      (v) => v.impact === "serious" || v.impact === "critical",
    );
    expect(seriousOrCritical).toEqual([]);
  });

  test("(f) repeat gate run surfaces cached badge without presenting prior compute time as fresh", async ({
    page,
  }) => {
    await page.goto("/");
    await expect(page.getByTestId("release-select")).toBeVisible({ timeout: 25_000 });
    await page.getByTestId("release-select").selectOption("release/r00-refactor");
    await page.locator("#gate-seed").fill("7");

    // First run with seed 7 computes fresh
    await page.getByTestId("run-gate-btn").click();
    const skipFirst = page.getByTestId("skip-playback-btn");
    if (await skipFirst.isVisible({ timeout: 2000 }).catch(() => false)) {
      await skipFirst.click();
    }
    await expect(page.getByTestId("verdict-banner")).toBeVisible({ timeout: 20_000 });
    await expect(page.getByTestId("cached-run-badge")).toHaveCount(0);
    await expect(page.getByTestId("playback-status")).toContainText("Server compute time:");

    // Second identical run hits cache and displays cached badge cleanly
    await page.getByTestId("run-gate-btn").click();
    const skipSecond = page.getByTestId("skip-playback-btn");
    if (await skipSecond.isVisible({ timeout: 2000 }).catch(() => false)) {
      await skipSecond.click();
    }
    await expect(page.getByTestId("verdict-banner")).toBeVisible({ timeout: 20_000 });
    await expect(page.getByTestId("cached-run-badge")).toHaveText(
      "Cached result (computed earlier)",
    );
    await expect(page.getByTestId("playback-status")).not.toContainText("Server compute");
  });

  test("(g) axe-core accessibility passes across all four pages", async ({ page }) => {
    const routes: Array<{ path: string; readyText: RegExp }> = [
      { path: "/", readyText: /Run Safety Gate/i },
      { path: "/proof", readyText: /Detection vs Budget|Live Lockstep Strategy Race/i },
      { path: "/pipeline", readyText: /Continuous Integration Gate Workflow/i },
      { path: "/status", readyText: /Limitations & Assumptions/i },
    ];
    for (const item of routes) {
      await page.goto(item.path);
      await expect(page.getByRole("heading", { name: item.readyText }).first()).toBeVisible({
        timeout: 25_000,
      });
      const axeRes = await new AxeBuilder({ page }).analyze();
      const seriousOrCritical = axeRes.violations.filter(
        (v) => v.impact === "serious" || v.impact === "critical",
      );
      expect(seriousOrCritical, `Axe violations on ${item.path}`).toEqual([]);
    }
  });
});
