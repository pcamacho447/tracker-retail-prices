import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import html from "../../index.html?raw";

const storageKey = "canastape-theme";
const storedValues = [
  [null, "pop"],
  ["pop", "pop"],
  ["coral", "coral"],
  ['"coral"', "pop"],
  ["invalid", "pop"],
] as const;

function runHeadScript() {
  const page = new DOMParser().parseFromString(html, "text/html");
  const script = Array.from(page.head.querySelectorAll("script:not([src])")).find(
    (candidate) => candidate.textContent?.includes(storageKey),
  );
  if (!script?.textContent) throw new Error("Missing theme bootstrap script");

  new Function("document", script.textContent)(page);
  return page.documentElement.dataset.accent;
}

describe("themeStore", () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
    delete document.documentElement.dataset.accent;
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it.each(storedValues)("initializes %s as %s", async (storedValue, expected) => {
    if (storedValue !== null) localStorage.setItem(storageKey, storedValue);

    const { useThemeStore } = await import("@/store/themeStore");

    expect(useThemeStore.getState().accent).toBe(expected);
    expect(document.documentElement.dataset.accent).toBe(expected);
  });

  it("sets and toggles the accent, storing the raw value", async () => {
    const { useThemeStore } = await import("@/store/themeStore");
    const { setAccent, toggleAccent } = useThemeStore.getState();

    setAccent("coral");
    expect(useThemeStore.getState().accent).toBe("coral");
    expect(localStorage.getItem(storageKey)).toBe("coral");
    expect(document.documentElement.dataset.accent).toBe("coral");

    toggleAccent();
    expect(useThemeStore.getState().accent).toBe("pop");
    expect(localStorage.getItem(storageKey)).toBe("pop");
    expect(document.documentElement.dataset.accent).toBe("pop");

    toggleAccent();
    expect(useThemeStore.getState().accent).toBe("coral");
    expect(localStorage.getItem(storageKey)).toBe("coral");
    expect(document.documentElement.dataset.accent).toBe("coral");
  });

  it("falls back to Pop when storage cannot be read", async () => {
    vi.spyOn(localStorage, "getItem").mockImplementation(() => {
      throw new DOMException("Storage blocked", "SecurityError");
    });

    const { useThemeStore } = await import("@/store/themeStore");

    expect(useThemeStore.getState().accent).toBe("pop");
    expect(document.documentElement.dataset.accent).toBe("pop");
    expect(runHeadScript()).toBe("pop");
  });

  it("falls back to Pop when storage cannot be written", async () => {
    localStorage.setItem(storageKey, "coral");
    const { useThemeStore } = await import("@/store/themeStore");
    vi.spyOn(localStorage, "setItem").mockImplementation(() => {
      throw new DOMException("Storage full", "QuotaExceededError");
    });

    useThemeStore.getState().setAccent("coral");

    expect(useThemeStore.getState().accent).toBe("pop");
    expect(document.documentElement.dataset.accent).toBe("pop");
  });

  it.each(storedValues)("applies %s as %s in the document head", (storedValue, expected) => {
    if (storedValue !== null) localStorage.setItem(storageKey, storedValue);

    expect(runHeadScript()).toBe(expected);
  });
});
