import { defineConfig, devices } from "@playwright/test";

const port = Number(process.env.DELTAEVAL_SHOWCASE_UI_PORT ?? "4174");
const host = "127.0.0.1";

export default defineConfig({
  testDir: "./showcase",
  timeout: 60_000,
  expect: {
    timeout: 12_000
  },
  use: {
    baseURL: `http://${host}:${port}`,
    trace: "retain-on-failure",
    viewport: { width: 1440, height: 1000 }
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] }
    }
  ],
  webServer: {
    command: `npm run dev -- --host ${host} --port ${port} --strictPort`,
    url: `http://${host}:${port}`,
    reuseExistingServer: false,
    timeout: 60_000
  }
});
