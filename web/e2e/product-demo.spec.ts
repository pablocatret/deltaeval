import { expect, test } from "@playwright/test";

test("product demo walkthrough works from Settings to evidence and release review", async ({ page }) => {
  const apiBaseUrl = process.env.VITE_API_BASE_URL ?? `http://127.0.0.1:${process.env.DELTAEVAL_E2E_API_PORT ?? "8765"}`;

  await page.goto("/settings");

  await expect(page.getByRole("heading", { name: "Start Here" })).toBeVisible();
  await page.getByRole("button", { name: "Use Local Demo Defaults" }).click();
  await page.getByLabel("API Base URL").fill(apiBaseUrl);
  await page.getByRole("button", { name: "Save and Check" }).click();
  await expect(page.getByText("Connection ready")).toBeVisible();

  await page.getByRole("button", { name: "Seed Demo From UI" }).click();
  await expect(page.getByText("Demo ready")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("Product Walkthrough", { exact: true })).toBeVisible();

  await page.getByRole("link", { name: "1. Inspect candidate run evidence" }).click();
  await expect(page.getByRole("heading", { name: "Diagnosis Summary" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Queryable Evidence" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Retrieval Hits" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Tool Calls" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Usage" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Judge Decisions" })).toBeVisible();

  await page.getByRole("link", { name: "Comparisons" }).click();
  await expect(page.getByRole("heading", { name: "Metric Deltas" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "groundedness", exact: true })).toBeVisible();

  await page.getByRole("link", { name: "Release Control" }).click();
  await expect(page.getByRole("heading", { name: "Release Control" })).toBeVisible();
  await expect(page.getByText("Blocked", { exact: true })).toBeVisible();

  await page.getByRole("link", { name: "Run Jobs" }).click();
  await expect(page.getByRole("heading", { name: "Job Queue" })).toBeVisible();
  await expect(page.locator("span").filter({ hasText: /^Queued$/ }).first()).toBeVisible();
});
