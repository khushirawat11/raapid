import { useCallback, useEffect, useState } from "react";

export type Theme = "light" | "dark";
const KEY = "mednexa.theme";

/** Read the saved theme. Light is the default when nothing is saved or storage is unavailable. */
export function readTheme(): Theme {
  try {
    const v = window.localStorage.getItem(KEY);
    return v === "dark" ? "dark" : "light";
  } catch {
    return "light"; // private windows or blocked storage: fall back to the default
  }
}

export function applyTheme(t: Theme) {
  document.documentElement.setAttribute("data-theme", t);
}

/** Theme state persisted per browser. Storage failures never break the page. */
export function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(() => readTheme());
  useEffect(() => applyTheme(theme), [theme]);
  const toggle = useCallback(() => {
    setTheme((t) => {
      const next: Theme = t === "dark" ? "light" : "dark";
      try { window.localStorage.setItem(KEY, next); } catch { /* ignore */ }
      return next;
    });
  }, []);
  return [theme, toggle];
}
