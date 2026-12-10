/** A debounce hook for values typed by the user. */
import { useEffect, useState } from "react";

/** `value`, once it has stopped changing for `ms` milliseconds (for search boxes that query the server). */
export function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    // Each new value cancels the pending timer (the effect's cleanup), so only a value that stays put for `ms` lands.
    const id = window.setTimeout(() => setV(value), ms);
    return () => window.clearTimeout(id);
  }, [value, ms]);
  return v;
}
