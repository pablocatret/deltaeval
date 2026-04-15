import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const outputDir = process.env.DELTAEVAL_SHOWCASE_OUTPUT_DIR ?? path.resolve("..", ".showcase");
const screenshotsDir = path.join(outputDir, "screenshots");
const apiBaseUrl = process.env.VITE_API_BASE_URL ?? `http://127.0.0.1:${process.env.DELTAEVAL_SHOWCASE_API_PORT ?? "8766"}`;

test("generate product screenshots and hero composition", async ({ page }) => {
  fs.mkdirSync(screenshotsDir, { recursive: true });

  await page.goto("/settings");
  await prepareForShot(page);
  await expect(page.getByRole("heading", { name: "Start Here" })).toBeVisible();
  await page.getByRole("button", { name: "Use Local Demo Defaults" }).click();
  await page.getByLabel("API Base URL").fill(apiBaseUrl);
  await page.getByRole("button", { name: "Save and Check" }).click();
  await expect(page.getByText("Connection ready")).toBeVisible();

  await page.getByRole("button", { name: "Seed Demo From UI" }).click();
  await expect(page.getByText("Demo ready")).toBeVisible({ timeout: 25_000 });
  await expect(page.getByText("Product Walkthrough", { exact: true })).toBeVisible();
  await prepareForShot(page);
  await capture(page, "01-settings.png");

  const candidateHref = await page.getByRole("link", { name: "1. Inspect candidate run evidence" }).getAttribute("href");
  const comparisonHref = await page.getByRole("link", { name: "2. Review comparison deltas" }).getAttribute("href");
  if (!candidateHref || !comparisonHref) {
    throw new Error("Demo walkthrough links were not rendered after seeding.");
  }

  await page.goto("/runs");
  await prepareForShot(page);
  await expect(page.getByText("demo-candidate-run")).toBeVisible();
  await capture(page, "02-runs.png");

  await page.goto(candidateHref);
  await prepareForShot(page);
  await expect(page.getByRole("heading", { name: "Diagnosis Summary" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Queryable Evidence" })).toBeVisible();
  await page.locator("#evidence").scrollIntoViewIfNeeded();
  await capture(page, "03-run-detail-evidence.png");

  await page.goto(comparisonHref);
  await prepareForShot(page);
  await expect(page.getByRole("heading", { name: "Metric Deltas" })).toBeVisible();
  await capture(page, "04-comparisons.png");

  await page.goto("/release-control");
  await prepareForShot(page);
  await expect(page.getByRole("heading", { name: "Release Control" })).toBeVisible();
  await expect(page.getByText("Blocked", { exact: true })).toBeVisible();
  await capture(page, "05-release-control.png");

  await page.goto("/run-jobs");
  await prepareForShot(page);
  await expect(page.getByRole("heading", { name: "Job Queue" })).toBeVisible();
  await capture(page, "06-run-jobs.png");

  await renderHero(page);
});

async function prepareForShot(page: import("@playwright/test").Page) {
  await page.addStyleTag({
    content: `
      *, *::before, *::after {
        animation-duration: 0.001ms !important;
        animation-delay: 0s !important;
        transition-duration: 0.001ms !important;
        caret-color: transparent !important;
      }
      .tourHelpButton { display: none !important; }
      body { background: #080d0c !important; }
    `
  });
  await page.evaluate(() => document.fonts?.ready);
  await page.waitForTimeout(120);
}

async function capture(page: import("@playwright/test").Page, fileName: string) {
  await page.screenshot({
    path: path.join(screenshotsDir, fileName),
    fullPage: false
  });
}

async function renderHero(page: import("@playwright/test").Page) {
  const screenshot = (name: string) => dataUri(path.join(screenshotsDir, name), "image/png");
  const logo = dataUri(path.resolve("src/assets/deltaeval-logo.svg"), "image/svg+xml");
  const heroHtml = (width: number, height: number, variant: "hero" | "social") => `
    <!doctype html>
    <html lang="en" class="${variant}">
      <head>
        <meta charset="utf-8" />
        <style>
          :root {
            color-scheme: dark;
            font-family: "IBM Plex Mono", "SFMono-Regular", Consolas, monospace;
            background: #070b0a;
            color: #dbe4df;
          }
          * { box-sizing: border-box; }
          body {
            margin: 0;
            width: ${width}px;
            height: ${height}px;
            overflow: hidden;
            background:
              linear-gradient(rgba(120, 138, 128, 0.07) 1px, transparent 1px),
              linear-gradient(90deg, rgba(120, 138, 128, 0.07) 1px, transparent 1px),
              radial-gradient(circle at 18% 14%, rgba(203, 219, 205, 0.13), transparent 31%),
              radial-gradient(circle at 84% 24%, rgba(147, 169, 153, 0.1), transparent 28%),
              #060a09;
            background-size: 32px 32px, 32px 32px, auto, auto, auto;
          }
          .frame {
            position: relative;
            width: 100%;
            height: 100%;
            padding: 72px 88px;
          }
          .frame::after {
            content: "";
            position: absolute;
            inset: 0;
            background: linear-gradient(90deg, rgba(6, 10, 9, 0.97) 0%, rgba(6, 10, 9, 0.86) 28%, rgba(6, 10, 9, 0.2) 58%, rgba(6, 10, 9, 0.72) 100%);
            pointer-events: none;
          }
          .masthead {
            position: relative;
            z-index: 4;
            display: grid;
            gap: 18px;
            width: 525px;
          }
          .brand img {
            width: 228px;
            height: auto;
            filter: drop-shadow(0 18px 38px rgba(0, 0, 0, 0.28));
          }
          .eyebrow {
            color: #9fb0a7;
            font-size: 12px;
            letter-spacing: 0.24em;
            text-transform: uppercase;
          }
          h1 {
            margin: 0;
            max-width: 530px;
            font-family: "Georgia", "Times New Roman", serif;
            font-weight: 400;
            font-size: 54px;
            line-height: 1.03;
            letter-spacing: -0.056em;
          }
          p {
            margin: 0;
            max-width: 500px;
            color: #b1beb7;
            font-size: 17px;
            line-height: 1.65;
          }
          .strip {
            display: flex;
            flex-wrap: wrap;
            gap: 10px;
            margin-top: 12px;
            color: #bdcbc3;
            font-size: 11px;
            letter-spacing: 0.1em;
            text-transform: uppercase;
          }
          .strip span {
            border: 1px solid rgba(182, 197, 188, 0.24);
            background: rgba(11, 17, 15, 0.78);
            padding: 9px 12px;
          }
          .stage {
            position: absolute;
            z-index: 2;
            inset: 0;
            perspective: 1600px;
          }
          .shot {
            position: absolute;
            overflow: hidden;
            border: 1px solid rgba(190, 205, 196, 0.24);
            background: #0b100e;
            box-shadow: 0 44px 110px rgba(0, 0, 0, 0.58), inset 0 1px 0 rgba(230, 240, 234, 0.04);
          }
          .shot::after {
            content: "";
            position: absolute;
            inset: 0;
            background: linear-gradient(135deg, rgba(255,255,255,0.08), transparent 18%, transparent 72%, rgba(0,0,0,0.18));
            pointer-events: none;
          }
          .shot img {
            display: block;
            width: 100%;
            height: 100%;
            object-fit: cover;
          }
          .shot-main {
            right: 68px;
            top: 98px;
            width: 850px;
            height: 575px;
            transform: rotateY(-8deg) rotateX(2deg) translateZ(0);
            transform-origin: 58% 50%;
          }
          .shot-detail {
            right: 118px;
            bottom: 82px;
            width: 560px;
            height: 302px;
            transform: rotateY(-5deg) rotateX(1.5deg) translateZ(42px);
          }
          .shot-support {
            right: 570px;
            bottom: 108px;
            width: 430px;
            height: 258px;
            opacity: 0.82;
            transform: rotateY(-10deg) rotateX(2deg) translateZ(-24px);
          }
          .caption {
            position: absolute;
            z-index: 4;
            left: 88px;
            bottom: 74px;
            color: #74827b;
            font-size: 12px;
            letter-spacing: 0.12em;
            text-transform: uppercase;
          }
          .social .frame {
            padding: 56px 64px;
          }
          .social .frame::after {
            background: linear-gradient(90deg, rgba(6, 10, 9, 0.98) 0%, rgba(6, 10, 9, 0.9) 34%, rgba(6, 10, 9, 0.18) 66%, rgba(6, 10, 9, 0.65) 100%);
          }
          .social .masthead {
            width: 430px;
            gap: 14px;
          }
          .social .brand img {
            width: 188px;
          }
          .social h1 {
            max-width: 420px;
            font-size: 39px;
          }
          .social p {
            max-width: 390px;
            font-size: 14px;
            line-height: 1.55;
          }
          .social .strip {
            gap: 8px;
            font-size: 9px;
          }
          .social .strip span {
            padding: 7px 9px;
          }
          .social .shot-main {
            right: -32px;
            top: 72px;
            width: 700px;
            height: 440px;
          }
          .social .shot-detail {
            right: 52px;
            bottom: 48px;
            width: 408px;
            height: 210px;
          }
          .social .shot-support {
            display: none;
          }
          .social .caption {
            left: 64px;
            bottom: 44px;
            font-size: 10px;
          }
        </style>
      </head>
      <body>
        <main class="frame">
          <section class="masthead">
            <div class="brand"><img src="${logo}" alt="DeltaEval" /></div>
            <div class="eyebrow">Self-hosted evaluation control room</div>
            <h1>Evidence-first reviews for LLM, RAG, and agent releases.</h1>
            <p>Trace evidence, failure taxonomy, comparisons, jobs, and release decisions in one local workflow.</p>
            <div class="strip">
              <span>RAG Evidence</span>
              <span>Agent Traces</span>
              <span>Release Gates</span>
            </div>
          </section>
          <section class="stage" aria-hidden="true">
            <figure class="shot shot-main"><img src="${screenshot("03-run-detail-evidence.png")}" alt="" /></figure>
            <figure class="shot shot-support"><img src="${screenshot("04-comparisons.png")}" alt="" /></figure>
            <figure class="shot shot-detail"><img src="${screenshot("05-release-control.png")}" alt="" /></figure>
          </section>
          <div class="caption">Generated locally from the live product demo</div>
        </main>
      </body>
    </html>
  `;

  await page.setViewportSize({ width: 1600, height: 1000 });
  await page.setContent(heroHtml(1600, 1000, "hero"), { waitUntil: "load" });
  await page.screenshot({ path: path.join(outputDir, "deltaeval-hero.png"), fullPage: false });
  await page.setViewportSize({ width: 1280, height: 640 });
  await page.setContent(heroHtml(1280, 640, "social"), { waitUntil: "load" });
  await page.screenshot({ path: path.join(outputDir, "deltaeval-social-preview.png"), fullPage: false });
}

function dataUri(filePath: string, mimeType: string) {
  return `data:${mimeType};base64,${fs.readFileSync(filePath).toString("base64")}`;
}
