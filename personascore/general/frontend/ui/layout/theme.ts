/** The light/dark theme switch: kept in localStorage and applied as `data-ps-theme` on <html> for tokens.css. */
import { useCallback, useEffect, useState } from "react";

export type Theme = "light" | "dark";
const KEY = "personascore-theme";

/** The remembered theme. Anything but an explicit "dark" (nothing stored, an old value) reads as light. */
function stored(): Theme {
  // localStorage can throw (blocked storage, some private modes), not just return null, hence the try.
  try {
    return localStorage.getItem(KEY) === "dark" ? "dark" : "light";
  } catch {
    return "light";
  }
}

/** Light is the default; dark uses the brand's dark tokens and is remembered once chosen. */
export function useTheme(): [Theme, () => void] {
  // `stored` is passed, not called: React runs an initialiser function only on the first render.
  const [theme, setTheme] = useState<Theme>(stored);
  useEffect(() => {
    // On <html>, because tokens.css redefines the colour variables under [data-ps-theme="dark"].
    if (theme === "dark") document.documentElement.dataset.psTheme = "dark";
    else delete document.documentElement.dataset.psTheme;
    try {
      localStorage.setItem(KEY, theme);
    } catch {
      // Storage can be unavailable (private mode); the choice then lasts for this visit only.
    }
  }, [theme]);
  // A functional update, so the toggle never flips a stale value, wrapped in useCallback so the function keeps one
  // identity across renders.
  const toggle = useCallback(() => setTheme((t) => (t === "dark" ? "light" : "dark")), []);
  return [theme, toggle];
}
