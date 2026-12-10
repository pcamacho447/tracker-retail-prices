import AxeBuilder from "@axe-core/playwright";
import { expect, test as base, type Page } from "@playwright/test";

export type AppHealthController = {
  allowHttpStatus: (urlPattern: RegExp, status: number) => void;
};

type AllowedHttpRule = {
  urlPattern: RegExp;
  status: number;
};

const EXTERNAL_AD_NOISE_PATTERNS = [
  /googlesyndication\.com/i,
  /doubleclick\.net/i,
  /googleadservices\.com/i,
  /adsbygoogle/i,
];

function isExternalAdNoise(text: string, locationUrl: string): boolean {
  return EXTERNAL_AD_NOISE_PATTERNS.some(
    (re) => re.test(text) || re.test(locationUrl),
  );
}

function isExternalAssetConsoleNoise(
  text: string,
  locationUrl: string,
  baseOrigin: string,
): boolean {
  if (!locationUrl) return false;
  let locOrigin: string;
  try {
    locOrigin = new URL(locationUrl).origin;
  } catch {
    return false;
  }
  if (locOrigin === baseOrigin) return false;
  return (
    /Failed to load resource/i.test(text) || /net::ERR_/i.test(text)
  );
}

export const test = base.extend<{ appHealth: AppHealthController }>({
  appHealth: [
    async ({ page }, use, testInfo) => {
      const configuredBaseUrl =
        testInfo.project.use.baseURL ??
        process.env.BASE_URL ??
        process.env.E2E_BASE_URL ??
        "http://localhost:8080";
      const baseOrigin = new URL(configuredBaseUrl).origin;

      const pageErrors: string[] = [];
      const consoleErrors: string[] = [];
      const httpFailures: string[] = [];
      const allowedRules: AllowedHttpRule[] = [];

      const controller: AppHealthController = {
        allowHttpStatus(urlPattern: RegExp, status: number) {
          allowedRules.push({ urlPattern, status });
        },
      };

      const onPageError = (err: Error) => {
        pageErrors.push(`${err.name}: ${err.message}`);
      };

      const onConsole = (msg: import("@playwright/test").ConsoleMessage) => {
        if (msg.type() !== "error") return;
        const text = msg.text();
        const locationUrl = msg.location()?.url ?? "";
        if (isExternalAdNoise(text, locationUrl)) return;
        if (isExternalAssetConsoleNoise(text, locationUrl, baseOrigin)) return;
        consoleErrors.push(
          locationUrl ? `${text} (${locationUrl})` : text,
        );
      };

      const onResponse = (response: import("@playwright/test").Response) => {
        const rawUrl = response.url();
        let parsed: URL;
        try {
          parsed = new URL(rawUrl);
        } catch {
          return;
        }
        if (parsed.origin !== baseOrigin) return;

        const status = response.status();
        const isAllowed = allowedRules.some(
          (rule) => rule.status === status && rule.urlPattern.test(rawUrl),
        );
        if (isAllowed) return;

        const pathname = parsed.pathname;
        const isApi = pathname.startsWith("/api/");
        const isAsset = pathname.startsWith("/assets/");
        const isDocument = response.request().resourceType() === "document";

        if (status >= 500) {
          httpFailures.push(`${status} ${response.request().method()} ${pathname}`);
          return;
        }

        if (status >= 400 && (isApi || isAsset || isDocument)) {
          httpFailures.push(`${status} ${response.request().method()} ${pathname}`);
        }
      };

      page.on("pageerror", onPageError);
      page.on("console", onConsole);
      page.on("response", onResponse);

      await use(controller);

      page.off("pageerror", onPageError);
      page.off("console", onConsole);
      page.off("response", onResponse);

      expect(
        pageErrors,
        `Uncaught pageerror(s):\n${pageErrors.join("\n")}`,
      ).toEqual([]);
      expect(
        consoleErrors,
        `Application console.error(s):\n${consoleErrors.join("\n")}`,
      ).toEqual([]);
      expect(
        httpFailures,
        `Unexpected HTTP >=400/500 same-origin response(s):\n${httpFailures.join("\n")}`,
      ).toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };

export async function assertVisibleImagesLoaded(
  page: Page,
  rootSelector = "main",
): Promise<void> {
  let lastSnapshot: {
    loadedImgCount: number;
    roleImgCount: number;
    pendingCount: number;
    brokenSrcs: string[];
  } = {
    loadedImgCount: 0,
    roleImgCount: 0,
    pendingCount: 0,
    brokenSrcs: [],
  };

  await expect
    .poll(
      async () => {
        lastSnapshot = await page.evaluate((sel) => {
          const root = document.querySelector(sel) ?? document.body;
          const imgs = Array.from(root.querySelectorAll("img"));
          let loadedImgCount = 0;
          let pendingCount = 0;
          const brokenSrcs: string[] = [];

          for (const img of imgs) {
            const rect = img.getBoundingClientRect();
            const isVisibleInViewport =
              rect.width > 0 &&
              rect.height > 0 &&
              rect.bottom > 0 &&
              rect.top < window.innerHeight;
            if (!isVisibleInViewport) continue;

            if (!img.complete) {
              pendingCount += 1;
              continue;
            }
            if (img.naturalWidth > 0) {
              loadedImgCount += 1;
            } else {
              brokenSrcs.push(img.currentSrc || img.getAttribute("src") || "(empty)");
            }
          }

          const roleImgCount = Array.from(root.querySelectorAll('[role="img"]')).filter(
            (el) => {
              const r = el.getBoundingClientRect();
              return r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < window.innerHeight;
            },
          ).length;

          return {
            loadedImgCount,
            roleImgCount,
            pendingCount,
            brokenSrcs,
          };
        }, rootSelector);

        return (
          lastSnapshot.pendingCount === 0 &&
          lastSnapshot.loadedImgCount + lastSnapshot.roleImgCount > 0
        );
      },
      { timeout: 10_000 },
    )
    .toBe(true);

  expect(
    lastSnapshot.brokenSrcs,
    `Broken visible image(s) detected: ${lastSnapshot.brokenSrcs.join(", ")}`,
  ).toEqual([]);
  expect(
    lastSnapshot.loadedImgCount + lastSnapshot.roleImgCount,
  ).toBeGreaterThan(0);
}

export async function assertSafeExternalLinks(
  page: Page,
  rootSelector = "main",
): Promise<void> {
  const externalLinks = await page.evaluate((sel) => {
    const root = document.querySelector(sel) ?? document.body;
    const anchors = Array.from(root.querySelectorAll<HTMLAnchorElement>('a[href^="http"]'));
    return anchors
      .filter((a) => {
        const rect = a.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0) return false;
        try {
          return new URL(a.href).origin !== window.location.origin;
        } catch {
          return false;
        }
      })
      .map((a) => ({
        href: a.href,
        text: (a.textContent ?? "").trim(),
        target: a.target,
        relTokens: a.rel
          .split(/\s+/)
          .map((t) => t.trim().toLowerCase())
          .filter(Boolean),
      }));
  }, rootSelector);

  expect(externalLinks.length).toBeGreaterThan(0);
  for (const link of externalLinks) {
    expect(
      link.target,
      `External link "${link.text || link.href}" should open in _blank`,
    ).toBe("_blank");
    expect(
      link.relTokens,
      `External link "${link.text || link.href}" missing noopener`,
    ).toContain("noopener");
    expect(
      link.relTokens,
      `External link "${link.text || link.href}" missing noreferrer`,
    ).toContain("noreferrer");
  }
}

export async function assertNoHorizontalOverflow(page: Page): Promise<void> {
  const result = await page.evaluate(() => {
    const scrollWidth = document.documentElement.scrollWidth;
    const innerWidth = window.innerWidth;
    if (scrollWidth <= innerWidth + 1) {
      return { ok: true as const, scrollWidth, innerWidth, offenders: [] as string[] };
    }
    const offenders = Array.from(document.querySelectorAll<HTMLElement>("*"))
      .filter((el) => {
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.right > innerWidth + 1;
      })
      .slice(0, 5)
      .map((el) => `${el.tagName.toLowerCase()}.${el.className}`);
    return { ok: false as const, scrollWidth, innerWidth, offenders };
  });

  expect(
    result.ok,
    `Horizontal overflow: scrollWidth=${result.scrollWidth} > innerWidth=${result.innerWidth}. Offenders: ${result.offenders.join(", ")}`,
  ).toBe(true);
}

export async function assertNoCriticalAxeViolations(page: Page): Promise<void> {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa"])
    .analyze();
  const severe = results.violations.filter(
    (v) => v.impact === "critical" || v.impact === "serious",
  );
  expect(severe).toEqual([]);
}

export async function openComparableProductFromCatalog(
  page: Page,
  opts?: { query?: string; retailer?: string },
): Promise<{ productName: string; url: string }> {
  const params = new URLSearchParams({ only_comparable: "true" });
  if (opts?.query) params.set("q", opts.query);
  if (opts?.retailer) params.set("retailer", opts.retailer);

  await page.goto(`/?${params.toString()}`);

  const firstArticle = page.locator("main article").first();
  const hasMatch = await firstArticle
    .waitFor({ state: "visible", timeout: 6_000 })
    .then(() => true)
    .catch(() => false);

  if (!hasMatch && (opts?.query || opts?.retailer)) {
    await page.goto("/?only_comparable=true");
    await expect(firstArticle).toBeVisible();
  }

  const productLink = firstArticle.getByRole("link").first();
  await expect(productLink).toBeVisible();
  await productLink.click();

  await expect(page).toHaveURL(/\/producto\/[^/?#]+/);
  const heading = page.getByRole("heading", { level: 1 });
  await expect(heading).toBeVisible();

  const productName = ((await heading.textContent()) ?? "").trim();
  expect(productName.length).toBeGreaterThan(0);

  return { productName, url: page.url() };
}
