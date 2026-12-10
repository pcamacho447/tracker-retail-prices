import { defineConfig, devices } from "@playwright/test";

const includeVisual = process.argv.some(
  (arg) =>
    arg === "--ui" ||
    arg === "--grep" ||
    arg === "-g" ||
    arg.startsWith("--grep="),
);

export default defineConfig({
  testDir: "./e2e",
  testMatch: "**/*.spec.ts",
  testIgnore: ["**/src/**"],
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 2 : 0,
  workers: process.env.CI ? 2 : 2,
  timeout: 45_000,
  expect: {
    timeout: 10_000,
  },
  grepInvert: includeVisual ? undefined : /@visual/,
  use: {
    baseURL:
      process.env.BASE_URL ??
      process.env.E2E_BASE_URL ??
      "http://localhost:8080",
    trace: "on-first-retry",
    screenshot: "only-on-failure",
    video: "retain-on-failure",
    reducedMotion: "reduce",
  },
  projects: [
    {
      name: "desktop-chromium",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 1280, height: 800 },
      },
    },
    {
      name: "mobile-chromium",
      use: {
        browserName: "chromium",
        viewport: { width: 390, height: 844 },
        isMobile: true,
        hasTouch: true,
      },
    },
  ],
});
