import { create } from "zustand";

export type Accent = "pop" | "coral";

type ThemeStore = {
  accent: Accent;
  setAccent: (accent: Accent) => void;
  toggleAccent: () => void;
};

const storageKey = "canastape-theme";
const defaultAccent: Accent = "pop";

function readAccent(): Accent {
  try {
    return localStorage.getItem(storageKey) === "coral" ? "coral" : defaultAccent;
  } catch {
    return defaultAccent;
  }
}

function applyAccent(accent: Accent) {
  if (typeof document !== "undefined") {
    document.documentElement.dataset.accent = accent;
  }
}

export const useThemeStore = create<ThemeStore>()((set, get) => {
  const accent = readAccent();
  applyAccent(accent);

  function setAccent(nextAccent: Accent) {
    let accent = nextAccent;
    try {
      localStorage.setItem(storageKey, nextAccent);
    } catch {
      accent = defaultAccent;
    }

    applyAccent(accent);
    set({ accent });
  }

  return {
    accent,
    setAccent,
    toggleAccent: () => setAccent(get().accent === "pop" ? "coral" : "pop"),
  };
});
