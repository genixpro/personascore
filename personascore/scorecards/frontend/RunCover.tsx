import { useEffect, useRef, useState } from "react";
import { api } from "@/general/frontend/backend_api/client";
import "./RunCover.css";

/**
 * A preview of what a run captured. Private evidence is loaded only as it approaches the viewport. `size="lg"` is
 * the preview beside a run's result; the default is a history row's thumbnail.
 */
export function RunCover({ project, run, size }: { project: string; run: string; size?: "lg" }) {
  const frame = useRef<HTMLSpanElement>(null);
  const [src, setSrc] = useState<string>();
  const [missing, setMissing] = useState(false);
  useEffect(() => {
    let active = true;
    let url: string | undefined;
    // Object URLs stay local to this row and are released when it leaves History.
    const load = async () => {
      try {
        const blob = await api.runCover(project, run);
        if (active) {
          url = URL.createObjectURL(blob);
          setSrc(url);
        }
      } catch {
        // A preview failure should leave the evidence row and its navigation available.
        if (active) setMissing(true);
      }
    };
    const observer =
      typeof IntersectionObserver === "undefined"
        ? undefined
        : new IntersectionObserver(
            (entries) => {
              if (entries.some((entry) => entry.isIntersecting)) {
                observer?.disconnect();
                void load();
              }
            },
            { rootMargin: "160px" },
          );
    // Test environments and older browsers can load immediately, and so does the one preview beside a result.
    if (observer && frame.current && size !== "lg") observer.observe(frame.current);
    else void load();
    return () => {
      active = false;
      observer?.disconnect();
      if (url) URL.revokeObjectURL(url);
    };
  }, [project, run, size]);
  // A history row keeps its thumbnail's place so the rows line up; beside a result an empty frame is only a hole.
  if (missing && size === "lg") return null;
  return (
    <span ref={frame} className="run-cover" data-size={size} aria-hidden="true">
      {src && <img src={src} alt="" />}
    </span>
  );
}
