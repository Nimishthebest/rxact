import { useSyncExternalStore } from "react";

// The theme lives in <html data-theme>, set before first paint by public/theme.js.
const root = document.documentElement;
const listeners = new Set<() => void>();

export function setTheme(theme: "light" | "dark") {
  root.dataset.theme = theme;
  try { localStorage.setItem("theme", theme); } catch { /* storage blocked: it lasts until the page closes */ }
  listeners.forEach((f) => f());
}

export const useTheme = () => useSyncExternalStore(
  (f) => { listeners.add(f); return () => listeners.delete(f); },
  () => (root.dataset.theme === "dark" ? "dark" : "light"));
